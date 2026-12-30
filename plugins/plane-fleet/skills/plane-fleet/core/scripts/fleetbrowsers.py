#!/usr/bin/env python3
"""The test browsers of a lane: how big they are, who may run them now, and what happens when memory runs out.

One browser test run can take 12 to 16 GB. Three at once filled a 32 GB machine and it restarted. The machine
check (`fleet resources`) only stops new sessions; nothing watched a browser that was already open.

  fleet browsers                     the browsers of every running lane, and what was ended lately
  fleet browsers turn -- <command>   run a browser test when no other one runs on this machine
  fleet browsers report [hours]      lowest free memory, largest lane, and how often the limits acted or would have (24)
  fleet browsers watch ...           run-lane starts this beside each lane; nobody else needs it

The watcher only ever ends a process that it saw under its own lane, and only while the process still has the
start time it had then. A number alone is not enough: the system gives a free number to somebody else.

Settings, `fleet.browsers`: {"turn_port": 28460, "act_gb": 2, "end_on_low_memory": true}. The memory limits are the
ones of the machine check, `fleet.resources.mem_avail_pct`. With end_on_low_memory false nothing is ended for memory,
neither the browsers nor the lane; the log then says when it would have been. Windows has no process list here: the turn works, the
watcher does nothing.
"""
import contextlib
import glob
import io
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time

DEFAULTS = {"turn_port": 28460, "act_gb": 2, "end_on_low_memory": True}
EVERY_S = 12            # one look
LOOKS = {"low": 3, "critical": 2}       # in a row, before anything is ended: a page can peak for a few seconds
SETTLE_S = 30           # after one lane ended its browsers the others wait: the memory comes back with a delay
FRESH_S = 60            # a lane file older than this belongs to a watcher that is gone
LOG_MAX = 5 * 1024 ** 2
GB = 1024 ** 3
EXE = re.compile(r"^(chrome-headless-shell|headless_shell|Google Chrome( for Testing)?( Helper.*)?|Chromium( Helper.*)?"
                 r"|chrome|chromium|firefox|MiniBrowser|Playwright|msedge)$")


def home():
    return os.environ.get("PLANE_FLEET_HOME") or os.path.expanduser("~/.config/plane-fleet")


def settings(cfg):
    got = (cfg or {}).get("browsers") or {}
    return {k: got.get(k, v) for k, v in DEFAULTS.items()}


# ---------------------------------------------------------------- the process table
def parse(text):
    """{pid: row} of `ps -axo pid=,ppid=,rss=,lstart=,args=`. lstart is five words."""
    out = {}
    for line in text.splitlines():
        p = line.split(None, 8)
        if len(p) == 9 and p[0].isdigit() and p[1].isdigit() and p[2].isdigit():
            out[int(p[0])] = {"pid": int(p[0]), "ppid": int(p[1]), "mem": int(p[2]) * 1024, "start": " ".join(p[3:8]), "cmd": p[8]}
    return out


def table():
    if os.name == "nt":
        return {}
    try:
        r = subprocess.run(["ps", "-axo", "pid=,ppid=,rss=,lstart=,args="], capture_output=True, text=True, timeout=15,
                           errors="replace", env=dict(os.environ, LC_ALL="C"))
        return parse(r.stdout) if r.returncode == 0 else {}
    except (OSError, subprocess.SubprocessError):
        return {}


def is_browser(cmd):
    """By the program, not by the words in its arguments: `node .../playwright test` is no browser."""
    exe = re.split(r" --?\w", cmd, maxsplit=1)[0].strip()
    return exe.startswith("/") and bool(EXE.match(os.path.basename(exe)))


def under(procs, root):
    """Every pid below `root`."""
    kids, out, todo = {}, set(), [root]
    for p in procs.values():
        kids.setdefault(p["ppid"], []).append(p["pid"])
    while todo:
        for k in kids.get(todo.pop(), []):
            if k not in out:
                out.add(k)
                todo.append(k)
    return out


def look(procs, root, known):
    """The lane's browser processes now. `known` {pid: start} keeps the ones seen before: a browser whose parent died
    hangs under pid 1 and is still this lane's. Updates `known`."""
    for pid in [k for k, start in known.items() if (procs.get(k) or {}).get("start") != start]:
        known.pop(pid)
    mine = under(procs, root)
    for pid in list(known):
        mine |= {pid} | under(procs, pid)
    rows = [procs[p] for p in sorted(mine) if p in procs and is_browser(procs[p]["cmd"])]
    known.update({r["pid"]: r["start"] for r in rows})
    return rows


def mains(rows):
    """The browsers themselves, without their pages and helpers."""
    pids = {r["pid"] for r in rows}
    return [r for r in rows if r["ppid"] not in pids]


# ---------------------------------------------------------------- memory
def memory():
    """(percent of memory the system can hand out, the kernel's own word: 0 normal, 1 warn, 2 critical, None unknown)."""
    if os.environ.get("FLEET_BROWSER_MEMORY"):       # tests: "<percent>,<kernel's word>"
        a, k = os.environ["FLEET_BROWSER_MEMORY"].split(",")
        return float(a), int(k)
    if sys.platform == "darwin":
        def ctl(name):
            try:
                return int(subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=5).stdout.strip())
            except (OSError, ValueError, subprocess.SubprocessError):
                return None
        return ctl("kern.memorystatus_level"), {1: 0, 2: 1, 4: 2}.get(ctl("kern.memorystatus_vm_pressure_level"))
    try:
        with open("/proc/meminfo") as f:
            m = {a: int(b.split()[0]) for a, b in (x.split(":", 1) for x in f if ":" in x)}
        return 100.0 * m["MemAvailable"] / m["MemTotal"], None
    except (OSError, KeyError, ValueError, IndexError):
        return None, None


def level(avail, kernel, steps):
    """'ok', 'low' or 'critical'. `steps` are the machine check's [tight, closed, critical] percentages. The kernel's
    warning alone is not low: one healthy run on a machine with room can raise it for a moment."""
    if kernel == 2 or (avail is not None and avail <= steps[2]):
        return "critical"
    if avail is not None and (avail <= steps[1] or (kernel == 1 and avail <= steps[0])):
        return "low"
    return "ok"


# ---------------------------------------------------------------- what the lanes tell each other
def lanes(now=None):
    """The last look of every watcher that still runs."""
    now, out = now or time.time(), []
    for path in glob.glob(os.path.join(home(), "browsers", "*.json")):
        try:
            with open(path) as f:
                row = json.load(f)
            if now - row["at"] <= FRESH_S:
                out.append(row)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def write_json(path, row):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        json.dump(row, f)
    os.replace(tmp, path)


def log(row):
    """The permanent memory log. The old half is kept once, so it never grows over twice LOG_MAX."""
    path = os.path.join(home(), "browsers.jsonl")
    try:
        os.makedirs(home(), exist_ok=True)
        if os.path.exists(path) and os.path.getsize(path) > LOG_MAX:
            os.replace(path, path + ".1")
        with open(path, "a") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **row}) + "\n")
    except OSError:
        pass


def ended_mark():
    return os.path.join(home(), "browsers", "last-ended")


def since_end():
    try:
        return time.time() - os.path.getmtime(ended_mark())
    except OSError:
        return float("inf")


def biggest(rows, me):
    """Is my lane the one with the most browser memory? One lane acts, never two for the same shortage."""
    return max(rows, key=lambda r: (r["mem"], r["pid"]), default={}).get("pid") == me


# ---------------------------------------------------------------- ending
def end(known, read=table, kill=os.kill, wait_s=5.0):
    """End the browsers in `known` {pid: start}. The list is read again before each signal."""
    ended = {}
    for sig in (signal.SIGTERM, getattr(signal, "SIGKILL", signal.SIGTERM)):
        now = read()
        left = [p for p, start in known.items() if (now.get(p) or {}).get("start") == start]
        if not left:
            break
        for pid in left:
            try:
                kill(pid, sig)
                ended[pid] = now[pid]["mem"]
            except OSError:
                pass
        until = time.time() + wait_s
        while time.time() < until and any((read().get(p) or {}).get("start") == known[p] for p in left):
            time.sleep(0.25)
    return ended


class Watch:
    """The browsers of one lane. `step()` is one look and says 'stop' when the whole lane has to end."""

    def __init__(self, root, lane, out, steps, act_gb=2, act=True, read=table, mem=memory, kill=os.kill):
        self.root, self.lane, self.out, self.steps = root, lane, out, steps
        self.act_b, self.act, self.read, self.mem, self.kill = act_gb * GB, act, read, mem, kill
        self.known, self.in_a_row, self.peak, self.most, self.memory_stops = {}, {"low": 0, "critical": 0}, 0, 0, []
        self.would = set()      # only measuring: the limits already written down for this shortage
        self.path = os.path.join(home(), "browsers", f"{os.getpid()}.json")

    def step(self):
        rows = look(self.read(), self.root, self.known)
        total, top = sum(r["mem"] for r in rows), max((r["mem"] for r in rows), default=0)
        if not rows:
            self.in_a_row = {"low": 0, "critical": 0}
            self.leave()
            return None
        avail, kernel = self.mem()
        lvl = level(avail, kernel, self.steps)
        counts = {"low": lvl != "ok", "critical": lvl == "critical"} if since_end() >= SETTLE_S else {}
        self.in_a_row = {k: n + 1 if counts.get(k) else 0 for k, n in self.in_a_row.items()}
        self.peak, self.most = max(self.peak, total), max(self.most, len(mains(rows)))
        row = {"lane": self.lane, "browsers": len(mains(rows)), "mb": total // 1024 ** 2, "biggest_mb": top // 1024 ** 2,
               "avail_pct": avail, "memory": lvl}
        write_json(self.path, {"at": time.time(), "pid": os.getpid(), "mem": total, **row})
        log(row)
        self.save()
        self.would &= {k for k, n in self.in_a_row.items() if n}
        if total < self.act_b or not biggest(lanes(), os.getpid()):
            return None
        for name in ("critical", "low"):
            if self.in_a_row[name] >= LOOKS[name]:
                if self.act:
                    return self.memory_stop(name, total)
                if name not in self.would:      # once for each shortage, not at every look
                    self.would |= {name, "low"}
                    log({"lane": self.lane, "would_end": name, "mb": total // 1024 ** 2, "avail_pct": avail})
                return None
        return None

    def memory_stop(self, name, total):
        # Written first: the test command fails the moment its browser is gone, and `turn` reads the reason here.
        self.memory_stops.append({"at": time.strftime("%H:%M:%S"), "memory": name, "mb": total // 1024 ** 2})
        self.save()
        write_json(ended_mark(), {"at": time.time(), "lane": self.lane})
        log({"lane": self.lane, "ended": "memory", "memory": name, "mb": total // 1024 ** 2})
        end(dict(self.known), self.read, self.kill)
        self.in_a_row = {"low": 0, "critical": 0}
        self.leave()
        return "stop" if name == "critical" else None

    def save(self):
        write_json(os.path.join(self.out, "browsers.json"),
                   {"peak_mb": self.peak // 1024 ** 2, "most_at_once": self.most, "memory_stops": self.memory_stops,
                    "known": {str(k): v for k, v in self.known.items()}})

    def leave(self):
        try:
            os.remove(self.path)
        except OSError:
            pass


# ---------------------------------------------------------------- one browser test run at a time
def take(port):
    """The listening socket, or None while another run holds the place. The system takes a port back when its
    process ends, however it ends, so a run that was killed never keeps the place."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", port))
        s.listen(1)
        return s
    except OSError as e:
        s.close()
        if e.errno in (48, 98, 10048, 10013):       # in use: macOS, Linux, Windows
            return None
        raise


def stops_of(out):
    """What the watcher of this lane ended for memory until now."""
    try:
        with open(os.path.join(out, "browsers.json")) as f:
            return json.load(f)["memory_stops"]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def turn(cmd, port, again_s=2.0, say=lambda t: print(t, file=sys.stderr, flush=True)):
    """Run `cmd` while holding the place, and return its exit code. 75: the browser was ended for memory."""
    if os.environ.get("FLEET_BROWSER_TURN") == str(port):       # a script inside a script that has the place
        return subprocess.call(cmd)
    since, said = time.time(), 0
    while True:
        try:
            held = take(port)
        except OSError as e:        # a sandbox without network: a test run that waits for ever helps nobody
            say(f"[browsers] cannot take a turn here ({e.strerror}), running without one")
            held = contextlib.nullcontext()
        if held:
            break
        if time.time() - said >= 60:
            said = time.time()
            say(f"[browsers] waiting for another browser test on this machine. It starts by itself, do not stop it. "
                f"Who holds the place: lsof -nP -iTCP:{port} -sTCP:LISTEN")
        time.sleep(again_s)
    if said:
        say(f"[browsers] my turn after {time.time() - since:.0f} s")
    out = os.environ.get("FLEET_LANE_OUT") or ""
    before = len(stops_of(out))
    with held:
        p = subprocess.Popen(cmd, env=dict(os.environ, FLEET_BROWSER_TURN=str(port)))
        old = {s: signal.signal(s, lambda n, _f: p.send_signal(n)) for s in (signal.SIGTERM, signal.SIGINT)}
        try:
            rc = p.wait()
        finally:
            for s, h in old.items():
                signal.signal(s, h)
    stops = stops_of(out)[before:]
    if rc and stops:
        say(f"[browsers] NOT A FAILED TEST: at {stops[-1]['at']} this machine ran out of memory and the browser was ended "
            f"({stops[-1]['mb']} MB). Run the same command again.")
        return 75
    return rc if rc >= 0 else 128 - rc


# ---------------------------------------------------------------- selftest
def selftest(check):
    import tempfile
    old = {k: os.environ.get(k) for k in ("PLANE_FLEET_HOME", "FLEET_LANE_OUT", "FLEET_BROWSER_TURN", "FLEET_BROWSER_MEMORY")}
    with tempfile.TemporaryDirectory() as d:
        try:
            for k in old:
                os.environ.pop(k, None)
            os.environ["PLANE_FLEET_HOME"] = d
            selftest_rules(check, d)
            if os.name != "nt":
                selftest_live(check, d)
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.update({k: v})


SAMPLE = """  100     1  90000 Wed Dec 30 14:00:00 2026 node run-lane.mjs codex
  101   100  90000 Wed Dec 30 14:00:01 2026 codex exec
  102   101  80000 Wed Dec 30 14:00:02 2026 node /w/node_modules/playwright/cli.js test --headless
  103   102 1048576 Wed Dec 30 14:00:03 2026 /c/chrome-headless-shell-mac-arm64/chrome-headless-shell --headless --no-sandbox
  104   103 3145728 Wed Dec 30 14:00:04 2026 /c/chrome-headless-shell-mac-arm64/chrome-headless-shell --type=renderer
  200     1 5000000 Wed Dec 30 09:00:00 2026 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome
  201   200 5000000 Wed Dec 30 09:00:01 2026 /Applications/Google Chrome.app/Contents/Frameworks/x/Google Chrome Helper (Renderer).app/Contents/MacOS/Google Chrome Helper (Renderer) --type=renderer
"""


def selftest_rules(check, d):
    procs, known = parse(SAMPLE), {}
    rows = look(procs, 101, known)
    check("browsers: a lane's own are found, the test command and the user's Chrome are not", [r["pid"] for r in rows], [103, 104])
    check("browsers: the user's Chrome would be one, so it is the lane that keeps it out", [is_browser(procs[p]["cmd"]) for p in (102, 200, 201)], [False, True, True])
    check("browsers: a page is no browser of its own", [r["pid"] for r in mains(rows)], [103])
    lost = {k: dict(v) for k, v in procs.items() if k not in (101, 102)}
    lost[103]["ppid"] = 1
    check("browsers: one whose parent died is still the lane's", [r["pid"] for r in look(lost, 101, known)], [103, 104])
    lost[103]["start"] = "Wed Dec 30 15:00:00 2026"
    lost[104]["start"] = "Wed Dec 30 15:00:00 2026"
    check("browsers: a number given to somebody else is not", (look(lost, 101, known), known), ([], {}))
    sent = []
    end({103: "Wed Dec 30 14:00:03 2026", 104: "Wed Dec 30 14:00:04 2026"}, lambda: {**lost, 104: procs[104]}, lambda p, s: sent.append(p), 0)
    check("browsers: only a process with the same start time is ended", sorted(set(sent)), [104])

    steps = [25, 15, 8]
    check("browsers: memory levels", [level(*x, steps) for x in ((60, 0), (24, 0), (40, 1), (24, 1), (15, 0), (8, 0), (60, 2), (None, None))],
          ["ok", "ok", "ok", "low", "low", "critical", "critical", "ok"])

    def watch(name, mem, act=True):
        out = os.path.join(d, name)
        os.makedirs(out)
        sent = []
        alive = dict(procs)

        def kill(pid, _sig):
            sent.append(pid)
            alive.pop(pid, None)
        w = Watch(101, name, out, steps, act_gb=2, act=act, read=lambda: dict(alive), mem=lambda: mem, kill=kill)
        return w, sent, lambda: json.load(open(os.path.join(out, "browsers.json")))
    calm = lambda: os.path.exists(ended_mark()) and os.remove(ended_mark())

    w, sent, saved = watch("L-1:tester", (60, 0))
    check("browsers: with memory left nothing is ended", ([w.step() for _ in range(5)], sent), ([None] * 5, []))
    check("browsers: the peak and the count are written down", (saved()["peak_mb"], saved()["most_at_once"], saved()["memory_stops"]), (4096, 1, []))
    w.leave()
    w, sent, saved = watch("L-2:tester", (12, 0))
    check("browsers: low memory for a moment ends nothing", ([w.step(), w.step()], sent), ([None, None], []))
    check("browsers: three looks in a row end the lane's own browsers, the lane goes on", (w.step(), sorted(sent), saved()["memory_stops"][0]["memory"]),
          (None, [103, 104], "low"))
    w, sent, _ = watch("L-3:tester", (5, 2))
    check("browsers: right after one lane gave memory back, another waits", ([w.step() for _ in range(3)], sent), ([None] * 3, []))
    calm()
    check("browsers: critical memory stops the whole lane", ([w.step(), w.step()], sorted(sent)), ([None, "stop"], [103, 104]))
    calm()
    w, sent, _ = watch("L-4:tester", (5, 2))
    bigger = os.path.join(d, "browsers", "1.json")
    write_json(bigger, {"at": time.time(), "pid": 1, "mem": 9 * GB, "lane": "L-9:tester"})
    check("browsers: only the lane with the most of it acts", ([w.step() for _ in range(3)], sent), ([None] * 3, []))
    write_json(bigger, {"at": time.time() - 2 * FRESH_S, "pid": 1, "mem": 9 * GB, "lane": "L-9:tester"})
    check("browsers: a lane that is gone does not count", w.step(), "stop")
    calm()
    w, sent, _ = watch("L-5:tester", (5, 2), act=False)
    check("browsers: end_on_low_memory false ends nothing, not even at critical", ([w.step() for _ in range(8)], sent), ([None] * 8, []))

    def would():
        with open(os.path.join(d, "browsers.jsonl")) as f:
            return [r["would_end"] for r in map(json.loads, f) if "would_end" in r]
    check("browsers: it writes once that the limit would have acted", would(), ["critical"])
    w.mem = lambda: (60, 0)
    w.step()
    w.mem = lambda: (12, 0)
    check("browsers: a second shortage is counted again", ([w.step() for _ in range(5)], would(), sent), ([None] * 5, ["critical", "low"], []))
    w.leave()
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        report(1)
    check("browsers: the report has the lowest memory, the largest lane and both counts", [x in said.getvalue() for x in (
        "lowest free memory: 5 %", "largest: 4.0 GB", "would have acted: low 1, critical 1", "that acted: low 1, critical 2")], [True] * 4)
    with open(os.path.join(d, "browsers.jsonl")) as f:
        rows = [json.loads(x) for x in f]
    check("browsers: the log has every look and every end", (sum("browsers" in r for r in rows) > 10, sum("ended" in r for r in rows)), (True, 3))
    check("browsers: settings", (settings({"browsers": {"turn_port": 5}}), settings(None)), ({**DEFAULTS, "turn_port": 5}, DEFAULTS))


def selftest_live(check, d):
    """Real processes: two runs that want the place, one killed while it holds it, and a browser ended in a turn."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    trace, said = os.path.join(d, "trace"), []
    code = "import sys,time;f=open(sys.argv[1],'a',1);f.write('in ');time.sleep(0.4);f.write('out ')"
    here = [sys.executable, "-c", "import sys;sys.path.insert(0,sys.argv[1]);import fleetbrowsers as b;"
            "sys.exit(b.turn(sys.argv[3:],int(sys.argv[2]),0.05,lambda t:None))", os.path.dirname(os.path.abspath(__file__)), str(port)]
    runs = [subprocess.Popen([*here, sys.executable, "-c", code, trace]) for _ in range(3)]
    codes = [p.wait(60) for p in runs]
    with open(trace) as f:
        check("browsers: three test runs go one after the other", (codes, f.read()), ([0, 0, 0], "in out " * 3))
    holder = subprocess.Popen([*here, "sleep", "0.5"])
    until = time.time() + 20
    while time.time() < until:
        got = take(port)
        if not got:
            break
        got.close()
        time.sleep(0.02)
    holder.kill()
    holder.wait()
    check("browsers: a run that was killed does not keep the place", turn([sys.executable, "-c", "raise SystemExit(3)"], port, 0.05, said.append), 3)
    os.environ["FLEET_LANE_OUT"] = d
    write_json(os.path.join(d, "browsers.json"), {"memory_stops": []})
    stop = "import json,sys;json.dump({'memory_stops':[{'at':'14:00:00','mb':9000}]},open(sys.argv[1],'w'));sys.exit(1)"
    rc = turn([sys.executable, "-c", stop, os.path.join(d, "browsers.json")], port, 0.05, said.append)
    check("browsers: a test whose browser was ended for memory did not fail", (rc, "NOT A FAILED TEST" in said[-1]), (75, True))
    check("browsers: an old memory stop excuses no new failure", turn([sys.executable, "-c", "raise SystemExit(1)"], port, 0.05, said.append), 1)
    was, globals()["take"] = take, lambda _p: (_ for _ in ()).throw(PermissionError(1, "Operation not permitted"))
    try:
        check("browsers: where no port may be opened the test still runs, and says so",
              (turn([sys.executable, "-c", ""], port, 0.05, said.append), "running without one" in said[-1]), (0, True))
    finally:
        globals()["take"] = was
    os.environ["FLEET_BROWSER_TURN"] = str(port)
    held = take(port)
    check("browsers: a script inside a run that has the place does not wait for itself", turn([sys.executable, "-c", ""], port), 0)
    held.close()


# ---------------------------------------------------------------- cli
def load_cfg(cwd):
    import fleetctl
    return (fleetctl.project_config(cwd) or {}).get("fleet") or {}


def show():
    rows = lanes()
    for r in sorted(rows, key=lambda r: -r["mem"]):
        print(f"{r['lane']}: {r['browsers']} browser(s), {r['mb']} MB, biggest process {r['biggest_mb']} MB")
    if not rows:
        print("no lane has a test browser open")
    try:
        with open(os.path.join(home(), "browsers.jsonl")) as f:
            for line in [x for x in f if '"ended"' in x][-5:]:
                r = json.loads(line)
                print(f"{r['at']} {r['lane']}: {r['mb']} MB of browsers ended because memory was {r['memory']}. That is no failed test")
    except (OSError, ValueError, KeyError):
        pass
    return 0


def report(hours):
    """What the log says about the last hours. It only has looks from while a lane had a browser open."""
    since, rows = time.time() - hours * 3600, []
    for path in (os.path.join(home(), "browsers.jsonl.1"), os.path.join(home(), "browsers.jsonl")):
        try:
            with open(path) as f:
                for line in f:
                    try:
                        r = json.loads(line)
                        if time.mktime(time.strptime(r["at"][:19], "%Y-%m-%dT%H:%M:%S")) >= since:
                            rows.append(r)
                    except (ValueError, KeyError, TypeError):
                        continue
        except OSError:
            continue
    looks = [r for r in rows if "browsers" in r]
    if not looks:
        print(f"no lane had a test browser open in the last {hours:g} hours")
        return 0
    print(f"last {hours:g} hours, {len(looks)} looks at {len({r['lane'] for r in looks})} lane(s) with a browser open")
    known = [r for r in looks if r.get("avail_pct") is not None]
    if known:
        r = min(known, key=lambda r: r["avail_pct"])
        print(f"lowest free memory: {r['avail_pct']:.0f} % at {r['at']}, {r['lane']}")
    r = max(looks, key=lambda r: r["mb"])
    print(f"largest: {r['mb'] / 1024:.1f} GB of browsers in one lane at {r['at']}, {r['lane']}")
    for key, word in (("would_end", "would have acted"), ("ended", "acted")):
        n = {k: sum(r.get(key if key == "would_end" else "memory") == k for r in rows if key in r) for k in LOOKS}
        print(f"limits that {word}: low {n['low']}, critical {n['critical']}")
    return 0


def main(argv):
    if argv[:1] == ["turn"]:
        cmd = argv[2:] if argv[1:2] == ["--"] else argv[1:]
        if not cmd:
            print("usage: fleet browsers turn -- <command>", file=sys.stderr)
            return 2
        return turn(cmd, int(settings(load_cfg(os.getcwd()))["turn_port"]))
    if argv[:1] == ["report"]:
        try:
            return report(float(argv[1]) if argv[1:] else 24.0)
        except ValueError:
            print("usage: fleet browsers report [hours]", file=sys.stderr)
            return 2
    if argv[:1] == ["watch"]:
        a = dict(zip(argv[1::2], argv[2::2]))
        import fleetres
        cfg = load_cfg(a["--cwd"])
        s, boss = settings(cfg), os.getppid()
        w = Watch(int(a["--pid"]), a["--lane"], a["--out"], fleetres.limits(cfg)["mem_avail_pct"], s["act_gb"], s["end_on_low_memory"])
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: sys.exit(0))
        try:
            while os.getppid() == boss:     # its run-lane is gone: so is its work
                if w.step() == "stop":
                    print("memory", flush=True)
                time.sleep(float(os.environ.get("FLEET_BROWSER_LOOK_SEC") or EVERY_S))
        finally:
            w.leave()
        return 0
    if argv[:1] == ["selftest"]:
        bad = []

        def check(name, got, want):
            print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
            bad.extend([name] if got != want else [])
        selftest(check)
        return 1 if bad else 0
    if argv[:1] == ["end"]:         # run-lane, after the lane: what is still open of its own list
        try:
            with open(os.path.join(argv[1], "browsers.json")) as f:
                known = {int(k): v for k, v in json.load(f)["known"].items()}
        except (OSError, ValueError, KeyError, IndexError):
            return 0
        print(len(end(known)))
        return 0
    return show()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
