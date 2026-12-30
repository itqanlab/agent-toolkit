#!/usr/bin/env python3
"""fleetgates: one spawn gate for every executor.

  fleetgates.py check   --role R --ticket T [--cwd DIR] [--via hook|lane|cli] [--json] [--no-log]
        Exit 0 when the spawn may start, 3 with the refusal on stderr (and in --json) when not.
  fleetgates.py consume --role R --ticket T [--cwd DIR]
        After the launch is certain: use the owner's round allowance the rework cap needed.
  fleetgates.py selftest

The ticket gates (Reread, rework cap, rework gates, spec first, plan first, size ceiling) used to
run only in the Claude spawn hook (usage-pacer.py, matcher Agent|Task). A `fleet codex ...` lane
went around all of them. Now the hook and run-lane both call check_spawn() before a launch, so a
refused spawn is refused for every executor, with the same message.

The machine gate (fleetres.py) and the budget pacer (fleetctl.budget_check) stay where they are:
both already run on both paths, and the budget is per executor.

Every gate keeps its switch file in PLANE_FLEET_HOME: reread-gate-off, rework-cap-off,
rework-gates-off, rework-hard-off, spec-gate-off, pack-gate-off, size-gate-off. Any error inside
a gate lets the spawn go: a broken gate must not stop the fleet.
Standard library only.
"""
import argparse
import datetime
import json
import re
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# Role names the callers use, mapped to the role a gate judges. The hook's old names (team-*) and
# the fleet agent types land on the same roles as a lane's --role.
ROLE_OF = {"engineer": "engineer", "team-engineer": "engineer", "fleet-engineer": "engineer", "worker": "engineer",
           "rework": "engineer",
           "tester": "tester", "team-tester": "tester", "fleet-tester": "tester", "retest": "tester",
           "reviewer": "reviewer", "fleet-reviewer": "reviewer",
           "planner": "planner", "fleet-planner": "planner", "ticket-writer": "planner", "team-ticket-writer": "planner",
           "scanner": "scanner", "scan": "scanner", "fleet-scanner": "scanner",
           "board": "board", "fleet-board": "board", "fleet-plane": "board"}
GATED = ("engineer", "tester")


def fc():
    import fleetctl
    return fleetctl


def _safe(fn):
    try:
        return fn()
    except Exception:
        return None  # an unreadable config, log or git error never blocks a spawn


MODE_RE = re.compile(r"(?:^|\s)(?:Mode:|--mode)\s*([a-z-]+)", re.M)
START_RE = re.compile(r"(/[^\s'\"`]+/start-[a-z]+\.md)")


def mode_of(text):
    """The spawn's mode (spec, verify, ...) from its prompt or brief, or from the start file the
    prompt names ("Mode: spec" is written by `fleet start --mode spec`). None when unknown."""
    if not text:
        return None
    m = MODE_RE.search(text)
    if m:
        return m.group(1)
    for path in START_RE.findall(text):
        try:
            with open(path) as f:
                m = MODE_RE.search(f.read(4000))
        except OSError:
            continue
        if m:
            return m.group(1)
    return None


def gate_states(role, ticket, cwd, mode=None):
    """[(gate name, state, message)] for every gate that refuses, in the hook's order. The first
    one is the refusal. `cap` (the rework cap state) comes back too, for consume().

    A tester in spec mode writes or amends the failing tests (the spec session, a Reread's
    amend, a spec dispute). It needs the work pack, not a green build: the verify gates (spec
    green, branch current, size) are for a tester that checks finished work."""
    text = ticket  # every gate reads the ticket as the first id in its text
    spec_session = role == "tester" and mode == "spec"
    out, cap = [], None
    if role == "engineer":
        import fleetjoint
        st = _safe(lambda: fleetjoint.engineer_gate(cwd, text))
        if st:
            out.append(("reread", st, fleetjoint.refusal(st)))
        cap = _safe(lambda: fc().rework_gate(cwd, text))
        if cap and not cap.get("allowed"):
            out.append(("rework-cap", cap, fc().rework_refusal(cap)))
        import fleetrework
        st = _safe(lambda: fleetrework.engineer_gate(cwd, text))
        if st:
            out.append(("rework-gate", st, fleetrework.refusal(st)))
    if role in GATED:
        import fleetspec
        st = None if spec_session else _safe(
            lambda: fleetspec.engineer_gate(cwd, text) if role == "engineer" else fleetspec.tester_gate(cwd, text))
        if st:
            out.append(("spec-first", st, fleetspec.refusal(st, role)))
        import fleetpack
        st = _safe(lambda: fleetpack.spawn_gate(cwd, text, role))
        if st:
            out.append(("plan-first", st, fleetpack.refusal(st, role)))
    if role in ("tester", "reviewer"):
        import fleetprereview
        st = _safe(lambda: fleetprereview.joint_gate(cwd, text, role, mode))
        if st:
            out.append(("prereview", st, fleetprereview.refusal(st)))
    if role == "tester" and not spec_session:
        import fleetsize
        st = _safe(lambda: fleetsize.gate(cwd, text))
        if st:
            out.append(("size-ceiling", st, fleetsize.refusal(st)))
    return out, cap


def check_spawn(role, ticket, cwd=None, via="cli", log=True, text=None):
    """The one decision both spawn paths use.

    role: any fleet role name (engineer, team-engineer, fleet-tester, scan, ...).
    ticket: the ticket id, or None (a spawn with no ticket is never gated).
    Returns {"ok", "role", "ticket", "gate", "message", "cap", "via"}. On a refusal `message` is
    the text both the hook and the lane print, word for word."""
    plain = ROLE_OF.get(str(role or "").split(":")[-1], str(role or ""))
    cwd = os.path.abspath(cwd or os.getcwd())
    res = {"ok": True, "role": plain, "ticket": ticket, "gate": None, "message": None, "cap": None, "via": via}
    if not ticket or plain not in GATED + ("reviewer",):  # the reviewer: the prereview gate only
        return res
    # 5.0: a one-owner ticket has no work pack, spec or prereview record, and `fleet flow` itself decides
    # when each step may run. It names the ticket in FLEET_FLOW for its own lanes only.
    if os.environ.get("FLEET_FLOW") == ticket:
        return res
    # A group fix works on the group branch (a merge, a conflict, a migration order, a spec that
    # breaks only in the merge), not on one ticket's code. The ticket gates (rework rounds, spec
    # first, size) judge one ticket's branch, so they don't apply; the machine gate still does.
    # (2026-12-04: a group needed a merge and a migration rename, and every ticket gate refused it.)
    if plain == "engineer" and mode_of(text) == "group":
        res["gate"] = None
        return res
    try:
        refusals, cap = gate_states(plain, ticket, cwd, mode_of(text))
    except Exception:
        return res
    res["cap"] = cap
    if refusals:
        name, st, msg = refusals[0]
        res.update(ok=False, gate=name, message=msg)
        if log:
            _log(plain, ticket, name, st, via)
    return res


def consume(role, ticket, cwd=None):
    """Use the owner's allowance when the rework cap let this spawn through on one. Call it only
    once the launch is certain (after the machine and budget gates). Returns the allowance id."""
    plain = ROLE_OF.get(str(role or "").split(":")[-1], str(role or ""))
    if plain != "engineer" or not ticket:
        return None
    cap = _safe(lambda: fc().rework_gate(os.path.abspath(cwd or os.getcwd()), ticket))
    if cap and cap.get("allowed") and cap.get("needs_allowance"):
        return _safe(lambda: fc().consume_allowance(cap.get("project"), cap.get("ticket"), cap.get("rounds")))
    return None


def _log(role, ticket, gate, st, via):
    path = os.environ.get("USAGE_PACER_LOG") or os.path.join(fc().STATE_HOME, "pacer-log.jsonl")
    row = {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "role": role,
           "decision": gate, "ticket": ticket, "via": via}
    for k in ("why", "rounds", "cap", "pr"):
        if isinstance(st, dict) and st.get(k) is not None:
            row[k] = st[k]
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(prog="fleetgates")
    ap.add_argument("action", choices=["check", "consume", "selftest"])
    ap.add_argument("--role")
    ap.add_argument("--ticket")
    ap.add_argument("--cwd")
    ap.add_argument("--via", default="cli", choices=["hook", "lane", "cli"])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--brief", help="the spawn's brief or start file; its Mode line decides spec vs verify")
    ap.add_argument("--mode", help="spec, verify, ... (overrides the brief's Mode line)")
    ap.add_argument("--no-log", action="store_true", help="check only: do not write the refusal to the pacer log (a dry run)")
    a = ap.parse_args(argv)
    if a.action == "selftest":
        ok = [True]

        def chk(name, got, want):
            ok[0] &= got == want
            print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
        selftest(chk)
        print("selftest passed" if ok[0] else "selftest FAILED")
        return 0 if ok[0] else 1
    if not a.role:
        ap.error("--role is needed")
    ticket = (a.ticket or "").strip().upper() or None
    if a.action == "consume":
        got = consume(a.role, ticket, a.cwd)
        print(json.dumps({"consumed": got}) if a.json else (f"allowance {got} used" if got else "no allowance used"))
        return 0
    text = f"Mode: {a.mode}" if a.mode else None
    if not text and a.brief:
        try:
            with open(a.brief) as f:
                text = f.read(8000) + "\n" + a.brief
        except OSError:
            text = a.brief
    res = check_spawn(a.role, ticket, a.cwd, via=a.via, log=not a.no_log, text=text)
    out = {k: v for k, v in res.items() if k != "cap"}
    if a.json:
        print(json.dumps(out))
    elif res["ok"]:
        print(f"ok: the gates let this {res['role']} start" + (f" for {ticket}" if ticket else ""))
    if not res["ok"] and not a.json:
        print(res["message"], file=sys.stderr)
    return 0 if res["ok"] else 3


# ---------------------------------------------------------------- selftest
def selftest(check):
    """The same refusal from the hook and from a lane, through both real entry points."""
    check("gates: mode from a Mode line", mode_of("x\n- Mode: spec\ny"), "spec")
    check("gates: a group-fix engineer passes the ticket gates",
          check_spawn("engineer", "ZZ-1", text="- Mode: group\n", log=False)["ok"], True)
    was = os.environ.get("FLEET_FLOW")
    os.environ["FLEET_FLOW"] = "ZZ-1"
    check("gates: a one-owner ticket is gated by its flow, not by the role chain", check_spawn("engineer", "ZZ-1", text="x", log=False)["ok"], True)
    os.environ.pop("FLEET_FLOW")
    if was:
        os.environ["FLEET_FLOW"] = was
    check("gates: mode from --mode", mode_of("fleet start T --role tester --mode verify"), "verify")
    check("gates: card text is not a mode", mode_of("in spec mode, write failing tests"), None)
    import contextlib
    import io
    import shutil
    import subprocess
    import tempfile
    d = tempfile.mkdtemp(prefix="fleetgates-")
    repo = os.path.join(d, "repo")
    os.makedirs(os.path.join(repo, ".plane"))
    subprocess.run(["git", "init", "-q", repo], check=True)
    env = {**os.environ, "PLANE_FLEET_HOME": d, "USAGE_PACER_LOG": os.path.join(d, "pacer-log.jsonl")}
    f = fc()
    old_home = f.STATE_HOME
    try:
        f.STATE_HOME = d
        for m in ("fleetjoint", "fleetrework", "fleetspec", "fleetpack", "fleetsize", "fleetprereview"):
            sys.modules.pop(m, None)
        # plan first on, spec first off: the first engineer needs a passing work pack
        json.dump({"fleet": {"plan_first": {"gates": True}}}, open(os.path.join(repo, ".plane", "config.json"), "w"))
        res = check_spawn("engineer", "GT-1", repo, via="cli", log=False)
        check("gates: no work pack refuses the first engineer", (res["ok"], res["gate"]), (False, "plan-first"))
        check("gates: the refusal names the ticket and the switch",
              ("GT-1" in (res["message"] or ""), "pack-gate-off" in (res["message"] or "")), (True, True))
        check("gates: hook names map to the same role", check_spawn("team-engineer", "GT-1", repo, log=False)["message"],
              res["message"])
        check("gates: a spawn with no ticket is never gated", check_spawn("engineer", None, repo, log=False)["ok"], True)
        check("gates: a reviewer is never gated", check_spawn("reviewer", "GT-1", repo, log=False)["ok"], True)
        # the real hook, fed an Agent call
        hook = os.path.join(HERE, "..", "..", "..", "..", "hooks", "usage-pacer.py")
        hook_msg = None
        if os.path.exists(hook):
            ev = {"tool_name": "Agent", "tool_input": {"subagent_type": "fleet-engineer", "description": "engineer GT-1",
                                                       "prompt": "Ticket GT-1. Slot A. Read your start file first."}}
            h = subprocess.run([sys.executable, hook], input=json.dumps(ev), capture_output=True, text=True, cwd=repo,
                               env={**env, "FLEETCTL_DIR": HERE})
            hook_msg = h.stderr.strip()
            check("gates: the hook refuses (exit 2)", h.returncode, 2)
        # the real lane launcher, dry run, with a codex engineer
        brief = os.path.join(d, "brief.md")
        open(brief, "w").write("Ticket GT-1.\n")
        lane = subprocess.run(["node", os.path.join(HERE, "run-lane.mjs"), "codex", "--model", "gpt-x", "--role", "engineer",
                               "--ticket", "GT-1", "--cwd", repo, "--brief", brief, "--out", os.path.join(d, "lane"),
                               "--dry-run"], capture_output=True, text=True, env=env)
        try:
            lane_gate = json.loads(lane.stdout).get("gate") or {}
        except ValueError:
            lane_gate = {"message": "no JSON: " + lane.stderr[-200:]}
        check("gates: the lane dry run shows the refusal", lane_gate.get("ok"), False)
        check("gates: lane and cli print the same refusal", lane_gate.get("message"), res["message"])
        if hook_msg is not None:
            check("gates: hook and lane print the same refusal", hook_msg, lane_gate.get("message"))
        # a real lane launch is refused before anything runs, exit 77, status refused
        real = subprocess.run(["node", os.path.join(HERE, "run-lane.mjs"), "codex", "--model", "gpt-x", "--role", "engineer",
                               "--ticket", "GT-1", "--cwd", repo, "--brief", brief, "--out", os.path.join(d, "lane2")],
                              capture_output=True, text=True, env=env)
        try:
            rj = json.load(open(os.path.join(d, "lane2", "result.json")))
        except (OSError, ValueError):
            rj = {}
        check("gates: a refused lane exits 77", real.returncode, 77)
        check("gates: its result says refused, with the same message", (rj.get("status"), rj.get("error")),
              ("refused", res["message"]))
        # the switch file lets both through
        open(os.path.join(d, "pack-gate-off"), "w").close()
        check("gates: the switch file opens the gate", check_spawn("engineer", "GT-1", repo, log=False)["ok"], True)
        os.remove(os.path.join(d, "pack-gate-off"))
        # a log row says which path refused it
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            os.environ["USAGE_PACER_LOG"] = os.path.join(d, "cli-log.jsonl")
            try:
                code = main(["check", "--role", "engineer", "--ticket", "GT-1", "--cwd", repo, "--via", "lane"])
            finally:
                os.environ.pop("USAGE_PACER_LOG", None)
        rows = f.read_jsonl(os.path.join(d, "cli-log.jsonl"))
        check("gates: cli check exits 3 and logs the path", (code, rows[-1].get("via") if rows else None, rows[-1].get("decision") if rows else None),
              (3, "lane", "plan-first"))
        selftest_roles(check, d, repo, env)
    finally:
        f.STATE_HOME = old_home
        shutil.rmtree(d, ignore_errors=True)


def selftest_roles(check, d, repo, env):
    """A --dry-run Codex lane for every 4.0 role: its start file is the brief, the prompt carries
    the card and how it reaches Plane, the sandbox is the role's, and the gate answer is shown."""
    import subprocess
    reg = json.load(open(os.path.join(HERE, "..", "references", "executors.json")))
    for role in ("planner", "engineer", "tester", "reviewer", "scanner", "board"):
        ent = reg["roles"][role]
        start = os.path.join(d, f"start-{role}.md")
        subprocess.run([sys.executable, os.path.join(HERE, "fleetstart.py"), "start", "GT-2", "--role", ent["start_role"],
                        "--cwd", repo, "--out", start], capture_output=True, text=True, env=env)
        lane = subprocess.run(["node", os.path.join(HERE, "run-lane.mjs"), "codex", "--model", "gpt-x", "--role", role,
                               "--ticket", "GT-2", "--cwd", repo, "--brief", start, "--out", os.path.join(d, f"lane-{role}"),
                               "--dry-run"], capture_output=True, text=True, env=env)
        try:
            dry = json.loads(lane.stdout)
            prompt = open(dry["prompt"]).read()
        except (ValueError, KeyError, OSError):
            dry, prompt = {}, ""
        card = os.path.realpath(os.path.join(HERE, "..", "..", ent["card"]))
        check(f"lane {role}: dry run on codex with its start file as the brief",
              (lane.returncode, dry.get("startFile"), dry.get("sandbox"), "<!-- fleet start file" in prompt),
              (0, True, ent["sandbox"], True))
        check(f"lane {role}: the start file holds the card", open(card).read().strip().splitlines()[0] in prompt, True)
        check(f"lane {role}: the prompt says how it reaches Plane", ("plane MCP" in prompt, dry.get("plane")), (True, ent["plane"]))
        gate = dry.get("gate") or {}
        want_gate = role not in GATED  # GT-2 has no work pack: the engineer and the spec tester wait for the planner
        check(f"lane {role}: the gate check is shown", (gate.get("ok"), bool(gate.get("message"))), (want_gate, not want_gate))
    rv = open(os.path.join(d, "lane-reviewer", "prompt.md")).read()
    check("lane reviewer: a read-only lane hands its verdict to the PM", "`fleet verdict`" in rv and "The PM records them" in rv, True)
    bad = subprocess.run(["node", os.path.join(HERE, "run-lane.mjs"), "antigravity", "--model", "g", "--role", "board",
                          "--ticket", "GT-2", "--cwd", repo, "--brief", os.path.join(d, "start-board.md"),
                          "--out", os.path.join(d, "lane-bad"), "--dry-run"], capture_output=True, text=True, env=env)
    check("lane board: an executor the role does not list is refused", (bad.returncode, "cannot run the board role" in bad.stderr),
          (2, True))
    # a lane's effort: --effort, else the level's own from the registry, else the CLI's default
    override = os.path.join(d, "executors.json")
    kept = open(override).read() if os.path.exists(override) else None
    alias = reg["executors"]["claude"]["level_aliases"]
    with open(override, "w") as fh:
        json.dump({"executors": {"claude": {"level_effort": {"strong": "medium"}}}}, fh)

    def effort(model, *more):
        r = subprocess.run(["node", os.path.join(HERE, "run-lane.mjs"), "claude", "--model", model, "--role", "scanner", "--ticket", "GT-2",
                            "--cwd", repo, "--brief", os.path.join(d, "start-scanner.md"), "--out", os.path.join(d, "lane-effort"),
                            "--dry-run", *more], capture_output=True, text=True, env=env)
        try:
            argv = json.loads(r.stdout)["argv"]
        except (ValueError, KeyError):
            return r.stderr[-200:]
        return argv[argv.index("--effort") + 1] if "--effort" in argv else None
    check("lane effort: the level's own, by model and by level name", (effort(alias["strong"]), effort("strong")), ("medium", "medium"))
    check("lane effort: --effort wins", effort(alias["strong"], "--effort", "high"), "high")
    check("lane effort: a level without one keeps the CLI's default", effort(alias["light"]), None)
    selftest_leftovers(check, d, repo, env, override)
    selftest_browsers(check, d, repo, env, override)
    selftest_killguard(check, d, repo, env, override)
    if kept is None:
        os.remove(override)
    else:
        open(override, "w").write(kept)


def selftest_browsers(check, d, repo, env, override):
    """A real lane with a stand-in browser in a process group of its own, as a test runner starts it: written down,
    ended when the lane ends, and ended with the lane when memory is critical. A browser outside the lane stays."""
    import signal
    import subprocess
    import time
    if os.name == "nt":
        return
    top = os.path.realpath(d)
    chrome, agy = os.path.join(top, "chrome-headless-shell"), os.path.join(top, "agy-browser")
    with open(chrome, "w") as fh:
        fh.write("#!/bin/sh\nn=0; while [ $n -lt 600 ]; do sleep 0.2; n=$((n+1)); done\n")
    with open(agy, "w") as fh:
        fh.write(f"""#!/bin/sh
case "$*" in *--version*) echo 1.0; exit 0;; *--help*) echo help; exit 0;; esac
cat > /dev/null
"{sys.executable}" -c 'import subprocess,sys,time;print(subprocess.Popen(sys.argv[1:],start_new_session=True,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).pid,flush=True);time.sleep(1.5)' "{chrome}" --headless > "$PIDS" 2> /dev/null &
n=0; while [ $n -lt "$ROUNDS" ]; do sleep 0.2; n=$((n+1)); done
echo '{{"event":"result","result":{{"status":"SUCCESS","response":"done"}}}}'
""")
    for f in (chrome, agy):
        os.chmod(f, 0o755)
    with open(override, "w") as fh:
        json.dump({"executors": {"antigravity": {"binary": agy, "mcp_servers": []}}}, fh)
    home = os.path.join(d, "home")
    stranger = subprocess.Popen([chrome, "--headless"], start_new_session=True)

    def lane(name, **more):
        pids = os.path.join(d, name + ".pids")
        r = subprocess.run(["node", os.path.join(HERE, "run-lane.mjs"), "antigravity", "--model", "claude-x", "--role", "scanner", "--ticket", "GT-2",
                            "--cwd", repo, "--brief", os.path.join(d, "start-scanner.md"), "--out", os.path.join(d, name),
                            "--ignore-resources", "--ignore-budget"], capture_output=True, text=True, timeout=120,
                           env={**env, "HOME": home, "PIDS": pids, "FLEET_BROWSER_LOOK_SEC": "0.2", **more})
        try:
            res, pid = json.load(open(os.path.join(d, name, "result.json"))), int(open(pids).read())
        except (OSError, ValueError) as e:
            return {"error": f"{(r.stderr or r.stdout)[-300:]} {e}"}, r.returncode, None
        for _ in range(20):
            try:
                os.kill(pid, 0)
            except OSError:
                return res, r.returncode, False
            time.sleep(0.1)
        os.kill(pid, signal.SIGKILL)
        return res, r.returncode, True
    try:
        # what started the browser is gone before the lane ends, so by then it hangs under pid 1
        res, code, up = lane("br-own", ROUNDS="15", FLEET_BROWSER_MEMORY="60,0")
        b = res.get("browsers") or {}
        check("lane browsers: its own is written down and ended with the lane", (res.get("status"), code, up, b.get("most_at_once"), b.get("memory_stops")),
              ("completed", 0, False, 1, []))
        cfg = os.path.join(repo, ".plane", "config.json")
        kept = open(cfg).read()
        try:
            c = json.loads(kept)
            c.setdefault("fleet", {})["browsers"] = {"act_gb": 0, "end_on_low_memory": False}
            with open(cfg, "w") as fh:
                json.dump(c, fh)
            res, code, up = lane("br-measure", ROUNDS="25", FLEET_BROWSER_MEMORY="5,2")
            b = res.get("browsers") or {}
            check("lane browsers: end_on_low_memory false lets the lane finish at critical memory, and what it left open is still ended",
                  (res.get("status"), code, up, b.get("most_at_once"), b.get("memory_stops")), ("completed", 0, False, 1, []))
            c["fleet"]["browsers"] = {"act_gb": 0}
            with open(cfg, "w") as fh:
                json.dump(c, fh)
            res, code, up = lane("br-full", ROUNDS="300", FLEET_BROWSER_MEMORY="5,2")
        finally:
            with open(cfg, "w") as fh:
                fh.write(kept)
        check("lane browsers: critical memory stops the lane, and that is no failure",
              (res.get("status"), code, up, res.get("memoryStop"), (res.get("error") or "")[:18]), ("deferred", 75, False, True, "STOPPED FOR MEMORY"))
        check("lane browsers: a browser of nobody's lane is left alone", stranger.poll(), None)
    finally:
        os.killpg(stranger.pid, signal.SIGKILL)
        stranger.wait()


def selftest_killguard(check, d, repo, env, override):
    """Every CLI gets the lane's own pkill, and one real lane shows it: the worker is a fake agy whose pkill
    matches its own server and a stranger's."""
    import signal
    import subprocess
    if os.name == "nt":
        return
    with open(override, "w") as fh:
        json.dump({}, fh)

    def dry(executor, model):
        r = subprocess.run(["node", os.path.join(HERE, "run-lane.mjs"), executor, "--model", model, "--role", "scanner", "--ticket", "GT-2",
                            "--cwd", repo, "--brief", os.path.join(d, "start-scanner.md"), "--out", os.path.join(d, "kill-" + executor), "--dry-run"],
                           capture_output=True, text=True, env=env)
        try:
            return json.loads(r.stdout)["argv"]
        except (ValueError, KeyError):
            return [r.stderr[-200:]]
    a = dry("codex", "gpt-x")
    check("lane kill guard: Codex starts no login shell, and the prompt stays last", ("allow_login_shell=false" in a, a[-1]), (True, "-"))
    a = dry("claude", "strong")
    try:
        cmd = json.loads(a[a.index("--settings") + 1])["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        said = subprocess.run(["sh", "-c", cmd], input='{"tool_input":{"command":"kill -9 -1"}}', capture_output=True, text=True).stdout
        file = open(os.path.join(d, "kill-claude", "lane-env.sh")).read()
    except (ValueError, KeyError, IndexError, OSError) as e:
        said, file = repr(e), ""
    check("lane kill guard: Claude gets the hook and the PATH file", ('"deny"' in said, "core/lane-bin" in file), (True, True))

    tag, pids, agy = f"killguard{os.getpid()}", os.path.join(d, "kill.pids"), os.path.join(d, "agy-kill")
    run = f'"{sys.executable}" -c "import time; time.sleep(60)" {tag} > /dev/null 2>&1 < /dev/null &'
    with open(agy, "w") as fh:
        fh.write(f"""#!/bin/sh
case "$*" in *--version*) echo 1.0; exit 0;; *--help*) echo help; exit 0;; esac
cat > /dev/null
{run}
echo $! > "{pids}"
sleep 1
pkill -f {tag} 2> "{pids}.said"
echo $? >> "{pids}"
sleep 1
kill -0 $(head -1 "{pids}") 2> /dev/null && echo up >> "{pids}" || echo ended >> "{pids}"
echo '{{"event":"result","result":{{"status":"SUCCESS","response":"done"}}}}'
""")
    os.chmod(agy, 0o755)
    with open(override, "w") as fh:
        json.dump({"executors": {"antigravity": {"binary": agy, "mcp_servers": []}}}, fh)
    stranger = int(subprocess.run(["sh", "-c", run + " echo $!"], capture_output=True, text=True,
                                  env={k: v for k, v in env.items() if k != "FLEET_LANE_PID"}).stdout)
    try:
        home = os.path.join(d, "home")      # selftest_leftovers made it, with the lane plugin inside
        r = subprocess.run(["node", os.path.join(HERE, "run-lane.mjs"), "antigravity", "--model", "claude-x", "--role", "scanner", "--ticket", "GT-2",
                            "--cwd", repo, "--brief", os.path.join(d, "start-scanner.md"), "--out", os.path.join(d, "kill-lane"),
                            "--ignore-resources", "--ignore-budget"], capture_output=True, text=True, env={**env, "HOME": home})
        try:
            got = open(pids).read().split()[1:]
            os.kill(stranger, 0)
            got.append(str(stranger) in open(pids + ".said").read())
        except OSError as e:
            got = f"{e} {r.stderr[-300:]}"
        check("lane kill guard: in a real lane pkill ends its own server and leaves a stranger's of the same name", got, ["0", "ended", True])
    finally:
        try:
            os.kill(stranger, signal.SIGKILL)
        except OSError:
            pass


def selftest_leftovers(check, d, repo, env, override):
    """What a lane leaves running is stopped in its own worktree, only listed in the main checkout; a fleet
    script is never touched. The worker is a fake agy that starts two sleepers and ends on its quota, or, for
    the note that names them, ends well: their command holds the words of a rate limit."""
    import shutil
    import signal
    import subprocess
    if os.name == "nt" or not shutil.which("lsof"):
        return
    wt = os.path.join(os.path.realpath(d), "wt")
    git = ["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    subprocess.run([*git, "worktree", "add", "-q", "--detach", wt], check=True)
    deep = os.path.join(os.path.realpath(d), "a-long-folder-name-" * 9, "plane-fleet", "core", "scripts")
    os.makedirs(deep)
    open(os.path.join(deep, "helper.py"), "w").write("import time\ntime.sleep(120)\n")
    open(os.path.join(os.path.realpath(d), "server.py"), "w").write("import time\ntime.sleep(120)\n")
    home = os.path.join(d, "home")
    os.makedirs(os.path.join(home, ".gemini", "config", "plugins"))
    os.symlink(os.path.realpath(os.path.join(HERE, "..", "references", "antigravity-plugin")), os.path.join(home, ".gemini", "config", "plugins", "plane-fleet-lanes"))
    agy = os.path.join(d, "agy")
    with open(agy, "w") as fh:
        fh.write(f"""#!/bin/sh
case "$*" in *--version*) echo 1.0; exit 0;; *--help*) echo help; exit 0;; esac
cat > /dev/null
: > "$PIDS"
for f in "{os.path.realpath(d)}/server.py" "{deep}/helper.py"; do
  nohup "{sys.executable}" "$f" --no-rate-limit > /dev/null 2>&1 < /dev/null &
  echo $! >> "$PIDS"
done
if [ -n "$ENDS_WELL" ]; then echo '{{"event":"result","result":{{"status":"SUCCESS","response":"done"}}}}'; exit 0; fi
echo '{{"event":"result","result":{{"status":"ERROR","response":"half a report","error":"Third-party quota reached. Resets in 158h15m25s."}}}}'
""")
    os.chmod(agy, 0o755)
    with open(override, "w") as fh:
        json.dump({"executors": {"antigravity": {"binary": agy, "mcp_servers": []}}}, fh)

    def alive(pid):
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def lane(name, cwd, **more):
        pids = os.path.join(d, name + ".pids")
        r = subprocess.run(["node", os.path.join(HERE, "run-lane.mjs"), "antigravity", "--model", "claude-x", "--role", "scanner", "--ticket", "GT-2",
                            "--cwd", cwd, "--brief", os.path.join(d, "start-scanner.md"), "--out", os.path.join(d, name),
                            "--ignore-resources", "--ignore-budget"], capture_output=True, text=True, env={**env, "HOME": home, "PIDS": pids, **more})
        try:
            res = json.load(open(os.path.join(d, name, "result.json")))
            server, helper = [int(x) for x in open(pids).read().split()]
        except (OSError, ValueError) as e:
            return {"error": f"{(r.stderr or r.stdout)[-300:]} {e}"}, (None, None)
        up = (alive(server), alive(helper))
        for pid in (server, helper):
            if alive(pid):
                os.kill(pid, signal.SIGKILL)
        return res, up
    res, up = lane("left-own", wt)
    check("lane leftovers: its server is stopped in its own worktree, a fleet script is not", up, (False, True))
    check("lane leftovers: the result names what was stopped", (len(res.get("stoppedLeftovers") or []), res.get("leftovers")), (1, []))
    check("lane quota: the reason is the quota, not a missing message", (res.get("error") or "")[:40], "out of quota: Third-party quota reached.")
    res, up = lane("left-main", os.path.realpath(repo))
    check("lane leftovers: in the main checkout they are only listed", (up, len(res.get("leftovers") or []), res.get("stoppedLeftovers")),
          ((True, True), 1, []))
    for name, cwd in (("well-own", wt), ("well-main", os.path.realpath(repo))):
        res, up = lane(name, cwd, ENDS_WELL="1")
        noted = "--no-rate-limit" in open(os.path.join(d, name, "stderr.log")).read()
        check(f"lane rate limit: the runner's own note about what was left is not one ({name})", (res.get("status"), noted, res.get("rateLimited")),
              ("completed", True, False))


if __name__ == "__main__":
    sys.exit(main())
