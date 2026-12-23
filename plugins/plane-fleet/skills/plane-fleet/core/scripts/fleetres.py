#!/usr/bin/env python3
"""fleetres — the machine's resource gate, on macOS, Linux and Windows.

2026-10-29, a 12-core, 32 GB Mac running only a terminal, Docker and four fleet sessions:
load 72, 24.7 of 25.6 GB swap used, 900 MB of swap left. The biggest process was not a
fleet session. watchman, the file watcher Jest uses, held 11 GB: its watch on the repo root
covered every worktree's node_modules, and the lanes changed files so fast that FSEvents
dropped events and watchman re-crawled the whole tree 5,863 times. The old gate read one
macOS number, let the PM decide, and never named the process that was eating the machine.

So this module measures the machine the same way on every OS, judges it against limits
scaled to that machine (cores, RAM, disk), names the biggest processes and what is safe to
do about each, and is enforced in code: `run-lane` defers a lane and the usage-pacer hook
holds a heavy Claude spawn while the gate is closed.

  fleet resources [--cwd DIR] [--json] [--top N]
  fleet resources --wait [--max-wait SEC]    block until the gate opens (lanes run this
                                             before Jest, Playwright or a server)
  fleet resources --hogs [--json]            the top CPU and memory users that are not fleet
                                             work, and orphaned processes (parent 1) older than
                                             orphan_hours, with the kill command (fleetproc.py)

A refused gate (`--gate` that holds, `--wait` still closed, a plain run past ok) also names the
biggest users outside the fleet and any orphan, so "closed" always says why (2026-12-03: four
42-hour ffmpeg orphans held load 28 on 12 cores and the gate only said "closed").

Levels and exit codes: 0 ok · 1 tight (spawn light work only) · 2 closed (spawn nothing)
· 3 critical (spawn nothing, and free memory now: see `fixes`).

Limits come from fleet.resources in the merged project config; every key is optional:
  {"mem_avail_pct": [25, 15, 8],        tight, closed, critical: memory the OS can hand out
   "swap_of_ram_pct": [25, 40, 60],     swap in use, as a share of RAM (macOS grows swap
                                        files on demand, so "% of swap" reads high when
                                        healthy; swap against RAM does not). On macOS,
                                        where the kernel reports its memory pressure, this
                                        only ever reads tight: the pressure level (warn
                                        closes, critical is critical) and the swap-out rate
                                        decide, and "swap nearly full" is not checked
   "swapout_mb_s": [5, 25, 100],        macOS: MB/s swapped out since the last probe
   "commit_pct": [80, 88, 95],          Windows: committed memory against the commit limit
   "load_per_core": [1.5, 2.0, 4.0],    1-minute load per core (Linux, macOS)
   "cpu_busy_pct": [85, 92, 98],        Windows: CPU busy over one second
   "disk_free_gb": [15, 6, 2],          free space where the repo and temp dirs live
   "per_heavy_gb": 3,                   one engineer or tester running a server, Jest or
                                        Playwright (measured 2.5 to 5 GB on 2026-10-29)
   "reserve_gb": null,                  kept back for the owner; default max(4, 15% of RAM)
   "max_heavy": 4,                      never more heavy sessions than this
   "cores_per_heavy": 3,                CPU cap: at most cores / this heavy sessions
   "hog_gb": null}                      a process this big is named; default max(1.5, 5% RAM)

Tool caches (optional): fleet.tool_caches names where Jest and temp files land and how big the
Jest cache may grow before the gate names it (a Jest cache once reached 26 GB on a Mac whose
repo lived on an external disk):
  {"tmpdir": "$HOME/fleet-tmp",         TMPDIR for lanes; default the OS temp dir
   "jest_cache_globs": [],              default ["<tmpdir>/jest_*"]
   "jest_cache_max_gb": 5}              over this, `fleet status` and `fleet resources` name it

"room for N heavy" also counts the heavy sessions already running per the outcomes log: a
`spawn` row for an engineer or tester with no result row after it, in the last 4 hours. A
session that just started has not taken its memory yet, so memory alone overcounts the room
(2026-11, one project: five spawns in one run were refused by the gate and retried by hand).
No spawn rows in the log = memory alone decides, as before.

Standard library only. Python 3.9.
"""
import glob, json, os, platform, re, shutil, subprocess, sys, tempfile, time

LEVELS = ["ok", "tight", "closed", "critical"]
DEFAULTS = {"mem_avail_pct": [25, 15, 8], "swap_of_ram_pct": [25, 40, 60], "commit_pct": [80, 88, 95],
            "load_per_core": [1.5, 2.0, 4.0], "cpu_busy_pct": [85, 92, 98], "disk_free_gb": [15, 6, 2],
            "per_heavy_gb": 3, "reserve_gb": None, "max_heavy": 4, "cores_per_heavy": 3, "hog_gb": None,
            "swapout_mb_s": [5, 25, 100]}
GB = 1024 ** 3

# What a big process usually is, and what is safe to do about it. "safe" fixes free memory
# without losing anyone's work; the PM may run them. The rest are the owner's call.
KNOWN = [
    (r"\bwatchman\b", "file watcher (Jest, Metro, Buck). A watch rooted at the repo covers every worktree "
     "inside it, with its node_modules", "watchman shutdown-server", True,
     "turn watchman off for Jest (watchman: false) or keep worktrees outside the repo; never ignore_dirs the worktrees"),
    (r"nx/src/daemon|nx[/\\]bin[/\\]daemon", "Nx daemon", "nx daemon --stop (or kill it)", True,
     "run fleet sessions with NX_DAEMON=false"),
    (r"chrome-headless-shell|headless_shell|--headless", "headless browser (Playwright, Puppeteer)",
     "kill it if no live session owns it (fleet-sweep finds the owner)", True, "close the browser in a finally"),
    (r"jest-worker|jest\.js|vitest", "test workers", "they end with their run; a leftover can be killed", True,
     "Jest --maxWorkers=2"),
    (r"tsserver|typescript/lib/tsserver|eslint_d|vscode-eslint", "editor language server",
     "restart it from the editor", False, None),
    (r"com\.apple\.Virtualization|vmmem|VmmemWSL|qemu-system|com\.docker|Docker Desktop|colima|OrbStack",
     "container or VM", "lower its memory limit in Docker or VM settings", False, None),
    (r"WebKit\.WebContent|Google Chrome Helper|chrome\.exe|firefox|msedge|Safari", "browser tabs",
     "close tabs the owner does not need", False, None),
    (r"\bfseventsd\b", "macOS file-event service (busy means something churns files under a watched tree)",
     "find the watcher (often watchman) and stop it", False, None),
    (r"\bmds(_stores|worker)?\b|SearchIndexer|tracker-miner", "search indexer crawling build output",
     "exclude the worktree and node_modules dirs from indexing", False, None),
    (r"legacyScreenSaver", "screen saver (leaks over days)", "kill it; the OS restarts it", True, None),
]


def run(args, timeout=10):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------------------------------------------------------------- probes (one per OS)
def _size(s):
    """'11G' / '4107M' / '512K' / '123,456 K' -> bytes."""
    m = re.match(r"([\d.]+)([KMGT]?)", s.replace(",", "").replace(" ", ""))
    if not m:
        return 0
    return int(float(m.group(1)) * {"": 1, "K": 1024, "M": 1024 ** 2, "G": GB, "T": 1024 ** 4}[m.group(2)])


def _state_home():
    return os.environ.get("PLANE_FLEET_HOME") or os.path.expanduser("~/.config/plane-fleet")


def _swapout_rate(vmstat, now=None, memo_path=None):
    """Bytes swapped out per second since the last probe (memoed on disk, so no probe sleeps).
    None on the first probe, or when the last one is over 15 minutes old."""
    pg = re.search(r"page size of (\d+) bytes", vmstat)
    so = re.search(r"Swapouts:\s+(\d+)", vmstat)
    if not (pg and so):
        return None
    now = time.time() if now is None else now
    out_b = int(so.group(1)) * int(pg.group(1))
    memo_path = memo_path or os.path.join(_state_home(), "swapout-sample.json")
    try:
        last = json.load(open(memo_path))
    except (OSError, ValueError):
        last = None
    try:
        os.makedirs(os.path.dirname(memo_path), exist_ok=True)
        if not last or now - last["at"] >= 30:         # the rate covers the last 5 to 30+ seconds
            json.dump({"at": now, "bytes": out_b}, open(memo_path, "w"))
    except OSError:
        pass
    if not last or not 5 <= now - last["at"] <= 900 or out_b < last["bytes"]:
        return None
    return (out_b - last["bytes"]) / (now - last["at"])


def probe_mac(top_n):
    s = {"os": "macos", "cores": os.cpu_count() or 1, "load1": os.getloadavg()[0]}
    s["ram"] = int(run(["sysctl", "-n", "hw.memsize"]) or 0)
    lvl = run(["sysctl", "-n", "kern.memorystatus_level"]).strip()
    s["mem_avail"] = int(s["ram"] * int(lvl) / 100) if lvl.isdigit() else None
    sw = run(["sysctl", "-n", "vm.swapusage"])
    m = re.search(r"total = ([\d.]+)M\s+used = ([\d.]+)M", sw)
    s["swap_total"], s["swap_used"] = (int(float(m.group(1)) * 1024 ** 2), int(float(m.group(2)) * 1024 ** 2)) if m else (0, 0)
    # macOS adds 1 GB swap files as it needs them, so "swap left" is nearly always under 1 GB
    # once any swap is in use, and old pages from apps open for days sit there at no cost.
    # The kernel's own pressure level and the swap-out rate right now say whether it hurts.
    pl = run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"]).strip()
    s["pressure"] = {"1": 0, "2": 1, "4": 2}.get(pl)        # 0 normal, 1 warn, 2 critical
    s["swapout_bps"] = _swapout_rate(run(["vm_stat"]))
    procs = []
    if top_n:
        # top's MEM is the footprint, compressed pages included; ps RSS misses what macOS compressed
        out = run(["top", "-l", "1", "-o", "mem", "-n", str(max(top_n, 15)), "-stats", "pid,mem,cpu,command"], timeout=15)
        rows = out.split("\n")
        start = next((i for i, l in enumerate(rows) if l.lstrip().startswith("PID")), len(rows))
        for l in rows[start + 1:]:
            p = l.split(None, 3)
            if len(p) == 4 and p[0].isdigit():
                procs.append({"pid": int(p[0]), "mem": _size(p[1].rstrip("+-")), "cpu": float(p[2] or 0), "name": p[3].strip()})
    s["procs"] = _with_cmdlines(procs)
    return s


def probe_linux(top_n):
    s = {"os": "linux", "cores": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1),
         "load1": os.getloadavg()[0]}
    mi = {}
    try:
        for l in open("/proc/meminfo"):
            k, v = l.split(":", 1)
            mi[k] = int(v.split()[0]) * 1024
    except OSError:
        pass
    s["ram"], s["mem_avail"] = mi.get("MemTotal", 0), mi.get("MemAvailable")
    s["swap_total"], s["swap_used"] = mi.get("SwapTotal", 0), mi.get("SwapTotal", 0) - mi.get("SwapFree", 0)
    try:   # a container or cgroup limit is the real ceiling
        lim = open("/sys/fs/cgroup/memory.max").read().strip()
        cur = int(open("/sys/fs/cgroup/memory.current").read().strip())
        if lim.isdigit() and int(lim) < s["ram"]:
            s["ram"], s["mem_avail"] = int(lim), max(0, int(lim) - cur)
    except (OSError, ValueError):
        pass
    procs = []
    if top_n:
        for l in run(["ps", "-eo", "pid=,rss=,pcpu=,args=", "--sort=-rss"]).splitlines()[:max(top_n, 15)]:
            p = l.split(None, 3)
            if len(p) == 4:
                procs.append({"pid": int(p[0]), "mem": int(p[1]) * 1024, "cpu": float(p[2]), "name": os.path.basename(p[3].split()[0]), "cmd": p[3][:300]})
    s["procs"] = procs
    return s


def probe_windows(top_n):
    import ctypes
    from ctypes import wintypes

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD)] + \
                   [(n, ctypes.c_ulonglong) for n in ("tp", "ap", "tpf", "apf", "tv", "av", "aev")]
    ms = MS(); ms.dwLength = ctypes.sizeof(MS)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
    s = {"os": "windows", "cores": os.cpu_count() or 1, "ram": ms.tp, "mem_avail": ms.ap,
         "commit_limit": ms.tpf, "commit_used": ms.tpf - ms.apf, "swap_total": 0, "swap_used": 0}

    def times():
        i, k, u = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
        f = lambda t: (t.dwHighDateTime << 32) | t.dwLowDateTime
        return f(i), f(k) + f(u)   # kernel time includes idle
    i0, t0 = times(); time.sleep(1); i1, t1 = times()
    s["cpu_busy"] = 100.0 * (1 - (i1 - i0) / max(1, t1 - t0))
    procs = []
    if top_n:
        import csv, io
        for r in csv.reader(io.StringIO(run(["tasklist", "/fo", "csv", "/nh"]))):
            if len(r) >= 5:
                procs.append({"pid": int(r[1]), "mem": _size(r[4].replace(" K", "K")), "cpu": 0.0, "name": r[0]})
        procs = sorted(procs, key=lambda p: -p["mem"])[:max(top_n, 15)]
    s["procs"] = procs
    return s


def _with_cmdlines(procs):
    """macOS top truncates names; add the full command line so a node process says whose it is."""
    if not procs:
        return procs
    out = run(["ps", "-o", "pid=,args=", "-p", ",".join(str(p["pid"]) for p in procs)])
    cmd = {int(l.split(None, 1)[0]): l.split(None, 1)[1][:300] for l in out.splitlines() if len(l.split(None, 1)) == 2}
    for p in procs:
        p["cmd"] = cmd.get(p["pid"], p["name"])
    return procs


def probe(paths=(), top_n=8):
    sysname = platform.system()
    s = (probe_mac if sysname == "Darwin" else probe_windows if sysname == "Windows" else probe_linux)(top_n)
    disks, seen = [], set()
    for p in [*paths, tempfile.gettempdir()]:
        try:
            u = shutil.disk_usage(p)
        except OSError:
            continue
        key = (u.total, u.free // GB)
        if key not in seen:
            seen.add(key); disks.append({"path": p, "free": u.free, "total": u.total})
    s["disks"] = disks
    s["watch_roots"] = watchman_roots() if any(re.search(r"\bwatchman\b", p.get("cmd", p["name"])) for p in s["procs"]) or shutil.which("watchman") else []
    return s


def watchman_roots():
    """Roots watchman holds, without starting it (a dead server stays dead)."""
    if not shutil.which("watchman"):
        return []
    try:
        r = subprocess.run(["watchman", "--no-spawn", "watch-list"], capture_output=True, text=True, timeout=5)
        return json.loads(r.stdout).get("roots", []) if r.returncode == 0 else []
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


# ---------------------------------------------------------------- tool caches
def expand_path(p):
    return os.path.expanduser(os.path.expandvars(p)) if isinstance(p, str) else p


def tool_cache_tmpdir(cfg):
    """The temp dir lanes and tools use: fleet.tool_caches.tmpdir, else the OS default."""
    t = expand_path(((cfg or {}).get("tool_caches") or {}).get("tmpdir"))
    return os.path.realpath(t) if t else tempfile.gettempdir()


def jest_cache_dirs(cfg):
    tc = (cfg or {}).get("tool_caches") or {}
    pats = [expand_path(g) for g in tc.get("jest_cache_globs") or []] or [os.path.join(tool_cache_tmpdir(cfg), "jest_*")]
    return sorted({d for g in pats for d in glob.glob(g) if os.path.isdir(d) and not os.path.islink(d)})


def _size_cache_path():
    home = os.environ.get("PLANE_FLEET_HOME") or os.path.expanduser("~/.config/plane-fleet")
    return os.path.join(home, "tool-cache-sizes.json")


REFRESH_GIVE_UP_S = 1800  # a size walk older than this is dead; another may start


def _read_memo():
    try:
        memo = json.load(open(_size_cache_path()))
        return memo if isinstance(memo, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_memo(path, entry):
    memo_path = _size_cache_path()
    memo = _read_memo()
    memo[path] = {**(memo.get(path) or {}), **entry}
    try:
        os.makedirs(os.path.dirname(memo_path), exist_ok=True)
        tmp = f"{memo_path}.{os.getpid()}.tmp"
        with open(tmp, "w") as f:
            json.dump(memo, f)
        os.replace(tmp, memo_path)
    except OSError:
        pass


def refresh_size(path):
    """The walk itself, run detached. No short timeout: a big cache is the one worth measuring."""
    r = run(["du", "-sk", path], timeout=REFRESH_GIVE_UP_S)
    try:
        _write_memo(path, {"at": time.time(), "bytes": int(r.split()[0]) * 1024, "started": 0})
    except (ValueError, IndexError):
        _write_memo(path, {"started": 0, "at": time.time()})


def _spawn_refresh(path):
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "--refresh-size", path], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def dir_bytes(path, ttl=600, spawn=_spawn_refresh, now=None):
    """The last measured size of a cache folder, or None before the first walk ends. Never waits.

    It used to run `du` here with a 20 s timeout. A cache too big to walk in 20 s was never
    memoized, so every gate check and every `fleet status` paid the 20 s again, and the oversized
    cache was the one case never reported."""
    now = time.time() if now is None else now
    hit = _read_memo().get(path) or {}
    if now - (hit.get("at") or 0) >= ttl and now - (hit.get("started") or 0) >= REFRESH_GIVE_UP_S:
        _write_memo(path, {"started": now})
        try:
            spawn(path)
        except OSError:
            _write_memo(path, {"started": 0})
    return hit.get("bytes")


def attach_tool_caches(s, cfg):
    """Add the Jest cache sizes to a probe sample (kept out of probe() so a plain probe stays fast)."""
    out = []
    for d in jest_cache_dirs(cfg):
        b = dir_bytes(d)
        if b is not None:
            out.append({"path": d, "bytes": b})
    s["tool_caches"] = out
    return s


# ---------------------------------------------------------------- judgement (pure, tested)
def limits(cfg):
    out = dict(DEFAULTS)
    out.update({k: v for k, v in ((cfg or {}).get("resources") or {}).items() if k in DEFAULTS and v is not None})
    return out


def _grade(value, steps, higher_is_worse=True):
    """steps = [tight, closed, critical]; returns 0..3."""
    lvl = 0
    for i, t in enumerate(steps, start=1):
        if (value >= t) if higher_is_worse else (value <= t):
            lvl = i
    return lvl


def judge(s, cfg=None, worktree_dirs=()):
    L = limits(cfg)
    ram = s.get("ram") or 1
    reasons, lvl = [], 0

    def hit(level, text):
        nonlocal lvl
        if level:
            lvl = max(lvl, level); reasons.append(f"{LEVELS[level]}: {text}")

    if s.get("mem_avail") is not None:
        pct = 100.0 * s["mem_avail"] / ram
        hit(_grade(pct, L["mem_avail_pct"], higher_is_worse=False), f"memory available {pct:.0f}% ({s['mem_avail'] / GB:.1f} of {ram / GB:.0f} GB)")
    # macOS with the kernel's pressure level: swap in use is a hint (tight at most), and the
    # pressure level and the swap-out rate decide. Stale swap from apps open for days read as
    # critical for 3 hours on 2026-10-31 while RAM was 58% free and nothing was paging out.
    mac_live = s.get("os") == "macos" and s.get("pressure") is not None
    if s.get("swap_used"):
        pct = 100.0 * s["swap_used"] / ram
        g = _grade(pct, L["swap_of_ram_pct"])
        hit(min(g, 1) if mac_live else g, f"swap in use {s['swap_used'] / GB:.1f} GB ({pct:.0f}% of RAM)")
        if not mac_live and s.get("swap_total") and s["swap_total"] - s["swap_used"] < GB and pct >= L["swap_of_ram_pct"][0]:
            hit(3, f"swap nearly full ({(s['swap_total'] - s['swap_used']) / GB:.1f} GB left)")
    if mac_live and s["pressure"]:
        hit(s["pressure"] + 1, f"macOS memory pressure {['normal', 'warn', 'critical'][s['pressure']]}")
    if s.get("swapout_bps") is not None:
        mb = s["swapout_bps"] / 1024 ** 2
        hit(_grade(mb, L["swapout_mb_s"]), f"swapping out {mb:.0f} MB/s")
    if s.get("commit_limit"):
        pct = 100.0 * s["commit_used"] / s["commit_limit"]
        hit(_grade(pct, L["commit_pct"]), f"committed memory {pct:.0f}% of the limit")
    if s.get("load1") is not None:
        per = s["load1"] / max(1, s["cores"])
        hit(_grade(per, L["load_per_core"]), f"load {s['load1']:.0f} on {s['cores']} cores ({per:.1f} per core)")
    if s.get("cpu_busy") is not None:
        hit(_grade(s["cpu_busy"], L["cpu_busy_pct"]), f"CPU {s['cpu_busy']:.0f}% busy")
    for d in s.get("disks") or []:
        hit(_grade(d["free"] / GB, L["disk_free_gb"], higher_is_worse=False), f"disk {d['free'] / GB:.0f} GB free at {d['path']}")

    reserve = L["reserve_gb"] if L["reserve_gb"] is not None else max(4, 0.15 * ram / GB)
    avail_gb = (s["mem_avail"] / GB) if s.get("mem_avail") is not None else 0
    room = int(max(0, avail_gb - reserve) // max(0.5, L["per_heavy_gb"]))
    # A heavy lane spends most of its time reading and editing; its test runs take turns through the
    # repo's heavy lock. cores_per_heavy sets the CPU cap (default 3) for a project whose lock does that.
    room = min(room, L["max_heavy"], max(1, s["cores"] // max(1, int(L.get("cores_per_heavy") or 3))))
    running = (cfg or {}).get("_running_heavy")
    if isinstance(running, int):
        room = min(room, max(0, L["max_heavy"] - running))
    if lvl >= 2:
        room = 0

    hog_b = (L["hog_gb"] if L["hog_gb"] is not None else max(1.5, 0.05 * ram / GB)) * GB
    hogs = []
    for p in s.get("procs") or []:
        text = p.get("cmd") or p["name"]
        if p["mem"] < hog_b and p.get("cpu", 0) < 100:
            continue
        h = {"pid": p["pid"], "name": p["name"][:40], "mem_gb": round(p["mem"] / GB, 1), "cpu": p.get("cpu", 0),
             "fleet": any(w and w in text for w in worktree_dirs)}
        for pat, what, fix, safe, prevent in KNOWN:
            if re.search(pat, text) or re.search(pat, p["name"]):
                h.update(what=what, fix=fix, safe=safe, prevent=prevent)
                break
        hogs.append(h)

    warnings = []
    for root in s.get("watch_roots") or []:
        inside = [w for w in worktree_dirs if w and (w + os.sep).startswith(root.rstrip(os.sep) + os.sep)]
        if inside:
            # Never "fix" this with ignore_dirs in an untracked root .watchmanconfig: watchman then
            # roots every worktree at the repo, the worktrees are ignored, and Jest finds no tests,
            # so a pre-push hook passes green with failing tests (2026-10-29).
            warnings.append(f"watchman watches {root}, which holds the worktrees ({inside[0]}): every lane's file churn "
                            f"lands on it. `watchman watch-del {root}` now; to stop it coming back, turn watchman off "
                            f"for Jest (watchman: false in the Jest config) or keep worktrees outside the repo.")
    max_gb = ((cfg or {}).get("tool_caches") or {}).get("jest_cache_max_gb", 5)
    for c in s.get("tool_caches") or []:
        if c["bytes"] > max_gb * GB:
            warnings.append(f"Jest cache {c['bytes'] / GB:.{0 if c['bytes'] >= 10 * GB else 1}f} GB at {c['path']} (limit {max_gb} GB): it fills the disk and "
                            f"slows every run; sweep it with `engineering/scripts/fleet-sweep.sh --repo <repo> --caches` "
                            f"(dry run) and move TMPDIR to a bigger disk (fleet.tool_caches.tmpdir).")
    return {"level": LEVELS[lvl], "code": lvl, "reasons": reasons, "room_heavy": room, "hogs": hogs, "warnings": warnings,
            "running_heavy": running if isinstance(running, int) else None}


HEAVY_ROLES = ("engineer", "tester")
NOTE_OUTCOMES = ("decision", "deferred")
OPEN_SPAWN_S = 4 * 3600


def open_spawns(rows, now=None, project=None, window_s=OPEN_SPAWN_S, lane_alive=None):
    """Heavy sessions still running per the log: spawn rows (engineer or tester) in the window
    with no later result row for the same agent_id, or, without an id, the same ticket and
    role. None when the window holds no spawn rows (the log does not record spawns).
    lane_alive(ticket, role) -> bool: a spawn on another executor (a lane) whose process has
    ended is not running, even when its result row was never written (2026-12-04: two ended
    Codex lanes held the gate shut with the machine at load 6 of 12)."""
    now = now or time.time()

    def ts(r):
        try:
            import datetime
            return datetime.datetime.fromisoformat(str(r.get("ts")).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            return None
    rows = [r for r in rows if (not project or r.get("project") in (None, project)) and r.get("type", "spawn") == "spawn"]
    spawns = [(ts(r), r) for r in rows if r.get("outcome") == "spawn"]
    spawns = [(t, r) for t, r in spawns if t and now - window_s <= t <= now + 60]
    if not spawns:
        return None
    # a decision or deferred row is a note about a spawn, not its end (2026-12-05: the PM logged a
    # model override right after the HLMNA-1860 spec spawn and the count dropped a live lane)
    results = [(ts(r), r) for r in rows if r.get("outcome") and r.get("outcome") not in ("spawn",) + NOTE_OUTCOMES]
    n = 0
    me = os.environ.get("FLEET_LANE", "")
    lanes_counted = set()
    for t, r in spawns:
        if r.get("role") not in HEAVY_ROLES:
            continue
        if me and f"{r.get('ticket')}:{r.get('role')}" == me:
            # the caller is this ticket and role's own lane: it is admitted already. Every row of
            # that ticket and role is skipped, since a live lane now counts on its process and an
            # older spawn row of the same pair would count the caller itself (2026-12-05, 4.5.5:
            # HLMNA-1861's spec amend lane deferred itself at load 5 of 12)
            continue
        if r.get("agent_id"):
            done = any(x.get("agent_id") == r["agent_id"] and (u or 0) >= t for u, x in results)
        else:
            done = any(x.get("ticket") == r.get("ticket") and x.get("role") == r.get("role") and (u or 0) >= t
                       for u, x in results)
        # An agent inside the PM's session has no process of its own. Every other session has one, a Claude lane of
        # the flow too: 47 refused starts of one ticket counted as running and shut the gate (2026-12-23).
        if lane_alive and ((r.get("executor") or "claude") != "claude" or str(r.get("reason") or "").startswith("flow: ")):
            key = (r.get("ticket"), r.get("role"))
            # the process is the truth for a lane, and one process is one session however many
            # spawn rows its ticket and role have in the window
            done = key in lanes_counted or not lane_alive(*key)
            lanes_counted.add(key)
        n += not done
    return n


def live_lanes():
    """(ticket, role) of every run-lane process alive now, or None when ps fails."""
    try:
        out = subprocess.run(["ps", "-Ao", "command"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return None
    live = set()
    for line in out.splitlines():
        if "run-lane" not in line:
            continue
        t = re.search(r"--ticket\s+(\S+)", line)
        ro = re.search(r"--role\s+(\S+)", line)
        if t and ro:
            live.add((t.group(1), ro.group(1)))
    return live


def running_from_log(cwd):
    try:
        sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
        import fleetctl
        reg = fleetctl.load_registry(cwd)
        rows = []
        with open(fleetctl.P(reg, "path"), errors="replace") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
        live = live_lanes()
        alive = (lambda t, ro: (t, ro) in live) if live is not None else None
        return open_spawns(rows, project=reg.get("_project"), lane_alive=alive)
    except Exception:
        return None


def admit(j, heavy):
    """May a new session start? Heavy (an engineer or tester that runs a server, Jest or a
    browser): the gate must be ok or tight and leave room for one more. Light (a scan, a
    plan, a review in a worktree with no server): anything short of critical."""
    if heavy:
        return j["code"] <= 1 and j["room_heavy"] >= 1
    return j["code"] <= 2


# ---------------------------------------------------------------- cli
def summary_line(s, j):
    parts = [j["level"].upper()]
    if s.get("mem_avail") is not None:
        parts.append(f"mem {100 * s['mem_avail'] / (s['ram'] or 1):.0f}% free of {s['ram'] / GB:.0f} GB")
    if s.get("swap_used"):
        parts.append(f"swap {s['swap_used'] / GB:.1f} GB")
    if s.get("pressure"):
        parts.append(f"pressure {['normal', 'warn', 'critical'][s['pressure']]}")
    if s.get("swapout_bps"):
        parts.append(f"swap-out {s['swapout_bps'] / 1024 ** 2:.0f} MB/s")
    if s.get("load1") is not None:
        parts.append(f"load {s['load1']:.0f}/{s['cores']} cores")
    if s.get("cpu_busy") is not None:
        parts.append(f"cpu {s['cpu_busy']:.0f}%")
    if s.get("disks"):
        parts.append(f"disk {min(d['free'] for d in s['disks']) / GB:.0f} GB free")
    parts.append(f"room for {j['room_heavy']} heavy"
                 + (f" ({j['running_heavy']} running per the log)" if j.get("running_heavy") is not None else ""))
    big = max((c["bytes"] for c in s.get("tool_caches") or []), default=0)
    if any("Jest cache" in w for w in j.get("warnings", [])):
        parts.append(f"Jest cache {big / GB:.0f} GB")
    top = [h for h in j["hogs"] if not h["fleet"]][:2]
    if top:
        parts.append("hogs " + ", ".join(f"{h['name']} {h['mem_gb']} GB" for h in top))
    return " · ".join(parts)


def context(cwd):
    """Repo paths and config for a cwd; works outside a fleet repo too."""
    cfg, paths, wdirs = {}, [], []
    try:
        sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
        import fleetctl
        cfg = (fleetctl.project_config(cwd) or {}).get("fleet") or {}
        common = fleetctl.git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
        repo = os.path.dirname(common.rstrip("/")) if common else cwd
        paths.append(repo)
        out = fleetctl.git(repo, "worktree", "list", "--porcelain") or ""
        trees = [l[9:] for l in out.splitlines() if l.startswith("worktree ")][1:]
        wdirs = sorted({os.path.dirname(t) for t in trees}) or [os.path.join(repo, ".claude", "worktrees")]
    except Exception:
        paths.append(cwd)
    running = running_from_log(cwd)
    if running is not None:
        # judge() reads it from here, so every caller of context() (the hook, status, sweep) counts it
        cfg = dict(cfg, _running_heavy=running)
    return cfg, paths, wdirs


def render(s, j):
    out = [f"machine: {summary_line(s, j)}"]
    out += [f"  {r}" for r in j["reasons"]]
    for h in j["hogs"]:
        tag = "fleet" if h["fleet"] else "machine"
        line = f"  hog [{tag}] pid {h['pid']} {h['name']} {h['mem_gb']} GB" + (f" cpu {h['cpu']:.0f}%" if h["cpu"] >= 100 else "")
        if h.get("what"):
            line += f" · {h['what']} · fix: {h['fix']}" + (" (safe)" if h["safe"] else " (owner's call)")
        out.append(line)
    out += [f"  warning: {w}" for w in j["warnings"]]
    return "\n".join(out)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="fleet resources")
    ap.add_argument("--cwd"); ap.add_argument("--json", action="store_true"); ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--wait", action="store_true"); ap.add_argument("--max-wait", type=int, default=240)
    ap.add_argument("--gate", choices=["heavy", "light"], help="exit 0 when a new session of this weight may start, 2 when not")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--hogs", action="store_true", help="name the machine's users outside the fleet and its orphans")
    ap.add_argument("--refresh-size", metavar="DIR", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if a.refresh_size:
        refresh_size(a.refresh_size)
        return 0
    if a.selftest:
        return selftest()
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import fleetproc
    if a.hogs:
        return fleetproc.hogs_main(a.cwd or os.getcwd(), a.json)
    cfg, paths, wdirs = context(a.cwd or os.getcwd())
    why = lambda: fleetproc.gate_why(paths, wdirs, cfg)
    if a.wait:
        # light samples (no process list) until the gate opens or the wait runs out; at most
        # 240 s by default so a Claude session's prompt cache survives the call
        end = time.time() + a.max_wait
        while True:
            s = probe(paths, top_n=0); j = judge(s, cfg, wdirs)
            if j["code"] <= 1 or time.time() >= end:
                break
            time.sleep(min(20, max(1, end - time.time())))
        print(f"machine: {summary_line(s, j)}" + ("" if j["code"] <= 1 else " · still closed, wait again or report"))
        if j["code"] > 1:
            print("\n".join(why()))
        # ok and tight both admit: exit 0 for either, the level code only when it stays closed.
        # It returned 1 for "tight", and testers read any non-zero exit as a refusal and stopped.
        return 0 if j["code"] <= 1 else j["code"]
    s = attach_tool_caches(probe(paths, top_n=a.top), cfg); j = judge(s, cfg, wdirs)
    if a.gate:
        ok = admit(j, a.gate == "heavy")
        w = [] if ok else why()
        if a.json:
            print(json.dumps({"admit": ok, "level": j["level"], "room_heavy": j["room_heavy"], "summary": summary_line(s, j),
                              "reasons": j["reasons"], "hogs": j["hogs"], "warnings": j["warnings"], "why": w}))
        else:
            print(("admit" if ok else "hold") + f" {a.gate}: {summary_line(s, j)}")
            if w:
                print("\n".join([f"  {r}" for r in j["reasons"]] + w))
        return 0 if ok else 2
    if a.json:
        print(json.dumps({**j, "summary": summary_line(s, j), "sample": {k: v for k, v in s.items() if k != "procs"}}, indent=2))
    else:
        print(render(s, j))
        if j["code"] >= 1:
            print("\n".join(why()))
    return j["code"]


def selftest(check=None):
    fails = []
    if check is None:
        def check(name, got, want):
            ok = got == want
            print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": got {got!r}, want {want!r}"))
            if not ok:
                fails.append(name)
    mac_bad = {"os": "macos", "cores": 12, "load1": 71.9, "ram": 32 * GB, "mem_avail": int(0.22 * 32 * GB),
               "swap_total": int(25.6 * GB), "swap_used": int(24.7 * GB), "disks": [{"path": "/", "free": 120 * GB, "total": 500 * GB}],
               "procs": [{"pid": 838, "name": "watchman", "mem": 11 * GB, "cpu": 0.0, "cmd": "/opt/homebrew/bin/watchman --foreground"},
                         {"pid": 9, "name": "node", "mem": 2 * GB, "cpu": 30.0, "cmd": "node /r/.claude/worktrees/T-1/node_modules/nx"}],
               "watch_roots": ["/r"]}
    j = judge(mac_bad, {}, ["/r/.claude/worktrees"])
    check("res: 2026-10-29 Mac is critical", j["level"], "critical")
    check("res: critical leaves no room", j["room_heavy"], 0)
    check("res: watchman named as a safe machine hog", (j["hogs"][0]["name"], j["hogs"][0]["fleet"], j["hogs"][0]["safe"]), ("watchman", False, True))
    check("res: a worktree process is the fleet's", j["hogs"][1]["fleet"], True)
    check("res: watch over the worktrees warned", len(j["warnings"]), 1)
    mac_ok = dict(mac_bad, load1=6.0, mem_avail=int(0.55 * 32 * GB), swap_used=2 * GB, swap_total=3 * GB, procs=[], watch_roots=[])
    j = judge(mac_ok, {})
    check("res: stale swap on a calm Mac is ok", j["level"], "ok")
    check("res: room scales with free memory", j["room_heavy"], 4)
    check("res: load at 2x cores closes", judge(dict(mac_ok, load1=25.0), {})["level"], "closed")
    check("res: config overrides a limit", judge(dict(mac_ok, load1=25.0), {"resources": {"load_per_core": [3, 4, 6]}})["level"], "ok")
    lin = {"os": "linux", "cores": 4, "load1": 1.0, "ram": 8 * GB, "mem_avail": int(0.10 * 8 * GB), "swap_total": 2 * GB,
           "swap_used": 0, "disks": [{"path": "/", "free": 50 * GB, "total": 100 * GB}], "procs": []}
    check("res: Linux at 10% available is closed", judge(lin, {})["level"], "closed")
    win = {"os": "windows", "cores": 8, "ram": 16 * GB, "mem_avail": 8 * GB, "commit_limit": 24 * GB, "commit_used": int(23 * GB),
           "cpu_busy": 40.0, "swap_total": 0, "swap_used": 0, "disks": [{"path": "C:\\", "free": 1 * GB, "total": 200 * GB}], "procs": []}
    check("res: Windows full commit and disk is critical", judge(win, {})["level"], "critical")
    check("res: tight with room admits a heavy spawn", admit({"code": 1, "room_heavy": 1}, True), True)
    check("res: no room holds a heavy spawn", admit({"code": 0, "room_heavy": 0}, True), False)
    check("res: closed still admits a light one", admit({"code": 2, "room_heavy": 0}, False), True)
    check("res: critical holds everything", admit({"code": 3, "room_heavy": 0}, False), False)
    check("res: size parser", (_size("11G"), _size("512K"), _size("123,456 K")), (11 * GB, 512 * 1024, 123456 * 1024))
    check("res: the watcher warning never advises ignore_dirs", "ignore_dirs" in judge(mac_bad, {}, ["/r/.claude/worktrees"])["warnings"][0], False)
    big = dict(mac_ok, tool_caches=[{"path": "/t/jest_x", "bytes": 26 * GB}])
    jb = judge(big, {})
    check("res: a 26 GB Jest cache is named", any("Jest cache 26 GB at /t/jest_x" in w for w in jb["warnings"]), True)
    check("res: the summary names it", "Jest cache 26 GB" in summary_line(big, jb), True)
    check("res: an oversized cache does not close the gate", jb["level"], "ok")
    check("res: the limit is configurable", judge(big, {"tool_caches": {"jest_cache_max_gb": 40}})["warnings"], [])
    check("res: a small cache is quiet", judge(dict(mac_ok, tool_caches=[{"path": "/t/j", "bytes": GB}]), {})["warnings"], [])
    home, old_home = tempfile.mkdtemp(), os.environ.get("PLANE_FLEET_HOME")
    os.environ["PLANE_FLEET_HOME"] = home
    try:
        asked = []
        check("res: an unmeasured cache does not wait", (dir_bytes("/c", spawn=asked.append, now=5000), asked), (None, ["/c"]))
        check("res: one walk at a time", (dir_bytes("/c", spawn=asked.append, now=5100), len(asked)), (None, 1))
        check("res: a dead walk is started again", (dir_bytes("/c", spawn=asked.append, now=5000 + REFRESH_GIVE_UP_S), len(asked)), (None, 2))
        _write_memo("/c", {"at": 9000, "bytes": 26 * GB, "started": 0})
        check("res: a fresh size is reused", (dir_bytes("/c", spawn=asked.append, now=9100), len(asked)), (26 * GB, 2))
        check("res: an old size is shown while it is measured again", (dir_bytes("/c", spawn=asked.append, now=9700), len(asked)), (26 * GB, 3))
        refresh_size(home)
        check("res: the walk records a size", (_read_memo()[home]["bytes"] >= 0, _read_memo()[home]["started"]), (True, 0))
    finally:
        os.environ.pop("PLANE_FLEET_HOME") if old_home is None else os.environ.update(PLANE_FLEET_HOME=old_home)
        shutil.rmtree(home, ignore_errors=True)
    # 2026-10-31: 8.1 of 9.2 GB swap used, RAM 58% free, pressure normal, nothing paging out
    stale = dict(mac_ok, load1=3.0, mem_avail=int(0.58 * 32 * GB), swap_used=int(8.1 * GB), swap_total=int(9.2 * GB),
                 pressure=0, swapout_bps=0.0)
    js = judge(stale, {})
    check("res: stale swap with normal pressure is not critical", js["level"], "tight")
    check("res: stale swap still leaves room", js["room_heavy"] >= 1, True)
    check("res: no 'swap nearly full' on a Mac that reports pressure", any("nearly full" in r for r in js["reasons"]), False)
    check("res: pressure warn closes", judge(dict(stale, pressure=1), {})["level"], "closed")
    check("res: pressure critical is critical", judge(dict(stale, pressure=2), {})["level"], "critical")
    check("res: heavy swap-out is critical", judge(dict(stale, swapout_bps=150 * 1024 ** 2), {})["level"], "critical")
    check("res: light swap-out is tight", judge(dict(stale, swapout_bps=6 * 1024 ** 2), {})["level"], "tight")
    check("res: 2026-10-29 Mac with critical pressure is critical", judge(dict(mac_bad, pressure=2, swapout_bps=0.0), {})["level"], "critical")
    check("res: no pressure reading keeps the old swap rule", any("nearly full" in r for r in judge(dict(stale, pressure=None, swap_total=int(8.6 * GB)), {})["reasons"]), True)
    import tempfile as _tf
    memo = os.path.join(_tf.mkdtemp(), "so.json")
    vs = lambda n: f"Mach Virtual Memory Statistics: (page size of 16384 bytes)\nSwapouts: {n}.\n"
    check("res: first swap-out sample has no rate", _swapout_rate(vs(1000), 100.0, memo), None)
    check("res: swap-out rate per second", _swapout_rate(vs(1000 + 640), 110.0, memo), 640 * 16384 / 10)
    check("res: a sample under 5 s has no rate", _swapout_rate(vs(1000), 102.0, memo), None)
    calm = dict(mac_ok)
    check("res: no spawn rows, memory alone decides", judge(calm, {})["room_heavy"], 4)
    check("res: running sessions per the log take room", judge(calm, {"_running_heavy": 3})["room_heavy"], 1)
    check("res: max heavy running leaves none", judge(calm, {"_running_heavy": 5})["room_heavy"], 0)
    check("res: the summary names the running count", "(3 running per the log)" in summary_line(calm, judge(calm, {"_running_heavy": 3})), True)
    import datetime as _dt
    now = time.time()
    at = lambda m: _dt.datetime.fromtimestamp(now - m * 60, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    log = [{"ts": at(30), "ticket": "T-1", "role": "engineer", "outcome": "spawn", "agent_id": "a1"},
           {"ts": at(10), "ticket": "T-1", "role": "engineer", "outcome": "pr_opened", "agent_id": "a1"},
           {"ts": at(20), "ticket": "T-2", "role": "tester", "outcome": "spawn"},
           {"ts": at(15), "ticket": "T-3", "role": "engineer", "outcome": "spawn", "agent_id": "a3"},
           {"ts": at(14), "ticket": "T-4", "role": "scanner", "outcome": "spawn"},
           {"ts": at(300), "ticket": "T-5", "role": "engineer", "outcome": "spawn"}]
    check("res: open spawns: no result row, last 4 hours, heavy roles only", open_spawns(log, now), 2)
    log.append({"ts": at(5), "ticket": "T-2", "role": "tester", "outcome": "verify_pass"})
    check("res: a result row closes a spawn without an id", open_spawns(log, now), 1)
    check("res: a log with no spawn rows has no count", open_spawns(log[1:2], now), None)
    lane_log = [{"ts": at(10), "outcome": "spawn", "role": "engineer", "ticket": "P-1", "executor": "codex"},
                {"ts": at(10), "outcome": "spawn", "role": "tester", "ticket": "P-2", "executor": "codex"},
                {"ts": at(10), "outcome": "spawn", "role": "tester", "ticket": "P-3"}]
    flow_log = [{"ts": at(m), "outcome": "spawn", "role": "engineer", "ticket": "P-4", "executor": "claude", "reason": "flow: build"} for m in range(1, 30)]
    check("res: refused starts of a Claude lane do not count, a live one counts once",
          (open_spawns(flow_log, now, lane_alive=lambda t, ro: False), open_spawns(flow_log, now, lane_alive=lambda t, ro: True)), (0, 1))
    os.environ["FLEET_LANE"] = "P-2:tester"
    check("res: a lane asking from inside leaves itself out",
          open_spawns(lane_log, now, lane_alive=lambda t, ro: True), 2)
    os.environ.pop("FLEET_LANE", None)
    check("res: an ended lane with no result row is not running",
          open_spawns(lane_log, now, lane_alive=lambda t, ro: t == "P-2"), 2)
    iso = lambda dt: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - dt))
    noted = [{"ts": iso(60), "ticket": "N-1", "role": "tester", "outcome": "spawn", "executor": "codex"},
             {"ts": iso(50), "ticket": "N-1", "role": "tester", "outcome": "decision"},
             {"ts": iso(40), "ticket": "N-2", "role": "engineer", "outcome": "spawn"},
             {"ts": iso(30), "ticket": "N-2", "role": "engineer", "outcome": "decision"}]
    check("res: a decision row does not end a spawn", open_spawns(noted, now), 2)
    check("res: a live lane counts after a result row", open_spawns(noted + [{"ts": iso(20), "ticket": "N-1", "role": "tester",
          "outcome": "done"}], now, lane_alive=lambda t, ro: True), 2)
    os.environ["FLEET_LANE"] = "N-1:tester"
    check("res: a lane leaves out every row of its own ticket and role", open_spawns(noted + [{"ts": iso(10), "ticket": "N-1",
          "role": "tester", "outcome": "spawn", "executor": "codex"}], now, lane_alive=lambda t, ro: True), 1)
    os.environ.pop("FLEET_LANE", None)
    check("res: two spawn rows of one live lane are one session", open_spawns(noted + [{"ts": iso(10), "ticket": "N-1",
          "role": "tester", "outcome": "spawn", "executor": "codex"}], now, lane_alive=lambda t, ro: True), 2)
    s = probe([os.getcwd()], top_n=3)
    check("res: probe reads this machine", bool(s.get("ram")) and s.get("cores", 0) >= 1, True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
