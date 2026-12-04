#!/usr/bin/env python3
"""fleet pack: the planner's work pack, one file per code ticket, written before any test or build.

  fleet pack path  <T>                 where the pack lives: <state_home>/packs/<project>/<T>/work-pack.md
  fleet pack init  <T> [--title "..."] copy the template (core/planner/work-pack.md) there, unless one exists
  fleet pack show  <T>                 print the pack
  fleet pack check <T> [--json]        exit 0 when every required section is there, 3 when not, 4 when no pack
  fleet pack reread <T> --outcome cases|plan|split|question --note "..."
                                       the planner's Reread is done (after two failed joint checks, fleetjoint.py)

Sections, with these exact headings (`fleet start` reads them too, so they stay stable):
  ## Tasks                     numbered, each tied to files
  ## Owned paths               the files and globs the ticket owns (feeds `fleet paths`)
  ## Case list by class        cases grouped by class, not by example
  ## Bug classes               one line per class in BUG_CLASSES: "<class>: yes, cases N.." or "<class>: no, <why>"
  ## Flows that exist today    required when "Changes existing: yes"
  ## Data check                required when Tags has money, report or migration
  ## Size and allowance        "Estimate: <n> code lines" and "Allowance: none | <value, why>"
  ## Open questions            "none", or numbered items each with "Recommendation:"
Header lines above the first section: Ticket, Pack (full | light), Tags, Changes existing, and
for a light pack Trivial: <why>. A light pack may leave out the case list and the size section.

Gate, in the spawn hook (usage-pacer.py), when fleet.plan_first.gates is on: the spec tester (a
tester spawn before any engineer, with no spec mark yet) needs a passing pack check. With
fleet.trials.spec_first off, the first engineer needs it instead. A ticket already in flight (an
engineer spawned, or a spec mark or waiver recorded) is not gated. Switch file: pack-gate-off.

Why (2026-12-03, ATK-60/61): rounds that each found the next neighbour (one ticket eight rounds),
a build that silently removed a flow main already had, and paid orders with no cashout date met
at the release gate. Each was knowable before the build. Standard library only.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.normpath(os.path.join(HERE, "..", "planner", "work-pack.md"))

TASKS, OWNED, CASES, CLASSES, FLOWS, DATA, SIZE, QUESTIONS = (
    "Tasks", "Owned paths", "Case list by class", "Bug classes", "Flows that exist today", "Data check", "Size and allowance",
    "Open questions")
SECTIONS = (TASKS, OWNED, CASES, CLASSES, FLOWS, DATA, SIZE, QUESTIONS)
# The kinds of bug a review found one instance at a time, round after round (2026-12-04: late replies
# in three tickets, an access change in one over three rounds, leaks on some write paths, failure
# paths that left a loading flag or dropped an audit row). Every full pack says, for each, whether
# it applies and which cases cover it, so the spec and the first review cover the whole class.
BUG_CLASSES = ("late replies", "access baseline", "every path", "failure paths", "money values", "order and edges")
DATA_TAGS = ("money", "report", "migration")
REREAD_OUTCOMES = ("cases", "plan", "split", "question")
ITEM_RE = re.compile(r"^\s*(\d+[.)]|[-*])\s+\S", re.M)
META_RE = re.compile(r"^(Ticket|Pack|Tags|Changes existing|Trivial|Planner):[ \t]*(.*)$", re.I | re.M)


def fleetctl():
    sys.path.insert(0, HERE)
    import fleetctl as fc
    return fc


# ---------------------------------------------------------------- paths
def pack_dir(fc, project, ticket):
    return os.path.join(fc.STATE_HOME, "packs", project or "default", ticket)


def pack_path(fc, project, ticket):
    return os.path.join(pack_dir(fc, project, ticket), "work-pack.md")


def pack_hash(path):
    try:
        return hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]
    except OSError:
        return None


# ---------------------------------------------------------------- parse and check
def strip_comments(text):
    return re.sub(r"<!--.*?-->", "", text or "", flags=re.S)


def parse(text):
    """{'meta': {lower key: value}, 'sections': {heading: body}} from a pack's text."""
    text = strip_comments(text)
    first = re.search(r"^## ", text, re.M)
    head = text[:first.start()] if first else text
    meta = {m.group(1).lower(): m.group(2).strip() for m in META_RE.finditer(head)}
    sections = {}
    for m in re.finditer(r"^## +(.+?)\s*$(.*?)(?=^## |\Z)", text, re.M | re.S):
        sections[m.group(1).strip()] = m.group(2).strip()
    return {"meta": meta, "sections": sections}


def tags_of(meta):
    raw = (meta.get("tags") or "").lower()
    return [t for t in re.split(r"[\s,;/]+", raw) if t and t != "none"]


def check(text, ticket=None):
    """(problems, info). problems is [] when the pack passes."""
    p = parse(text)
    meta, secs = p["meta"], p["sections"]
    probs = []
    kind = (meta.get("pack") or "").lower()
    tags = tags_of(meta)
    changes = (meta.get("changes existing") or "").lower()
    info = {"pack": kind or None, "tags": tags, "changes_existing": changes or None,
            "sections": [s for s in SECTIONS if s in secs]}
    left = sorted(set(re.findall(r"\{\{[^}]*\}\}", strip_comments(text))))
    if left:
        probs.append(f"placeholders left: {', '.join(left[:5])}")
    if ticket and (meta.get("ticket") or "").upper() != ticket:
        probs.append(f"header line 'Ticket: {ticket}' is missing or names another ticket ({meta.get('ticket') or 'none'})")
    if kind not in ("full", "light"):
        probs.append("header line 'Pack: full' or 'Pack: light' is missing")
    bad = [t for t in tags if t not in DATA_TAGS]
    if bad:
        probs.append(f"unknown tag(s) {', '.join(bad)}: Tags takes none, or money, report, migration")
    if changes not in ("yes", "no"):
        probs.append("header line 'Changes existing: yes' or 'Changes existing: no' is missing")
    if kind == "light":
        if not (meta.get("trivial") or "").strip():
            probs.append("a light pack needs a header line 'Trivial: <why this ticket is trivial>'")
        if tags:
            probs.append(f"a {'/'.join(tags)} ticket is never trivial: write a full pack")
    required = [TASKS, OWNED, QUESTIONS] + ([CASES, CLASSES, SIZE] if kind != "light" else [])
    if changes == "yes":
        required.append(FLOWS)
    if tags:
        required.append(DATA)
    for s in required:
        if s not in secs:
            probs.append(f"section '## {s}' is missing")
        elif not secs[s].strip():
            probs.append(f"section '## {s}' is empty")
    for s in (TASKS, OWNED, CASES):
        if s in required and secs.get(s) and not ITEM_RE.search(secs[s]):
            probs.append(f"section '## {s}' has no list item")
    if CLASSES in required and secs.get(CLASSES):
        body = secs[CLASSES].lower()
        missing = [c for c in BUG_CLASSES if not re.search(rf"(?m)^\s*(\d+[.)]|[-*])?\s*\**{re.escape(c)}\**\s*:\s*(yes|no)\b", body)]
        if missing:
            probs.append(f"section '## {CLASSES}' needs a line per class, '<class>: yes, cases N..' or '<class>: no, <why>'; "
                         f"missing: {', '.join(missing)}")
    if FLOWS in required and secs.get(FLOWS) and not ITEM_RE.search(secs[FLOWS]):
        probs.append(f"section '## {FLOWS}' has no list item: one per flow the ticket touches, each a regression case")
    if DATA in required and secs.get(DATA):
        d = secs[DATA]
        need = [w for w, rx in (("a query (Query: or a code block)", r"(?im)^query:|```"), ("Before:", r"(?im)^before:\s*\S"),
                                 ("After:", r"(?im)^after:\s*\S"), ("Gaps:", r"(?im)^gaps:\s*\S")) if not re.search(rx, d)]
        if need:
            probs.append(f"section '## {DATA}' needs {', '.join(need)}")
    if SIZE in required and secs.get(SIZE):
        s = secs[SIZE]
        if not re.search(r"(?im)^estimate:.*\d+\s*(code\s+)?lines?", s):
            probs.append(f"section '## {SIZE}' needs 'Estimate: <n> code lines, <n> files'")
        if not re.search(r"(?im)^allowance:\s*\S", s):
            probs.append(f"section '## {SIZE}' needs 'Allowance: none' or the allowance and why")
    q = secs.get(QUESTIONS, "")
    if QUESTIONS in secs and q and not re.fullmatch(r"(?is)\s*none\.?\s*", q):
        items = [l for l in q.splitlines() if re.match(r"^\s*\d+[.)]\s+\S", l)]
        if not items:
            probs.append(f"section '## {QUESTIONS}' is 'none' or a numbered list")
        else:
            bare = [l.strip()[:60] for l in items if "recommendation:" not in l.lower()]
            if bare:
                probs.append(f"open question(s) without 'Recommendation:': {' | '.join(bare[:3])}")
            info["questions"] = len(items)
    return probs, info


def check_ticket(fc, project, ticket):
    """(exists, problems, info) for the pack of one ticket."""
    path = pack_path(fc, project, ticket)
    if not os.path.exists(path):
        return False, [f"no work pack at {path}"], {}
    probs, info = check(open(path, errors="replace").read(), ticket)
    info["path"] = path
    info["hash"] = pack_hash(path)
    return True, probs, info


# ---------------------------------------------------------------- gate (spawn hook)
def gates_on(cfg):
    return bool((((cfg or {}).get("fleet") or {}).get("plan_first") or {}).get("gates"))


def spec_first_on(cfg):
    return bool((((cfg or {}).get("fleet") or {}).get("trials") or {}).get("spec_first"))


def in_flight(fc, project, ticket, log_rows):
    """An engineer was spawned, or the spec was marked or waived: the ticket started under the old rules."""
    if any(r.get("ticket") == ticket and r.get("role") == "engineer" and r.get("type", "spawn") == "spawn" for r in log_rows):
        return True
    return any(r.get("ticket") == ticket and r.get("kind") in ("mark", "waive")
               for r in fc.read_jsonl(fc.state_file("spec", project)))


def spawn_gate(cwd, text, role):
    """None, or {ticket, why} when this spawn must wait for a work pack. role: 'engineer' or 'tester'."""
    fc = fleetctl()
    if os.path.exists(os.path.join(fc.STATE_HOME, "pack-gate-off")):
        return None
    cfg = fc.project_config(cwd)
    if not gates_on(cfg):
        return None
    ticket = fc.ticket_in(text)
    if not ticket:
        return None
    if role == "engineer" and spec_first_on(cfg):
        return None  # the spec tester was gated; the spec gate holds the engineer
    reg = fc.load_registry(cwd)
    project = reg.get("_project")
    if in_flight(fc, project, ticket, fc.load_rows(reg)):
        return None
    exists, probs, _ = check_ticket(fc, project, ticket)
    if exists and not probs:
        return None
    who = "spec tester" if role == "tester" else "first engineer"
    return {"ticket": ticket, "why": (f"no passing work pack for the {who}: " + "; ".join(probs[:4]) +
                                      f". Spawn fleet-planner for the work pack (core/planner/role.md, 'Work pack'), "
                                      f"then `fleet pack check {ticket}`")}


def refusal(st, role):
    fc = fleetctl()
    return (f"plan first: do not start this {role} for {st['ticket']}. {st['why']}. "
            f"(fleet.plan_first.gates; off switch, on the owner's word only: touch {fc.STATE_HOME}/pack-gate-off)")


# ---------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(prog="fleet pack")
    ap.add_argument("action", choices=["path", "init", "show", "check", "reread", "selftest"])
    ap.add_argument("ticket", nargs="?")
    ap.add_argument("--title", default="")
    ap.add_argument("--outcome", choices=REREAD_OUTCOMES)
    ap.add_argument("--note", default="")
    ap.add_argument("--cwd")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "selftest":
        ok = [True]

        def chk(name, got, want):
            ok[0] &= got == want
            print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
        selftest(chk)
        print("selftest passed" if ok[0] else "selftest FAILED")
        return 0 if ok[0] else 1
    fc = fleetctl()
    cwd = os.path.abspath(a.cwd or os.getcwd())
    ticket = (a.ticket or "").strip().upper()
    if not fc.TICKET_RE.fullmatch(ticket):
        ap.error("a ticket id is needed: fleet pack <action> <TICKET>")
    project = fc.load_registry(cwd).get("_project")
    path = pack_path(fc, project, ticket)
    if a.action == "path":
        print(path)
        return 0
    if a.action == "init":
        if os.path.exists(path):
            print(f"{ticket}: a pack is already there: {path}")
            return 0
        os.makedirs(os.path.dirname(path), exist_ok=True)
        text = open(TEMPLATE).read().replace("{{TICKET}}", ticket)
        if a.title.strip():
            text = text.replace("{{title}}", a.title.strip(), 1)
        open(path, "w").write(text)
        print(path)
        return 0
    if a.action == "show":
        if not os.path.exists(path):
            print(f"{ticket}: no work pack at {path}", file=sys.stderr)
            return 4
        sys.stdout.write(open(path, errors="replace").read())
        return 0
    if a.action == "check":
        exists, probs, info = check_ticket(fc, project, ticket)
        res = {"ticket": ticket, "ok": exists and not probs, "exists": exists, "problems": probs, "path": path, **info}
        if a.json:
            print(json.dumps(res))
        elif res["ok"]:
            print(f"{ticket}: work pack ok ({info.get('pack')} pack"
                  + (f", tags {', '.join(info['tags'])}" if info.get("tags") else "")
                  + f", changes existing {info.get('changes_existing')}). The spec tester may start.")
        else:
            print(f"{ticket}: work pack NOT READY\n  - " + "\n  - ".join(probs))
        return 0 if res["ok"] else (3 if exists else 4)
    # reread
    if not a.outcome or not a.note.strip():
        ap.error("pack reread needs --outcome cases|plan|split|question and --note: what the reread found")
    exists, probs, info = check_ticket(fc, project, ticket)
    if a.outcome in ("cases", "plan") and (not exists or probs):
        print(f"refused: the pack must pass `fleet pack check {ticket}` first:\n  - " + "\n  - ".join(probs), file=sys.stderr)
        return 3
    import fleetjoint
    st = fleetjoint.reread_state(fc, project, ticket)
    if a.outcome in ("cases", "plan") and st["last_fail"] and info.get("hash") == st["last_fail"].get("pack_hash"):
        print(f"refused: the pack is the same as at the last failed joint check. A Reread updates the case list "
              f"with the whole class (or writes a new plan).", file=sys.stderr)
        return 3
    row = {"ts": fc.now_iso(), "project": project, "ticket": ticket, "outcome": a.outcome, "note": a.note.strip(),
           "pack_hash": info.get("hash"), "after_fails": st["fails"]}
    fc.add_jsonl(fc.state_file("reread", project), row)
    nxt = {"cases": "the tester adds the new cases as failing tests (`fleet spec amend`), then one engineer round",
           "plan": "the tester writes the new plan's cases as failing tests (`fleet spec amend`), then one engineer round",
           "split": "fleet-board files the split; this ticket gets no engineer until it is reshaped",
           "question": "record it with `fleet questions add`; no engineer until the owner answers"}[a.outcome]
    print(f"{ticket}: Reread recorded ({a.outcome}) after {st['fails']} failed joint check(s). Next: {nxt}.")
    return 0


# ---------------------------------------------------------------- selftest
GOOD = """# Work pack: ST-1 refund race

Ticket: ST-1
Pack: full
Tags: money
Changes existing: yes
Planner: fleet-planner, 2026-12-04

## Tasks

1. Lock the order row before the refund (`libs/server/refund.ts`)

## Owned paths

- `libs/server/refund.ts`

## Case list by class

### every write path that books a refund
1. Two refunds at once book one

## Bug classes

- late replies: no, no screen loads data in this ticket
- access baseline: no, no permission changes
- every path: yes, case 1 (every write path that books a refund)
- failure paths: yes, case 1 (a failed lock books nothing)
- money values: yes, case 1
- order and edges: no, one action

## Flows that exist today

1. Order screen refund button: refunds the paid amount → keep

## Data check

Query:
```sql
select count(*) from refunds;
```
Before: 120 refunds, 40,100 EGP
After: same totals, no duplicates
Gaps: 3 refunds with no order id

## Size and allowance

Estimate: 400 code lines, 6 files
Allowance: none

## Open questions

1. Refund over the paid amount? Recommendation: refuse with REFUND_TOO_BIG.
"""


def selftest(check):
    import tempfile
    fc = fleetctl()
    check("pack: a full pack passes", check_pack(GOOD, "ST-1"), [])
    check("pack: the template fails on its placeholders", any("placeholders" in p for p in check_pack(open(TEMPLATE).read(), None)), True)
    check("pack: the template keeps every heading", all(f"## {s}" in open(TEMPLATE).read() for s in SECTIONS), True)
    check("pack: a full pack without the bug classes fails",
          any("Bug classes" in p for p in check_pack(GOOD.replace("## Bug classes", "## Other"), "ST-1")), True)
    check("pack: a bug class with no yes/no line fails",
          any("late replies" in p for p in check_pack(GOOD.replace("- late replies: no, no screen loads data in this ticket\n", ""), "ST-1")), True)
    no_flows = GOOD.replace("## Flows that exist today", "## Removed")
    check("pack: flows required when it changes what exists",
          any("Flows that exist today' is missing" in p for p in check_pack(no_flows, "ST-1")), True)
    check("pack: flows not required for a new screen",
          check_pack(no_flows.replace("Changes existing: yes", "Changes existing: no"), "ST-1"), [])
    no_data = GOOD.replace("## Data check", "## Removed")
    check("pack: data check required for a money ticket", any("Data check' is missing" in p for p in check_pack(no_data, "ST-1")), True)
    check("pack: data check not required without the tags", check_pack(no_data.replace("Tags: money", "Tags: none"), "ST-1"), [])
    check("pack: data check needs before and after",
          any("Before:" in p for p in check_pack(GOOD.replace("Before: 120 refunds, 40,100 EGP\n", ""), "ST-1")), True)
    check("pack: an unknown tag is refused", any("unknown tag" in p for p in check_pack(GOOD.replace("Tags: money", "Tags: cash"), "ST-1")), True)
    check("pack: a question needs a recommendation",
          any("Recommendation" in p for p in check_pack(GOOD.replace(" Recommendation: refuse with REFUND_TOO_BIG.", ""), "ST-1")), True)
    check("pack: 'none' questions pass",
          check_pack(re.sub(r"## Open questions.*", "## Open questions\n\nnone\n", GOOD, flags=re.S), "ST-1"), [])
    check("pack: size needs an estimate", any("Estimate" in p for p in check_pack(GOOD.replace("Estimate: 400 code lines, 6 files", "Estimate: small"), "ST-1")), True)
    check("pack: a missing Changes existing line fails", any("Changes existing" in p for p in check_pack(GOOD.replace("Changes existing: yes\n", ""), "ST-1")), True)
    check("pack: another ticket's pack fails", any("names another ticket" in p for p in check_pack(GOOD, "ST-2")), True)
    light = ("Ticket: ST-3\nPack: light\nTags: none\nChanges existing: no\nTrivial: one label text\n\n"
             "## Tasks\n\n1. Fix the label (`a.json`)\n\n## Owned paths\n\n- `a.json`\n\n## Open questions\n\nnone\n")
    check("pack: a light pack for a trivial ticket passes", check_pack(light, "ST-3"), [])
    check("pack: a light pack needs Trivial:", any("Trivial" in p for p in check_pack(light.replace("Trivial: one label text\n", ""), "ST-3")), True)
    check("pack: a money ticket is never light", any("never trivial" in p for p in check_pack(light.replace("Tags: none", "Tags: money"), "ST-3")), True)
    check("pack: a full pack needs the case list", any("Case list by class' is missing" in p
                                                       for p in check_pack(light.replace("Pack: light", "Pack: full"), "ST-3")), True)
    check("pack: an empty section fails", any("Tasks' has no list item" in p or "Tasks' is empty" in p
                                              for p in check_pack(GOOD.replace("1. Lock the order row before the refund (`libs/server/refund.ts`)", ""), "ST-1")), True)
    # the gate
    d = tempfile.mkdtemp(prefix="fleetpack-")
    old = fc.STATE_HOME
    saved = fc.project_config, fc.load_registry, fc.load_rows
    rows = []
    try:
        fc.STATE_HOME = d
        fc.load_rows = lambda reg: rows
        fc.load_registry = lambda cwd=None, project=None: {"_project": "st"}
        cfg = {"fleet": {"plan_first": {"gates": True}, "trials": {"spec_first": True}}}
        fc.project_config = lambda cwd: cfg
        check("pack gate: a spec tester with no pack is refused", (spawn_gate(d, "tester spec ST-1", "tester") or {}).get("ticket"), "ST-1")
        os.makedirs(pack_dir(fc, "st", "ST-1"))
        open(pack_path(fc, "st", "ST-1"), "w").write(GOOD.replace("Allowance: none\n", ""))
        check("pack gate: a failing pack is refused", "Allowance" in (spawn_gate(d, "tester spec ST-1", "tester") or {}).get("why", ""), True)
        open(pack_path(fc, "st", "ST-1"), "w").write(GOOD)
        check("pack gate: a passing pack lets the spec tester start", spawn_gate(d, "tester spec ST-1", "tester"), None)
        check("pack gate: with spec first on, the engineer is left to the spec gate", spawn_gate(d, "engineer ST-9", "engineer"), None)
        fc.add_jsonl(fc.state_file("spec", "st"), {"ticket": "ST-4", "kind": "mark", "sha": "x", "files": ["a"]})
        check("pack gate: a ticket with a spec mark (in flight) is not gated", spawn_gate(d, "tester spec ST-4", "tester"), None)
        rows.append({"ticket": "ST-5", "role": "engineer", "type": "spawn"})
        check("pack gate: a ticket with an engineer (in flight) is not gated", spawn_gate(d, "tester ST-5", "tester"), None)
        cfg["fleet"]["trials"]["spec_first"] = False
        check("pack gate: spec first off, the first engineer needs the pack", (spawn_gate(d, "engineer ST-6", "engineer") or {}).get("ticket"), "ST-6")
        open(os.path.join(d, "pack-gate-off"), "w").close()
        check("pack gate: the switch file turns it off", spawn_gate(d, "engineer ST-6", "engineer"), None)
        os.remove(os.path.join(d, "pack-gate-off"))
        cfg["fleet"]["plan_first"]["gates"] = False
        check("pack gate: off unless fleet.plan_first.gates", spawn_gate(d, "engineer ST-6", "engineer"), None)
    finally:
        fc.project_config, fc.load_registry, fc.load_rows = saved
        fc.STATE_HOME = old
        shutil.rmtree(d, ignore_errors=True)


def check_pack(text, ticket):
    return check(text, ticket)[0]


if __name__ == "__main__":
    sys.exit(main())
