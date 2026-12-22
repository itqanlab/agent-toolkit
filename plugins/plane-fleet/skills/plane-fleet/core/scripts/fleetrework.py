#!/usr/bin/env python3
"""fleet paths / fleet verdict: rework rounds only for findings the ticket asked for.

  fleet paths set  <T> --path "file:line what" [--path ...] | --from FILE
                                       every entry point the ticket's rule must hold on, before the build
  fleet paths none <T> --reason "..."  the ticket is not a rule over many paths
  fleet paths add  <T> --path "..." --found-by reviewer|tester
                                       a path the list missed (round 1 only blocks on it)
  fleet paths show <T>

  fleet verdict <T> --role reviewer|tester --head SHA (--pass | --finding "P2 diff: text" ...)
                [--executor E --model M]       who ran the check; the joint check reports it
  fleet verdict --from-result <out>/result.json  a read-only lane's report: record the `fleet verdict`
                                       lines it ends with, with its executor and model (once per head)
      Tags: diff (this diff added it), case:N (a spec or case-list case), ticket:"<sentence>"
      (a keep/never/only sentence of the ticket, quoted), path:N (item N of the path list),
      newpath (a path the list does not have), demo (a visible difference from the approved demo
      that no ruling waives), other.
      Blocking: any P1; a P2 tagged diff, case, ticket, path or demo; a P2 tagged newpath in round 1
      only. Everything else is a follow-up, written to followups-<project>.jsonl for the board.
      Exit 3 when something blocks, 0 when it passes.

  fleet rework check <T> [--json]      what the spawn hook says for the next engineer of T
  fleet rework show  <T>               the verdicts recorded for T

Why (2026-12-03, hlmna-sys run 11-30..12-02): 37 tickets, 3 merged, $1,374, 54 failed checks.
34 came from the reviewer and 18 from the tester, run one after the other, each sending the PR
back on its own list. Most heavy tickets were one rule over many paths (tenant, permission key,
carrier 403, refund), and each round found the next path. Rounds were also spent on P3s, a
missing test, a fault on base and a case the PM later overruled, against the stop rule in the
brief checklist, which is text. The round cap held twice and then owner allowances banked up:
HLMNA-1730 ran 8 rounds with a cap of 2. Text rules failed; these gates are in the spawn hook.

Gates, in the spawn hook (usage-pacer.py), when fleet.rework.gates is on:
- the first engineer of a ticket needs a path list or `paths none`;
- any later engineer (a rework) needs, at the newest checked head, a reviewer and a tester
  verdict (fleet.rework.require_both, default on; a P1 alone is enough) with at least one
  blocking finding;
- no engineer after fleet.rework.hard_max failed rounds (default 3, so two reworks at most). No allowance passes it:
  split the ticket. Switch file, on the owner's word only: rework-hard-off.
A ticket that had an engineer before the gates turned on is gated from its next verdict on;
the hard limit counts its logged failed rounds at once.
Plane is MCP only, so everything here is the fleet's local state. Standard library only.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FINDING_RE = re.compile(r'^\s*(P[0-3])\s+(diff|case:\s*\S+|ticket:\s*".+?"|path:\s*\d+|newpath|demo|other)\s*:\s*(.+)$', re.I | re.S)
ROLES = ("reviewer", "tester")
HARD_MAX = 3


def fleetctl():
    sys.path.insert(0, HERE)
    import fleetctl as fc
    return fc


def cfg_of(fc, cwd):
    try:
        return (fc.project_config(cwd).get("fleet") or {}).get("rework") or {}
    except Exception:
        return {}


def gates_on(cfg):
    return bool(cfg.get("gates"))


# ---------------------------------------------------------------- state
def rows(fc, kind, project, ticket):
    return [r for r in fc.read_jsonl(fc.state_file(kind, project)) if r.get("ticket") == ticket]


def path_list(prows):
    """(decided, items, none_reason). items keep their order; ids are 1-based positions."""
    items, none, decided = [], None, False
    for r in prows:
        k = r.get("kind")
        if k == "set":
            items, none, decided = list(r.get("paths") or []), None, True
        elif k == "add":
            items += [p for p in r.get("paths") or [] if p not in items]
            decided = True
        elif k == "none":
            none, decided = r.get("reason"), True
    return decided, items, none


def parse_finding(text):
    """{'sev','tag','text'} or None when the line does not follow the format."""
    m = FINDING_RE.match(text or "")
    if not m:
        return None
    tag = re.sub(r"\s+", "", m.group(2).split(":")[0].lower()) if not m.group(2).lower().startswith("ticket") else "ticket"
    return {"sev": m.group(1).upper(), "tag": tag, "ref": m.group(2).strip(), "text": m.group(3).strip()}


def rounds_done(vrows):
    """Rework rounds so far: distinct heads that had a blocking verdict. A short and a full sha of
    one commit are one head (2026-12-05: HLMNA-1861's reviewer wrote 12 chars, its tester 40, and
    two rounds counted as three, so the hard limit refused a legal engineer)."""
    heads = []
    for r in vrows:
        h = r.get("head")
        if r.get("blocking") and not any(h == k or same_sha(h, k) for k in heads):
            heads.append(h)
    return len(heads)


def blocks(f, round_no, list_size):
    """True when this finding may send the PR back. round_no is 1 for the first check."""
    if f["sev"] == "P1":
        return True
    if f["sev"] != "P2":
        return False
    if f["tag"] in ("diff", "case", "ticket", "demo"):
        return True
    if f["tag"] == "path":
        n = int(re.sub(r"\D", "", f["ref"]) or 0)
        return 1 <= n <= list_size
    if f["tag"] == "newpath":
        return round_no == 1
    return False


def head_verdicts(vrows):
    """The newest checked head and its verdict rows (last row per role)."""
    if not vrows:
        return None, {}
    head = vrows[-1].get("head")
    by = {}
    for r in vrows:
        if r.get("head") == head or same_sha(r.get("head"), head):  # short and full sha: one head
            by[r.get("role")] = r
    return head, by


# ---------------------------------------------------------------- gates
def engineer_gate(cwd, text):
    """For the spawn hook: {'ticket','why'} when this engineer spawn must not start, else None."""
    fc = fleetctl()
    if os.path.exists(os.path.join(fc.STATE_HOME, "rework-gates-off")):
        return None
    cfg = cfg_of(fc, cwd)
    if not gates_on(cfg):
        return None
    ticket = fc.ticket_in(text)
    if not ticket:
        return None
    reg = fc.load_registry(cwd)
    project = reg.get("_project")
    st = judge(fc, cfg, project, ticket, fc.load_rows(reg))
    if st and ("verdict yet" in st["why"] or "nothing blocking" in st["why"]) and behind_only(cwd, ticket):
        return None  # a develop-merge round: the tester cannot check until develop is in (2026-12-05: HLMNA-1865),
        # and a passed branch that conflicts with develop needs one merge round before it can land (2026-12-13: HLMNA-2048)
    return st


def behind_only(cwd, ticket):
    """True when the spec-first tester gate refuses this ticket only because the branch is behind
    its base. Then no tester verdict can come until an engineer merges the base in, and the two
    gates would wait on each other."""
    try:
        import fleetspec
        t = fleetspec.tester_gate(cwd, ticket)
    except Exception:
        return False
    parts = [x for x in ((t or {}).get("why") or "").split("; ") if x]
    return bool(parts) and all(x.startswith("the branch is behind origin/") for x in parts)


def judge(fc, cfg, project, ticket, log_rows):
    started = any(r.get("ticket") == ticket and r.get("role") == "engineer" and r.get("type", "spawn") == "spawn"
                  for r in log_rows)
    vrows = rows(fc, "verdict", project, ticket)
    if not started:
        decided, _, _ = path_list(rows(fc, "paths", project, ticket))
        if not decided:
            return {"ticket": ticket, "why": (f"no path list. Before the build, list every entry point the ticket's rule must hold "
                                              f"on: fleet paths set {ticket} --path \"file:line what\" ... (a scanner greps them), "
                                              f"or fleet paths none {ticket} --reason \"...\" when it is one place")}
        return None
    hard = int(cfg.get("hard_max", HARD_MAX) or 0)
    # failed rounds in the outcome log count too, so a ticket from before the gates is held as well
    done = max(rounds_done(vrows), fc.failed_rounds(log_rows, ticket, project))
    if hard and done >= hard and not os.path.exists(os.path.join(fc.STATE_HOME, "rework-hard-off")):
        return {"ticket": ticket, "why": (f"{done} failed rounds, the hard limit is {hard} (fleet.rework.hard_max). No allowance "
                                          f"passes it. Merge what holds and file the open findings as a follow-up ticket, or "
                                          f"send the ticket to the planner to split")}
    if not vrows:
        return None  # in flight before the gates: gated from its first verdict on
    head, by = head_verdicts(vrows)
    blocking = [f for r in by.values() for f in r.get("blocking") or []]
    p1 = any(f.get("sev") == "P1" for f in blocking)
    if cfg.get("require_both", True) and not p1:
        missing = [x for x in ROLES if x not in by]
        if missing:
            return {"ticket": ticket, "why": (f"head {str(head)[:9]} has no {' or '.join(missing)} verdict yet. The engineer gets one "
                                              f"combined list per round: run the reviewer and the tester on the same head and "
                                              f"record both with fleet verdict")}
    if not blocking:
        return {"ticket": ticket, "why": (f"nothing blocking at head {str(head)[:9]}: every finding is a follow-up. Merge it and "
                                          f"file the follow-ups (fleet rework show {ticket})")}
    return None


def prereview_only(fc, cwd, project, ticket, role, head):
    """True when this head has a prereview row and no lane of this role was spawned on the ticket
    after it, so a verdict at this head would be the prereview's findings."""
    pre = [r for r in fc.read_jsonl(fc.state_file("prereview", project))
           if r.get("ticket") == ticket and same_sha(r.get("head"), head)]
    if not pre:
        return False
    since = min(r.get("ts", "") for r in pre)
    try:
        log = fc.load_rows(fc.load_registry(cwd))
    except Exception:
        return False
    return not any(r.get("ticket") == ticket and r.get("role") == role and r.get("outcome") == "spawn"
                   and r.get("ts", "") >= since for r in log)


def refusal(st):
    fc = fleetctl()
    return (f"rework gate: do not start this engineer for {st['ticket']}. {st['why']}. "
            f"(fleet.rework.gates; off switch, on the owner's word only: touch {fc.STATE_HOME}/rework-gates-off)")


# ---------------------------------------------------------------- cli
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv.pop(0) if argv else ""
    if cmd == "paths":
        return run_paths(argv)
    if cmd == "verdict":
        return run_verdict(argv)
    if cmd == "rework":
        return run_check(argv)
    if cmd == "selftest":
        return run_selftest()
    print("usage: fleetrework.py paths|verdict|rework|selftest ...", file=sys.stderr)
    return 2


def setup(ap, a):
    fc = fleetctl()
    cwd = os.path.abspath(a.cwd or os.getcwd())
    ticket = (a.ticket or "").strip().upper()
    if not fc.TICKET_RE.fullmatch(ticket):
        ap.error("a ticket id is needed")
    return fc, cwd, ticket, fc.load_registry(cwd).get("_project")


def run_paths(argv):
    ap = argparse.ArgumentParser(prog="fleet paths")
    ap.add_argument("action", choices=["set", "none", "add", "show"])
    ap.add_argument("ticket")
    ap.add_argument("--path", action="append", default=[])
    ap.add_argument("--from", dest="src")
    ap.add_argument("--reason", default="")
    ap.add_argument("--found-by", choices=ROLES)
    ap.add_argument("--cwd")
    a = ap.parse_args(argv)
    fc, cwd, ticket, project = setup(ap, a)
    path = fc.state_file("paths", project)
    if a.action == "show":
        decided, items, none = path_list(rows(fc, "paths", project, ticket))
        if not decided:
            print(f"{ticket}: no path list")
        elif none is not None and not items:
            print(f"{ticket}: one place ({none})")
        else:
            for i, p in enumerate(items, 1):
                print(f"{i}. {p}")
        return 0
    items = [p.strip() for p in a.path if p.strip()]
    if a.src:
        items += [l.strip().lstrip("-* ").strip() for l in open(a.src) if l.strip() and not l.startswith("#")]
    row = {"ts": fc.now_iso(), "project": project, "ticket": ticket, "kind": a.action}
    if a.action == "none":
        if not a.reason.strip():
            ap.error("paths none needs --reason")
        row["reason"] = a.reason.strip()
    else:
        if not items:
            ap.error(f"paths {a.action} needs --path or --from")
        if a.action == "add" and not a.found_by:
            ap.error("paths add needs --found-by: who found the path the list missed")
        row.update(paths=items, found_by=a.found_by)
    fc.add_jsonl(path, row)
    _, all_items, _ = path_list(rows(fc, "paths", project, ticket))
    print(f"{ticket}: one place, no path list ({row['reason']})" if a.action == "none" else
          f"{ticket}: path list {a.action}, {len(all_items)} path(s). Every one is fixed in the same round.")
    return 0


def same_sha(a, b):
    """One commit, written short or full."""
    a, b = (a or "").strip().lower(), (b or "").strip().lower()
    return bool(a and b) and (a.startswith(b) or b.startswith(a)) and min(len(a), len(b)) >= 7


def verdict_lines(text):
    """The `fleet verdict ...` commands in a lane's report, as argument lists (ticket first)."""
    import shlex
    out = []
    for line in (text or "").splitlines():
        i = line.find("fleet verdict ")
        if i < 0:
            continue
        cmd = line[i + len("fleet verdict "):].strip().strip("`").strip()
        try:
            out.append(shlex.split(cmd))
        except ValueError:
            continue
    return out


def run_from_result(ap, a):
    """A read-only lane cannot write the fleet's state: its report ends with the `fleet verdict`
    commands it would run, and the PM records them here, with the lane's executor and model."""
    fc = fleetctl()
    try:
        res = json.load(open(os.path.expanduser(a.from_result)))
    except (OSError, ValueError) as e:
        ap.error(f"cannot read {a.from_result}: {e}")
    cmds = verdict_lines(res.get("lastMessage"))
    if not cmds:
        print(f"no `fleet verdict` line in the lane's report ({a.from_result}). Record it by hand.", file=sys.stderr)
        return 4
    want = (a.ticket or res.get("ticket") or "").strip().upper()
    code = 0
    for argv in cmds:
        if not argv or argv[0].strip().upper() != want:
            print(f"skipped a verdict line for {argv[0] if argv else '?'}: the lane was for {want}", file=sys.stderr)
            continue
        extra = ["--executor", res.get("executor") or "", "--model", res.get("model") or "", "--once"]
        if a.cwd or res.get("cwd"):
            extra += ["--cwd", a.cwd or res.get("cwd")]
        code = max(code, run_verdict(argv + extra))
    return code


def run_verdict(argv):
    ap = argparse.ArgumentParser(prog="fleet verdict")
    ap.add_argument("ticket", nargs="?")
    ap.add_argument("--role", choices=ROLES)
    ap.add_argument("--head")
    ap.add_argument("--pass", dest="passed", action="store_true")
    ap.add_argument("--finding", action="append", default=[])
    ap.add_argument("--cwd")
    ap.add_argument("--executor", help="who ran this check (claude, codex, ...); the joint check reports it")
    ap.add_argument("--model")
    ap.add_argument("--from-result", help="a read-only lane's result.json: record the `fleet verdict` lines in its report")
    ap.add_argument("--once", action="store_true", help="skip it when the same verdict is already recorded at this head")
    ap.add_argument("--ruling", help="PM: settles this role's findings at this head (with --pass), e.g. a reviewer's "
                    "'not run' that the tester's full run at the same head answers. The text cites the evidence.")
    a = ap.parse_args(argv)
    if a.from_result:
        return run_from_result(ap, a)
    if not a.ticket:
        ap.error("a ticket id is needed")
    fc, cwd, ticket, project = setup(ap, a)
    if not a.role or not a.head:
        ap.error("fleet verdict needs --role and --head (the commit that was checked)")
    if a.ruling and not a.passed:
        ap.error("--ruling goes with --pass: it records that the PM settled this role's findings at this head")
    if a.passed == bool(a.finding):
        ap.error("give --pass, or one --finding per finding (P3s too, they become follow-ups)")
    found, bad = [], []
    for t in a.finding:
        f = parse_finding(t)
        (found if f else bad).append(f or t)
    if bad:
        ap.error("findings must read '<P1|P2|P3> <tag>: <text>', tag one of diff, case:N, ticket:\"<sentence>\", "
                 "path:N, newpath, demo, other. Not understood: " + " | ".join(bad))
    vpath = fc.state_file("verdict", project)
    vrows = rows(fc, "verdict", project, ticket)
    if not a.ruling and prereview_only(fc, cwd, project, ticket, a.role, a.head):
        ap.error(f"{a.head[:9]} was checked by `fleet prereview`, and no {a.role} lane ran on {ticket} since. A prereview's "
                 f"findings go back to the engineer; they are not a verdict and do not count as a rework round. "
                 f"Record the joint check's verdict instead (2026-12-05: a prereview line recorded as a reviewer verdict "
                 f"blocked HLMNA-1865's next engineer)")
    if a.once:
        texts = sorted(f["text"] for f in found)
        same = [r for r in vrows if r.get("role") == a.role and same_sha(r.get("head"), a.head)
                and sorted(f.get("text") for f in (r.get("blocking") or []) + (r.get("followups") or [])) == texts]
        if same:
            print(f"{ticket} {a.role} at {a.head[:9]}: already recorded (the lane wrote it itself)")
            return 3 if same[-1].get("blocking") else 0
    prior_heads = []
    for r in vrows:  # one round per distinct commit: a short and a full sha of it are one head
        h = r.get("head")
        if r.get("blocking") and h and not same_sha(h, a.head) and not any(same_sha(h, p) for p in prior_heads):
            prior_heads.append(h)
    logged = fc.failed_rounds(fc.load_rows(fc.load_registry(cwd)), ticket, project) if not vrows else 0
    round_no = max(len(prior_heads), logged) + 1
    _, items, _ = path_list(rows(fc, "paths", project, ticket))
    blocking = [f for f in found if blocks(f, round_no, len(items))]
    follow = [f for f in found if f not in blocking]
    row = {"ts": fc.now_iso(), "project": project, "ticket": ticket, "role": a.role, "head": a.head,
           "round": round_no, "blocking": blocking, "followups": follow}
    if a.executor:
        row["executor"] = a.executor
    if a.model:
        row["model"] = a.model
    if a.ruling:
        row.update(ruling=a.ruling.strip(), by="pm")
    fc.add_jsonl(vpath, row)
    for f in follow:
        fc.add_jsonl(fc.state_file("followups", project), {"ts": row["ts"], "project": project, "ticket": ticket,
                                                           "role": a.role, "head": a.head, **f})
    if round_no == 1:
        new = [f["text"] for f in blocking if f["tag"] == "newpath"]
        if new:
            fc.add_jsonl(fc.state_file("paths", project), {"ts": row["ts"], "project": project, "ticket": ticket,
                                                           "kind": "add", "paths": new, "found_by": a.role})
    print(f"{ticket} {a.role}" + (f" ({a.executor}:{a.model})" if a.executor else "") + f" at {a.head[:9]}, round {round_no}: "
          + (f"REWORK, {len(blocking)} blocking" if blocking else "PASS") + f", {len(follow)} follow-up(s)")
    for f in blocking:
        print(f"  block  {f['sev']} {f['ref']}: {f['text']}")
    for f in follow:
        print(f"  follow {f['sev']} {f['ref']}: {f['text']}")
    return 3 if blocking else 0


def run_check(argv):
    ap = argparse.ArgumentParser(prog="fleet rework")
    ap.add_argument("action", choices=["check", "show"])
    ap.add_argument("ticket")
    ap.add_argument("--cwd")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    fc, cwd, ticket, project = setup(ap, a)
    if a.action == "show":
        for r in rows(fc, "verdict", project, ticket):
            print(json.dumps(r))
        return 0
    reg = fc.load_registry(cwd)
    st = judge(fc, cfg_of(fc, cwd), project, ticket, fc.load_rows(reg))
    print(json.dumps(st) if a.json else ("ok: an engineer may start" if not st else "REFUSED: " + st["why"]))
    return 3 if st else 0


# ---------------------------------------------------------------- selftest
def run_selftest():
    import tempfile
    ok = [True]

    def check(name, got, want):
        ok[0] &= got == want
        print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))

    check("parse diff", parse_finding("P2 diff: drops tenant")["tag"], "diff")
    check("parse case", parse_finding("P2 case:3: wrong reason")["tag"], "case")
    check("parse ticket", parse_finding('P2 ticket:"never shows cost": cost visible')["tag"], "ticket")
    check("parse path", parse_finding("P2 path:4: COD path")["tag"], "path")
    check("parse demo", parse_finding("P2 demo: exchange-375 footer has one button, demo has two")["tag"], "demo")
    check("parse bad", parse_finding("P2 drops tenant"), None)
    f = parse_finding
    check("P3 never blocks", blocks(f("P3 diff: x"), 1, 0), False)
    check("P1 always blocks", blocks(f("P1 other: x"), 5, 0), True)
    check("P2 other is follow-up", blocks(f("P2 other: missing test"), 1, 0), False)
    check("P2 demo blocks in any round", blocks(f("P2 demo: native radio where the demo has a chip"), 3, 0), True)
    check("P3 demo is a follow-up", blocks(f("P3 demo: 2px gap"), 1, 0), False)
    check("P2 newpath blocks in round 1", blocks(f("P2 newpath: x"), 1, 0), True)
    check("P2 newpath is follow-up later", blocks(f("P2 newpath: x"), 2, 0), False)
    check("P2 listed path blocks", blocks(f("P2 path:2: x"), 3, 3), True)
    check("P2 unlisted path number", blocks(f("P2 path:9: x"), 3, 3), False)
    check("short and full sha are one head", same_sha("4ea44077c", "4ea44077c8e12080ecd070aa0195513bf481f643"), True)
    check("two commits are two heads", same_sha("4ea44077c", "4ea44078a"), False)
    check("a 3-letter prefix is no head", same_sha("4ea", "4ea44077c"), False)
    hv_head, hv = head_verdicts([{"role": "reviewer", "head": "e8a6da2837dd079954d8af598f0c6946f4fe4ed7"},
                                 {"role": "tester", "head": "e8a6da2837dd"}])
    check("head verdicts join a full and a short sha", sorted(hv), ["reviewer", "tester"])
    check("short and full sha of one blocked head are one round",
          rounds_done([{"head": "7dc7402f61e8", "blocking": [1]}, {"head": "7dc7402f61e86fad75f33a5b508dcc7553d3ab80", "blocking": [1]},
                       {"head": "b16b4418c7ff", "blocking": [1]}]), 2)

    home = tempfile.mkdtemp()
    os.environ["PLANE_FLEET_HOME"] = home
    fc = fleetctl()
    fc.STATE_HOME = home
    P, T = "p", "AB-1"
    add = lambda kind, row: fc.add_jsonl(fc.state_file(kind, P), {"project": P, "ticket": T, **row})
    cfg = {"gates": True, "hard_max": 3, "require_both": True}
    eng = [{"ticket": T, "role": "engineer", "type": "spawn"}]
    check("first engineer needs path list", bool(judge(fc, cfg, P, T, [])), True)
    add("paths", {"kind": "none", "reason": "one service"})
    check("path none lets first engineer go", judge(fc, cfg, P, T, []), None)
    check("rework with no verdict yet (legacy) goes", judge(fc, cfg, P, T, eng), None)
    add("verdict", {"role": "reviewer", "head": "h1", "blocking": [{"sev": "P2", "tag": "diff"}]})
    check("reviewer alone does not send back", "tester" in (judge(fc, cfg, P, T, eng) or {}).get("why", ""), True)
    add("verdict", {"role": "tester", "head": "h1", "blocking": []})
    check("both at one head with a blocker sends back", judge(fc, cfg, P, T, eng), None)
    add("verdict", {"role": "reviewer", "head": "h2", "blocking": [{"sev": "P1", "tag": "other"}]})
    check("a P1 alone sends back", judge(fc, cfg, P, T, eng), None)
    add("verdict", {"role": "reviewer", "head": "h3", "blocking": []})
    add("verdict", {"role": "tester", "head": "h3", "blocking": []})
    check("nothing blocking refuses rework", "nothing blocking" in (judge(fc, cfg, P, T, eng) or {}).get("why", ""), True)
    add("verdict", {"role": "reviewer", "head": "h4", "blocking": [{"sev": "P1", "tag": "diff"}]})
    check("hard max refuses", "hard limit" in (judge(fc, cfg, P, T, eng) or {}).get("why", ""), True)
    print("selftest passed" if ok[0] else "selftest FAILED")
    return 0 if ok[0] else 1


if __name__ == "__main__":
    sys.exit(main())
