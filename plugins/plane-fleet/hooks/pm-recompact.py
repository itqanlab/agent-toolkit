#!/usr/bin/env python3
"""
pm-recompact: SessionStart hook (matcher "compact", Claude Code). Puts a PM session back on its
feet right after it compacts.

The PM's context grows about 1.3k tokens a call: a median 177k early in a session, 650k by call
400, and calls over 400k were 48% of PM spend (measured 2026-10-25). Starting the PM with
`claude --autocompact 300k` keeps it near 300k, but a compaction summary is lossy. This hook
adds the real fleet state (`fleet status`) and the PM's few hard rules to the compacted
context, so the PM continues from facts instead of from the summary.

It acts only in a PM session: one started by `fleet pm` (FLEET_PM=1), or one that did a PM's work: the
user ran the fleet command, or the session itself spawned a fleet engineer or tester or drove the flow.
Reading or naming the PM's files is not enough. (2026-12-23: a session that was reviewing the fleet
compacted, and this hook told it that it was the PM and handed it the PM's rules.)
Anything it prints on stdout becomes context; it prints nothing elsewhere and never fails the session.
"""
import json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.realpath(__file__))
FLEET = os.path.normpath(os.path.join(HERE, "..", "skills", "plane-fleet"))
TYPED = re.compile(r"(?m)^\s*/(?:plane-fleet(?::plane-fleet)?\s+run|team-pm)\b")        # old name: sessions from before 2.0
COMMAND = re.compile(r"<command-name>/(?:plane-fleet(?::plane-fleet)?|team-pm)</command-name>")
ARGS_RUN = re.compile(r"<command-args>\s*run\b")
SPAWNED = re.compile(r"(?:^|:)fleet-(?:engineer|tester)$")
# A command that is run, not one that is named in a file being written: heredoc bodies are cut out first.
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?^\s*\2\s*$", re.S | re.M)
DROVE = re.compile(r"(?:^|[;&|(]|\n)\s*(?:[A-Z_]+=\S+\s+)*[\"']?(?:[\w./~$-]*/)?fleet[\"']?\s+(?:flow\s+(?:start|wait|decide|accept)|land)\s+[\w-]")
SCAN_BYTES = 64 * 1024 * 1024

RULES = """\
You are the fleet PM, and this session was just compacted. The summary above is lossy; the state below is current.
- PM rules no longer in your context: read {fleet}/core/pm/role.md. It is short.
- Ticket states come from Plane, the flow from `{fleet}/core/scripts/fleet flow show`, open owner questions from
  `fleet questions list`. Never from the summary.
- You never read product code, run builds or tests, or merge by hand. Wait only inside `fleet flow wait`.
- A `held work` line below is answered this turn.
"""
LINE_MAX = 400


def pm_act(line):
    """True when one transcript line is a PM's own act: the user's typed command, or a spawn or flow call."""
    try:
        d = json.loads(line)
    except ValueError:
        return False
    if d.get("isSidechain") or d.get("isCompactSummary") or d.get("isMeta"):
        return False
    content = (d.get("message") or {}).get("content")
    if d.get("type") == "user":
        texts = [content] if isinstance(content, str) else [x.get("text") or "" for x in content or [] if x.get("type") == "text"]
        return any(TYPED.search(t) or (COMMAND.search(t) and ("team-pm" in t or ARGS_RUN.search(t))) for t in texts if len(t) < 4000)
    if d.get("type") != "assistant" or not isinstance(content, list):
        return False
    for x in content:
        i = x.get("input") or {}
        if x.get("type") == "tool_use" and (
                (x.get("name") in ("Agent", "Task") and SPAWNED.search(str(i.get("subagent_type") or "")))
                or (x.get("name") == "Bash" and DROVE.search(HEREDOC.sub("", str(i.get("command") or ""))))):
            return True
    return False


def is_pm_session(transcript, env=None):
    """True for a session that is the PM. Reads at most SCAN_BYTES."""
    if (env if env is not None else os.environ).get("FLEET_PM") == "1":
        return True
    if not transcript or not os.path.exists(transcript):
        return False
    read = 0
    with open(transcript, errors="replace") as f:
        for line in f:
            read += len(line)
            if ("fleet" in line or "team-pm" in line) and pm_act(line):
                return True
            if read > SCAN_BYTES:
                return False
    return False


def selftest(check):
    import tempfile
    tool = lambda name, **i: json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": i}]}})
    said = lambda t, **k: json.dumps({"type": "user", "message": {"content": t}, **k})
    check("recompact: the PM drives the flow", pm_act(tool("Bash", command="cd app && /x/core/scripts/fleet flow wait --timeout 60")), True)
    check("recompact: the PM lands", pm_act(tool("Bash", command="fleet land AB-1")), True)
    check("recompact: the PM spawns an engineer", pm_act(tool("Agent", subagent_type="plane-fleet:engineering:fleet-engineer")), True)
    check("recompact: the user ran the fleet", pm_act(said("/plane-fleet run")), True)
    check("recompact: writing a file that names the command is not driving it",
          pm_act(tool("Bash", command="cat > a.md <<'EOF'\nfleet flow start AB-1\nEOF\nls")), False)
    check("recompact: reading the PM's rules is not being the PM", pm_act(tool("Bash", command="cat core/pm/role.md; grep -n 'fleet flow start' x")), False)
    check("recompact: a summary that quotes the command does not count", pm_act(said("/plane-fleet run", isCompactSummary=True)), False)
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl") as f:
        f.write(said("review the fleet, core/pm/role.md") + "\n")
        f.flush()
        check("recompact: a review session is not the PM, one started by fleet pm is",
              (is_pm_session(f.name, {}), is_pm_session(f.name, {"FLEET_PM": "1"})), (False, True))


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:
        return 0
    if event.get("source") not in (None, "compact") or not is_pm_session(event.get("transcript_path")):
        return 0
    status = ""
    try:
        r = subprocess.run([os.path.join(FLEET, "core", "scripts", "fleet"), "status"],
                           cwd=event.get("cwd") or os.getcwd(), capture_output=True, text=True, timeout=50)
        status = "\n".join(l[:LINE_MAX] for l in r.stdout.strip().splitlines()) or ("status failed: " + r.stderr.strip()[-300:])
    except Exception as e:
        status = f"status failed: {e}"
    print(RULES.format(fleet=FLEET) + "\n" + status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
