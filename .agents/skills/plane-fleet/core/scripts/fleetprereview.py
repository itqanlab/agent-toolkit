#!/usr/bin/env python3
"""fleetprereview: the reviewer's own review, run before the joint check, on another model.

  fleet prereview run <T> [--cwd REPO] [--head SHA] [--branch B] [--base REF]
                          [--exe E --model M --effort L] [--timeout SEC] [--json]
        The engineer runs it after each push. Two parts:
          1. Mechanical checks (no model): files changed outside the work pack and the path list
             (a warning), and spec files the engineer changed after the spec tester's last record
             (blocking: the spec belongs to the tester).
          2. The reviewer's start file (`fleet start <T> --role reviewer`) with the last failed
             joint report attached, run read-only on another model (fleet.prereview.executors,
             first one with budget). It never records a verdict or comments.
        Writes one row to prereview-<project>.jsonl and prints every finding.
        Exit 0 clean, 3 blocking findings, 4 the review did not finish (no executor, timeout).
  fleet prereview check <T> [--cwd REPO] [--json]
        What the spawn gate says: exit 0 when the branch head on origin has a clean prereview
        or a waiver, 3 when not.
  fleet prereview waive <T> --head SHA --reason "..."
        The PM lets a head go to the joint check without a clean prereview (an engineer CAP the
        PM ruled on, a prereview that cannot run). Logged.
  fleet prereview selftest

Why: 2026-12-04/05, one project, 22 tickets under the joint check: 7 passed their first check.
The reviewer found 36 of the 47 blocking findings, the tester 11. The engineer's own review was a
generic `codex review`, so the engineer met the reviewer's checklist (path list, spec cases, the
work pack's bug classes) only when a joint check failed, and each failure cost a full round with a
heavy tester lane. This gives the engineer that same checklist first, on a cheap model.

Gate: with fleet.joint_check.gates on and fleet.prereview.gate on (default on), a tester (not in
spec mode) or a reviewer is refused while the ticket's branch head has no clean prereview. Off
switch, on the owner's word only: touch <state_home>/prereview-gate-off.
Standard library only. Python 3.9.
"""
import argparse, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

DEFAULT_EXECUTORS = [
    # A level, never a model version: fleetmodels.py turns it into what the CLI offers now.
    {"exe": "antigravity", "level": "strong", "effort": "high"},
    {"exe": "codex", "level": "strong", "effort": "high"},
    {"exe": "claude", "level": "strong"},
]
FINDING_LINE = re.compile(r'^\s*(?:[-*]\s*)?(?:FINDING:?\s*)?(P[0-3]\s+(?:diff|case:\s*\S+|ticket:\s*".+?"|path:\s*\d+|newpath|demo|other)\s*:\s*.+)$', re.I)
CLEAN_RE = re.compile(r"^\s*(?:[-*]\s*)?CLEAN\b", re.M)


def fleetctl():
    import fleetctl as fc
    return fc


def pcfg(cfg):
    return (((cfg or {}).get("fleet") or {}).get("prereview") or {})


def joint_on(cfg):
    return bool((((cfg or {}).get("fleet") or {}).get("joint_check") or {}).get("gates"))


def git(cwd, *args, timeout=120):
    r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=timeout)
    return r.stdout.strip() if r.returncode == 0 else ""


def same_head(a, b):
    a, b = str(a or ""), str(b or "")
    return bool(a and b) and (a.startswith(b) or b.startswith(a))


def rows(fc, project, ticket):
    return [r for r in fc.read_jsonl(fc.state_file("prereview", project)) if r.get("ticket") == ticket]


def append(fc, project, row):
    path = fc.state_file("prereview", project)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps(row) + "\n")


def parse_findings(text):
    """[{'sev','tag','ref','text','line'}] from a report: lines in the verdict-tag format."""
    import fleetrework
    out = []
    for line in (text or "").splitlines():
        m = FINDING_LINE.match(line)
        if not m:
            continue
        f = fleetrework.parse_finding(m.group(1))
        if f:
            f["line"] = m.group(1).strip()
            out.append(f)
    return out


def blocking(findings, list_size):
    import fleetrework
    return [f for f in findings if fleetrework.blocks(f, 1, list_size)]


# ---------------------------------------------------------------- mechanical checks
def mechanical(fc, cfg, cwd, project, ticket, base, head):
    """(blocking lines, warning lines) without a model."""
    import fleetrework, fleetspec, fleetstart
    block, warn = [], []
    changed = [p for p in git(cwd, "diff", "--name-only", f"{base}...{head}").splitlines() if p]
    # spec files changed after the spec tester's last record
    st = fleetspec.state(fleetspec.rows_for(fc, project, ticket))
    spec_base, spec_files = st.get("base"), st.get("files")
    if spec_base and spec_files:
        since = [p for p in git(cwd, "diff", "--name-only", f"{spec_base}..{head}").splitlines() if p]
        touched = [p for p in spec_files if p in since]
        # a tester's own commit (spec amend) is fine: only count commits whose subject is not test(...)
        if touched:
            log = git(cwd, "log", "--format=%h %s", f"{spec_base}..{head}", "--", *touched)
            by_eng = [l for l in log.splitlines() if l and not re.match(r"^\S+ (test|spec)(\(|:)", l)]
            if by_eng:
                block.append(f"P2 other: spec files changed by a non-test commit after the spec record "
                             f"{str(spec_base)[:9]}: {', '.join(touched)} ({len(by_eng)} commit(s), first: {by_eng[-1]}). "
                             f"The spec belongs to the tester: revert, or ask the PM for a spec amend.")
    # files outside the work pack and the path list
    known = []
    wp = os.path.join(fleetstart.pack_dir(fc, project, ticket), "work-pack.md")
    try:
        known += fleetstart.paths_in_text(open(wp).read())
    except OSError:
        pass
    _, items, _ = fleetrework.path_list(fleetrework.rows(fc, "paths", project, ticket))
    for it in items:
        known += fleetstart.paths_in_text(str(it))
    # path list items whose file the diff never touches: the reviewer's `path:N` finding, early
    untouched = []
    for n, it in enumerate(items, 1):
        files = [f.split(":")[0] for f in fleetstart.paths_in_text(str(it))]
        files = [f for f in files if "." in os.path.basename(f)]
        if files and not any(f in changed or any(c.endswith(f) for c in changed) for f in files):
            untouched.append(f"{n} ({files[0]})")
    if untouched:
        warn.append(f"path list item(s) with no change in the diff: {', '.join(untouched)}. Fix each, or say in "
                    f"the handoff why it already holds (file:line).")
    known += list(spec_files or [])
    known = [k.split(":")[0] for k in known]
    if known:
        def owned(p):
            return any(p == k or p.startswith(k.rstrip("/") + "/") or k.endswith(p) or p.endswith(k)
                       or fleetstart.glob_hit(k, p) for k in known)
        skip = re.compile(r"(\.spec\.ts|\.test\.ts|\.e2e-spec\.ts|/i18n/|\.snap|\.png|package\.json|lock)")
        outside = [p for p in changed if not owned(p) and not skip.search(p)]
        if outside:
            warn.append(f"{len(outside)} changed file(s) not in the work pack or path list: {', '.join(outside[:12])}"
                        + (" ..." if len(outside) > 12 else "") + ". Name each in the handoff with why.")
    return block, warn, len(items)


# ---------------------------------------------------------------- the model review
PRE_HEADER = """# PREREVIEW (before the joint check)

Mode: prereview

You are the reviewer, run early. The engineer of {ticket} asked for this review of branch
`{branch}` at head `{head}` (base `{base}`), before the tester and the real reviewer see it.
Do exactly what the reviewer card below says, with these changes:

- **Do not run `fleet verdict` and do not print `fleet verdict` commands, do not comment on Plane or GitHub, change nothing.**
- Write every finding on its own line, in the verdict-tag format, starting with `FINDING `:
  `FINDING P2 path:3: [class] libs/x/y.ts:120 what is wrong and where its siblings are`
- Check every bug class in the work pack against every instance in the diff, at once.
- When a failed joint report is attached below, check that every blocking item in it is fixed
  at this head, and that its siblings are fixed too. A blocking item still open is a finding
  with its original tag.
- If nothing blocks, end with one line: `CLEAN`.

"""


def build_brief(fc, cwd, project, ticket, branch, base, head, out_dir):
    start = os.path.join(out_dir, "start-reviewer.md")
    r = subprocess.run(["python3", os.path.join(HERE, "fleetstart.py"), "start", ticket, "--role", "reviewer",
                        "--cwd", cwd, "--branch", branch, "--base", base, "--head", head, "--out", start],
                       capture_output=True, text=True, timeout=180)
    body = open(start).read() if r.returncode == 0 and os.path.exists(start) else f"Ticket {ticket}.\n"
    joint = ""
    pdir = __import__("fleetstart").pack_dir(fc, project, ticket)
    try:
        js = sorted((os.path.join(pdir, f) for f in os.listdir(pdir) if f.startswith("joint-") and f.endswith(".md")
                     and f != f"joint-{head[:7]}.md"),   # never the report for this head
                    key=os.path.getmtime)
        for j in reversed(js):
            t = open(j).read()
            if "Result: REWORK" in t:
                joint = f"\n\n## The last failed joint report ({os.path.basename(j)})\n\n" + t
                break
    except OSError:
        pass
    brief = os.path.join(out_dir, "brief.md")
    with open(brief, "w") as f:
        f.write(PRE_HEADER.format(ticket=ticket, branch=branch, head=head, base=base) + body + joint)
    return brief


def run_lane(cwd, ticket, brief, out, ex, timeout):
    cmd = ["node", os.path.join(HERE, "run-lane.mjs"), ex["exe"], "--model", ex["model"], "--role", "reviewer",
           "--ticket", ticket, "--cwd", cwd, "--brief", brief, "--out", out, "--sandbox", "read-only",
           "--timeout", str(timeout)]
    if ex.get("effort"):
        cmd += ["--effort", ex["effort"]]
    env = dict(os.environ)
    env.pop("FLEET_LANE", None)          # this is its own lane, not a turn of the engineer's
    env["FLEET_PREREVIEW"] = "1"         # run-lane must not record its report as a reviewer verdict
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 300, env=env)
    msg = ""
    try:
        msg = open(os.path.join(out, "last-message.txt")).read()
    except OSError:
        pass
    return r.returncode, msg


def live_chain(fc, cwd, chain, check=None):
    """(executors that may run now, why each other one is skipped). A held executor (quota, 429,
    backoff) or a disabled one is skipped instead of tried: 2026-12-05, Neon was on a 429 hold for
    three hours and a lane started on it hangs until its timeout (40 min) before the next is tried."""
    try:
        reg = fc.load_registry(cwd)
    except Exception:
        return chain, []
    import fleetmodels
    if fleetmodels.ensure(reg, fc.STATE_HOME):
        reg = fc.load_registry(cwd)
    notes, st, named = [], fleetmodels.load(fc.STATE_HOME), []
    for ex in chain:
        off = fc.disabled(reg, ex["exe"])
        got = ex if off else fleetmodels.settle(reg, st, {**ex, "executor": ex["exe"]}, notes)
        if got:
            named.append({k: v for k, v in got.items() if k in ("exe", "model", "effort")} | ({"model": ex.get("model") or ex.get("level")} if off else {}))
    chain = named
    # The model that built the ticket reads its own code last (FLEET_OWNER_MODEL is set by `fleet flow`).
    chain.sort(key=lambda ex: f"{ex['exe']}:{ex['model']}" == os.environ.get("FLEET_OWNER_MODEL"))
    check = check or (lambda e: fc.budget_check(reg, e))
    live, skipped = [], []
    for ex in chain:
        if fc.disabled(reg, ex["exe"]):
            skipped.append(f"{ex['exe']}:{ex['model']} (disabled)")
            continue
        st = check(ex["exe"])
        if st.get("state") != "ok":
            skipped.append(f"{ex['exe']}:{ex['model']} ({st.get('state')}: {st.get('note') or 'over budget'})")
            continue
        live.append(ex)
    return live, skipped


def brief_base(fc, project, ticket):
    """The base the PM gave the engineer: the last `Base: origin/<ref>` in its start file (a ticket
    stacked on an open group branch), or None. 2026-12-05: HLMNA-1861 sat on a group branch, and a
    diff against the trunk showed 211 files instead of the ticket's own."""
    import fleetstart
    try:
        text = open(os.path.join(fleetstart.pack_dir(fc, project, ticket), "start-engineer.md")).read()
    except OSError:
        return None
    refs = re.findall(r"Base:\s*`?(origin/[\w./-]+)`?", text)
    return refs[-1] if refs else None


def run(a):
    fc = fleetctl()
    cwd = os.path.abspath(a.cwd or os.getcwd())
    cfg = fc.project_config(cwd)
    project = fc.project_of(cwd)
    ticket = a.ticket.strip().upper()
    branch = a.branch or git(cwd, "rev-parse", "--abbrev-ref", "HEAD")
    trunk = ((cfg.get("git") or {}).get("trunk")) or "develop"
    base = a.base or brief_base(fc, project, ticket) or f"origin/{trunk}"
    if branch and branch != "HEAD":
        git(cwd, "fetch", "-q", "origin", branch)
    head = a.head or git(cwd, "rev-parse", f"origin/{branch}") or git(cwd, "rev-parse", "HEAD")
    if not head:
        print("prereview: no head to review (push the branch first)", file=sys.stderr)
        return 2
    local = git(cwd, "rev-parse", "HEAD")
    if local and not same_head(local, head):
        print(f"prereview: note, your local HEAD {local[:9]} is not origin/{branch} {head[:9]}; "
              f"the review reads the pushed head. Push first.", file=sys.stderr)
    out_dir = tempfile.mkdtemp(prefix=f"prereview-{ticket}-{head[:7]}-",
                               dir=os.environ.get("TMPDIR") or "/tmp")
    mblock, mwarn, list_size = mechanical(fc, cfg, cwd, project, ticket, base, head)
    brief = build_brief(fc, cwd, project, ticket, branch, base, head, out_dir)
    chain = [{"exe": a.exe, "model": a.model, "effort": a.effort}] if a.exe else \
        (pcfg(cfg).get("executors") or DEFAULT_EXECUTORS)
    timeout = int(a.timeout or pcfg(cfg).get("timeout_sec") or 2400)
    if not a.exe:
        chain, skipped = live_chain(fc, cwd, chain)
        for s in skipped:
            print(f"prereview: skipping {s}", file=sys.stderr)
    used, msg, code = None, "", None
    for ex in chain:
        lane_out = os.path.join(out_dir, f"lane-{ex['exe']}")
        code, msg = run_lane(cwd, ticket, brief, lane_out, ex, timeout)
        if code == 0 and msg.strip():
            used = ex
            break
        print(f"prereview: {ex['exe']}:{ex['model']} did not finish (exit {code}); trying the next", file=sys.stderr)
    findings = parse_findings(msg) if used else []
    findings += [dict(f, line=l) for l in mblock for f in [__import__("fleetrework").parse_finding(l)] if f]
    blk = blocking(findings, list_size)
    finished = bool(used) and (bool(findings) or bool(CLEAN_RE.search(msg)))
    report = os.path.join(out_dir, "report.md")
    with open(report, "w") as f:
        f.write(f"# Prereview {ticket} at {head[:9]}\n\n" + (msg or "(no review)") +
                ("\n\n## Mechanical\n" + "\n".join(mblock + ["warning: " + w for w in mwarn]) if (mblock or mwarn) else ""))
    row = {"ts": fc.now_iso(), "project": project, "ticket": ticket, "branch": branch, "head": head,
           "kind": "run", "finished": finished, "blocking": len(blk), "findings": len(findings),
           "warnings": mwarn, "executor": f"{used['exe']}:{used['model']}" if used else None, "report": report}
    row["class_signal"] = class_signal(rows(fc, project, ticket), head, len(blk))
    append(fc, project, row)
    if a.json:
        print(json.dumps(dict(row, blocking_lines=[f["line"] for f in blk],
                              other_lines=[f["line"] for f in findings if f not in blk]), indent=2))
    else:
        state = "DID NOT FINISH" if not finished else ("BLOCKING" if blk else "CLEAN")
        print(f"prereview {ticket} at {head[:9]}: {state} · {len(blk)} blocking · {len(findings)} findings"
              f" · {row['executor'] or 'no executor'} · report {report}")
        for f in blk:
            print(f"  BLOCKS  {f['line']}")
        for f in findings:
            if f not in blk:
                print(f"  note    {f['line']}")
        for w in mwarn:
            print(f"  warning {w}")
        if row["class_signal"]:
            print(f"  CLASS   {CLASS_NOTE}")
    if not finished:
        return 4
    return 3 if blk else 0


# ---------------------------------------------------------------- gate
def head_ok(prows, head, jrows=None):
    """(ok, why) for one head from the prereview rows (and, from 4.6.12, the joint rows)."""
    mine = [r for r in prows if same_head(r.get("head"), head)]
    if any(r.get("kind") == "waive" for r in mine):
        return True, "waived"
    runs = [r for r in mine if r.get("kind") == "run" and r.get("finished")]
    if not runs:
        # 4.6.12: the joint check after a failed joint check is a recheck of the failed items, and
        # it reads the last failed report itself. The PM waived the prereview by hand on every one
        # (2026-12-05: 1850 twice, 1860), so it passes here. A run at this head still decides.
        failed = [r for r in (jrows or []) if r.get("result") == "REWORK" and not same_head(r.get("head"), head)]
        if failed:
            return True, f"recheck after the failed joint check at {str(failed[-1].get('head'))[:9]}"
        # 4.6.0: after a CLASS run the PM sends one class round and then the joint check, with no
        # further prereview. A later head with no run of its own passes on that CLASS row.
        cls = [r for i, r in enumerate(prows) if r.get("kind") == "run" and r.get("finished")
               and not same_head(r.get("head"), head)
               and (r.get("class_signal") or class_signal(prows[:i], r.get("head"), r.get("blocking") or 0))]
        if cls:
            return True, f"class round after CLASS at {str(cls[-1].get('head'))[:9]}"
    if runs and runs[-1].get("blocking") == 0:
        return True, "clean"
    if runs:
        return False, f"the prereview at {str(head)[:9]} has {runs[-1].get('blocking')} blocking finding(s)"
    return False, f"no finished prereview at the branch head {str(head)[:9]}"


def judge(fc, cfg, cwd, project, ticket):
    """None when the joint check may start, else {ticket, head, why}."""
    prows = rows(fc, project, ticket)
    branch = next((r.get("branch") for r in reversed(prows) if r.get("branch")), None)
    remote = {}
    for line in git(cwd, "ls-remote", "origin", f"*{ticket}*", timeout=60).splitlines():
        sha, _, ref = line.partition("\t")
        if ref.startswith("refs/heads/") and re.search(rf"(?<![\w]){re.escape(ticket)}(?!\d)", ref, re.I):
            remote[ref[len("refs/heads/"):]] = sha
    if not branch or branch not in remote:
        if len(remote) != 1:
            return None                   # no branch, or several parts: nothing one gate can judge
        branch = next(iter(remote))
    head = remote.get(branch)
    if not head:
        return None
    jrows = [r for r in fc.read_jsonl(fc.state_file("joint", project)) if r.get("ticket") == ticket]
    ok, why = head_ok(prows, head, jrows)
    if ok:
        return None
    # tests pushed by a tester after a clean prereview do not need a new one
    clean = [r for r in prows if r.get("kind") in ("run", "waive") and (r.get("kind") == "waive" or (r.get("finished") and r.get("blocking") == 0))]
    if clean:
        last = clean[-1].get("head")
        git(cwd, "fetch", "-q", "origin", branch)
        log = git(cwd, "log", "--format=%s", f"{last}..{head}")
        if log and all(re.match(r"^(test|spec)(\(|:)", s) for s in log.splitlines() if s):
            return None
    return {"ticket": ticket, "head": head, "branch": branch, "why": why}


def joint_gate(cwd, text, role, mode):
    """For fleetgates: {ticket, why} when this tester or reviewer must wait, else None."""
    fc = fleetctl()
    if role not in ("tester", "reviewer") or mode in ("spec", "case-list", "pack", "group", "prereview"):
        return None
    if os.path.exists(os.path.join(fc.STATE_HOME, "prereview-gate-off")):
        return None
    cfg = fc.project_config(cwd)
    if not joint_on(cfg) or pcfg(cfg).get("gate") is False:
        return None
    ticket = fc.ticket_in(text)
    if not ticket:
        return None
    return judge(fc, cfg, cwd, fc.project_of(cwd), ticket)


def refusal(st):
    fc = fleetctl()
    return (f"prereview: do not start the joint check for {st['ticket']} yet. {st['why']} "
            f"(origin/{st['branch']}). The engineer runs `fleet prereview run {st['ticket']}` after its push "
            f"and fixes every blocking finding; the PM may `fleet prereview waive {st['ticket']} --head <sha> "
            f"--reason ...`. (fleet.prereview.gate; off switch, on the owner's word only: touch "
            f"{fc.STATE_HOME}/prereview-gate-off)")


# ---------------------------------------------------------------- cli
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "prereview":
        argv = argv[1:]
    ap = argparse.ArgumentParser(prog="fleet prereview")
    ap.add_argument("action", choices=["run", "check", "waive", "show", "selftest"])
    ap.add_argument("ticket", nargs="?")
    ap.add_argument("--cwd")
    ap.add_argument("--head")
    ap.add_argument("--branch")
    ap.add_argument("--base")
    ap.add_argument("--exe")
    ap.add_argument("--model")
    ap.add_argument("--effort")
    ap.add_argument("--timeout")
    ap.add_argument("--reason")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "selftest":
        return selftest()
    if not a.ticket:
        ap.error("a ticket id is needed")
    fc = fleetctl()
    cwd = os.path.abspath(a.cwd or os.getcwd())
    project = fc.project_of(cwd)
    t = a.ticket.strip().upper()
    if a.action == "run":
        return run(a)
    if a.action == "waive":
        if not a.head or not a.reason:
            ap.error("waive needs --head and --reason")
        append(fc, project, {"ts": fc.now_iso(), "project": project, "ticket": t, "head": a.head,
                             "branch": a.branch, "kind": "waive", "reason": a.reason})
        print(f"prereview waived for {t} at {a.head[:9]}: {a.reason}")
        return 0
    if a.action == "show":
        for r in rows(fc, project, t):
            print(json.dumps(r))
        return 0
    st = judge(fc, fc.project_config(cwd), cwd, project, t)
    if a.json:
        print(json.dumps({"ok": st is None, **(st or {})}))
    else:
        print("ok: the joint check may start" if st is None else refusal(st))
    return 0 if st is None else 3


CLASS_NOTE = ("a fix round was pushed and this run still finds new blocking lines: the rule holds in more places "
              "than the fixes reached. Do not fix these lines one by one. Report CAP with CLASS; the PM sends one "
              "class round that lists every place or state the rule must hold in (a table in the handoff), with a "
              "test per row in a NEW test file (the tester's spec files are locked: an edit there refuses the joint "
              "check). A ruled change to a spec file goes to a spec amend (`fleet spec amend`) after the round. Then "
              "the joint check without another prereview. (2026-12-05: HLMNA-1865 and HLMNA-1848 each found one new "
              "line per run for 3 runs; HLMNA-1829's class round put its row tests in 3 spec files.)")


def class_signal(prows, head, n_blocking):
    """True when this run blocks and an earlier finished run at another head blocked too: the fix
    round between them did not reach the whole rule."""
    if not n_blocking:
        return False
    return any(r.get("kind") == "run" and r.get("finished") and (r.get("blocking") or 0) > 0
               and not same_head(r.get("head"), head) for r in prows)


def selftest():
    fails = []

    def check(name, got, want):
        ok = got == want
        print(f"{'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f": got {got!r}, want {want!r}"))
        if not ok:
            fails.append(name)

    text = ("Review done.\nFINDING P2 path:3: [drawer state] a.ts:10 stale preview\n"
            "- FINDING P3 other: name\nP1 diff: b.ts:2 drops tenant\nnot a finding P2 path:1: x\n")
    fs = parse_findings(text)
    check("parse: three tagged lines", [f["sev"] + " " + f["tag"] for f in fs], ["P2 path", "P3 other", "P1 diff"])
    check("blocking: P1 and an in-list P2", [f["sev"] for f in blocking(fs, 5)], ["P2", "P1"])
    check("blocking: a P2 path past the list does not block", [f["sev"] for f in blocking(fs, 2)], ["P1"])
    check("base from a stacked brief", re.findall(r"Base:\s*`?(origin/[\w./-]+)`?", "- Base: develop\nBase: `origin/build/g-18` (PR #1)")[-1], "origin/build/g-18")
    check("clean line", bool(CLEAN_RE.search("all checked\nCLEAN\n")), True)
    check("head ok: clean run", head_ok([{"kind": "run", "finished": True, "blocking": 0, "head": "abc1234def"}], "abc1234"), (True, "clean"))
    check("head ok: blocking run", head_ok([{"kind": "run", "finished": True, "blocking": 2, "head": "abc1234"}], "abc1234")[0], False)
    check("head ok: other head", head_ok([{"kind": "run", "finished": True, "blocking": 0, "head": "abc1234"}], "fff0000")[0], False)
    check("head ok: unfinished run", head_ok([{"kind": "run", "finished": False, "blocking": 0, "head": "abc1234"}], "abc1234")[0], False)
    check("head ok: waiver", head_ok([{"kind": "waive", "head": "abc1234"}], "abc1234"), (True, "waived"))
    check("gate: spec-mode tester is never held", joint_gate("/", "HLMNA-1 x", "tester", "spec"), None)
    check("gate: engineer is never held", joint_gate("/", "HLMNA-1 x", "engineer", None), None)
    check("gate: the prereview lane itself is never held", joint_gate("/", "HLMNA-1 x", "reviewer", "prereview"), None)
    import fleetgates
    check("brief header carries its mode", fleetgates.mode_of(PRE_HEADER.format(ticket="T-1", branch="b", head="h", base="o")), "prereview")
    fc = fleetctl()
    st = {"x1": "hold", "x2": "ok", "x3": "ok"}
    three = [{"exe": e, "model": "m"} for e in st]
    old_load, fc.load_registry = fc.load_registry, lambda *a, **k: {"executors": {}}
    try:
        live, skipped = live_chain(fc, os.getcwd(), three, check=lambda e: {"state": st[e]})
        check("chain: a held executor is skipped, not tried", ([e["exe"] for e in live], len(skipped)), (["x2", "x3"], 1))
        os.environ["FLEET_OWNER_MODEL"] = "x2:m"
        live, _ = live_chain(fc, os.getcwd(), three, check=lambda e: {"state": st[e]})
        check("chain: the model that built it reads it last", [e["exe"] for e in live], ["x3", "x2"])
    finally:
        os.environ.pop("FLEET_OWNER_MODEL", None)
        fc.load_registry = old_load
    two = [{"kind": "run", "finished": True, "blocking": 1, "head": "aaa1111"},
           {"kind": "run", "finished": True, "blocking": 2, "head": "bbb2222"}]
    check("head ok: a class round after CLASS passes", head_ok(two, "ccc3333")[0], True)
    check("head ok: one blocking run is not CLASS", head_ok(two[:1], "ccc3333")[0], False)
    check("head ok: a run at the class-round head still decides", head_ok(two + [{"kind": "run", "finished": True, "blocking": 1, "head": "ccc3333"}], "ccc3333")[0], False)
    jr = [{"result": "REWORK", "head": "aaa1111"}]
    check("head ok: recheck after a failed joint passes", head_ok([], "bbb2222", jr)[0], True)
    check("head ok: no recheck at the failed head itself", head_ok([], "aaa1111", jr)[0], False)
    check("head ok: a passed joint is not a recheck", head_ok([], "bbb2222", [{"result": "PASS", "head": "aaa1111"}])[0], False)
    check("head ok: a blocking run at the recheck head still decides",
          head_ok([{"kind": "run", "finished": True, "blocking": 1, "head": "bbb2222"}], "bbb2222", jr)[0], False)
    prev = [{"kind": "run", "finished": True, "blocking": 1, "head": "aaa1111"}]
    check("class: a second blocking head signals", class_signal(prev, "bbb2222", 2), True)
    check("class: a clean run never signals", class_signal(prev, "bbb2222", 0), False)
    check("class: the same head rerun does not signal", class_signal(prev, "aaa1111", 1), False)
    check("class: a first run does not signal", class_signal([], "bbb2222", 3), False)
    print("prereview selftest:", "FAIL" if fails else "ok")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
