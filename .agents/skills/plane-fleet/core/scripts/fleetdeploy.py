#!/usr/bin/env python3
"""fleet deploy: trigger one environment's deploy and wait until it serves the merged commit.

With CI skipped, a merge into the trunk deploys nothing by itself. The PM then ran the deploy by
hand, polled the health URL until it showed the merged commit, and checked the web URL. Every
merge, the same three steps. This does them in one call.

  fleet deploy <env> --sha <sha> [--cwd DIR] [--timeout 900] [--no-trigger] [--json]

Stages, one line each, then DEPLOYED or FAILED:
  1. refuse an env listed in fleet.deploy_blocked (exit 3, nothing runs)
  2. run the env's `trigger` with bash in DIR, `{sha}` replaced by the full sha (skipped with
     --no-trigger or when no trigger is set, for a platform that deploys on push). Output lines
     are printed with secret-looking values masked; the exit code is printed.
  3. poll `health` every 15 s until the commit it reports matches the sha, or the timeout. With a `status` command it
     stops as soon as the platform says that the build failed, and prints the platform's reason
  4. `url` and `health` both return 200
Exit 0 deployed, 1 failed, 2 usage (unknown env, no sha), 3 refused.

Config (`deploy.environments[]` in .plane/config.json, by name):
  trigger              shell command; reads its own secrets (an ssh call to a server script)
  health_commit_field  dotted path into the health JSON; default tries commit, version.commit, gitSha
  status               shell command asked between two polls, `{sha}` replaced, `{since}` too (UTC, when this deploy began).
                       Exit 3: the platform's build of that sha failed, and the output is the reason. Any other exit: wait on
The per-user override may hold `trigger` for an env; its environments merge by name.
Standard library only. Python 3.9.
"""
import json, os, re, subprocess, sys, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
OK, FAILED, USAGE, REFUSED = 0, 1, 2, 3
DEFAULT_FIELDS = ("commit", "version.commit", "gitSha")
SECRET = re.compile(r"(?i)((?:[a-z0-9_-]*(?:token|secret|password|passwd|key))[\"']?\s*[=:]\s*[\"']?)([^\s\"'&,;]+)")
BEARER = re.compile(r"(?i)(bearer\s+)(\S+)")


def mask(line):
    return BEARER.sub(r"\1***", SECRET.sub(r"\1***", line))


def environments(base, user):
    """deploy.environments from the repo file, each overlaid by the user's entry of the same name."""
    envs = [dict(e) for e in ((base.get("deploy") or {}).get("environments") or []) if isinstance(e, dict)]
    by = {e.get("name"): e for e in envs}
    for e in ((user.get("deploy") or {}).get("environments") or []):
        if not isinstance(e, dict):
            continue
        if e.get("name") in by:
            by[e["name"]].update(e)
        else:
            envs.append(dict(e))
            by[e.get("name")] = envs[-1]
    return envs


def load(cwd):
    """(environments merged by name, fleet.deploy_blocked) for the repo at cwd."""
    sys.path.insert(0, HERE)
    import fleetctl
    top = fleetctl.git(cwd, "rev-parse", "--show-toplevel") or cwd
    base = fleetctl.read_json(os.path.join(top, ".plane", "config.json"), {}) or {}
    user = fleetctl.read_json(os.path.join(fleetctl.STATE_HOME, "projects", f"{fleetctl.project_of(cwd)}.json"), {}) or {}
    cfg = fleetctl.deep_merge(base, user)
    return environments(base, user), list((cfg.get("fleet") or {}).get("deploy_blocked") or [])


def dig(obj, path):
    for part in path.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return None
        obj = obj[part]
    return obj if isinstance(obj, str) and obj else None


def same_commit(deployed, sha):
    a, b = (deployed or "").strip().lower(), (sha or "").strip().lower()
    if len(a) < 7 or len(b) < 7:
        return False
    return a.startswith(b) or b.startswith(a)


def fetch(url, timeout=10):
    """(status, body) for a GET; status 0 when the server could not be reached."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "fleet-deploy"}), timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return 0, ""


def deployed_commit(body, field=None):
    try:
        data = json.loads(body)
    except Exception:
        return None
    for f in ([field] if field else DEFAULT_FIELDS):
        v = dig(data, f)
        if v:
            return v
    return None


def build_failed(cmd, sha, since, cwd):
    """The platform's reason when it says that the build failed (exit 3), else None. A command that cannot answer proves nothing."""
    if not cmd:
        return None
    try:
        r = subprocess.run(["bash", "-c", cmd.replace("{sha}", sha).replace("{since}", since)], cwd=cwd, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=30)
    except subprocess.TimeoutExpired:
        return None
    return r.stdout.strip().splitlines()[-20:] if r.returncode == 3 else None


def deploy(env, sha, cwd, timeout=900, interval=15, trigger=True, say=print):
    """Run stages 2-4 for one env. Returns (exit code, stages)."""
    stages = []

    def stage(name, ok, detail):
        stages.append({"stage": name, "ok": ok, "detail": detail})
        say(f"{name}: {'ok' if ok else 'FAILED'} · {detail}" if ok is not None else f"{name}: {detail}")
        return ok

    def done(code):
        say(f"{'DEPLOYED' if code == OK else 'FAILED'} {env.get('name')} {sha[:12]}")
        return code, stages

    start = time.time()
    # a minute of slack for the two clocks; without a trigger the build may have begun long before this command
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start - 60 if trigger and env.get("trigger") else 0))
    cmd = env.get("trigger")
    if not trigger:
        stage("trigger", None, "skipped (--no-trigger)")
    elif not cmd:
        stage("trigger", None, "none configured, waiting for the platform to deploy")
    else:
        full = cmd.replace("{sha}", sha)
        say(f"trigger: running in {cwd}")
        try:
            p = subprocess.Popen(["bash", "-c", full], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in p.stdout:
                say("  | " + mask(line.rstrip("\n")))
            code = p.wait(timeout=max(1, timeout - (time.time() - start)))
        except subprocess.TimeoutExpired:
            p.kill()
            stage("trigger", False, "timed out")
            return done(FAILED)
        if not stage("trigger", code == 0, f"exit {code}"):
            return done(FAILED)

    health = env.get("health")
    if not health:
        stage("health", False, "no health URL configured; cannot confirm the commit")
        return done(FAILED)
    field = env.get("health_commit_field")
    seen, last = None, None
    while True:
        status, body = fetch(health)
        seen = deployed_commit(body, field) if status == 200 else None
        if same_commit(seen, sha):
            stage("commit", True, f"{health} reports {seen[:12]} after {int(time.time() - start)} s")
            break
        why = build_failed(env.get("status"), sha, since, cwd)
        if why is not None:
            for line in why:
                say("  | " + mask(line))
            stage("build", False, f"the platform's build of {sha[:12]} failed, seen after {int(time.time() - start)} s")
            return done(FAILED)
        if time.time() - start + interval > timeout:
            stage("commit", False, f"{health} still reports {(seen or 'no commit')[:12]} (status {status}) after {int(time.time() - start)} s")
            return done(FAILED)
        if (seen, status) != last:      # one line per change, not one per poll
            say(f"commit: waiting · {health} reports {(seen or 'no commit')[:12]} (status {status})")
            last = (seen, status)
        time.sleep(interval)

    bad = False
    for name in ("url", "health"):
        u = env.get(name)
        if not u:
            stage(name, None, "not configured")
            continue
        status, _ = fetch(u)
        bad |= not stage(name, status == 200, f"{u} {status}")
    return done(FAILED if bad else OK)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="fleet deploy", description="Trigger an environment's deploy and wait for the merged commit.")
    ap.add_argument("env", nargs="?"); ap.add_argument("--sha"); ap.add_argument("--cwd")
    ap.add_argument("--timeout", type=int, default=900); ap.add_argument("--interval", type=float, default=15, help=argparse.SUPPRESS)
    ap.add_argument("--no-trigger", action="store_true"); ap.add_argument("--json", action="store_true")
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
    if not a.env or not a.sha:
        ap.print_usage(sys.stderr)
        return USAGE
    cwd = os.path.abspath(a.cwd or os.getcwd())
    envs, blocked = load(cwd)
    lines = []
    say = lines.append if a.json else print

    def out(code, stages):
        if a.json:
            print(json.dumps({"env": a.env, "sha": sha, "result": "DEPLOYED" if code == OK else ("REFUSED" if code == REFUSED else "FAILED"),
                              "exit": code, "stages": stages, "lines": lines}, indent=2))
        return code
    sha = a.sha
    if a.env in blocked:
        say(f"refused: {a.env} is in fleet.deploy_blocked; deploy it by hand only with the owner's word")
        say(f"FAILED {a.env} {sha[:12]}")
        return out(REFUSED, [{"stage": "blocked", "ok": False, "detail": "fleet.deploy_blocked"}])
    env = next((e for e in envs if e.get("name") == a.env), None)
    if not env:
        print(f"deploy: no environment named {a.env!r} in deploy.environments ({', '.join(str(e.get('name')) for e in envs) or 'none'})",
              file=sys.stderr)
        return USAGE
    r = subprocess.run(["git", "-C", cwd, "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"], capture_output=True, text=True)
    if r.returncode == 0 and r.stdout.strip():
        sha = r.stdout.strip()
    return out(*deploy(env, sha, cwd, a.timeout, a.interval, not a.no_trigger, say))


def selftest(check):
    import contextlib, http.server, io, shutil, tempfile, threading
    sha = "0123456789abcdef0123456789abcdef01234567"
    state = {"health": {"version": {"commit": sha}}, "web": 200}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                body, code = json.dumps(state["health"]).encode(), 200
            else:
                body, code = b"<html></html>", state["web"]
            self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    d = tempfile.mkdtemp(prefix="fleetdeploy-")
    env = {"name": "dev", "url": base + "/", "health": base + "/health", "trigger": "true"}

    def run(e, **kw):
        lines = []
        code, _ = deploy(e, sha, d, timeout=kw.pop("timeout", 5), interval=0.2, say=lines.append, **kw)
        return code, lines
    try:
        code, lines = run(env)
        check("deploy: trigger true, health on the commit, url 200 -> DEPLOYED", (code, lines[-1].startswith("DEPLOYED")), (OK, True))
        check("deploy: the trigger exit code is printed", any(l == "trigger: ok · exit 0" for l in lines), True)
        code, lines = run({**env, "trigger": "exit 4"})
        check("deploy: a failing trigger fails with its exit code", (code, any("exit 4" in l for l in lines)), (FAILED, True))
        code, lines = run({**env, "trigger": "echo API_TOKEN=abc123 password: hunter2 Authorization: Bearer xyz789; echo deploy {sha}"})
        text = "\n".join(lines)
        check("deploy: secret values in the trigger output are masked",
              (code, "abc123" in text or "hunter2" in text or "xyz789" in text, "API_TOKEN=***" in text), (OK, False, True))
        check("deploy: {sha} becomes the full sha", f"deploy {sha}" in text, True)
        state["health"] = {"build": {"sha": sha[:7]}}
        code, _ = run({**env, "health_commit_field": "build.sha"})
        check("deploy: health_commit_field and a short sha match", code, OK)
        state["health"] = {"gitSha": "f" * 40}
        code, lines = run(env, timeout=1)
        check("deploy: a health on another commit times out as FAILED", (code, lines[-1].startswith("FAILED")), (FAILED, True))
        t0 = time.time()
        code, lines = run({**env, "status": "echo 'style.scss is 943 bytes over, api_token=abc123'; echo {since} {sha} > asked; exit 3"}, timeout=60)
        text = "\n".join(lines)
        check("deploy: a build that the platform calls failed stops the wait and gives the reason",
              (code, "943 bytes over" in text, "abc123" in text, any(l.startswith("build: FAILED") for l in lines), time.time() - t0 < 30),
              (FAILED, True, False, True, True))
        check("deploy: the status command gets the sha and the time", re.fullmatch(r"20\d\d-\S+Z " + sha, open(os.path.join(d, "asked")).read().strip()) is not None, True)
        code, lines = run({**env, "status": "echo no answer; exit 1"}, timeout=1)
        check("deploy: a status command that cannot answer proves nothing", (code, any(l.startswith("commit: FAILED") for l in lines)), (FAILED, True))
        state["health"], state["web"] = {"commit": sha}, 502
        code, lines = run(env)
        check("deploy: a web url that is not 200 fails", (code, any(l.startswith("url: FAILED") for l in lines)), (FAILED, True))
        state["web"] = 200
        code, lines = run({**env, "trigger": "exit 9"}, trigger=False)
        check("deploy: --no-trigger skips the trigger", (code, "trigger: skipped (--no-trigger)" in lines), (OK, True))
        envs = environments({"deploy": {"environments": [{"name": "dev", "url": "u", "health": "h"}, {"name": "prod", "url": "p"}]}},
                            {"deploy": {"environments": [{"name": "dev", "trigger": "ssh srv deploy {sha}"}]}})
        check("deploy: the private override adds a trigger by env name",
              [(e["name"], e.get("url"), e.get("trigger")) for e in envs], [("dev", "u", "ssh srv deploy {sha}"), ("prod", "p", None)])
        # the CLI: a blocked env is refused with exit 3 before anything runs
        os.makedirs(os.path.join(d, ".plane"))
        json.dump({"deploy": {"environments": [{**env, "name": "prod", "trigger": "touch ran"}]}, "fleet": {"deploy_blocked": ["prod"]}},
                  open(os.path.join(d, ".plane", "config.json"), "w"))
        with contextlib.redirect_stdout(io.StringIO()) as o:
            code = main(["prod", "--sha", sha, "--cwd", d])
        check("deploy: an env in fleet.deploy_blocked is refused with exit 3",
              (code, os.path.exists(os.path.join(d, "ran")), "refused" in o.getvalue()), (REFUSED, False, True))
        with contextlib.redirect_stdout(io.StringIO()) as o:
            code = main(["prod", "--sha", sha, "--cwd", d, "--json"])
        check("deploy: --json prints one object", (code, json.loads(o.getvalue())["result"]), (REFUSED, "REFUSED"))
    finally:
        srv.shutdown()
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
