#!/usr/bin/env python3
"""fleet check: one joint check on a pushed head, and the Reread stop after two failed ones.

  fleet check merge  <T> --head SHA [--json]
        read the tester's and the reviewer's tagged verdicts at that head (`fleet verdict`) and
        write ONE report: duplicates removed, highest severity kept, grouped by class, and a
        single PASS or REWORK. Saved to <state_home>/packs/<project>/<T>/joint-<sha7>.md and
        logged to joint-<project>.jsonl. Exit 0 PASS, 3 REWORK, 4 a verdict is missing.
        Either half may come from any executor (`fleet verdict --executor`, or `--from-result` for a
        read-only lane); the report names who ran each. The result goes onto the engineer's row in
        the outcome log (joint_pass, joint_first_pass), so `fleet pick` learns from it.
  fleet check angles <T> [--head REF] [--base REF]
        the review angles for the reviewer, chosen by the touched paths: client, server, data.
  fleet check reread <T> [--json]
        what the Reread gate says for the next engineer of T.
  fleet check stats [--since YYYY-MM-DD] [--json]
        counted from the logs, so nobody keeps them by hand: the first-pass rate (each ticket's
        first joint check), the heads where only one half blocked (per model: who missed what the
        other caught), and the prereview: what it caught, what it passed that the joint check then
        failed, and fix rounds after a blocking prereview that still failed.

A finding may name its class first, in brackets: --finding "P2 path:3: [tenant scope] ...". With
no class, the tag decides it (path list, spec cases, ticket rules, added by the diff, ...).

Gate, in the spawn hook (usage-pacer.py), when fleet.joint_check.gates is on: after
fleet.joint_check.reread_after failed joint checks (default 2) the engineer spawn is refused until
the planner has reread the area as a class and recorded `fleet pack reread <T> --outcome cases|plan`
(with spec first on, the tester also records `fleet spec amend` for the new cases). That reread
then lets ONE round past the rounds cap, without an owner allowance. After that round fails too,
only the owner (`fleet rounds allow`) or a split moves the ticket. A ticket with no joint check
logged (in flight before the gate) is not gated. Switch file: reread-gate-off.

Plane state: the project's "Reread" state (plane.states.reread), or, when the project has no such
state, the label "reread" (plane.labels.reread) with the ticket left in Rework. Plane is MCP only,
so the PM sets it; this script says which.
Standard library only.
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROLES = ("tester", "reviewer")
REREAD_AFTER = 2
TAG_CLASS = {"path": "path list", "newpath": "places the path list missed", "case": "spec cases",
             "ticket": "ticket rules", "diff": "added by the diff", "demo": "differs from the approved demo",
             "other": "other"}
LOC_RE = re.compile(r"[\w@./-]+\.[A-Za-z]{1,6}:\d+")
CLASS_RE = re.compile(r"^\s*\[([^\]]{1,60})\]\s*")
ANGLES = {
    "client": ("every screen state, role, width and language the ticket names; i18n keys resolve; test ids; "
               "the flows that exist today on the touched screens still work"),
    "server": ("every entry point on the path list; auth, permission and tenant on each write; error codes; "
               "retries, idempotency and two requests at once"),
    "data": ("migration order against the trunk and existing rows; nulls and backfill; money and report totals "
             "before and after (the work pack's data check)"),
}
DEFAULT_ANGLE_RX = {
    "data": r"(^|/)(migrations?|prisma|db|seeds?|alembic)(/|$)|\.(prisma|sql)$|schema\.(rb|prisma)$",
    "client": (r"(^|/)(apps/[^/]*(client|web|front|mobile|ui)[^/]*|libs/client|frontend|components?|pages|views)(/|$)"
               r"|\.(tsx|jsx|vue|svelte|html|scss|css|less)$|(^|/)i18n/"),
    "server": (r"(^|/)(apps/[^/]*(server|api|back|worker)[^/]*|libs/server|server|api|backend|services?|jobs|workers?)(/|$)"
               r"|\.(py|go|rb|java|kt|rs|cs|php)$"),
}


def fleetctl():
    sys.path.insert(0, HERE)
    import fleetctl as fc
    return fc


def jcfg(cfg):
    return (((cfg or {}).get("fleet") or {}).get("joint_check") or {})


def reread_after(cfg):
    try:
        return int(jcfg(cfg).get("reread_after", REREAD_AFTER) or 0)
    except (TypeError, ValueError):
        return REREAD_AFTER


def plane_names(cfg):
    plane = (cfg or {}).get("plane") or {}
    return (((plane.get("states") or {}).get("reread")) or "Reread", ((plane.get("labels") or {}).get("reread")) or "reread")


def same_head(a, b):
    a, b = str(a or ""), str(b or "")
    return bool(a and b) and (a.startswith(b) or b.startswith(a))


# ---------------------------------------------------------------- merge
def norm(text):
    t = CLASS_RE.sub("", text or "").lower()
    t = LOC_RE.sub(" ", t)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t)).strip()


def class_of(f):
    m = CLASS_RE.match(f.get("text") or "")
    return m.group(1).strip() if m else TAG_CLASS.get(f.get("tag"), "other")


def merge_findings(by_role):
    """by_role: {role: verdict row}. One list with duplicates folded: same file:line and tag, or
    the same file:line in the same named class, or the same words. The highest severity and any
    blocking win; found_by lists both roles."""
    out = []
    for role in ROLES:
        r = by_role.get(role) or {}
        for blocking, items in ((True, r.get("blocking") or []), (False, r.get("followups") or [])):
            for f in items:
                text = f.get("text") or ""
                cur = {"sev": f.get("sev") or "P3", "tag": f.get("tag") or "other", "ref": f.get("ref") or f.get("tag") or "other",
                       "text": text, "blocking": blocking, "found_by": [role], "class": class_of(f),
                       "loc": (LOC_RE.search(text) or [None])[0], "key": norm(text)}
                named = CLASS_RE.match(text) is not None
                dup = next((o for o in out if (o["loc"] and o["loc"] == cur["loc"]
                                               and (o["tag"] == cur["tag"] or (named and o.get("named") and o["class"] == cur["class"])))
                            or (o["key"] and o["key"] == cur["key"])), None)
                cur["named"] = named
                if not dup:
                    out.append(cur)
                    continue
                dup["dup"] = dup.get("dup", 0) + 1
                if role not in dup["found_by"]:
                    dup["found_by"].append(role)
                if cur["sev"] < dup["sev"]:
                    dup["sev"] = cur["sev"]
                if cur["blocking"] and not dup["blocking"]:
                    dup.update(blocking=True, ref=cur["ref"], tag=cur["tag"])
                if len(cur["text"]) > len(dup["text"]):
                    dup["text"] = cur["text"]
                if dup["class"] in TAG_CLASS.values() and cur["class"] not in TAG_CLASS.values():
                    dup["class"] = cur["class"]
    return out


def grouped(findings):
    groups = {}
    for f in sorted(findings, key=lambda f: (f["sev"], f["class"])):
        groups.setdefault(f["class"], []).append(f)
    return sorted(groups.items(), key=lambda kv: (min(f["sev"] for f in kv[1]), kv[0]))


def report_md(ticket, head, by_role, findings, result, nxt):
    blocking = [f for f in findings if f["blocking"]]
    follow = [f for f in findings if not f["blocking"]]
    dups = sum(f.get("dup", 0) for f in findings)
    per = " · ".join(f"{r}" + (f" ({who_ran(by_role[r])})" if who_ran(by_role[r]) else "")
                     + f": {'REWORK' if (by_role[r].get('blocking') or []) else 'PASS'} "
                     f"({len(by_role[r].get('blocking') or [])} blocking)" for r in ROLES if r in by_role)
    lines = [f"# Joint check: {ticket} at {str(head)[:9]}", "",
             f"Result: {result} ({len(blocking)} blocking, {len(follow)} follow-up(s))",
             f"Checks: {per}", f"Duplicates removed: {dups}", ""]
    carried = [f"- tester: verdict carried from {str(by_role[r]['carried_from'])[:9]}; only test files changed since, and the reviewer read them"
               for r in ROLES if r in by_role and by_role[r].get("carried_from")]
    if carried:
        lines[-1:-1] = carried
    light = [f"- reviewer: light check (small UI-only ticket, owner 2026-12-05): the clean prereview at this head stands in; {by_role[r]['light']}"
             for r in ROLES if r in by_role and by_role[r].get("light")]
    if light:
        lines[-1:-1] = light
    rulings = [f"- {r}: settled by a PM ruling: {by_role[r]['ruling']}" for r in ROLES if r in by_role and by_role[r].get("ruling")]
    if rulings:
        lines[-1:-1] = ["PM rulings:"] + rulings
    for title, items in (("Blocking, by class", blocking), ("Follow-ups, by class", follow)):
        lines.append(f"## {title}")
        lines.append("")
        if not items:
            lines += ["none", ""]
            continue
        n = 0
        for cls, fs in grouped(items):
            lines.append(f"### {cls} ({len(fs)})")
            for f in fs:
                n += 1
                lines.append(f"{n}. {f['sev']} {f['ref']} · {', '.join(f['found_by'])} · {CLASS_RE.sub('', f['text'])}")
            lines.append("")
    lines += ["## Next", "", nxt, ""]
    return "\n".join(lines)


def who_ran(v):
    """executor:model of a verdict row, when `fleet verdict` was told (4.0: any executor runs either half)."""
    if not v.get("executor"):
        return None
    return f"{v['executor']}:{v['model']}" if v.get("model") else v["executor"]


def learn(fc, project, ticket, head, result, prior_rows):
    """The joint check's result goes onto the engineer's row in the outcome log, so `fleet pick`
    and `fleet stats` score the engineer on it (joint_pass; joint_first_pass on the first check).
    Once per head: a rerun of merge on the same head adds nothing."""
    if any(same_head(r.get("head"), head) for r in prior_rows):
        return None
    fields = {"joint_pass": result == "PASS", "joint_head": str(head)[:12], "joint_round": len({r.get("head") for r in prior_rows}) + 1}
    if not prior_rows:
        fields["joint_first_pass"] = result == "PASS"
    try:
        reg = fc.load_registry(None, project)
        fc.append_row(reg, {"type": "backfill", "ts": fc.now_iso(), "project": project, "ticket": ticket,
                            "role": "engineer", "fields": fields, "source": "joint check"})
    except OSError:
        return None
    return fields


def joint_rows(fc, project, ticket):
    return [r for r in fc.read_jsonl(fc.state_file("joint", project)) if r.get("ticket") == ticket]


def failed_heads(jrows):
    """The failed joint checks, one per head (the last row of a head decides), oldest first."""
    last = {}
    for r in jrows:
        last[r.get("head")] = r
    return sorted((r for r in last.values() if r.get("result") == "REWORK"), key=lambda r: r.get("ts") or "")


# ---------------------------------------------------------------- reread
def reread_state(fc, project, ticket, cfg=None):
    fails = failed_heads(joint_rows(fc, project, ticket))
    rereads = [r for r in fc.read_jsonl(fc.state_file("reread", project)) if r.get("ticket") == ticket]
    last_fail = fails[-1] if fails else None
    after = [r for r in rereads if not last_fail or (r.get("ts") or "") > (last_fail.get("ts") or "")]
    before = [r for r in rereads if r not in after]
    return {"fails": len(fails), "last_fail": last_fail, "reread": after[-1] if after else None,
            "earlier_reread": before[-1] if before else None, "rereads": len(rereads)}


def owner_allowance(fc, project, ticket):
    return any(a.get("ticket") == ticket and not a.get("used") for a in fc.read_jsonl(fc.state_file("rounds-allow", project)))


def judge_reread(fc, cfg, project, ticket):
    """None when an engineer may start, else {ticket, why}."""
    n_max = reread_after(cfg)
    st = reread_state(fc, project, ticket)
    spec_first = (((cfg or {}).get("fleet") or {}).get("trials") or {}).get("spec_first")
    # A Reread with new cases binds the next engineer however it was ordered: by the joint-check
    # count, or by the PM or owner on an old-flow ticket. 2026-12-04: an owner-ordered Reread on
    # an old-flow ticket had its spec amend skipped, and the engineer built without the cases.
    rr_any = st["reread"] or None
    if spec_first and rr_any and rr_any.get("outcome") in (None, "cases", "plan") and (not n_max or st["fails"] < n_max):
        amended = any(r.get("ticket") == ticket and r.get("kind") == "amend" and (r.get("ts") or "") > (rr_any.get("ts") or "")
                      for r in fc.read_jsonl(fc.state_file("spec", project)))
        if not amended:
            return {"ticket": ticket, "why": ("the Reread is in the pack, but the tester has not added its new cases yet: "
                                              f"spawn the tester in spec mode (`fleet start {ticket} --role tester --mode spec`), "
                                              f"which records `fleet spec amend {ticket}`")}
    if not n_max or st["fails"] < n_max:
        return None
    state, label = plane_names(cfg)
    rr = st["reread"]
    if rr:
        if rr.get("outcome") == "split":
            return {"ticket": ticket, "why": f"the Reread ended in a split ({rr.get('note')}). fleet-board files the parts; "
                                             f"no engineer on {ticket} until it is reshaped"}
        if rr.get("outcome") == "question":
            return {"ticket": ticket, "why": f"the Reread ended in an owner question ({rr.get('note')}). Record it with "
                                             f"`fleet questions add`; when it is answered the planner records "
                                             f"`fleet pack reread {ticket} --outcome cases`"}
        if (((cfg or {}).get("fleet") or {}).get("trials") or {}).get("spec_first"):
            amended = any(r.get("ticket") == ticket and r.get("kind") == "amend" and (r.get("ts") or "") > (rr.get("ts") or "")
                          for r in fc.read_jsonl(fc.state_file("spec", project)))
            if not amended:
                return {"ticket": ticket, "why": ("the Reread is in the pack, but the tester has not added the new cases as "
                                                  f"failing tests yet: spawn the tester in spec mode, which records "
                                                  f"`fleet spec amend {ticket}`")}
        return None
    if owner_allowance(fc, project, ticket):
        return None  # the owner's `fleet rounds allow` still works; the rounds cap uses it
    if st["earlier_reread"]:
        return {"ticket": ticket, "why": (f"{st['fails']} failed joint checks, and the round after the Reread failed too. "
                                          f"Merge what holds and file the rest as a follow-up, or send it to the planner "
                                          f"to split. Only the owner can allow one more round (`fleet rounds allow`)")}
    return {"ticket": ticket, "why": (f"{st['fails']} failed joint checks: Reread. Set the ticket to '{state}' (or keep "
                                      f"Rework and add the label '{label}' when the project has no such state), spawn "
                                      f"fleet-planner to reread the area as a class and update the work pack's case list "
                                      f"(or write a new plan, a split or an owner question), then it records "
                                      f"`fleet pack reread {ticket} --outcome cases|plan|split|question --note \"...\"`")}


def engineer_gate(cwd, text):
    """For the spawn hook: {ticket, why} when this engineer must wait for a Reread, else None."""
    fc = fleetctl()
    if os.path.exists(os.path.join(fc.STATE_HOME, "reread-gate-off")):
        return None
    cfg = fc.project_config(cwd)
    if not jcfg(cfg).get("gates"):
        return None
    ticket = fc.ticket_in(text)
    if not ticket:
        return None
    return judge_reread(fc, cfg, fc.load_registry(cwd).get("_project"), ticket)


def refusal(st):
    fc = fleetctl()
    return (f"joint check: do not start this engineer for {st['ticket']}. {st['why']}. "
            f"(fleet.joint_check.gates; off switch, on the owner's word only: touch {fc.STATE_HOME}/reread-gate-off)")


# ---------------------------------------------------------------- angles
def angles_for(paths, cfg=None):
    custom = jcfg(cfg).get("angles") or {}
    out = {}
    for p in paths:
        hit = []
        for name in ("data", "client", "server"):
            globs = custom.get(name)
            if globs:
                import fnmatch
                if any(fnmatch.fnmatch(p, g) for g in globs):
                    hit.append(name)
            elif re.search(DEFAULT_ANGLE_RX[name], p, re.I):
                hit.append(name)
        if not hit and re.search(r"\.(ts|js|mjs|cjs)$", p) and not custom:
            hit.append("server")
        for h in hit:
            out.setdefault(h, []).append(p)
    return out


def git(cwd, *args):
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


# ---------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(prog="fleet check")
    ap.add_argument("action", choices=["merge", "angles", "reread", "stats", "selftest"])
    ap.add_argument("ticket", nargs="?")
    ap.add_argument("--head")
    ap.add_argument("--base")
    ap.add_argument("--cwd")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--since", help="stats: only tickets whose first joint check is on or after this day (UTC)")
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
    if a.action == "stats":
        project = fc.load_registry(cwd).get("_project")
        st = stats(fc.read_jsonl(fc.state_file("joint", project)), fc.read_jsonl(fc.state_file("verdict", project)),
                   fc.read_jsonl(fc.state_file("prereview", project)), a.since)
        print(json.dumps(st, indent=2) if a.json else stats_text(st, project))
        return 0
    ticket = (a.ticket or "").strip().upper()
    if not fc.TICKET_RE.fullmatch(ticket):
        ap.error("a ticket id is needed: fleet check <merge|angles|reread> <TICKET>")
    cfg = fc.project_config(cwd)
    project = fc.load_registry(cwd).get("_project")
    if a.action == "merge":
        if not a.head:
            ap.error("check merge needs --head: the commit both checks ran on")
        return run_merge(fc, cfg, project, ticket, a.head, a.json, cwd=cwd)
    if a.action == "reread":
        st = judge_reread(fc, cfg, project, ticket)
        print(json.dumps(st) if a.json else ("ok: no Reread needed, an engineer may start" if not st else "REFUSED: " + st["why"]))
        return 3 if st else 0
    # angles
    trunk = ((cfg.get("git") or {}).get("trunk")) or "main"
    base = a.base or f"origin/{trunk}"
    head = a.head
    if not head:
        spec = [r for r in fc.read_jsonl(fc.state_file("spec", project)) if r.get("ticket") == ticket and r.get("branch")]
        head = f"origin/{spec[-1]['branch']}" if spec else "HEAD"
    out = git(cwd, "diff", "--name-only", f"{base}...{head}")
    if out is None:
        print(f"cannot diff {base}...{head} here", file=sys.stderr)
        return 4
    found = angles_for([l for l in out.splitlines() if l], cfg)
    if a.json:
        print(json.dumps({"ticket": ticket, "base": base, "head": head, "angles": {k: len(v) for k, v in found.items()}}))
        return 0
    if not found:
        print(f"{ticket}: no code paths touched between {base} and {head}")
        return 0
    for name in ("client", "server", "data"):
        if name in found:
            print(f"{name} ({len(found[name])} file(s)): {ANGLES[name]}")
    return 0


def tests_only_since(cwd, old, new, cfg=None):
    """True when every file changed from old to new is a test file and old is an ancestor of new."""
    if not cwd or not old or not new:
        return False
    if git(cwd, "merge-base", "--is-ancestor", old, new) is None:
        return False
    out = git(cwd, "diff", "--name-only", f"{old}..{new}")
    if not out:
        return False
    import fleetsize
    scfg = fleetsize.size_cfg(cfg)
    return all(fleetsize.kind_of(p, scfg) in ("test", "ignore") for p in out.splitlines() if p)


def carried_tester(all_rows, head, cwd, cfg, changed=tests_only_since):
    """4.6.9: the tester's verdict at an earlier head carries to `head` when everything after it is tests only.
    The tester's own tests commit after its PASS then needs only the reviewer's look, not a second heavy tester run."""
    for r in reversed([r for r in all_rows if r.get("role") == "tester" and not same_head(r.get("head"), head)]):
        if changed(cwd, r.get("head"), head, cfg):
            return {**r, "carried_from": r.get("head")}
        return None
    return None


# 4.6.22 (owner, 2026-12-05): a small UI-only ticket goes through on the tester alone when its prereview
# at that head is a real clean run. No server, data, contract, permission or money path may be touched.
LIGHT_SENSITIVE_RX = r"(^|/)contracts/|permission|money|payment|expense|payroll|ledger|refund|tenant|audit"


def light_on(fc, cfg):
    return bool(jcfg(cfg).get("light_ui")) or os.path.exists(os.path.join(fc.STATE_HOME, "light-ui-joint-on"))


def diff_paths(cwd, cfg, head):
    trunk = ((cfg.get("git") or {}).get("trunk")) or "main"
    out = git(cwd, "diff", "--name-only", f"origin/{trunk}...{head}") if cwd else None
    return None if out is None else [l for l in out.splitlines() if l]


def light_ui(paths, cfg=None):
    """(ok, why): every path is client-only and none is sensitive."""
    if not paths:
        return False, "no diff to judge"
    found = angles_for(paths, cfg)
    for name in ("server", "data"):
        if found.get(name):
            return False, f"{name} path {found[name][0]}"
    bad = [p for p in paths if re.search(LIGHT_SENSITIVE_RX, p, re.I)]
    if bad:
        return False, f"sensitive path {bad[0]}"
    other = [p for p in paths if p not in (found.get("client") or []) and not re.search(r"(\.spec\.ts|\.e2e-spec\.ts|\.md|\.png|\.json)$", p)]
    if other:
        return False, f"non-client path {other[0]}"
    return True, f"{len(paths)} client-only path(s)"


def light_reviewer(fc, cfg, project, ticket, head, cwd, paths_of=diff_paths):
    """A stand-in reviewer row when the light rule applies, else None."""
    if not light_on(fc, cfg):
        return None
    prows = [r for r in fc.read_jsonl(fc.state_file("prereview", project)) if r.get("ticket") == ticket]
    runs = [r for r in prows if r.get("kind") == "run" and r.get("finished") and same_head(r.get("head"), head)]
    if not runs or runs[-1].get("blocking") != 0:
        return None
    ok, why = light_ui(paths_of(cwd, cfg, head) or [], cfg)
    if not ok:
        return None
    return {"role": "reviewer", "head": head, "blocking": [], "followups": [], "light": why,
            "executor": runs[-1].get("executor"), "model": runs[-1].get("model")}


def demo_gate(fc, cfg, project, ticket):
    """5.0: a ticket that names an approved demo cannot pass without demo/built picture pairs. The rule was
    text since 4.7.0: on one project, 18 tickets named a demo in five days and not one had a pair.
    fleet.joint_check.demo_pairs false turns it off."""
    if jcfg(cfg).get("demo_pairs") is False:
        return []
    import fleetflow
    d = __import__("fleetpack").pack_dir(fc, project, ticket)
    named = fleetflow.named_demo(d)
    if not named:
        return []
    pairs, half = fleetflow.demo_pairs(d)
    if pairs and not half:
        return []
    why = f"one side missing for {', '.join(half)}" if half else "there are none"
    return [{"sev": "P2", "tag": "demo", "ref": "demo", "blocking": True, "found_by": ["gate"], "class": TAG_CLASS["demo"], "loc": None, "key": "demo pairs",
             "text": f"the ticket names an approved demo ({named[:80]}) and needs <case>-demo.png and <case>-built.png pairs in {d}/demo-compare: {why}"}]


def run_merge(fc, cfg, project, ticket, head, as_json, quiet=False, cwd=None, changed=tests_only_since):
    rows = [r for r in fc.read_jsonl(fc.state_file("verdict", project)) if r.get("ticket") == ticket]
    by_role = {}
    for r in rows:
        if same_head(r.get("head"), head):
            by_role[r.get("role")] = r
    if "tester" not in by_role and "reviewer" in by_role:
        c = carried_tester(rows, head, cwd, cfg, changed)
        if c:
            by_role["tester"] = c
    if "reviewer" not in by_role and "tester" in by_role:
        lr = light_reviewer(fc, cfg, project, ticket, head, cwd)
        if lr:
            by_role["reviewer"] = lr
    missing = [r for r in ROLES if r not in by_role]
    if missing:
        msg = (f"{ticket} at {head[:9]}: no {' or '.join(missing)} verdict yet. The joint check needs both, on this head: "
               f"`fleet verdict {ticket} --role <tester|reviewer> --head {head[:9]} ...`")
        if not quiet:
            print(json.dumps({"ticket": ticket, "head": head, "result": None, "missing": missing}) if as_json else msg)
        return 4
    findings = merge_findings(by_role) + demo_gate(fc, cfg, project, ticket)
    blocking = [f for f in findings if f["blocking"]]
    result = "REWORK" if blocking else "PASS"
    all_prior = joint_rows(fc, project, ticket)
    prior = failed_heads(all_prior)
    fails = len([r for r in prior if not same_head(r.get("head"), head)]) + (1 if blocking else 0)
    state, label = plane_names(cfg)
    n_max = reread_after(cfg)
    if not blocking:
        nxt = ("Open the PR as a draft (`gh pr create --draft --base <trunk> --head <branch>`), label it qa-approved, set the "
               "ticket Approved, and it joins the next group (core/pm/skills/merge-queue.md). Follow-ups go on the board.")
    elif n_max and fails >= n_max:
        nxt = (f"Failed joint check {fails}: Reread. Set the ticket to '{state}' (no such state: keep Rework, add the label "
               f"'{label}'). The engineer spawn is refused until fleet-planner rereads the area as a class and records "
               f"`fleet pack reread {ticket}`.")
    else:
        nxt = (f"Failed joint check {fails}: ticket to Rework. ONE engineer round with this whole report: every class above, "
               f"every item in it, nothing else.")
    pk = __import__("fleetpack")
    d = pk.pack_dir(fc, project, ticket)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"joint-{head[:7]}.md")
    md = report_md(ticket, head, by_role, findings, result, nxt)
    open(path, "w").write(md)
    learned = learn(fc, project, ticket, head, result, all_prior)
    fc.add_jsonl(fc.state_file("joint", project), {
        "ts": fc.now_iso(), "project": project, "ticket": ticket, "head": head, "result": result,
        "blocking": len(blocking), "followups": len(findings) - len(blocking), "fails": fails,
        "executors": {r: who_ran(by_role[r]) for r in ROLES if r in by_role and who_ran(by_role[r])},
        "pack_hash": pk.pack_hash(pk.pack_path(fc, project, ticket)), "report": path, "logged": bool(learned)})
    if quiet:
        pass
    elif as_json:
        print(json.dumps({"ticket": ticket, "head": head, "result": result, "blocking": len(blocking), "fails": fails,
                          "report": path, "findings": [{k: f[k] for k in ("sev", "ref", "class", "found_by", "blocking", "text")}
                                                       for f in findings]}))
    else:
        print(md + f"Report: {path}")
    return 3 if blocking else 0


# ---------------------------------------------------------------- selftest
# ---------------------------------------------------------------- stats
def _model(v):
    return ":".join(x for x in (v.get("executor"), v.get("model")) if x) or "unknown"


def _nblock(v):
    b = v.get("blocking")
    return len(b) if isinstance(b, list) else int(b or 0)


def stats(jrows, vrows, prows, since=None):
    """First-pass rate, one-sided heads per model, and prereview catches and misses, from the logs."""
    by_t = {}
    for r in sorted(jrows, key=lambda r: r.get("ts") or ""):
        if r.get("ticket") and r.get("head"):
            by_t.setdefault(r["ticket"], []).append(r)
    firsts = {}
    for t, rs in by_t.items():
        h = rs[0]["head"]
        first = [r for r in rs if same_head(r.get("head"), h)][-1]    # a re-merge at the same head decides
        if not since or (rs[0].get("ts") or "") >= since:
            firsts[t] = first
    passed = sorted(t for t, r in firsts.items() if r.get("result") == "PASS")
    failed = sorted(t for t, r in firsts.items() if r.get("result") == "REWORK")
    tickets = set(firsts)
    one_sided, per_model = [], {}
    for t in sorted(tickets):
        heads = []
        for r in by_t[t]:
            if not any(same_head(r["head"], h) for h in heads):
                heads.append(r["head"])
        for h in heads:
            last = {}
            for v in vrows:
                if v.get("ticket") == t and v.get("role") in ROLES and same_head(v.get("head"), h):
                    last[v["role"]] = v
            if len(last) < 2:
                continue
            for role in ROLES:
                m = per_model.setdefault(role, {}).setdefault(_model(last[role]), {"heads": 0, "missed": 0})
                m["heads"] += 1
            nt, nr = _nblock(last["tester"]), _nblock(last["reviewer"])
            if (nt == 0) != (nr == 0):
                missed = "reviewer" if nr == 0 else "tester"
                per_model[missed][_model(last[missed])]["missed"] += 1
                one_sided.append({"ticket": t, "head": str(h)[:9], "missed_by": missed,
                                  "model": _model(last[missed]), "caught_by": _model(last["tester" if missed == "reviewer" else "reviewer"])})
    pre = {"caught": {}, "missed": [], "fix_round_short": [], "no_prereview": []}
    for t in sorted(tickets):
        cut = by_t[t][0].get("ts") or "~"
        runs = [r for r in prows if r.get("ticket") == t and r.get("kind") == "run" and r.get("finished")
                and (r.get("ts") or "") <= cut]
        for r in runs:
            if r.get("blocking"):
                pre["caught"][t] = pre["caught"].get(t, 0) + int(r["blocking"])
        if not runs:
            pre["no_prereview"].append(t)
        elif t in failed:
            (pre["missed"] if runs[-1].get("blocking") == 0 else pre["fix_round_short"]).append(t)
    return {"since": since, "tickets": len(tickets), "first_pass": len(passed), "first_pass_tickets": passed,
            "first_fail_tickets": failed, "one_sided": one_sided, "per_model": per_model, "prereview": pre}


def stats_text(st, project):
    n = st["tickets"]
    pre = st["prereview"]
    ran = n - len(pre["no_prereview"])
    lines = [f"joint checks · {project}" + (f" · since {st['since']}" if st["since"] else ""),
             f"first pass: {st['first_pass']}/{n}" + (f" ({100 * st['first_pass'] // n}%)" if n else ""),
             f"prereview: ran before the first joint check on {ran}/{n}; caught "
             f"{sum(pre['caught'].values())} blocking on {len(pre['caught'])} ticket(s); "
             f"passed clean and the joint check failed: {len(pre['missed'])}"
             + (f" ({', '.join(pre['missed'])})" if pre["missed"] else "")
             + f"; blocked, fix round still failed: {len(pre['fix_round_short'])}"
             + (f" ({', '.join(pre['fix_round_short'])})" if pre["fix_round_short"] else "")]
    for role in ROLES:
        ms = st["per_model"].get(role) or {}
        if ms:
            lines.append(f"{role}s, missed what the other half caught: " + "; ".join(
                f"{m} {v['missed']}/{v['heads']}" for m, v in sorted(ms.items(), key=lambda kv: -kv[1]["heads"])))
    for o in st["one_sided"][-8:]:
        lines.append(f"  {o['ticket']} {o['head']}: {o['missed_by']} {o['model']} passed, {o['caught_by']} blocked")
    return "\n".join(lines)


def selftest(check):
    import shutil
    import tempfile
    fc = fleetctl()
    d = tempfile.mkdtemp(prefix="fleetjoint-")
    old, old_now = fc.STATE_HOME, fc.now_iso
    clock = [0]

    def tick():
        clock[0] += 1
        return f"2026-12-04T10:{clock[0] // 60:02d}:{clock[0] % 60:02d}Z"
    try:
        fc.STATE_HOME = d
        fc.now_iso = tick
        P, T = "st", "JC-1"
        f = lambda sev, tag, text, ref=None: {"sev": sev, "tag": tag, "ref": ref or tag, "text": text}
        add_v = lambda role, head, blocking=(), follow=(), t=T: fc.add_jsonl(fc.state_file("verdict", P), {
            "ticket": t, "project": P, "role": role, "head": head, "blocking": list(blocking), "followups": list(follow)})
        cfg = {"fleet": {"joint_check": {"gates": True}}}
        check("joint: no verdicts yet is incomplete", run_merge(fc, cfg, P, T, "aaa1111", True, quiet=True), 4)
        pd = __import__("fleetpack").pack_dir(fc, "st-demo", "JC-D")
        os.makedirs(os.path.join(pd, "demo-compare"))
        with open(os.path.join(pd, "ticket.md"), "w") as fh:
            fh.write("Demo: docs/x-demo.html, case A2\n")
        for role in ("tester", "reviewer"):
            fc.add_jsonl(fc.state_file("verdict", "st-demo"), {"ticket": "JC-D", "role": role, "head": "ddd4444", "blocking": [], "followups": []})
        go = lambda: run_merge(fc, cfg, "st-demo", "JC-D", "ddd4444", True, quiet=True)
        first = go()
        for side in ("demo", "built"):
            open(os.path.join(pd, "demo-compare", f"A2-375-{side}.png"), "w").close()
        check("joint: two passes do not pass a demo ticket without its pictures", (first, go()), (3, 0))
        check("joint: no demo named, no demo gate", demo_gate(fc, cfg, P, T), [])
        nd = __import__("fleetpack").pack_dir(fc, "st-demo", "JC-N")
        os.makedirs(nd)
        for n, text in (("ticket.md", "Demo: none\n"), ("work-pack.md", "the parent's docs/x-demo.html\n")):
            with open(os.path.join(nd, n), "w") as fh:
                fh.write(text)
        said_none = demo_gate(fc, cfg, "st-demo", "JC-N")
        os.remove(os.path.join(nd, "ticket.md"))
        check("joint: Demo none in the ticket ends the search, else the work pack counts", (said_none, len(demo_gate(fc, cfg, "st-demo", "JC-N"))), ([], 1))
        ui = ["libs/client/shell/a.component.scss", "apps/client/src/app/shell/b.component.ts",
              "apps/client-e2e/src/shell/b.spec.ts", "apps/client/src/assets/i18n/ar/common.json"]
        check("light: client-only paths pass", light_ui(ui)[0], True)
        check("light: a server path fails", light_ui(ui + ["libs/server/feature-x/src/a.service.ts"])[0], False)
        check("light: a prisma path fails", light_ui(ui + ["libs/server/data-access/prisma/x.prisma"])[0], False)
        check("light: a permission screen fails", light_ui(["libs/client/feature-settings/src/permission-matrix.component.ts"])[0], False)
        check("light: a contract fails", light_ui(ui + ["contracts/PERMISSIONS_CONTRACT.md"])[0], False)
        LT = "JC-L"
        fc.add_jsonl(fc.state_file("prereview", P), {"ticket": LT, "kind": "run", "finished": True, "blocking": 0,
                                                     "head": "ccc3333", "executor": "antigravity", "model": "gemini-4-neon"})
        paths = lambda cwd, cfg, head: ui
        check("light: off by default", light_reviewer(fc, cfg, P, LT, "ccc3333", None, paths), None)
        lcfg = {"fleet": {"joint_check": {"gates": True, "light_ui": True}}}
        check("light: on, clean prereview, UI only stands in",
              bool(light_reviewer(fc, lcfg, P, LT, "ccc3333", None, paths)), True)
        check("light: no clean prereview at this head, no stand-in",
              light_reviewer(fc, lcfg, P, LT, "ddd4444", None, paths), None)
        check("light: server path, no stand-in", light_reviewer(
            fc, lcfg, P, LT, "ccc3333", None, lambda c, g, h: ui + ["libs/server/x.ts"]), None)
        add_v("reviewer", "aaa1111", [f("P2", "path", "[tenant scope] libs/x/a.ts:12 no tenant on update", "path:1")],
              [f("P3", "other", "rename x")])
        check("joint: one verdict is still incomplete", run_merge(fc, cfg, P, T, "aaa1111", True, quiet=True), 4)
        add_v("tester", "aaa1111", [f("P1", "path", "libs/x/a.ts:12 update writes another tenant's row", "path:1"),
                                    f("P2", "case", "case 3: refund twice books twice", "case:3")])
        merged = merge_findings({"reviewer": fc.read_jsonl(fc.state_file("verdict", P))[0],
                                 "tester": fc.read_jsonl(fc.state_file("verdict", P))[1]})
        check("joint: the same file:line and tag from both is one finding", len(merged), 3)
        top = next(x for x in merged if x["loc"] == "libs/x/a.ts:12")
        check("joint: the higher severity wins", top["sev"], "P1")
        check("joint: both roles are named", sorted(top["found_by"]), ["reviewer", "tester"])
        check("joint: a bracketed class names the group", top["class"], "tenant scope")
        two = merge_findings({"tester": {"blocking": [f("P1", "case", "[lock] a.ts:4 books twice", "case:1")]},
                              "reviewer": {"blocking": [f("P2", "diff", "[lock] a.ts:4 no row lock")]}})
        check("joint: one file:line in one named class folds across tags", (len(two), two[0]["sev"]), (1, "P1"))
        check("joint: one file:line in different classes stays apart",
              len(merge_findings({"tester": {"blocking": [f("P2", "case", "[lock] a.ts:4 x", "case:1")]},
                                  "reviewer": {"blocking": [f("P2", "diff", "[i18n] a.ts:4 y")]}})), 2)
        check("joint: the merged result is REWORK", run_merge(fc, cfg, P, T, "aaa1111", True, quiet=True), 3)
        rep = open(os.path.join(d, "packs", P, T, "joint-aaa1111.md")).read()
        check("joint: the report groups by class", ("### tenant scope (1)" in rep, "### spec cases (1)" in rep), (True, True))
        check("joint: the report has one result line", rep.count("Result: REWORK"), 1)
        check("joint: one failure is not a Reread yet", judge_reread(fc, cfg, P, T), None)
        add_v("reviewer", "bbb2222", [f("P2", "diff", "new bug")])
        add_v("tester", "bbb2222")
        check("joint: a second failure is REWORK", run_merge(fc, cfg, P, T, "bbb2222", True, quiet=True), 3)
        check("joint: the report says Reread", "Reread" in open(os.path.join(d, "packs", P, T, "joint-bbb2222.md")).read(), True)
        check("joint: running merge again on a head does not count twice", reread_state(fc, P, T)["fails"], 2)
        run_merge(fc, cfg, P, T, "bbb2222", True, quiet=True)
        check("joint: still two after a rerun", reread_state(fc, P, T)["fails"], 2)
        st = judge_reread(fc, cfg, P, T)
        check("reread: two failures refuse the engineer", "Reread" in (st or {}).get("why", ""), True)
        check("reread: the refusal names the state and the label", ("'Reread'" in st["why"], "'reread'" in st["why"]), (True, True))
        cfg2 = {"plane": {"states": {"reread": "Re-read"}}, "fleet": {"joint_check": {"gates": True}}}
        check("reread: the state name comes from config", "'Re-read'" in judge_reread(fc, cfg2, P, T)["why"], True)
        fc.add_jsonl(fc.state_file("reread", P), {"ticket": T, "ts": fc.now_iso(), "outcome": "split", "note": "two outcomes"})
        check("reread: a split keeps the engineer out", "split" in (judge_reread(fc, cfg, P, T) or {}).get("why", ""), True)
        fc.add_jsonl(fc.state_file("reread", P), {"ticket": T, "ts": fc.now_iso(), "outcome": "cases", "note": "every carrier code"})
        check("reread: a cases reread lets one round go", judge_reread(fc, cfg, P, T), None)
        fails = [{"ticket": T, "project": P, "role": "tester", "outcome": "verify_fail", "ts": f"2026-12-04T09:{i * 20:02d}:00Z",
                  "agent_id": f"a{i}"} for i in (1, 2)]
        rs = fc.round_state(fails, T, P, 2)
        check("reread: the rounds cap lets that one round past without an allowance",
              (rs["allowed"], rs["needs_allowance"], rs.get("via")), (True, False, "reread"))
        cfg3 = {"fleet": {"joint_check": {"gates": True}, "trials": {"spec_first": True}}}
        check("reread: with spec first, the new cases must be failing tests first",
              "spec amend" in (judge_reread(fc, cfg3, P, T) or {}).get("why", ""), True)
        fc.add_jsonl(fc.state_file("spec", P), {"ticket": T, "ts": fc.now_iso(), "kind": "amend", "files": ["t.spec.ts"]})
        check("reread: after the spec amend the round may start", judge_reread(fc, cfg3, P, T), None)
        add_v("reviewer", "ccc3333", [f("P1", "diff", "still broken")])
        add_v("tester", "ccc3333")
        run_merge(fc, cfg, P, T, "ccc3333", True, quiet=True)
        check("reread: after the reread round fails, the cap holds again", fc.reread_cleared(P, T), False)
        check("reread: and the engineer is refused", "round after the Reread failed" in (judge_reread(fc, cfg, P, T) or {}).get("why", ""), True)
        fc.add_jsonl(fc.state_file("rounds-allow", P), {"ticket": T, "used": False, "reason": "owner"})
        check("reread: the owner's allowance still passes it", judge_reread(fc, cfg, P, T), None)
        check("reread: a ticket with no joint check is not gated", judge_reread(fc, cfg, P, "JC-9"), None)
        fc.add_jsonl(fc.state_file("reread", P), {"ticket": "JC-8", "ts": fc.now_iso(), "outcome": "cases", "note": "owner-ordered"})
        check("reread: an owner-ordered Reread waits for the spec amend too",
              "spec amend" in (judge_reread(fc, cfg3, P, "JC-8") or {}).get("why", ""), True)
        fc.add_jsonl(fc.state_file("spec", P), {"ticket": "JC-8", "ts": fc.now_iso(), "kind": "amend", "files": ["t.spec.ts"]})
        check("reread: and goes once the amend is recorded", judge_reread(fc, cfg3, P, "JC-8"), None)
        add_v("reviewer", "ddd4444", follow=[f("P3", "other", "a name")], t="JC-2")
        add_v("tester", "ddd4444", t="JC-2")
        check("joint: no blocking finding is PASS", run_merge(fc, cfg, P, "JC-2", "ddd4444", True, quiet=True), 0)
        # 4.6.9: a tests-only commit after the tester's verdict carries it
        add_v("tester", "fff1111", t="JC-5")
        add_v("reviewer", "fff2222", t="JC-5")
        yes = lambda cwd, old, new, cfg: True
        no = lambda cwd, old, new, cfg: False
        check("carry: code changed after the tester verdict is still incomplete",
              run_merge(fc, cfg, P, "JC-5", "fff2222", True, quiet=True, changed=no), 4)
        check("carry: tests only since the tester verdict passes",
              run_merge(fc, cfg, P, "JC-5", "fff2222", True, quiet=True, changed=yes), 0)
        check("carry: the report says it was carried",
              "carried from fff1111" in open(os.path.join(d, "packs", P, "JC-5", "joint-fff2222.md")).read(), True)
        add_v("tester", "fff3333", t="JC-6")
        check("carry: no reviewer at the new head means no carry",
              run_merge(fc, cfg, P, "JC-6", "fff4444", True, quiet=True, changed=yes), 4)
        # 4.0 (ATK-67): either half on any executor, and history learns the result
        add_v("tester", "eee5555", [f("P2", "case", "case 1: fails")], t="JC-3")
        fc.add_jsonl(fc.state_file("verdict", P), {"ticket": "JC-3", "project": P, "role": "reviewer", "head": "eee5555",
                                                   "blocking": [], "followups": [], "executor": "codex", "model": "gpt-x"})
        fc.append_row(fc.load_registry(None, P), {"type": "spawn", "ts": "2026-12-04T09:00:00Z", "project": P, "ticket": "JC-3",
                                                  "role": "engineer", "executor": "antigravity", "model": "g", "outcome": "pr_opened"})
        run_merge(fc, cfg, P, "JC-3", "eee5555", True, quiet=True)
        jr = [r for r in fc.read_jsonl(fc.state_file("joint", P)) if r.get("ticket") == "JC-3"][-1]
        check("joint: the row names who ran each half", jr.get("executors"), {"reviewer": "codex:gpt-x"})
        rep3 = open(os.path.join(d, "packs", P, "JC-3", "joint-eee5555.md")).read()
        check("joint: the report names the executor", "reviewer (codex:gpt-x): PASS" in rep3, True)
        eng = [r for r in fc.load_rows(fc.load_registry(None, P)) if r.get("ticket") == "JC-3" and r.get("role") == "engineer"][-1]
        check("joint: the engineer row learns the result", (eng.get("joint_pass"), eng.get("joint_first_pass"), eng.get("quality")),
              (False, False, False))
        run_merge(fc, cfg, P, "JC-3", "eee5555", True, quiet=True)
        n_bf = sum(1 for r in fc.read_jsonl(os.path.join(d, "executor-outcomes.jsonl"))
                   if r.get("type") == "backfill" and r.get("ticket") == "JC-3")
        check("joint: a rerun on the same head does not log twice", n_bf, 1)
        # a read-only lane's report goes through the same fleet verdict
        import fleetrework
        res_path = os.path.join(d, "lane-result.json")
        json.dump({"executor": "codex", "model": "gpt-x", "role": "reviewer", "ticket": "JC-4", "cwd": d,
                   "lastMessage": "review — JC-4 · head fff6666\n  REWORK 1 blocking\n"
                                  "`fleet verdict JC-4 --role reviewer --head fff6666 --finding \"P2 diff: a.ts:3 drops tenant\"`"},
                  open(res_path, "w"))
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            code = fleetrework.run_verdict(["--from-result", res_path])
            again = fleetrework.run_verdict(["--from-result", res_path])
        vr = [r for p in os.listdir(d) if p.startswith("verdict-") for r in fc.read_jsonl(os.path.join(d, p)) if r.get("ticket") == "JC-4"]
        check("verdict --from-result: the lane's verdict is recorded with its executor",
              (code, len(vr), vr[0].get("executor") if vr else None, vr[0].get("model") if vr else None), (3, 1, "codex", "gpt-x"))
        check("verdict --from-result: twice records it once", again, 3)
        a = angles_for(["apps/client/src/app/x.component.ts", "libs/server/orders/svc.ts",
                        "libs/server/data-access/prisma/migrations/1/migration.sql", "README.md"])
        check("angles: client, server and data from the paths", sorted(a), ["client", "data", "server"])
        check("angles: docs alone have no angle", angles_for(["docs/a.md"]), {})
        check("angles: config globs replace the defaults",
              sorted(angles_for(["web/x.ts"], {"fleet": {"joint_check": {"angles": {"client": ["web/**"]}}}})), ["client"])
        # stats (4.6.11)
        J = [{"ts": "2026-12-05T01:00:00Z", "ticket": "S-1", "head": "aaa1111", "result": "PASS"},
             {"ts": "2026-12-05T02:00:00Z", "ticket": "S-2", "head": "bbb1111", "result": "REWORK"},
             {"ts": "2026-12-05T03:00:00Z", "ticket": "S-2", "head": "bbb2222", "result": "PASS"},
             {"ts": "2026-12-05T04:00:00Z", "ticket": "S-3", "head": "ccc1111", "result": "REWORK"},
             {"ts": "2026-12-05T04:30:00Z", "ticket": "S-3", "head": "ccc1111", "result": "PASS"},
             {"ts": "2026-12-03T04:00:00Z", "ticket": "S-0", "head": "ddd1111", "result": "REWORK"}]
        V = [{"ticket": "S-2", "role": "tester", "head": "bbb1111ffff", "blocking": [{"sev": "P2"}], "executor": "codex", "model": "t"},
             {"ticket": "S-2", "role": "reviewer", "head": "bbb1111", "blocking": 0, "executor": "ollama", "model": "r"},
             {"ticket": "S-1", "role": "tester", "head": "aaa1111", "blocking": 0, "executor": "codex", "model": "t"},
             {"ticket": "S-1", "role": "reviewer", "head": "aaa1111", "blocking": 0, "executor": "ollama", "model": "r"}]
        Pr = [{"ticket": "S-2", "kind": "run", "finished": True, "blocking": 0, "ts": "2026-12-05T01:30:00Z"},
              {"ticket": "S-1", "kind": "run", "finished": True, "blocking": 3, "ts": "2026-12-05T00:30:00Z"},
              {"ticket": "S-1", "kind": "run", "finished": True, "blocking": 0, "ts": "2026-12-05T00:50:00Z"},
              {"ticket": "S-2", "kind": "run", "finished": True, "blocking": 9, "ts": "2026-12-05T05:00:00Z"}]
        st = stats(J, V, Pr, since="2026-12-04")
        check("stats: first joint check per ticket, a re-merge at that head decides, since drops older",
              (st["tickets"], st["first_pass_tickets"], st["first_fail_tickets"]), (3, ["S-1", "S-3"], ["S-2"]))
        check("stats: a reviewer that passed what the tester blocked is counted against its model",
              (st["per_model"]["reviewer"]["ollama:r"], [o["missed_by"] for o in st["one_sided"]]),
              ({"heads": 2, "missed": 1}, ["reviewer"]))
        check("stats: prereview clean before a failed first joint is a miss; rows after it do not count",
              (st["prereview"]["missed"], st["prereview"]["caught"], st["prereview"]["no_prereview"]),
              (["S-2"], {"S-1": 3}, ["S-3"]))
    finally:
        fc.STATE_HOME, fc.now_iso = old, old_now
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
