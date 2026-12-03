#!/usr/bin/env python3
"""
usage-pacer: PreToolUse hook on the Agent tool (Claude Code). Gates spawns of fleet roles on
the Claude budget. It is the Claude half of the fleet's per-executor pacer: the rules (hard
stop, pace allowance, stale meter, switch files) live in fleetctl.py, which the fleet command also
asks before it starts a Codex or opencode lane. Same thresholds for every executor.

Meter: the file named by budget.executors.claude.status_file (a statusline relay that writes
the harness's rate_limits.five_hour block). No meter configured -> no judgement.

  1. Hard stop at hard_stop_pct (default 95): no new fleet session.
  2. Pace: no faster than the window elapses plus pace_allowance_pct (default 20).

Blocking = exit 2 with the reason on stderr. Decisions go to pacer-log.jsonl in
PLANE_FLEET_HOME (default ~/.config/plane-fleet), or budget.executors.claude.pacer_log.

It also holds a spawn the machine cannot carry (fleetres.py, any OS): an engineer or tester
needs the resource gate ok or tight with room for one more heavy session; other fleet roles are
held only when it is critical. Switch file: resources-off.

Rework cap (2.14): an engineer spawn whose prompt names a ticket (the first PROJ-N in it) that
already has fleet.test_rounds_max failed test rounds (default 2) is refused until the owner
allows one more with `fleet rounds allow`. The allowance is used only when the spawn goes ahead.
Switch file: rework-cap-off. 2026-11: the cap was text in the PM skill and one ticket still had
10 rework sessions, so the tool enforces it. An unreadable log or config never blocks a spawn.

Size ceiling (3.1): when fleet.size.enforce is on, a first tester spawn for a ticket whose open PR
is over the ceiling (fleetsize.py) is refused until the ticket is split or the owner allows it with
`fleet size allow`. A retest is never gated. Switch file: size-gate-off.

Spec first (3.2): when fleet.trials.spec_first is on, a ticket's first engineer needs the
tester's spec mark and no open owner question, and a tester after the build needs a green spec
run at the branch head, the spec files untouched and the branch current with its base
(fleetspec.py). Switch file: spec-gate-off.

Rework gates (3.3): when fleet.rework.gates is on, the first engineer of a ticket needs a path
list, and a rework engineer needs a reviewer and a tester verdict at the same head with a finding
the ticket asked for, and no ticket gets an engineer after fleet.rework.hard_max failed rounds
(fleetrework.py). Switch files: rework-gates-off, rework-hard-off.

Plan first (4.0): when fleet.plan_first.gates is on, the spec tester (a tester before any engineer,
with no spec mark yet) needs a passing `fleet pack check`; with spec first off, the first engineer
needs it instead (fleetpack.py). Switch file: pack-gate-off.

Joint check (4.0): when fleet.joint_check.gates is on, after fleet.joint_check.reread_after failed
joint checks (default 2) the engineer is refused until the planner's Reread is recorded with
`fleet pack reread` (fleetjoint.py). The Reread lets one round past the rounds cap. Switch file:
reread-gate-off.

Every error inside the hook allows the spawn: a broken gate must not stop the fleet.

Switch files in PLANE_FLEET_HOME: pacer-off / pacer-off-claude (no gate), pace-off /
pace-off-claude (hard stop only). Thresholds: the registry's budget block, overridden in
PLANE_FLEET_HOME/budget.json.
"""
import json, os, sys, time, datetime

HERE = os.path.dirname(os.path.realpath(__file__))
STATE_HOME = os.environ.get("PLANE_FLEET_HOME") or os.path.expanduser("~/.config/plane-fleet")
# A general-purpose spawn is a fleet role when its prompt names the role file (old names: before 2.0).
FLEET = {"engineering/engineer/role.md": "team-engineer", "engineering/tester/role.md": "team-tester",
         "core/planner/skills/write-ticket.md": "team-ticket-writer",
         "team-engineer": "team-engineer", "team-tester": "team-tester", "team-ticket-writer": "team-ticket-writer",
         # a start file from `fleet start` names the role too
         "start-engineer.md": "team-engineer", "start-tester.md": "team-tester"}
# Agent types spawned by subagent_type; logged under the role they run so history stays comparable.
FLEET_AGENTS = {"fleet-engineer": "team-engineer", "fleet-tester": "team-tester", "fleet-reviewer": "fleet-reviewer",
                "fleet-planner": "fleet-planner", "fleet-board": "fleet-board", "fleet-plane": "fleet-board",
                "fleet-scanner": "fleet-scanner"}
LANES_DIRS = [d for d in (
    os.environ.get("FLEETCTL_DIR"),
    os.path.join(HERE, "..", "skills", "plane-fleet", "core", "scripts"),
) if d]


def hhmm(epoch):
    return datetime.datetime.fromtimestamp(epoch).astimezone().strftime("%H:%M %Z")


def log(path, row):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass


def resources_hold(role):
    """A reason to hold this spawn on machine resources, or None."""
    if os.path.exists(os.path.join(STATE_HOME, "resources-off")):
        return None
    try:
        sys.path[:0] = LANES_DIRS
        import fleetres  # noqa
        cfg, paths, wdirs = fleetres.context(os.getcwd())
        sample = fleetres.probe(paths, top_n=8)
        gate = fleetres.judge(sample, cfg, wdirs)
    except Exception:
        return None  # no probe available: the PM's own sweep still runs
    heavy = role in ("team-engineer", "team-tester")
    if fleetres.admit(gate, heavy):
        return None
    hogs = "; ".join(f"{h['name']} {h['mem_gb']} GB ({h.get('fix', 'find its owner')})" for h in gate["hogs"] if not h["fleet"])
    return (f"resource gate: machine is {gate['level'].upper()} ({fleetres.summary_line(sample, gate)}). Do not start a new "
            f"{role} session. " + ("; ".join(gate["reasons"]) + ". ") +
            (f"Biggest non-fleet processes: {hogs}. " if hogs else "") +
            "Run `fleet resources`, apply the safe fixes, sweep leftovers, and let running sessions finish. "
            "Park this spawn with `fleet queue add --ticket <T> --role <engineer|tester> --slot <S> --brief <file>` "
            "(save the brief to a file first) and send it when `fleet queue next` prints it. "
            f"Override once only on the owner's word: touch {STATE_HOME}/resources-off.")


def rework_state(role, tool_input):
    """The round state when this engineer spawn would pass the rework cap, else None."""
    if role != "team-engineer":
        return None
    try:
        sys.path[:0] = LANES_DIRS
        import fleetctl  # noqa
        text = tool_input.get("prompt") if isinstance(tool_input.get("prompt"), str) else json.dumps(tool_input)
        return fleetctl.rework_gate(os.getcwd(), text)
    except Exception:
        return None  # unreadable log or config: never block on it


def size_state(role, tool_input):
    """The size state when this first tester spawn would test a PR over the ceiling, else None."""
    if role != "team-tester":
        return None
    try:
        sys.path[:0] = LANES_DIRS
        import fleetsize  # noqa
        text = tool_input.get("prompt") if isinstance(tool_input.get("prompt"), str) else json.dumps(tool_input)
        return fleetsize.gate(os.getcwd(), text)
    except Exception:
        return None  # no gh, no PR, unreadable config: never block on it


def spec_state(role, tool_input):
    """Tests first (fleetspec.py): the refusal for this engineer or tester spawn, else None."""
    if role not in ("team-engineer", "team-tester"):
        return None
    try:
        sys.path[:0] = LANES_DIRS
        import fleetspec  # noqa
        text = tool_input.get("prompt") if isinstance(tool_input.get("prompt"), str) else json.dumps(tool_input)
        st = fleetspec.engineer_gate(os.getcwd(), text) if role == "team-engineer" else fleetspec.tester_gate(os.getcwd(), text)
        return (st, "engineer" if role == "team-engineer" else "tester") if st else None
    except Exception:
        return None  # an unreadable config or git error never blocks a spawn


def rework_gate_state(role, tool_input):
    """Rework gates (fleetrework.py): the refusal for this engineer spawn, else None."""
    if role != "team-engineer":
        return None
    try:
        sys.path[:0] = LANES_DIRS
        import fleetrework  # noqa
        text = tool_input.get("prompt") if isinstance(tool_input.get("prompt"), str) else json.dumps(tool_input)
        return fleetrework.engineer_gate(os.getcwd(), text)
    except Exception:
        return None  # an unreadable config or state never blocks a spawn


def pack_state(role, tool_input):
    """Plan first (fleetpack.py): the refusal for a spec tester or first engineer with no work pack, else None."""
    if role not in ("team-engineer", "team-tester"):
        return None
    try:
        sys.path[:0] = LANES_DIRS
        import fleetpack  # noqa
        text = tool_input.get("prompt") if isinstance(tool_input.get("prompt"), str) else json.dumps(tool_input)
        who = "engineer" if role == "team-engineer" else "tester"
        st = fleetpack.spawn_gate(os.getcwd(), text, who)
        return (st, who) if st else None
    except Exception:
        return None  # an unreadable config or pack never blocks a spawn


def reread_state(role, tool_input):
    """Joint check (fleetjoint.py): the refusal for an engineer that must wait for a Reread, else None."""
    if role != "team-engineer":
        return None
    try:
        sys.path[:0] = LANES_DIRS
        import fleetjoint  # noqa
        text = tool_input.get("prompt") if isinstance(tool_input.get("prompt"), str) else json.dumps(tool_input)
        return fleetjoint.engineer_gate(os.getcwd(), text)
    except Exception:
        return None


def main():
    try:
        event = json.load(sys.stdin)
        tool_input = event.get("tool_input", {}) or {}
        prompt = json.dumps(tool_input)
        # a plugin install names agents <plugin>:<section>:<agent>
        role = FLEET_AGENTS.get(str(tool_input.get("subagent_type", "")).split(":")[-1]) \
            or next((v for k, v in FLEET.items() if k in prompt), None)
    except Exception:
        return 0
    if not role:
        return 0
    try:
        # 4.0: the Reread comes before the rounds cap, so the refusal at the cap names the Reread
        rr = reread_state(role, tool_input)
        if rr:
            import fleetjoint  # noqa (loaded by reread_state)
            log(os.environ.get("USAGE_PACER_LOG") or os.path.join(STATE_HOME, "pacer-log.jsonl"),
                {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "role": role, "decision": "reread",
                 "ticket": rr.get("ticket"), "why": rr.get("why")})
            print(fleetjoint.refusal(rr), file=sys.stderr)
            return 2
        cap = rework_state(role, tool_input)
        if cap and not cap.get("allowed"):
            import fleetctl  # noqa (loaded by rework_state)
            log(os.environ.get("USAGE_PACER_LOG") or os.path.join(STATE_HOME, "pacer-log.jsonl"),
                {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "role": role, "decision": "rework-cap",
                 "ticket": cap.get("ticket"), "rounds": cap.get("rounds"), "cap": cap.get("cap")})
            print(fleetctl.rework_refusal(cap), file=sys.stderr)
            return 2
        gate = rework_gate_state(role, tool_input)
        if gate:
            import fleetrework  # noqa (loaded by rework_gate_state)
            log(os.environ.get("USAGE_PACER_LOG") or os.path.join(STATE_HOME, "pacer-log.jsonl"),
                {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "role": role, "decision": "rework-gate",
                 "ticket": gate.get("ticket"), "why": gate.get("why")})
            print(fleetrework.refusal(gate), file=sys.stderr)
            return 2
        spec = spec_state(role, tool_input)
        if spec:
            import fleetspec  # noqa (loaded by spec_state)
            log(os.environ.get("USAGE_PACER_LOG") or os.path.join(STATE_HOME, "pacer-log.jsonl"),
                {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "role": role, "decision": "spec-first",
                 "ticket": spec[0].get("ticket"), "why": spec[0].get("why")})
            print(fleetspec.refusal(*spec), file=sys.stderr)
            return 2
        pack = pack_state(role, tool_input)
        if pack:
            import fleetpack  # noqa (loaded by pack_state)
            log(os.environ.get("USAGE_PACER_LOG") or os.path.join(STATE_HOME, "pacer-log.jsonl"),
                {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "role": role, "decision": "plan-first",
                 "ticket": pack[0].get("ticket"), "why": pack[0].get("why")})
            print(fleetpack.refusal(*pack), file=sys.stderr)
            return 2
        size = size_state(role, tool_input)
        if size:
            import fleetsize  # noqa (loaded by size_state)
            log(os.environ.get("USAGE_PACER_LOG") or os.path.join(STATE_HOME, "pacer-log.jsonl"),
                {"ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "role": role, "decision": "size-ceiling",
                 "ticket": size.get("ticket"), "pr": size.get("pr"), "why": size.get("why")})
            print(fleetsize.refusal(size), file=sys.stderr)
            return 2
        code = gates(role)
        if code == 0 and cap and cap.get("needs_allowance"):
            import fleetctl  # noqa
            fleetctl.consume_allowance(cap.get("project"), cap.get("ticket"), cap.get("rounds"))
        return code
    except Exception:
        return 0  # fail open


def gates(role):
    held = resources_hold(role)
    if held:
        print(held, file=sys.stderr)
        return 2
    now = time.time()
    try:
        sys.path[:0] = LANES_DIRS
        import fleetctl  # noqa
        reg = fleetctl.load_registry(os.getcwd())
        check = fleetctl.budget_check(reg, "claude", now)
        line = fleetctl.budget_line(reg)
        log_path = os.environ.get("USAGE_PACER_LOG") or fleetctl.X(
            fleetctl.budget_cfg(reg, "claude").get("pacer_log") or os.path.join(STATE_HOME, "pacer-log.jsonl"))
    except Exception:
        return 0  # no pacer available: the skill's own budget rules still apply
    row = {"ts": datetime.datetime.utcnow().isoformat() + "Z", "role": role, "used": check.get("used_pct"),
           "resets_at": check.get("resets_at"), "note": check.get("note")}
    if check["used_pct"] is None and check["state"] == "ok":
        return 0  # unknown meter: no judgement
    portable = (" Portable work (engineers, scans) can go to a Codex or opencode lane instead: "
                "`fleet pick` only offers executors with budget.") if role == "team-engineer" else ""
    tail = f" Budget: {line}." if line else ""
    if check["state"] == "stop":
        row["decision"] = "hard-stop"
        log(log_path, row)
        print(f"usage-pacer: Claude 5-hour usage is {check['used_pct']:.0f}% (hard stop). Resets at "
              f"{hhmm(check['resume_at'] or check['resets_at'])}. Do not start a new {role} Claude session. Land what "
              f"is verified, keep the resume note current, and pick up after the reset.{portable}{tail}", file=sys.stderr)
        return 2
    if check["state"] == "hold":
        row["decision"] = "ahead-of-pace" if "pace" in (check.get("note") or "") else "hold"
        log(log_path, row)
        used = f"{check['used_pct']:.0f}% used" if check.get("used_pct") is not None else "held"
        print(f"usage-pacer: Claude {used} ({check.get('note')}). Hold new {role} Claude sessions until about "
              f"{hhmm(check['resume_at'])}. Meanwhile keep merging, testing what is open and writing the board: "
              f"those cost little.{portable}{tail}", file=sys.stderr)
        return 2
    row["decision"] = "allow"
    log(log_path, row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
