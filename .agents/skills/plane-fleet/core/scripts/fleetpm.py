#!/usr/bin/env python3
"""fleet pm: the PM session, small at the start and cheap while it waits.

  fleet pm [--resume ID] [--cwd DIR] [-- <more claude args>]   a PM you talk to
  fleet pm serve [--max-hours N] [--cwd DIR]                   no person: a script waits, a fresh PM answers each event
  fleet pm check                                               the running PM's compact limit against the config

Start: the session runs as the agent in core/pm/card.md with a short tool list and the Plane server only.
Measured on one project on 2026-12-23: 63k to 75k tokens before the first word with every skill, agent and MCP
server of the machine loaded, about 24k for an agent started like this.

Compact limit (fleet.pm.autocompact, default 200k). Claude Code compacts about 33k below it. Measured over 48 main
sessions: sessions that compacted near 125k did it every 9 calls and cost $0.106 a call; near 167k, every
51 calls and $0.062; above that, $0.086. A limit close to the start size only makes it compact again and again.

serve: the loop lives in the script, not in the model. `fleet flow wait` costs nothing while tickets are
built. Each event starts a new PM that reads the files, answers, lands, queues and ends, so no session grows from one
event to the next. An event nobody answered is given to a second PM, then to the owner (fleet.alert_command).
Config: fleet.pm {autocompact, model, args, serve_hours}. Standard library only.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LIMIT = "200k"
FLEET_ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
TOOLS = ["Bash", "Read", "Write", "Edit", "Monitor", "TaskStop", "ToolSearch", "mcp__plane",
         "Agent(fleet-planner, fleet-board, fleet-scanner, fleet-research)"]


def tokens(v):
    """'150k' -> 150000, '1M' -> 1000000, 'auto' or junk -> None."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kKmM]?)\s*", str(v or ""))
    if not m:
        return None
    n = float(m.group(1)) * {"": 1, "k": 1e3, "K": 1e3, "m": 1e6, "M": 1e6}[m.group(2)]
    return int(n)


def limit_of(cfg):
    return str(((cfg or {}).get("fleet") or {}).get("pm", {}).get("autocompact") or DEFAULT_LIMIT)


def agent_json():
    with open(os.path.join(FLEET_ROOT, "core", "pm", "card.md")) as f:
        prompt = f.read().replace("{fleet_root}", FLEET_ROOT)
    return json.dumps({"fleet-pm": {"description": "The fleet's PM.", "prompt": prompt, "tools": TOOLS}})


def mcp_json():
    """Only Plane. mcp-exec reads the real entry at start, so no secret is copied or put on the command line."""
    return json.dumps({"mcpServers": {"plane": {"command": os.path.join(HERE, "fleet"), "args": ["mcp-exec", "plane"]}}})


def claude_args(limit, resume=None, extra=(), model=None, prompt="Run the fleet.", headless=False):
    args = ["claude"] + (["-p"] if headless else []) + ["--autocompact", limit, "--agents", agent_json(), "--agent", "fleet-pm",
            "--strict-mcp-config", "--mcp-config", mcp_json(), "--disable-slash-commands"]
    if model:
        args += ["--model", model]
    args += list(extra)
    if resume:
        args += ["--resume", resume]
    else:
        args += ["--", prompt]      # --mcp-config takes several values: end the options first
    return args


def autocompact_in(argv):
    """The --autocompact value in a claude command line, 'auto', or None when absent."""
    for i, a in enumerate(argv):
        if a == "--autocompact" and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--autocompact="):
            return a.split("=", 1)[1]
    return None


def ancestors(pid=None, ps=None):
    """[(pid, argv)] from the parent up, at most 12 levels."""
    ps = ps or (lambda p: subprocess.run(["ps", "-o", "ppid=,command=", "-p", str(p)], capture_output=True, text=True).stdout)
    out, p = [], pid or os.getppid()
    for _ in range(12):
        line = (ps(p) or "").strip()
        if not line:
            break
        ppid, _, cmd = line.partition(" ")
        try:
            argv = shlex.split(cmd)
        except ValueError:
            argv = cmd.split()
        out.append((p, argv))
        try:
            p = int(ppid)
        except ValueError:
            break
        if p <= 1:
            break
    return out


def running_claude(chain):
    for pid, argv in chain:
        if argv and os.path.basename(argv[0]) == "claude":
            return pid, argv
    return None, None


def check(cfg, chain=None):
    """None when fine or not inside a claude session; else one warning line."""
    pid, argv = running_claude(chain if chain is not None else ancestors())
    if not argv:
        return None
    want = limit_of(cfg)
    got = autocompact_in(argv)
    if got is not None and tokens(got) is not None and tokens(want) is not None and tokens(got) <= tokens(want):
        return None
    i = argv.index("--resume") if "--resume" in argv else -1
    resume = argv[i + 1] if 0 <= i < len(argv) - 1 else None
    how = f"`fleet pm --resume {resume}`" if resume else "`fleet pm`"
    return (f"PM CONTEXT: this session compacts at {got or 'the default window'}, the fleet limit is {want} "
            f"(fleet.pm.autocompact). Every call re-reads it all. Write the FLEET RESUME NOTE, end this session and "
            f"start again with {how}.")


# ---------------------------------------------------------------- serve
EVENT = """Unattended: nobody can answer you now. Handle this, then end your turn. The script waits for the next event and starts a new PM for it.

{event}

First `fleet flow show`. Answer each ticket named above, land what passed, then keep the queue full: when fewer tickets are queued or running than the flow can carry, pick the next ones from Plane. Do not run `fleet flow wait`."""
IDLE = "Nothing is queued or running. Pick the next tickets from Plane (Todo, Rework). When nothing can start, say why in one line and end."


def leftover(fl):
    """Events a PM ended without answering: once more to a new PM, then to the owner."""
    lost = []
    for s in fl.all():
        w = s.get("waiting") or {}
        if s["step"] in ("needs_pm", "passed") and w.get("told"):
            w["tries"] = w.get("tries", 0) + 1
            if w["tries"] < 2:
                w["told"] = False
            elif w["tries"] == 2:
                lost.append(f"{s['ticket']} ({w.get('reason')})")
            fl.save(s)
    return lost


def serve(cfg, cwd, max_hours, run_pm=None, wait=None, alert=None, fl=None):
    import contextlib
    import io
    import fleetflow
    pmc = ((cfg or {}).get("fleet") or {}).get("pm") or {}
    fl = fl or fleetflow.Flow(cwd)
    if not fl.take(f"pm-{fl.project}"):
        print("a PM already serves this project")
        return 0
    env = dict(os.environ, FLEET_PM="1", FLEET_UNATTENDED="1")

    def pm(prompt):
        args = claude_args(limit_of(cfg), None, pmc.get("args") or [], pmc.get("model"), prompt, headless=True)
        return subprocess.run(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, timeout=3600).returncode

    def shout(text):
        cmd = ((cfg or {}).get("fleet") or {}).get("alert_command")
        print("ALERT " + text, flush=True)
        if cmd:
            subprocess.run(["bash", "-c", cmd], env=dict(env, FLEET_ALERT=text), timeout=60)
    run_pm, wait, alert = run_pm or pm, wait or fleetflow.wait, alert or shout
    end, idle, fails = time.time() + max_hours * 3600, 0, 0
    try:
        while time.time() < end:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = wait(fl, min(3300, max(1, end - time.time())))
            if rc == 5:
                continue
            idle = idle + 1 if rc == 4 else 0
            if idle > 1:
                print("the queue is empty and the PM found nothing to start")
                return 0
            print(f"{time.strftime('%H:%M')} PM: {(buf.getvalue().strip() if rc == 0 else 'queue is empty')[:200]}", flush=True)
            try:
                code = run_pm(EVENT.format(event=buf.getvalue().strip()) if rc == 0 else IDLE)
            except subprocess.TimeoutExpired:
                code = 124
            fails = fails + 1 if code else 0
            lost = leftover(fl) if rc == 0 else []
            if lost:
                alert("the PM could not answer: " + ", ".join(lost))
            if fails >= 3:
                alert(f"the PM failed to run 3 times in a row (exit {code}); check the login and the budget")
                return 1
        return 0
    finally:
        fl.drop(f"pm-{fl.project}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="fleet pm")
    ap.add_argument("action", nargs="?", choices=["start", "serve", "check", "selftest"], default="start")
    ap.add_argument("--resume")
    ap.add_argument("--max-hours", type=float)
    ap.add_argument("--cwd")
    a = ap.parse_args(argv)
    if a.action == "selftest":
        ok = [True]

        def chk(name, got, want):
            ok[0] &= got == want
            print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
        selftest(chk)
        print("selftest passed" if ok[0] else "selftest FAILED")
        return 0 if ok[0] else 1
    sys.path.insert(0, HERE)
    import fleetctl
    cwd = os.path.abspath(a.cwd or os.getcwd())
    cfg = fleetctl.project_config(cwd)
    if a.action == "check":
        line = check(cfg)
        print(line or f"ok: the PM's auto-compact is within {limit_of(cfg)}, or no claude session runs this")
        return 3 if line else 0
    pmc = ((cfg or {}).get("fleet") or {}).get("pm") or {}
    if a.action == "serve":
        return serve(cfg, cwd, a.max_hours or float(pmc.get("serve_hours") or 8))
    args = claude_args(limit_of(cfg), a.resume, [*(pmc.get("args") or []), *extra], pmc.get("model"))
    os.environ["FLEET_PM"] = "1"
    os.chdir(cwd)
    os.execvp(args[0], args)


def selftest(check_):
    check_("pm: 150k is 150000", (tokens("150k"), tokens("1M"), tokens("auto")), (150000, 1000000, None))
    new = claude_args("200k")
    check_("pm: a new session is the PM agent, with one MCP server", (new[:3], new[-2:], "--strict-mcp-config" in new, "fleet-pm" in new),
           (["claude", "--autocompact", "200k"], ["--", "Run the fleet."], True, True))
    check_("pm: the server starts through mcp-exec, with no env on the command line", ("mcp-exec" in mcp_json(), '"env"' in mcp_json()), (True, False))
    check_("pm: the card names the real folder", "{fleet_root}" in agent_json(), False)
    old = claude_args("200k", "abc", ["--dangerously-skip-permissions"])
    check_("pm: a resume keeps the extra args", old[-3:], ["--dangerously-skip-permissions", "--resume", "abc"])

    class Fl:
        project = "st"

        def __init__(self):
            self.s = [{"ticket": "ST-1", "step": "needs_pm", "waiting": {"reason": "ask", "text": "?", "told": False}}]
        all = lambda self: self.s
        save = lambda self, s, *a, **k: None
        take = lambda self, n: True
        drop = lambda self, n: None

    def fake_wait(fl, timeout):
        due = [s for s in fl.s if s["step"] == "needs_pm" and not s["waiting"].get("told")]
        for s in due:
            s["waiting"]["told"] = True
            print(s["ticket"])
        return 0 if due else 4
    asked, alerts, fl = [], [], Fl()
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        rc = serve({}, ".", 1, lambda p: asked.append("ST-1" in p) or 0, fake_wait, alerts.append, fl)
    check_("pm: an unanswered event goes to a second PM, then to the owner; an empty queue ends it",
           (rc, asked, alerts), (0, [True, True, False], ["the PM could not answer: ST-1 (ask)"]))
    chain = [(10, ["python3", "fleetstatus.py"]), (9, ["bash", "fleet", "status"]),
             (8, ["claude", "--dangerously-skip-permissions", "--autocompact", "300k", "--resume", "s-1"])]
    w = check({"fleet": {"pm": {"autocompact": "150k"}}}, chain)
    check_("pm: 300k against 150k warns and names the resume", ("300k" in w, "fleet pm --resume s-1" in w), (True, True))
    check_("pm: within the limit is fine", check({"fleet": {"pm": {"autocompact": "300k"}}}, chain), None)
    no_flag = [(8, ["/Users/x/.local/bin/claude", "--resume", "s-2"])]
    check_("pm: no flag warns", "the default window" in (check({}, no_flag) or ""), True)
    check_("pm: outside a claude session, nothing", check({}, [(5, ["zsh"]), (1, ["launchd"])]), None)
    table = {100: "99 python3 fleetstatus.py", 99: "98 bash fleet status", 98: "1 claude --autocompact 150k"}
    got = ancestors(100, ps=lambda p: table.get(p, ""))
    check_("pm: walks the parents to launchd", [p for p, _ in got], [100, 99, 98])


if __name__ == "__main__":
    sys.exit(main())
