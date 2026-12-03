#!/usr/bin/env python3
"""fleet stale: work nobody is doing any more, and work that would be lost.

2026-12-03, one project: a ticket sat In Progress for 3 days with 2 local commits and 14
uncommitted files in its worktree. The branch was never pushed and no agent was alive. The
project's commit-msg hook refused a "wip" commit type, so nobody had saved it.

  fleet stale [--cwd DIR] [--in-progress T1,T2 | --board FILE|-] [--json]
      1. worktrees under the project's worktree folder with uncommitted or unpushed work and no
         live agent, quiet for fleet.stale.idle_minutes;
      2. In Progress tickets with no live agent. Plane is MCP only, so the PM passes the In
         Progress list (`--in-progress`, or `--board` with the JSON of a `workitem list`); with
         neither, the run log stands in: an engineer spawn with no result row.
  fleet stale --save [--no-push] [--ticket T] [--alert]
      commits each stale worktree that carries a ticket id as it is (`git add -A`, commit type fleet.stale.commit_type,
      default "chore", message "<type>: save unfinished work (PROJ-N)") and pushes its branch.
      Never --no-verify: a hook that refuses is reported with its last lines, and the work stays
      where it was. --alert runs fleet.alert_command with the summary.

Live = an agent of this repo whose turn is running, or any process with the ticket id in its
command (fleetproc.live_tickets). Exit 0 nothing stale, 3 something stale, 4 a save failed.

Config, all optional, under fleet.stale:
  {"worktree_dir": ".claude/worktrees",   or a list; relative to the repo
   "idle_minutes": 60,                    a worktree touched more recently is never called stale
   "commit_type": "chore",
   "commit_message": "{type}: save unfinished work ({ticket})"}
Standard library only. Python 3.9.
"""
import json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import fleetproc  # noqa: E402

DEFAULTS = {"worktree_dir": ".claude/worktrees", "idle_minutes": 60, "commit_type": "chore",
            "commit_message": "{type}: save unfinished work ({ticket})"}
STALE, SAVE_FAILED = 3, 4


def git(cwd, *args, timeout=60):
    try:
        r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)


def settings(cfg):
    s = dict(DEFAULTS)
    s.update({k: v for k, v in (((cfg or {}).get("fleet") or {}).get("stale") or {}).items() if v is not None})
    return s


def worktree_dirs(repo, S):
    wd = S["worktree_dir"]
    return [os.path.realpath(os.path.join(repo, d)) for d in ([wd] if isinstance(wd, str) else wd)]


def inspect(path, now=None):
    """{dirty, unpushed, branch, last_touch} for one worktree."""
    now = now or time.time()
    _, st, _ = git(path, "status", "--porcelain")
    dirty = [l[3:] for l in st.splitlines() if l.strip()]
    _, br, _ = git(path, "rev-parse", "--abbrev-ref", "HEAD")
    code, n, _ = git(path, "rev-list", "--count", "HEAD", "--not", "--remotes")
    unpushed = int(n) if code == 0 and n.isdigit() else 0
    _, ct, _ = git(path, "log", "-1", "--format=%ct")
    touch = int(ct) if ct.isdigit() else 0
    for f in dirty[:200]:
        try:
            touch = max(touch, int(os.stat(os.path.join(path, f.split(" -> ")[-1].strip('"'))).st_mtime))
        except OSError:
            pass
    return {"path": path, "branch": br, "dirty": len(dirty), "unpushed": unpushed,
            "idle_min": int((now - touch) // 60) if touch else None}


def ticket_of(path, branch, tre):
    m = tre.search(os.path.basename(path)) or tre.search(branch or "")
    return m.group(1) if m else None


def find(repo, ident, cfg, procs=None, ags=None, now=None):
    """(stale worktrees, live-skipped worktrees). A worktree is stale when it holds uncommitted
    or unpushed work, no live agent or process carries its ticket, and nothing in it changed for
    idle_minutes."""
    S = settings(cfg)
    roots = worktree_dirs(repo, S)
    procs = fleetproc.processes() if procs is None else procs
    ags = fleetproc.agents(repo, ident) if ags is None else ags
    live = fleetproc.live_tickets(ags, procs)
    tre = fleetproc.ticket_re(ident)
    stale, skipped = [], []
    for path, _ in fleetproc.worktrees(repo):
        real = os.path.realpath(path)
        if not any(real == r or real.startswith(r + os.sep) for r in roots):
            continue
        w = inspect(path, now)
        if not (w["dirty"] or w["unpushed"]):
            continue
        w["ticket"] = ticket_of(path, w["branch"], tre)
        in_use = [p for p in procs if path.rstrip("/") + "/" in p["cmd"] + "/" and not fleetproc.NX_DAEMON.search(p["cmd"])]
        if w["ticket"] and w["ticket"] not in live:
            in_use += fleetproc.ticket_procs(procs, w["ticket"])
        if (w["ticket"] and w["ticket"] in live) or in_use:
            w["why_live"] = live.get(w["ticket"]) or f"process {in_use[0]['pid']} runs in it"
            skipped.append(w)
        elif w["idle_min"] is not None and w["idle_min"] < int(S["idle_minutes"]):
            w["why_live"] = f"changed {w['idle_min']} min ago"
            skipped.append(w)
        else:
            stale.append(w)
    return stale, skipped


def in_progress_from_board(text):
    """PROJ-N ids from a `workitem list` JSON (rows with identifier, or project identifier plus
    sequence_id) whose state is In Progress; rows without a state count as In Progress (the PM
    filtered the list already)."""
    try:
        d = json.loads(text)
    except ValueError:
        return sorted(set(re.findall(r"\b[A-Z][A-Z0-9]{1,9}-\d+\b", text)))
    rows = d.get("results") if isinstance(d, dict) else d
    if isinstance(d, dict) and isinstance(d.get("result"), (dict, list)):
        rows = d["result"].get("results") if isinstance(d["result"], dict) else d["result"]
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        st = str(r.get("state_name") or r.get("state") or "In Progress")
        if st.lower() != "in progress":
            continue
        ident = r.get("identifier") or (f"{r.get('project_identifier')}-{r.get('sequence_id')}" if r.get("project_identifier") else None)
        if ident:
            out.append(ident)
    return sorted(set(out))


def in_progress_from_log(rows, now=None, min_age_s=3600, ident=None):
    """Tickets whose newest engineer spawn has no result row after it: In Progress per the log.
    Only rows whose ticket is a plain PROJ-N count."""
    import fleetstatus
    now = now or time.time()
    whole = re.compile(r"^" + (re.escape(ident) if ident else r"[A-Z][A-Z0-9]{1,9}") + r"-\d+$")
    last = {}
    for r in rows:
        if r.get("role") == "engineer" and whole.match(str(r.get("ticket") or "")):
            t = fleetstatus.epoch(r.get("ts"))
            if t is not None and (r["ticket"] not in last or t >= last[r["ticket"]][0]):
                last[r["ticket"]] = (t, r.get("outcome"))
    return sorted(t for t, (ts, out) in last.items() if out == "spawn" and now - ts >= min_age_s)


def orphan_tickets(tickets, ags, procs):
    live = fleetproc.live_tickets(ags, procs)
    return [t for t in tickets if t not in live]


def save(w, S, push=True):
    """Commit a worktree as it is and push it. Returns (ok, line)."""
    t = w.get("ticket") or os.path.basename(w["path"])
    msg = S["commit_message"].format(type=S["commit_type"], ticket=t)
    if w["branch"] in ("HEAD", ""):
        return False, f"{t}: {w['path']} is on a detached HEAD; nothing saved. Make a branch there first."
    if w["dirty"]:
        code, _, err = git(w["path"], "add", "-A")
        if code:
            return False, f"{t}: git add failed: {err[-300:]}"
        code, out, err = git(w["path"], "commit", "-m", msg, timeout=600)
        if code:
            tail = "\n".join((err or out).splitlines()[-6:])
            return False, (f"{t}: the commit was refused (a hook, or git): nothing saved, the files stay staged.\n"
                           f"    {tail}\n    Set fleet.stale.commit_type to a type the hook allows, or save it by hand.")
    if not push:
        return True, f"{t}: committed \"{msg}\" in {w['path']} (not pushed)"
    code, _, err = git(w["path"], "push", "-u", "origin", w["branch"], timeout=1800)
    if code:
        tail = "\n".join(err.splitlines()[-6:])
        return False, f"{t}: committed, but the push was refused: {w['branch']} is only local.\n    {tail}"
    return True, f"{t}: saved and pushed {w['branch']}" + (f" (\"{msg}\")" if w["dirty"] else f" ({w['unpushed']} commit(s))")


def lines(stale, skipped, orphans, source):
    L = []
    if stale:
        L.append(f"stale worktrees ({len(stale)}): uncommitted or unpushed work, no live agent")
        for w in stale:
            L.append(f"  {w.get('ticket') or '?'} {w['path']} · branch {w['branch']} · {w['dirty']} uncommitted file(s), "
                     f"{w['unpushed']} unpushed commit(s) · quiet {fleetproc.hours((w['idle_min'] or 0) * 60)}")
        L.append("  save them: `fleet stale --save` (commits as is and pushes; never --no-verify)")
    if orphans:
        L.append(f"In Progress with no live agent ({len(orphans)}, from {source}): " + ", ".join(orphans)
                 + " · respawn, move back to Todo, or say why")
    if skipped:
        L.append(f"unsaved but live ({len(skipped)}): " + ", ".join(f"{w.get('ticket') or os.path.basename(w['path'])} ({w['why_live']})" for w in skipped))
    return L or ["stale: nothing (no unsaved worktree without an agent, no orphaned In Progress ticket)"]


def status_line(repo, ident, cfg, ttl=600):
    """One line for `fleet status`, or None. A git status per worktree takes seconds on a big
    repo, so the answer is kept for ttl seconds (`fleet stale` itself always looks again)."""
    home = os.environ.get("PLANE_FLEET_HOME") or os.path.expanduser("~/.config/plane-fleet")
    memo = os.path.join(home, "state", f"stale-{fleetproc.slug(repo)[-60:]}.json")
    try:
        m = json.load(open(memo))
        if time.time() - m["at"] < ttl:
            return m["line"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    line = _status_line(repo, ident, cfg)
    try:
        os.makedirs(os.path.dirname(memo), exist_ok=True)
        json.dump({"at": time.time(), "line": line}, open(memo, "w"))
    except OSError:
        pass
    return line


def _status_line(repo, ident, cfg):
    stale, _ = find(repo, ident, cfg)
    if not stale:
        return None
    return (f"stale worktrees ({len(stale)}, no live agent, unsaved work): "
            + ", ".join(f"{w.get('ticket') or os.path.basename(w['path'])} {w['dirty']}f/{w['unpushed']}c" for w in stale[:6])
            + " · `fleet stale --save`")


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="fleet stale", description=__doc__.split("\n\n")[0])
    ap.add_argument("--cwd"); ap.add_argument("--save", action="store_true"); ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--ticket", help="--save: only this ticket's worktree")
    ap.add_argument("--in-progress", help="the In Progress tickets from Plane, comma separated")
    ap.add_argument("--board", help="a `workitem list` JSON file (or - for stdin) to read In Progress tickets from")
    ap.add_argument("--alert", action="store_true"); ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return run_selftest()
    cwd = os.path.abspath(a.cwd or os.getcwd())
    repo, ident, cfg = fleetproc.repo_ident(cwd)
    S = settings(cfg)
    procs, ags = fleetproc.processes(), fleetproc.agents(repo, ident)
    stale, skipped = find(repo, ident, cfg, procs, ags)
    if a.in_progress:
        ip, source = [t.strip() for t in a.in_progress.split(",") if t.strip()], "Plane"
    elif a.board:
        ip, source = in_progress_from_board(sys.stdin.read() if a.board == "-" else open(a.board).read()), "Plane"
    else:
        import fleetctl
        try:
            reg = fleetctl.load_registry(cwd)
            rows = [r for r in fleetctl.load_rows(reg) if r.get("project") in (None, reg.get("_project"))]
        except Exception:
            rows = []
        ip, source = in_progress_from_log(rows, ident=ident), "the run log; pass --in-progress for Plane's list"
    orphans = orphan_tickets(ip, ags, procs)
    code = STALE if stale or orphans else 0
    out = lines(stale, skipped, orphans, source)
    if a.save:
        todo = [w for w in stale if (w.get("ticket") == a.ticket if a.ticket else w.get("ticket"))]
        out.append(f"saving {len(todo)} worktree(s):" if todo else "nothing to save")
        loose = [w for w in stale if not w.get("ticket")]
        if loose and not a.ticket:
            out.append(f"  left {len(loose)} worktree(s) with no ticket id in the name or branch: save those by hand")
        for w in todo:
            ok, line = save(w, S, push=not a.no_push)
            out.append("  " + line)
            if not ok:
                code = SAVE_FAILED
    if a.json:
        print(json.dumps({"stale": stale, "live": skipped, "in_progress_orphans": orphans, "source": source}, indent=2))
    else:
        print("\n".join(out))
    if a.alert and code:
        cmd = (cfg.get("fleet") or {}).get("alert_command")
        if cmd:
            subprocess.run(["bash", "-c", cmd], env={**os.environ, "FLEET_ALERT": "fleet stale: " + " | ".join(out)[:900]})
    return code


# ---------------------------------------------------------------- selftest
def selftest(check):
    import tempfile, shutil
    d = tempfile.mkdtemp(prefix="fleetstale-")
    try:
        sh = lambda *a, cwd=d: subprocess.run(list(a), cwd=cwd, capture_output=True, text=True)
        remote, repo = os.path.join(d, "remote.git"), os.path.join(d, "repo")
        sh("git", "init", "-q", "--bare", remote)
        sh("git", "init", "-q", "-b", "main", repo)
        g = lambda *a, cwd=repo: sh("git", *a, cwd=cwd)
        g("config", "user.email", "t@t"); g("config", "user.name", "t")
        open(os.path.join(repo, "a.txt"), "w").write("a\n")
        g("add", "-A"); g("commit", "-qm", "one"); g("remote", "add", "origin", remote); g("push", "-q", "-u", "origin", "main")
        wt = os.path.join(repo, ".claude", "worktrees")
        for t in ("P-1-dirty", "P-2-unpushed", "P-3-clean", "P-4-live"):
            g("worktree", "add", "-q", "-b", f"feat/{t}", os.path.join(wt, t))
            p = os.path.join(wt, t)
            g("config", "user.email", "t@t", cwd=p); g("config", "user.name", "t", cwd=p)
        open(os.path.join(wt, "P-1-dirty", "new.txt"), "w").write("x\n")
        open(os.path.join(wt, "P-4-live", "new.txt"), "w").write("x\n")
        open(os.path.join(wt, "P-2-unpushed", "b.txt"), "w").write("b\n")
        g("add", "-A", cwd=os.path.join(wt, "P-2-unpushed")); g("commit", "-qm", "local", cwd=os.path.join(wt, "P-2-unpushed"))
        g("push", "-q", "origin", "feat/P-3-clean", cwd=os.path.join(wt, "P-3-clean"))
        g("worktree", "add", "-q", "-b", "feat/P-5", os.path.join(d, "elsewhere", "P-5"))
        open(os.path.join(d, "elsewhere", "P-5", "z.txt"), "w").write("z\n")
        cfg = {"fleet": {"stale": {"idle_minutes": 0}}}
        procs = fleetproc.parse_ps("  900   1 me 10:00 1.0 1000 node run-lane.mjs --ticket P-4 --cwd x\n")
        stale, skipped = find(repo, "P", cfg, procs=procs, ags=[])
        check("stale: a dirty and an unpushed worktree, nothing else",
              sorted((w["ticket"], w["dirty"], w["unpushed"]) for w in stale), [("P-1", 1, 0), ("P-2", 0, 1)])
        check("stale: a live ticket's worktree is skipped, with why", [(w["ticket"], "900" in w["why_live"]) for w in skipped], [("P-4", True)])
        s2, k2 = find(repo, "P", {"fleet": {"stale": {"idle_minutes": 60}}}, procs=procs, ags=[])
        check("stale: a worktree touched within idle_minutes is not stale", (s2, len(k2)), ([], 3))
        check("stale: the report names both and the save command",
              ("P-1" in "\n".join(lines(stale, skipped, [], "x")), "fleet stale --save" in "\n".join(lines(stale, skipped, [], "x"))), (True, True))
        S = settings(cfg)
        by = {w["ticket"]: w for w in stale}
        ok, line = save(by["P-1"], S)
        _, msg, _ = git(by["P-1"]["path"], "log", "-1", "--format=%s")
        _, rem, _ = git(remote, "branch", "--list", "feat/P-1-dirty")
        check("stale --save: commits as is with the default type and pushes", (ok, msg, bool(rem.strip())),
              (True, "chore: save unfinished work (P-1)", True))
        ok, line = save(by["P-2"], S)
        _, rem, _ = git(remote, "branch", "--list", "feat/P-2-unpushed")
        check("stale --save: an unpushed branch is pushed", (ok, bool(rem.strip())), (True, True))
        hooks = os.path.join(d, "hooks"); os.makedirs(hooks)
        open(os.path.join(hooks, "commit-msg"), "w").write("#!/bin/sh\ngrep -q '^chore' \"$1\" && { echo 'type chore is not allowed' >&2; exit 1; }\nexit 0\n")
        os.chmod(os.path.join(hooks, "commit-msg"), 0o755)
        g("config", "core.hooksPath", hooks)
        open(os.path.join(wt, "P-1-dirty", "more.txt"), "w").write("y\n")
        w = inspect(os.path.join(wt, "P-1-dirty")); w["ticket"] = "P-1"
        ok, line = save(w, S)
        check("stale --save: a refusing hook is reported, nothing forced", (ok, "type chore is not allowed" in line, "refused" in line),
              (False, True, True))
        ok, line = save(w, dict(S, commit_type="fix", commit_message="{type}(fleet): save unfinished work ({ticket})"))
        _, msg, _ = git(w["path"], "log", "-1", "--format=%s")
        check("stale --save: the commit type is configurable", (ok, msg), (True, "fix(fleet): save unfinished work (P-1)"))
        check("stale: In Progress from a board list", in_progress_from_board(json.dumps(
            [{"identifier": "P-1", "state_name": "In Progress"}, {"identifier": "P-9", "state_name": "Todo"},
             {"project_identifier": "P", "sequence_id": 7, "state_name": "In Progress"}])), ["P-1", "P-7"])
        now = time.time()
        iso = lambda m: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - m * 60))
        rows = [{"ts": iso(300), "ticket": "P-1", "role": "engineer", "outcome": "spawn"},
                {"ts": iso(200), "ticket": "P-2", "role": "engineer", "outcome": "spawn"},
                {"ts": iso(100), "ticket": "P-2", "role": "engineer", "outcome": "pr_opened"},
                {"ts": iso(10), "ticket": "P-3", "role": "engineer", "outcome": "spawn"},
                {"ts": iso(300), "ticket": "P-8 abc E", "role": "engineer", "outcome": "spawn"}]
        check("stale: In Progress per the log is an old spawn with no result", in_progress_from_log(rows, now, ident="P"), ["P-1"])
        ags = [{"id": "a", "ticket": "P-1", "finished": False, "idle_min": 2, "desc": ""}]
        check("stale: a ticket with a live agent is not orphaned", orphan_tickets(["P-1", "P-6"], ags, []), ["P-6"])
    finally:
        shutil.rmtree(d, ignore_errors=True)


def run_selftest():
    bad = []

    def check(name, got, want):
        ok = got == want
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": got {got!r}, want {want!r}"))
        if not ok:
            bad.append(name)
    selftest(check)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
