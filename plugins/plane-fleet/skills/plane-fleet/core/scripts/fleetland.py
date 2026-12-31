#!/usr/bin/env python3
"""fleet land: merge ONE passed ticket of the one-owner flow into the trunk.

  fleet land <T> [--fixes-trunk] [--again] [--deploy ENV] [--dry-run] [--cwd DIR]
  fleet land known-red <RUN> --tickets A-1,A-2 [--cwd DIR]

One at a time per project (a lock), in this order, and it stops at the first thing that is not right:
  1. the ticket passed its check, and its branch is still at the commit that was checked
  2. the trunk is healthy: the last finished run of fleet.flow.trunk_workflow on it did not fail.
     --fixes-trunk lands the ticket that repairs it. With fleet.flow.land_on_known_red (the owner's switch) a red
     run whose every failure has a ticket, recorded with `known-red`, does not hold the others. A newer red run does
  3. behind the trunk: merge it in, run fleet.flow.gate_cmd, push (the repo's own hooks run). Leave gate_cmd out
     when the push hook runs the same checks. A red gate or push runs once more before anyone is called: on a busy
     machine tests run out of time. A conflict, or red twice, goes back to the ticket's owner with the log, and the
     check runs again on the fix
     fleet.flow.build_cmd runs too, also when nothing had to be merged in: the build that the deploy will make
  4. open the pull request from <pack>/pr.md, or use the open one, and merge it at exactly that commit
  5. with --deploy or fleet.flow.deploy_env: `fleet deploy <env> --sha <merge>`. When that fails, the next landing
     is refused until the environment serves that commit. --fixes-trunk lands the repair
  6. remove the ticket's worktrees that hold nothing unsaved

--again: this ticket was sent back by a landing whose cause was not in its code (a full machine, the network) and
nobody has worked on it since. It lands from the commit that passed, without a new check.

Exit 0 landed, 3 not landed (the reason is printed), 4 sent back to its owner.
It never merges into a production branch: when the trunk is one, a person merges.
Only the PM runs this. Standard library only.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fleetflow as ff  # noqa: E402

GH = "gh"
RETRY_WAIT = 60        # seconds before a red gate or push runs once more


class Stop(Exception):
    def __init__(self, msg, code=3):
        super().__init__(msg)
        self.code = code


def prod_branches(cfg):
    out = {(cfg.get("git") or {}).get("prod_branch")}
    for e in (cfg.get("deploy") or {}).get("environments") or []:
        if str(e.get("name", "")).lower() in ("prod", "production"):
            out.add(e.get("branch"))
    return {b for b in out if b}


def gh(fl, *a, timeout=120):
    return ff.sh([GH, *a], cwd=fl.repo, timeout=timeout)


def known_path(fl):
    return fl.fc.state_file("known-red", fl.project)


def known_red(fl, run, tickets):
    """Record that every failure of one red trunk run has a ticket."""
    if not fl.f.get("land_on_known_red"):
        raise Stop("fleet.flow.land_on_known_red is not on. Landing on a red trunk is the owner's choice: ask with `fleet questions add`")
    names = [t.strip().upper() for t in (tickets or "").split(",") if t.strip()]
    if not re.fullmatch(r"[0-9]+", str(run or "")) or not names or not all(re.fullmatch(r"[A-Z][A-Z0-9]*-[0-9]+", t) for t in names):
        raise Stop("usage: fleet land known-red <run id> --tickets A-1,A-2. Name a ticket for every failure in the run; a failure without one is new")
    fl.fc.add_jsonl(known_path(fl), {"ts": ff.now(), "project": fl.project, "run": str(run), "tickets": names})
    return f"run {run} is known red: {', '.join(names)}. Passed tickets land until a newer run is red"


def trunk_red(fl):
    """Why the trunk may not take a merge now, or None. No workflow named: not judged."""
    wf = fl.f.get("trunk_workflow")
    if not wf:
        return None
    ev = ["--event", fl.f["trunk_event"]] if fl.f.get("trunk_event") else []
    code, out, err = gh(fl, "run", "list", "--workflow", wf, "--branch", fl.trunk, *ev, "--status", "completed", "--limit", "10",
                        "--json", "conclusion,createdAt,url,databaseId")
    try:
        runs = json.loads(out)
    except ValueError:
        return f"cannot read the trunk's last {wf} run: {(err or out)[-160:]}"
    runs = [r for r in runs if r.get("conclusion") not in ("cancelled", "skipped", "neutral")]     # those judged nothing
    if runs and runs[0].get("conclusion") in ("failure", "timed_out", "startup_failure"):
        on = fl.f.get("land_on_known_red")
        if on and any(str(k.get("run")) == str(runs[0].get("databaseId")) for k in fl.fc.read_jsonl(known_path(fl))):
            return None
        if on:
            return (f"{fl.trunk} has a new red run since {runs[0]['createdAt']} ({wf}): {runs[0].get('url')}. Compare its failures with the open "
                    f"tickets and file what is new, then: fleet land known-red {runs[0].get('databaseId')} --tickets A-1,A-2")
        return f"{fl.trunk} is red since {runs[0]['createdAt']} ({wf}): {runs[0].get('url')}. Fix it first; its own ticket lands with --fixes-trunk"
    return None


def send_back(fl, st, title, detail):
    """Back to the owner with a report; the flow fixes it and checks again."""
    p = os.path.join(fl.pack(st["ticket"]), f"land-{st['head'][:7]}.md")
    with open(p, "w") as f:
        f.write(f"# {st['ticket']} could not land at {st['head'][:9]}\n\nBlocking: P1 diff: {title}\n\n{detail}\n")
    st.update(step="queued", enter="fix", report=p)
    st.pop("waiting", None)
    fl.save(st, "sent_back", text=title)
    ff.ensure_serving(fl)
    raise Stop(f"{st['ticket']}: {title}. Sent back to its owner ({p}); it is checked again after the fix", 4)


FAILED = re.compile(r"\s*(?:[●✘✖✗✕×]|FAIL(?:ED)?\b|not ok\b|\[?ERROR\b|error TS\d+|\d+\) \[)")


def failures(text):
    """The lines that name a failure, each with the line after it."""
    lines = [ln.rstrip()[:300] for ln in text.splitlines() if ln.strip()]
    hits = []
    for i, ln in enumerate(lines):
        if FAILED.match(ln):
            hits += [x for x in lines[i:i + 2] if x not in hits]
    return hits


def digest(text, tail=4000):
    """What an owner needs of a long log: the lines that name a failure, each with the line after it, then the end. A push
    hook runs many suites, and the one that failed is seldom the last to print: a report showed 1,630 passed tests and not
    the one that failed (2026-12-24)."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    end = text[-tail:]
    hits = [x for x in failures(text) if x not in end][:40]
    return ("Failures in the whole log:\n" + "\n".join(hits) + "\n\nThe end of the log:\n" if hits else "") + end


def came_in(run, head, trunk, output):
    """One line per file that the failing output names, that came in with the trunk and that this ticket never changed. Often
    the fault of a ticket that landed before: one went back to its owner for two lines of the ticket before it (2026-12-23). It
    can still be this ticket's to repair, when the two changes do not fit together, so the reader decides."""
    named = set(re.findall(r"[\w@.-]+(?:/[\w@.-]+)*\.\w+", output))
    files = lambda span: set((run.git("diff", "--name-only", span) or "").splitlines())
    hits = sorted(named & (files(f"{head}...{trunk}") - files(f"{trunk}...{head}")))[:5]
    return [f"{f} (last changed by: {run.git('log', '-1', '--first-parent', '--format=%s', trunk, '--', f) or '?'})" for f in hits]


def blame(run, fl, head, trunk, output):
    """(for the title, for the report): what came_in found, or two empty strings."""
    hits = came_in(run, head, trunk, output)
    if not hits:
        return "", ""
    return (f". The output names what came in from {fl.trunk}, not from this ticket: {'; '.join(hits)}",
            f"These files came in from `{trunk}` and are not in this ticket's diff:\n" + "".join(f"- {h}\n" for h in hits) +
            "Find out first whose fault it is. Repair it here only when a ruling says so or the two changes do not fit together.\n\n")


def twice(fl, st, what, step, say, log):
    """(ok, output) of step(). Red once is not a fault yet: five browser tests ran out of time in a push hook at load
    36, four minutes after the same gate had passed, and the ticket went back to a model for nothing (2026-12-23). The first
    log is kept and its failures are saved: three pushes were red once, and nobody could say which test (2026-12-27)."""
    ok, out = step()
    if ok:
        return ok, out
    say(f"{st['ticket']}: {what} failed, once more in {RETRY_WAIT} s")
    first, kept = out, log[:-len(".log")] + "-first.log"
    os.replace(log, kept)       # the second try writes the same file
    ff.pause(RETRY_WAIT)
    ok, out = step()
    if ok:
        red = failures(first)
        fl.save(st, "flaky_gate", text=what, tail="\n".join(red)[:1500] or first[-1500:], log=kept)
        say(f"{st['ticket']}: {what} passed the second time. The first failed at: {red[0].strip() if red else 'no line names it'} ({kept})")
    return ok, out


def take_again(fl, st, dry=False):
    """Undo a send-back of this command, when the ticket is still as it passed. A dry run only looks."""
    rep = os.path.basename(st.get("report") or "")
    if st["step"] not in ("queued", "stopped") or st.get("enter") != "fix" or rep != f"land-{st['head'][:7]}.md":
        raise Stop(f"{st['ticket']}: --again is for a ticket that a landing sent back and nobody has worked on since "
                   f"(step {st['step']}, report {rep or 'none'})")
    if st.get("pid") and ff.alive(st["pid"]):
        raise Stop(f"{st['ticket']}: its runner has started. Stop it first: fleet flow stop {st['ticket']}")
    for k in ("enter", "report", "pid"):
        st.pop(k, None)
    # `told`: the PM is landing it at this moment, so `flow wait` has nothing to say about it
    st.update(step="passed", waiting={"reason": "passed", "text": f"passed at {st['head'][:9]}: fleet land {st['ticket']}", "told": True})
    if not dry:
        fl.save(st, "land_again")


def pr_text(fl, st):
    pack = fl.pack(st["ticket"])
    try:
        head, _, body = open(os.path.join(pack, "pr.md")).read().strip().partition("\n")
        if head.strip():
            return head.lstrip("# ").strip(), body.strip() or head.strip()
    except OSError:
        pass
    first = ff.Run(fl, st["ticket"]).saved_ticket().partition("\n")[0].lstrip("# ").strip()
    name = first.split(":", 1)[1].strip() if ":" in first else first
    return f"feat: {name} ({st['ticket']})", name


def merge_pr(fl, st, sha):
    t, b = pr_text(fl, st)
    code, out, _ = gh(fl, "pr", "list", "--head", st["branch"], "--base", fl.trunk, "--state", "open", "--json", "number,isDraft")
    try:
        have = json.loads(out)
    except ValueError:
        have = []
    if have:
        n = have[0]["number"]
        if have[0].get("isDraft"):
            gh(fl, "pr", "ready", str(n))
    else:
        code, out, err = gh(fl, "pr", "create", "--base", fl.trunk, "--head", st["branch"], "--title", t, "--body", b)
        if code:
            raise Stop(f"{st['ticket']}: cannot open the pull request: {(err or out)[-300:]}")
        n = int(out.strip().rsplit("/", 1)[-1])
    for lab in fl.f.get("pr_labels") or []:
        gh(fl, "pr", "edit", str(n), "--add-label", lab)
    how = {"squash": "--squash", "rebase": "--rebase"}.get((fl.cfg.get("git") or {}).get("merge_strategy"), "--merge")
    argv = ["pr", "merge", str(n), how, "--match-head-commit", sha]
    if fl.f.get("merge_subject") and how != "--rebase":
        argv += ["--subject", fl.f["merge_subject"].replace("{pr}", str(n)).replace("{title}", t).replace("{ticket}", st["ticket"])]
    code, out, err = gh(fl, *argv, timeout=180)
    if code:
        raise Stop(f"{st['ticket']}: GitHub did not merge #{n}: {(err or out)[-300:]}")
    code, out, _ = gh(fl, "pr", "view", str(n), "--json", "mergeCommit,state")
    try:
        d = json.loads(out)
    except ValueError:
        d = {}
    if d.get("state") != "MERGED":
        raise Stop(f"{st['ticket']}: #{n} is {d.get('state') or 'unknown'}, not merged. Look at it before the next one")
    return n, (d.get("mergeCommit") or {}).get("oid")


def landed_with(fl, t, sha, before, n, merged, say):
    """Tickets whose commits were all inside the branch of `t` landed with it. Without this `flow show` keeps asking
    the PM about them. A ticket at work or stopped is left alone, and so is one with no commit of its own."""
    inside = lambda a, b: ff.sh(["git", "merge-base", "--is-ancestor", a, b], cwd=fl.repo)[0] == 0
    out = []
    for s in fl.all():
        head = s.get("head")
        if s["ticket"] == t or s["step"] not in ff.WAIT_STEPS or not head or (s.get("pid") and ff.alive(s["pid"])):
            continue
        if not inside(head, sha) or inside(head, before):
            continue
        passed = s["step"] == "passed"
        s.update(step="landed", landed=ff.now(), pr=n, merge=merged, landed_with=t)
        s.pop("waiting", None)
        fl.save(s, "landed", pr=n, merge=merged, landed_with=t, passed=passed)
        say(f"{s['ticket']}: landed with {t}, all its commits are in #{n}"
            + ("" if passed else ". Its own last check had not passed, so its ticket on the board was not moved: look at it"))
        if passed:
            out.append(s["ticket"])
    return out


def land(fl, t, fixes_trunk=False, deploy=None, dry=False, say=print, again=False):
    st = fl.load(t)
    if st and again and st["step"] != "passed":
        take_again(fl, st, dry)
    if not st or st["step"] != "passed":
        raise Stop(f"{t}: it has not passed its check (step {st['step'] if st else 'not in the flow'})")
    if fl.trunk in prod_branches(fl.cfg):
        raise Stop(f"{t}: {fl.trunk} is a production branch. A person merges there, never this command")
    if os.environ.get("FLEET_UNATTENDED") == "1" and "merge" not in ((fl.fleet.get("unattended") or {}).get("allow") or []):
        raise Stop(f"{t}: nobody is here and `merge` is not in fleet.unattended.allow. It waits for an attended PM")
    red = None if fixes_trunk else trunk_red(fl) or (None if dry else not_live(fl))
    if red:
        raise Stop(f"{t}: {red}")
    # like every fleet session: a gate or a push hook that calls Nx would leave its daemon running after the worktree is gone
    os.environ.setdefault("NX_DAEMON", "false")
    run = ff.Run(fl, t)
    run.fetch()
    wt = run.worktree(t, run.base(), st["branch"])
    remote = run.git("rev-parse", f"{fl.remote}/{st['branch']}")
    if remote != st["head"]:
        raise Stop(f"{t}: the branch is at {str(remote)[:9]}, the check was at {st['head'][:9]}. Check it again: "
                   f"fleet flow decide {t} --text \"new commits\" --then check")
    if run.git("status", "--porcelain", "--untracked-files=no", cwd=wt):
        raise Stop(f"{t}: {wt} has uncommitted changes")
    if ff.sh(["git", "merge-base", "--is-ancestor", "HEAD", remote], cwd=wt)[0]:
        raise Stop(f"{t}: {wt} has commits that nobody checked. Push them and check again, or drop them")
    trunk = f"{fl.remote}/{fl.trunk}"
    behind = run.git("rev-list", "--count", f"{remote}..{trunk}") or "0"
    if dry:
        say(f"{t}: would land {remote[:9]}" + (f" after merging {behind} commit(s) of {fl.trunk}" if behind != "0" else ""))
        return 0
    sha = remote
    ff.sh(["git", "merge", "-q", "--ff-only", f"{fl.remote}/{st['branch']}"], cwd=wt)

    def must_pass(name, cmd):
        """Run one configured command on what will be merged. Red twice goes back to the owner."""
        log = os.path.join(fl.pack(t), f"land-{name}.log")
        say(f"{t}: running the {name} ({log})")

        def once():
            with open(log, "w") as f:
                rc = subprocess.run(["bash", "-lc", cmd.replace("{trunk}", trunk)], cwd=wt, stdout=f, stderr=subprocess.STDOUT).returncode
            return rc == 0, digest(open(log, errors="replace").read())
        ok, tail = twice(fl, st, f"the {name}", once, say, log)
        if ok:
            return
        ff.sh(["git", "reset", "-q", "--keep", remote], cwd=wt)     # our own merge commit, never pushed
        short, long = blame(run, fl, remote, trunk, tail)
        send_back(fl, st, f"the {name} fails" + (f" once {fl.trunk} is merged in" if behind != "0" else "") + short,
                  f"{long}Merge `{trunk}`, then make `{cmd}` pass. Log: {log}\n\n```\n{tail}\n```")
    if behind != "0":
        # --no-ff: a machine whose git config says merge.ff=only would refuse the merge
        # Git's own wording: commit-msg checkers let a merge pass, while a made-up "chore: ..." breaks a project's rules.
        code, out, err = ff.sh(["git", "merge", "--no-ff", "--no-edit", "-m", f"Merge {fl.trunk} into {st['branch']}", trunk], cwd=wt, timeout=600)
        if code:
            files = run.git("diff", "--name-only", "--diff-filter=U", cwd=wt) or ""
            ff.sh(["git", "merge", "--abort"], cwd=wt)
            if not files:
                raise Stop(f"{t}: cannot merge {fl.trunk}: {(err or out)[-300:]}")
            send_back(fl, st, f"it conflicts with {fl.trunk}", f"Merge `{trunk}` into the branch and keep both sides' behaviour. Conflicts:\n{files}")
        say(f"{t}: {fl.trunk} merged in")
        if fl.f.get("gate_cmd"):
            must_pass("gate", fl.f["gate_cmd"])
    # Not only after a merge: the check runs lint, types and tests, and a size limit of the production build is in none of them.
    if fl.f.get("build_cmd"):
        must_pass("build", fl.f["build_cmd"])
    if behind != "0":
        def push():
            code, out, err = ff.sh(["git", "push", "-q", fl.remote, f"HEAD:{st['branch']}"], cwd=wt, timeout=3600)
            with open(push_log, "w") as f:
                f.write(out + chr(10) + err)
            return code == 0, digest(out + chr(10) + err)
        push_log = os.path.join(fl.pack(t), "land-push.log")
        ok, tail = twice(fl, st, "the push", push, say, push_log)
        if not ok:
            ff.sh(["git", "reset", "-q", "--keep", remote], cwd=wt)
            short, long = blame(run, fl, remote, trunk, tail)
            send_back(fl, st, f"the push hook fails once {fl.trunk} is merged in{short}", f"{long}Log: {push_log}\n\n```\n{tail}\n```")
        sha = run.git("rev-parse", "HEAD", cwd=wt)
        st["head"] = sha
        fl.save(st, "trunk_merged", head=sha)
    before = run.git("rev-parse", trunk)
    n, merged = merge_pr(fl, st, sha)
    st.update(step="landed", landed=ff.now(), pr=n, merge=merged)
    st.pop("waiting", None)
    fl.save(st, "landed", pr=n, merge=merged)
    say(f"{t}: landed, #{n} at {str(merged)[:9]}")
    ff.sh([ff.FLEET, "log", "add", "--ticket", t, "--role", "pm", "--executor", "claude", "--model", "script", "--outcome", "done",
           "--cwd", fl.repo, "--force"], timeout=60)
    names = (fl.cfg.get("plane") or {}).get("states") or {}
    for x in (t, *landed_with(fl, t, sha, before, n, merged, say)):
        ff.sh([ff.FLEET, "plane", "workitem", json.dumps({"action": "update", "workitem_identifier": x, "state": names.get("merged") or "Merged"})], timeout=90)
    for d in (wt, *(os.path.join(os.path.dirname(wt), f"check-{t}-{r}") for r in ("tester", "reviewer"))):
        if os.path.isdir(d):
            ff.sh(["git", "worktree", "remove", d], cwd=fl.repo, timeout=300)   # no --force: unsaved work keeps its folder
    env = deploy or fl.f.get("deploy_env")
    if env and merged:
        code, out, err = ff.sh([ff.FLEET, "deploy", env, "--sha", merged, "--cwd", fl.repo], timeout=1800)
        say(out or err)
        if code:
            fl.fc.write_jsonl(held_path(fl), [{"ts": ff.now(), "ticket": t, "env": env, "sha": merged}])
            raise Stop(f"{t}: merged, but the {env} deploy did not finish (exit {code}). Nothing else lands until it does, "
                       f"except its repair with --fixes-trunk")
        if os.path.exists(held_path(fl)):
            os.remove(held_path(fl))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fleet land")
    ap.add_argument("ticket")
    ap.add_argument("run", nargs="?", help="known-red: the run's id")
    ap.add_argument("--tickets", help="known-red: the tickets that cover its failures")
    ap.add_argument("--fixes-trunk", action="store_true")
    ap.add_argument("--again", action="store_true", help="a landing sent it back for a cause outside its code: land the checked commit")
    ap.add_argument("--deploy")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--cwd")
    a = ap.parse_args(argv)
    if a.ticket == "selftest":
        return run_selftest()
    fl = ff.Flow(a.cwd)
    if a.ticket == "known-red":
        try:
            print(known_red(fl, a.run, a.tickets))
            return 0
        except Stop as e:
            print(str(e), file=sys.stderr)
            return e.code
    lock = f"land-{fl.project}"
    if not fl.take(lock):
        print("another ticket is landing now; run this again when it is done", file=sys.stderr)
        return 3
    try:
        return land(fl, a.ticket.strip().upper(), a.fixes_trunk, a.deploy, a.dry_run, again=a.again)
    except (Stop, ff.NeedsPM) as e:
        print(str(e), file=sys.stderr)
        return getattr(e, "code", 3)
    finally:
        fl.drop(lock)


def held_path(fl):
    return fl.fc.state_file("deploy-held", fl.project)


def not_live(fl):
    """Why the last merge still holds the next one, or None. Asked from the environment itself: somebody may have repaired it."""
    row = (fl.fc.read_jsonl(held_path(fl)) or [None])[-1]
    if not row:
        return None
    code, _, _ = ff.sh([ff.FLEET, "deploy", row["env"], "--sha", row["sha"], "--no-trigger", "--timeout", "0", "--cwd", fl.repo], timeout=120)
    if code == 0:
        os.remove(held_path(fl))
        return None
    return (f"{row['env']} does not serve {row['ticket']} ({row['sha'][:9]}) yet, its deploy failed. One more merge would only fail there too. "
            f"Land the ticket that repairs it with --fixes-trunk")


def run_selftest():
    ok = [True]

    def check(name, got, want):
        ok[0] &= got == want
        print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
    selftest(check)
    print("selftest passed" if ok[0] else "selftest FAILED")
    return 0 if ok[0] else 1


FAKE_GH = r'''#!/usr/bin/env python3
"""A stand-in for gh: `pr merge` really merges into the bare origin."""
import json, os, subprocess, sys
a = sys.argv[1:]; d = os.environ["LAND_TEST"]
open(os.path.join(d, "gh.txt"), "a").write(" ".join(a) + "\n")
if a[:2] == ["run", "list"]:
    print(json.dumps([{"conclusion": "cancelled", "createdAt": "now", "url": "u"}, {"conclusion": open(os.path.join(d, "trunk")).read(), "createdAt": "today", "url": "u", "databaseId": int(open(os.path.join(d, "run")).read())}]))
elif a[:2] == ["pr", "list"]: print("[]")
elif a[:2] == ["pr", "create"]:
    open(os.path.join(d, "head"), "w").write(a[a.index("--head") + 1]); print("https://x/pull/7")
elif a[:2] == ["pr", "merge"]:
    w = os.path.join(d, "ghclone"); g = lambda *x, c=w: subprocess.run(["git", *x], cwd=c, check=True, capture_output=True, text=True).stdout.strip()
    subprocess.run(["rm", "-rf", w]); g("clone", "-q", os.path.join(d, "origin.git"), w, c=d); g("config", "user.email", "t@example.com"); g("config", "user.name", "t")
    b = "origin/" + open(os.path.join(d, "head")).read()
    if g("rev-parse", b) != a[a.index("--match-head-commit") + 1]: sys.exit("head moved")
    g("merge", "-q", "--no-ff", "-m", "pr", b); g("push", "-q", "origin", "HEAD:main"); open(os.path.join(d, "merged"), "w").write(g("rev-parse", "HEAD"))
elif a[:2] == ["pr", "view"]: print(json.dumps({"state": "MERGED", "mergeCommit": {"oid": open(os.path.join(d, "merged")).read()}}))
'''


def selftest(check):
    import contextlib
    import io
    import shutil
    import tempfile
    global GH, RETRY_WAIT
    fc = ff.fleetctl()
    d = tempfile.mkdtemp(prefix="fleetland-")
    keep = (fc.STATE_HOME, fc.load_registry, ff.FLEET, GH, ff.ensure_serving, RETRY_WAIT)
    try:
        RETRY_WAIT = 0
        os.environ["LAND_TEST"] = d
        os.environ.pop("NX_DAEMON", None)
        fc.STATE_HOME = os.path.join(d, "home")
        os.makedirs(fc.STATE_HOME)
        fc.load_registry = lambda cwd=None, project=None: {"_project": "app"}
        ff.ensure_serving = lambda fl: False
        ff.FLEET, GH = "true", os.path.join(d, "gh")
        with open(GH, "w") as f:
            f.write(FAKE_GH)
        os.chmod(GH, 0o755)
        trunk = lambda v: open(os.path.join(d, "trunk"), "w").write(v)
        run_id = lambda v: open(os.path.join(d, "run"), "w").write(str(v))
        trunk("success")
        run_id(1)
        g = lambda *x, cwd=None: subprocess.run(["git", *x], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
        repo = os.path.join(d, "app")
        g("init", "-q", "--bare", "-b", "main", os.path.join(d, "origin.git"))
        g("clone", "-q", os.path.join(d, "origin.git"), repo)
        g("config", "user.email", "t@example.com", cwd=repo)
        g("config", "user.name", "t", cwd=repo)
        os.makedirs(os.path.join(repo, ".plane"))
        cfgp = os.path.join(repo, ".plane", "config.json")
        cfg = {"git": {"trunk": "main"}, "fleet": {"flow": {"trunk_workflow": "ci.yml", "gate_cmd": "test ! -e broken.txt"}}}
        put = lambda path, text: open(os.path.join(repo, path), "w").write(text)
        put(".plane/config.json", json.dumps(cfg))
        put(".gitignore", ".claude/\n")
        put("a.txt", "one\n")
        g("add", "-A", cwd=repo)
        g("commit", "-qm", "first", cwd=repo)
        g("push", "-q", "origin", "HEAD:main", cwd=repo)

        def ticket(t, path, text):
            g("fetch", "-q", cwd=repo)
            g("checkout", "-q", "-B", f"feat/{t}", "origin/main", cwd=repo)
            put(path, text)
            g("add", "-A", cwd=repo)
            g("commit", "-qm", t, cwd=repo)
            g("push", "-q", "origin", "HEAD", cwd=repo)
            sha = g("rev-parse", "HEAD", cwd=repo)
            g("checkout", "-q", "--detach", "origin/main", cwd=repo)
            fl = ff.Flow(repo)
            os.makedirs(fl.pack(t), exist_ok=True)
            open(os.path.join(fl.pack(t), "ticket.md"), "w").write(f"# {t}: a name\n")
            fl.save({"ticket": t, "step": "passed", "branch": f"feat/{t}", "head": sha, "order": 1}, "passed")
            return fl

        def go(t, **kw):
            fl, said = ff.Flow(repo), []
            try:
                return land(fl, t, say=said.append, **kw), " ".join(said)
            except Stop as e:
                return e.code, str(e)
        ticket("LD-1", "b.txt", "b\n")
        ticket("LD-2", "c.txt", "c\n")
        ticket("LD-3", "a.txt", "two\n")
        ticket("LD-4", "a.txt", "three\n")
        ticket("LD-5", "broken.txt", "x\n")
        check("land: a dry run changes nothing", (go("LD-1", dry=True)[0], ff.Flow(repo).load("LD-1")["step"]), (0, "passed"))
        check("land: a passed ticket lands", (go("LD-1")[0], ff.Flow(repo).load("LD-1")["step"], ff.Flow(repo).load("LD-1")["pr"]), (0, "landed", 7))
        check("land: its worktree is gone", os.path.isdir(os.path.join(repo, ".claude/worktrees/LD-1")), False)
        # one branch that carries two other tickets: one waits for the PM, one passed; a third is at work, a fourth has no commit
        fl = ticket("LD-20", "t20.txt", "x\n")
        heads = {"LD-21": fl.load("LD-20")["head"], "LD-23": fl.load("LD-20")["head"], "LD-24": g("rev-parse", "origin/main", cwd=repo)}
        g("checkout", "-q", "feat/LD-20", cwd=repo)
        put("t22.txt", "y\n")
        g("add", "-A", cwd=repo)
        g("commit", "-qm", "LD-22", cwd=repo)
        g("push", "-q", "origin", "HEAD", cwd=repo)
        heads["LD-22"] = g("rev-parse", "HEAD", cwd=repo)
        g("checkout", "-q", "--detach", "origin/main", cwd=repo)
        for x, step in (("LD-21", "needs_pm"), ("LD-22", "passed"), ("LD-23", "fix"), ("LD-24", "needs_pm")):
            fl.save({"ticket": x, "step": step, "branch": f"feat/{x}", "head": heads[x], "order": 1, "waiting": {"reason": "design"}}, step)
        fl.save({**fl.load("LD-20"), "head": heads["LD-22"]}, "passed")
        code, said = go("LD-20")
        now = {x: ff.Flow(repo).load(x) for x in heads}
        check("land: tickets whose commits were all in the branch land with it, the others stay",
              (code, [now[x]["step"] for x in sorted(now)], now["LD-21"].get("landed_with"), "waiting" in now["LD-21"]),
              (0, ["landed", "landed", "fix", "needs_pm"], "LD-20", False))
        check("land: the PM hears which of them had not passed",
              ("LD-21: landed with LD-20, all its commits are in #7. Its own" in said, "LD-22: landed with LD-20, all its commits are in #7. Its own" in said),
              (True, False))
        trunk("failure")
        check("land: a red trunk takes nothing", (go("LD-2")[0], "red" in go("LD-2")[1]), (3, True))
        try:
            known_red(ff.Flow(repo), 1, "LD-9")
            check("land: a known red run needs the owner's switch", "accepted", "refused")
        except Stop as e:
            check("land: a known red run needs the owner's switch", "owner's choice" in str(e), True)
        hook = os.path.join(repo, ".git", "hooks", "commit-msg")
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        with open(hook, "w") as f:
            f.write('#!/bin/sh\nhead -1 "$1" | grep -qE "^(Merge .+ into |[a-z]+\\([a-z]+\\): )"\n')
        os.chmod(hook, 0o755)
        r = go("LD-2", fixes_trunk=True)
        os.remove(hook)
        check("land: except what repairs it, after the trunk is merged in, past a strict commit-msg hook", r[0], 0)
        trunk("success")
        check("land: the next one on the same file lands", go("LD-3")[0], 0)
        code, why = go("LD-4")
        st = ff.Flow(repo).load("LD-4")
        check("land: a conflict goes back to its owner", (code, "conflicts" in why, st["step"], st["enter"]), (4, True, "queued", "fix"))
        check("land: with the file named", "a.txt" in open(st["report"]).read(), True)
        code, why = go("LD-5")
        check("land: a red gate goes back too", (code, ff.Flow(repo).load("LD-5")["enter"]), (4, "fix"))
        check("land: what did not pass does not land", go("LD-4")[0], 3)
        flaky = os.path.join(repo, ".git", "hooks", "pre-push")
        mark = os.path.join(d, "pushed-once")

        def red(times):         # a push hook that fails this many times, then lets everything through
            open(mark, "w").write(str(times))
            with open(flaky, "w") as f:
                f.write(f'#!/bin/sh\necho "$NX_DAEMON" > {mark}-daemon\nn=$(cat {mark})\n[ "$n" -gt 0 ] || exit 0\necho $((n - 1)) > {mark}\necho "timed out: l.txt:3 and k.txt:1" >&2\n'
                        'printf "\\033[1m  ● sweep › reads a folder\\033[0m\\n\\n    EISDIR: read\\n" >&2\nseq 1 2000 >&2\necho "timed out: l.txt:3 and k.txt:1" >&2\nexit 1\n')
            os.chmod(flaky, 0o755)
        cfg["fleet"]["flow"]["build_cmd"] = "echo {trunk} > built.log; test ! -e big.scss"
        cfg["fleet"]["flow"]["deploy_env"] = "dev"
        put(".plane/config.json", json.dumps(cfg))
        ticket("LD-14", "big.scss", "too big\n")
        put(".plane/config.json", json.dumps(cfg))
        code, why = go("LD-14")
        check("land: a branch whose production build fails goes back before the merge, also with nothing to merge in",
              (code, "the build fails" in why, "once main" in why, ff.Flow(repo).load("LD-14")["enter"]), (4, True, False, "fix"))
        serves = lambda ok: open(os.path.join(d, "serves"), "w").write("0" if ok else "1")
        ff.FLEET = os.path.join(d, "fleet-deploy")
        with open(ff.FLEET, "w") as f:
            f.write(f'#!/bin/sh\n[ "$1" = deploy ] || exit 0\necho "$@" >> {d}/deploys\nexit $(cat {d}/serves)\n')
        os.chmod(ff.FLEET, 0o755)
        for n in ("LD-15", "LD-16", "LD-17"):
            ticket(n, f"{n}.txt", "x\n")
            put(".plane/config.json", json.dumps(cfg))
        serves(False)
        code, why = go("LD-15")
        check("land: merged, and the deploy failed", (code, "--fixes-trunk" in why, ff.Flow(repo).load("LD-15")["step"]), (3, True, "landed"))
        code, why = go("LD-16")
        check("land: then nothing else is merged", (code, "does not serve LD-15" in why, ff.Flow(repo).load("LD-16")["step"]), (3, True, "passed"))
        check("land: and asking does not deploy again", "--no-trigger" in open(os.path.join(d, "deploys")).read().splitlines()[-1], True)
        check("land: except the repair", (go("LD-16", fixes_trunk=True)[0], ff.Flow(repo).load("LD-16")["step"]), (3, "landed"))
        serves(True)
        check("land: once the environment serves it, the next one lands", (go("LD-17")[0], os.path.exists(held_path(ff.Flow(repo)))), (0, False))
        ff.FLEET = "true"
        for k in ("build_cmd", "deploy_env"):
            del cfg["fleet"]["flow"][k]
        put(".plane/config.json", json.dumps(cfg))
        ticket("LD-10", "j.txt", "j\n")
        ticket("LD-11", "k.txt", "k\n")
        ticket("LD-12", "l.txt", "l\n")
        check("land: (the trunk moves on)", go("LD-12")[0], 0)
        red(1)
        check("land: a push that is red once lands on the second try, and the log says so",
              (go("LD-10")[0], [r["event"] for r in fc.read_jsonl(ff.Flow(repo).log_path) if r["ticket"] == "LD-10"].count("flaky_gate")), (0, 1))
        event = [r for r in fc.read_jsonl(ff.Flow(repo).log_path) if r["event"] == "flaky_gate"][-1]
        check("land: and names the test that failed the first time, and keeps that log beside the second one",
              ("● sweep › reads a folder" in event["tail"], "\n7\n" in event["tail"], os.path.basename(event.get("log") or ""),
               [("EISDIR" in open(p).read()) if os.path.exists(p) else None
                for p in (os.path.join(ff.Flow(repo).pack("LD-10"), n) for n in ("land-push-first.log", "land-push.log"))]),
              (True, False, "land-push-first.log", [True, False]))
        check("land: a push hook starts no Nx daemon", open(f"{mark}-daemon").read().strip(), "false")
        red(2)
        code, why = go("LD-11")
        check("land: red twice goes back to its owner", (code, "push hook" in why, ff.Flow(repo).load("LD-11")["step"]), (4, True, "queued"))
        check("land: and names the file that came in from the trunk, not the ticket's own",
              ("l.txt (last changed by: pr)" in why, "k.txt (last" in why, "Find out first" in open(ff.Flow(repo).load("LD-11")["report"]).read()), (True, False, True))
        rep = open(ff.Flow(repo).load("LD-11")["report"]).read()
        check("land: the report names the test that failed long before the end of the log, and where the whole log is",
              ("● sweep › reads a folder\n    EISDIR: read" in rep, "\x1b[" in rep, "land-push.log" in rep and "\n7\n" in open(os.path.join(ff.Flow(repo).pack("LD-11"), "land-push.log")).read(), "\n7\n" in rep),
              (True, False, True, False))
        check("land: a short log is reported as it is", digest("FAIL a\nend"), "FAIL a\nend")
        check("land: and does not land by itself", go("LD-11")[0], 3)
        fl = ff.Flow(repo)
        st = fl.load("LD-11")
        fl.save({**st, "step": "fix"})
        check("land: --again is refused once somebody works on it", go("LD-11", again=True)[0], 3)
        fl.save({**st, "step": "stopped"})
        wt = os.path.join(repo, ".claude/worktrees/LD-11")
        g("commit", "-q", "--allow-empty", "-m", "a fix nobody checked", cwd=wt)
        check("land: --again takes no commit that nobody checked", (go("LD-11", again=True)[0], "nobody checked" in go("LD-11")[1]), (3, True))
        g("reset", "-q", "--hard", "HEAD~1", cwd=wt)
        fl.save({**st, "step": "stopped"})
        check("land: --again with a dry run changes nothing", (go("LD-11", again=True, dry=True)[0], ff.Flow(repo).load("LD-11")["step"]), (0, "stopped"))
        take_again(fl, fl.load("LD-11"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = ff.wait(ff.Flow(repo), 0)
        check("land: flow wait can read a ticket that lands again", (code in (0, 4, 5), "LD-11" in out.getvalue()), (True, False))
        fl.save({**fl.load("LD-11"), "step": "stopped", "enter": "fix", "report": st["report"]})
        check("land: --again lands the commit that passed", (go("LD-11", again=True)[0], ff.Flow(repo).load("LD-11")["step"]), (0, "landed"))
        os.remove(flaky)
        fl = ticket("LD-6", "f.txt", "f\n")
        st = fl.load("LD-6")
        st["head"] = "0" * 40
        fl.save(st)
        check("land: new commits after the check do not land", (go("LD-6")[0], "Check it again" in go("LD-6")[1]), (3, True))
        fl = ticket("LD-13", "m.txt", "m\n")
        os.remove(os.path.join(fl.pack("LD-13"), "ticket.md"))
        ff.FLEET = os.path.join(d, "fleet")
        with open(ff.FLEET, "w") as f:
            f.write("#!/bin/sh\necho '{\"name\": \"a name\", \"text\": \"\"}'\n")
        os.chmod(ff.FLEET, 0o755)
        check("land: the pull request is named after the ticket when its saved text is gone", pr_text(fl, fl.load("LD-13")), ("feat: a name (LD-13)", "a name"))
        ff.FLEET = "true"
        cfg["fleet"]["flow"]["land_on_known_red"] = True
        put(".plane/config.json", json.dumps(cfg))
        ticket("LD-8", "h.txt", "h\n")
        ticket("LD-9", "i.txt", "i\n")
        put(".plane/config.json", json.dumps(cfg))
        trunk("failure")
        check("land: with the switch on a new red run still holds", (go("LD-8")[0], "known-red 1" in go("LD-8")[1]), (3, True))
        try:
            known_red(ff.Flow(repo), 1, "")
            check("land: a failure without a ticket is not known", "accepted", "refused")
        except Stop as e:
            check("land: a failure without a ticket is not known", "without one is new" in str(e), True)
        known_red(ff.Flow(repo), 1, "LD-90, ld-91")
        check("land: a red run whose failures have tickets does not hold", go("LD-8")[0], 0)
        run_id(2)
        check("land: a newer red run holds again", go("LD-9")[0], 3)
        trunk("success")
        g("checkout", "-q", "--", ".", cwd=repo)
        fl = ticket("LD-7", "g.txt", "g\n")
        fl.cfg["deploy"] = {"environments": [{"name": "prod", "branch": "main"}]}
        try:
            code = land(fl, "LD-7", say=lambda s: None)
        except Stop as e:
            code = (e.code, "production" in str(e))
        check("land: never into a production branch", code, (3, True))
    finally:
        fc.STATE_HOME, fc.load_registry, ff.FLEET, GH, ff.ensure_serving, RETRY_WAIT = keep
        os.environ.pop("LAND_TEST", None)
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
