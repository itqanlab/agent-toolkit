#!/usr/bin/env python3
"""fleetstatus — the PM's whole view of the fleet in one call.

Measured 2026-10-25 on one project: the PM spent about 2,000 calls a month reading the usage
meter, looping over slot ports, and polling PRs and CI one at a time, each call carrying a
median 300k+ tokens of context. `fleet status` answers all of it at once: budget, slots
and who holds them, lanes running and just ended, open PRs with their required checks, labels
and mergeability, trunk CI, and worktrees left with no open PR. The board itself stays a Plane
MCP read.

Held work: the PM records a Todo ticket it skips for its blockers with `fleet held set`, from the
relations it already read at pick time. Status then needs no Plane call to say when that ticket
could start now, stacked on its blockers' pushed branches.

Since 2.14 it also shows failed test rounds per open PR against fleet.test_rounds_max (2026-11,
one project: a ticket had 10 rework sessions while the PM's cap of two was only text), slots
whose ports are free but whose databases or scratch folders remain, "required ran: x of y" on a
group PR from group.must_run, spawns parked in the queue, and open owner questions with their
age (approved PRs once waited 12 hours on an owner answer nobody was tracking).

Standard library only. Python 3.9.
"""
import datetime, glob, json, os, re, subprocess, sys, time

RECENT_S = 6 * 3600
HELD_SEEN_KEEP = 5000      # sightings kept in the held-work log


def sh(args, cwd=None, timeout=60):
    try:
        r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, str(e)
    if r.returncode:
        return None, (r.stderr.strip().splitlines() or ["exit %d" % r.returncode])[-1]
    return r.stdout, None


def ago(t, now=None):
    if not t:
        return "?"
    s = max(0, (now or time.time()) - t)
    return f"{s / 60:.0f}m" if s < 5400 else f"{s / 3600:.1f}h"


def epoch(s):
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


# ---------------------------------------------------------------- checks
def check_state(c):
    """One rollup entry -> pass | fail | running | skipped."""
    if c.get("__typename") == "StatusContext":
        st = (c.get("state") or "").upper()
        return {"SUCCESS": "pass", "FAILURE": "fail", "ERROR": "fail"}.get(st, "running")
    if (c.get("status") or "").upper() != "COMPLETED":
        return "running"
    con = (c.get("conclusion") or "").upper()
    if con in ("SUCCESS", "NEUTRAL"):
        return "pass"
    if con == "NOT_STARTED":
        return "not started"
    if con == "SKIPPED":
        return "skipped"
    return "fail"


def latest_states(rollup):
    """{name: (time, state)}. Latest run per check name wins, except that a skipped run never
    hides a real one (a skipped duplicate can sit under the same name while the real run goes)."""
    latest = {}
    for c in rollup or []:
        name = c.get("name") or c.get("context") or "?"
        t = c.get("startedAt") or c.get("completedAt") or ""
        st = check_state(c)
        cur = latest.get(name)
        if cur is None or ((st != "skipped", t) >= (cur[1] != "skipped", cur[0])):
            latest[name] = (t, st)
    return latest


def required_ran(rollup, names):
    """(passed, total, [jobs not passed with their state]) for group.must_run on one PR."""
    latest = latest_states(rollup)
    sts = {n: latest.get(n, (None, "missing"))[1] for n in names}
    return sum(1 for v in sts.values() if v == "pass"), len(names), [f"{n} {v}" for n, v in sts.items() if v != "pass"]


def is_group_pr(p):
    import fleetsize
    return fleetsize.is_group_branch(p.get("branch") or p.get("headRefName"))


NOT_STARTED_RE = re.compile(r"job was not started|payments have failed|spending limit", re.I)
SHORT_FAIL_S = 15


def job_id(c):
    m = re.search(r"/job/(\d+)", str(c.get("detailsUrl") or ""))
    return m.group(1) if m else None


def short_fail(c):
    """A failed check run that took seconds: the shape of a job GitHub refused to start."""
    if c.get("__typename") != "CheckRun" or (c.get("conclusion") or "").upper() != "FAILURE":
        return False
    a, b = epoch(c.get("startedAt")), epoch(c.get("completedAt"))
    return a is not None and b is not None and 0 <= b - a <= SHORT_FAIL_S and bool(job_id(c))


def not_started_names(raw, repo, annotations=None):
    """{check name: GitHub's reason} for checks GitHub never started (billing, spending limit).
    The rollup says only FAILURE, so the newest short failure of each name is read once through
    its annotations. One API call per check name, only for names that failed in seconds."""
    newest = {}
    for p in raw or []:
        for c in p.get("statusCheckRollup") or []:
            if short_fail(c):
                n = c.get("name") or "?"
                if n not in newest or (c.get("completedAt") or "") > (newest[n].get("completedAt") or ""):
                    newest[n] = c
    out = {}
    for n, c in newest.items():
        if annotations:
            msgs = annotations(job_id(c))
        else:
            got, err = sh(["gh", "api", f"repos/{{owner}}/{{repo}}/check-runs/{job_id(c)}/annotations",
                           "--jq", ".[].message"], cwd=repo)
            msgs = got or ""
        if NOT_STARTED_RE.search(msgs or ""):
            out[n] = (msgs or "").strip().splitlines()[0].split(". ")[0].rstrip(".")[:160] + "."
    return out


def mark_not_started(raw, names):
    for p in raw or []:
        for c in p.get("statusCheckRollup") or []:
            if (c.get("name") or "?") in names and short_fail(c):
                c["conclusion"] = "NOT_STARTED"


def summarize_checks(rollup, required=()):
    """(text, required_state). required_state: green, red, running, missing (a required job has
    not run) or n/a (no required jobs configured)."""
    latest = latest_states(rollup)
    counts = {}
    for _, st in latest.values():
        counts[st] = counts.get(st, 0) + 1
    fails = sorted(n for n, (_, st) in latest.items() if st == "fail")
    req = None
    if required:
        sts = [latest.get(j, (None, "missing"))[1] for j in required]
        req = ("red" if "fail" in sts else "running" if "running" in sts
               else "missing" if ("missing" in sts or "not started" in sts) else "green")
    text = " ".join(f"{counts[k]} {k}" for k in ("pass", "running", "fail", "skipped", "not started") if counts.get(k)) or "no checks"
    if fails:
        text += " (" + ", ".join(fails[:3]) + (" …" if len(fails) > 3 else "") + ")"
    return text, req or "n/a"


# ---------------------------------------------------------------- slots
def listeners():
    """{port: pid} for every TCP listener, from one lsof call."""
    out, _ = sh(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-F", "pn"], timeout=20)
    res, pid = {}, None
    for line in (out or "").splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid:
            m = re.search(r":(\d+)$", line)
            if m:
                res.setdefault(int(m.group(1)), pid)
    return res


def cwd_of(pid):
    out, _ = sh(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"], timeout=10)
    for line in (out or "").splitlines():
        if line.startswith("n"):
            return line[1:]
    return None


def slots_view(cfg, repo):
    slots = (cfg.get("fleet") or {}).get("slots") or {}
    ports = listeners()
    parts = []
    for name, s in slots.items():
        if not isinstance(s, dict) or name.startswith("$"):
            continue
        busy = [(k, s[k], ports[s[k]]) for k in ("api", "client") if isinstance(s.get(k), int) and s[k] in ports]
        if name == "shared":
            parts.append(f"shared {'up' if busy else 'down'} (owner's, never assigned)")
            continue
        if not busy:
            parts.append(f"{name} free")
            continue
        where = cwd_of(busy[0][2]) or "?"
        if repo and where.startswith(repo):
            where = where[len(repo):].lstrip("/") or "."
        parts.append(f"{name} busy ({'+'.join(k for k, _, _ in busy)} · {where})")
    return parts


# ---------------------------------------------------------------- lanes
def lanes_view(state_home, repo, now=None):
    now = now or time.time()
    running, ended = [], []
    for p in sorted(glob.glob(os.path.join(state_home, "lanes", "*.json"))):
        try:
            with open(p) as f:
                l = json.load(f)
        except (OSError, ValueError):
            continue
        if repo and l.get("cwd") and not str(l["cwd"]).startswith(repo):
            continue
        start = epoch(l.get("startedAt"))
        who = f"{l.get('executor')}:{l.get('model')} {l.get('role')} {l.get('ticket')}"
        if l.get("status") == "running":
            alive = False
            try:
                os.kill(int(l.get("pid") or 0), 0)
                alive = bool(l.get("pid"))
            except (OSError, ValueError):
                pass
            if alive:
                running.append(f"{who} · {ago(start, now)}")
                continue
            # The lane runner was killed (reboot, kill -9, a closed terminal) before it could write
            # its end. Write it here, once, so the row stops showing as running on every status.
            l.update(status="died", finishedAt=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
                     error="process gone; marked died by fleet status")
            try:
                tmp = p + ".tmp"
                with open(tmp, "w") as f:
                    json.dump(l, f, indent=1)
                os.replace(tmp, p)
            except OSError:
                running.append(f"{who} · {ago(start, now)} · PROCESS GONE (dead lane)")
                continue
            ended.append(f"{who} · died (process gone, marked now)")
        else:
            end = epoch(l.get("finishedAt"))
            if end and now - end <= RECENT_S:
                ended.append(f"{who} · {l.get('status')} {ago(end, now)} ago")
    return running, ended


IDLE_S = 15 * 60


def idle_after_lane(state_home, repo, joint_rows, prs, now=None, idle_s=IDLE_S):
    """Tickets whose last lane ended over idle_s ago with nothing started since.

    Found 2026-12-05: a spec amend finished green and sat 30 minutes because the PM's waiter was
    armed on another lane. A ticket is skipped when its latest joint check passed, or when an
    open PR carrying it is qa-approved or is a group PR (it waits on CI, not on the PM)."""
    now = now or time.time()
    last = {}
    for p in sorted(glob.glob(os.path.join(state_home, "lanes", "*.json"))):
        try:
            with open(p) as f:
                l = json.load(f)
        except (OSError, ValueError):
            continue
        if repo and l.get("cwd") and not str(l["cwd"]).startswith(repo):
            continue
        t = l.get("ticket")
        if not t:
            continue
        if t not in last or (epoch(l.get("startedAt")) or 0) >= (epoch(last[t].get("startedAt")) or 0):
            last[t] = l
    joint = {}
    for r in joint_rows or []:
        if r.get("ticket"):
            joint[r["ticket"]] = r.get("result")
    waiting = set()
    for p in prs or []:
        if "qa-approved" in (p.get("labels") or []) or is_group_pr(p):
            waiting.update(p.get("tickets") or [])
    out = []
    for t, l in sorted(last.items()):
        if l.get("status") == "running" or t in waiting or joint.get(t) == "PASS":
            continue
        end = epoch(l.get("finishedAt"))
        if end and idle_s <= now - end <= RECENT_S:
            out.append(f"{t} after {l.get('role')} {l.get('status')} · idle {ago(end, now)}")
    return out


# ---------------------------------------------------------------- PRs, CI, worktrees
def prs_view(repo, cfg, ident_re):
    out, err = sh(["gh", "pr", "list", "--state", "open", "--limit", "100", "--json",
                   "number,title,headRefName,baseRefName,isDraft,labels,mergeable,statusCheckRollup,updatedAt,createdAt,files"], cwd=repo)
    if err:
        return None, err
    required = (cfg.get("ci") or {}).get("required_jobs") or ()
    import fleetsize
    scfg = fleetsize.size_cfg(cfg)
    rows = []
    raw = json.loads(out)
    not_started = not_started_names(raw, repo)
    mark_not_started(raw, not_started)
    for p in raw:
        text, req = summarize_checks(p.get("statusCheckRollup"), required)
        tickets = sorted(set(ident_re.findall((p.get("headRefName") or "") + " " + (p.get("title") or ""))))
        labels = [l.get("name") for l in p.get("labels") or []]
        row = {"number": p["number"], "tickets": tickets, "branch": p.get("headRefName"), "base": p.get("baseRefName"),
               "draft": p.get("isDraft"), "labels": labels, "mergeable": p.get("mergeable"), "checks": text,
               "required": req, "updated": p.get("updatedAt"), "created": p.get("createdAt")}
        if tickets and not is_group_pr(row) and p.get("files") is not None:
            row["size"] = pr_size(p["files"], scfg)
        must = [str(x) for x in ((cfg.get("group") or {}).get("must_run") or [])]
        if must and is_group_pr(row):
            row["must_run"] = required_ran(p.get("statusCheckRollup"), must)
        rows.append(row)
    if rows and not_started:
        rows[0]["_not_started"] = not_started
    return rows, None


def pr_size(files, scfg):
    """A ticket PR against the size ceiling (fleetsize.py). gh lists at most 100 files a PR, so a
    PR at 100 is a floor, already far over any file ceiling."""
    import fleetsize
    m = fleetsize.measure([{"path": f.get("path"), "additions": f.get("additions"), "deletions": f.get("deletions")}
                           for f in files], scfg)
    over, why = fleetsize.verdict(m, scfg)
    return {"code_lines": m["code_lines"], "code_files": m["code_files"], "over": over, "why": why,
            "truncated": len(files) >= 100}


def size_flag(p, allowed=()):
    z = p.get("size") or {}
    if not z.get("over"):
        return None
    ok = any(t in allowed for t in p.get("tickets") or [])
    return ("OVER SIZE " + z["why"] + (" (at least: gh lists 100 files)" if z.get("truncated") else "")
            + (" (owner allowed)" if ok else ": split via the planner, or `fleet size allow`"))


def pm_context_line(cfg):
    try:
        import fleetpm
        return fleetpm.check(cfg)
    except Exception:
        return None


def timer_line(home, project):
    try:
        import fleetschedule
        return fleetschedule.health_line(fleetschedule.timer_health(home, project))
    except Exception:
        return None


def size_allowed(fleetctl, project):
    try:
        return {a.get("ticket") for a in fleetctl.read_jsonl(fleetctl.state_file("size-allow", project))}
    except Exception:
        return set()


def trunk_ci(repo, trunk):
    out, err = sh(["gh", "run", "list", "--branch", trunk, "--limit", "5", "--json",
                   "name,status,conclusion,createdAt,event"], cwd=repo)
    if err:
        return None, err
    return json.loads(out), None


def worktrees_view(repo, open_branches):
    out, _ = sh(["git", "-C", repo, "worktree", "list", "--porcelain"])
    trees, cur = [], {}
    for line in (out or "").splitlines() + [""]:
        if not line:
            if cur:
                trees.append(cur)
            cur = {}
        elif line.startswith("worktree "):
            cur["path"] = line[9:]
        elif line.startswith("branch "):
            cur["branch"] = line[7:].replace("refs/heads/", "")
    extra = [t for t in trees[1:]]
    orphan = [t for t in extra if t.get("branch") not in open_branches]
    return extra, orphan


# ---------------------------------------------------------------- held work
# Measured on one project: the PM held a ticket about 3 hours for a blocker that sat in an open
# group PR. 16 tickets waited behind it, and the machine had room for 4 heavy jobs while 1 or 2
# ran. pick.md already said to start it stacked. Nothing checked.
def held_paths(state_home, project):
    d = os.path.join(state_home, "held")
    return os.path.join(d, f"{project}.json"), os.path.join(d, f"{project}-seen.jsonl")


def load_held(path):
    """{ticket: {"blocked_by": [...], "since": iso}} or {} when nothing is recorded."""
    try:
        with open(path) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    t = d.get("tickets") if isinstance(d, dict) else None
    return t if isinstance(t, dict) else {}


def save_held(path, tickets):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"tickets": tickets}, f, indent=2, sort_keys=True)
    os.replace(tmp, path)


def seq(t):
    m = re.search(r"-(\d+)$", t or "")
    return (t.rsplit("-", 1)[0], int(m.group(1))) if m else (t or "", 0)


def free_slot_count(slots):
    return sum(1 for p in slots if p.endswith(" free") and not p.startswith("shared"))


def stack_chains(prs, trunk):
    """Open ticket PRs stacked on another open ticket PR's branch, as chains from the bottom.
    [[#bottom, ..., #top], ...], deepest first. A PR on the trunk or a group branch is depth 0."""
    heads = {p.get("branch"): p for p in prs or [] if p.get("tickets") and not is_group_pr(p)}
    below = {p["number"]: heads[p.get("base")]["number"] for p in heads.values()
             if p.get("base") != trunk and p.get("base") in heads}
    chains = []
    for top in set(below) - set(below.values()):
        c, n = [top], top
        while n in below and below[n] not in c:
            n = below[n]
            c.append(n)
        chains.append(c[::-1])
    return sorted(chains, key=lambda c: (-len(c), c))


def stack_lines(chains, one_level):
    if not chains:
        return []
    deep = [c for c in chains if len(c) > 2]
    n = len({x for c in chains for x in c[1:]})
    line = f"stacks: {n} PR(s) stacked on a ticket branch, deepest chain {len(chains[0]) - 1}: " + " → ".join(f"#{x}" for x in chains[0])
    if deep:
        line += (f" · {len(deep)} chain(s) past one level: a red or late parent holds every PR above it"
                 + (" (small_groups trial: stack one level only)" if one_level else ""))
    return [line]


def held_work(held, prs, free_slots, gate, running=(), trunk=None, one_level=False):
    """The held tickets that could start now, stacked on their blockers' pushed branches.

    A ticket qualifies when every blocker has an open PR (draft, approved, or named in a group
    PR), at least one slot is free and the machine admits a heavy spawn (ok, or tight with room).
    A ticket that already has its own PR or a running lane is not held any more. With one_level
    (the small_groups trial) a blocker whose own PR is stacked on another ticket branch is not
    offered: the ticket waits until that blocker sits on the trunk or in a group."""
    import fleetres
    if not held or free_slots < 1 or not fleetres.admit(gate, True):
        return []
    by = {}
    for p in prs or []:
        for t in p.get("tickets") or []:
            by.setdefault(t, []).append(p)
    busy = " ".join(running)
    out = []
    for t in sorted(held, key=seq):
        blockers = [b for b in (held[t].get("blocked_by") or []) if b != t]
        if not blockers or t in by or re.search(r"(^|[^A-Za-z0-9-])" + re.escape(t) + r"([^0-9]|$)", busy):
            continue
        found = []
        for b in blockers:
            ps = by.get(b) or []
            own = [p for p in ps if not is_group_pr(p)]
            group = [p for p in ps if is_group_pr(p)]
            pick = (own or group or [None])[0]
            if not pick:
                break
            if one_level and own and trunk and pick.get("base") not in (None, trunk) \
                    and not is_group_pr({"branch": pick.get("base")}):
                break
            found.append({"ticket": b, "pr": pick["number"], "branch": pick["branch"],
                          "group": group[0]["number"] if group and own else None,
                          "approved": "qa-approved" in (pick.get("labels") or [])})
        else:
            branches = list(dict.fromkeys(f["branch"] for f in found))
            out.append({"ticket": t, "blockers": found, "stack_on": branches[0], "merge_in": branches[1:],
                        "since": held[t].get("since")})
    return out


def held_lines(items, free_slots):
    if not items:
        return []
    L = [f"held work ({len(items)}; {free_slots} slot(s) free, machine has room). Start it stacked now, "
         "or log why not (pick.md):"]
    for h in items:
        bl = ", ".join(f"{b['ticket']} #{b['pr']}" + (" approved" if b["approved"] else "")
                       + (f" in group #{b['group']}" if b["group"] else "") for b in h["blockers"])
        tail = f" then merge in {', '.join(h['merge_in'])}" if h["merge_in"] else ""
        L.append(f"  {h['ticket']} held by {bl} · stack on {h['stack_on']}{tail}"
                 + (f" · held {ago(epoch(h['since']))}" if h.get("since") else ""))
    return L


def record_seen(path, items, free_slots, now=None):
    """One line per held ticket per status call. `fleet retro` turns these into held hours."""
    if not items:
        return
    ts = datetime.datetime.fromtimestamp(now or time.time(), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a") as f:
            for h in items:
                f.write(json.dumps({"ts": ts, "ticket": h["ticket"], "blocked_by": [b["ticket"] for b in h["blockers"]],
                                    "free_slots": free_slots}) + "\n")
        with open(path) as f:
            lines = f.readlines()
        if len(lines) > HELD_SEEN_KEEP:
            with open(path, "w") as f:
                f.writelines(lines[-HELD_SEEN_KEEP:])
    except OSError:
        pass


def prune_held(held, prs):
    """Drop held tickets that now have a PR of their own: they were started."""
    started = {t for p in prs or [] if not is_group_pr(p) for t in p.get("tickets") or []}
    return {t: v for t, v in held.items() if t not in started}


# Plane relations are readable through the MCP (`workitem tree`, `workitem_relation list`), so
# held tickets are exact, not a lower bound from what the PM happened to record (ATK-65).
DONE_GROUPS = ("completed", "cancelled")
DONE_NAMES = ("done", "cancelled", "canceled", "merged")


def _ident(x):
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        if x.get("identifier"):
            return x["identifier"]
        if x.get("project_identifier") and x.get("sequence_id") is not None:
            return f"{x['project_identifier']}-{x['sequence_id']}"
    return None


def _done(x):
    return isinstance(x, dict) and (str(x.get("state_group") or "").lower() in DONE_GROUPS
                                    or str(x.get("state_name") or "").lower() in DONE_NAMES)


def relations_from(raw, ticket=None):
    """{ticket: [open blockers]} from MCP output fed in: a `workitem tree` result (rows with
    identifier, state and blocked_by), a `workitem_relation list` result for one --ticket, a
    plain {ticket: [blockers]} map, or a list of {ticket|identifier, blocked_by}. Done and
    cancelled tickets hold nothing, and a blocker known to be done does not hold."""
    d = json.loads(raw)
    if isinstance(d, dict) and "result" in d and len(d) <= 2:
        d = d["result"]
    rows, state = [], {}
    if isinstance(d, dict) and all(isinstance(v, list) for v in d.values()) and d and \
            all(re.match(r"^[A-Z][A-Z0-9]*-\d+$", k) for k in d):
        return {k: [b for b in map(_ident, v) if b] for k, v in d.items()}
    if isinstance(d, dict) and ("results" in d or "root" in d):
        rows = list(d.get("results") or [])
        if isinstance(d.get("root"), dict):
            rows.append(d["root"])
    elif isinstance(d, list):
        rows = d
    elif isinstance(d, dict) and ticket:
        rows = [dict(d, identifier=ticket)]
    for r in rows:
        i = _ident(r) or (r.get("ticket") if isinstance(r, dict) else None)
        if i:
            state[i] = r
    out = {}
    for i, r in state.items():
        if _done(r):
            out[i] = []
            continue
        if "blocked_by" not in r:
            continue
        bl = []
        for b in r.get("blocked_by") or []:
            bi = _ident(b)
            if bi and not _done(b) and not _done(state.get(bi)):
                bl.append(bi)
        out[i] = bl
    return out


def held_sync(held, rel, now_iso):
    """Apply exact relations: set every ticket with open blockers, clear the ones fed in with none."""
    set_, cleared = [], []
    for t, bl in rel.items():
        if bl:
            old = held.get(t) or {}
            held[t] = {"blocked_by": sorted(set(bl), key=seq), "since": old.get("since") or now_iso, "source": "plane"}
            set_.append(t)
        elif t in held:
            held.pop(t)
            cleared.append(t)
    return set_, cleared


def held_cmd(fleetctl, args):
    """fleet held set T --blocked-by A,B | clear T [T ...] | list | sync --relations FILE|- [T]"""
    cwd = args.cwd or os.getcwd()
    project = fleetctl.load_registry(cwd).get("_project") or "default"
    path, _ = held_paths(fleetctl.STATE_HOME, project)
    held = load_held(path)
    if args.action == "sync":
        if not getattr(args, "relations", None):
            raise SystemExit("fleet held sync: --relations FILE|- is required (the JSON of `workitem tree` or `workitem_relation list`)")
        raw = sys.stdin.read() if args.relations == "-" else open(args.relations).read()
        rel = relations_from(raw, args.tickets[0] if args.tickets else None)
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        set_, cleared = held_sync(held, rel, now)
        save_held(path, held)
        print(f"held: {len(rel)} ticket(s) read from Plane relations, {len(set_)} blocked (exact)"
              + (f": {', '.join(sorted(set_, key=seq))}" if set_ else "")
              + (f" · cleared {', '.join(sorted(cleared, key=seq))}" if cleared else ""))
        return 0
    if args.action == "set":
        blockers = [b.strip() for b in (args.blocked_by or "").split(",") if b.strip()]
        if len(args.tickets) != 1 or not blockers:
            raise SystemExit("fleet held set: one ticket and --blocked-by A[,B] are required")
        t = args.tickets[0]
        old = held.get(t) or {}
        held[t] = {"blocked_by": blockers, "since": old.get("since") or
                   datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        save_held(path, held)
        print(f"held: {t} blocked by {', '.join(blockers)}")
    elif args.action == "clear":
        gone = [t for t in args.tickets if held.pop(t, None) is not None]
        save_held(path, held)
        print("held: cleared " + (", ".join(gone) or "nothing"))
    else:
        if args.json:
            print(json.dumps(held, indent=2, sort_keys=True))
        else:
            for t in sorted(held, key=seq):
                print(f"{t} blocked by {', '.join(held[t].get('blocked_by') or [])} since {held[t].get('since')}")
            if not held:
                print("held: nothing recorded")
    return 0
# ---------------------------------------------------------------- rounds, queue, questions, dirty slots
def read_jsonl(path):
    out = []
    try:
        with open(path, errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    out.append(r)
    except OSError:
        pass
    return out


def queue_open(state_home, project):
    """Spawns parked by `fleet queue add` and not popped yet, oldest first."""
    rows = [r for r in read_jsonl(os.path.join(state_home, f"queue-{project}.jsonl")) if not r.get("popped")]
    return sorted(rows, key=lambda r: str(r.get("ts") or ""))


def questions_open(state_home, project):
    """Owner questions from `fleet questions add` not closed yet, oldest first."""
    rows = [r for r in read_jsonl(os.path.join(state_home, f"questions-{project}.jsonl")) if not r.get("closed")]
    return sorted(rows, key=lambda r: str(r.get("ts") or ""))


def _failed_rounds(rows, ticket):
    """Distinct verify_fail rows for a ticket. The same row written twice (same agent_id, or the
    same role and executor within 10 minutes) is one round. Used when fleetctl has no
    failed_rounds of its own."""
    seen, last, n = set(), {}, 0
    for r in sorted((r for r in rows if r.get("ticket") == ticket and r.get("outcome") == "verify_fail"),
                    key=lambda r: str(r.get("ts") or "")):
        t = epoch(r.get("ts")) or 0
        if r.get("agent_id"):
            if r["agent_id"] in seen:
                continue
            seen.add(r["agent_id"])
        key = (r.get("role"), r.get("executor"))
        if key in last and t - last[key] <= 600:
            last[key] = t
            continue
        last[key] = t
        n += 1
    return n


def rounds_of(fleetctl, rows, ticket):
    f = getattr(fleetctl, "failed_rounds", None)
    if f:
        try:
            r = f(rows, ticket)
            if isinstance(r, bool):
                pass
            elif isinstance(r, int):
                return r
            elif isinstance(r, dict) and isinstance(r.get("count", r.get("rounds")), int):
                return r.get("count", r.get("rounds"))
            elif isinstance(r, (list, tuple)):
                return len(r)
        except Exception:
            pass
    return _failed_rounds(rows, ticket)


UNLOGGED_MIN_S = 4 * 3600      # past fleetres.OPEN_SPAWN_S a spawn row stops counting as running
UNLOGGED_MAX_S = 48 * 3600


def unlogged_spawns(rows, now=None):
    """Spawn rows 4 to 48 hours old with no result row for the same agent (or ticket and role):
    sessions that ended with nothing logged. The review cannot judge their tickets, and the
    machine gate counted them as running for four hours. (2026-12-01, one project: 11 of 25
    tickets in a run had no result row.)"""
    now = now or time.time()
    res = [r for r in rows if r.get("outcome") and r.get("outcome") != "spawn"]
    out = []
    for r in rows:
        if r.get("outcome") != "spawn" or r.get("role") not in ("engineer", "tester"):
            continue
        t = epoch(r.get("ts"))
        if t is None or not (UNLOGGED_MIN_S <= now - t <= UNLOGGED_MAX_S):
            continue
        if r.get("agent_id"):
            done = any(x.get("agent_id") == r["agent_id"] and (epoch(x.get("ts")) or 0) >= t for x in res)
        else:
            done = any(x.get("ticket") == r.get("ticket") and x.get("role") == r.get("role") and (epoch(x.get("ts")) or 0) >= t
                       for x in res)
        if not done:
            out.append({"ticket": r.get("ticket"), "role": r.get("role"), "agent_id": r.get("agent_id"), "ts": r.get("ts")})
    return out


def rounds_cap(cfg):
    v = (cfg.get("fleet") or {}).get("test_rounds_max", 2)
    return v if isinstance(v, int) and not isinstance(v, bool) else 2


# ---------------------------------------------------------------- render
def collect(fleetctl, cwd):
    reg = fleetctl.load_registry(cwd)
    cfg = fleetctl.project_config(cwd)
    common = fleetctl.git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    repo = os.path.dirname(common.rstrip("/")) if common else (fleetctl.git(cwd, "rev-parse", "--show-toplevel") or cwd)
    ident = (cfg.get("plane") or {}).get("identifier")
    ident_re = re.compile(r"\b(" + (re.escape(ident) if ident else r"[A-Z][A-Z0-9]{1,9}") + r"-\d+)\b")
    trunk = (cfg.get("git") or {}).get("trunk") or "main"
    prs, pr_err = prs_view(repo, cfg, ident_re)
    runs, run_err = trunk_ci(repo, trunk)
    running, ended = lanes_view(fleetctl.STATE_HOME, repo)
    trees, orphan = worktrees_view(repo, {p["branch"] for p in prs or []})
    import fleetres
    fcfg, fpaths, wdirs = fleetres.context(cwd)
    sample = fleetres.attach_tool_caches(fleetres.probe(fpaths, top_n=8), fcfg)
    gate = fleetres.judge(sample, fcfg, wdirs)
    machine = {"summary": fleetres.summary_line(sample, gate), **gate}
    slots = slots_view(cfg, repo)
    held_path, seen_path = held_paths(fleetctl.STATE_HOME, reg.get("_project") or "default")
    held = load_held(held_path)
    if held and prs is not None:
        kept = prune_held(held, prs)
        if kept != held:
            try:
                save_held(held_path, kept)
            except OSError:
                pass
        held = kept
    free = free_slot_count(slots)
    one_level = bool(((cfg.get("fleet") or {}).get("trials") or {}).get("small_groups"))
    held_items = held_work(held, prs, free, gate, running, trunk, one_level) if prs is not None else []
    record_seen(seen_path, held_items, free)
    rows = []
    try:
        rows = [r for r in fleetctl.load_rows(reg) if not reg.get("_project") or r.get("project") in (None, reg.get("_project"))]
    except Exception:
        pass
    cap = rounds_cap(cfg)
    for p in prs or []:
        p["rounds"] = {t: rounds_of(fleetctl, rows, t) for t in p["tickets"]}
    try:
        import fleettemplate
        dirty = fleettemplate.dirty_slots(cwd)
    except Exception as e:
        dirty = [("?", [f"slot check failed: {e}"])]
    project = reg.get("_project")
    try:
        import fleetstart
        start_size = fleetstart.status_line(fleetctl, cwd)
    except Exception as e:
        start_size = f"start size: not measured ({e})"
    try:
        jrows = [r for r in read_jsonl(os.path.join(fleetctl.STATE_HOME, f"joint-{project}.jsonl"))]
        idle = idle_after_lane(fleetctl.STATE_HOME, repo, jrows, prs)
    except Exception as e:
        idle = [f"idle check failed: {e}"]
    try:
        import fleetstale
        stale = fleetstale.status_line(repo, ident, cfg)
    except Exception as e:
        stale = f"stale check failed: {e}"
    return {"start_size": start_size, "stale": stale, "idle": idle, "held_work": held_items, "held_recorded": len(held),
            "machine": machine, "rounds_cap": cap, "dirty_slots": dirty,
            "size_allowed": sorted(size_allowed(fleetctl, project)),
            "stacks": stack_chains(prs, trunk), "one_level": one_level, "pm_context": pm_context_line(cfg), "unlogged": unlogged_spawns(rows), "timer": timer_line(fleetctl.STATE_HOME, project),
            "queue": queue_open(fleetctl.STATE_HOME, project), "questions": questions_open(fleetctl.STATE_HOME, project),
            "project": reg.get("_project"), "repo": repo, "trunk": trunk, "budget": fleetctl.budget_line(reg),
            "slots": slots, "lanes_running": running, "lanes_ended": ended,
            "prs": prs, "prs_error": pr_err, "trunk_runs": runs, "trunk_error": run_err,
            "worktrees": len(trees), "orphan_worktrees": [t.get("path", "")[len(repo):].lstrip("/") for t in orphan]}


def render(s):
    t = datetime.datetime.now().strftime("%H:%M")
    m = s["machine"]
    L = [f"Fleet status · {s['project']} · {t}"]
    now = time.time()
    qs = s.get("questions") or []
    # every status to the owner starts with the decisions waiting on them
    L.append(f"owner questions open ({len(qs)}): " + ("none" if not qs else ""))
    for q in qs[:8]:
        L.append(f"  {q.get('id', '?')} {q.get('ticket') or '-'}" + (f" PR #{q['pr']}" if q.get("pr") else "")
                 + f" · {ago(epoch(q.get('ts')), now)} · {str(q.get('text') or '')[:90]}")
    if s.get("pm_context"):
        L.append(s["pm_context"])
    L.append(f"machine: {m['summary']}")
    L += [f"  {r}" for r in m["reasons"] if not r.startswith("tight")]
    L += [f"  hog pid {h['pid']} {h['name']} {h['mem_gb']} GB: {h.get('what', '?')}, fix: {h.get('fix', 'find its owner')}"
          for h in m["hogs"] if not h["fleet"] and h.get("safe")]
    L += [f"  warning: {w}" for w in m["warnings"]]
    if s.get("timer"):
        L.append(s["timer"])
    L += [f"budget: {s['budget']}"]
    if s.get("start_size"):
        L.append(s["start_size"] + " (24h)")
    L += ["slots: " + (" · ".join(s["slots"]) or "none configured")]
    L += held_lines(s.get("held_work"), free_slot_count(s["slots"]))
    for slot, left in s.get("dirty_slots") or []:
        L.append(f"  slot {slot} DIRTY (ports free): {', '.join(left)} · `fleet slot verify-clean {slot}`")
    if s.get("stale"):
        L.append(s["stale"])
    qu = s.get("queue") or []
    if qu:
        L.append(f"queued spawns ({len(qu)}): " + " | ".join(
            f"{x.get('id', '?')} {x.get('ticket')} {x.get('role') or ''} slot {x.get('slot') or '?'} · {ago(epoch(x.get('ts')), now)}"
            for x in qu[:6]) + " · `fleet queue next` when the gate opens")
    ul = s.get("unlogged") or []
    if ul:
        L.append(f"sessions with no result row ({len(ul)}): " + " | ".join(
            f"{u['ticket']} {u['role']} {u.get('agent_id') or '-'} · {ago(epoch(u['ts']), now)}" for u in ul[:6])
                 + " · log each with `fleet log add ... --outcome <result>`, or `--outcome blocked --reason` if it died")
    if s.get("idle"):
        L.append(f"IDLE after lane end ({len(s['idle'])}): " + " | ".join(s["idle"][:8])
                 + " · spawn the next step or log why it waits (`fleet log add ... --outcome decision`)")
    L.append(f"lanes running ({len(s['lanes_running'])}): " + (" | ".join(s["lanes_running"]) or "none"))
    if s["lanes_ended"]:
        L.append("lanes ended (6h): " + " | ".join(s["lanes_ended"]))
    if s["prs_error"]:
        L.append(f"open PRs: gh failed: {s['prs_error']}")
    else:
        prs = s["prs"]
        ready = [p for p in prs if p["required"] == "green" and "qa-approved" in p["labels"]]
        L.append(f"open PRs ({len(prs)}; approved with required checks green: {len(ready)}):")
        ns = (prs[0].get("_not_started") if prs else None) or {}
        if ns:
            L.append(f"  GITHUB DID NOT START {', '.join(sorted(ns))}: {next(iter(ns.values()))} "
                     "Not a code failure: the owner fixes billing or the spending limit. Do not rerun or override it as a test failure.")
        loud = [p for p in prs if ready_ticket_pr(p, s["trunk"])]
        if loud:
            # measured 2026-11-16, one project: ticket PRs out of draft used about 3,600 runner minutes in 18 days
            L.append(f"  WARNING {len(loud)} ticket PR(s) out of draft run the full CI on every push: "
                     + " ".join(f"gh pr ready --undo {p['number']};" for p in loud))
        for p in sorted(prs, key=lambda p: p["number"]):
            if p["draft"] and p["required"] == "missing":
                p["required"] = "on group"   # ticket PRs stay drafts; the required jobs run on the group PR
            flags = ["draft" if p["draft"] else "ready"]
            if p["mergeable"] and p["mergeable"] != "MERGEABLE":
                flags.append(p["mergeable"].lower())
            if p["base"] != s["trunk"]:
                flags.append(f"base {p['base']}")
            cap = s.get("rounds_cap", 2)
            for t, n in sorted((p.get("rounds") or {}).items()):
                if n:
                    flags.append(f"{t} {n} failed round{'s' if n != 1 else ''}"
                                 + (f" AT CAP {cap}: owner decides (fleet rounds allow)" if cap and n >= cap else ""))
            sz = size_flag(p, s.get("size_allowed") or ())
            if sz:
                flags.append(sz)
            if is_group_pr(p) and p.get("created"):
                flags.append(f"open {ago(epoch(p['created']), now)}")
            if p.get("must_run"):
                ran, tot, miss = p["must_run"]
                flags.append(f"required ran: {ran} of {tot}" + (f" ({', '.join(miss[:4])})" if miss else ""))
            L.append(f"  #{p['number']} {','.join(p['tickets']) or p['branch'][:30]:<12} required {p['required']:<9} "
                     f"{p['checks'][:60]:<62}{' '.join(flags)}" + (f"  [{', '.join(p['labels'])}]" if p["labels"] else ""))
        L += [f"  {x}" for x in stack_lines(s.get("stacks"), s.get("one_level"))]
    if s["trunk_error"]:
        L.append(f"trunk {s['trunk']}: gh failed: {s['trunk_error']}")
    elif s["trunk_runs"]:
        L.append(f"trunk {s['trunk']}: " + " · ".join(
            f"{r['name']} {(r.get('conclusion') or r.get('status') or '?').lower()} {ago(epoch(r.get('createdAt')))} ago"
            for r in s["trunk_runs"][:4]))
    L.append(f"worktrees: {s['worktrees']}" + (f", {len(s['orphan_worktrees'])} with no open PR: "
                                                 + ", ".join(s["orphan_worktrees"][:6]) if s["orphan_worktrees"] else ""))
    return "\n".join(L)


def run(fleetctl, args):
    s = collect(fleetctl, args.cwd or os.getcwd())
    print(json.dumps(s, indent=2) if args.json else render(s))
    return 0


# ---------------------------------------------------------------- selftest
def ready_ticket_pr(p, trunk):
    """A ticket PR out of draft runs the full CI on every push. Only group and release PRs should."""
    return (not p.get("draft") and bool(p.get("tickets")) and not is_group_pr(p)
            and p.get("base") == trunk)


def held_selftest(check):
    tree = json.dumps({"result": {"root": {"identifier": "P-1", "state_group": "started"}, "results": [
        {"identifier": "P-2", "state_name": "Todo", "state_group": "unstarted", "blocked_by": ["P-3"]},
        {"identifier": "P-3", "state_name": "In Progress", "state_group": "started", "blocked_by": []},
        {"identifier": "P-4", "state_name": "Todo", "state_group": "unstarted", "blocked_by": ["P-5", {"identifier": "P-6", "state_group": "completed"}]},
        {"identifier": "P-5", "state_name": "Done", "state_group": "completed", "blocked_by": ["P-3"]},
        {"identifier": "P-7", "state_name": "Todo", "state_group": "unstarted", "blocked_by": ["P-9"]}]}})
    rel = relations_from(tree)
    check("held: tree relations, done blockers and done tickets dropped",
          {k: v for k, v in rel.items() if v}, {"P-2": ["P-3"], "P-7": ["P-9"]})
    held = {"P-4": {"blocked_by": ["P-5"], "since": "x"}, "P-8": {"blocked_by": ["P-1"], "since": "y"}}
    set_, cleared = held_sync(held, rel, "now")
    check("held sync: sets the blocked, clears the ones fed in with none, keeps the rest",
          (sorted(set_), cleared, sorted(held)), (["P-2", "P-7"], ["P-4"], ["P-2", "P-7", "P-8"]))
    check("held: a plain map", relations_from(json.dumps({"P-1": ["P-2"], "P-3": []})), {"P-1": ["P-2"], "P-3": []})
    one = json.dumps({"blocked_by": [{"identifier": "P-2", "state_name": "Todo"}], "blocking": ["P-9"]})
    check("held: a relation list for one ticket", relations_from(one, "P-1"), {"P-1": ["P-2"]})


def selftest(check):
    held_selftest(check)
    tp = {"draft": False, "tickets": ["P-1"], "branch": "feat/P-1-x", "base": "develop"}
    check("status: a ticket PR out of draft is flagged", ready_ticket_pr(tp, "develop"), True)
    check("status: a group PR is not", ready_ticket_pr({**tp, "branch": "release/group-1"}, "develop"), False)
    check("status: a draft is not", ready_ticket_pr({**tp, "draft": True}, "develop"), False)
    roll = [{"__typename": "CheckRun", "name": "unit", "status": "COMPLETED", "conclusion": "FAILURE", "startedAt": "2026-10-25T08:00:00Z"},
            {"__typename": "CheckRun", "name": "unit", "status": "COMPLETED", "conclusion": "SUCCESS", "startedAt": "2026-10-25T09:00:00Z"},
            {"__typename": "CheckRun", "name": "e2e", "status": "IN_PROGRESS", "conclusion": "", "startedAt": "2026-10-25T09:00:00Z"},
            {"__typename": "CheckRun", "name": "lint", "status": "COMPLETED", "conclusion": "SKIPPED"},
            {"__typename": "StatusContext", "context": "deploy", "state": "FAILURE"}]
    text, req = summarize_checks(roll, ["unit", "e2e"])
    check("status: a re-run's latest result wins", text.startswith("1 pass 1 running 1 fail 1 skipped"), True)
    check("status: required still running", req, "running")
    check("status: a required job that never ran", summarize_checks(roll, ["unit", "build"])[1], "missing")
    dup = [{"__typename": "CheckRun", "name": "e2e", "status": "IN_PROGRESS", "conclusion": "", "startedAt": "2026-10-25T09:00:00Z"},
           {"__typename": "CheckRun", "name": "e2e", "status": "COMPLETED", "conclusion": "SKIPPED", "startedAt": "2026-10-25T09:05:00Z"}]
    check("status: a skipped duplicate does not hide a running check", summarize_checks(dup, ["e2e"])[1], "running")
    check("status: required all green", summarize_checks(roll[:2], ["unit"])[1], "green")

    # idle after a lane ended (2026-12-05: a green spec amend sat 30 minutes)
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "lanes"))
        def lane(name, **kw):
            with open(os.path.join(d, "lanes", name + ".json"), "w") as f:
                json.dump({"cwd": "/r", **kw}, f)
        n0 = epoch("2026-12-05T12:00:00Z")
        lane("a", ticket="P-1", role="tester", status="completed", startedAt="2026-12-05T11:00:00Z", finishedAt="2026-12-05T11:18:00Z")
        lane("b", ticket="P-2", role="tester", status="completed", startedAt="2026-12-05T11:00:00Z", finishedAt="2026-12-05T11:18:00Z")
        lane("c", ticket="P-2", role="reviewer", status="running", startedAt="2026-12-05T11:50:00Z")
        lane("d", ticket="P-3", role="tester", status="completed", startedAt="2026-12-05T11:00:00Z", finishedAt="2026-12-05T11:10:00Z")
        lane("e", ticket="P-4", role="engineer", status="completed", startedAt="2026-12-05T11:00:00Z", finishedAt="2026-12-05T11:10:00Z")
        lane("f", ticket="P-5", role="tester", status="completed", startedAt="2026-12-05T11:00:00Z", finishedAt="2026-12-05T11:55:00Z")
        idle = idle_after_lane(d, "/r", [{"ticket": "P-3", "result": "PASS"}],
                               [{"tickets": ["P-4"], "labels": ["qa-approved"], "branch": "feat/P-4-x"}], now=n0)
        check("status: a ticket idle 42m after its lane is flagged", [x.split()[0] for x in idle], ["P-1"])
    check("status: a later running lane clears it", "P-2" not in " ".join(idle), True)
    check("status: joint PASS and qa-approved PRs are not idle", any(t in " ".join(idle) for t in ("P-3", "P-4")), False)
    check("status: under 15 minutes is not idle yet", "P-5" not in " ".join(idle), True)

    # held work
    ok_gate, tight_full = {"code": 0, "room_heavy": 2}, {"code": 1, "room_heavy": 0}
    held = {"P-12": {"blocked_by": ["P-11"], "since": "2026-11-19T08:00:00Z"}, "P-20": {"blocked_by": ["P-18", "P-19"]}}
    prs = [{"number": 211, "tickets": ["P-11"], "branch": "feat/P-11-a", "labels": ["qa-approved"]},
           {"number": 215, "tickets": ["P-11", "P-18"], "branch": "release/group-1", "labels": []}]
    h = held_work(held, prs, 1, ok_gate)
    check("held: a blocker in an open PR, a free slot and room give a line", [x["ticket"] for x in h], ["P-12"])
    check("held: it names the blocker PR, the group and the branch to stack on",
          (h[0]["blockers"][0]["pr"], h[0]["blockers"][0]["group"], h[0]["stack_on"]), (211, 215, "feat/P-11-a"))
    check("held: a blocker with no pushed branch gives no line", "P-20" in [x["ticket"] for x in h], False)
    check("held: no free slot gives no line", held_work(held, prs, 0, ok_gate), [])
    check("held: tight with no room gives no line", held_work(held, prs, 1, tight_full), [])
    check("held: tight with room gives a line", len(held_work(held, prs, 1, {"code": 1, "room_heavy": 1})), 1)
    check("held: closed gives no line", held_work(held, prs, 1, {"code": 2, "room_heavy": 3}), [])
    check("held: critical gives no line", held_work(held, prs, 1, {"code": 3, "room_heavy": 0}), [])
    both = prs + [{"number": 219, "tickets": ["P-19"], "branch": "feat/P-19-c", "labels": []}]
    h2 = {x["ticket"]: x for x in held_work(held, both, 2, ok_gate)}
    check("held: a blocker only in a group PR stacks on the group branch", h2["P-20"]["stack_on"], "release/group-1")
    check("held: a second blocker branch is merged in", h2["P-20"]["merge_in"], ["feat/P-19-c"])
    check("held: a ticket with a running lane is not held", held_work(held, prs, 1, ok_gate, ["codex:x engineer P-12 · 3m"]), [])
    check("held: P-1 in a lane does not hide P-12", len(held_work(held, prs, 1, ok_gate, ["codex:x engineer P-1 · 3m"])), 1)
    started = prs + [{"number": 230, "tickets": ["P-12"], "branch": "feat/P-12-b", "labels": []}]
    check("held: a ticket with its own PR is pruned", sorted(prune_held(held, started)), ["P-20"])
    check("held: free slots ignore the shared row", free_slot_count(["A free", "B busy (api · x)", "shared up (owner's, never assigned)"]), 1)
    lines = held_lines(h, 1)
    check("held: the line names ticket, PR and branch", ("P-12 held by P-11 #211 approved in group #215" in lines[1],
                                                          "stack on feat/P-11-a" in lines[1]), (True, True))
    check("held: nothing held prints nothing", held_lines([], 2), [])
    import tempfile
    d = tempfile.mkdtemp(prefix="fleetstatus-selftest-")
    hp, sp = held_paths(d, "st")
    save_held(hp, held)
    check("held: the record round trips", load_held(hp), held)
    record_seen(sp, h, 1, now=1_000_000)
    check("held: a sighting is logged", json.loads(open(sp).readline())["ticket"], "P-12")
    check("status: required ran on a group PR", required_ran(roll + dup[1:], ["unit", "e2e", "build"]),
          (1, 3, ["e2e running", "build missing"]))
    sk = [{"__typename": "CheckRun", "name": "e2e", "status": "COMPLETED", "conclusion": "SKIPPED"}]
    check("status: a skipped required job did not run", required_ran(sk, ["e2e"]), (0, 1, ["e2e skipped"]))
    check("status: a group branch is a group PR", (is_group_pr({"branch": "release/group-1"}), is_group_pr({"branch": "feat/P-1"})), (True, False))
    vf = lambda ts, **k: {"ticket": "P-1", "role": "tester", "executor": "claude", "outcome": "verify_fail", "ts": ts, **k}
    rows = [vf("2026-11-01T10:00:00Z", agent_id="t1"), vf("2026-11-01T10:02:00Z", agent_id="t1"),
            vf("2026-11-01T10:03:00Z"), vf("2026-11-01T12:00:00Z", agent_id="t2"),
            {"ticket": "P-1", "role": "tester", "outcome": "spawn", "ts": "2026-11-01T11:00:00Z"},
            vf("2026-11-01T13:00:00Z", ticket="P-2")]
    check("status: failed rounds, a repeat counted once", _failed_rounds(rows, "P-1"), 2)
    check("status: rounds cap default and config", (rounds_cap({}), rounds_cap({"fleet": {"test_rounds_max": 0}})), (2, 0))
    with open(os.path.join(d, "queue-st.jsonl"), "w") as f:
        f.write(json.dumps({"id": "q2", "ts": "2026-11-01T11:00:00Z", "ticket": "P-2"}) + "\n")
        f.write(json.dumps({"id": "q1", "ts": "2026-11-01T10:00:00Z", "ticket": "P-1", "popped": "2026-11-01T10:30:00Z"}) + "\n")
        f.write("not json\n")
    with open(os.path.join(d, "questions-st.jsonl"), "w") as f:
        f.write(json.dumps({"id": "k1", "ts": "2026-11-01T10:00:00Z", "ticket": "P-1", "pr": 7, "text": "split?", "closed": False}) + "\n")
        f.write(json.dumps({"id": "k2", "ts": "2026-11-01T09:00:00Z", "ticket": "P-3", "closed": "2026-11-01T09:30:00Z"}) + "\n")
    check("status: queued spawns not popped", [x["id"] for x in queue_open(d, "st")], ["q2"])
    check("status: open owner questions", [x["id"] for x in questions_open(d, "st")], ["k1"])
    check("status: no files, nothing open", (queue_open(d, "none"), questions_open(d, "none")), ([], []))
    import shutil
    shutil.rmtree(d, ignore_errors=True)
    ch = [{"number": 1, "tickets": ["P-1"], "branch": "feat/P-1", "base": "develop"},
          {"number": 2, "tickets": ["P-2"], "branch": "feat/P-2", "base": "feat/P-1"},
          {"number": 3, "tickets": ["P-3"], "branch": "feat/P-3", "base": "feat/P-2"},
          {"number": 4, "tickets": ["P-4"], "branch": "feat/P-4", "base": "kernel/group-2026-11-30-9"},
          {"number": 5, "tickets": [], "branch": "kernel/group-2026-11-30-9", "base": "develop"},
          {"number": 6, "tickets": ["P-6"], "branch": "feat/P-6", "base": "feat/P-1"}]
    check("stacks: chains from the bottom, deepest first", stack_chains(ch, "develop"), [[1, 2, 3], [1, 6]])
    check("stacks: a PR on a group branch is not stacked", any(4 in c for c in stack_chains(ch, "develop")), False)
    check("stacks: the line names the deepest chain and the warning",
          stack_lines(stack_chains(ch, "develop"), False)[0],
          "stacks: 3 PR(s) stacked on a ticket branch, deepest chain 2: #1 → #2 → #3 · 1 chain(s) past one level: "
          "a red or late parent holds every PR above it")
    check("stacks: nothing stacked prints nothing", stack_lines(stack_chains(ch[:1], "develop"), False), [])
    check("status: a kernel group branch is a group PR", is_group_pr({"branch": "kernel/group-2026-11-30-9"}), True)
    hd = {"P-9": {"blocked_by": ["P-2"]}, "P-8": {"blocked_by": ["P-1"]}}
    check("held: one level offers a stack on a trunk-based blocker only",
          sorted(x["ticket"] for x in held_work(hd, ch, 1, ok_gate, (), "develop", one_level=True)), ["P-8"])
    check("held: without the trial both are offered",
          sorted(x["ticket"] for x in held_work(hd, ch, 1, ok_gate, (), "develop")), ["P-8", "P-9"])
    ns_run = {"__typename": "CheckRun", "name": "title", "status": "COMPLETED", "conclusion": "FAILURE",
              "startedAt": "2026-11-30T17:01:37Z", "completedAt": "2026-11-30T17:01:39Z",
              "detailsUrl": "https://github.com/o/r/actions/runs/1/job/42"}
    real = {**ns_run, "name": "unit", "completedAt": "2026-11-30T17:09:39Z", "detailsUrl": ".../job/43"}
    raw = [{"statusCheckRollup": [dict(ns_run), dict(real)]}]
    asked = []
    names = not_started_names(raw, None, annotations=lambda j: (asked.append(j),
                               "The job was not started because recent account payments have failed")[1])
    check("not started: a short failure with GitHub's billing message", (sorted(names), asked), (["title"], ["42"]))
    mark_not_started(raw, names)
    check("not started: it is not counted as a failure", summarize_checks(raw[0]["statusCheckRollup"], ["title"]),
          ("1 fail 1 not started (unit)", "missing"))
    check("not started: a real short failure stays a failure",
          not_started_names([{"statusCheckRollup": [dict(ns_run)]}], None, annotations=lambda j: "Process completed with exit code 1."), {})
    nowt = epoch("2026-12-01T12:00:00Z")
    sp = lambda ts, **k: {"outcome": "spawn", "role": "engineer", "ticket": "P-1", "ts": ts, **k}
    ur = [sp("2026-12-01T06:00:00Z", agent_id="a1"), sp("2026-12-01T05:00:00Z", agent_id="a2"),
          {"outcome": "pr_opened", "agent_id": "a2", "ts": "2026-12-01T07:00:00Z"},
          sp("2026-12-01T11:00:00Z", agent_id="a3"), sp("2026-11-28T00:00:00Z", agent_id="a4"),
          sp("2026-12-01T06:00:00Z", role="pm", agent_id="a5")]
    check("unlogged: an old spawn with no result row", [u["agent_id"] for u in unlogged_spawns(ur, nowt)], ["a1"])
    import fleetsize
    scfg = fleetsize.size_cfg({})
    big = pr_size([{"path": f"src/f{i}.ts", "additions": 120, "deletions": 0} for i in range(18)]
                  + [{"path": "src/f.spec.ts", "additions": 3000, "deletions": 0}], scfg)
    check("status: an over-size ticket PR is flagged", size_flag({"tickets": ["P-1"], "size": big}),
          "OVER SIZE 2,160 code lines > 2,000: split via the planner, or `fleet size allow`")
    check("status: an owner allowance shows", size_flag({"tickets": ["P-1"], "size": big}, {"P-1"}),
          "OVER SIZE 2,160 code lines > 2,000 (owner allowed)")
    small = pr_size([{"path": "src/a.ts", "additions": 40, "deletions": 2}], scfg)
    check("status: an under-size PR has no flag", size_flag({"tickets": ["P-2"], "size": small}), None)
    cut = pr_size([{"path": f"src/f{i}.ts", "additions": 1, "deletions": 0} for i in range(100)], scfg)
    check("status: 100 listed files is a floor", size_flag({"tickets": ["P-3"], "size": cut}).startswith("OVER SIZE 100 code files > 20 (at least"), True)
