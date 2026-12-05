#!/usr/bin/env python3
"""fleet size: a ticket PR measured against the planner's ceiling, the same way every time.

  fleet size <PR | TICKET> [--cwd DIR] [--json]   code lines and files, tests and data apart
  fleet size allow <TICKET> --reason "..."        the owner lets one over-ceiling ticket go to test

Measured 2026-12-01 on one project, 92 merged tickets that a tester checked: under 800 changed
lines none came back for rework, over 2,000 lines 58-60% did, at six to seven times the cost. The
planner's ceiling (20 files or 2,000 lines) was only text, and the median merged PR was 2,921
lines. Counted the way this tool counts (code only), tickets over 2,000 code lines or 20 code
files came back 58% of the time at $39.49 mean (n=50), those under 21% at $14.71 (n=42); under
300 code lines 7%. A tighter 1,000 lines / 15 files left 16% under it. So the tools measure it:
`fleet status` flags an open ticket PR over the ceiling, and, once the owner turns it on, the spawn
hook refuses its first tester until the ticket is split or the owner allows it.

Lines are counted on code only. Tests, snapshots, lock files, binaries, docs and generated folders
are counted apart, so a well-tested ticket is not punished for its tests. Config, all optional:

  "fleet": {"size": {"ceiling_lines": 2000, "ceiling_files": 20, "enforce": false,
                     "test_globs": [...], "ignore_globs": [...]}}

The globs add to the built-in patterns. `enforce` is off by default: status shows the warning and
the spawn hook only refuses once the owner turns it on, because on that project 50 of 92 recent
tickets were over the ceiling. Switch file: size-gate-off. Standard library only.
"""
import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULTS = {"ceiling_lines": 2000, "ceiling_files": 20, "enforce": False, "test_globs": [], "ignore_globs": []}

TEST_RE = re.compile(r"(^|/)(__tests__|__mocks__|tests?|specs?|e2e|fixtures?|testdata|[^/]*-e2e)/"
                     r"|\.(spec|test|e2e-spec|e2e|cy|stories)\.[a-z0-9]+$|(^|/)test_[^/]+\.py$|_test\.(go|py|rb)$")
IGNORE_RE = re.compile(r"(^|/)(package-lock\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb|Cargo\.lock|poetry\.lock|"
                       r"Gemfile\.lock|composer\.lock|go\.sum|Podfile\.lock|uv\.lock)$"
                       r"|(^|/)(__snapshots__|dist|build|generated|__generated__|vendor|node_modules|docs?)/"
                       r"|\.(md|mdx|txt|rst)$"
                       r"|\.(snap|png|jpe?g|gif|webp|ico|pdf|mp4|mov|webm|woff2?|ttf|otf|zip|gz|min\.js|map)$")


def fleetctl():
    sys.path.insert(0, HERE)
    import fleetctl as fc
    return fc


def size_cfg(cfg):
    got = ((cfg or {}).get("fleet") or {}).get("size") or {}
    return {**DEFAULTS, **{k: v for k, v in got.items() if v is not None}}


def kind_of(path, scfg=None):
    """code, test or ignore for one changed path."""
    scfg = scfg or DEFAULTS
    p = str(path or "").replace("\\", "/")
    if IGNORE_RE.search(p) or any(fnmatch.fnmatch(p, g) for g in scfg.get("ignore_globs") or []):
        return "ignore"
    if TEST_RE.search(p) or any(fnmatch.fnmatch(p, g) for g in scfg.get("test_globs") or []):
        return "test"
    return "code"


def measure(files, scfg=None):
    """files: [{path, additions, deletions}] -> code, test and ignored lines and files."""
    m = {"code_lines": 0, "code_files": 0, "test_lines": 0, "test_files": 0, "ignored_lines": 0, "ignored_files": 0}
    for f in files or []:
        k = {"code": "code", "test": "test", "ignore": "ignored"}[kind_of(f.get("path"), scfg)]
        m[f"{k}_lines"] += int(f.get("additions") or 0) + int(f.get("deletions") or 0)
        m[f"{k}_files"] += 1
    m["files_total"] = len(files or [])
    return m


def verdict(m, scfg):
    """(over, reason). Over when code lines or code files pass the ceiling."""
    why = []
    if scfg.get("ceiling_lines") and m["code_lines"] > scfg["ceiling_lines"]:
        why.append(f"{m['code_lines']:,} code lines > {scfg['ceiling_lines']:,}")
    if scfg.get("ceiling_files") and m["code_files"] > scfg["ceiling_files"]:
        why.append(f"{m['code_files']} code files > {scfg['ceiling_files']}")
    return bool(why), "; ".join(why)


def text_line(m, scfg, truncated=False):
    plus = "+" if truncated else ""
    return (f"{m['code_lines']:,}{plus} code lines in {m['code_files']}{plus} files · tests {m['test_lines']:,} lines · "
            f"ignored {m['ignored_lines']:,} · ceiling {scfg['ceiling_lines']:,} lines / {scfg['ceiling_files']} files")


GROUP_BRANCH_RE = re.compile(r"^(release/|group/|[\w.-]+/group[-/])")


def is_group_branch(branch):
    """release/..., group/..., or any <area>/group-<date>-<n> (kernel/, build/, hotfix/ ...)."""
    return bool(GROUP_BRANCH_RE.match(str(branch or "")))


# ---------------------------------------------------------------- GitHub
def gh(args, cwd):
    try:
        r = subprocess.run(["gh", *args], cwd=cwd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)
    if r.returncode:
        return None, (r.stderr.strip().splitlines() or [f"exit {r.returncode}"])[-1]
    return r.stdout, None


def pr_for_ticket(ticket, cwd):
    """The open ticket PR whose branch names the ticket (not a group PR), or None."""
    out, err = gh(["pr", "list", "--state", "open", "--limit", "100", "--search", ticket,
                   "--json", "number,headRefName,baseRefName,title"], cwd)
    if err or not out:
        return None
    t = ticket.lower()
    for p in json.loads(out):
        if t in (p.get("headRefName") or "").lower() and not is_group_branch(p.get("headRefName")):
            return p
    return None


def pr_files(number, cwd):
    """Every changed file of a PR with its line counts (the REST list goes to 3,000 files)."""
    out, err = gh(["api", "--paginate", f"repos/{{owner}}/{{repo}}/pulls/{number}/files?per_page=100",
                   "--jq", ".[] | {path: .filename, additions, deletions}"], cwd)
    if err:
        return None, err
    return [json.loads(l) for l in out.splitlines() if l.strip()], None


# ---------------------------------------------------------------- allowances
def allow_path(fc, project):
    return fc.state_file("size-allow", project)


def allowed(fc, project, ticket):
    return any(a.get("ticket") == ticket for a in fc.read_jsonl(allow_path(fc, project)))


def gate(cwd, text, measure_pr=None):
    """For the spawn hook: the size state of a FIRST tester spawn whose prompt names a ticket
    with an open PR over the ceiling and no owner allowance; None when it may go ahead. A retest
    is not gated: the ticket is already in test, and splitting it then wastes the work done."""
    fc = fleetctl()
    if os.path.exists(os.path.join(fc.STATE_HOME, "size-gate-off")):
        return None
    ticket = fc.ticket_in(text)
    if not ticket:
        return None
    scfg = size_cfg(fc.project_config(cwd))
    if not scfg.get("enforce"):
        return None
    reg = fc.load_registry(cwd)
    project = reg.get("_project")
    rows = fc.load_rows(reg)
    tested = any(r.get("ticket") == ticket and r.get("role") == "tester" and r.get("outcome") in ("verify_pass", "verify_fail")
                 for r in rows)
    if tested or allowed(fc, project, ticket):
        return None
    if measure_pr:
        pr, m = measure_pr(ticket)
    else:
        pr = pr_for_ticket(ticket, cwd)
        files, err = pr_files(pr["number"], cwd) if pr else (None, "no PR")
        m = measure(files, scfg) if files is not None else None
    if not pr or m is None:
        return None
    over, why = verdict(m, scfg)
    if not over:
        return None
    return {"ticket": ticket, "project": project, "pr": pr.get("number"), "why": why, "measure": m}


def refusal(st):
    fc = fleetctl()
    t = st["ticket"]
    return (f"size ceiling: {t} PR #{st['pr']} is over the ceiling ({st['why']}). Do not start its tester. Measured on one "
            f"project, 92 tested tickets: over the default ceiling 58% came back for rework, under it 21%. Send it to "
            f"the planner to split by outcome (the PR keeps the first outcome, the rest become new tickets stacked on it), "
            f"or put it to the owner. When the owner lets it go to test as it is, record it with: "
            f"fleet size allow {t} --reason \"<the owner's words>\". Off switch, on the owner's word only: "
            f"touch {fc.STATE_HOME}/size-gate-off.")


# ---------------------------------------------------------------- cli
def main(argv=None):
    ap = argparse.ArgumentParser(prog="fleet size")
    ap.add_argument("target", nargs="?", help="a PR number, a ticket id, or `allow`")
    ap.add_argument("ticket", nargs="?", help="the ticket, after `allow`")
    ap.add_argument("--reason", default="")
    ap.add_argument("--cwd")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        ok = True

        def check(name, got, want):
            nonlocal ok
            good = got == want
            ok &= good
            print(f"{'ok  ' if good else 'FAIL'} {name}: {got!r}" + ("" if good else f" (want {want!r})"))
        selftest(check)
        print("selftest passed" if ok else "selftest FAILED")
        return 0 if ok else 1
    fc = fleetctl()
    cwd = os.path.abspath(a.cwd or os.getcwd())
    scfg = size_cfg(fc.project_config(cwd))
    project = fc.load_registry(cwd).get("_project")
    if a.target == "allow":
        ticket = (a.ticket or "").strip().upper()
        if not fc.TICKET_RE.fullmatch(ticket):
            ap.error("size allow needs a ticket id: fleet size allow <TICKET> --reason \"<the owner's words>\"")
        if not a.reason.strip():
            ap.error("size allow needs --reason: the owner's words, as said")
        path = allow_path(fc, project)
        row = {"id": fc.next_id(fc.read_jsonl(path), "z"), "ts": fc.now_iso(), "project": project, "ticket": ticket,
               "reason": a.reason.strip()}
        fc.add_jsonl(path, row)
        print(f"{ticket} may go to test over the size ceiling ({row['id']}).")
        return 0
    if not a.target:
        ap.error("fleet size <PR | TICKET> | allow <TICKET> --reason ...")
    if a.target.isdigit():
        pr = {"number": int(a.target)}
    else:
        pr = pr_for_ticket(a.target.upper(), cwd)
        if not pr:
            print(f"no open ticket PR names {a.target.upper()}", file=sys.stderr)
            return 2
    files, err = pr_files(pr["number"], cwd)
    if err:
        print(f"gh failed: {err}", file=sys.stderr)
        return 2
    m = measure(files, scfg)
    over, why = verdict(m, scfg)
    if a.json:
        print(json.dumps({"pr": pr["number"], **m, "over": over, "why": why, "ceiling": {k: scfg[k] for k in ("ceiling_lines", "ceiling_files")}}))
    else:
        print(f"#{pr['number']}: {text_line(m, scfg)}" + (f"\nOVER: {why}. Split it through the planner, or the owner allows it "
                                                           f"with `fleet size allow <TICKET> --reason ...`." if over else "\nunder the ceiling"))
    return 3 if over else 0


# ---------------------------------------------------------------- selftest
def selftest(check):
    k = lambda p: kind_of(p, DEFAULTS)
    check("size: app code is code", [k("libs/server/orders/orders.service.ts"), k("apps/web/src/app/page.tsx")], ["code", "code"])
    check("size: a migration is code", k("libs/prisma/migrations/2026_x/migration.sql"), "code")
    check("size: spec and test files", [k("libs/a/b.spec.ts"), k("src/x.test.tsx"), k("pkg/x_test.go"), k("tests/test_api.py")],
          ["test"] * 4)
    check("size: test folders", [k("apps/client-e2e/src/orders.ts"), k("src/__tests__/a.ts"), k("e2e/login.ts")], ["test"] * 3)
    check("size: lock files, snapshots and images", [k("pnpm-lock.yaml"), k("src/__snapshots__/a.snap"), k("public/hero.png")],
          ["ignore"] * 3)
    check("size: docs and notes", [k("docs/design/demo.html"), k("README.md"), k("libs/a/NOTES.txt")], ["ignore"] * 3)
    check("size: a name that only contains test is code", k("libs/contest/contest.ts"), "code")
    cfg = {**DEFAULTS, "test_globs": ["tools/qa/*"], "ignore_globs": ["**/i18n/*.json", "i18n/*.json"]}
    check("size: config globs add to the patterns", [kind_of("tools/qa/run.ts", cfg), kind_of("i18n/ar.json", cfg)], ["test", "ignore"])
    files = [{"path": "src/a.ts", "additions": 900, "deletions": 200}, {"path": "src/a.spec.ts", "additions": 1500, "deletions": 0},
             {"path": "pnpm-lock.yaml", "additions": 4000, "deletions": 3000}, {"path": "src/b.ts", "additions": 50, "deletions": 0}]
    m = measure(files)
    check("size: lines split by kind", (m["code_lines"], m["code_files"], m["test_lines"], m["ignored_lines"]), (1150, 2, 1500, 7000))
    check("size: tests and lock files do not make a PR over", verdict(m, DEFAULTS)[0], False)
    big = measure([{"path": f"src/f{i}.ts", "additions": 100, "deletions": 10} for i in range(22)])
    over, why = verdict(big, DEFAULTS)
    check("size: over on lines and files", (over, why), (True, "2,420 code lines > 2,000; 22 code files > 20"))
    check("size: config ceilings win", verdict(big, size_cfg({"fleet": {"size": {"ceiling_lines": 5000, "ceiling_files": 30}}}))[0], False)
    check("size: group branches", [is_group_branch("release/group-1"), is_group_branch("kernel/group-2026-11-30-9"),
                                   is_group_branch("feat/HLMNA-1-x")], [True, True, False])
    check("size: any <area>/group- branch is a group", [is_group_branch("build/group-2026-12-05-20"),
                                   is_group_branch("hotfix/group-1"), is_group_branch("feat/HLMNA-9-groupings")], [True, True, False])
    # the gate, against a temporary state home
    import tempfile
    fc = fleetctl()
    old = fc.STATE_HOME
    d = tempfile.mkdtemp(prefix="fleetsize-selftest-")
    fc.STATE_HOME = d
    try:
        os.makedirs(os.path.join(d, "projects"), exist_ok=True)
        orig_rows, orig_reg, orig_cfg = fc.load_rows, fc.load_registry, fc.project_config
        rows = []
        fc.load_rows = lambda reg: rows
        fc.load_registry = lambda cwd=None, project=None: {"_project": "st"}
        on = {"fleet": {"size": {"enforce": True}}}
        fc.project_config = lambda cwd: {}
        check("size gate: off by default", gate(d, "tester for ST-5", measure_pr=lambda t: ({"number": 7}, big)), None)
        fc.project_config = lambda cwd: on
        big_pr = lambda t: ({"number": 7}, big)
        st = gate(d, "tester for ST-5, PR 7", measure_pr=big_pr)
        check("size gate: a first tester on an over-ceiling PR is refused", (st or {}).get("pr"), 7)
        check("size gate: the refusal names the allow command", "fleet size allow ST-5" in refusal(st), True)
        check("size gate: under the ceiling goes ahead", gate(d, "tester ST-5", measure_pr=lambda t: ({"number": 7}, m)), None)
        rows.append({"ticket": "ST-5", "role": "tester", "outcome": "verify_fail"})
        check("size gate: a retest is not gated", gate(d, "retest ST-5", measure_pr=big_pr), None)
        rows.clear()
        fc.add_jsonl(fc.state_file("size-allow", "st"), {"id": "z1", "ticket": "ST-5", "reason": "owner ok"})
        check("size gate: an owner allowance lets it go", gate(d, "tester ST-5", measure_pr=big_pr), None)
        check("size gate: another ticket is still gated", (gate(d, "tester ST-6", measure_pr=big_pr) or {}).get("ticket"), "ST-6")
        fc.project_config = lambda cwd: {"fleet": {"size": {"enforce": False}}}
        check("size gate: enforce false turns it off", gate(d, "tester ST-6", measure_pr=big_pr), None)
        fc.project_config = lambda cwd: on
        open(os.path.join(d, "size-gate-off"), "w").close()
        check("size gate: the switch file turns it off", gate(d, "tester ST-6", measure_pr=big_pr), None)
    finally:
        fc.load_rows, fc.load_registry, fc.project_config = orig_rows, orig_reg, orig_cfg
        fc.STATE_HOME = old
        import shutil
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
