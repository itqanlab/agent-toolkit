#!/usr/bin/env python3
"""fleet pm: start an attended PM session with the auto-compact limit set, and check the one running.

  fleet pm [--resume ID] [--cwd DIR] [-- <more claude args>]   exec claude with --autocompact
  fleet pm check                                               the running PM's limit against the config

Every PM call re-reads the whole context, so the PM is told to run with auto-compact near 150k
(preflight.md). That was text the owner had to remember at launch. 2026-12-01, one project: the
PM ran with `--autocompact 300k`, averaged 191k to 255k context per call, and was 22% of spend.
`fleet pm` always passes the configured limit (fleet.pm.autocompact, default 150k), and
`fleet status` warns when the PM session running it was started with a higher one or none.
Standard library only.
"""
import argparse
import os
import re
import shlex
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LIMIT = "150k"


def tokens(v):
    """'150k' -> 150000, '1M' -> 1000000, 'auto' or junk -> None."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([kKmM]?)\s*", str(v or ""))
    if not m:
        return None
    n = float(m.group(1)) * {"": 1, "k": 1e3, "K": 1e3, "m": 1e6, "M": 1e6}[m.group(2)]
    return int(n)


def limit_of(cfg):
    return str(((cfg or {}).get("fleet") or {}).get("pm", {}).get("autocompact") or DEFAULT_LIMIT)


def claude_args(limit, resume=None, extra=()):
    args = ["claude", "--autocompact", limit]
    args += list(extra)
    if resume:
        args += ["--resume", resume]
    else:
        args.append("/plane-fleet run")
    return args


def autocompact_in(argv):
    """The --autocompact value in a claude command line, 'auto', or None when absent."""
    for i, a in enumerate(argv):
        if a == "--autocompact" and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--autocompact="):
            return a.split("=", 1)[1]
    return None


def ancestors(pid=None, ps=None):
    """[(pid, argv)] from the parent up, at most 12 levels."""
    ps = ps or (lambda p: subprocess.run(["ps", "-o", "ppid=,command=", "-p", str(p)], capture_output=True, text=True).stdout)
    out, p = [], pid or os.getppid()
    for _ in range(12):
        line = (ps(p) or "").strip()
        if not line:
            break
        ppid, _, cmd = line.partition(" ")
        try:
            argv = shlex.split(cmd)
        except ValueError:
            argv = cmd.split()
        out.append((p, argv))
        try:
            p = int(ppid)
        except ValueError:
            break
        if p <= 1:
            break
    return out


def running_claude(chain):
    for pid, argv in chain:
        if argv and os.path.basename(argv[0]) == "claude":
            return pid, argv
    return None, None


def check(cfg, chain=None):
    """None when fine or not inside a claude session; else one warning line."""
    pid, argv = running_claude(chain if chain is not None else ancestors())
    if not argv:
        return None
    want = limit_of(cfg)
    got = autocompact_in(argv)
    if got is not None and tokens(got) is not None and tokens(want) is not None and tokens(got) <= tokens(want):
        return None
    i = argv.index("--resume") if "--resume" in argv else -1
    resume = argv[i + 1] if 0 <= i < len(argv) - 1 else None
    how = f"`fleet pm --resume {resume}`" if resume else "`fleet pm`"
    return (f"PM CONTEXT: this session compacts at {got or 'the default window'}, the fleet limit is {want} "
            f"(fleet.pm.autocompact). Every call re-reads it all. Write the FLEET RESUME NOTE, end this session and "
            f"start again with {how}.")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="fleet pm")
    ap.add_argument("action", nargs="?", choices=["start", "check", "selftest"], default="start")
    ap.add_argument("--resume")
    ap.add_argument("--cwd")
    a = ap.parse_args(argv)
    if a.action == "selftest":
        ok = [True]

        def chk(name, got, want):
            ok[0] &= got == want
            print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
        selftest(chk)
        print("selftest passed" if ok[0] else "selftest FAILED")
        return 0 if ok[0] else 1
    sys.path.insert(0, HERE)
    import fleetctl
    cwd = os.path.abspath(a.cwd or os.getcwd())
    cfg = fleetctl.project_config(cwd)
    if a.action == "check":
        line = check(cfg)
        print(line or f"ok: the PM's auto-compact is within {limit_of(cfg)}, or no claude session runs this")
        return 3 if line else 0
    args = claude_args(limit_of(cfg), a.resume, extra)
    os.chdir(cwd)
    os.execvp(args[0], args)


def selftest(check_):
    check_("pm: 150k is 150000", (tokens("150k"), tokens("1M"), tokens("auto")), (150000, 1000000, None))
    check_("pm: a new session runs the fleet", claude_args("150k"), ["claude", "--autocompact", "150k", "/plane-fleet run"])
    check_("pm: a resume keeps the extra args", claude_args("150k", "abc", ["--dangerously-skip-permissions"]),
           ["claude", "--autocompact", "150k", "--dangerously-skip-permissions", "--resume", "abc"])
    chain = [(10, ["python3", "fleetstatus.py"]), (9, ["bash", "fleet", "status"]),
             (8, ["claude", "--dangerously-skip-permissions", "--autocompact", "300k", "--resume", "s-1"])]
    w = check({}, chain)
    check_("pm: 300k against 150k warns and names the resume", ("300k" in w, "fleet pm --resume s-1" in w), (True, True))
    check_("pm: within the limit is fine", check({"fleet": {"pm": {"autocompact": "300k"}}}, chain), None)
    no_flag = [(8, ["/Users/x/.local/bin/claude", "--resume", "s-2"])]
    check_("pm: no flag warns", "the default window" in (check({}, no_flag) or ""), True)
    check_("pm: outside a claude session, nothing", check({}, [(5, ["zsh"]), (1, ["launchd"])]), None)
    table = {100: "99 python3 fleetstatus.py", 99: "98 bash fleet status", 98: "1 claude --autocompact 150k"}
    got = ancestors(100, ps=lambda p: table.get(p, ""))
    check_("pm: walks the parents to launchd", [p for p, _ in got], [100, 99, 98])


if __name__ == "__main__":
    sys.exit(main())
