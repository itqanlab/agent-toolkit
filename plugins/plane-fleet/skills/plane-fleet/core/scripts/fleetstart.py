#!/usr/bin/env python3
"""fleet start / fleet startsize: every agent starts from one small start file, and the fleet
measures what each agent really started with.

  fleet start <TICKET> --role engineer|tester|reviewer|planner [--cwd DIR] [--out FILE]
              [--slot S] [--pr N] [--branch B] [--base B] [--head SHA] [--mode spec|verify]
              [--paths p1,p2] [--extra FILE] [--ticket-file FILE] [--json]
      Writes one start file, in this order: the role card, the ticket's work pack
      (<state_home>/packs/<project>/<TICKET>/work-pack.md, or the ticket body when there is none),
      the failing tests or the check list (fleet spec, fleet paths), the stack packs picked by the
      paths the ticket owns (config fleet.stack_packs), the PM's own lines (--extra), and a "Read
      when needed" list of links. Default out: <state_home>/packs/<project>/<TICKET>/start-<role>.md.
      Prints the path, its size in bytes and an estimated token count. The same file is the
      brief of a Claude agent ("Read your start file at <path>") and the --brief of a lane.

  fleet startsize [--since ISO] [--until ISO] [--project P] [--cwd DIR] [--json] [--claude-dir D]
      Each sub-agent's first-call context (input + cache writes + cache reads of its first API
      call) per role, against fleet.start_budget, with every agent over its role's budget named.
      Codex lanes are read from their session files (first token record), opencode and Claude
      CLI lanes from the lane's events.jsonl. Exit 3 when any agent is over budget.

Why (2026-12-03, 80 sub-agents of one run): fleet agents started at about 20k tokens, general
agents at about 56k, and briefs carried whole role files. A small start file plus links keeps
every later call small too, and the budget makes a fat start visible in `fleet status`.
Standard library only.
"""
import argparse
import fnmatch
import glob
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# 4.0 (ATK-67): every fleet role has a start file, whichever executor runs it. The scanner and the
# board have no card of their own: their role files are short enough to be one.
ROLES = ("engineer", "tester", "reviewer", "planner", "scanner", "board")
BUDGET_ROLES = ("engineer", "tester", "reviewer", "planner", "scanner", "board")
DEFAULT_BUDGET = {"engineer": 25000, "tester": 25000, "reviewer": 20000, "planner": 25000, "scanner": 15000, "board": 15000}
CARDS = {"engineer": "engineering/engineer/card.md", "tester": "engineering/tester/card.md",
         "reviewer": "engineering/reviewer/card.md", "planner": "core/planner/card.md",
         "scanner": "core/scanner/role.md", "board": "core/board/role.md"}
MARK = "<!-- fleet start file v1 -->"
START_RE = re.compile(r"start-(engineer|tester|reviewer|planner|scanner|board)\.md\b")
AGENT_ROLE = {"fleet-engineer": "engineer", "fleet-tester": "tester", "fleet-reviewer": "reviewer",
              "fleet-planner": "planner", "fleet-scanner": "scanner", "fleet-board": "board"}
LOG_ROLE = {"engineer": "engineer", "worker": "engineer", "rework": "engineer", "tester": "tester", "retest": "tester",
            "review": "reviewer", "reviewer": "reviewer", "planner": "planner", "scan": "scanner", "scanner": "scanner",
            "board": "board", "plane": "board"}
PATH_TOKEN = re.compile(r"(?<![\w@/.-])((?:[\w.-]+/)+[\w.*-]*)")

# What each role may need later, with the moment it is needed. Links only, never content.
READ_LATER = {
    "engineer": [
        ("engineering/engineer/role.md", "the long role, when this card does not answer a question"),
        ("engineering/references/standing-brief.md", "once, before your first command in the repo"),
        ("engineering/engineer/skills/investigate.md", "the investigate gate, before the first line of code"),
        ("engineering/engineer/skills/worktree.md", "when you set up your worktree"),
        ("engineering/engineer/skills/build.md", "when you implement (spec, path list, case list)"),
        ("engineering/engineer/skills/open-pr.md", "local gate, browser walk, self-review, PR"),
        ("engineering/engineer/skills/follow-ups.md", "you found work outside the ticket"),
        ("engineering/references/brief-checklist.md", "the CHECKLIST items your brief names"),
        ("engineering/references/ticket-rules.md", "before you file a ticket (§1 the filing ladder)"),
        ("engineering/references/verdict-tags.md", "a rework: what the tags in the verdict mean"),
        ("core/references/plane-api.md", "before your first board query"),
        ("core/references/non-claude-adapter.md", "you run as a Codex or opencode lane"),
    ],
    "tester": [
        ("engineering/tester/role.md", "the long role: §0 slot rules and the bring-up recipe"),
        ("engineering/references/standing-brief.md", "once, before your first command in the repo"),
        ("engineering/tester/skills/spec.md", "spec mode, or the verify session after it"),
        ("engineering/tester/skills/case-list.md", "a case-list session"),
        ("engineering/tester/skills/blind-check.md", "Phase A"),
        ("engineering/tester/skills/review-and-test.md", "Phase B"),
        ("engineering/tester/skills/verdict.md", "approve or rework, teardown, report"),
        ("engineering/references/verdict-tags.md", "when you record `fleet verdict`"),
        ("engineering/references/case-list.md", "a CASE LIST: comment is on the ticket"),
        ("engineering/references/ticket-rules.md", "before you file a ticket (§1 the filing ladder)"),
        ("core/references/plane-api.md", "before your first board query"),
        ("core/references/non-claude-adapter.md", "you run as a Codex or opencode lane"),
    ],
    "reviewer": [
        ("engineering/references/verdict-tags.md", "a tag or a blocking rule is unclear"),
        ("engineering/references/ticket-rules.md", "a finding may be out of the ticket's scope"),
        ("core/references/plane-api.md", "before your first board query"),
        ("core/references/non-claude-adapter.md", "you run as a Codex or opencode lane"),
    ],
    "planner": [
        ("core/planner/role.md", "the long role, when this card does not answer a question"),
        ("engineering/references/ticket-rules.md", "§2 size and shape, before you shape tickets"),
        ("core/planner/skills/write-ticket.md", "you investigate an outcome or write a ticket body"),
        ("core/references/config-schema.md", "a config key the plan depends on"),
        ("core/references/plane-api.md", "before your first board query"),
        ("core/references/non-claude-adapter.md", "you run as a Codex or opencode lane"),
    ],
    "scanner": [
        ("core/references/plane-api.md", "before your first board query"),
        ("core/references/non-claude-adapter.md", "you run as a Codex or opencode lane"),
    ],
    "board": [
        ("core/references/plane-api.md", "before your first call: every call, its cost, how to read a write back"),
        ("engineering/references/ticket-rules.md", "the filing ladder, the size table and the shape rules"),
        ("core/planner/skills/write-ticket.md", "§0, §3 and §4: the board, the ticket template, the filing rules"),
        ("core/references/non-claude-adapter.md", "you run as a Codex or opencode lane"),
    ],
}


def fleetctl():
    sys.path.insert(0, HERE)
    import fleetctl as fc
    return fc


def est_tokens(n_bytes):
    """About four bytes a token for English and code; good enough to see a fat file."""
    return int(round(n_bytes / 4.0))


def fleet_cfg(fc, cwd):
    try:
        cfg = fc.project_config(cwd)
    except Exception:
        cfg = {}
    return cfg, (cfg.get("fleet") or {})


def budgets(cfg):
    """fleet.start_budget (or a top-level start_budget) over the defaults."""
    out = dict(DEFAULT_BUDGET)
    for src in ((cfg.get("fleet") or {}).get("start_budget"), cfg.get("start_budget")):
        if isinstance(src, dict):
            for k, v in src.items():
                try:
                    out[k] = int(v)
                except (TypeError, ValueError):
                    pass
    return out


def stack_pack_cfg(cfg):
    for src in ((cfg.get("fleet") or {}).get("stack_packs"), cfg.get("stack_packs")):
        if isinstance(src, list):
            return [p for p in src if isinstance(p, dict) and p.get("glob") and p.get("file")]
    return []


def pack_dir(fc, project, ticket):
    return os.path.join(fc.STATE_HOME, "packs", project or "default", ticket)


def read_text(path):
    try:
        with open(os.path.expanduser(path), errors="replace") as f:
            return f.read()
    except OSError:
        return None


def git(cwd, *args, timeout=60):
    try:
        r = subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


# ---------------------------------------------------------------- owned paths and stack packs
def path_of(item):
    """'libs/x/a.ts:12 what' -> 'libs/x/a.ts'."""
    tok = (item or "").strip().split()[0] if (item or "").strip() else ""
    return re.sub(r":\d+.*$", "", tok).strip("`'\",;()")


def paths_in_text(text):
    out = []
    for m in PATH_TOKEN.finditer(text or ""):
        p = m.group(1).strip("`'\",;:().")
        if p and not p.startswith(("http", "www.")) and "//" not in p and p not in out:
            out.append(p)
    return out


def branch_paths(cwd, base, branch):
    if not (base and branch):
        return []
    out = git(cwd, "diff", "--name-only", f"origin/{base}...origin/{branch}")
    return [l for l in (out or "").splitlines() if l.strip()]


def glob_hit(pattern, path):
    p = path.lstrip("./")
    pats = [pattern]
    if "/**" in pattern:
        pats.append(pattern.replace("/**", "", 1))  # libs/client/** also covers libs/client itself
    return any(fnmatch.fnmatch(p, x) or fnmatch.fnmatch(p.rstrip("/") + "/x", x) for x in pats)


def pick_stack_packs(packs, paths, role):
    """[(pack, [paths it matched])] in config order, each pack once."""
    out = []
    by_file = {}
    for pk in packs:
        roles = pk.get("roles")
        if roles and role not in roles:
            continue
        hits = [p for p in paths if glob_hit(pk["glob"], p)]
        if not (hits or pk.get("always")):
            continue
        # Several globs may name one pack file (client app and client libs): include it once.
        key = pk.get("file")
        if key in by_file:
            prev = out[by_file[key]][1]
            prev.extend(h for h in hits if h not in prev)
            continue
        by_file[key] = len(out)
        out.append((pk, hits))
    return out


# ---------------------------------------------------------------- the start file
def spec_section(fc, project, ticket, role):
    """The failing tests (fleet spec) or the check list, and the path list."""
    import fleetspec
    import fleetrework
    L = []
    st = fleetspec.state(fleetspec.rows_for(fc, project, ticket))
    if st["waived"]:
        L.append(f"No spec: waived by the PM ({st['waived'].get('reason') or 'no reason given'}).")
    elif st["marked"]:
        L.append(f"The spec is the definition of done: tests written red at `{str(st['base'])[:12]}`.")
        L.append("Files:")
        L += [f"- `{f}`" for f in st["files"]]
        if st.get("run"):
            L.append(f"Run them with: `{st['run']}`")
        if role == "engineer":
            L.append("Make them green without editing them; then `fleet spec green "
                     f"{ticket} --log <file>`. A test that contradicts the ticket is a `SPEC DISPUTE:` comment.")
        g = st.get("green")
        if g:
            L.append(f"Last green record: `{str(g.get('sha') or '')[:12]}` at {g.get('ts')}.")
    else:
        L.append("No spec recorded (`fleet spec show " + ticket + "`). The check list is:")
        L.append("- every acceptance criterion and case in the work pack or the ticket, each walked or run;")
        L.append("- the `CASE LIST:` comment on the ticket, when there is one;")
        if role == "engineer":
            L.append("- the `CHECKLIST:` items in the PM's lines below (`engineering/references/brief-checklist.md`).")
    decided, items, none = fleetrework.path_list(fleetrework.rows(fc, "paths", project, ticket))
    L.append("")
    if items:
        L.append("Path list (`fleet paths show`): every item holds the rule, in the same round.")
        L += [f"{i}. {p}" for i, p in enumerate(items, 1)]
    elif none is not None:
        L.append(f"Path list: one place ({none}).")
    else:
        L.append("Path list: none recorded yet.")
    return L, items


def build(fc, a, cwd):
    """(text, info) for one start file."""
    reg = fc.load_registry(cwd)
    project = reg.get("_project")
    cfg, fcfg = fleet_cfg(fc, cwd)
    top = (git(cwd, "rev-parse", "--show-toplevel") or "").strip() or cwd
    trunk = (cfg.get("git") or {}).get("trunk") or "main"
    root = fc.FLEET_ROOT
    ticket = a.ticket
    pdir = pack_dir(fc, project, ticket)
    notes = []

    L = [MARK, f"# Start file: {a.role} for {ticket}", ""]
    meta = [f"Fleet folder: {root}", f"Repo: {top}", f"Project: {project}", f"Ticket: {ticket}", f"Role: {a.role}"]
    if a.mode:
        meta.append(f"Mode: {a.mode}")
    if a.slot:
        meta.append(f"Slot: {a.slot}")
    if a.pr:
        meta.append(f"PR: #{a.pr}")
    if a.branch:
        meta.append(f"Branch: {a.branch}")
    meta.append(f"Base: {a.base or trunk}")
    # A reviewer or a verifying tester checks one commit. Stamp the branch's current remote head
    # when the PM did not give one, so the file never carries an older round's head (2026-12-04: a
    # reviewer re-reviewed the previous round's head from a start file nobody rebuilt).
    checks = a.role == "reviewer" or (a.role == "tester" and (a.mode or "verify") != "spec")
    if checks and not a.head and a.branch:
        out = git(top, "ls-remote", "origin", f"refs/heads/{a.branch}") or ""
        if out.split():
            a.head = out.split()[0][:12]
            notes.append(f"Head: {a.head} is the branch's remote head now")
    if a.head:
        meta.append(f"Head: {a.head}")
    elif checks:
        notes.append("no Head: line: pass --head or --branch, so run-lane can refuse a stale start file")
    L += [f"- {m}" for m in meta]
    L += ["", f"Paths written `core/...` and `engineering/...` are under {root}. Use the Plane MCP for every "
               "Plane read and write; load its tools in one ToolSearch call before the first one.", ""]

    # 1. role card
    card = read_text(os.path.join(root, CARDS[a.role]))
    L.append("## 1. Role card")
    L.append("")
    if card is None:
        L.append(f"(card missing: {os.path.join(root, CARDS[a.role])}; read the long role file in the list below)")
        notes.append("role card missing")
    else:
        L.append(re.sub(r"^# ", "### ", card.strip(), count=1))
    L.append("")

    # 2. work pack
    L.append("## 2. Work pack")
    L.append("")
    wp_path = os.path.join(pdir, "work-pack.md")
    wp = read_text(wp_path)
    if wp and wp.strip():
        L.append(f"(from {wp_path})")
        L.append("")
        L.append(wp.strip())
        # Rulings given after the pack was written. 2026-12-05, HLMNA-1865: a scope ruling lived
        # only in a Plane comment; no start file carried it, the engineer and both reviewers missed
        # it and only the tester found it on the board, so the ticket failed its joint check.
        rl = read_text(os.path.join(pdir, RULINGS))
        L.append("")
        if rl and rl.strip():
            L.append("### Rulings after the work pack (they win where they differ from the pack)")
            L.append("")
            L.append(rl.strip())
            L.append("")
        L.append(f"Comments on {ticket} after the WORK PACK comment (`SPEC:`, `CASE LIST:`, "
                 "`PM SCOPE DECISION:`, rulings) are part of the ticket too; with the Plane MCP, read them.")
    else:
        notes.append("no work pack")
        L.append(f"NO WORK PACK at {wp_path}: the planner has not packed this ticket (ATK-61). "
                 "Work from the ticket body instead.")
        body = read_text(a.ticket_file) if a.ticket_file else read_text(os.path.join(pdir, "ticket.md"))
        L.append("")
        if body and body.strip():
            L.append("### Ticket body")
            L.append("")
            L.append(body.strip())
        else:
            L.append(f"Read it with the Plane MCP: `workitem` action `body`, workitem_identifier `{ticket}`, "
                     "chars 0. Then its comments: `SPEC:`, `CASE LIST:`, `PM SCOPE DECISION:` and rulings are part of it.")
    L.append("")

    # 3. tests or check list (not for the scanner or the board: they read or file, they do not check a build)
    items = []
    if a.role not in ("scanner", "board"):
        L.append("## 3. Tests or check list")
        L.append("")
        sec, items = spec_section(fc, project, ticket, a.role)
        L += sec
        L.append("")

    # 4. stack packs
    owned = [p.strip() for p in (a.paths or "").split(",") if p.strip()]
    owned += [path_of(i) for i in items]
    owned += paths_in_text(wp or "")
    owned += branch_paths(top, a.base or trunk, a.branch) if a.branch else []
    owned = [p for p in dict.fromkeys(owned) if p]
    chosen = pick_stack_packs(stack_pack_cfg(cfg), owned, a.role)
    L.append("## 4. Stack packs")
    L.append("")
    if not stack_pack_cfg(cfg):
        L.append("None configured (`fleet.stack_packs` in `.plane/config.json`). Follow the repo's CLAUDE.md.")
    elif not chosen:
        # a tester's start file stays blind: no changed file names in it
        shown = f" ({', '.join(owned[:6])})" if owned and a.role != "tester" else ("" if owned else " (no paths known yet)")
        L.append("None matched the paths this ticket owns" + shown + ".")
    if not chosen:
        L.append("")
    packs_used = []
    for pk, hits in chosen:
        f = pk["file"]
        full = f if os.path.isabs(os.path.expanduser(f)) else os.path.join(top, f)
        txt = read_text(full)
        name = pk.get("name") or os.path.splitext(os.path.basename(f))[0]
        L.append(f"### Pack: {name}")
        by = (f" by {', '.join(hits[:3])}" if a.role != "tester" else "") if hits else ", always"
        L.append(f"(from {f}; matched `{pk['glob']}`{by})")
        L.append("")
        if txt is None:
            L.append(f"(pack file missing: {full})")
            notes.append(f"stack pack missing: {f}")
        else:
            L.append(txt.strip())
            packs_used.append(f)
        L.append("")

    # 5. the PM's own lines
    if a.extra:
        extra = read_text(a.extra)
        if extra and extra.strip():
            L.append("## 5. From the PM")
            L.append("")
            L.append(extra.strip())
            L.append("")
            # A reviewer reads the diff; the tester runs the spec. A PM note that asks a reviewer to
            # run cases makes it report "not run" as a P1 (2026-12-04, twice).
            if a.role == "reviewer" and re.search(r"\brun\b[^.\n]*\b(case|cases|spec|tests?)\b", extra, re.I):
                L.append("Note for the reviewer: running the spec is the tester's half of this joint check. "
                         "Review the diff; never raise \"not run\" as a finding.")
                L.append("")
                notes.append("the PM note asks the reviewer to run tests: the reviewer reads the diff, the tester runs the spec")
        else:
            notes.append(f"--extra {a.extra} is missing or empty")

    # 6. links
    L.append("## Read when needed (links, not content)")
    L.append("")
    for rel, when in READ_LATER[a.role]:
        L.append(f"- {os.path.join(root, rel)}: {when}")
    L.append(f"- Project config: `{os.path.join(root, 'core', 'scripts', 'fleet')} config --cwd {top}`")
    L.append("")
    text = "\n".join(L).rstrip() + "\n"
    return text, {"project": project, "ticket": ticket, "role": a.role, "work_pack": bool(wp and wp.strip()),
                  "stack_packs": packs_used, "owned_paths": owned, "notes": notes,
                  "budget": budgets(cfg).get(a.role)}


def run_start(argv):
    ap = argparse.ArgumentParser(prog="fleet start", description="Write one start file for one agent.")
    ap.add_argument("ticket")
    ap.add_argument("--role", required=True, choices=ROLES)
    ap.add_argument("--cwd")
    ap.add_argument("--out", help="default <state_home>/packs/<project>/<TICKET>/start-<role>.md")
    ap.add_argument("--slot")
    ap.add_argument("--pr")
    ap.add_argument("--branch")
    ap.add_argument("--base", help="the PR's base branch (default git.trunk)")
    ap.add_argument("--head", help="the commit a reviewer or tester checks")
    ap.add_argument("--mode", choices=["spec", "verify", "case-list", "build", "rework", "retest", "pack", "group"])
    ap.add_argument("--paths", help="comma separated paths the ticket owns, on top of the path list and the work pack")
    ap.add_argument("--extra", help="a file with the PM's ticket-specific lines (checklist, shared registries, stacked on, review prompt)")
    ap.add_argument("--ticket-file", help="the ticket body, saved, used when there is no work pack")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    fc = fleetctl()
    a.ticket = a.ticket.strip().upper()
    if not fc.TICKET_RE.fullmatch(a.ticket):
        ap.error("a ticket id is needed, e.g. PROJ-12")
    a.pr = str(a.pr).lstrip("#") if a.pr else None
    cwd = os.path.abspath(a.cwd or os.getcwd())
    text, info = build(fc, a, cwd)
    out = os.path.abspath(os.path.expanduser(a.out)) if a.out else \
        os.path.join(pack_dir(fc, info["project"], a.ticket), f"start-{a.role}.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = f"{out}.{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, out)
    n = len(text.encode())
    info.update(path=out, bytes=n, tokens_est=est_tokens(n))
    if a.json:
        print(json.dumps(info, indent=2))
    else:
        print(f"start file: {out}")
        print(f"  {n:,} bytes · ~{info['tokens_est']:,} tokens · role {a.role} · first-call budget "
              f"{info['budget']:,} (fleet.start_budget)" if info["budget"] else f"  {n:,} bytes · ~{info['tokens_est']:,} tokens")
        print(f"  work pack: {'yes' if info['work_pack'] else 'NO, ticket body instead'} · stack packs: "
              + (", ".join(info["stack_packs"]) or "none"))
        for x in info["notes"]:
            if x != "no work pack":
                print(f"  note: {x}")
        print(f"  spawn prompt: \"Ticket {a.ticket}." + (f" Slot {a.slot}." if a.slot else "")
              + (f" PR #{a.pr}, branch {a.branch}." if a.pr and a.branch else "")
              + f" Read your start file at {out} first; it is your brief.\"")
    return 0


# ---------------------------------------------------------------- startsize
def role_from(agent_type=None, description="", prompt="", log_role=None):
    """engineer, tester, reviewer, planner, scanner, board, or other."""
    head = (prompt or "")[:3000]
    m = START_RE.search(head) or START_RE.search(description or "")
    if m:
        return m.group(1)
    t = (agent_type or "").split(":")[-1].lower()
    if t in AGENT_ROLE:
        return AGENT_ROLE[t]
    if log_role and LOG_ROLE.get(log_role):
        return LOG_ROLE[log_role]
    lane = re.search(r"# Fleet lane: (\w+) for", head)
    if lane:
        return LOG_ROLE.get(lane.group(1), lane.group(1))
    # The PM names a spawn '<role> <TICKET> [note]' (spawn.md §3): read the first word, and for the
    # ticket roles ask for a ticket or PR in it, so "Build start packs" is not an engineer.
    d = (description or "").strip().lower()
    ref = re.search(r"\b[A-Z][A-Z0-9]+-\d+\b|#\d+|\bpr \d+", description or "", re.I)
    if ref and re.match(r"(build|rework|implement|engineer|fix|work)\b", d):
        return "engineer"
    if ref and re.match(r"review(er)?\b", d):
        return "reviewer"
    if ref and re.match(r"(spec|test|tester|retest|verify|case list)\b", d):
        return "tester"
    if re.match(r"(plan|planner|pack)\b", d):
        return "planner"
    if re.match(r"(scan|triage|count)\b", d):
        return "scanner"
    return "other"


def _usage_ctx(u):
    if not isinstance(u, dict):
        return None
    return (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)


def scan_agent(path):
    """First call's context, the brief, and the context after the start file was read."""
    first = after = None
    prompt = None
    first_ts = None
    start_read = False
    seen = set()
    try:
        f = open(path, errors="replace")
    except OSError:
        return None
    with f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            t = r.get("type")
            m = r.get("message") or {}
            if t == "user" and prompt is None:
                c = m.get("content")
                prompt = (c if isinstance(c, str) else json.dumps(c))[:3000]
                first_ts = r.get("timestamp")
                continue
            if t != "assistant":
                continue
            mid = m.get("id") or r.get("uuid")
            u = m.get("usage")
            if mid not in seen and u and m.get("model") != "<synthetic>":
                seen.add(mid)
                ctx = _usage_ctx(u)
                if first is None:
                    first, first_ts = ctx, first_ts or r.get("timestamp")
                elif start_read and after is None:
                    after = ctx
            for b in m.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Read":
                    fp = str((b.get("input") or {}).get("file_path") or "")
                    if START_RE.search(fp):
                        start_read = True
            if first is not None and (after is not None or not start_read) and len(seen) > 40:
                break  # nothing more to learn from a long transcript
    if first is None:
        return None
    return {"first": first, "after_start": after, "prompt": prompt or "", "ts": first_ts}


def agent_rows(dirs, since, until, cache_path, log_roles):
    """One row per sub-agent transcript in the window."""
    try:
        cache = json.load(open(cache_path))
    except (OSError, ValueError):
        cache = {}
    out, changed = [], False
    for d in dirs:
        for p in glob.glob(os.path.join(d, "*", "subagents", "agent-*.jsonl")):
            try:
                st = os.stat(p)
            except OSError:
                continue
            if since and st.st_mtime < since:
                continue  # last written before the window opened
            key = [st.st_size, int(st.st_mtime)]
            c = cache.get(p)
            if not c or c.get("key") != key:
                s = scan_agent(p)
                meta = {}
                try:
                    meta = json.load(open(p[:-6] + ".meta.json"))
                except (OSError, ValueError):
                    pass
                c = {"key": key, "s": s, "meta": {k: meta.get(k) for k in ("agentType", "description")}}
                cache[p] = c
                changed = True
            s = c.get("s")
            if not s:
                continue
            ts = epoch(s.get("ts"))
            if ts is None or (since and ts < since) or (until and ts > until):
                continue
            aid = os.path.basename(p)[6:-6]
            meta = c.get("meta") or {}
            role = role_from(meta.get("agentType"), meta.get("description") or "", s.get("prompt"), log_roles.get(aid))
            out.append({"kind": "agent", "id": aid, "session": p.split(os.sep)[-3], "agent_type": meta.get("agentType"),
                        "description": meta.get("description") or "", "role": role, "first": s["first"],
                        "after_start": s.get("after_start"), "ts": s.get("ts"),
                        "start_file": bool(START_RE.search(s.get("prompt") or ""))})
    if changed:
        try:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            tmp = cache_path + f".{os.getpid()}.tmp"
            json.dump(cache, open(tmp, "w"), separators=(",", ":"))
            os.replace(tmp, cache_path)
        except OSError:
            pass
    return out


def epoch(s):
    if not s:
        return None
    if isinstance(s, (int, float)):
        return float(s)
    import datetime
    try:
        return datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        try:
            return datetime.datetime.fromisoformat(str(s)[:10] + "T00:00:00+00:00").timestamp()
        except ValueError:
            return None


def codex_lane_rows(home, repo, since, until):
    """Codex lanes: a session whose prompt starts '# Fleet lane: <role> for <TICKET>' in this repo."""
    root = os.path.join(home, "sessions")
    out = []
    if not os.path.isdir(root):
        return out
    repo = os.path.realpath(repo)
    for day in sorted(glob.glob(os.path.join(root, "[0-9]" * 4, "[0-9][0-9]", "[0-9][0-9]"))):
        dt = epoch("-".join(day.split(os.sep)[-3:]))
        if dt is None or (since and dt + 2 * 86400 < since) or (until and dt - 86400 > until):
            continue
        for p in glob.glob(os.path.join(day, "*.jsonl")):
            r = scan_codex(p)
            if not r or not r.get("lane"):
                continue
            cwd = os.path.realpath(r.get("cwd") or "/nonexistent")
            if not (cwd == repo or cwd.startswith(repo + os.sep)):
                continue
            ts = epoch(r.get("ts"))
            if ts is None or (since and ts < since) or (until and ts > until):
                continue
            role, ticket = r["lane"]
            out.append({"kind": "lane", "id": os.path.basename(p)[:-6], "agent_type": "codex", "executor": "codex",
                        "description": f"{role} {ticket}", "role": LOG_ROLE.get(role, role), "first": r["first"],
                        "after_start": None, "ts": r["ts"], "start_file": r.get("start_file", False)})
    return out


LANE_RE = re.compile(r"# Fleet lane: (\w+) for ([A-Z][A-Z0-9]+-\d+)")


def scan_codex(path):
    cwd = lane = ts = None
    start_file = False
    first = None
    try:
        f = open(path, errors="replace")
    except OSError:
        return None
    with f:
        for i, line in enumerate(f):
            if i > 400:
                break
            if lane is None and i > 60:
                return None  # not a fleet lane
            try:
                r = json.loads(line)
            except ValueError:
                continue
            t, p = r.get("type"), r.get("payload") or {}
            if t == "session_meta":
                cwd = p.get("cwd")
                ts = r.get("timestamp") or p.get("timestamp")
            elif lane is None and ("Fleet lane:" in line):
                m = LANE_RE.search(line)
                if m:
                    lane = (m.group(1), m.group(2))
                    start_file = MARK in line or bool(START_RE.search(line))
            elif t == "token_usage_record":
                u = p.get("usage") or {}
                first = u.get("input_tokens") or 0
                break
            elif t == "event_msg" and p.get("type") == "token_count" and (p.get("info") or {}).get("last_token_usage"):
                first = (p["info"]["last_token_usage"].get("input_tokens") or 0)
                break
    if lane is None or first is None:
        return None
    return {"cwd": cwd, "lane": lane, "ts": ts, "first": first, "start_file": start_file}


def other_lane_rows(state_home, repo, since, until):
    """opencode and Claude CLI lanes: the first step's tokens in <out>/events.jsonl."""
    out = []
    repo = os.path.realpath(repo)
    for rec_path in glob.glob(os.path.join(state_home, "lanes", "*.json")):
        try:
            rec = json.load(open(rec_path))
        except (OSError, ValueError):
            continue
        exe = rec.get("executor")
        if exe == "codex" or not rec.get("out"):
            continue
        cwd = os.path.realpath(rec.get("cwd") or "/nonexistent")
        if not (cwd == repo or cwd.startswith(repo + os.sep)):
            continue
        ts = epoch(rec.get("startedAt"))
        if ts is None or (since and ts < since) or (until and ts > until):
            continue
        first = None
        try:
            with open(os.path.join(rec["out"], "events.jsonl"), errors="replace") as f:
                for line in f:
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    tk = (ev.get("part") or {}).get("tokens") if ev.get("type") == "step_finish" else None
                    if tk:
                        c = tk.get("cache") or {}
                        first = (tk.get("input") or 0) + (c.get("read") or 0) + (c.get("write") or 0)
                        break
                    if ev.get("type") == "assistant" and (ev.get("message") or {}).get("usage"):
                        first = _usage_ctx(ev["message"]["usage"])
                        break
        except OSError:
            continue
        if first is None:
            continue
        role = rec.get("role") or "other"
        out.append({"kind": "lane", "id": os.path.basename(rec_path)[:-5], "agent_type": exe, "executor": exe,
                    "description": f"{role} {rec.get('ticket')}", "role": LOG_ROLE.get(role, role), "first": first,
                    "after_start": None, "ts": rec.get("startedAt"), "start_file": False})
    return out


def median(v):
    v = sorted(v)
    if not v:
        return None
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def pctl(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(q * len(v)))] if v else None


def summarize(rows, budget):
    by = {}
    for r in rows:
        b = budget.get(r["role"])
        r["budget"] = b
        r["over"] = bool(b and r["first"] > b)
        by.setdefault(r["role"], []).append(r)
    roles = {}
    for role, rs in by.items():
        v = [r["first"] for r in rs]
        aft = [r["after_start"] for r in rs if r.get("after_start")]
        roles[role] = {"n": len(rs), "median": median(v), "p90": pctl(v, 0.9), "max": max(v),
                       "budget": budget.get(role), "over": sum(1 for r in rs if r["over"]),
                       "after_start_median": median(aft), "start_file": sum(1 for r in rs if r.get("start_file"))}
    types = {}
    for r in rows:
        types.setdefault(r.get("agent_type") or "?", []).append(r["first"])
    # 4.0 (ATK-67): any role runs on any executor, so the same budget is read per executor too
    execs = {}
    for r in rows:
        execs.setdefault(f"{r['role']}/{r.get('executor') or 'claude'}", []).append(r)
    executors = {k: {"n": len(rs), "median": median([r["first"] for r in rs]), "over": sum(1 for r in rs if r["over"]),
                     "budget": rs[0].get("budget")} for k, rs in execs.items()}
    return {"roles": roles, "agent_types": {k: {"n": len(v), "median": median(v)} for k, v in types.items()},
            "executors": executors,
            "overs": sorted([r for r in rows if r["over"]], key=lambda r: -r["first"]),
            "n": len(rows), "n_over": sum(1 for r in rows if r["over"])}


def k(n):
    return "-" if n is None else f"{n / 1000:.1f}k"


def render(res, project, since_iso):
    L = [f"Start size · {project} · since {since_iso or 'the start'} · {res['n']} agents and lanes · "
         f"{res['n_over']} over budget"]
    order = [r for r in BUDGET_ROLES if r in res["roles"]] + sorted(r for r in res["roles"] if r not in BUDGET_ROLES)
    L.append(f"  {'role':<10}{'n':>5}{'median':>9}{'p90':>9}{'max':>9}{'budget':>9}{'over':>6}{'after start file':>18}")
    for role in order:
        x = res["roles"][role]
        L.append(f"  {role:<10}{x['n']:>5}{k(x['median']):>9}{k(x['p90']):>9}{k(x['max']):>9}"
                 f"{(k(x['budget']) if x['budget'] else '-'):>9}{x['over']:>6}"
                 f"{(k(x['after_start_median']) + ' (' + str(x['start_file']) + ')') if x['after_start_median'] else '-':>18}")
    if res.get("executors"):
        L.append("  by role and executor: " + ", ".join(
            f"{name} {v['n']}× {k(v['median'])}" + (f" ({v['over']} over)" if v["over"] else "")
            for name, v in sorted(res["executors"].items())))
    L.append("  by agent type: " + ", ".join(f"{t} {v['n']}× {k(v['median'])}" for t, v in
                                              sorted(res["agent_types"].items(), key=lambda kv: -kv[1]["n"])))
    if res["overs"]:
        L.append("  over budget:")
        for r in res["overs"][:15]:
            L.append(f"    {r['role']:<9}{k(r['first']):>8} > {k(r['budget'])}  {r.get('agent_type') or '?'} "
                     f"{r['id'][:17]} \"{(r.get('description') or '')[:60]}\"")
        if len(res["overs"]) > 15:
            L.append(f"    (+{len(res['overs']) - 15} more; --json lists all)")
    return "\n".join(L)


def summary_line(res):
    """One line for fleet status and fleet retro."""
    if not res["n"]:
        return "start size: no sub-agents in the window"
    if not res["n_over"]:
        return f"start size: {res['n']} agents, none over budget"
    parts = []
    for role, x in sorted(res["roles"].items(), key=lambda kv: -kv[1]["over"]):
        if x["over"]:
            parts.append(f"{role} {x['over']}/{x['n']} (median {k(x['median'])}, budget {k(x['budget'])})")
    return f"start size: {res['n_over']} of {res['n']} agents over budget · " + " · ".join(parts) + " · `fleet startsize`"


def measure(fc, cwd, since=None, until=None, project=None, claude_dir=None):
    import fleetcost
    reg = fc.load_registry(cwd, project)
    cfg = fc.project_config(cwd)
    project = project or reg.get("_project")
    common = fc.git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    repo = os.path.dirname(common.rstrip("/")) if common else (fc.git(cwd, "rev-parse", "--show-toplevel") or cwd)
    cost_cfg = (cfg.get("fleet") or {}).get("cost") or {}
    dirs = fleetcost.project_dirs(repo, cost_cfg.get("claude_project_dirs") or (), claude_dir)
    log_roles = {}
    try:
        for r in fc.load_rows(reg):
            if r.get("agent_id") and r.get("role"):
                log_roles[str(r["agent_id"])] = r["role"]
    except Exception:
        pass
    rows = agent_rows(dirs, since, until, os.path.join(fc.STATE_HOME, "startsize-cache.json"), log_roles)
    rows += codex_lane_rows(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"), repo, since, until)
    rows += other_lane_rows(fc.STATE_HOME, repo, since, until)
    res = summarize(rows, budgets(cfg))
    res["project"], res["dirs"] = project, dirs
    return res


def status_line(fc, cwd, hours=24):
    """For `fleet status`: overs in the last day. Never raises."""
    try:
        return summary_line(measure(fc, cwd, since=time.time() - hours * 3600))
    except Exception as e:
        return f"start size: not measured ({e})"


RULINGS = "rulings.md"


def run_ruling(argv):
    """`fleet ruling <T> --text "..." [--source <comment id>]`: add a ruling to the ticket's pack
    folder, so every start file written after it carries it in section 2."""
    ap = argparse.ArgumentParser(prog="fleet ruling", description="Record a ruling so every start file carries it.")
    ap.add_argument("ticket")
    ap.add_argument("--text", required=True)
    ap.add_argument("--source", default="", help="the Plane comment id that holds it")
    ap.add_argument("--by", default="PM")
    ap.add_argument("--cwd")
    a = ap.parse_args(argv)
    fc = fleetctl()
    t = a.ticket.strip().upper()
    if not fc.TICKET_RE.fullmatch(t):
        ap.error("a ticket id is needed, e.g. PROJ-12")
    project = fc.load_registry(os.path.abspath(a.cwd or os.getcwd())).get("_project")
    d = pack_dir(fc, project, t)
    os.makedirs(d, exist_ok=True)
    import datetime
    stamp = datetime.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
    line = f"- {stamp} · {a.by}" + (f" · comment {a.source}" if a.source else "") + f": {' '.join(a.text.split())}\n"
    with open(os.path.join(d, RULINGS), "a") as f:
        f.write(line)
    print(f"{t}: ruling recorded in {os.path.join(d, RULINGS)}. Start files written from now on carry it; "
          "rewrite any start file already handed out.")
    return 0


def run_startsize(argv):
    ap = argparse.ArgumentParser(prog="fleet startsize", description="First-call context per role against fleet.start_budget.")
    ap.add_argument("--since", help="ISO date or time (default: 24 hours ago)")
    ap.add_argument("--until")
    ap.add_argument("--project")
    ap.add_argument("--cwd")
    ap.add_argument("--claude-dir", help="Claude Code projects folder (default $CLAUDE_CONFIG_DIR/projects or ~/.claude/projects)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    fc = fleetctl()
    since = epoch(a.since) if a.since else time.time() - 86400
    if a.since and since is None:
        ap.error(f"--since {a.since!r} is not an ISO date")
    until = epoch(a.until) if a.until else None
    res = measure(fc, os.path.abspath(a.cwd or os.getcwd()), since, until, a.project, a.claude_dir)
    since_iso = a.since or time.strftime("%Y-%m-%dT%H:%M", time.localtime(since))
    if a.json:
        print(json.dumps({k: v for k, v in res.items() if k != "dirs"}, indent=2, default=str))
    else:
        print(render(res, res["project"], since_iso))
    return 3 if res["n_over"] else 0


# ---------------------------------------------------------------- selftest
def selftest(check):
    """A temp state_home with a fake work pack and stack pack through `fleet start`, and a temp
    transcript through `fleet startsize`."""
    import tempfile
    import contextlib
    import io
    fc = fleetctl()
    old_home, old_env = fc.STATE_HOME, os.environ.get("PLANE_FLEET_HOME")
    home = tempfile.mkdtemp(prefix="fleetstart-selftest-")
    fc.STATE_HOME = home
    os.environ["PLANE_FLEET_HOME"] = home
    try:
        repo = os.path.join(home, "repo")
        os.makedirs(os.path.join(repo, ".plane"))
        os.makedirs(os.path.join(repo, "docs", "packs"))
        subprocess.run(["git", "init", "-q", repo], check=True)
        json.dump({"git": {"trunk": "develop"}, "fleet": {
            "stack_packs": [{"glob": "libs/client/**", "file": "docs/packs/angular.md"},
                            {"glob": "libs/server/**", "file": "docs/packs/nest.md"},
                            {"glob": "prisma/**", "file": "docs/packs/missing.md"}],
            "start_budget": {"reviewer": 18000}}}, open(os.path.join(repo, ".plane", "config.json"), "w"))
        open(os.path.join(repo, "docs", "packs", "angular.md"), "w").write("# Angular pack\nSignals, OnPush.\n")
        open(os.path.join(repo, "docs", "packs", "nest.md"), "w").write("# Nest pack\nGuards.\n")
        project = fc.project_of(repo)
        pdir = pack_dir(fc, project, "ST-7")
        os.makedirs(pdir)
        open(os.path.join(pdir, "work-pack.md"), "w").write(
            "# Work pack ST-7\n1. Fix the list in `libs/client/feature-x/list.component.ts`.\n")
        fc.add_jsonl(fc.state_file("paths", project), {"project": project, "ticket": "ST-7", "kind": "set",
                                                       "paths": ["libs/client/feature-x/list.component.ts:12 list"]})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = run_start(["ST-7", "--role", "engineer", "--cwd", repo, "--slot", "B"])
        out = os.path.join(pdir, "start-engineer.md")
        text = read_text(out) or ""
        check("start: exit 0 and file written", (rc, os.path.exists(out)), (0, True))
        order = [text.find(s) for s in ("## 1. Role card", "## 2. Work pack", "## 3. Tests or check list",
                                        "## 4. Stack packs", "## Read when needed")]
        check("start: sections in order", order == sorted(order) and -1 not in order, True)
        check("start: card inlined", "### Engineer card" in text, True)
        check("start: work pack inlined", "Fix the list in" in text, True)
        check("start: angular pack chosen, nest not", ("Signals, OnPush." in text, "Guards." in text), (True, False))
        check("start: path list numbered", "1. libs/client/feature-x/list.component.ts:12 list" in text, True)
        check("start: links, not content", "engineering/engineer/role.md: the long role" in text
              and "Hard boundaries" not in text, True)
        check("start: prints size and tokens", bool(re.search(r"[\d,]+ bytes · ~[\d,]+ tokens", buf.getvalue())), True)
        check("start: marker on top", text.startswith(MARK), True)
        # no work pack: says so and falls back to the ticket body
        with contextlib.redirect_stdout(io.StringIO()):
            run_start(["ST-8", "--role", "reviewer", "--cwd", repo, "--paths", "libs/server/a.ts"])
        t8 = read_text(os.path.join(pack_dir(fc, project, "ST-8"), "start-reviewer.md")) or ""
        dup = pick_stack_packs([{"glob": "apps/client/**", "file": "a.md"},
                                {"glob": "libs/client/**", "file": "a.md"}],
                               ["apps/client/x.ts", "libs/client/y.ts"], "engineer")
        check("start: one pack file included once", (len(dup), dup[0][1]),
              (1, ["apps/client/x.ts", "libs/client/y.ts"]))
        check("start: missing work pack named", "NO WORK PACK" in t8 and "workitem" in t8, True)
        check("start: --paths picks the nest pack", "Guards." in t8, True)
        tb = os.path.join(home, "body.md")
        open(tb, "w").write("Ticket body: refunds round down.")
        with contextlib.redirect_stdout(io.StringIO()):
            run_start(["ST-8", "--role", "tester", "--cwd", repo, "--ticket-file", tb, "--out", os.path.join(home, "t.md")])
        with contextlib.redirect_stdout(io.StringIO()):
            run_start(["ST-7", "--role", "tester", "--cwd", repo, "--out", os.path.join(home, "t7.md")])
        t7 = read_text(os.path.join(home, "t7.md")) or ""
        check("start: a tester gets the pack but no changed paths", ("Signals, OnPush." in t7, "by libs/" in t7), (True, False))
        check("start: --ticket-file is the fallback", "refunds round down" in (read_text(os.path.join(home, "t.md")) or ""), True)
        check("start: glob covers the folder itself", glob_hit("libs/client/**", "libs/client"), True)
        check("start: paths from text", paths_in_text("see `libs/a/b.ts` and https://x.y/z"), ["libs/a/b.ts"])
        check("start: budgets merge config", budgets({"fleet": {"start_budget": {"reviewer": 18000}}})["reviewer"], 18000)

        # startsize: one transcript per kind
        pdir2 = os.path.join(home, "claude", "proj", "S1", "subagents")
        os.makedirs(pdir2)

        def transcript(name, agent_type, desc, prompt, ctx):
            p = os.path.join(pdir2, f"agent-{name}.jsonl")
            with open(p, "w") as f:
                f.write(json.dumps({"type": "user", "timestamp": "2026-12-03T10:00:00Z",
                                    "message": {"role": "user", "content": prompt}}) + "\n")
                f.write(json.dumps({"type": "assistant", "timestamp": "2026-12-03T10:00:05Z", "message": {
                    "id": "m1", "model": "claude-x", "usage": {"input_tokens": 3, "cache_creation_input_tokens": ctx - 1003,
                                                               "cache_read_input_tokens": 1000, "output_tokens": 5},
                    "content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "/s/packs/p/ST-1/start-engineer.md"}}]}}) + "\n")
                f.write(json.dumps({"type": "assistant", "timestamp": "2026-12-03T10:00:09Z", "message": {
                    "id": "m2", "model": "claude-x", "usage": {"input_tokens": 1, "cache_creation_input_tokens": 2000,
                                                               "cache_read_input_tokens": ctx, "output_tokens": 5},
                    "content": []}}) + "\n")
            json.dump({"agentType": agent_type, "description": desc}, open(p[:-6] + ".meta.json", "w"))

        transcript("a1", "fleet-engineer", "engineer ST-1", "Ticket ST-1. Read your start file at /s/start-engineer.md", 21000)
        transcript("a2", "general-purpose", "Build ST-2", "Work ST-2", 56000)
        transcript("a3", "fleet-reviewer", "review ST-3", "Review PR 3", 19000)
        transcript("a4", "general-purpose", "Build start packs and context budget", "do things", 50000)
        s = scan_agent(os.path.join(pdir2, "agent-a1.jsonl"))
        check("startsize: first call = input + cache writes + reads", s["first"], 21000)
        check("startsize: context after the start file", s["after_start"], 23001)
        rows = agent_rows([os.path.join(home, "claude", "proj")], epoch("2026-12-03"), None,
                          os.path.join(home, "ss-cache.json"), {})
        by = {r["id"]: r for r in rows}
        check("startsize: roles mapped", (by["a1"]["role"], by["a2"]["role"], by["a3"]["role"], by["a4"]["role"]),
              ("engineer", "engineer", "reviewer", "other"))
        res = summarize(rows, budgets({"fleet": {"start_budget": {"reviewer": 18000}}}))
        check("startsize: overs flagged", sorted(r["id"] for r in res["overs"]), ["a2", "a3"])
        check("startsize: other has no budget", res["roles"]["other"]["over"], 0)
        check("startsize: summary line", summary_line(res).startswith("start size: 2 of 4 agents over budget"), True)
        check("startsize: render names an over", "Build ST-2" in render(res, "p", "2026-12-03"), True)
        mixed = summarize([dict(r) for r in rows] + [{"kind": "lane", "id": "l1", "executor": "codex", "role": "tester",
                                                      "first": 31000, "agent_type": "codex"}], budgets({}))
        check("startsize: a Claude agent and a Codex lane of one role are apart",
              ("tester/codex" in mixed["executors"], mixed["executors"]["tester/codex"]["over"],
               any(x.endswith("/claude") for x in mixed["executors"])), (True, 1, True))
        check("startsize: render has the executor line", "by role and executor:" in render(res, "p", "2026-12-03"), True)
        check("startsize: role from a start-file path", role_from("general-purpose", "", "Read /x/start-tester.md"), "tester")
        check("startsize: role from the run log", role_from("general-purpose", "something", "", "retest"), "tester")
        check("startsize: role from a lane prompt", role_from(None, "", "# Fleet lane: engineer for ST-9\n"), "engineer")
        # a codex lane session
        cdir = os.path.join(home, "codex", "sessions", "2026", "12", "03")
        os.makedirs(cdir)
        with open(os.path.join(cdir, "rollout-x.jsonl"), "w") as f:
            f.write(json.dumps({"timestamp": "2026-12-03T11:00:00Z", "type": "session_meta", "payload": {"cwd": repo}}) + "\n")
            f.write(json.dumps({"type": "response_item", "payload": {"type": "message", "role": "user", "content": [
                {"type": "input_text", "text": "# Fleet lane: tester for ST-4\n" + MARK}]}}) + "\n")
            f.write(json.dumps({"type": "token_usage_record", "payload": {"usage": {"input_tokens": 31000, "cached_input_tokens": 4000}}}) + "\n")
        lanes = codex_lane_rows(os.path.join(home, "codex"), repo, epoch("2026-12-03"), None)
        check("startsize: codex lane read", [(x["role"], x["first"], x["start_file"]) for x in lanes], [("tester", 31000, True)])
    finally:
        fc.STATE_HOME = old_home
        if old_env is None:
            os.environ.pop("PLANE_FLEET_HOME", None)
        else:
            os.environ["PLANE_FLEET_HOME"] = old_env


def run_selftest():
    ok = [True]

    def check(name, got, want):
        ok[0] &= got == want
        print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got!r}" + ("" if got == want else f" (want {want!r})"))
    selftest(check)
    print("selftest passed" if ok[0] else "selftest FAILED")
    return 0 if ok[0] else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv.pop(0) if argv else ""
    if cmd == "start":
        return run_start(argv)
    if cmd == "startsize":
        return run_startsize(argv)
    if cmd == "ruling":
        return run_ruling(argv)
    if cmd == "selftest":
        return run_selftest()
    print("usage: fleetstart.py start|startsize|selftest ...", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
