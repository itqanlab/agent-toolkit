#!/usr/bin/env python3
"""A lane's own pkill and killall: they end only what this lane started.

A build session once ran `pkill -f <pattern> -n`. On macOS every word after the pattern is one more pattern, so it
matched every program with "-n" in its command line and ended other sessions, a lane and the database containers.

  fleetkill.py pkill|killall <args>   core/lane-bin holds two small scripts that call this. run-lane puts that folder
                                      first in the lane's PATH. Outside a lane the next one in PATH runs as always
  fleetkill.py hook                   PreToolUse hook of a Claude lane: reads the command text
  fleetkill.py check                  the same check for the Antigravity lane guard: the text on stdin, the reason out

A process is the lane's when it descends from the lane's runner, or when it carries the lane's number in its
environment: a server started in the background hangs under pid 1 as soon as its shell ends. The system does not
show the environment of its own programs (`sleep`, `sh`), so an orphan of that kind is left alone and named.
Never ended: the runner, what it started itself, the agent and its MCP servers.

The text check refuses what goes around the two commands: /usr/bin/pkill, killing the hits of a search by name
(`kill $(pgrep node)`, `ps ... | xargs kill`) and `kill -9 -1`. Killing by number or by port stays free.
It stops mistakes, not a script that calls kill itself. Switch: `fleet.lane_kill_guard`, on by default.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys

BIN = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lane-bin")
SIGNAL = re.compile(r"^-(\d+|(?:SIG)?[A-Z][A-Z0-9]+)$")
WITH_VALUE = "FGPUdgtu"         # options of pgrep whose value is the next word
OWN = "End your own processes by number (kill <pid>) or by port (kill $(lsof -ti tcp:<port> -sTCP:LISTEN))."


# ---------------------------------------------------------------- whose process is it
def parse(text):
    """{pid: (ppid, command with environment)} of `ps -axo pid=,ppid=,command=`."""
    out = {}
    for line in text.splitlines():
        p = line.split(None, 2)
        if len(p) == 3 and p[0].isdigit() and p[1].isdigit():
            out[int(p[0])] = (int(p[1]), p[2])
    return out


def table():
    """Every process, with its environment where the system shows it. The text is never printed or stored."""
    args = ["ps", "-Eww", "-axo", "pid=,ppid=,command="] if sys.platform == "darwin" else ["ps", "axeww", "-o", "pid=,ppid=,command="]
    r = subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=20)
    return parse(r.stdout)


def above(procs, pid):
    out = []
    while pid in procs and pid not in out:
        out.append(pid)
        pid = procs[pid][0]
    return out


def lanes_own(procs, lane, me):
    """The pids this lane may end by name."""
    mark = re.compile(rf"(?:^|\s)FLEET_LANE_PID={lane}(?:\s|$)")
    up = above(procs, me)
    # the runner's own children are the agent and the browser watcher
    spared = {lane, *up, *(p for p, (pp, _c) in procs.items() if pp == lane)}
    return {p for p, (_pp, cmd) in procs.items()
            if p not in spared and (lane in above(procs, p) or mark.search(cmd)) and not mcp(cmd)}


def mcp(cmd):
    """The agent's own MCP servers. Only the words before the first NAME=value are the command."""
    return bool(re.search(r"(?:^|[\s/_-])mcp(?:$|[\s/_.-])", re.split(r"\s[A-Za-z_][A-Za-z0-9_]*=", cmd, maxsplit=1)[0], re.I))


# ---------------------------------------------------------------- pkill and killall
class Refused(Exception):
    pass


def read_args(name, args):
    """(signal name or number, the pgrep calls that find what the user means)."""
    sig, opts, words, args = "TERM", [], [], list(args)
    if args and SIGNAL.match(args[0]):
        sig = args.pop(0)[1:]
    exact = name == "killall"
    while args:
        a = args.pop(0)
        if a == "--":
            words += args
            break
        if a in ("-s", "--signal") and name == "killall" or a == "--signal":
            sig = args.pop(0) if args else sig
        elif a.startswith("--signal="):
            sig = a.split("=", 1)[1]
        elif name == "killall" and SIGNAL.match(a):
            sig = a[1:]
        elif name == "killall" and a.startswith("-"):
            if a in ("-m", "-r"):
                exact = False
            elif a not in ("-q", "-v", "-w", "-I"):
                raise Refused(f"{a} is not known to the lane's killall. {OWN}")
        elif a.startswith("-") and a != "-":
            if a == "--inverse" or re.match(r"^-[a-zA-Z]*v", a):
                raise Refused(f"{a} matches everything except the pattern. {OWN}")
            if a in ("-I", "-l", "-e", "--echo"):
                continue
            opts.append(a)
            if re.match(rf"^-[A-Za-z]*[{WITH_VALUE}]$", a) and args:
                opts.append(args.pop(0))
        else:
            words.append(a)
            late = [b for b in args if b.startswith("-") and len(b) > 1]
            if late:
                raise Refused(f'"{late[0]}" comes after the pattern. On macOS it is then one more pattern and matches unrelated '
                              f"programs. Put options first: {name} {late[0]} ... '{a}'")
    if name == "killall":
        if not words:
            raise Refused(f"No program name is given. {OWN}")
        return sig, [[*(["-x"] if exact else []), "--", w] for w in words]
    if not words and not opts:
        raise Refused("No pattern is given.")
    return sig, [[*opts, *(["--", *words] if words else [])]]


def number(sig):
    if sig.isdigit():
        return int(sig)
    try:
        return int(getattr(signal, "SIG" + re.sub("^SIG", "", sig.upper())))
    except AttributeError:
        raise Refused(f"{sig} is no signal.")


def find(calls):
    """What the real pgrep finds, so the pattern means what it always means."""
    hits = set()
    real = next((p for p in ("/usr/bin/pgrep", "/bin/pgrep") if os.path.exists(p)), None)
    if not real:
        raise Refused("There is no pgrep on this machine.")
    for c in calls:
        r = subprocess.run([real, *c], capture_output=True, text=True, timeout=20)
        if r.returncode > 1:
            raise Refused((r.stderr or "pgrep failed").strip())
        hits |= {int(x) for x in r.stdout.split() if x.isdigit()}
    return hits


def end_by_name(name, args, lane, me, procs=table, search=find, kill=os.kill, say=lambda t: print(t, file=sys.stderr)):
    """The exit code pkill has: 0 something got the signal, 1 nothing did, 2 refused."""
    try:
        sig, calls = read_args(name, args)
        sig = number(sig)
        rows, hits = procs(), search(calls)
    except (Refused, OSError, subprocess.SubprocessError) as e:
        say(f"{name}: refused, nothing was ended. {e}")
        return 2
    if lane not in rows:
        say(f"{name}: refused, nothing was ended. This lane's runner ({lane}) is not in the process list. {OWN}")
        return 2
    mine, done = hits & lanes_own(rows, lane, me), 0
    for pid in sorted(mine):
        try:
            kill(pid, sig)
            done += 1
        except OSError:
            pass
    others = sorted(p for p in hits - mine if p in rows and p not in above(rows, me))
    if others:
        some = ", ".join(map(str, others[:5])) + (" ..." if len(others) > 5 else "")
        say(f"{name}: {done} ended. {len(others)} more match but were not started by this lane, or belong to its agent, and were left "
            f"alone ({some}). They may be another session's work. If you are sure one is yours: kill <pid>.")
    return 0 if done else 1


# ---------------------------------------------------------------- the command text
START = r"(?:^|[\n;&|({`!]|\b(?:then|do|else)\s)\s*(?:(?:sudo|command|exec|env|nohup|time|builtin)\s+|[A-Za-z_]\w*=\S*\s+)*"
KILL = START + r"(?:/usr)?(?:/bin/)?kill\b"
# a search by name: pgrep without -P, pidof, or ps without a pid
SEARCH = r"(?:/usr/bin/)?(?:pgrep\b(?![^|;&\n)`]*\s-P)|pidof\b|ps\b(?![^|;&\n)`]*\s(?:-p\b|--ppid\b|--pid\b)))"
SUB = r"(?:\$\(\s*|`\s*)"
EVERY = re.compile(KILL + r"(?:\s+-(?:s\s+)?\w+)?(?:\s+--)?\s+-1(?=$|[\s;&|)`])")


def plain(cmd):
    """The command without text that is only text: single quotes, and double quotes that expand nothing."""
    cmd = re.sub(r"<<-?\s*'(\w+)'.*?\n\s*\1(?=\n|$)", "<<''", cmd, flags=re.S)
    return re.sub(r"'[^']*'|\"((?:[^\"\\]|\\.)*)\"", lambda m: m.group(1) if m.group(1) and re.search(r"[$`]", m.group(1)) else "''", cmd)


def refusal(cmd):
    """None, or why a lane may not run this command."""
    if "kill" not in cmd:
        return None
    t = plain(cmd)
    if re.search(START + r"(?:[^\s;&|]*/)(?:pkill|killall)\b", t) or re.search(r"\|\s*xargs\b[^;&|\n]*/(?:pkill|killall)\b", t):
        return "This goes around the lane's own pkill and killall. Write them without a path: they end only what this lane started."
    m = EVERY.search(t)
    if m and not re.fullmatch(r".*kill\s+-1", m.group(0), re.S):
        return f"kill with -1 as the process ends every program of the user. {OWN}"
    why = f"This ends every program whose name matches, also those of other sessions. Use pkill <pattern>: in a lane it ends only what this lane started. {OWN}"
    if re.search(KILL + r"[^;&|\n]*?" + SUB + SEARCH, t):
        return why
    if re.search(START + SEARCH + r"[^;&\n]*\|\s*xargs\b[^;&|\n]*\bkill\b", t):
        return why
    names = set(re.findall(r"\b(\w+)=" + SUB + SEARCH, t)) | set(re.findall(r"\bfor\s+(\w+)\s+in\s+" + SUB + SEARCH, t)) \
        | set(re.findall(START + SEARCH + r"[^;&\n]*\|\s*while\s+(?:IFS=\S*\s+)?read\s+(?:-r\s+)?(\w+)", t))
    if any(re.search(KILL + r"[^;&|\n]*\$\{?" + n + r"\b", t) for n in names):
        return why
    return None


def hook(text):
    """The answer of the Claude hook, or None to say nothing."""
    try:
        d = json.loads(text)
    except ValueError:
        return None
    why = refusal(str((d.get("tool_input") or {}).get("command") or ""))
    return why and {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": f"Fleet lane: {why}"}}


# ---------------------------------------------------------------- selftest
def selftest(check):
    L = 500
    procs = {1: (0, "launchd"), 400: (1, "python3 fleetflow.py run"), L: (400, "node run-lane.mjs codex"), 501: (L, "codex exec"),
             502: (L, "python3 fleetbrowsers.py watch"), 510: (501, "node /x/plane-mcp-server/index.js"), 520: (501, "zsh -c pkill node"),
             521: (520, "python3 fleetkill.py pkill node"), 530: (501, "zsh -c npm run dev"), 531: (530, "node server.js"),
             540: (1, f"node orphan.js HOME=/h FLEET_LANE_PID={L} A=mcp"), 541: (1, "node other.js FLEET_LANE_PID=5001 B=1"),
             600: (400, "node run-lane.mjs claude"), 601: (600, "node jest"), 700: (1, "node owner-app.js")}
    check("kill: the lane's own, with what it left under pid 1, without its agent, MCP server and watcher", sorted(lanes_own(procs, L, 521)), [530, 531, 540])

    def run(name, *args, hits=(), lane=L):
        sent, said = [], []
        rc = end_by_name(name, args, lane, 521, lambda: procs, lambda calls: set(hits), lambda p, s: sent.append((p, s)), said.append)
        return rc, sent, " ".join(said)
    node = [L, 501, 510, 521, 531, 540, 541, 600, 601, 700]
    rc, sent, said = run("pkill", "-9", "-f", "node", hits=node)
    check("kill: pkill ends only the lane's own and says how many it left", (rc, sent, "2 ended. 5 more" in said or said), (0, [(531, 9), (540, 9)], True))
    check("kill: only another lane's match ends nothing", (run("pkill", "jest", hits=[601])[:2]), (1, []))
    check("kill: no match says nothing", run("pkill", "nothing"), (1, [], ""))
    rc, sent, said = run("pkill", "-f", "tools/check.mjs", "-n", hits=node)
    check("kill: an option after the pattern is refused", (rc, sent, "comes after the pattern" in said), (2, [], True))
    check("kill: refused too: -v, killall for a user, killall without a name", [run(*a, hits=node)[:2] for a in (("pkill", "-v", "x"), ("killall", "-u", "me"), ("killall", "-9"))], [(2, [])] * 3)
    check("kill: a lane that is not in the list ends nothing", run("pkill", "node", hits=node, lane=9999)[:2], (2, []))
    check("kill: pkill's words go to pgrep as they are", read_args("pkill", ["-INT", "-u", "me", "-f", "a b"]), ("INT", [["-u", "me", "-f", "--", "a b"]]))
    check("kill: killall takes whole names, -m a pattern", (read_args("killall", ["-KILL", "node", "sh"]), read_args("killall", ["-m", "no.*"])),
          (("KILL", [["-x", "--", "node"], ["-x", "--", "sh"]]), ("TERM", [["--", "no.*"]])))
    check("kill: signal names", (number("SIGKILL"), number("int"), number("15")), (9, 2, 15))
    bad = ["/usr/bin/pkill -f node", "cd x && sudo /usr/bin/killall node", "kill $(pgrep -f vite)", 'kill -9 "$(pgrep node)"', "kill `pidof node`",
           "kill -9 -1", "kill -- -1", "kill -s KILL -1; echo", "pgrep -f vite | xargs kill -9", "ps aux | grep node | awk '{print $2}' | xargs -r kill",
           "PIDS=$(pgrep node); kill $PIDS", "for p in $(ps ax | grep vite | cut -c1-5); do kill -9 $p; done", "pgrep node | while read -r p; do kill \"$p\"; done"]
    check("kill: text that is refused", [c for c in bad if not refusal(c)], [])
    good = ["pkill -f vite", "killall node", "kill 123", "kill -9 123 456", "kill -1 123", "kill -9 -123", "kill $(lsof -ti tcp:4200)", "lsof -ti :4200 | xargs kill -9",
            "node s.js & P=$!; ps aux | grep s.js; kill $P", "kill $(cat server.pid)", "kill $(pgrep -P 123)", "git commit -m 'no more kill $(pgrep x)'",
            'git commit -m "refuse kill -9 -1"', "grep -rn '/usr/bin/pkill' core", "ls -l /usr/bin/pkill", "git log --grep=pkill", "ps -o pid= -p 12 | xargs kill",
            "cat > n.md <<'E'\nkill $(pgrep node)\nE\necho done"]
    check("kill: text that stays free", [c for c in good if refusal(c)], [])
    check("kill: the hook answers only a refused command", (hook('{"tool_input":{"command":"ls"}}'), hook("no json"),
          (hook('{"tool_input":{"command":"kill -9 -1"}}') or {}).get("hookSpecificOutput", {}).get("permissionDecision")), (None, None, "deny"))
    if os.name != "nt":
        selftest_live(check)


def selftest_live(check):
    """Real processes: this test plays the lane's runner, with a server left under pid 1 and a stranger's."""
    import time
    tag = f"lanekill{os.getpid()}"
    body = "import time; time.sleep(30)"
    shell = f'"{sys.executable}" -c "{body}" {tag} >/dev/null 2>&1 & echo $!'
    env = {k: v for k, v in os.environ.items() if k != "FLEET_LANE_PID"}
    lane = dict(env, FLEET_LANE_PID=str(os.getpid()), PATH=BIN + os.pathsep + env.get("PATH", ""))
    mine = int(subprocess.run(["sh", "-c", shell], env=lane, capture_output=True, text=True).stdout)
    stranger = int(subprocess.run(["sh", "-c", shell], env=env, capture_output=True, text=True).stdout)

    def up(pid):
        return bool(subprocess.run(["ps", "-o", "pid=", "-p", str(pid)], capture_output=True, text=True).stdout.strip())
    try:
        time.sleep(0.5)
        r = subprocess.run(["sh", "-c", f"pkill -f {tag}; echo $?"], env=lane, capture_output=True, text=True)
        time.sleep(0.5)
        check("kill: live, the lane's orphan ends and a stranger's with the same name stays",
              (r.stdout.strip(), up(mine), up(stranger), str(stranger) in r.stderr), ("0", False, True, True))
    finally:
        for pid in (mine, stranger):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass


# ---------------------------------------------------------------- cli
def main(argv):
    what, args = (argv[0], argv[1:]) if argv else ("", [])
    if what in ("pkill", "killall"):
        lane = os.environ.get("FLEET_LANE_PID", "")
        if lane.isdigit():
            return end_by_name(what, args, int(lane), os.getpid())
        path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep) if p and os.path.realpath(p) != BIN)
        real = shutil.which(what, path=path)
        if not real:
            print(f"{what}: not found", file=sys.stderr)
            return 127
        os.execv(real, [real, *args])
    if what == "hook":
        out = hook(sys.stdin.read())
        if out:
            print(json.dumps(out))
        return 0
    if what == "check":
        print(refusal(sys.stdin.read()) or "", end="")
        return 0
    if what == "selftest":
        bad = []

        def check(name, got, want):
            print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
            bad.extend([name] if got != want else [])
        selftest(check)
        return 1 if bad else 0
    print("usage: fleetkill.py pkill|killall <args> | hook | check | selftest", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
