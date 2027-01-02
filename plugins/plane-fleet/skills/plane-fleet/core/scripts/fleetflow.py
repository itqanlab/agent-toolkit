#!/usr/bin/env python3
"""fleet flow: one owner per ticket. A script carries the ticket, and the PM only decides.

  fleet flow start <T> [<T> ...] [--branch B] [--base REF] [--kind K] [--attack auto|yes|no]
                   [--owner exe:model[@effort]] [--tester ...] [--reviewer ...] [--from build|check]
        queue tickets in this order and make sure the dispatcher runs
  fleet flow wait [--timeout SEC]       block until a ticket needs the PM or has passed, then print it (exit 0);
                                        exit 5 when the time is up, 4 when nothing is queued or running
  fleet flow show [<T>] [--json]        every ticket in the flow, or one with its steps
  fleet flow decide <T> --text "..." [--then attack|build|check|fix]
                                        the PM's ruling: saved for every later brief, and the ticket goes on
  fleet flow accept <T> --text "why"    the open findings become follow-ups and the ticket passes. Refused for a
                                        P1 and for money, stock, data, access or a demo difference
       ... --not-serious N[,N] --allowed-by WHO   finding N was refused only for a word in it, and somebody read it:
                                        small and harmless. Never for a P1 or a demo difference. Every use is kept
  fleet flow overrides [--since ISO]    every use of --not-serious, for the report to the owner
  fleet flow stop <T> [--text "why"]    stop a ticket and its lanes; its branch and worktree stay
  fleet flow stats [--since ISO]        sessions, agent time, rounds and time to merge per ticket
  fleet flow found                      the faults that lanes kept for later, by folder: no tickets, one look a week
  fleet flow run <T> | serve            what the dispatcher runs; not for the PM

Steps of one ticket:
  attack   a second model attacks the plan, read only. Runs when the ticket is risky (fleet.flow.risk_rx)
  build    ONE owner plans, builds, tests, reviews and pushes
  check    a tester in the running app and a reviewer in the code, on the same commit, at the same time.
           Neither runs on the owner's model. One merged report (`fleet check merge`)
  fix      the owner fixes the causes, then the check runs again on the fix
  passed   `fleet land <T>` merges it

The ticket stops for the PM (needs_pm) only when: the attack asks a real question, the owner asks one, the
second check fails (the design is wrong, not a line), or three models in a row could not run a step.
A lane that is out of budget, rate limited or crashed moves to the next model by itself.

Why (2026-12-23, measured on one project): 50 merged tickets built this way took a median of 5 sessions
and 2.5 h from start to merge over 1,000 lines, against 11 sessions and 11.8 h for the chain of planner,
test writer, engineer, pre-review, tester and reviewer. The tickets were not matched, so `fleet flow stats`
keeps measuring it.

Config, all optional: fleet.flow {parallel, worktree_dir, setup, notes_file, risk_rx, attack, plane, branch}.
Standard library only.
"""
import argparse
import calendar
import glob
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FLEET = os.path.join(HERE, "fleet")
BRIEFS = os.path.normpath(os.path.join(HERE, "..", "..", "engineering", "flow"))
RISK_RX = (r"money|payment|refund|invoice|ledger|payroll|price|stock|inventory|schema|migration|permission|tenant|"
           r"security|webhook|provider|concurren|idempot|race")
# `accept` refuses these words: a fault here costs a customer, not a follow-up ticket. A word is not a fault, so one
# finding at a time can be named as harmless, with who allowed it (`--not-serious`).
SERIOUS_RX = (r"money|payment|refund|invoice|ledger|payroll|price|amount|total|stock|inventory|tenant|permission|"
              r"access|leak|security|data loss|lost data|another business")
OPEN_STEPS = ("queued", "attack", "build", "check", "fix")
WAIT_STEPS = ("needs_pm", "passed")
APP_LINE = "APP: used, or not needed, <why nothing in the running app can show this change>, or not started, <what stopped you>\n"
TRIES = 3
QUIET_MIN = int(os.environ.get("FLEET_FLOW_QUIET_MIN") or 25)   # minutes without an event before somebody should look
pause = time.sleep          # the real one: the self-test runs the long waits on its own clock
MEMORY_STOPS_MAX = 3
AFTER_MEMORY = """An earlier session on this step was stopped because this machine ran out of memory while its test
browser was open. Nothing had failed. Its work is in this worktree: read `git log`, `git status` and `git diff`, and
go on from there. Do not start over.

---

"""
GO_ON = """An earlier session on this step ran out of its time limit. Its work is in this worktree: read `git log`,
`git status` and `git diff`, and go on from there. Do not start over. Do not sit and wait for a pipeline or for
another ticket: push what is done and say in your last message what still has to run.
Its last words:
{last}

"""
REFUSED_MIN = int(os.environ.get("FLEET_FLOW_REFUSED_MIN") or 10)     # a start refused for this long is told to the PM once
WAITS = ("held", "refused")     # what a running step can wait for: budget, or room to start
HELD_MAX = 2 * 3600     # seconds with no model to run on before the PM hears of it


class NeedsPM(Exception):
    def __init__(self, reason, text, resume):
        super().__init__(text)
        self.reason, self.text, self.resume = reason, text, resume


def fleetctl():
    sys.path.insert(0, HERE)
    import fleetctl as fc
    return fc


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def sh(argv, cwd=None, timeout=300, env=None):
    try:
        r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout}s: {' '.join(argv[:4])}"
    except OSError as e:
        return 127, "", str(e)


# ---------------------------------------------------------------- pure helpers
def spec_of(text):
    """'codex:gpt-x@high' -> {executor, model, effort}."""
    if not text:
        return None
    exe, _, rest = text.partition(":")
    model, _, effort = rest.partition("@")
    if not exe or not model:
        raise ValueError(f"write it as executor:model[@effort], not {text!r}")
    return {"executor": exe, "model": model, "effort": effort or None}


def name_of(c):
    return f"{c['executor']}:{c['model']}" + (f"@{c['effort']}" if c.get("effort") else "")


DEMO_LINE_RX = re.compile(r"(?im)^[\s\W]*(?:approved\s+)?demo[^:\n]{0,30}:\s*(.+)$")


def demo_of(text):
    """The demo a ticket must match, or None. A `Demo:` line decides; without one, a named demo file does."""
    m = DEMO_LINE_RX.search(text or "")
    if m:
        v = m.group(1).strip().strip("*").strip()
        return None if re.match(r"(?i)(none|no\b|n/a|not needed|does not apply|-$)", v) else v
    m = re.search(r"[\w./-]*demo[\w.-]*\.html[^\s,;)]*", text or "", re.I)
    return m.group(0) if m else None


def named_demo(pack):
    """The demo of the ticket in this pack, or None. The builder's brief, the build and the gate all ask here. The ticket
    comes before the work pack, and `Demo: none` is an answer: a work pack also names demos of the parent ticket."""
    for n in ("ticket.md", "work-pack.md"):
        try:
            with open(os.path.join(pack, n)) as f:
                text = f.read()
        except OSError:
            continue
        if DEMO_LINE_RX.search(text) or demo_of(text):
            return demo_of(text)
    return None


def demo_pairs(pack):
    """(complete pairs, names with one side missing) in <pack>/demo-compare."""
    d = os.path.join(pack, "demo-compare")
    names = os.listdir(d) if os.path.isdir(d) else []
    side = lambda s: {n[:-len(s)] for n in names if n.endswith(s)}
    a, b = side("-demo.png"), side("-built.png")
    return sorted(a & b), sorted(a ^ b)


def section(text, name):
    """The lines under one ALL-CAPS heading of a lane's final message, `none` read as empty."""
    m = re.search(rf"(?ms)^\W*{name}\W*:?[ \t]*(.*?)(?=^\W*[A-Z][A-Z ]{{2,}}\W*:|\Z)", text or "")
    body = (m.group(1) if m else "").strip().strip("*`").strip()
    return "" if re.match(r"(?i)^[-*\s]*(none|no\b|n/a|nothing)", body) or not body else body


LATER_RX = re.compile(r"(?i)^[\s*`-]*\[later\]\W{0,2}\s*")     # in brackets: `LATER:` would read as the report's next heading


def to_file(st):
    """The faults found on the way, as lines for the PM. Only what hurts somebody today becomes a ticket. Twelve
    tickets handed over 54 such lines on 2026-12-23, half of them with "a user notices nothing": filing them all
    grows the board faster than any fleet can empty it. A line without a tag counts as today's."""
    lines = st.get("found") or []
    now_ = [f for f in lines if not LATER_RX.match(f)]
    late = len(lines) - len(now_)
    return "".join(f"\n  found on the way, file it unless the board has it: {f}" for f in now_) + \
        (f"\n  {late} more for later, no ticket now: `fleet flow found` has them" if late else "")


def place_of(line):
    """(file name, line number) a found line points at, or None."""
    m = re.search(r"([\w.-]+\.[A-Za-z]{1,5})`?:(\d+)", line)
    return (m.group(1), int(m.group(2))) if m else None


def same_place(a, b):
    return bool(a and b and a[0] == b[0] and abs(a[1] - b[1]) <= 30)


def parse_check(text):
    """(verdict, [finding lines], [untagged findings made `diff`]) from a checker's final message."""
    import fleetrework
    m = re.search(r"(?im)^\W*VERDICT\W*:\W*(PASS|REWORK)", text or "")
    found, fixed = [], []
    # OLDER lists faults that are not this ticket's, in the same shape: stop before it
    for line in re.split(r"(?m)^\W*OLDER\b", text or "")[0].splitlines():
        s = re.sub(r"^\s*(?:[-*]|\d+[.)])?\s*(?:(?:\*\*)?FINDING(?:\*\*)?\s*:?\s*)?", "", line).strip().strip("`")
        if not re.match(r"P[0-3]\b", s):
            continue
        if fleetrework.parse_finding(s):
            found.append(s)
        else:
            sev, rest = s[:2], re.sub(r"^\W+", "", s[2:])
            found.append(f"{sev} diff: {rest}")
            fixed.append(s)
    return (m.group(1).upper() if m else None), found, fixed


def app_unused(text):
    """Why a tester's answer is no finished check, or None. A tester that never opened the app passed a ticket on its tests alone."""
    m = re.search(r"(?im)^\W*APP\W*:\W*(used|not needed|not started)\b(.*)", text or "")
    if not m:
        return "no APP line in the answer: did the tester use the app?"
    return f"the tester did not start the app{m.group(2)[:200]}" if m.group(1).lower() == "not started" else None


def is_risky(text, rx=RISK_RX):
    return re.search(rf"\b(?:{rx})", text or "", re.I) is not None


def serious_words(f):
    """The words in a finding that stand for money, stock, data or access."""
    return list(dict.fromkeys(m.group(0) for m in re.finditer(rf"\b(?:{SERIOUS_RX})\w*", f.get("text") or "", re.I)))


def never_accept(f):
    """Why nobody can let this finding wait, whatever its words are, or None."""
    if f.get("sev") == "P1":
        return f"P1: {f.get('text')}"
    return f"differs from the approved demo: {f.get('text')}" if f.get("tag") == "demo" else None


def cannot_accept(blocking, harmless=()):
    """Why these open findings may not become follow-ups, or None. `harmless`: the numbers (from 1) that somebody read and allowed."""
    for f in blocking:
        if never_accept(f):
            return never_accept(f)
    left = [(n, f, serious_words(f)) for n, f in enumerate(blocking, 1) if n not in harmless and serious_words(f)]
    if not left:
        return None
    return ("a word for money, stock, data or access. This is a word match, so read what each finding is about:\n"
            + "\n".join(f"  {n}. names " + ", ".join(f'"{w}"' for w in words) + f": {f.get('text')}" for n, f, words in left))


def fill(name, **kw):
    with open(os.path.join(BRIEFS, name)) as f:
        text = f.read()
    return re.sub(r"\{([a-z_]+)\}", lambda m: str(kw[m.group(1)]) if m.group(1) in kw else m.group(0), text)


# ---------------------------------------------------------------- state
class Flow:
    """One project's flow: where its state lives and what its config says."""

    def __init__(self, cwd=None):
        self.fc = fc = fleetctl()
        cwd = os.path.abspath(cwd or os.getcwd())
        common = fc.git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if not common:
            raise SystemExit(f"fleet flow: {cwd} is not a git repository")
        self.repo = os.path.dirname(common.rstrip("/"))
        self.cfg = fc.project_config(self.repo) or {}
        self.reg = fc.load_registry(self.repo)
        self.project = self.reg.get("_project") or "default"
        self.fleet = self.cfg.get("fleet") or {}
        self.f = self.fleet.get("flow") or {}
        g = self.cfg.get("git") or {}
        self.remote, self.trunk = g.get("remote") or "origin", g.get("trunk") or "main"
        self.log_path = fc.state_file("flow", self.project)
        self.locks = os.path.join(fc.STATE_HOME, "locks")

    # one small JSON file per ticket; the log keeps every event
    def pack(self, t):
        return os.path.join(self.fc.STATE_HOME, "packs", self.project, t)

    def path(self, t):
        return os.path.join(self.pack(t), "flow.json")

    def reread(self):
        """Take the project's settings as they are now. A file that is gone or half written keeps the old ones."""
        cfg = self.fc.project_config(self.repo) or {}
        if len(cfg.get("_sources") or []) >= len(self.cfg.get("_sources") or []):
            self.cfg, self.fleet = cfg, cfg.get("fleet") or {}
            self.f = self.fleet.get("flow") or {}

    def load(self, t):
        return self.fc.read_json(self.path(t))

    def save(self, st, event=None, **data):
        st["updated"] = now()
        p = self.path(st["ticket"])
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = f"{p}.{os.getpid()}"
        with open(tmp, "w") as f:
            json.dump(st, f, indent=2, ensure_ascii=False)
        os.replace(tmp, p)
        if event:
            self.fc.add_jsonl(self.log_path, {"ts": now(), "project": self.project, "ticket": st["ticket"], "event": event, **data})

    def all(self):
        seen = {r["ticket"] for r in self.fc.read_jsonl(self.log_path) if r.get("ticket")}
        out = [s for s in (self.load(t) for t in sorted(seen)) if s]
        return sorted(out, key=lambda s: s.get("order") or 0)

    # ---- locks: a directory holding the pid that owns it
    def take(self, name):
        d = os.path.join(self.locks, name)
        os.makedirs(self.locks, exist_ok=True)
        for _ in range(2):
            try:
                os.mkdir(d)
                with open(os.path.join(d, "pid"), "w") as f:
                    f.write(str(os.getpid()))
                return True
            except FileExistsError:
                try:
                    pid = open(os.path.join(d, "pid")).read()
                except OSError:
                    pid = None
                    if time.time() - os.path.getmtime(d) < 30:
                        return False    # its owner is about to write the pid
                if pid and alive(pid):
                    return False
                self.drop(name)
        return False

    def drop(self, name):
        import shutil
        shutil.rmtree(os.path.join(self.locks, name), ignore_errors=True)

    def slots(self):
        s = self.fleet.get("slots") or {}
        return [k for k, v in s.items() if k != "shared" and isinstance(v, dict) and "never assign" not in str(v.get("note", "")).lower()]

    def slot_has(self, s):
        """A slot's ports and database for a brief. They come from two files, and a session that read one missed the other's slots."""
        v = (self.fleet.get("slots") or {}).get(s) or {}
        return ", ".join(f"{k} {x if isinstance(x, (str, int)) else json.dumps(x)}" for k, x in v.items() if k != "note") or "none"

    def lane_slots(self):
        """Slots a running lane outside this flow was given (the role-chain tickets use the same slots)."""
        out = set()
        d = os.path.join(self.fc.STATE_HOME, "lanes")
        for n in sorted(os.listdir(d))[-60:] if os.path.isdir(d) else []:
            r = self.fc.read_json(os.path.join(d, n), {}) or {}
            if r.get("status") == "running" and alive(r.get("pid")):
                try:
                    m = re.search(r"(?m)^\s*-?\s*Slot:\s*([A-Za-z0-9]+)\s*$", open(os.path.join(r["out"], "prompt.md")).read())
                except (OSError, KeyError):
                    continue
                if m:
                    out.add(m.group(1))
        return out

    def take_slot(self, say):
        names = self.slots()
        if not names:
            return None
        told = False
        while True:
            busy = self.lane_slots()
            for s in names:
                if s in busy or not self.take(f"slot-{self.project}-{s}"):
                    continue
                if sh([FLEET, "slot", "verify-clean", s, "--cwd", self.repo], timeout=90)[0] == 0 or \
                   sh([FLEET, "slot", "release", s, "--cwd", self.repo], timeout=180)[0] == 0:
                    return s
                self.drop(f"slot-{self.project}-{s}")
            if not told:
                say("waiting for a free slot")
                told = True
            time.sleep(45)

    def drop_slot(self, s):
        if s:
            self.drop(f"slot-{self.project}-{s}")


# ---------------------------------------------------------------- one ticket
class Run:
    def __init__(self, flow, ticket):
        self.fl, self.t = flow, ticket
        self.st = flow.load(ticket)
        if not self.st:
            raise SystemExit(f"fleet flow: {ticket} is not in the flow; add it with `fleet flow start {ticket}`")
        self.pack = flow.pack(ticket)

    def say(self, text):
        print(f"{time.strftime('%H:%M')} {self.t} {text}", flush=True)

    # ---- inputs
    def saved_ticket(self):
        """The ticket's text next to the pack. Read from Plane again when the file is gone: the PM deletes it when the ticket changed."""
        p = os.path.join(self.pack, "ticket.md")
        if not os.path.exists(p):
            code, out, err = sh([FLEET, "plane", "workitem", json.dumps({"action": "body", "workitem_identifier": self.t, "chars": 0})], timeout=90)
            try:
                d = json.loads(out)
                if isinstance(d.get("result"), str):
                    d = json.loads(d["result"])
                text = f"# {self.t}: {d['name']}\n\n{d.get('text') or ''}\n"
            except (ValueError, KeyError, TypeError, AttributeError):
                raise NeedsPM("ticket", f"could not read {self.t} from Plane ({(err or out)[-200:]}). Save the ticket as {p}", self.reread())
            os.makedirs(self.pack, exist_ok=True)
            with open(f"{p}.{os.getpid()}", "w") as f:      # both halves of a check may get here at once
                f.write(text)
            os.replace(f"{p}.{os.getpid()}", p)
        with open(p) as f:
            return f.read()

    def reread(self):
        """Where a ticket goes on once its text is there: a finished branch is not planned and built again."""
        return self.st["step"] if self.st["step"] in ("check", "fix") else "attack"

    def ticket_text(self):
        text = self.saved_ticket()
        if len(re.sub(r"\s+", " ", text)) < 200:
            raise NeedsPM("ticket", f"the ticket is too short to build from. Write the rule, where it applies, two examples and "
                                    f"what must not happen in {os.path.join(self.pack, 'ticket.md')}", self.reread())
        return text

    def notes(self):
        p = self.fl.f.get("notes_file")
        if not p:
            packs = {x.get("file"): x.get("glob") for x in self.fl.fleet.get("stack_packs") or [] if x.get("file")}
            return "" if not packs else self.packs_line()
        try:
            text = open(os.path.expanduser(p)).read().strip()
        except OSError as e:
            raise NeedsPM("config", f"fleet.flow.notes_file cannot be read: {e}", self.st["step"])
        return "\nProject rules:\n" + text + "\n" + self.packs_line()

    def packs_line(self):
        by = {}
        for x in self.fl.fleet.get("stack_packs") or []:
            by.setdefault(x.get("file"), []).append(x.get("glob"))
        return "".join(f"\nRead `{f}` before you touch {', '.join(g)}." for f, g in by.items() if f) + ("\n" if by else "")

    def demo(self):
        self.saved_ticket()
        return named_demo(self.pack)

    def demo_block(self):
        d = self.demo()
        return fill("demo.md", demo_line=d, pack=self.pack) if d else ""

    # ---- git
    def git(self, *a, cwd=None):
        return self.fl.fc.git(cwd or self.fl.repo, *a)

    def fetch(self):
        sh(["git", "fetch", "-q", self.fl.remote], cwd=self.fl.repo, timeout=180)

    def worktree(self, name, ref, branch=None):
        d = os.path.join(self.fl.repo, self.fl.f.get("worktree_dir") or ".claude/worktrees", name)
        if branch:
            # Git allows a branch in one worktree only. An earlier run's worktree may hold it, with work nobody committed.
            at = self.holder(branch)
            if at and os.path.realpath(at) == os.path.realpath(self.fl.repo):
                raise NeedsPM("git", f"{branch} is checked out in the main checkout {at}: switch that to another branch", self.st["step"])
            if at and os.path.isdir(at):
                return at
        if not os.path.isdir(d):
            os.makedirs(os.path.dirname(d), exist_ok=True)
            sh(["git", "worktree", "prune"], cwd=self.fl.repo)
            if not branch:
                argv = ["git", "worktree", "add", "-q", "--detach", d, ref]
            elif self.git("rev-parse", "--verify", "-q", f"refs/heads/{branch}"):
                argv = ["git", "worktree", "add", "-q", d, branch]
            else:
                on_remote = self.git("rev-parse", "--verify", "-q", f"refs/remotes/{self.fl.remote}/{branch}")
                argv = ["git", "worktree", "add", "-q", "-b", branch, d, f"{self.fl.remote}/{branch}" if on_remote else ref]
            code, _, err = sh(argv, cwd=self.fl.repo, timeout=300)
            if code:
                raise NeedsPM("git", f"cannot make the worktree {d}: {err[-300:]}", self.st["step"])
            setup = self.fl.f.get("setup")
            if setup:
                code, out, err = sh(["bash", "-lc", setup], cwd=d, timeout=1200)
                if code:
                    raise NeedsPM("setup", f"fleet.flow.setup failed in {d}: {(err or out)[-300:]}", self.st["step"])
        elif not branch:
            code, _, err = sh(["git", "checkout", "-q", "--detach", ref], cwd=d)
            if code:    # a checker left scratch files; they are its own, in its own detached copy
                sh(["git", "stash", "-q", "-u"], cwd=d)
                code, _, err = sh(["git", "checkout", "-q", "--detach", ref], cwd=d)
            if code:
                raise NeedsPM("git", f"cannot move {d} to {ref[:9]}: {err[-300:]}", self.st["step"])
        return d

    def holder(self, branch):
        """The worktree that has this branch checked out, or None."""
        path = None
        for line in (self.git("worktree", "list", "--porcelain") or "").splitlines():
            if line.startswith("worktree "):
                path = line[9:]
            elif line == f"branch refs/heads/{branch}":
                return path
        return None

    # ---- models
    def budget(self, c):
        _, txt, _ = sh([FLEET, "budget", "check", c["executor"], "--model", c["model"], "--json", "--cwd", self.fl.repo], timeout=60)
        try:
            d = json.loads(txt)
            # a hold for a rate limit is a stop; a hold for pace is only advice
            return "pace" if d.get("state") == "hold" and str(d.get("note")).startswith("ahead of pace") else d.get("state") or "ok"
        except ValueError:
            return "ok"

    def family(self, exe, model):
        c = {"executor": exe, "model": model}
        return self.fl.fc.family(self.fl.reg, c)

    def choices(self, role, avoid, unlike=None):
        """Models for this role, best first: what `fleet pick` says, then the configured list, then the fallback.
        Leaves out models in `avoid` and executors that are disabled or may not run the role."""
        fl, out = self.fl, []
        import fleetmodels
        fleetmodels.ensure(fl.reg, fl.fc.STATE_HOME)
        fl.reg = fl.fc.load_registry(fl.repo)       # a runner lives for hours: see what is offered now
        pinned = self.st.get("pins", {}).get({"engineer": "owner"}.get(role, role))
        if pinned:
            out.append(pinned)
        code, txt, _ = sh([FLEET, "pick", "--role", role, "--kind", self.st.get("kind") or "feature", "--ticket", self.t, "--cwd", fl.repo], timeout=60)
        try:
            p = json.loads(txt)
            if p.get("executor") and p.get("model"):
                out.append({"executor": p["executor"], "model": p["model"], "effort": p.get("effort")})
        except ValueError:
            pass
        c = (fl.reg.get("candidates") or {}).get(role) or {}
        out += [{"executor": x["executor"], "model": x["model"], "effort": x.get("effort")} for x in c.get(self.st.get("kind")) or c.get("*") or []]
        fb = (fl.reg.get("fallback") or {}).get(role)
        if fb:
            out.append({"executor": fb["executor"], "model": fb.get("model"), "effort": fb.get("effort")})
        allowed = ((fl.reg.get("roles") or {}).get(role) or {}).get("executors")
        seen, keep = set(), []
        for x in out:
            key = f"{x['executor']}:{x['model']}"
            if key in seen or key in avoid or ((fl.reg.get("executors") or {}).get(x["executor"]) or {}).get("disabled") \
                    or (allowed and x["executor"] not in allowed):
                continue
            seen.add(key)
            keep.append(x)
        if unlike:      # another vendor's eyes first; a pinned model keeps its place
            head = keep[:1] if pinned else []
            keep = head + sorted(keep[len(head):], key=lambda x: self.family(x["executor"], x["model"]) == unlike)
        return keep

    def spare(self, role, avoid, known):
        """The strongest model of each executor the role may use, for when no configured one has budget.
        Never one in `avoid`: a check stays with a model that did not build the ticket."""
        import fleetmodels
        fl, out = self.fl, []
        allowed = ((fl.reg.get("roles") or {}).get(role) or {}).get("executors")
        for exe, e in (fl.reg.get("executors") or {}).items():
            if e.get("disabled") or (allowed and exe not in allowed):
                continue
            for m in fleetmodels.ranked(fl.reg, fleetmodels.load(fl.fc.STATE_HOME), exe, "top")[:1]:
                if f"{exe}:{m}" not in avoid and f"{exe}:{m}" not in known:
                    out.append({"executor": exe, "model": m, "effort": None})
        return out

    def can_run(self, left, unlike=None, rather_not=()):
        """(models with budget now, best first; every model's state). "pace" is the pacer asking to slow down: such a
        model is a later choice, not a reason to stand still. For a second opinion another vendor slowed down still
        beats the builder's own with budget. `rather_not` is taken only when nothing else can run."""
        key = lambda x: f"{x['executor']}:{x['model']}"
        states = {key(x): self.budget(x) for x in left}
        can = [x for x in left if states[key(x)] in ("ok", "pace")]
        return sorted(can, key=lambda x: (key(x) in rather_not, unlike is not None and self.family(x["executor"], x["model"]) == unlike,
                                          states[key(x)] == "pace")), states

    def pin_note(self, step, role, c, avoid, rather_not, states):
        """Say why a session does not run on the model that the PM pinned for it. Silence looked like a lost setting."""
        pin = self.st.get("pins", {}).get({"engineer": "owner"}.get(role, role))
        key = f"{pin['executor']}:{pin['model']}" if pin else None
        if not pin or key == f"{c['executor']}:{c['model']}":
            return
        why = ("it built this ticket, or it was tried and did not finish" if key in avoid else
               "the other checker of this commit has it" if key in rather_not else
               f"its budget says {states[key]}" if states.get(key, "ok") != "ok" else
               "another vendor than the builder's goes first" if key in states else "it is switched off, or this role may not use it")
        text = f"{step}: pinned to {key}, runs on {name_of(c)}: {why}"
        if text != getattr(self, "pin_said", None):     # a full machine asks for the same session every minute
            self.pin_said = text
            self.say(text)
            self.fl.save(self.st, "pin_not_used", step=step, role=role, pin=key, model=name_of(c), why=why)

    def lane(self, step, role, brief, cwd, avoid=(), sandbox=None, accept=None, unlike=None, rather_not=(), or_top=False, renew=None):
        """Run one lane to a usable answer. A held budget, a rate limit or a crash moves to the next model;
        a full machine waits. `accept(message)` says what is wrong with an answer, or None. `or_top`: with every
        configured model out of budget, the strongest other one takes it. `renew()` makes the folder again when a
        session removed it."""
        n = len([x for x in os.listdir(os.path.join(self.pack, "flow")) if x.startswith(step)]) if os.path.isdir(os.path.join(self.pack, "flow")) else 0
        avoid, tried, broke, held_since, went_on, for_memory = set(avoid), [], [], None, False, 0
        while True:
            left = self.choices(role, avoid, unlike)
            if not left or len(tried) >= TRIES:
                raise NeedsPM("lane", f"no model finished the {step} step. Tried: {'; '.join(tried) or 'none is enabled for ' + role}", self.st["step"])
            can, states = self.can_run(left, unlike, rather_not)
            if not can and or_top:
                can, more = self.can_run(self.spare(role, avoid, states), unlike)
                states.update(more)
            if not can:
                if broke:       # waiting cannot repair a crash, and calling it a budget problem hides it
                    raise NeedsPM("crash", f"the {step} step failed, not for quota, and every other model is out of budget. Tried: {'; '.join(tried)}",
                                  self.st["step"])
                if not held_since:
                    self.say(f"{step}: every model is out of budget, waiting")
                    held_since = time.time()
                    self.st["held"] = {"step": step, "since": now(), "models": sorted(states)}
                    self.fl.save(self.st, "held", step=step, models=sorted(states))
                if time.time() - held_since > HELD_MAX:
                    raise NeedsPM("budget", f"no model has had budget for the {step} step for {HELD_MAX // 60} min: {', '.join(sorted(states))}", self.st["step"])
                time.sleep(300)
                continue
            held_since = None
            if self.st.pop("held", None):
                self.fl.save(self.st, "resumed", step=step)
            c = can[0]
            self.pin_note(step, role, c, avoid, rather_not, states)
            n += 1
            out = os.path.join(self.pack, "flow", f"{step}-{n}")
            os.makedirs(out, exist_ok=True)
            bp = os.path.join(out, "brief.md")
            with open(bp, "w") as f:
                f.write("<!-- fleet start file: one-owner flow -->\n" + brief)
            argv = [FLEET, c["executor"], "--model", c["model"], "--role", role, "--ticket", self.t, "--cwd", cwd, "--brief", bp, "--out", out]
            if sandbox:
                argv += ["--sandbox", sandbox]
            if c.get("effort"):
                argv += ["--effort", c["effort"]]
            env = dict(os.environ, FLEET_FLOW=self.t, FLEET_PACE_OK="1", FLEET_OWNER_MODEL=f"{c['executor']}:{c['model']}")
            if renew and not os.path.isdir(cwd):
                cwd = argv[argv.index("--cwd") + 1] = renew()
            before = self.work_in(cwd)
            rc, ran = self.run_lane(argv, cwd, out, env, lambda: self.started(role, c, step))
            res = self.fl.fc.read_json(os.path.join(out, "result.json"), {}) or {}
            msg = res.get("lastMessage") or ""
            mins = round((res.get("durationMs") or 0) / 60000, 1)
            if rc == 75 and not res.get("rateLimited") and not res.get("budget") and "at capacity" not in (res.get("error") or ""):
                if not ran:
                    n -= 1          # nothing ran: the next try takes the same folder
                    self.refused(step, res.get("error") or "the runner answered 75")
                elif res.get("memoryStop"):
                    for_memory += 1
                    self.log_row(role, c, "deferred", step, os.path.join(out, "result.json"), "stopped for memory")
                    self.fl.save(self.st, "memory_stop", step=step, model=name_of(c), browsers=res.get("browsers"))
                    self.say(f"{step}: stopped because the machine ran out of memory, starts again ({for_memory})")
                    if for_memory >= MEMORY_STOPS_MAX:
                        raise NeedsPM("memory", f"the {step} step was stopped {for_memory} times because this machine ran out of memory while its test "
                                      "browsers were open. Look at `fleet browsers` and `fleet resources`", self.st["step"])
                    if not brief.startswith(AFTER_MEMORY) and self.work_in(cwd) != before:
                        brief = AFTER_MEMORY + brief
                time.sleep(60)      # the machine or the slot is full: same model again
                continue
            bad = None if rc == 0 else (res.get("error") or res.get("status") or f"exit {rc}")
            if rc == 0 and accept:
                bad = accept(msg)
            self.st.setdefault("lanes", []).append({"step": step, "role": role, "model": name_of(c), "minutes": mins, "ok": not bad,
                                                    "usage": res.get("usage"), "out": out, "at": now()})
            self.fl.save(self.st, "lane", step=step, role=role, model=name_of(c), minutes=mins, ok=not bad, usage=res.get("usage"),
                         why=str(bad)[:300] if bad else None)
            if not bad:
                return c, msg, out
            self.say(f"{step}: {name_of(c)} did not finish: {str(bad)[:160]}")
            self.log_row(role, c, "lane_failed", step, os.path.join(out, "result.json"), str(bad)[:200])
            if res.get("status") == "timeout" and not went_on and self.work_in(cwd) != before:
                # Out of time is not out of ability: a finished build waited 38 min for another model (2026-12-23).
                # Once per step the same model takes its own work further.
                went_on = True
                brief = GO_ON.format(last=msg[-1500:] or "(none)") + brief
                self.say(f"{step}: out of time with work done, {name_of(c)} goes on")
                continue
            tried.append(f"{name_of(c)} ({str(bad)[:120]})")
            if not res.get("rateLimited"):
                broke.append(name_of(c))
            avoid.add(f"{c['executor']}:{c['model']}")

    def work_in(self, cwd):
        """What a session can change: the commit and the files. Equal before and after means it did nothing here."""
        return self.git("rev-parse", "HEAD", cwd=cwd), self.git("status", "--porcelain", cwd=cwd)

    def run_lane(self, argv, cwd, out, env, on_start):
        """(exit code, did a session start). The runner writes started.json once every gate has let it through.
        Only then is it a spawn: a row for a refused start counts as a running session and shuts the gate."""
        mark, ran = os.path.join(out, "started.json"), False
        with open(os.path.join(out, "lane.log"), "w") as lf:
            p = subprocess.Popen(argv, cwd=cwd, stdout=lf, stderr=subprocess.STDOUT, env=env)
            try:
                rc = None
                while rc is None:
                    pause(0.2)
                    rc = p.poll()
                    if not ran and (os.path.exists(mark) or rc not in (None, 75)):
                        ran = True
                        on_start()
            except BaseException:
                p.kill()
                raise
        return rc, ran

    def started(self, role, c, step):
        self.say(f"{step}: {name_of(c)}")
        self.log_row(role, c, "spawn", step)
        if self.st.pop("refused", None):
            self.fl.save(self.st, "started", step=step)

    def refused(self, step, why):
        """Once per wait, in the state: `flow show` and `flow wait` read it there."""
        why = re.sub(r"^NOT STARTED: ", "", str(why))[:300]
        if not self.st.get("refused"):
            self.say(f"{step}: not started, tries again every minute: {why}")
            self.st["refused"] = {"since": now(), "why": why}
            self.fl.save(self.st, "refused", step=step, why=why)

    def log_row(self, role, c, outcome, step, result=None, reason=None, extra=()):
        argv = [FLEET, "log", "add", "--ticket", self.t, "--role", role, "--kind", self.st.get("kind") or "feature", "--executor", c["executor"],
                "--model", c["model"], "--outcome", outcome, "--cwd", self.fl.repo, "--force", *extra]
        if reason or outcome == "spawn":
            argv += ["--reason", reason or f"flow: {step}"]
        if result and os.path.exists(result):
            argv += ["--from-result", result]
        code, _, err = sh(argv, timeout=60)
        if code:
            self.say(f"outcome log: {err[-160:]}")

    def plane(self, state):
        """Move the ticket on the board, through the same Plane MCP server. Never stops the flow."""
        if self.fl.f.get("plane") is False:
            return
        name = ((self.fl.cfg.get("plane") or {}).get("states") or {}).get(state) or \
            {"in_progress": "In Progress", "testing": "Testing", "rework": "Rework", "approved": "Approved"}[state]
        code, out, err = sh([FLEET, "plane", "workitem", json.dumps({"action": "update", "workitem_identifier": self.t, "state": name})], timeout=90)
        if code or '"error"' in out[:200].lower():
            self.say(f"Plane: could not set {name}: {(err or out)[-160:]}")

    # ---- steps
    def base(self):
        return self.st.get("base") or f"{self.fl.remote}/{self.fl.trunk}"

    def common(self, **kw):
        scfg = self.fl.fleet.get("size") or {}
        size = f"{scfg.get('ceiling_lines', 2000):,} code lines in {scfg.get('ceiling_files', 20)} files"
        return dict(ticket=self.t, pack=self.pack, base=self.base(), branch=self.st["branch"], fleet=FLEET, notes=self.notes(), size=size,
                    demo=self.demo_block(), previous="", **kw)

    def attack(self):
        text = self.ticket_text()
        mode = self.st.get("attack") or self.fl.f.get("attack") or "auto"
        self.st["risky"] = is_risky(text, self.fl.f.get("risk_rx") or RISK_RX)
        if mode == "no" or (mode == "auto" and not self.st["risky"]):
            return "build"
        # The attack runs on another vendor than the likely owner when one can run.
        owner = (self.choices("engineer", ()) or [{}])[0]
        mine = self.family(owner.get("executor"), owner.get("model"))
        ok = lambda m: None if re.search(r"(?m)^\W*MUST\b", m) else "no MUST section in the answer"
        c, msg, _ = self.lane("attack", "planner", fill("attack.md", **self.common()), self.fl.repo, sandbox="read-only", accept=ok, unlike=mine)
        with open(os.path.join(self.pack, "attack.md"), "w") as f:
            f.write(msg + "\n")
        self.log_row("planner", c, "done", "attack", os.path.join(self.st["lanes"][-1]["out"], "result.json"))
        ask = section(msg, "ASK")
        if ask:
            raise NeedsPM("ask", f"the attack asks: {ask[:1500]}", "build")
        return "build"

    def owner_lane(self, step, template, **kw):
        """The owner's session, until the branch is pushed, clean and, with a demo, has its picture pairs."""
        self.ticket_text()
        self.fetch()
        home = lambda: self.worktree(self.t, self.base(), self.st["branch"])
        wt = home()
        # A fix that was cut off left commits here. The next session may only have to push them, so the commit that
        # was checked is what the work must go past, not the one this session starts from.
        before = self.st.get("checked_head") or self.git("rev-parse", "HEAD", cwd=wt)
        if self.st.get("owner") and "owner" not in self.st.setdefault("pins", {}):
            self.st["pins"]["owner"] = self.st["owner"]     # the same model keeps the ticket
        slot = self.fl.take_slot(self.say)
        self.st["slot"] = slot
        try:
            for turn in range(3):
                wt = home()     # the session before may have removed it (2026-12-27, two tickets)
                dirty = self.git("status", "--porcelain", cwd=wt)
                previous = "An earlier session left work here: read `git log`, `git status` and `git diff` before you start." \
                    if dirty or self.git("rev-list", "--count", f"{self.base()}..HEAD", cwd=wt) not in ("0", None) else ""
                args = {**self.common(), "slot": slot or "none", "slot_has": self.fl.slot_has(slot), "previous": previous, **kw}
                c, msg, out = self.lane(step, "engineer", fill(template, **args), wt, renew=home)
                wt = self.holder(self.st["branch"]) or wt
                self.st["owner"] = {k: c.get(k) for k in ("executor", "model", "effort")}
                self.fetch()
                missing = self.missing(wt, before if step == "fix" else None)
                q = section(msg, "QUESTION")
                self.found(section(msg, "FOUND"))
                self.log_row("engineer", c, "pr_opened" if not missing else "blocked", step, os.path.join(out, "result.json"),
                             None if not missing else "; ".join(missing)[:200])
                if q:
                    # The answer goes back to the owner: a check of code that the answer changes wastes the one fix round.
                    done = "" if missing else f" The branch is complete. If your answer changes nothing in it, decide with --then check."
                    raise NeedsPM("question", f"the owner asks: {q[:1500]}{done}", step)
                if not missing or (step == "fix" and section(msg, "REFUTED") and not [m for m in missing if "no new commit" not in m]):
                    self.st["head"] = self.git("rev-parse", f"{self.fl.remote}/{self.st['branch']}")
                    return "check"
                self.say(f"{step}: not finished: {'; '.join(missing)}")
                template, kw = "finish.md", {**kw, "missing": "\n".join(f"- {m}" for m in missing)}
            raise NeedsPM("unfinished", f"three sessions did not finish the {step}: {'; '.join(missing)}", step)
        finally:
            self.fl.drop_slot(slot)

    def found(self, text):
        """Faults that belong to other tickets: kept, and handed to the PM when this one passes. They never stop it."""
        have = self.st.setdefault("found", [])
        for line in (text or "").splitlines():
            line = re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", line).strip()
            line = re.sub(r"(?i)^\[?(now|later)\]\W{0,2}\s*", lambda m: f"[{m.group(1).lower()}] ", line)    # section() eats a first "["
            at = place_of(line)
            twin = next((h for h in have if h == line[:400] or same_place(at, place_of(h))), None)
            if twin and (LATER_RX.match(line) or not LATER_RX.match(twin)):
                continue            # the builder and both checkers name the same line: once is enough
            if twin:
                have.remove(twin)   # what one of them calls today's fault is today's fault
            if line:
                have.append(line[:400])
                self.fl.fc.add_jsonl(self.fl.fc.state_file("followups", self.fl.project),
                                     {"ts": now(), "project": self.fl.project, "ticket": self.t, "found": line[:400]})

    def missing(self, wt, before=None):
        out = []
        remote = self.git("rev-parse", "--verify", "-q", f"refs/remotes/{self.fl.remote}/{self.st['branch']}")
        if os.path.isdir(wt):
            head = self.git("rev-parse", "HEAD", cwd=wt)
        else:       # removed by the session: what counts is its branch, and without one, what it pushed
            self.say(f"the session removed its worktree {wt}")
            head = self.git("rev-parse", "--verify", "-q", f"refs/heads/{self.st['branch']}") or remote
        if self.git("status", "--porcelain", "--untracked-files=no", cwd=wt):
            out.append("uncommitted changes in the worktree: commit them, or undo what is not wanted")
        if not remote:
            out.append(f"branch {self.st['branch']} is not pushed")
        elif head != remote:
            out.append(f"the worktree is at {str(head)[:9]} but {self.fl.remote}/{self.st['branch']} is at {remote[:9]}: push it")
        elif self.git("rev-list", "--count", f"{self.base()}..{remote}") == "0":
            out.append("the branch has no commit of its own")
        elif before and remote == before:
            out.append("no new commit since the check")
        if self.demo():
            pairs, half = demo_pairs(self.pack)
            if not pairs:
                out.append(f"no demo picture pairs in {self.pack}/demo-compare: the ticket cannot pass without them")
            elif half:
                out.append(f"demo pictures with one side missing: {', '.join(half)}")
        return out

    def build(self):
        self.plane("in_progress")
        return self.owner_lane("build", "owner.md")

    def fix(self):
        self.plane("rework")
        step = self.owner_lane("fix", "fix.md", report=self.st.get("report") or "(no report)", round_no=self.st.get("round", 1), ruling=self.ruling())
        self.st.pop("ruled", None)
        return step

    def ruling(self):
        """What the PM decided for this fix. The report does not hold it, so four of its rows were left out (2026-12-26)."""
        said = "\n".join(f"- {x}" for x in self.st.get("ruled") or [])
        return said and f"\nThe PM's ruling for this round. Every point of it is part of this round, also what the report does not name:\n{said}\n"

    def half(self, role, head, owner, other, result):
        """One half of the check, in its own process, so both halves run at once."""
        avoid = {owner}
        slot, early = None, []
        try:
            wt = self.worktree(f"check-{self.t}-{role}", head)
            slot = self.fl.take_slot(self.say) if role == "tester" else None
            args = self.common(half=role, head=head, slot=slot or "none", round="", app_line=APP_LINE if slot else "",
                               slot_line=f"- Slot: {slot}\n- The slot's own ports and database: {self.fl.slot_has(slot)}\n" if slot else "")
            args["work"] = fill(f"work-{role}.md", **args)
            if args["demo"]:
                args["demo"] = (f"\nThe approved demo: {self.demo()}. Open each case yourself, and the pairs in `{self.pack}/demo-compare/`. " +
                                ("Compare the running screen with the case directly, at both widths; do not trust the builder's pictures. " if role == "tester"
                                 else "Check that the code uses the shared components the case shows. ") +
                                "Every visible difference that rulings.md does not allow is a P2 with the tag demo.\n")
            if self.st.get("report") and self.st.get("checked_head"):
                args["round"] = "\n" + fill("recheck.md", old_head=self.st["checked_head"], report=self.st["report"], head=head)

            def ok(m):
                v, found, _ = parse_check(m)
                if not v or (v == "REWORK" and not found):
                    return "REWORK without a finding" if v else "no VERDICT line in the answer"
                why = app_unused(m) if slot else None
                if why:
                    early.append(m)     # another tester starts over, and what this one did find still counts
                return why
            c, msg, out = self.lane(f"check-{role}", role, fill("check.md", **args), wt, avoid=avoid, accept=ok, unlike=self.family(*owner.split(":", 1)),
                                    rather_not={other} if other else (), or_top=True)
            result.update(model=name_of(c), executor=c["executor"], model_id=c["model"], msg=msg, out=out, early=early)
        except NeedsPM as e:
            result.update(error=e.text, reason=e.reason)
        finally:
            self.fl.drop_slot(slot)

    def waits_of(self, reports):
        """Copy what the running halves wait for into the ticket's state, when it changed."""
        seen = [self.fl.fc.read_json(rp + ".wait", {}) or {} for rp in reports]
        new = {k: next((x[k] for x in seen if x.get(k)), None) for k in WAITS}
        if any(self.st.get(k) != new[k] for k in WAITS):
            for k in WAITS:
                self.st.pop(k, None)
                if new[k]:
                    self.st[k] = new[k]
            self.fl.save(self.st)

    def demo_stop(self):
        """The demo gate blocks whatever the checkers say, so it is asked before two of them are paid for."""
        import fleetjoint
        gate = fleetjoint.demo_gate(self.fl.fc, self.fl.cfg, self.fl.project, self.t)
        if gate:
            raise NeedsPM("demo", f"{gate[0]['text']}. No checker failed it. The pictures are missing: `fleet flow decide {self.t} --then build "
                                  f"--text \"take the pictures\"`. The ticket has no screen in that demo: write `Demo: none` in the ticket, in Plane "
                                  f"and in {os.path.join(self.pack, 'ticket.md')}, then decide with --then check", "check")

    def check(self):
        self.ticket_text()
        self.fetch()
        head = self.git("rev-parse", f"{self.fl.remote}/{self.st['branch']}")
        if not head:
            raise NeedsPM("git", f"{self.fl.remote}/{self.st['branch']} does not exist", "build")
        self.st["head"] = head
        self.demo_stop()
        self.plane("testing")
        o = self.st.get("owner") or {}
        owner = f"{o.get('executor')}:{o.get('model')}"
        # the model the reviewer will really get, budget included, so that the tester takes another one
        fam = self.family(*owner.split(":", 1))
        first = (self.can_run(self.choices("reviewer", {owner}, fam), fam)[0] or [{}])[0]
        reviewer = f"{first.get('executor')}:{first.get('model')}"
        kids = {}
        for role in ("reviewer", "tester"):
            rp = os.path.join(self.pack, f".half-{role}.json")
            for old in (rp, rp + ".wait"):
                if os.path.exists(old):
                    os.remove(old)
            pid = os.fork()
            if pid == 0:
                res, code = {}, 1
                try:
                    self.st["lanes"] = []
                    # a half never writes the ticket's own state: two would overwrite each other. It leaves what it waits for
                    # in a file, and the parent puts that in the state, where `flow show` and `flow wait` look.
                    def half_save(st, event=None, **d):
                        with open(f"{rp}.wait.new", "w") as f:
                            json.dump({k: st[k] for k in WAITS if st.get(k)}, f)
                        os.replace(f"{rp}.wait.new", f"{rp}.wait")
                        if event:
                            self.fl.fc.add_jsonl(self.fl.log_path, {"ts": now(), "project": self.fl.project, "ticket": self.t, "event": event, **d})
                    self.fl.save = half_save
                    self.half(role, head, owner, reviewer if role == "tester" else None, res)
                    res["lanes"] = self.st["lanes"]
                    code = 0
                except BaseException as e:      # the parent must always learn why
                    res["error"] = f"{type(e).__name__}: {e}"
                finally:
                    with open(rp, "w") as f:
                        json.dump(res, f)
                    os._exit(code)
            kids[role] = (pid, rp)
        halves, nap = {}, 0.05
        while len(halves) < len(kids):
            for role, (pid, rp) in kids.items():
                if role not in halves and os.waitpid(pid, os.WNOHANG)[0]:
                    halves[role] = self.fl.fc.read_json(rp, {"error": "the check process died"})
            self.waits_of([rp for role, (_, rp) in kids.items() if role not in halves])
            if len(halves) < len(kids):
                pause(nap)
                nap = min(nap * 1.5, 5)
        for role in kids:
            self.st.setdefault("lanes", []).extend(halves[role].get("lanes") or [])
        for role, r in halves.items():
            if r.get("error"):
                raise NeedsPM(r.get("reason") or "lane", f"{role}: {r['error']}", "check")
        import fleetjoint
        import fleetrework
        for role, r in halves.items():
            verdict, found, loose = parse_check(r["msg"])
            self.found(section(r["msg"], "OLDER"))
            for m in r.get("early") or []:
                found += [f for f in parse_check(m)[1] if f not in found]
                self.found(section(m, "OLDER"))
            argv = [self.t, "--role", role, "--head", head, "--cwd", self.fl.repo, "--executor", r["executor"], "--model", r["model_id"]]
            argv += [x for f in found for x in ("--finding", f)] if found else ["--pass"]
            code = fleetrework.run_verdict(argv)
            extra = ["--cause", "missed"] if code == 3 else []
            self.log_row(role, {"executor": r["executor"], "model": r["model_id"]}, "verify_fail" if code == 3 else "verify_pass", "check",
                         os.path.join(r["out"], "result.json"), "blocking findings" if code == 3 else None, extra)
            if loose:
                self.say(f"{role}: {len(loose)} finding(s) had no tag and count as `diff`")
        rc = fleetjoint.run_merge(self.fl.fc, self.fl.cfg, self.fl.project, self.t, head, False, quiet=True, cwd=self.fl.repo)
        self.st.update(report=os.path.join(self.pack, f"joint-{head[:7]}.md"), checked_head=head)
        if rc == 0:
            return "passed"
        self.st["blocking"] = self.open_findings(head)
        if not self.st["blocking"]:
            self.demo_stop()            # both passed and only the gate blocks: that is no failed check
        self.st["round"] = self.st.get("round", 0) + 1
        self.say(f"check: round {self.st['round']}, {len(self.st['blocking'])} blocking, {self.st['report']}")
        if self.st["round"] >= 2:
            raise NeedsPM("design", f"check {self.st['round']} failed too: {self.st['report']}. Do not send one more line fix. Read the causes. "
                                    f"Then either write the states and a closed list of cases (`fleet flow decide {self.t} --text \"...\"`), "
                                    f"or let the small ones go as follow-ups (`fleet flow accept {self.t} --text \"why\"`)", "fix")
        return "fix"

    def open_findings(self, head):
        import fleetjoint
        rows = [r for r in self.fl.fc.read_jsonl(self.fl.fc.state_file("verdict", self.fl.project))
                if r.get("ticket") == self.t and fleetjoint.same_head(r.get("head"), head)]
        return [f for f in fleetjoint.merge_findings({r["role"]: r for r in rows}) if f["blocking"]]

    def go(self):
        st = self.st
        if not self.fl.take(f"flow-{self.fl.project}-{self.t}"):
            print(f"{self.t} already runs")
            return 0
        st.update(self.fl.load(self.t) or {})       # a ruling may have landed since this process read the state
        st["pid"] = os.getpid()
        try:
            if st["step"] == "queued":
                st["step"] = st.pop("enter", None) or "attack"
                st.setdefault("started", now())
            while st["step"] in ("attack", "build", "check", "fix"):
                self.fl.save(st, "step", step=st["step"])
                self.say(st["step"])
                try:
                    st["step"] = getattr(self, st["step"])()
                except NeedsPM as e:
                    st["waiting"] = {"reason": e.reason, "text": e.text, "resume": e.resume, "since": now(), "told": False}
                    st["step"] = "needs_pm"
            if st["step"] == "passed":
                st["passed"] = now()
                st["waiting"] = {"reason": "passed", "text": f"passed at {st['head'][:9]}: fleet land {self.t}{to_file(st)}", "since": now(), "told": False}
                self.plane("approved")
            st.pop("pid", None)
            self.fl.save(st, st["step"], **{k: v for k, v in (st.get("waiting") or {}).items() if k in ("reason", "text")})
            self.say(f"{st['step']}: {(st.get('waiting') or {}).get('text', '')[:300]}")
        except Exception as e:
            st.pop("pid", None)
            st["waiting"] = {"reason": "crash", "text": f"fleet flow crashed in {st['step']}: {type(e).__name__}: {e}", "resume": st["step"],
                             "since": now(), "told": False}
            st["step"] = "needs_pm"
            self.fl.save(st, "crash", text=st["waiting"]["text"])
            raise
        finally:
            self.fl.drop(f"flow-{self.fl.project}-{self.t}")
        return 0


# ---------------------------------------------------------------- dispatcher
def parallel(fl):
    n = fl.f.get("parallel") or fl.fleet.get("parallel_workers") or 3
    slots = len(fl.slots())
    return max(1, min(int(n), slots) if slots else int(n))


def spawn_detached(argv, log, cwd):
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "a") as f:
        return subprocess.Popen(argv, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True).pid


def ensure_serving(fl):
    lock = os.path.join(fl.locks, f"flow-serve-{fl.project}", "pid")
    try:
        if alive(open(lock).read()):
            return False
    except OSError:
        pass
    spawn_detached([sys.executable, os.path.abspath(__file__), "serve", "--cwd", fl.repo],
                   os.path.join(fl.fc.STATE_HOME, "flow-logs", f"{fl.project}.log"), fl.repo)
    return True


def running(fl, states):
    return [s for s in states if s.get("pid") and alive(s["pid"])]


def owner_list(fl):
    """The owner's order: the ticket ids that start a line of the list file, top first."""
    p = os.path.expanduser(fl.f.get("list_file") or os.path.join(fl.fc.STATE_HOME, "flow", f"{fl.project}-list.md"))
    try:
        with open(p) as f:
            ids = [m.group(1).upper() for m in (re.match(r"\s*(?:[-*]|\d+[.)])?\s*(?:\[.\]\s*)?([A-Za-z][A-Za-z0-9]*-\d+)\b", x) for x in f) if m]
    except OSError:
        return []
    return list(dict.fromkeys(ids))


def next_up(queue, listed):
    """The queue in the order it starts: what blocks the others (`--first`), work already begun, the owner's list from
    the top, then everything else. Without a list: as it was queued."""
    if not listed:
        return queue
    at = {t: i for i, t in enumerate(listed)}
    return sorted(queue, key=lambda s: (0 if s.get("first") else 1 if s.get("lanes") else 2 if s["ticket"] in at else 3,
                                        at.get(s["ticket"], 0), s.get("order") or 0))


def list_line(fl, states):
    """Where the owner's list stands, or None without one."""
    listed = owner_list(fl)
    if not listed:
        return None
    step = {s["ticket"]: s["step"] for s in states}
    is_in = lambda *w: [t for t in listed if step.get(t) in w]
    todo = [t for t in listed if step.get(t) in (None, "stopped")]
    beside = [s["ticket"] for s in states if s["ticket"] not in listed and s["step"] not in ("landed", "stopped")]
    return (f"the owner's list: {len(is_in('landed'))} of {len(listed)} landed · {len(is_in('passed'))} passed · "
            f"{len(is_in(*OPEN_STEPS[1:]))} in work · {len(is_in('queued'))} queued · {len(is_in('needs_pm'))} need the PM"
            + (f" · not queued: {', '.join(todo[:12])}{' ...' if len(todo) > 12 else ''}" if todo else "")
            + (f" · beside the list: {', '.join(beside)}" if beside else ""))


def found_report(fl):
    """The faults kept for later, by folder, the most seen first."""
    by = {}
    for x in fl.fc.read_jsonl(fl.fc.state_file("followups", fl.project)):
        if x.get("found") and LATER_RX.match(x["found"]):
            m = re.search(r"((?:[\w.-]+/){1,3})", x["found"])
            by.setdefault(m.group(1).rstrip("/") if m else "(no path)", []).append(x)
    if not by:
        return "nothing is kept for later"
    out = []
    for k, v in sorted(by.items(), key=lambda kv: -len(kv[1])):
        out.append(f"{k}: {len(v)} from {len({x['ticket'] for x in v})} ticket(s)")
        out += [f"  {x['ts'][:10]} {x['ticket']} {LATER_RX.sub('', x['found'])}" for x in v]
    return "\n".join(out)


def serve(fl):
    """Start queued tickets in order while there is room. Ends when nothing is queued or running."""
    name = f"flow-serve-{fl.project}"
    if not fl.take(name):
        return 0
    kids = {}
    try:
        while True:
            for t, p in list(kids.items()):
                if p.poll() is not None:
                    kids.pop(t)
            fl.reread()             # it lives for days: a changed `parallel` counts from the next round
            states = fl.all()
            live = {s["ticket"] for s in running(fl, states)} | set(kids)
            for s in states:        # a runner that died (reboot, kill) goes back to its step
                if s["step"] in OPEN_STEPS and s["step"] != "queued" and s["ticket"] not in live:
                    s.update(enter=s["step"], step="queued")
                    s.pop("pid", None)
                    fl.save(s, "requeued", text="its runner had died")
            queue = next_up([s for s in fl.all() if s["step"] == "queued" and s["ticket"] not in live], owner_list(fl))
            if not queue and not live:
                return 0
            for s in queue[:max(0, parallel(fl) - len(live))]:
                log = open(os.path.join(fl.pack(s["ticket"]), "flow.log"), "a")
                kids[s["ticket"]] = subprocess.Popen([sys.executable, os.path.abspath(__file__), "run", s["ticket"], "--cwd", fl.repo],
                                                     cwd=fl.repo, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
                time.sleep(5)
            time.sleep(10)
    finally:
        fl.drop(name)


# ---------------------------------------------------------------- the PM's commands
def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:40].strip("-")


def start(fl, tickets, a):
    order = max([s.get("order") or 0 for s in fl.all()] or [0])
    pins = {k: spec_of(v) for k, v in (("owner", a.owner), ("tester", a.tester), ("reviewer", a.reviewer)) if v}
    for a_role, b_role in (("reviewer", "tester"), ("owner", "reviewer"), ("owner", "tester")):
        x, y = pins.get(a_role), pins.get(b_role)
        if x and y and (x["executor"], x["model"]) == (y["executor"], y["model"]):
            print(f"note: {a_role} and {b_role} are pinned to the same model. The {b_role} gets another one"
                  + (" while one has budget: two models look at each commit" if a_role == "reviewer" else ": nobody checks their own work"))
    for t in tickets:
        old = fl.load(t)
        if old and old["step"] not in ("stopped", "landed"):
            print(f"{t}: already in the flow, step {old['step']}")
            continue
        order += 1
        first = min([s.get("order") or 0 for s in fl.all() if s["step"] == "queued"] or [order]) - 1 if a.first else order
        st = {"ticket": t, "project": fl.project, "step": "queued", "order": first, "added": now(), "kind": a.kind or "feature",
              "branch": a.branch or (fl.f.get("branch") or "feat/{ticket}").replace("{ticket}", t), "pins": pins, "round": 0}
        if old and old["step"] == "stopped":        # a restart, not a new ticket: its time and cost so far count
            st.update({k: old[k] for k in ("added", "started", "lanes", "found") if old.get(k)})
        if a.base:
            st["base"] = a.base
        if a.first:
            st["first"] = True
        if a.attack:
            st["attack"] = a.attack
        if a.enter:
            st["enter"] = a.enter
        fl.save(st, "queued", branch=st["branch"])
        print(f"{t}: queued on {st['branch']}")
    if ensure_serving(fl):
        print(f"dispatcher started, up to {parallel(fl)} at once. Next: fleet flow wait")
    return 0


def newest_child_min(pid):
    """Minutes since the newest process under `pid` started, or None without one (always None on Windows)."""
    import fleetproc
    kids, ages, todo = {}, [], [int(pid)]
    for p in fleetproc.processes():
        kids.setdefault(p["ppid"], []).append(p)
    while todo:
        at = todo.pop()
        for p in kids.pop(at, []) if at != os.getpid() else []:     # not our own: the `ps` above is one
            ages.append(p["age_s"])
            todo.append(p["pid"])
    return int(min(ages) // 60) if ages else None


def quiet_lanes(pack):
    """[(folder, minutes)] of a ticket's live sessions that have sent no event and started no process for QUIET_MIN.
    Most are one long command. Some are a session that will never end, and only somebody who looks can tell.
    Events alone are not enough: some CLIs write none while an earlier command, such as a web server, stays open."""
    out = []
    for d in sorted(glob.glob(os.path.join(pack, "flow", "*"))):
        if os.path.exists(os.path.join(d, "result.json")) or not os.path.exists(os.path.join(d, "started.json")):
            continue
        try:
            with open(os.path.join(d, "started.json")) as f:
                pid = json.load(f).get("pid")
            seen = max(os.path.getmtime(p) for p in (os.path.join(d, "started.json"), os.path.join(d, "events.jsonl")) if os.path.exists(p))
        except (OSError, ValueError):
            continue
        mins = int((time.time() - seen) / 60)
        if mins >= QUIET_MIN and pid and alive(pid):
            child = newest_child_min(pid)
            mins = mins if child is None else min(mins, child)
            if mins >= QUIET_MIN:
                out.append((d, mins))
    return out


def refused_long(fl, s):
    """No session could start for REFUSED_MIN, for the machine or for budget, and the PM has not heard of this wait yet."""
    r = s.get("refused") or s.get("held")
    if not r or time.time() - calendar.timegm(time.strptime(r["since"][:19], "%Y-%m-%dT%H:%M:%S")) < REFUSED_MIN * 60:
        return False
    try:
        with open(os.path.join(fl.pack(s["ticket"]), "flow", "refused-told")) as f:
            return f.read() != r["since"]
    except OSError:
        return True


def line(s, fl=None):
    lanes = s.get("lanes") or []
    mins = sum(x.get("minutes") or 0 for x in lanes)
    w = s.get("waiting") or {}
    tail = f" · {w.get('reason')}: {w.get('text')}" if s["step"] in WAIT_STEPS and w else ""
    if s.get("held") and s["step"] in OPEN_STEPS:
        tail += f" · WAITING FOR BUDGET since {s['held']['since'][11:16]}Z: {', '.join(s['held']['models'])}"
    if s.get("refused") and s["step"] in OPEN_STEPS and s["step"] != "queued":
        tail += f" · NOT STARTED since {s['refused']['since'][11:16]}Z: {s['refused']['why']}"
    if fl and s["step"] in OPEN_STEPS:
        tail += "".join(f" · QUIET for {m} min: {os.path.basename(d)}" for d, m in quiet_lanes(fl.pack(s["ticket"])))
    return (f"{s['ticket']} · {s['step']} · round {s.get('round', 0)} · {len(lanes)} session(s), {mins:.0f} min"
            + (f" · owner {name_of(s['owner'])}" if s.get("owner") else "") + tail)


def intake_line(fl):
    """One line when the project's error feeds were not read for a day, else ''."""
    import fleetintake
    return fleetintake.due(fl.cfg, fl.fc.STATE_HOME, fl.fc.project_of(fl.repo)) or ""


def wait(fl, timeout):
    code = wait_for_event(fl, timeout)
    if intake_line(fl):
        print(intake_line(fl))
    return code


def wait_for_event(fl, timeout):
    end = time.time() + timeout
    while True:
        states = fl.all()
        due = [s for s in states if s["step"] in WAIT_STEPS and not (s.get("waiting") or {}).get("told")]
        if due:
            for s in due:
                print(line(s))
                s.setdefault("waiting", {})["told"] = True      # one odd state must not silence every ticket
                fl.save(s)
            return 0
        quiet = [(s, d) for s in states if s["step"] in OPEN_STEPS for d, _ in quiet_lanes(fl.pack(s["ticket"])) if not os.path.exists(os.path.join(d, "quiet-told"))]
        if quiet:       # once per session; the mark is a file, because the runner owns the state
            for s, d in quiet:
                open(os.path.join(d, "quiet-told"), "w").close()
                print(f"{line(s, fl)}\n  Look at {d}: the last events and the processes. A long command is fine. If it hangs: "
                      f"fleet flow stop {s['ticket']}, then start it again with --from.")
            return 0
        shut = [s for s in states if s["step"] in OPEN_STEPS and s["step"] != "queued" and refused_long(fl, s)]
        if shut:
            for s in shut:
                with open(os.path.join(fl.pack(s["ticket"]), "flow", "refused-told"), "w") as f:
                    f.write((s.get("refused") or s["held"])["since"])
                print(f"{line(s)}\n  It keeps trying. Compare with `fleet status`: "
                      + ("when the machine has room and nothing runs, the gate is wrong." if s.get("refused") else
                         "when a model that this role may use has budget, stop the ticket and start it again with --from."))
            return 0
        if not [s for s in states if s["step"] in OPEN_STEPS]:
            print("nothing is queued or running" + (f"\n{list_line(fl, states)}" if owner_list(fl) else ""))
            return 4
        ensure_serving(fl)
        if time.time() >= end:
            print("still working: " + "; ".join(f"{s['ticket']} {s['step']}" for s in states if s["step"] in OPEN_STEPS))
            return 5
        time.sleep(10)


def add_ruling(fl, t, text):
    p = os.path.join(fl.pack(t), "rulings.md")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a") as f:
        f.write(f"- {now()[:16]}Z PM: {text.strip()}\n")


def decide(fl, t, text, then):
    lock = f"flow-{fl.project}-{t}"         # the runner's own lock: a queued ticket cannot start under this change
    if not fl.take(lock):
        print(f"{t}: a session works on it now. fleet flow stop {t} first", file=sys.stderr)
        return 2
    try:
        return decide_locked(fl, t, text, then)
    finally:
        fl.drop(lock)


def decide_locked(fl, t, text, then):
    st = fl.load(t)
    if not st or st["step"] not in ("needs_pm", "stopped", "passed", "queued"):
        print(f"{t}: nothing to decide (step {st['step'] if st else 'none'})", file=sys.stderr)
        return 2
    add_ruling(fl, t, text)
    nxt = then or (st.get("waiting") or {}).get("resume") or st.get("enter") or ("attack" if st["step"] == "queued" else "build")
    st.update(step="queued", enter=nxt)
    st.pop("waiting", None)
    if nxt == "fix":
        st.setdefault("ruled", []).append(text.strip())     # kept until a fix is finished: a question may stop it in between
    fl.save(st, "decided", text=text, then=nxt)
    ensure_serving(fl)
    print(f"{t}: ruling saved, goes on with {nxt}")
    return 0


def accept(fl, t, text, harmless=(), allowed_by=None):
    st = fl.load(t)
    if st and st["step"] == "needs_pm" and (st.get("waiting") or {}).get("reason") == "demo":
        print(f"{t}: REFUSED. {st['waiting']['text']}", file=sys.stderr)
        return 3
    if not st or st["step"] != "needs_pm" or not st.get("blocking") or st.get("checked_head") != st.get("head"):
        print(f"{t}: there is no failed check to accept (step {st['step'] if st else 'none'})", file=sys.stderr)
        return 2
    words = {n: serious_words(f) for n, f in enumerate(st["blocking"], 1)}
    odd = [n for n in harmless if not words.get(n)]
    if odd:
        print(f"{t}: --not-serious {', '.join(map(str, odd))}: no finding with that number was refused for a word. Run accept without it to see the numbers", file=sys.stderr)
        return 2
    why = cannot_accept(st["blocking"], harmless)
    if why:
        print(f"{t}: REFUSED. {why}\nA real one is fixed before the merge: fleet flow decide {t} --text \"<states and closed case list>\"", file=sys.stderr)
        if not any(never_accept(f) for f in st["blocking"]):
            print(f"Only a word, and the finding is small and harmless: fleet flow accept {t} --text \"<why it is harmless>\" --not-serious <numbers> "
                  f"--allowed-by <who>. It is kept, and the owner hears of it.", file=sys.stderr)
        return 3
    import fleetjoint
    import fleetrework
    for role in sorted({r for f in st["blocking"] for r in f["found_by"]}):
        fleetrework.run_verdict([t, "--role", role, "--head", st["head"], "--cwd", fl.repo, "--pass", "--ruling", f"follow-ups: {text}"])
    for f in st["blocking"]:
        fl.fc.add_jsonl(fl.fc.state_file("followups", fl.project), {"ts": now(), "project": fl.project, "ticket": t, "head": st["head"], "accepted": text,
                                                                  **{k: f.get(k) for k in ("sev", "tag", "ref", "text")}})
    if fleetjoint.run_merge(fl.fc, fl.cfg, fl.project, t, st["head"], False, quiet=True, cwd=fl.repo) != 0:
        print(f"{t}: the check still blocks: {st.get('report')}", file=sys.stderr)
        return 3
    add_ruling(fl, t, f"accepted {len(st['blocking'])} open finding(s) as follow-ups: {text}"
               + (f" (not serious, allowed by {allowed_by}: {', '.join(map(str, harmless))})" if harmless else ""))
    for n in harmless:
        f = st["blocking"][n - 1]
        fl.fc.add_jsonl(fl.fc.state_file("overrides", fl.project), {"ts": now(), "project": fl.project, "ticket": t, "head": st["head"], "why": text,
                                                                   "allowed_by": allowed_by, "words": words[n], **{k: f.get(k) for k in ("sev", "tag", "ref", "text")}})
    st.update(step="passed", passed=now(), waiting={"reason": "passed", "text": f"accepted by the PM: fleet land {t}{to_file(st)}", "since": now(), "told": True})
    fl.save(st, "accepted", text=text, findings=len(st["blocking"]), **({"not_serious": list(harmless), "allowed_by": allowed_by} if harmless else {}))
    print(f"{t}: passed. {len(st['blocking'])} follow-up(s) to file:")
    for f in st["blocking"]:
        print(f"  {f['sev']} {f['text']}")
    if harmless:
        print(f"{len(harmless)} of them only after --not-serious. Name each one in the next report to the owner: fleet flow overrides")
    return 0


def overrides_report(fl, since=None):
    """Every finding that was let go although it names money, stock, data or access."""
    rows = [r for r in fl.fc.read_jsonl(fl.fc.state_file("overrides", fl.project)) if not since or r.get("ts", "") >= since]
    return "\n".join([f"{len(rows)} finding(s) accepted with --not-serious · {fl.project}"]
                     + [f"  {r['ts'][:16]}Z {r['ticket']} {r['sev']} allowed by {r['allowed_by']}: {r['why']}\n    the finding: {r['text']}" for r in rows])


def stop(fl, t, text):
    st = fl.load(t)
    if not st:
        print(f"{t}: not in the flow", file=sys.stderr)
        return 2
    pid = st.get("pid")
    if pid and alive(pid):
        try:
            os.killpg(os.getpgid(int(pid)), signal.SIGTERM)     # the runner and its lanes share one group
        except OSError:
            pass
    st.update(step="stopped")
    st.pop("pid", None)
    st.pop("waiting", None)
    fl.save(st, "stopped", text=text)
    print(f"{t}: stopped. Its branch {st['branch']} and worktree stay.")
    return 0


def median(v):
    v = sorted(v)
    return None if not v else v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2


def hours(a, b):
    p = lambda s: time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ"))
    return (p(b) - p(a)) / 3600


def stats(fl, since=None):
    rows = [s for s in fl.all() if not since or (s.get("added") or "") >= since]
    done = [s for s in rows if s["step"] == "landed"]
    out = [f"one-owner flow · {fl.project} · {len(rows)} ticket(s), {len(done)} landed"]
    f = lambda v, u="": "-" if v is None else f"{v:.1f}{u}"
    if done:
        out.append(f"  median per landed ticket: {f(median([len(s.get('lanes') or []) for s in done]))} sessions · "
                   f"{f(median([sum(x.get('minutes') or 0 for x in s.get('lanes') or []) / 60 for s in done]), ' h')} agent time · "
                   f"{f(median([hours(s['started'], s['landed']) for s in done if s.get('started') and s.get('landed')]), ' h')} start to merge")
        r = [s.get("round", 0) for s in done]
        days = {}
        for s in done:
            d = time.strftime("%m-%d", time.localtime(calendar.timegm(time.strptime(s["landed"][:19], "%Y-%m-%dT%H:%M:%S")))) if s.get("landed") else "?"
            days[d] = days.get(d, 0) + 1
        out.append("  landed per day: " + " · ".join(f"{d} {n}" for d, n in sorted(days.items())[-7:]))
        out.append(f"  failed checks: none on {r.count(0)}, one on {r.count(1)}, more on {len([x for x in r if x > 1])}")
    pm = [r for r in fl.fc.read_jsonl(fl.log_path) if r.get("event") == "needs_pm" and (not since or r.get("ts", "") >= since)]
    if pm:
        by = {}
        for r in pm:
            by[r.get("reason")] = by.get(r.get("reason"), 0) + 1
        out.append("  stops for the PM: " + ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda kv: -kv[1])))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fleet flow")
    ap.add_argument("action", choices=["start", "wait", "show", "decide", "accept", "overrides", "stop", "stats", "found", "run", "serve", "selftest"])
    ap.add_argument("tickets", nargs="*")
    ap.add_argument("--cwd")
    ap.add_argument("--first", action="store_true", help="start: ahead of everything that is queued")
    ap.add_argument("--branch")
    ap.add_argument("--base")
    ap.add_argument("--kind")
    ap.add_argument("--attack", choices=["auto", "yes", "no"])
    ap.add_argument("--owner")
    ap.add_argument("--tester")
    ap.add_argument("--reviewer")
    ap.add_argument("--from", dest="enter", choices=["attack", "build", "check"])
    ap.add_argument("--text")
    ap.add_argument("--not-serious", help="accept: the numbers of the findings that were refused only for a word, 1,3")
    ap.add_argument("--allowed-by", help="accept: who read them and allowed it")
    ap.add_argument("--then", choices=["attack", "build", "check", "fix"])
    ap.add_argument("--timeout", type=float, default=3300)
    ap.add_argument("--since")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.action == "selftest":
        return run_selftest()
    fl = Flow(a.cwd)
    tickets = [t.strip().upper() for t in a.tickets]
    for t in tickets:
        if not fl.fc.TICKET_RE.fullmatch(t):
            ap.error(f"{t} is not a ticket id")
    if a.action == "stop" and not tickets:
        ap.error("flow stop needs at least one ticket")
    if a.first and len(tickets) != 1:
        ap.error("--first goes with one ticket")
    if a.action in ("decide", "accept", "run") and len(tickets) != 1:
        ap.error(f"flow {a.action} takes one ticket")
    if a.action in ("decide", "accept") and not (a.text or "").strip():
        ap.error(f"flow {a.action} needs --text")
    if (a.not_serious or a.allowed_by) and a.action != "accept":
        ap.error("--not-serious and --allowed-by go with flow accept")
    if bool((a.not_serious or "").strip()) != bool((a.allowed_by or "").strip()):
        ap.error("--not-serious and --allowed-by go together: the numbers, and who allowed it")
    if a.not_serious and not re.fullmatch(r"\s*[1-9]\d*(\s*,\s*[1-9]\d*)*\s*", a.not_serious):
        ap.error("--not-serious takes the numbers that the refusal printed, like 1,3")
    if a.action == "start":
        if not tickets:
            ap.error("flow start needs at least one ticket")
        if a.branch and len(tickets) > 1:
            ap.error("--branch goes with one ticket")
        return start(fl, tickets, a)
    if a.action == "serve":
        return serve(fl)
    if a.action == "run":
        return Run(fl, tickets[0]).go()
    if a.action == "wait":
        return wait(fl, a.timeout)
    if a.action == "decide":
        return decide(fl, tickets[0], a.text, a.then)
    if a.action == "accept":
        return accept(fl, tickets[0], a.text, sorted({int(n) for n in (a.not_serious or "").split(",") if n.strip()}), (a.allowed_by or "").strip() or None)
    if a.action == "overrides":
        print(overrides_report(fl, a.since))
        return 0
    if a.action == "stop":
        return max([stop(fl, t, a.text) for t in tickets])
    if a.action == "stats":
        print(stats(fl, a.since))
        return 0
    if a.action == "found":
        print(found_report(fl))
        return 0
    states = [s for s in (fl.all() if not tickets else [fl.load(t) for t in tickets]) if s]
    if a.json:
        print(json.dumps(states, indent=2, ensure_ascii=False))
        return 0
    if not tickets and list_line(fl, states):
        print(list_line(fl, states))
    if not tickets and intake_line(fl):
        print(intake_line(fl))
    if not states:
        print("no ticket is in the flow")
        return 0
    for s in states if tickets else [s for s in states if s["step"] not in ("landed", "stopped")]:
        print(line(s, fl))
        if tickets:
            for x in s.get("lanes") or []:
                print(f"  {x['at'][5:16]} {x['step']:<15} {x['model']:<34} {x['minutes']:>6} min {'' if x['ok'] else 'FAILED '}{x['out']}")
    return 0


# ---------------------------------------------------------------- selftest
def run_selftest():
    ok = [True]

    def check(name, got, want):
        ok[0] &= got == want
        print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
    selftest(check)
    print("selftest passed" if ok[0] else "selftest FAILED")
    return 0 if ok[0] else 1


FAKE_FLEET = r'''#!/usr/bin/env python3
"""A stand-in for the `fleet` command: lanes answer from a script, everything else says ok."""
import json, os, re, subprocess, sys
a = sys.argv[1:]
home = os.environ["PLANE_FLEET_HOME"]
opt = lambda k: a[a.index(k) + 1] if k in a else None
if a[0] == "pick":
    print("{}"); sys.exit(0)
if a[:2] == ["budget", "check"]:
    f = os.path.join(home, "held-" + a[2])
    w = (open(f).read() or "stop") if os.path.exists(f) else "ok"
    print(json.dumps({"state": "hold", "note": "ahead of pace (35% allowed now)"} if w == "pace" else {"state": w})); sys.exit(0)
if a[:2] == ["plane", "workitem"] and json.loads(a[2])["action"] == "body" and os.path.exists(os.path.join(home, "plane-body.json")):
    print(open(os.path.join(home, "plane-body.json")).read()); sys.exit(0)
if a[0] in ("slot", "log", "plane", "slot-template"):
    open(os.path.join(home, "calls.txt"), "a").write(" ".join(a) + "\n"); sys.exit(0)
out, cwd, role, brief = opt("--out"), opt("--cwd"), opt("--role"), open(opt("--brief")).read()
step = os.path.basename(out).rsplit("-", 1)[0]
open(os.path.join(home, "lanes.txt"), "a").write(f"{step} {a[0]}:{opt('--model')} flow={os.environ.get('FLEET_FLOW')}\n")
plan = json.load(open(os.path.join(home, "plan.json")))
acts = plan.get(step) or [{}]
nfile = os.path.join(home, "n-" + step)
n = int(open(nfile).read()) if os.path.exists(nfile) else 0
open(nfile, "w").write(str(n + 1))
act = acts[min(n, len(acts) - 1)]
for f in act.get("write") or []:
    p = os.path.join(cwd, f) if not f.startswith("/") else f
    os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "a").write(f"{step} {n}\n")
if act.get("commit"):
    g = lambda *x: subprocess.run(["git", *x], cwd=cwd, check=True, capture_output=True)
    open(os.path.join(cwd, "code.txt"), "a").write(f"{step} {n}\n"); g("add", "-A"); g("commit", "-qm", step)
    if act.get("push", True): g("push", "-q", "origin", "HEAD")
if act.get("push_only"):
    subprocess.run(["git", "push", "-q", "origin", "HEAD"], cwd=cwd, check=True, capture_output=True)
if act.get("remove"):
    b, repo = [subprocess.run(["git", "rev-parse", *x], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
               for x in (["--abbrev-ref", "HEAD"], ["--path-format=absolute", "--git-common-dir"])]
    g = lambda *x: subprocess.run(["git", *x], cwd=os.path.dirname(repo), check=True, capture_output=True)
    g("worktree", "remove", "--force", cwd)
    if act["remove"] == "branch": g("branch", "-D", b)
rc = act.get("rc", 0)
if rc != 75 or act.get("memory"):
    open(os.path.join(out, "started.json"), "w").write("{}")
json.dump({"status": act.get("status") or ("completed" if rc == 0 else "failed"), "error": act.get("error"), "rateLimited": act.get("limited", False), "memoryStop": act.get("memory", False),
           "lastMessage": act.get("say", ""), "durationMs": 60000, "usage": {"output_tokens": 1}}, open(os.path.join(out, "result.json"), "w"))
sys.exit(rc)
'''


def selftest(check):
    import shutil
    import tempfile
    global FLEET
    check("flow: a model spec", spec_of("codex:gpt-x@high"), {"executor": "codex", "model": "gpt-x", "effort": "high"})
    check("flow: a Demo line", demo_of("Rule\n**Demo:** docs/a-demo.html, cases A2 and A4\n"), "docs/a-demo.html, cases A2 and A4")
    check("flow: Demo none wins over a mention", demo_of("Demo: none\nsee docs/a-demo.html"), None)
    check("flow: a demo file without a line", demo_of("built from docs/design/x-demo.html."), "docs/design/x-demo.html.")
    check("flow: no demo", demo_of("nothing here"), None)
    check("flow: ASK none is empty", section("MUST: 1. a\nASK: none", "ASK"), "")
    check("flow: ASK is read to the next heading", section("ASK:\n1. keep it? yes\nLATER: x: y", "ASK"), "1. keep it? yes")
    v, found, loose = parse_check('VERDICT: REWORK\nFINDING: P2 diff: [late reply] a.ts:3 wrong\n- P1 · b.ts:9 loses a row\nOLDER: none\n- P1 old one')
    check("flow: verdict and findings", (v, found, len(loose)), ("REWORK", ["P2 diff: [late reply] a.ts:3 wrong", "P1 diff: b.ts:9 loses a row"], 1))
    check("flow: risky words", (is_risky("adds a migration"), is_risky("rename a label")), (True, False))
    check("flow: a small P2 can wait", cannot_accept([{"sev": "P2", "tag": "diff", "text": "a.ts:1 long name is cut"}]), None)
    check("flow: money cannot", "money" in cannot_accept([{"sev": "P2", "tag": "diff", "text": "payment shown twice"}]), True)
    check("flow: and the refusal names the word it matched", '"invoices"' in cannot_accept([{"sev": "P2", "tag": "diff", "text": "a guard reads two invoices"}]), True)
    two = [{"sev": "P2", "tag": "diff", "text": "the invoice filter's label is cut"}, {"sev": "P2", "tag": "diff", "text": "the refund total is wrong"}]
    check("flow: a refusal numbers every finding with such a word, and all its words",
          [x in cannot_accept(two) for x in ('1. names "invoice"', '2. names "refund", "total"')], [True, True])
    check("flow: one finding allowed does not let the next one through", ("1. names" in cannot_accept(two, [1]), "2. names" in cannot_accept(two, [1])), (False, True))
    check("flow: nobody can allow a P1 or a demo difference",
          [bool(cannot_accept([{"sev": s, "tag": g, "text": "the invoice is cut"}], [1])) for s, g in (("P1", "diff"), ("P2", "demo"))], [True, True])
    check("flow: a demo difference cannot", "demo" in cannot_accept([{"sev": "P2", "tag": "demo", "text": "no footer"}]), True)
    left = [n for n in sorted(os.listdir(BRIEFS)) if n.endswith(".md")]
    check("flow: every brief is there", left, sorted(["README.md", "attack.md", "check.md", "demo.md", "finish.md", "fix.md", "owner.md",
                                                      "recheck.md", "work-reviewer.md", "work-tester.md"]))
    fc = fleetctl()
    d = tempfile.mkdtemp(prefix="fleetflow-")
    keep = (fc.STATE_HOME, fc.load_registry, FLEET, os.environ.get("PLANE_FLEET_HOME"), time.sleep)
    detached, started = spawn_detached, []
    globals()["spawn_detached"] = lambda argv, log, cwd: started.append(argv[2])     # a real one runs real sessions, and outlives the test
    try:
        home = os.path.join(d, "home")
        os.makedirs(home)
        fc.STATE_HOME = os.environ["PLANE_FLEET_HOME"] = home
        FLEET = os.path.join(d, "fleet")
        with open(FLEET, "w") as f:
            f.write(FAKE_FLEET)
        os.chmod(FLEET, 0o755)
        clock = [0.0]
        time.sleep = lambda s: clock.__setitem__(0, clock[0] + s)
        real_time = time.time
        time.time = lambda: real_time() + clock[0]
        g = lambda *x, cwd=None: subprocess.run(["git", *x], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
        bare, repo = os.path.join(d, "origin.git"), os.path.join(d, "app")
        g("init", "-q", "--bare", "-b", "main", bare)
        g("clone", "-q", bare, repo)
        g("config", "user.email", "t@example.com", cwd=repo)
        g("config", "user.name", "t", cwd=repo)
        os.makedirs(os.path.join(repo, ".plane"))
        with open(os.path.join(repo, ".plane", "config.json"), "w") as f:
            json.dump({"git": {"trunk": "main"}, "fleet": {"slots": {"shared": {}, "A": {"db": "a"}, "B": {"db": "b"}}}}, f)
        with open(os.path.join(repo, ".gitignore"), "w") as f:
            f.write(".claude/\n")
        g("add", "-A", cwd=repo)
        g("commit", "-qm", "first", cwd=repo)
        g("push", "-q", "origin", "HEAD:main", cwd=repo)
        c = lambda e, m: {"executor": e, "model": m}
        fc.load_registry = lambda cwd=None, project=None: {
            "_project": "app", "log": {"path": os.path.join(home, "log.jsonl")}, "executors": {"x": {"level_aliases": {"top": "big"}}, "y": {}, "z": {}, "off": {"disabled": True}}, "roles": {},
            "candidates": {"engineer": {"*": [c("off", "0"), c("x", "1"), c("y", "1")]}, "planner": {"*": [c("x", "1"), c("y", "1")]},
                           "reviewer": {"*": [c("x", "1"), c("y", "1"), c("z", "1")]}, "tester": {"*": [c("x", "1"), c("y", "1"), c("z", "1")]}}}
        good = "MUST:\n1. a.ts:1 lock it\nASK: none"
        PASS = "VERDICT: PASS\nAPP: used\nOLDER: none\nCHECKED: all"
        bad = "VERDICT: REWORK\nAPP: used\nFINDING: P2 diff: [long name] a.ts:2 a long name is cut at 360"
        body = "The rule: every order keeps its owner. Applies on the list and the detail. Example one, example two. Must not happen: an empty owner. " * 3

        def case(t, plan, text=body, **kw):
            for n in os.listdir(home):
                if n.startswith(("n-", "lanes.txt", "held-")):
                    os.remove(os.path.join(home, n))
            for h in kw.pop("held", []):
                name, _, state = h.partition("=")
                with open(os.path.join(home, "held-" + name), "w") as f:
                    f.write(state)
            with open(os.path.join(home, "plan.json"), "w") as f:
                json.dump(plan, f)
            fl = Flow(repo)
            os.makedirs(fl.pack(t), exist_ok=True)
            with open(os.path.join(fl.pack(t), "ticket.md"), "w") as f:
                f.write(text)
            if not fl.load(t):
                fl.save({"ticket": t, "project": "app", "step": "queued", "order": 1, "added": now(), "kind": "feature", "branch": f"feat/{t}",
                         "pins": {}, "round": 0, **kw}, "queued")
            return fl, again(fl, t)

        def again(fl, t):
            sys.stdout.flush()
            keep_out = os.dup(1)
            null = os.open(os.devnull, os.O_WRONLY)
            os.dup2(null, 1)
            try:
                Run(fl, t).go()
            finally:
                sys.stdout.flush()
                os.dup2(keep_out, 1)
                os.close(null)
                os.close(keep_out)
            return fl.load(t)
        lanes = lambda: [l.split() for l in open(os.path.join(home, "lanes.txt")).read().splitlines()]
        steps = lambda: sorted(l[0] for l in lanes())
        both = {"check-tester": [{"say": PASS}], "check-reviewer": [{"say": PASS}]}

        fl, st = case("AB-1", {"build": [{"commit": 1, "say": "HEAD: x\nFOUND:\n- a.ts:5 exports stop at 500 rows\nQUESTION: none"}], **both})
        check("flow: a fault of another ticket does not stop this one, and the PM gets it", (st["step"], st["found"], "stop at 500" in st["waiting"]["text"]),
              ("passed", ["a.ts:5 exports stop at 500 rows"], True))
        check("flow: a plain ticket is built, checked and passed", (st["step"], steps()), ("passed", ["build", "check-reviewer", "check-tester"]))
        by = {l[0]: l[1] for l in lanes()}
        check("flow: nobody checks their own work, and the halves differ", (by["build"], len(set(by.values()))), ("x:1", 3))
        check("flow: the lanes know they are in the flow", {l[2] for l in lanes()}, {"flow=AB-1"})
        check("flow: the sessions of both halves are kept", len(st["lanes"]), 3)
        check("flow: the locks are gone", os.listdir(fl.locks), [])

        fl, st = case("AB-2", {"attack": [{"say": good}], "build": [{"commit": 1}], "fix": [{"commit": 1}],
                               "check-tester": [{"say": bad}, {"say": PASS}], "check-reviewer": [{"say": PASS}]}, body + "It adds a migration.")
        check("flow: a risky ticket is attacked, and one failed check is fixed without the PM",
              (st["step"], st["round"], steps()), ("passed", 1, ["attack", "build", "check-reviewer", "check-reviewer", "check-tester", "check-tester", "fix"]))
        check("flow: the attack runs on another vendor than the owner", [l[1] for l in lanes() if l[0] == "attack"], ["y:1"])
        check("flow: the attack is saved for the owner", os.path.exists(os.path.join(fl.pack("AB-2"), "attack.md")), True)
        recheck = open(os.path.join(fl.pack("AB-2"), "flow", "check-tester-2", "brief.md")).read()
        check("flow: the second check is a recheck of the fix", ("This is a recheck" in recheck, "{" in recheck.split("Final message")[0]), (True, False))

        fl, st = case("AB-3", {"build": [{"commit": 1}], "fix": [{"commit": 1}], "check-tester": [{"say": bad}], "check-reviewer": [{"say": PASS}]})
        check("flow: a second failed check stops for the PM", (st["step"], st["waiting"]["reason"], st["waiting"]["resume"]), ("needs_pm", "design", "fix"))
        check("flow: small open findings can go as follow-ups", (quiet(accept, fl, "AB-3", "polish"), fl.load("AB-3")["step"]), (0, "passed"))

        worse = "VERDICT: REWORK\nAPP: used\nFINDING: P2 diff: [double post] a.ts:2 the payment is posted twice"
        fl, st = case("AB-4", {"build": [{"commit": 1}], "fix": [{"commit": 1}], "check-tester": [{"say": worse}], "check-reviewer": [{"say": PASS}]})
        check("flow: a money fault cannot be waved through", (quiet(accept, fl, "AB-4", "later"), fl.load("AB-4")["step"]), (3, "needs_pm"))

        small = "VERDICT: REWORK\nAPP: used\nFINDING: P2 diff: [cut label] a.ts:2 the label of the invoice filter is cut"
        fl, st = case("AB-46", {"build": [{"commit": 1}], "fix": [{"commit": 1}], "check-tester": [{"say": small}], "check-reviewer": [{"say": PASS}]})
        kept = lambda: fl.fc.read_jsonl(fl.fc.state_file("overrides", fl.project))
        check("flow: a harmless finding with such a word is refused first, and a wrong number helps nobody",
              (quiet(accept, fl, "AB-46", "a label"), quiet(accept, fl, "AB-46", "a label", [2], "the PM"), fl.load("AB-46")["step"], kept()), (3, 2, "needs_pm", []))
        check("flow: named as not serious it becomes a follow-up", (quiet(accept, fl, "AB-46", "a label", [1], "the PM"), fl.load("AB-46")["step"]), (0, "passed"))
        check("flow: and the use is kept with the reason, the words and who allowed it",
              [(r["ticket"], r["why"], r["allowed_by"], r["words"]) for r in kept()], [("AB-46", "a label", "the PM", ["invoice"])])
        check("flow: the report for the owner names it", [x in overrides_report(fl) for x in ("1 finding(s)", "AB-46 P2 allowed by the PM: a label", "invoice filter")], [True] * 3)
        check("flow: a number without a name, or a name without a number, is refused",
              [refuses(["accept", "AB-46", "--text", "x", *x]) for x in (["--not-serious", "1"], ["--allowed-by", "me"], ["--not-serious", "all", "--allowed-by", "me"])], [True] * 3)

        fl, st = case("AB-5", {"attack": [{"say": "MUST:\n1. x\nASK:\n1. Keep the old total? I recommend yes."}], "build": [{"commit": 1}], **both},
                      body, attack="yes")
        check("flow: a real question stops before the build", (st["step"], st["waiting"]["reason"], steps()), ("needs_pm", "ask", ["attack"]))
        serving, globals()["ensure_serving"] = ensure_serving, lambda fl: False
        try:
            check("flow: a ruling sends it on", (quiet(decide, fl, "AB-5", "keep it", None), fl.load("AB-5")["enter"]), (0, "build"))
            check("flow: wait prints what is due once", (quiet(decide, fl, "AB-1", "again", "check"), quiet(wait, fl, 0)), (0, 0))
        finally:
            globals()["ensure_serving"] = serving
        check("flow: the ruling reaches the briefs", "keep it" in open(os.path.join(fl.pack("AB-5"), "rulings.md")).read(), True)
        st = again(fl, "AB-5")
        check("flow: and the ticket finishes", st["step"], "passed")

        fl, st = case("AB-24", {"build": [{"commit": 1}], "fix": [{"commit": 1}, {"commit": 1, "say": "QUESTION: which date?"}, {"commit": 1}],
                                "check-tester": [{"say": bad}, {"say": bad}, {"say": PASS}], "check-reviewer": [{"say": PASS}]})
        serving, globals()["ensure_serving"] = ensure_serving, lambda fl: False
        try:
            quiet(decide, fl, "AB-24", "add the {branch} row to the export", None)
            asked = again(fl, "AB-24")["waiting"]["reason"]
            quiet(decide, fl, "AB-24", "the order date", None)
            st = again(fl, "AB-24")
        finally:
            globals()["ensure_serving"] = serving
        fixes = [open(os.path.join(fl.pack("AB-24"), "flow", f"fix-{i}", "brief.md")).read() for i in (1, 2, 3)]
        held = [("The PM's ruling for this round" in x, "- add the {branch} row to the export" in x, "- the order date" in x) for x in fixes]
        check("flow: a fix after a ruling names every point of it as part of the round, also after a question",
              (asked, held), ("question", [(False, False, False), (True, True, False), (True, True, True)]))
        check("flow: a finished fix has used its ruling", (st["step"], st.get("ruled")), ("passed", None))
        check("flow: no gap is left open in a fix brief", [re.findall(r"\{(?!branch)[a-z_]+\}", x) for x in fixes], [[], [], []])
        one = {x: "runs that file only" in open(os.path.join(BRIEFS, x)).read() for x in ("owner.md", "fix.md", "check.md")}
        check("flow: the builder and both checkers are told how a single test file is run", one, dict.fromkeys(one, True))

        fl, st = case("AB-6", {"build": [{"rc": 1, "error": "429", "limited": True}, {"commit": 1}], **both})
        check("flow: a rate limit moves to the next model", (st["step"], [l[1] for l in lanes() if l[0] == "build"]), ("passed", ["x:1", "y:1"]))
        fl, st = case("AB-7", {"build": [{"commit": 1}], **both}, held=["x"])
        check("flow: a held budget moves on without a try", (st["step"], [l[1] for l in lanes() if l[0] == "build"]), ("passed", ["y:1"]))
        fl, st = case("AB-12", {"build": [{"commit": 1}], **both}, held=["x", "y=pace", "z=hold"])
        check("flow: a pace hold is a later choice, not a stop: the builder never checks itself, and a rate limit is a stop",
              (st["step"], st["waiting"]["reason"], [l[1] for l in lanes() if l[0] == "build"]), ("needs_pm", "budget", ["y:1"]))
        waited = [os.path.join(fl.pack("AB-12"), f".half-{x}.json") for x in ("reviewer", "tester")]
        check("flow: each half of a check leaves what it waits for", [list(fc.read_json(p + ".wait", {})) for p in waited], [["held"], ["held"]])
        r = Run(fl, "AB-12")
        r.waits_of(waited)
        seen = fl.load("AB-12").get("held", {}).get("step")
        r.waits_of([])
        check("flow: and the ticket's state shows it while the half runs", (seen, "held" in fl.load("AB-12")), ("check-reviewer", False))
        r.budget, r.family = (lambda x: {"w": "stop", "z": "pace"}.get(x["executor"], "ok")), (lambda e, m: e)
        four = [{"executor": e, "model": "1"} for e in "wxyz"]
        order = lambda **kw: [c["executor"] for c in r.can_run(four, **kw)[0]]
        check("flow: the tester takes another model than the reviewer really got, and the same one only when nothing else runs",
              (order(unlike="x"), order(unlike="x", rather_not={"y:1"}), [c["executor"] for c in r.can_run(four[2:3], rather_not={"y:1"})[0]]),
              (["y", "z", "x"], ["z", "x", "y"], ["y"]))
        fl, st = case("AB-20", {"build": [{"commit": 1}], **both}, held=["y", "z"])
        check("flow: with only the builder's vendor left, its strongest other model checks, never the builder's own",
              (st["step"], sorted({l[1] for l in lanes() if l[0].startswith("check")})), ("passed", ["x:big"]))
        fl, st = case("AB-8", {"build": [{"rc": 1, "error": "boom"}]})
        check("flow: when no model can, the PM hears why", (st["step"], st["waiting"]["reason"], "boom" in st["waiting"]["text"]), ("needs_pm", "lane", True))

        pics = [os.path.join(home, "packs", "app", "AB-9", "demo-compare", f"a-360-{s}.png") for s in ("demo", "built")]
        fl, st = case("AB-9", {"build": [{"commit": 1}, {"write": pics}], **both}, body + "\nDemo: docs/x-demo.html case A1\n")
        check("flow: a missing demo pair sends the owner back, then passes", (st["step"], steps().count("build")), ("passed", 2))
        old_pack = os.path.join(fl.pack("AB-41"), "work-pack.md")
        os.makedirs(os.path.dirname(old_pack))
        with open(old_pack, "w") as f:
            f.write("5. The parent's demo is docs/x-demo.html\n")
        fl, st = case("AB-41", {"build": [{"commit": 1}], **both}, body + "\nDemo: none\n")
        check("flow: a ticket that says it has no demo passes, whatever its old work pack names", (st["step"], st["round"], len(lanes())), ("passed", 0, 3))
        with open(os.path.join(fl.pack("AB-41"), "ticket.md"), "w") as f:
            f.write(body)
        fl.save({**st, "step": "queued", "enter": "check"})
        ran, st = len(lanes()), again(fl, "AB-41")
        check("flow: missing demo pictures stop before anybody checks, and are no failed check",
              (st["step"], st["waiting"]["reason"], st["round"], len(lanes()) - ran), ("needs_pm", "demo", 0, 0))
        check("flow: accept does not wave them through, and says what to do", (quiet(accept, fl, "AB-41", "later"), "Demo: none" in st["waiting"]["text"]), (3, True))
        check("flow: a demo that only the work pack names reaches the builder", "docs/x-demo.html" in Run(fl, "AB-41").demo_block(), True)
        shots = [x.replace("AB-9", "AB-42") for x in pics]
        fl, st = case("AB-42", {"build": [{"commit": 1, "write": shots}], "check-reviewer": [{"say": PASS}],
                                "check-tester": [{"say": PASS, "write": [shots[1].replace("a-360", "b-360")]}]}, body + "\nDemo: docs/x-demo.html case A1\n")
        check("flow: two passes that only the demo gate blocks are no failed check",
              (st["step"], st["waiting"]["reason"], st["round"], len(lanes())), ("needs_pm", "demo", 0, 3))
        fl, st = case("AB-10", {"build": [{"commit": 1, "push": False}]})
        check("flow: work that is never pushed stops after three sessions", (st["waiting"]["reason"], steps()), ("unfinished", ["build"] * 3))
        left = os.path.join(home, "AB-13-rework")
        g("worktree", "add", "-q", "-b", "feat/AB-13", left, "origin/main", cwd=repo)
        with open(os.path.join(left, "unsaved.txt"), "w") as f:
            f.write("an hour of work\n")
        fl, st = case("AB-13", {"build": [{"commit": 1}], **both})
        check("flow: a branch that an earlier worktree holds is worked there, unsaved work included",
              (st["step"], g("ls-tree", "--name-only", "origin/feat/AB-13", "unsaved.txt", cwd=repo), os.path.isdir(os.path.join(repo, ".claude", "worktrees", "AB-13"))),
              ("passed", "unsaved.txt", False))
        d = os.path.join(fl.pack("AB-13"), "flow", "build-9")
        os.makedirs(d)
        with open(os.path.join(d, "started.json"), "w") as f:
            json.dump({"pid": os.getpid()}, f)
        os.utime(os.path.join(d, "started.json"), (time.time(),) * 2)       # the test's clock runs ahead of the disk's
        check("flow: a session that just started is not quiet", quiet_lanes(fl.pack("AB-13")), [])
        os.utime(os.path.join(d, "started.json"), (time.time() - 3600,) * 2)
        check("flow: a live session with no event for an hour is reported", [(os.path.basename(x), m) for x, m in quiet_lanes(fl.pack("AB-13"))], [("build-9", 60)])
        busy = subprocess.Popen(["sh", "-c", "sleep 60 & wait"], start_new_session=True)
        try:
            for _ in range(100):
                if newest_child_min(busy.pid) is not None:
                    break
                pause(0.05)
            with open(os.path.join(d, "started.json"), "w") as f:
                json.dump({"pid": busy.pid}, f)
            os.utime(os.path.join(d, "started.json"), (time.time() - 3600,) * 2)
            check("flow: nor is one that writes no event but started a process just now", quiet_lanes(fl.pack("AB-13")), [])
        finally:
            os.killpg(busy.pid, signal.SIGKILL)
            busy.wait()
        with open(os.path.join(d, "result.json"), "w") as f:
            f.write("{}")
        check("flow: a finished session is not", quiet_lanes(fl.pack("AB-13")), [])
        fl, st = case("AB-15", {"build": [{"commit": 1, "say": "QUESTION:\n1. Stop at 5,000? I recommend yes."}, {"commit": 1}], **both})
        check("flow: the answer to a builder's question goes back to the builder",
              (st["waiting"]["reason"], st["waiting"]["resume"], "--then check" in st["waiting"]["text"]), ("question", "build", True))
        serving, globals()["ensure_serving"] = ensure_serving, lambda fl: False
        try:
            check("flow: and can be changed while the ticket is queued",
                  (quiet(decide, fl, "AB-15", "keep 10,000", "check"), fl.load("AB-15")["enter"], quiet(decide, fl, "AB-15", "no, 5,000", "build"),
                   fl.load("AB-15")["enter"], quiet(decide, fl, "AB-15", "PDF only", None), fl.load("AB-15")["enter"]), (0, "check", 0, "build", 0, "build"))
            fl.take("flow-app-AB-15")
            with open(os.path.join(fl.locks, "flow-app-AB-15", "pid"), "w") as f:
                f.write(str(os.getppid()))
            check("flow: but not under a session that runs", quiet(decide, fl, "AB-15", "late", None), 2)
            fl.drop("flow-app-AB-15")
            quiet(stop, fl, "AB-15", "again")
            before = fl.load("AB-15")
            quiet(main, ["start", "AB-15", "--from", "build", "--cwd", repo])
            check("flow: a restart keeps the sessions and the time already spent",
                  [fl.load("AB-15").get(k) for k in ("lanes", "added")] == [before["lanes"], before["added"]] and len(before["lanes"]) > 0, True)
        finally:
            globals()["ensure_serving"] = serving
        calls = os.path.join(home, "calls.txt")
        open(calls, "w").close()
        fl, st = case("AB-16", {"build": [{"rc": 75, "error": "NOT STARTED: the machine gate admits no heavy lane now"}] * 3 + [{"commit": 1}], **both})
        with open(calls) as f:
            spawns = [x for x in f if "--outcome spawn" in x and "flow: build" in x]
        check("flow: a refused start is no spawn and uses no folder, and the ticket goes on when there is room",
              (st["step"], len(spawns), "refused" in st, sorted(x for x in os.listdir(os.path.join(fl.pack("AB-16"), "flow")) if x.startswith("build"))),
              ("passed", 1, False, ["build-1"]))
        full = {"rc": 75, "memory": True, "status": "deferred", "error": "STOPPED FOR MEMORY"}
        open(calls, "w").close()
        fl, st = case("AB-70", {"build": [full, {**full, "commit": 1}, {"commit": 1}], **both})
        with open(calls) as f:
            rows = [re.search(r"--outcome (\S+)", x).group(1) for x in f if " --role engineer " in x and "--outcome" in x]
        with open(os.path.join(fl.pack("AB-70"), "flow", "build-3", "brief.md")) as f:
            told = f.read()
        check("flow: a session stopped for memory is no failure: the same model goes on with its work",
              (st["step"], rows[:4], len({x["model"] for x in st["lanes"] if x["step"] == "build"}), "Nothing had failed" in told),
              ("passed", ["spawn", "deferred"] * 2, 1, True))
        fl, st = case("AB-71", {"build": [full], **both})
        check("flow: stopped for memory three times goes to the PM", (st["step"], st["waiting"]["reason"], st["waiting"]["resume"]), ("needs_pm", "memory", "build"))
        fl, st = Flow(repo), Flow(repo).load("AB-16")
        st.update(step="build", refused={"since": "2026-01-01T00:00:00Z", "why": "no room"})
        check("flow: a long refusal is told once", (refused_long(fl, st), "NOT STARTED since 00:00Z: no room" in line(st), quiet(open_told, fl, st), refused_long(fl, st)),
              (True, True, None, False))
        late = {"commit": 1, "rc": 124, "status": "timeout", "say": "the export is still to run"}
        fl, st = case("AB-17", {"build": [late, {"commit": 1}], **both})
        with open(os.path.join(fl.pack("AB-17"), "flow", "build-2", "brief.md")) as f:
            told = f.read()
        built = [x["model"] for x in st["lanes"] if x["step"] == "build"]
        check("flow: a session out of time with work done goes on with the same model",
              (st["step"], len(built), len(set(built)), "the export is still to run" in told, "Do not start over" in told), ("passed", 2, 1, True, True))
        fl, st = case("AB-18", {"build": [late, late, {"commit": 1}], **both})
        built = [x["model"] for x in st["lanes"] if x["step"] == "build"]
        check("flow: out of time twice moves to another model", (st["step"], built[0] == built[1], built[1] == built[2]), ("passed", True, False))
        fl, st = case("AB-19", {"build": [{"rc": 124, "status": "timeout"}, {"commit": 1}], **both})
        built = [x["model"] for x in st["lanes"] if x["step"] == "build"]
        check("flow: out of time with nothing done moves on at once", (st["step"], len(set(built))), ("passed", 2))
        st.update(step="build", held={"since": "2026-01-01T00:00:00Z", "models": ["claude:x"]})
        check("flow: a long wait for budget is told too", (refused_long(fl, st), "WAITING FOR BUDGET" in line(st)), (True, True))
        fl, st = case("AB-14", {"build": [{"rc": 1, "error": "ReferenceError"}]}, held=["y"])
        check("flow: a crash with no other model to run is not called a budget wait", (st["step"], st["waiting"]["reason"]), ("needs_pm", "crash"))
        gone = {"commit": 1, "remove": "branch"}
        fl, st = case("AB-21", {"build": [gone], "fix": [gone], "check-tester": [{"say": bad}, {"say": PASS}], "check-reviewer": [{"say": PASS}]})
        check("flow: a builder that removes its worktree and branch after the push is finished, in the build and in the fix",
              (st["step"], steps().count("build"), steps().count("fix")), ("passed", 1, 1))
        fl, st = case("AB-22", {"build": [{**gone, "push": False, "remove": "tree"}, {"commit": 1}], **both})
        check("flow: a removed worktree with commits nobody pushed is made again from its branch, and they are kept",
              (st["step"], steps().count("build"), g("show", "origin/feat/AB-22:code.txt", cwd=repo)), ("passed", 2, "build 0\nbuild 1"))
        fl, st = case("AB-23", {"build": [{**gone, "rc": 1, "error": "boom"}, {"commit": 1}], **both})
        check("flow: the next model gets a worktree when the one before it failed and removed it",
              (st["step"], g("show", "origin/feat/AB-23:code.txt", cwd=repo)), ("passed", "build 0\nbuild 1"))
        blind = "VERDICT: PASS\nAPP: not started, no ports for slot A\nOLDER: none\nCHECKED: unit tests"
        fl, st = case("AB-25", {"build": [{"commit": 1}], "check-tester": [{"say": blind}, {"say": PASS}], "check-reviewer": [{"say": PASS}]})
        who = [x["model"] for x in st["lanes"] if x["step"] == "check-tester"]
        check("flow: a tester that did not start the app has not checked, and another one does", (st["step"], len(who), len(set(who))), ("passed", 2, 2))
        fl, st = case("AB-26", {"build": [{"commit": 1}], "check-tester": [{"say": blind}], "check-reviewer": [{"say": PASS}]})
        check("flow: with no tester that can start the app the PM is asked, and told why",
              (st["step"], st["waiting"]["reason"], "no ports for slot A" in st["waiting"]["text"]), ("needs_pm", "lane", True))
        fl, st = case("AB-27", {"build": [{"commit": 1}], "fix": [{"commit": 1}], "check-reviewer": [{"say": PASS}],
                                "check-tester": [{"say": bad.replace("used", "not started, port taken")}, {"say": PASS}]})
        check("flow: what a tester found before it gave up on the app still goes to the fix", (st["step"], st["round"], steps().count("fix")), ("passed", 1, 1))
        fl, st = case("AB-28", {"build": [{"commit": 1}], "check-tester": [{"say": PASS.replace("APP: used\n", "")}, {"say": PASS.replace("used", "not needed, only a script")}],
                                "check-reviewer": [{"say": PASS.replace("APP: used\n", "")}]})
        check("flow: a tester must say it, may say why no app was needed, and the reviewer is not asked",
              (st["step"], steps().count("check-tester"), steps().count("check-reviewer")), ("passed", 2, 1))
        brief = lambda t, n: open(os.path.join(fl.pack(t), "flow", n, "brief.md")).read()
        texts = [brief("AB-27", n) for n in ("build-1", "fix-1", "check-tester-1")]
        check("flow: each brief with a slot prints its ports and database, and leaves no gap",
              [("ports and database: db a" in x, re.findall(r"\{[a-z_]+\}", x)) for x in texts], [(True, [])] * 3)
        check("flow: only the tester is asked about the app", ["\nAPP: used" in brief("AB-27", f"check-{r}-1") for r in ("tester", "reviewer")], [True, False])
        told = [open(os.path.join(BRIEFS, x)).read() for x in ("owner.md", "fix.md", "finish.md")]
        check("flow: every brief of the owner says that the worktree stays", ["Leave the worktree and the local branch" in x for x in told], [True] * 3)
        pin = {"executor": "z", "model": "1", "effort": None}
        fl, st = case("AB-60", {"build": [{"commit": 1}], **both}, pins={"reviewer": pin, "tester": pin})
        said = [r for r in fc.read_jsonl(fl.log_path) if r.get("event") == "pin_not_used"]
        check("flow: a pin that is not used is told, with the reason", ([(r["ticket"], r["role"], r["pin"], r["why"]) for r in said], len(st["lanes"])),
              ([("AB-60", "tester", "z:1", "the other checker of this commit has it")], 3))
        serving, globals()["ensure_serving"] = ensure_serving, lambda fl: False
        try:
            told = printed(main, ["start", "AB-61", "--reviewer", "z:1", "--tester", "z:1", "--cwd", repo])
            check("flow: and two equal pins are told at the start", "pinned to the same model" in told, True)
        finally:
            globals()["ensure_serving"] = serving
        quiet(stop, fl, "AB-61", "only a start")
        fl, st = case("AB-62", {"build": [{"commit": 1}], "check-tester": [{"say": bad}], "check-reviewer": [{"say": PASS}],
                                "fix": [{"rc": 1}] * 3})
        wt = os.path.join(repo, ".claude", "worktrees", "AB-62")
        with open(os.path.join(wt, "code.txt"), "a") as f:
            f.write("the fix that was cut off\n")
        g("commit", "-qam", "cut off before the push", cwd=wt)
        with open(os.path.join(home, "plan.json"), "w") as f:
            json.dump({"fix": [{"push_only": 1}], **both}, f)
        fl.save({**st, "step": "queued", "enter": "fix"})
        ran, st = steps().count("fix"), again(fl, "AB-62")
        check("flow: a fix that was cut off before its push only has to push", (st["step"], steps().count("fix") - ran), ("passed", 1))
        conf = os.path.join(home, "projects", "app.json")
        os.makedirs(os.path.dirname(conf), exist_ok=True)
        fl.save({**st, "ticket": "AB-63", "step": "queued"})
        rooms, room = [], parallel

        def look(fl):       # the dispatcher asks this each round, right before it starts a ticket
            rooms.append(room(fl))
            text = {1: '{"fleet": {"flow": {"parallel": 1}}}', 2: '{"fleet": {"fl'}.get(len(rooms))
            if not text:
                raise KeyboardInterrupt
            with open(conf, "w") as f:
                f.write(text)
            return 0
        globals()["parallel"] = look
        try:
            quiet(serve, fl)
        except KeyboardInterrupt:
            pass
        finally:
            globals()["parallel"] = room
        check("flow: the dispatcher reads its settings each round, and a half-written file changes nothing", rooms, [2, 1, 1])
        os.remove(conf)
        os.remove(fl.path("AB-63"))
        fl, st = case("AB-11", {}, "too short")
        check("flow: a thin ticket is not built", (st["step"], st["waiting"]["reason"]), ("needs_pm", "ticket"))
        fl, st = case("AB-40", {"build": [{"commit": 1}], **both})
        saved, first = os.path.join(fl.pack("AB-40"), "ticket.md"), st["step"]
        os.remove(saved)
        fl.save({**st, "step": "queued", "enter": "check"})
        ran, st = len(lanes()), again(fl, "AB-40")
        check("flow: a check without the ticket's text asks for it, and goes on as a check",
              (first, st["step"], st["waiting"]["reason"], st["waiting"]["resume"], len(lanes()) - ran), ("passed", "needs_pm", "ticket", "check", 0))
        with open(os.path.join(home, "plane-body.json"), "w") as f:
            json.dump({"name": "a name", "text": "Changed after the question. " + body}, f)
        fl.save({**st, "step": "queued", "enter": "check"})
        st = again(fl, "AB-40")
        check("flow: a check reads a ticket that changed in Plane again", (st["step"], "Changed after" in open(saved).read()), ("passed", True))
        os.remove(os.path.join(home, "plane-body.json"))
        run = Run(fl, "AB-1")
        run.st["found"] = []
        run.found(section("HEAD: x\nFOUND:\n- [now] libs/a/pay.ts:40 a sale is paid twice\n- [later] libs/a/pay.ts:300 long name\n"
                          "- [LATER] `libs/b/list.ts:7`: slow\n- no tag, libs/c/x.ts:1 broken\nQUESTION: none", "FOUND"))
        run.found("- [later] pay.ts:52 the same sale, seen by the reviewer\n- [now] libs/b/list.ts:9 the list shows another shop")
        check("flow: a found line comes in once, and today's fault beats later", run.st["found"],
              ["[now] libs/a/pay.ts:40 a sale is paid twice", "[later] libs/a/pay.ts:300 long name", "no tag, libs/c/x.ts:1 broken",
               "[now] libs/b/list.ts:9 the list shows another shop"])
        check("flow: only today's faults are handed over to file", (to_file(run.st).count("file it unless"), "1 more for later" in to_file(run.st)), (3, True))
        check("flow: the others are kept by folder", found_report(fl).splitlines()[0], "libs/a: 1 from 1 ticket(s)")
        q = [{"ticket": t, "order": i, **kw} for i, (t, kw) in enumerate([("AB-50", {}), ("AB-51", {}), ("AB-52", {"lanes": [1]}), ("AB-53", {}),
                                                                          ("AB-54", {"first": True})])]
        lp = os.path.join(fc.STATE_HOME, "flow", "app-list.md")
        check("flow: without a list the queue keeps its order", [x["ticket"] for x in next_up(q, owner_list(fl))], [x["ticket"] for x in q])
        os.makedirs(os.path.dirname(lp), exist_ok=True)
        with open(lp, "w") as f:
            f.write("# My order\nAB-99 is only named in a text line? No: it starts the line, so it counts\nnot AB-98\n1. AB-53 exports\n- [ ] ab-51\n- AB-53 again\n")
        check("flow: the owner's list is read from the line starts, once each", owner_list(fl), ["AB-99", "AB-53", "AB-51"])
        check("flow: blockers, then work already begun, then the owner's list, then the rest",
              [x["ticket"] for x in next_up(q, owner_list(fl))], ["AB-54", "AB-52", "AB-53", "AB-51", "AB-50"])
        seen = list_line(fl, [{"ticket": "AB-53", "step": "landed"}, {"ticket": "AB-51", "step": "build"}, {"ticket": "AB-50", "step": "queued"}])
        check("flow: and one line says where it stands", ("1 of 3 landed" in seen, "1 in work" in seen, "not queued: AB-99" in seen, seen.endswith("beside the list: AB-50")), (True,) * 4)
        os.remove(lp)
        import fleetintake
        was, fl.cfg = fl.cfg, {**fl.cfg, "fleet": {**fl.fleet, "intake_sources": [{"name": "uptime", "command": "true"}]}}
        said = lambda: printed(wait, fl, 0).count("Run `fleet intake`")
        check("flow: wait says that the error feeds were not read for a day, until a pass runs",
              (said(), quiet(fleetintake.one_pass, fl.cfg, fl.repo, fc.STATE_HOME, "app") and said()), (1, 0))
        check("flow: wait would start the dispatcher for queued work, and the selftest never starts a real one", set(started), {"serve"})
        fl.cfg = was
        check("flow: and nothing when the project has no feed", said(), 0)
        check("flow: stats counts", stats(fl).splitlines()[0], "one-owner flow · app · 37 ticket(s), 0 landed")
    finally:
        fc.STATE_HOME, fc.load_registry, FLEET, old_home, time.sleep = keep
        globals()["spawn_detached"] = detached
        time.time = real_time
        os.environ.pop("PLANE_FLEET_HOME", None)
        if old_home:
            os.environ["PLANE_FLEET_HOME"] = old_home
        shutil.rmtree(d, ignore_errors=True)


def open_told(fl, s):
    with open(os.path.join(fl.pack(s["ticket"]), "flow", "refused-told"), "w") as f:
        f.write(s["refused"]["since"])


def printed(fn, *a):
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()) as out:
        fn(*a)
    return out.getvalue()


def refuses(argv):
    """True when the command line itself is refused, before any ticket is read."""
    try:
        quiet(main, argv)
    except SystemExit as e:
        return e.code == 2
    return False


def quiet(fn, *a):
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*a)


if __name__ == "__main__":
    sys.exit(main())
