#!/usr/bin/env python3
"""fleet spec: tests first. The tester writes the ticket as failing tests before the build; the
engineer makes them green without touching them. (trial: fleet.trials.spec_first)

  fleet spec mark  <T> --branch B --files f1,f2 --run "<command>" [--sha SHA] [--visual N]
                                                 the tester's spec commit: the definition of done
  fleet spec amend <T> --files f3 --reason "..." [--sha SHA]
                                                 a failed case became a test, or the PM ruled a spec test wrong
  fleet spec waive <T> --reason "..."            the PM: this ticket has nothing a test can hold (docs, config)
  fleet spec green <T> --log FILE                the engineer: the spec passed at this commit
  fleet spec check <T> [--json]                  what the tester gate will say
  fleet spec show  <T>                           the rows recorded for one ticket

Why (2026-12-01, one project, 523 failed test rounds and 57 ticket threads read): first tests
failed 35-52% of the time, and almost every failure was a case the engineer could have run:
a value typed into the real form, two racing requests, the other language, every instance of a
class. The tester found them in minutes, after the build. Its tests were written after the build
too. Spec first moves that same work before the build, so done is a set of failing tests, not
prose the engineer reads its own way.

Gates, in the spawn hook (usage-pacer.py), when the trial is on:
- the first engineer spawn of a ticket needs a spec mark (or a waiver), and no open owner
  question on the ticket (`fleet questions`);
- a tester spawn after the build needs a green record at the branch head, the spec files
  unchanged since the tester's commit, and the branch up to date with its base.
A ticket already in flight when the trial turns on is not gated. Switch file: spec-gate-off.
Plane is MCP only, so every check here is git and the fleet's local state. Standard library only.
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GREEN_RE = re.compile(r"spec exit 0 at ([0-9a-f]{7,40})")


def fleetctl():
    sys.path.insert(0, HERE)
    import fleetctl as fc
    return fc


def trial_on(cfg):
    return bool((((cfg or {}).get("fleet") or {}).get("trials") or {}).get("spec_first"))


def git(cwd, *args, timeout=60):
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None, "git failed to run"
    return (r.stdout.strip(), None) if r.returncode == 0 else (None, (r.stderr.strip().splitlines() or ["git error"])[-1])


# ---------------------------------------------------------------- state
def rows_for(fc, project, ticket):
    return [r for r in fc.read_jsonl(fc.state_file("spec", project)) if r.get("ticket") == ticket]


def state(rows):
    """baseline sha and files (last mark or amend), all spec files, waiver, last green."""
    base, files, waived, green, run = None, [], None, None, None
    for r in rows:
        k = r.get("kind")
        if k == "mark":
            base, files, run = r.get("sha"), list(r.get("files") or []), r.get("run")
        elif k == "amend":
            base = r.get("sha") or base
            files += [f for f in r.get("files") or [] if f not in files]
        elif k == "waive":
            waived = r
        elif k == "green":
            green = r
    return {"base": base, "files": files, "waived": waived, "green": green, "run": run, "marked": base is not None}


def engineer_started(rows, ticket):
    return any(r.get("ticket") == ticket and r.get("role") == "engineer" and r.get("type", "spawn") == "spawn"
               for r in rows)


def open_question(fc, project, ticket):
    for q in fc.read_jsonl(fc.state_file("questions", project)):
        if q.get("ticket") == ticket and not q.get("closed"):
            return q
    return None


# ---------------------------------------------------------------- checks
def changed_spec_files(cwd, base, head_ref, files):
    out, err = git(cwd, "diff", "--name-only", f"{base}..{head_ref}", "--", *files)
    if err:
        return None, err
    return [l for l in out.splitlines() if l], None


def is_current(cwd, base_branch, head_ref):
    """True when origin/<base> is already in the branch (nothing on the base is missing)."""
    if not base_branch:
        return True, None
    _, err = git(cwd, "merge-base", "--is-ancestor", f"origin/{base_branch}", head_ref)
    if err is None:
        return True, None
    return False, err if "not a valid" in (err or "") else None


def verify_problems(cwd, st, branch, base_branch, fetch=True):
    """[] when a post-build tester may start; else the reasons it may not."""
    if fetch:
        git(cwd, "fetch", "-q", "origin", branch, *( [base_branch] if base_branch else []), timeout=120)
    head_ref = f"origin/{branch}"
    head, err = git(cwd, "rev-parse", head_ref)
    if err:
        return [f"branch {branch} is not on origin ({err})"]
    out = []
    g = st.get("green")
    if not g:
        out.append("no green record: the engineer runs the spec and records it with `fleet spec green <T> --log FILE`")
    elif not head.startswith(g.get("sha") or "-") and not (g.get("sha") or "").startswith(head[:7]):
        out.append(f"green record is for {str(g.get('sha'))[:9]}, the branch head is {head[:9]}: run the spec again and record it")
    changed, err = changed_spec_files(cwd, st["base"], head_ref, st["files"])
    if err:
        out.append(f"cannot compare the spec files: {err}")
    elif changed:
        out.append(f"the engineer changed spec files: {', '.join(changed[:5])}. A spec test that is wrong is a SPEC DISPUTE "
                   "for the PM (`fleet spec amend`), never an edit")
    cur, err = is_current(cwd, base_branch, head_ref)
    if not cur:
        out.append(f"the branch is behind origin/{base_branch}: merge it in and run the spec again" if not err else err)
    return out


# ---------------------------------------------------------------- gates (spawn hook)
def engineer_gate(cwd, text):
    """None, or {ticket, why} when this engineer spawn must not start."""
    fc = fleetctl()
    if os.path.exists(os.path.join(fc.STATE_HOME, "spec-gate-off")):
        return None
    cfg = fc.project_config(cwd)
    if not trial_on(cfg):
        return None
    ticket = fc.ticket_in(text)
    if not ticket:
        return None
    reg = fc.load_registry(cwd)
    project = reg.get("_project")
    if engineer_started(fc.load_rows(reg), ticket):
        return None  # in flight, or a rework: the tester gate and the rework cap hold those
    q = open_question(fc, project, ticket)
    if q:
        return {"ticket": ticket, "why": f"owner question {q.get('id')} is open on {ticket}: {str(q.get('text') or '')[:120]}. "
                                          "Decide it first (`fleet questions close`), so the build does not start on a rule that will change"}
    st = state(rows_for(fc, project, ticket))
    if st["waived"] or st["marked"]:
        return None
    return {"ticket": ticket, "why": f"{ticket} has no spec. Spawn a tester in spec mode first "
                                     "(engineering/tester/skills/spec.md); it records `fleet spec mark`. "
                                     f"A ticket a test cannot hold: `fleet spec waive {ticket} --reason \"...\"`"}


def tester_gate(cwd, text, branch_of=None):
    """None, or {ticket, why} when this tester spawn must not start. A spec session (no
    engineer yet) and tickets with no spec mark are not gated."""
    fc = fleetctl()
    if os.path.exists(os.path.join(fc.STATE_HOME, "spec-gate-off")):
        return None
    cfg = fc.project_config(cwd)
    if not trial_on(cfg):
        return None
    ticket = fc.ticket_in(text)
    if not ticket:
        return None
    reg = fc.load_registry(cwd)
    project = reg.get("_project")
    srows = rows_for(fc, project, ticket)
    st = state(srows)
    if not st["marked"] or st["waived"] or not engineer_started(fc.load_rows(reg), ticket):
        return None
    if branch_of:
        pr = branch_of(ticket)
    else:
        import fleetsize
        pr = fleetsize.pr_for_ticket(ticket, cwd)
    if not pr:
        pr = joint_branch(cfg, srows)  # 4.0 joint check: the branch is pushed, the PR comes after the check
    if not pr:
        return None
    problems = verify_problems(cwd, st, pr.get("headRefName"), pr.get("baseRefName"), fetch=branch_of is None)
    if not problems:
        return None
    return {"ticket": ticket, "why": "; ".join(problems)}


def joint_branch(cfg, srows):
    """With fleet.joint_check.gates on there is no PR before the joint check: the spec mark's branch
    against the trunk stands in for it. None when the gate is off or no branch was marked."""
    if not (((cfg or {}).get("fleet") or {}).get("joint_check") or {}).get("gates"):
        return None
    branch = next((r.get("branch") for r in reversed(srows) if r.get("kind") == "mark" and r.get("branch")), None)
    if not branch:
        return None
    return {"headRefName": branch, "baseRefName": ((cfg.get("git") or {}).get("trunk")) or None}


def refusal(st, role):
    fc = fleetctl()
    # 2026-12-04: a PM checked a Reread's spec tester without its mode, read this refusal as a
    # deadlock with the reread gate, and asked the owner for the off switch. A tester in spec mode
    # is not gated here; say so before the switch.
    hint = (f" A tester that writes or amends the spec (a Reread's cases, a spec dispute) is not gated: "
            f"start it with `fleet start {st['ticket']} --role tester --mode spec`." if role == "tester" else "")
    return (f"spec first: do not start this {role} for {st['ticket']}. {st['why']}.{hint} "
            f"(trial fleet.trials.spec_first; off switch, on the owner's word only: touch {fc.STATE_HOME}/spec-gate-off)")


# ---------------------------------------------------------------- cli
# A spec red counts only when the test reached its assertion. A red from the setup (a seed that
# collides, a hook that throws, a module that does not load) tells the engineer nothing and blocks
# the build (2026-12-05, HLMNA-1860a: 9 of 29 reds died on P2002 in the seed).
SETUP_RE = re.compile(r"\bP20\d\d\b|PrismaClient\w*Error|Unique constraint|ECONNREFUSED|Cannot find module|SyntaxError"
                      r"|\b(before|after)(Each|All)\b|hook timed out|in (a |the )?hook|Test suite failed to run", re.I)


def report_reds(path):
    """[(test name, first message line)] for every failing test in a Jest --json or Playwright json report."""
    d = json.load(open(path))
    out = []
    for suite in d.get("testResults") or []:  # Jest
        tests = suite.get("assertionResults") or []
        for t in tests:
            if t.get("status") == "failed":
                out.append((t.get("fullName") or t.get("title") or "?", "\n".join(t.get("failureMessages") or [])))
        if suite.get("status") == "failed" and not any(t.get("status") == "failed" for t in tests):
            out.append((os.path.basename(suite.get("name") or "?") + " (suite)", suite.get("message") or "Test suite failed to run"))

    def walk(su, trail):  # Playwright
        for sp in su.get("specs") or []:
            for t in sp.get("tests") or []:
                res = (t.get("results") or [{}])[-1]
                if res.get("status") in ("failed", "timedOut") or t.get("status") == "unexpected":
                    msg = "\n".join((e.get("message") or "") for e in (res.get("errors") or [res.get("error") or {}]))
                    out.append((" > ".join(trail + [sp.get("title") or "?"]), msg))
        for ch in su.get("suites") or []:
            walk(ch, trail + [ch.get("title") or ""])
    for su in d.get("suites") or []:
        walk(su, [su.get("title") or ""])
    return out


def setup_reds(reds):
    return [(n, m) for n, m in reds if SETUP_RE.search(m or "")]


def green_behind(fc, cwd, project, ticket, fetch=True, pr=None):
    """The reason `spec green` refuses HEAD, or None. Same base as `spec check`: the PR's base, or the
    trunk for a joint-check branch. Without a base (no PR, gate off) nothing is refused."""
    import fleetsize
    try:
        pr = pr or fleetsize.pr_for_ticket(ticket, cwd) or joint_branch(fc.project_config(cwd), rows_for(fc, project, ticket))
    except Exception:
        pr = None
    base = (pr or {}).get("baseRefName")
    if not base:
        return None
    if fetch:
        git(cwd, "fetch", "-q", "origin", base, timeout=120)
    cur, err = is_current(cwd, base, "HEAD")
    if cur:
        return None
    return err or f"HEAD is behind origin/{base}"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fleet spec")
    ap.add_argument("action", choices=["mark", "amend", "waive", "green", "check", "show", "selftest"])
    ap.add_argument("ticket", nargs="?")
    ap.add_argument("--branch")
    ap.add_argument("--sha")
    ap.add_argument("--files", default="")
    ap.add_argument("--run", default="")
    ap.add_argument("--visual", type=int, default=0, help="cases a test cannot hold, checked by eye after the build")
    ap.add_argument("--reason", default="")
    ap.add_argument("--report", default="", help="mark/amend: the red run's JSON report(s), comma-separated (jest --json, playwright --reporter=json)")
    ap.add_argument("--no-report", default="", help="mark/amend: why there is no red run (unit-only planned files)")
    ap.add_argument("--log")
    ap.add_argument("--cwd")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "selftest":
        ok = [True]

        def check(name, got, want):
            ok[0] &= got == want
            print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
        selftest(check)
        print("selftest passed" if ok[0] else "selftest FAILED")
        return 0 if ok[0] else 1
    fc = fleetctl()
    cwd = os.path.abspath(a.cwd or os.getcwd())
    ticket = (a.ticket or "").strip().upper()
    if not fc.TICKET_RE.fullmatch(ticket):
        ap.error("a ticket id is needed: fleet spec <action> <TICKET> ...")
    project = fc.load_registry(cwd).get("_project")
    path = fc.state_file("spec", project)
    files = [f.strip() for f in a.files.split(",") if f.strip()]
    row = {"id": fc.next_id(fc.read_jsonl(path), "p"), "ts": fc.now_iso(), "project": project, "ticket": ticket, "kind": a.action}
    if a.action in ("mark", "amend"):
        if not files:
            ap.error(f"spec {a.action} needs --files: the test files that hold the cases")
        if a.action == "mark" and not (a.branch and a.run):
            ap.error("spec mark needs --branch (the ticket branch the engineer builds on) and --run (the command that runs the spec)")
        if a.action == "amend" and not a.reason.strip():
            ap.error("spec amend needs --reason: the failed case it adds, or the PM ruling it follows")
        reports = [f.strip() for f in a.report.split(",") if f.strip()]
        if not reports and not a.no_report.strip():
            ap.error(f"spec {a.action} needs --report <red run json> (jest --json --outputFile, playwright --reporter=json), "
                     f"or --no-report \"<why>\" for unit-only planned files")
        reds = []
        for rp in reports:
            if not os.path.exists(rp):
                ap.error(f"no report at {rp}")
            try:
                reds += report_reds(rp)
            except (ValueError, OSError) as e:
                ap.error(f"cannot read {rp} as a jest or playwright json report: {e}")
        bad = setup_reds(reds)
        if reports and not reds:
            print("refused: the report has no failing test. A spec is red before the build." + (
                " An amend that corrects existing cases (a wrong fake, a wrong expectation) and adds no new red one "
                "records with --no-report \"correction: <what and why>\" instead, at the commit that holds it, so the "
                "gate's base moves past it (2026-12-05: HLMNA-1861's 4 corrections went unrecorded)"
                if a.action == "amend" else ""), file=sys.stderr)
            return 3
        if bad:
            print(f"refused: {len(bad)} of {len(reds)} red test(s) fail in the setup, not on an assertion. Fix the setup "
                  f"(a seed that collides, a hook that throws) so each one fails on what the ticket promises. An object the "
                  f"ticket's migration creates (a table, a catalog key, a system tag) gets a named expect before the seed "
                  f"(engineering/tester/skills/spec.md):", file=sys.stderr)
            for n, m in bad[:8]:
                print(f"  - {n}: {SETUP_RE.search(m).group(0)} | {(m.strip().splitlines() or [''])[0][:140]}", file=sys.stderr)
            return 3
        sha = a.sha
        if not sha:
            sha, err = git(cwd, "rev-parse", "HEAD")
            if err:
                ap.error(f"no --sha and no git HEAD here: {err}")
        missing = [f for f in files if not os.path.exists(os.path.join(cwd, f))] if not a.sha else []
        if missing:
            ap.error(f"not in this checkout: {', '.join(missing)}")
        # the recorded sha is the base the gate diffs from, so it must hold every spec file. A spec
        # kept local for a new module recorded at the pushed head would read as the engineer's edit
        # once the engineer pushes it (2026-12-05: HLMNA-1865's helper spec, recorded at f88694e,
        # refused the tester as "the engineer changed spec files")
        absent = [f for f in files if git(cwd, "cat-file", "-e", f"{sha}:{f}")[1] is not None]
        if absent:
            ap.error(f"{sha[:9]} does not hold {', '.join(absent)}: pass --sha <the commit that holds the spec files> "
                     f"(for a spec kept local, its local commit)")
        row.update(sha=sha, files=files, branch=a.branch, run=a.run or None, visual=a.visual, reason=a.reason.strip() or None,
                   reds=len(reds) if reports else None, no_report=a.no_report.strip() or None)
        fc.add_jsonl(path, row)
        st = state(rows_for(fc, project, ticket))
        print(f"{ticket}: spec {a.action} {sha[:9]}, {len(st['files'])} spec file(s)"
              + (f", {a.visual} visual case(s)" if a.visual else "") + ". The engineer builds on it and never edits these files.")
        return 0
    if a.action == "waive":
        if not a.reason.strip():
            ap.error("spec waive needs --reason")
        row["reason"] = a.reason.strip()
        fc.add_jsonl(path, row)
        print(f"{ticket}: spec waived ({row['reason']})")
        return 0
    if a.action == "green":
        if not a.log or not os.path.exists(a.log):
            ap.error("spec green needs --log FILE: the spec run's output, ending with `spec exit 0 at <sha>`")
        text = open(a.log, errors="replace").read()
        m = None
        for m in GREEN_RE.finditer(text):
            pass
        head, err = git(cwd, "rev-parse", "HEAD")
        if not m:
            print("refused: the log has no `spec exit 0 at <sha>` line. Run it as "
                  "{ <the spec command>; echo \"spec exit $? at $(git rev-parse HEAD)\"; } > <log> 2>&1", file=sys.stderr)
            return 3
        if head and not head.startswith(m.group(1)):
            print(f"refused: the log is for {m.group(1)}, HEAD is {head[:9]}. Run the spec again on HEAD.", file=sys.stderr)
            return 3
        behind = green_behind(fc, cwd, project, ticket)
        if behind:
            print(f"refused: {behind}. Merge it in additively, run the spec again on the merge, then record it. "
                  "The tester gate refuses a branch behind its base, so a green record here would cost a round.", file=sys.stderr)
            return 3
        row.update(sha=head or m.group(1), log=os.path.abspath(a.log))
        fc.add_jsonl(path, row)
        print(f"{ticket}: spec green at {row['sha'][:9]}. Push this commit; any later commit needs a new green run.")
        return 0
    st = state(rows_for(fc, project, ticket))
    if a.action == "show":
        for r in rows_for(fc, project, ticket):
            print(json.dumps(r))
        return 0
    # check
    import fleetsize
    pr = fleetsize.pr_for_ticket(ticket, cwd) or joint_branch(fc.project_config(cwd), rows_for(fc, project, ticket))
    if not st["marked"]:
        res = {"ok": bool(st["waived"]), "problems": [] if st["waived"] else ["no spec mark"]}
    elif not pr:
        res = {"ok": False, "problems": ["no open PR and no pushed branch names the ticket yet"]}
    else:
        p = verify_problems(cwd, st, pr["headRefName"], pr.get("baseRefName"))
        res = {"ok": not p, "problems": p}
    print(json.dumps(res) if a.json else ("ok: a tester may start" if res["ok"] else "NOT READY:\n  - " + "\n  - ".join(res["problems"])))
    return 0 if res["ok"] else 3


# ---------------------------------------------------------------- selftest
def selftest_reds(check):
    import tempfile
    d = tempfile.mkdtemp()
    jest = {"testResults": [{"name": "/x/a.e2e-spec.ts", "status": "failed", "assertionResults": [
        {"fullName": "C1 two scenes", "status": "failed", "failureMessages": ["PrismaClientKnownRequestError: P2002 Unique constraint failed"]},
        {"fullName": "C2 refuses", "status": "failed", "failureMessages": ["Error: expect(received).toBe(expected)\nExpected: 409\nReceived: 200"]},
        {"fullName": "C3 ok", "status": "passed", "failureMessages": []}]}]}
    pw = {"suites": [{"title": "a.spec.ts", "specs": [], "suites": [{"title": "drawer", "specs": [{"title": "D1", "tests": [
        {"status": "unexpected", "results": [{"status": "failed", "errors": [{"message": "Error: expect(locator).toBeVisible() failed"}]}]}]}]}]}]}
    open(os.path.join(d, "j.json"), "w").write(json.dumps(jest))
    open(os.path.join(d, "p.json"), "w").write(json.dumps(pw))
    r = report_reds(os.path.join(d, "j.json"))
    check("reds: jest failing tests are read", [n for n, _ in r], ["C1 two scenes", "C2 refuses"])
    check("reds: a seed collision is a setup red", [n for n, _ in setup_reds(r)], ["C1 two scenes"])
    rp = report_reds(os.path.join(d, "p.json"))
    check("reds: playwright failing tests are read", ([n for n, _ in rp], setup_reds(rp)), (["a.spec.ts > drawer > D1"], []))


def selftest(check):
    selftest_reds(check)
    import shutil
    import tempfile
    fc = fleetctl()
    d = tempfile.mkdtemp(prefix="fleetspec-")
    old = fc.STATE_HOME
    fc.STATE_HOME = os.path.join(d, "home")
    os.makedirs(fc.STATE_HOME)
    origin, work = os.path.join(d, "origin.git"), os.path.join(d, "work")
    g = lambda *a, cwd=work: subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()
    saved = fc.project_config, fc.load_registry, fc.load_rows
    try:
        subprocess.run(["git", "init", "-q", "--bare", origin], check=True)
        subprocess.run(["git", "clone", "-q", origin, work], check=True, capture_output=True)
        g("config", "user.email", "t@t"); g("config", "user.name", "t")
        open(os.path.join(work, "app.ts"), "w").write("x\n")
        g("checkout", "-q", "-b", "develop"); g("add", "."); g("commit", "-q", "-m", "base"); g("push", "-q", "origin", "develop")
        g("checkout", "-q", "-b", "feat/ST-1")
        os.makedirs(os.path.join(work, "e2e"))
        open(os.path.join(work, "e2e", "st1.spec.ts"), "w").write("expect(1)\n")
        g("add", "."); g("commit", "-q", "-m", "test(spec): ST-1"); spec_sha = g("rev-parse", "HEAD")
        open(os.path.join(work, "app.ts"), "w").write("y\n")
        g("add", "."); g("commit", "-q", "-m", "feat: build"); head = g("rev-parse", "HEAD"); g("push", "-q", "origin", "feat/ST-1")
        g("fetch", "-q", "origin")
        st = {"base": spec_sha, "files": ["e2e/st1.spec.ts"], "green": {"sha": head}}
        check("spec: green at head, files untouched, current: no problems", verify_problems(work, st, "feat/ST-1", "develop", fetch=False), [])
        check("spec: no green record is a problem", len(verify_problems(work, {**st, "green": None}, "feat/ST-1", "develop", fetch=False)), 1)
        check("spec: green for an older commit is a problem",
              "run the spec again" in verify_problems(work, {**st, "green": {"sha": spec_sha}}, "feat/ST-1", "develop", fetch=False)[0], True)
        open(os.path.join(work, "e2e", "st1.spec.ts"), "w").write("expect(0) // loosened\n")
        g("add", "."); g("commit", "-q", "-m", "loosen"); head2 = g("rev-parse", "HEAD"); g("push", "-q", "origin", "feat/ST-1"); g("fetch", "-q", "origin")
        p = verify_problems(work, {**st, "green": {"sha": head2}}, "feat/ST-1", "develop", fetch=False)
        check("spec: an engineer edit of a spec file is refused", any("changed spec files: e2e/st1.spec.ts" in x for x in p), True)
        g("checkout", "-q", "develop"); open(os.path.join(work, "other.ts"), "w").write("z\n")
        g("add", "."); g("commit", "-q", "-m", "trunk moved"); g("push", "-q", "origin", "develop"); g("fetch", "-q", "origin")
        p = verify_problems(work, {**st, "green": {"sha": head2}, "base": head2}, "feat/ST-1", "develop", fetch=False)
        check("spec: a branch behind its base is refused", any("behind origin/develop" in x for x in p), True)
        g("checkout", "-q", "feat/ST-1")
        stand_in = {"headRefName": "feat/ST-1", "baseRefName": "develop"}
        check("spec green: HEAD behind its base is refused",
              "behind origin/develop" in (green_behind(fc, work, "p", "ST-1", fetch=False, pr=stand_in) or ""), True)
        g("merge", "-q", "--no-ff", "--no-edit", "origin/develop")
        check("spec green: after the merge HEAD is current", green_behind(fc, work, "p", "ST-1", fetch=False, pr=stand_in), None)
        g("reset", "-q", "--hard", head2)
        # gates with fake config and log
        rows = []
        fc.load_rows = lambda reg: rows
        fc.load_registry = lambda cwd=None, project=None: {"_project": "st"}
        fc.project_config = lambda cwd: {"fleet": {"trials": {"spec_first": True}}}
        check("spec gate: a first engineer with no spec is refused", (engineer_gate(work, "engineer ST-2") or {}).get("ticket"), "ST-2")
        fc.add_jsonl(fc.state_file("spec", "st"), {"ticket": "ST-2", "kind": "mark", "sha": spec_sha, "files": ["e2e/st1.spec.ts"], "run": "x"})
        check("spec gate: with a spec mark it may start", engineer_gate(work, "engineer ST-2"), None)
        fc.add_jsonl(fc.state_file("questions", "st"), {"id": "k1", "ticket": "ST-2", "text": "which rule?", "closed": False})
        check("spec gate: an open owner question stops the first build", "owner question k1" in (engineer_gate(work, "engineer ST-2") or {}).get("why", ""), True)
        rows.append({"ticket": "ST-3", "role": "engineer", "outcome": "pr_opened"})
        check("spec gate: a ticket already in flight is not gated", engineer_gate(work, "engineer ST-3"), None)
        fc.add_jsonl(fc.state_file("spec", "st"), {"ticket": "ST-4", "kind": "waive", "reason": "docs only"})
        check("spec gate: a waiver lets it start", engineer_gate(work, "engineer ST-4"), None)
        check("spec gate: a spec session (no engineer yet) is not gated", tester_gate(work, "tester spec ST-2", branch_of=lambda t: None), None)
        rows.append({"ticket": "ST-2", "role": "engineer", "outcome": "pr_opened"})
        t = tester_gate(work, "tester ST-2", branch_of=lambda t: {"headRefName": "feat/ST-1", "baseRefName": "develop"})
        check("spec gate: a post-build tester with no green record is refused", "no green record" in (t or {}).get("why", ""), True)
        jc = {"fleet": {"joint_check": {"gates": True}}, "git": {"trunk": "develop"}}
        check("spec gate: joint check, no PR yet: the marked branch stands in",
              joint_branch(jc, [{"kind": "mark", "branch": "feat/ST-1"}]), {"headRefName": "feat/ST-1", "baseRefName": "develop"})
        check("spec gate: joint check off: no stand-in branch", joint_branch({}, [{"kind": "mark", "branch": "feat/ST-1"}]), None)
        fc.project_config = lambda cwd: {}
        check("spec gate: off when the trial is off", (engineer_gate(work, "engineer ST-9"), tester_gate(work, "tester ST-2")), (None, None))
        log = os.path.join(d, "spec.log")
        open(log, "w").write("12 passed\nspec exit 0 at " + head2[:12] + "\n")
        check("spec: green log parse", GREEN_RE.search(open(log).read()).group(1), head2[:12])
    finally:
        fc.project_config, fc.load_registry, fc.load_rows = saved
        fc.STATE_HOME = old
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
