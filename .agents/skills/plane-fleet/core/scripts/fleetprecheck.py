#!/usr/bin/env python3
"""fleet group-precheck: the project's isolation check, run on a group branch before its CI.

2026-12-03, one project: a group CI went red after about two hours because some browser specs
only passed on a database that earlier specs had left rows in. Each ticket passed on its own
fresh slot database; only CI ran the specs in one order on one shared database. A spec that
only passes on a fresh database should fail here, in minutes, not in a 2 h CI.

  fleet group-precheck [--cwd DIR] [--base REF] [--dry-run]
      runs fleet.group_precheck_cmd with bash in DIR (the group branch's worktree). Exit: the
      command's own code; 3 when no command is configured (nothing was checked).

The command is the project's: it knows its test runner, its CI order and how to give the run
one shared database. Placeholders and environment:
  <base>  FLEET_BASE           the ref the group is compared with (default <remote>/<trunk>)
  <files> FLEET_CHANGED_FILES  a file listing the paths the group changed, one per line
  <repo>  FLEET_REPO           DIR
Example: "node tools/e2e/isolation-check.mjs --base <base> --changed <files>"
Output goes to the terminal and to <PLANE_FLEET_HOME>/state/group-precheck.log.
Standard library only. Python 3.9.
"""
import os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
NOT_SET = 3


def changed(cwd, base):
    r = subprocess.run(["git", "-C", cwd, "diff", "--name-only", f"{base}...HEAD"], capture_output=True, text=True)
    return [l for l in r.stdout.splitlines() if l.strip()] if r.returncode == 0 else None


def fill(cmd, **kv):
    for k, v in kv.items():
        cmd = cmd.replace(f"<{k}>", v)
    return cmd


def run(cwd, cmd, base, dry=False, log=None):
    files = changed(cwd, base)
    if files is None:
        print(f"group-precheck: git diff {base}...HEAD failed in {cwd}", file=sys.stderr)
        return 2
    fd, lst = tempfile.mkstemp(prefix="fleet-precheck-", suffix=".txt")
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(files) + ("\n" if files else ""))
    full = fill(cmd, base=base, files=lst, repo=cwd)
    print(f"group-precheck: {len(files)} changed file(s) against {base}\n$ {full}")
    if dry:
        return 0
    env = {**os.environ, "FLEET_BASE": base, "FLEET_CHANGED_FILES": lst, "FLEET_REPO": cwd}
    out = open(log, "w") if log else None
    try:
        p = subprocess.Popen(["bash", "-c", full], cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in p.stdout:
            sys.stdout.write(line)
            if out:
                out.write(line)
        code = p.wait()
    finally:
        if out:
            out.close()
        os.unlink(lst)
    print(f"group-precheck: {'passed' if code == 0 else f'FAILED (exit {code})'}" + (f" · log {log}" if log else ""))
    return code


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="fleet group-precheck", description="Run the project's isolation check on a group branch.")
    ap.add_argument("--cwd"); ap.add_argument("--base"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        bad = []

        def check(name, got, want):
            ok = got == want
            print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": got {got!r}, want {want!r}"))
            if not ok:
                bad.append(name)
        selftest(check)
        return 1 if bad else 0
    sys.path.insert(0, HERE)
    import fleetctl
    cwd = os.path.abspath(a.cwd or os.getcwd())
    cfg = fleetctl.project_config(cwd) or {}
    cmd = (cfg.get("fleet") or {}).get("group_precheck_cmd")
    if not cmd:
        print("group-precheck: fleet.group_precheck_cmd is not set; nothing was checked. "
              "The group's CI is the first run of its specs on one shared database.")
        return NOT_SET
    git = cfg.get("git") or {}
    base = a.base or f"{git.get('remote') or 'origin'}/{git.get('trunk') or 'main'}"
    home = os.environ.get("PLANE_FLEET_HOME") or os.path.expanduser("~/.config/plane-fleet")
    os.makedirs(os.path.join(home, "state"), exist_ok=True)
    return run(cwd, cmd, base, a.dry_run, os.path.join(home, "state", "group-precheck.log"))


def selftest(check):
    import contextlib, io, shutil
    d = tempfile.mkdtemp(prefix="fleetprecheck-")
    try:
        g = lambda *x: subprocess.run(["git", "-C", d, *x], capture_output=True, text=True)
        g("init", "-q", "-b", "main"); g("config", "user.email", "t@t"); g("config", "user.name", "t")
        open(os.path.join(d, "a.spec.ts"), "w").write("a\n"); g("add", "-A"); g("commit", "-qm", "one")
        g("checkout", "-qb", "group")
        open(os.path.join(d, "b.spec.ts"), "w").write("b\n"); g("add", "-A"); g("commit", "-qm", "two")
        with contextlib.redirect_stdout(io.StringIO()) as o:
            code = run(d, "grep -qx b.spec.ts <files> && test \"$FLEET_BASE\" = '<base>'", "main")
        check("precheck: the command gets the changed files and the base", code, 0)
        with contextlib.redirect_stdout(io.StringIO()):
            code = run(d, "echo spec failed on a shared db; exit 7", "main")
        check("precheck: the command's exit code is the result", code, 7)
        with contextlib.redirect_stdout(io.StringIO()) as o:
            code = run(d, "exit 9", "main", dry=True)
        check("precheck: a dry run prints the command and runs nothing", (code, "$ exit 9" in o.getvalue()), (0, True))
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
