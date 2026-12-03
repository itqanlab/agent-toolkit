#!/usr/bin/env python3
"""
agent-end: SubagentStop hook (Claude Code). When any subagent in a fleet repo stops, sweep the
leftovers of every agent that has really ended: its Nx daemons, one per worktree.

2026-12-03, one project: ended agents left their Nx daemons running, seven at once, and the PM
found them only by reading agent-live.sh output. "Ended" is strict (fleetproc.ended_tickets):
the agent's turn finished at least 5 minutes ago and no process with its ticket id is alive.
A just-stopped agent is swept on a later stop, so a turn that ends while it waits on a
watcher is never touched. Watchers are never stopped here; `fleet agent-end <TICKET>` does that.

Runs only when the repo has a fleet config, and not when fleet.agent_end_hook is false. The
sweep runs detached so the hook returns at once; its output goes to
<PLANE_FLEET_HOME>/agent-end.log. Prints nothing and never fails the session.
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "skills", "plane-fleet", "core", "scripts"))


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:
        return 0
    cwd = event.get("cwd") or os.getcwd()
    try:
        sys.path.insert(0, SCRIPTS)
        import fleetctl
        cfg = fleetctl.project_config(cwd) or {}
    except Exception:
        return 0
    fleet = cfg.get("fleet")
    if not isinstance(fleet, dict) or fleet.get("agent_end_hook") is False:
        return 0
    home = os.environ.get("PLANE_FLEET_HOME") or os.path.expanduser("~/.config/plane-fleet")
    try:
        os.makedirs(home, exist_ok=True)
        log = open(os.path.join(home, "agent-end.log"), "a")
        subprocess.Popen([sys.executable, os.path.join(SCRIPTS, "fleetproc.py"), "--ended", "--quiet", "--cwd", cwd],
                         stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
