#!/usr/bin/env python3
"""fleetproc: who is using the machine, which agents are alive, and what an ended agent left behind.

2026-12-03, one project: four ffmpeg jobs from another project's deleted scratch folder ran for
42 hours with parent 1, about 90% CPU each, and held the machine at load 28 on 12 cores. The
machine gate refused every spawn and never said why. Ended agents also left their Nx daemons
running, one per worktree.

  fleet resources --hogs [--cwd DIR] [--json]
      the top CPU and memory users that are not fleet work, and orphaned processes (parent 1)
      older than fleet.resources.orphan_hours. Names them and prints the kill command; never kills.
  fleet agent-end <TICKET> [--cwd DIR] [--slot S] [--dry-run] [--keep-watchers]
      stops what one agent left: Nx daemons running from that ticket's worktrees (or the slot's
      worktree) and fleet watchers named after the ticket. Nothing outside those worktrees.
  fleet agent-end --ended [--cwd DIR] [--idle-min N] [--dry-run]
      the same, for every agent that has ended (turn finished, quiet N minutes, no process with
      its ticket id still alive). Watchers are left alone here: a live watcher means the agent
      is waiting, not ended. The SubagentStop hook runs this.

Config, all optional, under fleet.resources:
  {"orphan_hours": 6,               a parent-1 process older than this is named as an orphan
   "orphan_min_cpu": 5,             ... when it uses at least this much CPU (%) or 1 GB of memory
   "orphan_ignore": [regex, ...],   added to the built-in list (system daemons, .app bundles)
   "hogs_top": 3}                   how many CPU and memory users to name
Standard library only. Python 3.9.
"""
import json, os, re, signal, subprocess, sys, time

GB = 1024 ** 3
NX_DAEMON = re.compile(r"nx/src/daemon/server/start\.js|nx[/\\]bin[/\\]daemon")
ORPHAN_IGNORE = [r"^/System/", r"^/usr/(libexec|sbin)/", r"^/sbin/", r"\.app/Contents/", r"^/Library/Apple/",
                 r"^/Library/(PrivilegedHelperTools|Application Support)/", r"\bwatchman\b", r"com\.docker|docker",
                 r"\bpostgres\b", r"\bollama\b", r"\bsshd?\b", r"^(/usr/bin/)?(login|launchd|tmux|screen)\b"]
DEFAULTS = {"orphan_hours": 6, "orphan_min_cpu": 5, "orphan_ignore": [], "hogs_top": 3}


def run(args, timeout=15):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------------------------------------------------------------- the process table
def etime_s(s):
    """ps etime '[[dd-]hh:]mm:ss' -> seconds."""
    days = 0
    if "-" in s:
        d, s = s.split("-", 1)
        days = int(d)
    parts = [int(x) for x in s.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    h, m, sec = parts[-3:]
    return days * 86400 + h * 3600 + m * 60 + sec


def parse_ps(text):
    """Rows of `ps -axo pid=,ppid=,user=,etime=,pcpu=,rss=,args=`."""
    out = []
    for line in text.splitlines():
        p = line.split(None, 6)
        if len(p) < 7 or not p[0].isdigit():
            continue
        try:
            out.append({"pid": int(p[0]), "ppid": int(p[1]), "user": p[2], "age_s": etime_s(p[3]),
                        "cpu": float(p[4]), "mem": int(p[5]) * 1024, "cmd": p[6][:400]})
        except ValueError:
            continue
    return out


def processes():
    """Every process on this machine (macOS and Linux). Windows: empty, the gate still works."""
    if os.name == "nt":
        return []
    return parse_ps(run(["ps", "-axo", "pid=,ppid=,user=,etime=,pcpu=,rss=,args="]))


def short(cmd, n=60):
    head = cmd.split()[0] if cmd.split() else cmd
    name = os.path.basename(head)
    rest = cmd[len(head):].strip()
    return (name + (" " + rest if rest else ""))[:n]


def hours(s):
    return f"{s / 3600:.0f}h" if s >= 3600 else f"{s // 60:.0f}m"


# ---------------------------------------------------------------- machine users (pure, tested)
def settings(cfg):
    r = dict(DEFAULTS)
    r.update({k: v for k, v in ((cfg or {}).get("resources") or {}).items() if k in DEFAULTS and v is not None})
    return r


def is_fleet(p, fleet_dirs):
    return any(d and d in p["cmd"] for d in fleet_dirs)


def machine_users(procs, fleet_dirs=(), cfg=None, user=None, me=None):
    """{"cpu": [...], "mem": [...], "orphans": [...], "fleet_leftovers": [...]}, each row a process.
    cpu and mem are processes that are not fleet work (their command names no fleet folder).
    An orphan is the user's own parent-1 process older than orphan_hours that uses CPU or memory,
    and is not a system daemon, an app bundle or on the ignore list. Nx daemons inside a fleet
    folder are fleet leftovers: `fleet agent-end` stops them."""
    S = settings(cfg)
    me = me if me is not None else os.getpid()
    ign = [re.compile(x) for x in ORPHAN_IGNORE + list(S["orphan_ignore"] or [])]
    rows = [p for p in procs if p["pid"] not in (me, 0) and p["ppid"] != me]
    other = [p for p in rows if not is_fleet(p, fleet_dirs)]
    n = int(S["hogs_top"])
    cpu = sorted((p for p in other if p["cpu"] >= 20), key=lambda p: -p["cpu"])[:n]
    mem = sorted((p for p in other if p["mem"] >= GB // 2), key=lambda p: -p["mem"])[:n]
    orphans = [p for p in other
               if p["ppid"] == 1 and (user is None or p["user"] == user)
               and p["age_s"] >= float(S["orphan_hours"]) * 3600
               and (p["cpu"] >= float(S["orphan_min_cpu"]) or p["mem"] >= GB)
               and not any(r.search(p["cmd"]) for r in ign)]
    orphans.sort(key=lambda p: -p["cpu"])
    leftovers = [p for p in rows if NX_DAEMON.search(p["cmd"]) and is_fleet(p, fleet_dirs)]
    return {"cpu": cpu, "mem": mem, "orphans": orphans, "fleet_leftovers": leftovers,
            "orphan_hours": S["orphan_hours"]}


def kill_cmd(pids):
    pids = sorted(set(pids))
    if not pids:
        return ""
    ps = " ".join(str(p) for p in pids)
    return f"kill {ps}   # then, if any is still there after 10 s: kill -9 {ps}"


def row_text(p, orphan_pids=()):
    tag = " ORPHAN" if p["pid"] in orphan_pids else ""
    return (f"pid {p['pid']} {short(p['cmd'])} · cpu {p['cpu']:.0f}% · {p['mem'] / GB:.1f} GB · "
            f"up {hours(p['age_s'])} · parent {p['ppid']}{tag}")


def hog_lines(u):
    """Lines naming the machine's users and the exact kill command. Never kills."""
    L = []
    op = {p["pid"] for p in u["orphans"]}
    if u["cpu"]:
        L.append("top CPU, not fleet work:")
        L += ["  " + row_text(p, op) for p in u["cpu"]]
    if u["mem"]:
        L.append("top memory, not fleet work:")
        L += ["  " + row_text(p, op) for p in u["mem"]]
    if u["orphans"]:
        L.append(f"orphaned (parent 1, older than {u['orphan_hours']}h, still busy): {len(u['orphans'])}")
        L += ["  " + row_text(p, op) for p in u["orphans"]]
        L.append("  nothing was killed. If the owner agrees they are leftovers: " + kill_cmd(op))
    if u["fleet_leftovers"]:
        L.append(f"fleet leftovers: {len(u['fleet_leftovers'])} Nx daemon(s) in worktrees; "
                 "`fleet agent-end --ended` stops the ones whose agent ended")
    return L or ["no busy process outside the fleet, and no orphan"]


def refusal_lines(u, limit=3):
    """The short 'why' a refused gate prints: the biggest users outside the fleet, orphans first."""
    op = {p["pid"] for p in u["orphans"]}
    seen, rows = set(), []
    for p in u["orphans"] + u["cpu"] + u["mem"]:
        if p["pid"] not in seen:
            seen.add(p["pid"]); rows.append(p)
    if not rows:
        return []
    L = ["  why: the biggest users outside the fleet:"] + ["    " + row_text(p, op) for p in rows[:limit]]
    if op:
        L.append("    orphans can go (owner's call, nothing was killed): " + kill_cmd(op))
    L.append("    full list: `fleet resources --hogs`")
    return L


# ---------------------------------------------------------------- agents: alive or ended
def claude_projects_dir():
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return os.path.join(base, "projects")


def slug(repo):
    return re.sub(r"[^A-Za-z0-9]", "-", repo)


def ticket_re(ident):
    return re.compile(r"\b(" + (re.escape(ident) if ident else r"[A-Z][A-Z0-9]{1,9}") + r"-\d+)\b")


def agents(repo, ident=None, window_h=72, now=None, projects_dir=None):
    """Claude Code subagents of sessions in this repo, newest first:
    [{"id", "ticket", "desc", "finished", "idle_min"}]. Reads each agent's meta.json
    ("finished": its turn ended) and transcript mtime, the same way agent-live.sh does."""
    now = now or time.time()
    d = os.path.join(projects_dir or claude_projects_dir(), slug(repo))
    tre = ticket_re(ident)
    out = []
    try:
        sessions = [os.path.join(d, s, "subagents") for s in os.listdir(d)]
    except OSError:
        return out
    for sd in sessions:
        try:
            names = [f for f in os.listdir(sd) if f.endswith(".meta.json")]
        except OSError:
            continue
        for f in names:
            m = os.path.join(sd, f)
            aid = f[:-len(".meta.json")]
            j = os.path.join(sd, aid + ".jsonl")
            try:
                mt = os.stat(j).st_mtime if os.path.exists(j) else os.stat(m).st_mtime
                if now - mt > window_h * 3600:
                    continue
                meta = json.load(open(m))
            except (OSError, ValueError):
                continue
            desc = str(meta.get("description") or "")
            t = tre.search(desc)
            out.append({"id": aid.replace("agent-", "", 1), "ticket": t.group(1) if t else None, "desc": desc,
                        "type": meta.get("agentType"), "finished": bool(meta.get("finished")),
                        "idle_min": int((now - mt) // 60)})
    out.sort(key=lambda a: a["idle_min"])
    return out


def ticket_procs(procs, ticket):
    """Processes whose command carries the ticket id, Nx daemons left out: a daemon wakes nobody."""
    r = re.compile(re.escape(ticket) + r"([^0-9]|$)")
    return [p for p in procs if r.search(p["cmd"]) and not NX_DAEMON.search(p["cmd"])]


def live_tickets(ags, procs, quiet_max_min=120):
    """{ticket: why} for tickets some agent or process still works on. An agent whose turn is
    running and that wrote in the last quiet_max_min minutes is live; so is any process with the
    ticket id in its command (a lane, a watcher, a push)."""
    live = {}
    for a in ags:
        if a["ticket"] and not a["finished"] and a["idle_min"] <= quiet_max_min:
            live.setdefault(a["ticket"], f"agent {a['id']} working ({a['idle_min']} min)")
    tickets = {a["ticket"] for a in ags if a["ticket"]}
    for t in tickets:
        if t not in live and ticket_procs(procs, t):
            live[t] = f"process {ticket_procs(procs, t)[0]['pid']} carries it"
    return live


def ended_tickets(ags, procs, idle_min=5):
    """Tickets whose newest agent finished at least idle_min ago and that nothing alive carries."""
    newest = {}
    for a in ags:                       # sorted newest first
        if a["ticket"] and a["ticket"] not in newest:
            newest[a["ticket"]] = a
    live = live_tickets(ags, procs)
    return sorted(t for t, a in newest.items() if a["finished"] and a["idle_min"] >= idle_min and t not in live)


# ---------------------------------------------------------------- agent end
def worktrees(repo):
    """[(path, branch)] for every linked worktree of the repo."""
    out = run(["git", "-C", repo, "worktree", "list", "--porcelain"])
    trees, cur = [], {}
    for line in out.splitlines() + [""]:
        if not line:
            if cur.get("path"):
                trees.append((cur["path"], cur.get("branch", "")))
            cur = {}
        elif line.startswith("worktree "):
            cur["path"] = line[9:]
        elif line.startswith("branch "):
            cur["branch"] = line[7:].replace("refs/heads/", "")
    return trees[1:]


def ticket_worktrees(trees, ticket):
    r = re.compile(r"(^|[^A-Za-z0-9])" + re.escape(ticket) + r"([^0-9]|$)", re.I)
    return [p for p, b in trees if r.search(os.path.basename(p)) or r.search(b or "")]


def nx_daemons_in(procs, dirs):
    """Nx daemons running from inside one of dirs (their node_modules sit in the worktree)."""
    dirs = [d.rstrip("/") + "/" for d in dirs if d]
    return [p for p in procs if NX_DAEMON.search(p["cmd"]) and any(d in p["cmd"] for d in dirs)]


def stop(pids, killer=os.kill, wait_s=5.0, alive=None):
    """SIGTERM, wait, report what is left. Never SIGKILL."""
    sent = []
    for pid in pids:
        try:
            killer(pid, signal.SIGTERM)
            sent.append(pid)
        except OSError:
            pass
    alive = alive or (lambda pid: _alive(pid))
    end = time.time() + wait_s
    while time.time() < end and any(alive(p) for p in sent):
        time.sleep(0.2)
    return [p for p in sent if not alive(p)], [p for p in sent if alive(p)]


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def end_agent(ticket, repo, procs=None, slot_dirs=(), watchers=True, dry=False, killer=os.kill, trees=None,
              min_age_s=0):
    """Stop one agent's leftovers. Returns lines saying what was done. min_age_s: only daemons
    at least this old (the sweep passes the agent's idle time, so a daemon someone started in
    that worktree after the agent ended is left alone)."""
    procs = processes() if procs is None else procs
    dirs = ticket_worktrees(worktrees(repo) if trees is None else trees, ticket) + list(slot_dirs)
    daemons = [p for p in nx_daemons_in(procs, dirs) if p["age_s"] >= min_age_s]
    L = []
    if daemons:
        pids = [p["pid"] for p in daemons]
        if dry:
            L.append(f"{ticket}: would stop Nx daemon(s) {' '.join(map(str, pids))} in {', '.join(sorted(set(dirs)))}")
        else:
            done, left = stop(pids, killer)
            L.append(f"{ticket}: stopped Nx daemon(s) {' '.join(map(str, done)) or '-'}"
                     + (f"; still running {' '.join(map(str, left))}" if left else ""))
    if watchers:
        sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
        import fleetwatch
        d = fleetwatch.home()
        names = [f[:-5] for f in sorted(os.listdir(d)) if f.endswith(".json") and f.startswith(ticket + "-")] if os.path.isdir(d) else []
        live = [n for n in names if fleetwatch.alive(fleetwatch.read(n))]
        if live and dry:
            L.append(f"{ticket}: would stop watcher(s) {', '.join(live)}")
        elif live:
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                fleetwatch.stop_prefix(ticket + "-")
            left = [n for n in live if fleetwatch.alive(fleetwatch.read(n))]
            L.append(f"{ticket}: stopped watcher(s) {', '.join(n for n in live if n not in left)}"
                     + (f"; still running {', '.join(left)}" if left else ""))
    return L or [f"{ticket}: nothing left behind"]


# ---------------------------------------------------------------- cli
def repo_ident(cwd):
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import fleetctl
    common = fleetctl.git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    repo = os.path.dirname(common.rstrip("/")) if common else cwd
    cfg = fleetctl.project_config(cwd) or {}
    return repo, ((cfg.get("plane") or {}).get("identifier")), cfg


def agent_end_main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="fleet agent-end", description="Stop what an ended agent left running.")
    ap.add_argument("ticket", nargs="?"); ap.add_argument("--cwd"); ap.add_argument("--slot")
    ap.add_argument("--ended", action="store_true", help="every agent that has ended")
    ap.add_argument("--idle-min", type=int, default=5); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--keep-watchers", action="store_true"); ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    cwd = os.path.abspath(a.cwd or os.getcwd())
    repo, ident, cfg = repo_ident(cwd)
    procs = processes()
    slot_dirs = []
    if a.slot:
        row = ((cfg.get("fleet") or {}).get("slots") or {}).get(a.slot) or {}
        if a.slot == "shared":
            ap.error("never the shared row")
        import glob
        if row.get("worktree"):
            slot_dirs = glob.glob(os.path.join(repo, row["worktree"].replace("<slot>", a.slot)))
    if a.ended:
        if a.ticket:
            ap.error("--ended takes no ticket")
        ags = agents(repo, ident)
        ts = ended_tickets(ags, procs, a.idle_min)
        idle = {}
        for x in ags:
            idle.setdefault(x["ticket"], x["idle_min"])
        lines = []
        for t in ts:
            got = end_agent(t, repo, procs, watchers=False, dry=a.dry_run, min_age_s=max(0, idle[t] * 60 - 120))
            lines += [x for x in got if not x.endswith("nothing left behind")]
        if not a.quiet or lines:
            print("\n".join(lines) or f"agent-end: {len(ts)} ended agent(s), nothing left behind")
        return 0
    if not a.ticket and not slot_dirs:
        ap.error("name a ticket, --slot, or --ended")
    print("\n".join(end_agent(a.ticket or f"slot-{a.slot}", repo, procs, slot_dirs,
                              watchers=bool(a.ticket) and not a.keep_watchers, dry=a.dry_run)))
    return 0


def hogs_main(cwd, as_json=False):
    """`fleet resources --hogs`."""
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import fleetres
    cfg, paths, wdirs = fleetres.context(cwd)
    u = machine_users(processes(), list(wdirs) + list(paths), cfg, user=current_user())
    if as_json:
        print(json.dumps(u, indent=2))
    else:
        print("\n".join(hog_lines(u)))
    return 0


def current_user():
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    except Exception:
        return os.environ.get("USER")


def gate_why(cwd_paths, wdirs, cfg):
    """refusal_lines() for this machine now; [] when the process table cannot be read."""
    try:
        return refusal_lines(machine_users(processes(), list(wdirs) + list(cwd_paths), cfg, user=current_user()))
    except Exception:
        return []


# ---------------------------------------------------------------- selftest
def selftest(check):
    ps = """  101     1 me       1-18:02:11  91.0 120000 /opt/homebrew/bin/ffmpeg -i /tmp/x/scratch/a.mov out.mp4
  102     1 me       1-18:02:10  89.5 118000 /opt/homebrew/bin/ffmpeg -i /tmp/x/scratch/b.mov out.mp4
  103     1 me       02:00:00    95.0 100000 /opt/homebrew/bin/ffmpeg -i fresh.mov o.mp4
  104     1 me       3-00:00:00  40.0 400000 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome
  105     1 root     9-00:00:00  30.0 100000 /usr/sbin/somed
  106     1 me       2-00:00:00   0.1  50000 /usr/local/bin/idle-thing
  107     1 me       1-00:00:00   2.6 305200 /usr/bin/node /r/.claude/worktrees/P-7-x/node_modules/nx/src/daemon/server/start.js
  108   500 me          10:00   120.0 4000000 node /r/.claude/worktrees/P-8/node_modules/.bin/jest
  109   500 me          10:00    10.0 3500000 /usr/bin/java -Xmx3g big.jar
  110     1 me       8-00:00:00   1.0 60000 /usr/local/bin/watchman --foreground
"""
    procs = parse_ps(ps)
    check("proc: parse ps rows", (len(procs), procs[0]["age_s"]), (10, 42 * 3600 + 2 * 60 + 11))
    check("proc: etime forms", (etime_s("05:07"), etime_s("01:02:03"), etime_s("2-00:00:01")), (307, 3723, 172801))
    u = machine_users(procs, ["/r/.claude/worktrees", "/r"], {}, user="me", me=99999)
    check("hogs: the 42 h ffmpeg jobs are orphans, the fresh one is not",
          sorted(p["pid"] for p in u["orphans"]), [101, 102])
    check("hogs: app bundles, other users, idle and ignored daemons are not orphans",
          any(p["pid"] in (104, 105, 106, 110) for p in u["orphans"]), False)
    check("hogs: top CPU names non-fleet work only, busiest first", [p["pid"] for p in u["cpu"]], [103, 101, 102])
    check("hogs: a fleet worktree's jest is not a machine hog", any(p["pid"] == 108 for p in u["cpu"] + u["mem"]), False)
    check("hogs: top memory names the java job", u["mem"][0]["pid"], 109)
    check("hogs: Nx daemons in worktrees are fleet leftovers", [p["pid"] for p in u["fleet_leftovers"]], [107])
    lines = hog_lines(u)
    check("hogs: the exact kill command, never run", any("kill 101 102" in l for l in lines), True)
    check("hogs: says nothing was killed", any("nothing was killed" in l for l in lines), True)
    why = refusal_lines(u)
    check("hogs: a refused gate names the orphans first", ("pid 101" in why[1], "ORPHAN" in why[1]), (True, True))
    u2 = machine_users(procs, ["/r"], {"resources": {"orphan_hours": 1}}, user="me", me=99999)
    check("hogs: orphan_hours is configurable", 103 in [p["pid"] for p in u2["orphans"]], True)
    u3 = machine_users(procs, ["/r"], {"resources": {"orphan_ignore": ["ffmpeg"]}}, user="me", me=99999)
    check("hogs: orphan_ignore drops a pattern", u3["orphans"], [])
    check("hogs: a calm machine says so", hog_lines({"cpu": [], "mem": [], "orphans": [], "fleet_leftovers": [], "orphan_hours": 6}),
          ["no busy process outside the fleet, and no orphan"])
    # agents
    import tempfile, shutil
    d = tempfile.mkdtemp(prefix="fleetproc-")
    try:
        sd = os.path.join(d, slug("/r/app"), "sess1", "subagents")
        os.makedirs(sd)
        now = time.time()

        def agent(aid, desc, finished, idle_min):
            json.dump({"description": desc, "agentType": "fleet-engineer", **({"finished": True} if finished else {})},
                      open(os.path.join(sd, f"agent-{aid}.meta.json"), "w"))
            j = os.path.join(sd, f"agent-{aid}.jsonl")
            open(j, "w").write("{}\n")
            os.utime(j, (now - idle_min * 60, now - idle_min * 60))
        agent("a1", "Build P-7", True, 30)
        agent("a2", "Build P-8", False, 3)
        agent("a3", "Test P-9", True, 20)
        agent("a4", "Build P-10", True, 1)
        ags = agents("/r/app", "P", now=now, projects_dir=d)
        check("agents: read from meta and transcript", sorted(a["ticket"] for a in ags), ["P-10", "P-7", "P-8", "P-9"])
        p9 = parse_ps("  300   200 me 10:00 1.0 1000 python3 fleetwatch.py P-9-ci --until x\n")
        live = live_tickets(ags, procs + p9)
        check("agents: a working agent and a watcher keep a ticket live", sorted(live), ["P-8", "P-9"])
        check("agents: ended = finished, quiet, nothing alive (an Nx daemon does not count)",
              ended_tickets(ags, procs + p9, idle_min=5), ["P-7"])
        trees = [("/r/.claude/worktrees/P-7-x", "feat/P-7-x"), ("/r/.claude/worktrees/P-70", "feat/P-70")]
        check("agent-end: a ticket's worktrees, not a longer number's", ticket_worktrees(trees, "P-7"), ["/r/.claude/worktrees/P-7-x"])
        killed = []
        got = end_agent("P-7", "/r", procs, watchers=False, killer=lambda pid, sig: killed.append(pid), trees=trees)
        check("agent-end: stops only the Nx daemon in that worktree", killed, [107])
        check("agent-end: reports it", "stopped Nx daemon(s) 107" in got[0] or "still running 107" in got[0], True)
        killed.clear()
        got = end_agent("P-8", "/r", procs, watchers=False, killer=lambda pid, sig: killed.append(pid), trees=trees)
        check("agent-end: nothing of another ticket's", (killed, got), ([], ["P-8: nothing left behind"]))
        got = end_agent("P-7", "/r", procs, watchers=False, dry=True, trees=trees, min_age_s=2 * 86400)
        check("agent-end: a daemon started after the agent ended is left alone", got, ["P-7: nothing left behind"])
        got = end_agent("P-7", "/r", procs, watchers=False, dry=True, trees=trees)
        check("agent-end: dry run names it", got[0].startswith("P-7: would stop Nx daemon(s) 107"), True)
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--selftest"]:
        bad = []

        def _check(name, got, want):
            ok = got == want
            print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": got {got!r}, want {want!r}"))
            if not ok:
                bad.append(name)
        selftest(_check)
        sys.exit(1 if bad else 0)
    sys.exit(agent_end_main(sys.argv[1:]))
