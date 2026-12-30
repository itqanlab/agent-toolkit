#!/usr/bin/env node
// run-lane — run one fleet role on a CLI executor (codex, opencode, antigravity, or Claude Code
// on another provider such as claude-ollama) and write
// <out>/result.json. Launched by the PM with Bash run_in_background, so the PM is
// notified when it exits. Never commits by itself. Never prints secrets.
//
// Usage:
//   fleet <claude|codex|opencode|antigravity|claude-ollama> --model <m> --role <role> --ticket <ID> --cwd <dir>
//               --brief <file> --out <dir> [--sandbox restricted|full|read-only]
//               [--timeout <sec>] [--effort <level>] [--dry-run]
//               [--ignore-budget] [--ignore-resources]
//   fleet models [codex|opencode|antigravity|claude-ollama]
//   fleet antigravity-setup    register the fleet's MCP servers (plane) with agy, once
//   fleet mcp-exec <name>      start an MCP server from its ~/.claude.json entry (agy runs this)
//   fleet pick|budget|log|stats|report|apply|seed ...   -> fleetctl.py (selection, pacer, log, report)
//   After a lane: fleet log add --from-result <out>/result.json --outcome O [--kind K] takes
//   ticket, role, executor, model, durationMs and usage from result.json.
//
// Exit codes: 0 completed · 2 usage error (no result.json) · 77 refused by a spawn gate
// (fleetgates.py, the same refusal the Claude hook gives) · 75 deferred (no budget, or the
// machine's resource gate is closed: see fleetres.py; budget deferrals carry
// resumeAt) · 124 timeout · 127 executor missing · 130 aborted · otherwise the executor's
// own non-zero exit (or 1).
// Registry: core/references/executors.json, overridden by
// <repo>/.plane/config.json -> fleet.executors. See executors.md.

import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync, createWriteStream, appendFileSync, rmSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve, dirname } from "node:path";
import { StringDecoder } from "node:string_decoder";
import { fileURLToPath } from "node:url";
import { readdirSync, realpathSync, symlinkSync } from "node:fs";

const HOME = homedir();
// Everything resolves from this file's real location: <fleet root>/core/scripts/run-lane.mjs.
const FLEET_ROOT = resolve(dirname(realpathSync(fileURLToPath(import.meta.url))), "../..");
const STATE_HOME = process.env.PLANE_FLEET_HOME || join(HOME, ".config/plane-fleet");
const REGISTRY = join(FLEET_ROOT, "core/references/executors.json");
const ADAPTER = join(FLEET_ROOT, "core/references/non-claude-adapter.md");
const STANDING = join(FLEET_ROOT, "engineering/references/standing-brief.md");
const FLEETCTL = join(FLEET_ROOT, "core/scripts/fleetctl.py");
function fleetctl(args) {
  const r = spawnSync("python3", [FLEETCTL, ...args], { encoding: "utf8", timeout: 30000 });
  return { code: r.status, out: (r.stdout || "").trim(), err: (r.stderr || "").trim() };
}

// The ticket gates (Reread, rework cap, rework gates, spec first, plan first, size), decided by the
// same function the Claude spawn hook calls (fleetgates.py), so a lane is refused exactly when an
// Agent spawn would be, with the same message. A gate that cannot run lets the lane go, as in the hook.
const FLEETGATES = join(FLEET_ROOT, "core/scripts/fleetgates.py");
function spawnGate(action, role, ticket, cwd, dry = false, brief = null) {
  const r = spawnSync("python3", [FLEETGATES, action, "--role", role, "--ticket", ticket, "--cwd", cwd, "--via", "lane", "--json",
                                  ...(dry ? ["--no-log"] : []), ...(brief && action === "check" ? ["--brief", brief] : [])],
                      { encoding: "utf8", timeout: 120000 });
  try { return JSON.parse((r.stdout || "").trim()); } catch { return { ok: true, error: (r.stderr || "").trim().slice(-300) || "gate did not run" }; }
}

// ~ and $HOME expand; {fleet_root} is this plugin's skill folder; {state_home} is PLANE_FLEET_HOME.
const expand = (p) => (typeof p === "string"
  ? p.replace(/\{fleet_root\}/g, FLEET_ROOT).replace(/\{state_home\}/g, STATE_HOME)
     .replace(/^~(?=\/|$)/, HOME).replace(/\$HOME/g, HOME)
  : p);
function usage(msg) {
  process.stderr.write(`run-lane: ${msg}\nsee the header of ${process.argv[1]} or executors.md\n`);
  process.exit(2);
}

// ---------- registry ----------
function deepMerge(base, over) {
  if (over === null || typeof over !== "object" || Array.isArray(over)) return over;
  const out = { ...(base && typeof base === "object" && !Array.isArray(base) ? base : {}) };
  for (const [k, v] of Object.entries(over)) out[k] = deepMerge(out[k], v);
  return out;
}
function gitTop(dir) {
  const r = spawnSync("git", ["-C", dir, "rev-parse", "--show-toplevel"], { encoding: "utf8" });
  return r.status === 0 ? r.stdout.trim() : null;
}
function projectOf(cwd) {
  const r = spawnSync("git", ["-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir"], { encoding: "utf8" });
  if (r.status === 0 && r.stdout.trim()) return dirname(r.stdout.trim().replace(/\/$/, "")).split("/").pop();
  const top = gitTop(cwd);
  return top ? top.split("/").pop() : null;
}
// Processes still alive after the lane, started during it, whose working directory is inside the
// lane's cwd (its worktrees included). `full` is the whole command: the match below needs it, a long
// path does not fit in the 160 characters that are shown.
function etimeSec(t) {
  const m = /^(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)$/.exec(t.trim());
  if (!m) return Infinity;
  return (+(m[1] || 0)) * 86400 + (+(m[2] || 0)) * 3600 + (+m[3]) * 60 + (+m[4]);
}
function laneLeftovers(cwd, laneMs) {
  try {
    const ps = spawnSync("ps", ["-axo", "pid=,ppid=,etime=,command="], { encoding: "utf8", timeout: 10000 });
    const all = (ps.stdout || "").split("\n").map((l) => /^\s*(\d+)\s+(\d+)\s+(\S+)\s+(.*)$/.exec(l)).filter(Boolean)
      .map((m) => ({ pid: +m[1], ppid: +m[2], age: etimeSec(m[3]), command: m[4].slice(0, 160), full: m[4] }));
    const byPid = new Map(all.map((p) => [p.pid, p]));
    // Orphaned: the chain of parents reaches pid 1 through processes started during the lane. A
    // live lane's children end at its run-lane process and the session that spawned it instead.
    // Another lane started after this one is detached too (its run-lane's parent is pid 1), so a
    // chain that passes through any run-lane process belongs to that lane, not to this one. The
    // fleet's own launchers (fleetprereview.py and friends) detach the same way and are live work.
    const otherLane = (q) => q.pid !== process.pid && /run-lane\.mjs|plane-fleet\/core\/scripts\//.test(q.full);
    const orphaned = (p) => { for (let q = p, n = 0; q && n < 50; q = byPid.get(q.ppid), n++) {
      if (q.age > laneMs / 1000 + 5 || q.pid === process.pid || otherLane(q)) return false; if (q.ppid === 1) return true; } return false; };
    const young = all.filter((p) => p.pid !== process.pid && orphaned(p));
    if (!young.length) return [];
    const ls = spawnSync("lsof", ["-a", "-d", "cwd", "-Fpn", "-p", young.map((p) => p.pid).join(",")], { encoding: "utf8", timeout: 15000 });
    const cwdOf = new Map(); let pid = null;
    for (const line of (ls.stdout || "").split("\n")) {
      if (line.startsWith("p")) pid = +line.slice(1); else if (line.startsWith("n") && pid) cwdOf.set(pid, line.slice(1));
    }
    const root = cwd.endsWith("/") ? cwd : cwd + "/";
    return young.filter((p) => { const d = cwdOf.get(p.pid); return d && (d === cwd || d.startsWith(root)); })
      .map((p) => ({ pid: p.pid, command: p.command, cwd: cwdOf.get(p.pid) }));
  } catch { return []; }
}
// May this lane stop what it left? Only in a linked worktree that no other running lane uses. In the
// main checkout the list above also holds other people's work (their worktrees lie inside it).
function ownsWorktree(cwd) {
  const r = spawnSync("git", ["-C", cwd, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"], { encoding: "utf8" });
  const [dir, common] = (r.stdout || "").trim().split("\n");
  if (r.status !== 0 || !dir || !common || dir === common) return false;
  const ps = spawnSync("ps", ["-axo", "pid=,ppid=,command="], { encoding: "utf8", timeout: 10000 });
  if (ps.status !== 0) return false;
  const all = (ps.stdout || "").split("\n").map((l) => /^\s*(\d+)\s+(\d+)\s+(.*)$/.exec(l)).filter(Boolean);
  const parent = new Map(all.map((m) => [+m[1], +m[2]]));
  const mine = new Set(); for (let p = process.pid, n = 0; p > 1 && n < 50; p = parent.get(p), n++) mine.add(p);
  return !all.some((m) => !mine.has(+m[1]) && /run-lane\.mjs/.test(m[3]) && `${m[3]} `.includes(`${cwd} `));
}
// One for the whole machine, whichever lane happened to start it; git ends its own housekeeping.
const SHARED_RE = /(^|\/)adb( |$)|\/?git (maintenance|gc|rerere)\b/;
// Stop them, so the next lane finds the slot's ports free. Two rounds: a stopped parent can leave a child.
async function stopLeftovers(cwd, laneMs) {
  const stopped = new Map();
  let left = laneLeftovers(cwd, laneMs());
  if (!left.length || !ownsWorktree(cwd)) return { left, stopped: [] };
  const mayStop = (p) => !SHARED_RE.test(p.command);
  const alive = (p) => { try { process.kill(p.pid, 0); return true; } catch { return false; } };
  for (const sig of ["SIGTERM", "SIGKILL"]) {
    const now = left.filter(mayStop);
    if (!now.length) break;
    for (const p of now) { try { process.kill(p.pid, sig); stopped.set(p.pid, p); } catch {} }
    for (let i = 0; i < 40 && now.some(alive); i++) await new Promise((r) => setTimeout(r, 200));
    left = laneLeftovers(cwd, laneMs());      // read again: a number is never signalled on an old list
  }
  const still = new Set(left.map((p) => p.pid));
  return { left, stopped: [...stopped.values()].filter((p) => !still.has(p.pid)) };
}

function loadRegistry(cwd) {
  if (!existsSync(REGISTRY)) return { registry: null, source: "missing" };
  let reg = JSON.parse(readFileSync(REGISTRY, "utf8"));
  let source = REGISTRY;
  // Same layers as fleetctl.py: user override, then its projects.<name>, then the repo's config.
  const userPath = expand(reg.log?.user_override || "{state_home}/executors.json");
  if (existsSync(userPath)) {
    try {
      const user = JSON.parse(readFileSync(userPath, "utf8"));
      const { projects, ...rest } = user;
      reg = deepMerge(reg, rest); source += ` + ${userPath}`;
      const proj = cwd ? projects?.[projectOf(cwd)] : null;
      if (proj) { reg = deepMerge(reg, proj); source += ` projects.${projectOf(cwd)}`; }
    } catch { /* ignore a broken user override */ }
  }
  const top = cwd ? gitTop(cwd) : null;
  // A worktree's top level is the worktree; .plane/config.json is tracked, so it is there too.
  const cfgPath = top ? join(top, ".plane/config.json") : null;
  if (cfgPath && existsSync(cfgPath)) {
    try {
      const over = JSON.parse(readFileSync(cfgPath, "utf8"))?.fleet?.executors;
      if (over && typeof over === "object") { reg = deepMerge(reg, over); source += ` + ${cfgPath} fleet.executors`; }
    } catch { /* a broken project config must not break the shared defaults */ }
  }
  return { registry: reg, source };
}

// Free models may keep prompts, so the owner allows them only for some roles (freemodels.py,
// free_model_policy). pick already leaves them out elsewhere; this stops a direct call too.
function freeModelRefusal(registry, executor, model, role, sandbox) {
  const pol = { roles: ["scan"], executor: "opencode", ...(registry.free_model_policy || {}) };
  if (executor !== pol.executor) return null;
  let state = {};
  try { state = JSON.parse(readFileSync(join(STATE_HOME, "free-models.json"), "utf8")); } catch {}
  const known = new Set([...Object.keys(state.models || {}), ...(registry.executors?.[executor]?.free_models || [])]);
  if (!known.has(model) && !/^opencode\/.+-free$/.test(model)) return null;
  // scan is scanner's old name: a policy written for either covers both
  const names = ["scan", "scanner"].includes(role) ? ["scan", "scanner"] : [role];
  if (!names.some((n) => pol.roles.includes(n))) return `${model} is a free model and may keep prompts: free_model_policy allows it only for ${pol.roles.join(", ") || "no role"}, not ${role}`;
  if (sandbox !== "read-only") return `${model} is a free model: it runs read-only only, not ${sandbox}`;
  return null;
}

// ---------- args ----------
function parseArgs(argv) {
  const opts = { positional: [] };
  const flags = new Set(["dry-run", "ignore-budget", "ignore-resources"]);
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!a.startsWith("--")) { opts.positional.push(a); continue; }
    const key = a.slice(2);
    if (flags.has(key)) { opts[key] = true; continue; }
    const v = argv[++i];
    if (v === undefined || v.startsWith("--")) usage(`${a} needs a value`);
    opts[key] = v;
  }
  return opts;
}

// ---------- secrets: load only what the executor needs, never print ----------
function readEnvVar(file, name) {
  if (!existsSync(file)) return null;
  for (const line of readFileSync(file, "utf8").split("\n")) {
    const m = line.match(new RegExp(`^\\s*(?:export\\s+)?${name}\\s*=\\s*(.*)$`));
    if (m) return m[1].trim().replace(/^(['"])(.*)\1$/, "$2");
  }
  return null;
}

// ---------- git helpers (snapshot for result.json) ----------
function git(cwd, args) {
  const r = spawnSync("git", ["-C", cwd, ...args], { encoding: "utf8" });
  return r.status === 0 ? r.stdout : null;
}
const lines = (s) => (s == null ? null : s.split("\n").map((l) => l.trimEnd()).filter(Boolean));
function snapshot(cwd) {
  return {
    status: lines(git(cwd, ["status", "--porcelain"])),
    worktrees: lines(git(cwd, ["worktree", "list", "--porcelain"]))?.filter((l) => l.startsWith("worktree ")).map((l) => l.slice(9)) ?? null,
    branches: lines(git(cwd, ["for-each-ref", "--format=%(refname:short)", "refs/heads"])),
  };
}
// Local commits a lane left behind: each local branch that names the ticket and is ahead of its
// origin twin (or has none). Branch refs are shared by every worktree, so any cwd in the repo works.
// 2026-12-05: HLMNA-1850's engineer ended BLOCKED with gate-green commit 7e1e461dc never pushed.
function unpushed(cwd, ticket) {
  const want = String(ticket || "").toLowerCase();
  if (!want) return [];
  const out = [];
  for (const b of lines(git(cwd, ["for-each-ref", "--format=%(refname:short)", "refs/heads"])) || []) {
    if (!b.toLowerCase().includes(want)) continue;
    const remote = git(cwd, ["rev-parse", "--verify", "--quiet", `refs/remotes/origin/${b}`]);
    const n = Number((git(cwd, ["rev-list", "--count", remote ? `origin/${b}..${b}` : b, ...(remote ? [] : ["--not", "--remotes=origin"])]) || "0").trim());
    if (n > 0) out.push({ branch: b, ahead: n, head: (git(cwd, ["rev-parse", "--short=9", b]) || "").trim(), onOrigin: !!remote });
  }
  return out;
}
// Uncommitted edits a lane left in a worktree of its ticket. Unpushed commits miss these
// (2026-12-05: HLMNA-1850's e5 ended BLOCKED with 11 files, +162 lines of prereview fixes
// never committed, and the lane said "unpushed 0").
function uncommitted(cwd, ticket) {
  const want = String(ticket || "").toLowerCase();
  if (!want) return [];
  const out = [];
  let wt = null;
  for (const l of lines(git(cwd, ["worktree", "list", "--porcelain"])) || []) {
    if (l.startsWith("worktree ")) { if (wt) check(wt); wt = { path: l.slice(9) }; }
    else if (l.startsWith("branch ") && wt) wt.branch = l.slice(7).replace(/^refs\/heads\//, "");
  }
  if (wt) check(wt);
  function check(w) {
    if (!w.branch || !(w.branch.toLowerCase().includes(want) || w.path.toLowerCase().includes(want))) return;
    const st = lines(git(w.path, ["status", "--porcelain", "--untracked-files=no"])) || [];
    if (st.length) out.push({ worktree: w.path, branch: w.branch, files: st.length });
  }
  return out;
}
// Worktrees and branches are repo-wide (shared git dir), so other live sessions show up too.
// Keep only entries that name this lane's ticket, e.g. PROJ-12 or proj-12.
const added = (before, after, ticket) => {
  if (!before || !after) return null;
  const t = String(ticket || "").toLowerCase();
  return after.filter((x) => !before.includes(x) && (!t || x.toLowerCase().includes(t)));
};

// ---------- prompt ----------
function composePrompt(o, role) {
  const parts = [];
  const brief = readFileSync(o.brief, "utf8").trim();
  // A start file (`fleet start`) already holds the role card and links to the long role files;
  // an old-style brief still gets the full role skill and the standing brief.
  const startFile = brief.startsWith("<!-- fleet start file");
  parts.push(`# Fleet lane: ${o.role} for ${o.ticket}`);
  parts.push(`Executor: ${o.executor} · model: ${o.model} · sandbox: ${o.sandbox} · working dir: ${o.cwd}`);
  parts.push("");
  // A claude-cli lane is Claude Code itself: skills, hooks and CLAUDE.md work natively, no adapter.
  if (o.kind !== "claude-cli") parts.push(`FIRST read ${ADAPTER} and follow it. It explains how to run a skill written for Claude Code from ${o.executor}.`);
  if (startFile) {
    parts.push("Your brief below is your start file: your role card, the ticket's work pack, the tests or check list, the stack packs, and links to read when needed. Follow it; open a linked file only when its moment comes.");
  } else if (role?.card && existsSync(resolve(FLEET_ROOT, expand(role.card)))) {
    // 4.0: the short card first, the long role file only when the card does not answer
    parts.push(`Your role card: read ${resolve(FLEET_ROOT, expand(role.card))} and follow it, as the ${o.role}. Paths like core/... and engineering/... in it are relative to ${FLEET_ROOT}.` +
      (role.skill && role.skill !== role.card ? ` The long role file is ${resolve(FLEET_ROOT, expand(role.skill))}: open it only when the card does not answer a question.` : ""));
  } else if (role?.skill) {
    parts.push(`Your role skill: read ${resolve(FLEET_ROOT, expand(role.skill))} in full and follow it exactly, as the ${o.role}. Paths like core/... and engineering/... in it are relative to ${FLEET_ROOT}. Read each file in its skills/ folder only when its step comes, as the role file says. Where it names another role, its file is <section>/<role>/role.md under ${FLEET_ROOT}.`);
  }
  if (role?.standing_brief && !startFile) {
    parts.push(`FIRST read ${STANDING} and follow it exactly; it is part of this brief.`);
  }
  // How this role reaches Plane (roles.<role>.plane): the lane's own plane MCP server, never the REST API.
  if (role?.plane === "write") parts.push("Plane: read and write through your plane MCP server, as your role says. Never the REST API.");
  else if (role?.plane === "read") parts.push("Plane: read only, through your plane MCP server. Never create, update or comment.");
  // 2026-12-04: Codex models went code_mode_only and lanes stopped seeing MCP servers. The shell
  // command reaches the same plane server with the same tools and arguments.
  if (o.kind === "codex" && (role?.plane === "write" || role?.plane === "read") && o.sandbox === "read-only")
    parts.push("If no plane tool is in your tool list: this sandbox has no network, so read the ticket from your brief and end your report with the exact Plane comment under a line 'PLANE COMMENT:'. The PM posts it. Never stop with \"plane MCP unavailable\".");
  else if (o.kind === "codex" && (role?.plane === "write" || role?.plane === "read"))
    parts.push(`If no plane tool is in your tool list, call the same tools through the shell: ${FLEET_ROOT}/scripts/fleet plane <tool> '<json arguments>' (for example: ${FLEET_ROOT}/scripts/fleet plane workitem '{"action":"body","workitem_identifier":"${o.ticket || "PROJ-1"}"}'). Same tools and arguments as the plane MCP. Never report "plane MCP unavailable" before trying it.`);
  if (o.sandbox === "read-only") {
    const viaPm = Array.isArray(role?.via_pm) && role.via_pm.length
      ? ` You cannot write the fleet's state files either. End your report with ${role.via_pm.join(", then ")}. The PM records them for you.`
      : "";
    parts.push(role?.plane === "write"
      ? "This lane is READ-ONLY for files. Do not edit files, commit or push. Your Plane writes go through the plane MCP only." + viaPm
      : "This lane is READ-ONLY. Do not edit files, commit, push, or write to Plane. Report only." + viaPm);
    // the lane guard allows only these; saying so up front saves denied calls
    if (o.kind === "antigravity" && o.allow?.length) {
      parts.push(`Shell here runs only commands that start with: ${o.allow.join(", ")}. One command per call, no pipes, redirects, && or $(...). Prefer your own file tools (view_file, grep_search, find_by_name, list_dir) for reading and searching.`);
    }
  }
  parts.push("");
  parts.push("## Brief from the PM");
  parts.push("");
  parts.push(brief);
  parts.push("");
  parts.push("## Final message");
  parts.push("Your final message is ONLY the report line or block your role skill specifies (or the brief asks for). Nothing before or after it.");
  return parts.join("\n") + "\n";
}

// ---------- argv per executor ----------
function codexArgv(o, exe, finalPath) {
  const argv = ["exec", "--json", "-o", finalPath, "-m", o.model, "-C", o.cwd];
  const prof = exe.sandbox_profiles?.[o.sandbox];
  if (!prof) usage(`codex has no sandbox profile "${o.sandbox}" (have: ${Object.keys(exe.sandbox_profiles || {}).join(", ")})`);
  argv.push(...prof.args);
  if (o.effort) argv.push("-c", `model_reasoning_effort="${o.effort}"`);
  for (const name of exe.disable_mcp || []) argv.push("-c", `mcp_servers.${name}.enabled=false`);
  // Plugins bring their own tools (cua_repl drives the user's real browser and desktop), so
  // turning off an MCP server is not enough: name the plugin too.
  for (const name of exe.disable_plugins || []) argv.push("-c", `plugins."${name}".enabled=false`);
  // codex exec runs with approval_policy=never, and MCP calls need approval unless the
  // server says otherwise: without this every plane call fails ("requires approval").
  for (const name of exe.mcp_approve || []) argv.push("-c", `mcp_servers.${name}.default_tools_approval_mode="approve"`);
  // Non-secret per-lane overrides only (e.g. which binary). Values are JSON, which is valid
  // TOML for strings and string arrays. Never put credentials here: argv is visible in ps.
  for (const [name, fields] of Object.entries(exe.mcp_overrides || {})) {
    for (const [k, v] of Object.entries(fields)) argv.push("-c", `mcp_servers.${name}.${k}=${JSON.stringify(v)}`);
  }
  argv.push("-"); // prompt on stdin
  return argv;
}
function opencodeArgv(o, exe) {
  const model = o.model.includes("/") ? o.model : `${exe.provider}/${o.model}`;
  const agent = o.sandbox === "read-only" ? exe.agents?.["read-only"]?.args : exe.agents?.write?.args;
  if (!agent) usage(`opencode has no agent args for sandbox "${o.sandbox}"`);
  const argv = ["run", "--format", "json", "--model", model, "--dir", o.cwd, ...agent];
  // opencode calls reasoning effort a "variant"; the names are the provider's own.
  if (o.effort) argv.push("--variant", o.effort);
  return argv;
}

// Claude Code against another provider: the prompt goes on stdin, the provider comes from env.
function claudeCliArgv(o, exe, mcpPath) {
  const prof = exe.permission_profiles?.[o.sandbox];
  if (!prof) usage(`${o.executor} has no permission profile "${o.sandbox}" (have: ${Object.keys(exe.permission_profiles || {}).join(", ")})`);
  const argv = ["-p", "--output-format", "stream-json", "--verbose", "--model", o.model,
    "--no-session-persistence", "--add-dir", FLEET_ROOT, ...prof.args, "--strict-mcp-config"];
  if (mcpPath) argv.push("--mcp-config", mcpPath);
  // A lane has one brief and needs no skill list, no agent list and no long default prompt. Measured on one
  // project: 63k tokens before the first word with everything on, 19k like this, CLAUDE.md still loaded.
  if (exe.lane_agent) argv.push("--disable-slash-commands", "--agents", JSON.stringify({ "fleet-lane": exe.lane_agent }), "--agent", "fleet-lane");
  if (o.effort) argv.push("--effort", o.effort);
  return argv;
}
// Antigravity CLI: the prompt goes on stdin as one stream-json message; MCP comes from agy's
// global config (antigravity-setup), since agy has no per-run MCP flag.
function antigravityArgv(o, exe) {
  const prof = exe.permission_profiles?.[o.sandbox];
  if (!prof) usage(`${o.executor} has no permission profile "${o.sandbox}" (have: ${Object.keys(exe.permission_profiles || {}).join(", ")})`);
  const argv = ["--input-format", "stream-json", "--output-format", "stream-json", "--model", o.model,
    // The repo first: agy makes the first workspace the shell's cwd (2026-12-05: with the fleet
    // folder first, a reviewer's git ran in the toolkit repo and could not see the ticket's branch).
    "--disable-slash-commands", "--add-dir", o.cwd, "--add-dir", FLEET_ROOT, ...prof.args];
  if (o.effort) argv.push("--effort", o.effort);
  return argv;
}
// The lane's own pkill and killall come first in its PATH and end only what the lane started (fleetkill.py).
// Each CLI builds the PATH of its shell its own way, measured 2026-12-30: agy keeps the lane's; Codex starts a
// login shell, whose startup files put their own folders in front; Claude Code restores the PATH of a snapshot
// and then reads CLAUDE_ENV_FILE.
const LANE_BIN = join(FLEET_ROOT, "core/lane-bin");
const FLEETKILL = join(FLEET_ROOT, "core/scripts/fleetkill.py");
function laneKillGuard(kind, env, argv, out) {
  const q = (s) => `'${s.replace(/'/g, `'\\''`)}'`;
  env.PATH = `${LANE_BIN}:${env.PATH || "/usr/local/bin:/usr/bin:/bin"}`;
  if (kind === "codex") argv.splice(argv.length - 1, 0, "-c", "allow_login_shell=false");   // before the "-" of the prompt
  if (kind !== "claude-cli") return;
  const file = join(out, "lane-env.sh");
  const before = env.CLAUDE_ENV_FILE;
  writeFileSync(file, `${before ? `[ ! -r ${q(before)} ] || . ${q(before)}\n` : ""}export PATH=${q(LANE_BIN)}:"$PATH"\n`);
  env.CLAUDE_ENV_FILE = file;
  if (!argv.includes("--settings")) argv.push("--settings", JSON.stringify({ hooks: { PreToolUse: [{ matcher: "Bash|Monitor",
    hooks: [{ type: "command", command: `python3 ${q(FLEETKILL)} hook`, timeout: 10 }] }] } }));
}
const AGY_MCP = join(HOME, ".gemini/config/mcp_config.json");
const AGY_PLUGIN = join(HOME, ".gemini/config/plugins/plane-fleet-lanes");
const GUARD_SRC = join(FLEET_ROOT, "core/references/antigravity-plugin");
// What antigravity-setup should have done: MCP servers registered, lane guard plugin linked here.
function agyMcpMissing(exe) {
  let have = {};
  try { have = JSON.parse(readFileSync(AGY_MCP, "utf8")).mcpServers || {}; } catch {}
  const missing = (exe.mcp_servers || []).filter((n) => !have[n]);
  let linked = false;
  // The link may point at another checkout of the toolkit. What counts is that agy runs this same guard.
  try {
    const files = readdirSync(GUARD_SRC).sort();
    linked = realpathSync(AGY_PLUGIN) === realpathSync(GUARD_SRC) ||
      (readdirSync(AGY_PLUGIN).sort().join() === files.join() &&
       files.every((f) => readFileSync(join(AGY_PLUGIN, f)).equals(readFileSync(join(GUARD_SRC, f)))));
  } catch {}
  // every lane runs with --dangerously-skip-permissions, so a lane without its guard never starts
  let disabled = false;
  try { disabled = JSON.parse(readFileSync(join(HOME, ".gemini/config/config.json"), "utf8")).plugins?.["plane-fleet-lanes"]?.enabled === false; } catch {}
  return [...missing, ...(linked ? [] : ["lane guard plugin not linked"]), ...(disabled ? ["lane guard plugin disabled in agy"] : [])];
}

// Copy the named MCP servers out of the user's Claude config into a 0600 file for this lane only.
function writeLaneMcp(exe, out) {
  const names = exe.mcp_servers || [];
  if (!names.length) return null;
  let src = {};
  try { src = JSON.parse(readFileSync(expand(exe.mcp_source || "~/.claude.json"), "utf8")).mcpServers || {}; } catch {}
  const servers = Object.fromEntries(names.filter((n) => src[n]).map((n) => [n, src[n]]));
  const path = join(out, "mcp.json");
  writeFileSync(path, JSON.stringify({ mcpServers: servers }), { mode: 0o600 });
  return { path, missing: names.filter((n) => !src[n]) };
}

// ---------- event parsing (best effort; the raw stream is always kept) ----------
function makeScanner(onEvent) {
  let buf = "";
  return (text) => {
    buf += text;
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim();
      buf = buf.slice(i + 1);
      if (!line.startsWith("{")) continue;
      try { onEvent(JSON.parse(line)); } catch { /* not an event */ }
    }
  };
}

// ---------- run ----------
async function run(opts) {
  const executor = opts.positional[0];
  for (const k of ["model", "role", "ticket", "cwd", "brief", "out"]) if (!opts[k]) usage(`missing --${k}`);
  const cwd = resolve(expand(opts.cwd));
  if (!existsSync(cwd)) usage(`--cwd ${cwd} does not exist`);
  const brief = resolve(expand(opts.brief));
  if (!existsSync(brief) || !readFileSync(brief, "utf8").trim()) usage(`--brief ${brief} is missing or empty`);
  const out = resolve(expand(opts.out));

  const { registry, source } = loadRegistry(cwd);
  if (!registry) usage(`registry ${REGISTRY} is missing: spawn the claude fallback instead`);
  const exe = registry.executors?.[executor];
  if (!exe) usage(`unknown executor "${executor}" (have: ${Object.keys(registry.executors || {}).join(", ")})`);
  if (exe.kind !== executor && !["codex", "opencode", "claude-cli", "antigravity"].includes(exe.kind)) usage(`executor kind ${exe.kind} is not runnable here`);
  // 5.0: Claude runs as a lane too (claude -p on the user's own login), so a script can carry a ticket
  // across vendors. The Agent tool still works for a PM that spawns by hand.
  const kind = executor === "claude" ? "claude-cli" : exe.kind;
  if (opts.role === "pm") usage("the PM never runs as a lane");
  // An old role name (scan) runs as its 4.0 role (scanner) but keeps its own name in the log.
  const named = registry.roles?.[opts.role];
  const role = named?.alias_of ? { ...(registry.roles?.[named.alias_of] || {}), ...named, alias_of: named.alias_of } : named;
  if (!role || opts.role.startsWith("$")) usage(`unknown role "${opts.role}" (have: ${Object.keys(registry.roles || {}).filter((r) => !r.startsWith("$")).join(", ")})`);
  // Every role names the executors that can do its whole job (executors.json roles.<role>.executors).
  if (Array.isArray(role.executors) && !role.executors.includes(executor)) {
    usage(`${executor} cannot run the ${opts.role} role: ${role.sandbox_why || "not in roles." + opts.role + ".executors"} (allowed: ${role.executors.join(", ")})`);
  }
  // 5.0: `--model strong` is a level, and a name the CLI no longer offers is swapped before the lane starts
  // (fleetmodels.py). Lanes used to start on retired models and fail.
  let model = opts.model, modelWarning = null;
  {
    const r = spawnSync("python3", [join(FLEET_ROOT, "core/scripts/fleetmodels.py"), "offered", executor, model], { cwd, encoding: "utf8", timeout: 20000 });
    const now = (r.stdout || "").trim();
    if (r.status === 0 && !now) usage(`${executor} offers no model for "${model}" now; see \`fleet models ${executor}\``);
    if (now && now !== model) { modelWarning = `"${model}" is now ${now}`; model = now; }
  }
  const sandbox = opts.sandbox || role.sandbox || "read-only";
  const refusal = freeModelRefusal(registry, executor, model, opts.role, sandbox);
  if (refusal) usage(refusal);
  const timeoutSec = Number(opts.timeout || role.timeout_sec || 3600);
  if (!Number.isFinite(timeoutSec) || timeoutSec <= 0) usage("--timeout must be a positive number of seconds");

  // Without --effort a CLI takes the user's own default, and that changes when they pick another effort in one of
  // their sessions. `level_effort` keeps a lane's effort apart from it. The log keeps the plain executor:model key.
  const level = Object.entries(exe.level_aliases || {}).find(([, m]) => m === model)?.[0];
  const defaultEffort = opts.effort ? null : exe.level_effort?.[level] || null;

  mkdirSync(out, { recursive: true });
  const o = { executor, kind, model, role: opts.role, ticket: opts.ticket, cwd, brief, sandbox, effort: opts.effort || defaultEffort, allow: exe.lane_guard?.read_only_commands };
  const paths = {
    prompt: join(out, "prompt.md"), events: join(out, "events.jsonl"), stderr: join(out, "stderr.log"),
    final: join(out, "last-message.txt"), result: join(out, "result.json"), started: join(out, "started.json"),
  };
  writeFileSync(paths.prompt, composePrompt(o, role));

  const bin = exe.binary || kind;
  const guardKills = process.platform !== "win32" && fleetctl(["config", "--cwd", cwd, "--get", "fleet.lane_kill_guard"]).out.trim() !== "false";
  const laneMcp = kind === "claude-cli" ? writeLaneMcp(exe, out) : null;
  const argv = kind === "codex" ? codexArgv(o, exe, paths.final)
    : kind === "claude-cli" ? claudeCliArgv(o, exe, laneMcp?.path)
    : kind === "antigravity" ? antigravityArgv(o, exe) : opencodeArgv(o, exe);
  const stdinText = kind === "antigravity"
    ? JSON.stringify({ event: "user", message: { content: readFileSync(paths.prompt, "utf8") } }) + "\n"
    : readFileSync(paths.prompt, "utf8");
  const env = { ...process.env };
  // The agent inside this lane is already admitted: the machine gate leaves its own spawn out of
  // the running count when it asks (2026-12-04: a tester's own `fleet resources --wait` counted
  // itself, said room 0 and stopped).
  env.FLEET_LANE = `${o.ticket}:${o.role}`;
  // A lock holder needs a pid that lives as long as the lane. A Codex or Antigravity command runs
  // in a fresh shell, so its $$ is dead the moment that command ends (2026-12-05: a holder said
  // pid=97105, never alive, so a stale check would have freed a lock the lane still needed).
  env.FLEET_LANE_PID = String(process.pid);
  if (guardKills) laneKillGuard(kind, env, argv, out);
  env.FLEET_LANE_OUT = out;     // `fleet browsers turn` reads there whether a browser was ended for memory
  // The lane starts with the slot's database in DATABASE_URL, so a command run without exporting it
  // hits the slot, not the repo default (2026-12-04: a rerun used the default URL and its teardown
  // tried to delete branches in the owner's shared local database; a foreign key stopped it).
  try {
    const slot = (readFileSync(o.brief, "utf8").match(/^\s*-?\s*Slot:\s*([A-Za-z0-9]+)\s*$/m) || [])[1];
    if (slot) {
      const get = (k) => { const r = fleetctl(["config", "--get", k, "--cwd", o.cwd]); try { return JSON.parse(r.out); } catch { return null; } };
      const s = get(`fleet.slots.${slot}`); const tpl = get("fleet.slot_db_template.url_template");
      if (s && s.db && typeof tpl === "string" && tpl.includes("<db>")) {
        env.DATABASE_URL = tpl.replace("<db>", s.db);
        env.FLEET_SLOT = slot; env.FLEET_SLOT_DB = s.db;
      }
    }
  } catch {}
  // Credentials the executor's own config references as env vars ({env:NAME}): taken from the
  // environment, else from the file the registry names. Values never reach argv, logs or stdout.
  if (exe.env_file && Array.isArray(exe.env_names)) {
    for (const name of exe.env_names) {
      if (env[name]) continue;
      const v = readEnvVar(expand(exe.env_file), name);
      if (v) env[name] = v;
    }
  }
  if (kind === "antigravity") {
    // Read by the lane guard hook (antigravity-plugin/lane-guard.mjs); nothing in it is secret.
    const g = exe.lane_guard || {};
    const policy = { sandbox, mcp_servers: exe.mcp_servers || [], deny_tools: g.deny_tools || [], write_tools: g.write_tools || [],
      read_tools: g.read_tools || [], seen: join(out, "guard-seen"),
      allow_commands: g.read_only_commands || [], mcp_read_actions: g.mcp_read_actions || "^$",
      full_deny_commands: g.full_deny_commands || [], kill_check: guardKills ? FLEETKILL : null, denied_log: join(out, "denied.jsonl"),
      // A role whose job includes Plane writes (planner, reviewer) keeps them in a read-only lane:
      // read-only is about files, not the board (2026-12-05: a planner could not post its pack).
      plane_write: role?.plane === "write" };
    for (const f of [policy.denied_log, policy.seen]) rmSync(f, { force: true });
    writeFileSync(join(out, "lane-policy.json"), JSON.stringify(policy, null, 2) + "\n");
    env.FLEET_LANE_POLICY = join(out, "lane-policy.json");
  }
  if (kind === "opencode" && exe.config_content) {
    const { $comment, ...cfg } = exe.config_content;
    const json = expand(JSON.stringify(cfg)).replace(/~\//g, `${HOME}/`);
    env.OPENCODE_CONFIG_CONTENT = json;
  }
  if (kind === "claude-cli") {
    // Point this child (and every subagent it spawns) at the provider. Its own key wins over the
    // claude.ai login; no alias may fall through to an Anthropic model id.
    if (executor === "claude") env.CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1";   // its own login, its own model names
    else {
    if (!exe.base_url || !exe.auth_env) usage(`${executor} needs base_url and auth_env in the registry`);
    delete env.ANTHROPIC_API_KEY;
    env.ANTHROPIC_BASE_URL = exe.base_url;
    env.ANTHROPIC_AUTH_TOKEN = env[exe.auth_env] || "";
    for (const k of ["ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
      "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_SMALL_FAST_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL"]) env[k] = model;
    env.CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = "1";
    }
  }
  // Fleet hygiene for anything the lane runs (standing brief): no shared Nx daemon.
  env.NX_DAEMON = "false";
  // Temp files off the internal disk: fleet.tool_caches.tmpdir (config) becomes the lane's TMPDIR, so
  // Jest, Nx and tmp-* files land there. Keep the path short: Nx opens unix sockets under it.
  if (cwd) {
    const t = fleetctl(["config", "--cwd", cwd, "--get", "fleet.tool_caches.tmpdir"]);
    const dir = t.code === 0 && t.out && t.out !== "null" ? resolve(expand(t.out.replace(/^"|"$/g, ""))) : "";
    if (dir) {
      if (dir.length > 55) process.stderr.write(`run-lane: fleet.tool_caches.tmpdir is ${dir.length} chars (max 55 for Nx sockets); TMPDIR left alone\n`);
      else try { mkdirSync(dir, { recursive: true }); env.TMPDIR = dir; }
      catch (e) { process.stderr.write(`run-lane: cannot use tmpdir ${dir} (${e.code}); TMPDIR left alone\n`); }
    }
  }

  // Before anything starts: the same spawn gate as the Claude hook (dry run shows it, never acts on it).
  const gate = spawnGate("check", opts.role, opts.ticket, cwd, !!opts["dry-run"], brief);
  if (opts["dry-run"]) {
    process.stdout.write(JSON.stringify({ bin, argv, cwd, sandbox, timeoutSec, prompt: paths.prompt, registry: source, modelWarning,
      role: opts.role, roleCard: role.card ? resolve(FLEET_ROOT, expand(role.card)) : null, plane: role.plane || null,
      startFile: readFileSync(brief, "utf8").trimStart().startsWith("<!-- fleet start file"), brief,
      gate: { ok: gate.ok !== false, gate: gate.gate || null, message: gate.message || null },
      ...(laneMcp ? { mcpServers: (exe.mcp_servers || []).filter((n) => !laneMcp.missing.includes(n)), mcpMissing: laneMcp.missing } : {}),
      ...(kind === "claude-cli" && executor !== "claude" ? { providerKey: env.ANTHROPIC_AUTH_TOKEN ? "set" : "MISSING" } : {}),
      ...(kind === "antigravity" ? { mcpMissing: agyMcpMissing(exe) } : {}) }, null, 2) + "\n");
    if (laneMcp) rmSync(laneMcp.path, { force: true });
    return 0;
  }

  const version = (() => {
    const r = spawnSync(bin, ["--version"], { encoding: "utf8", env, timeout: 15000 });
    return r.status === 0 ? r.stdout.trim().split("\n").pop() : null;
  })();
  // agy's own log, for the errors it never writes to its output. An older agy has no such option.
  const agyLog = kind === "antigravity" && /--log-file/.test(spawnSync(bin, ["--help"], { encoding: "utf8", env, timeout: 15000 }).stdout || "")
    ? join(out, "agy.log") : null;
  if (agyLog) { rmSync(agyLog, { force: true }); argv.unshift("--log-file", agyLog); }
  const startedAt = new Date();
  const before = snapshot(cwd);
  const base = {
    schema: "fleet-lane.result.v1", executor, kind, model, role: opts.role, ticket: opts.ticket, cwd, sandbox,
    effort: opts.effort || null, defaultEffort, timeoutSec, executorVersion: version, registry: source, modelWarning,
    startedAt: startedAt.toISOString(), promptPath: paths.prompt, logPath: paths.events, stderrPath: paths.stderr,
  };
  // One small file per lane under {state_home}/lanes, so a status view can list live lanes
  // without knowing every lane's --out. Best effort: a failed write never stops the lane.
  const laneFile = join(STATE_HOME, "lanes",
    `${startedAt.getTime()}-${executor}-${opts.role}-${opts.ticket}`.replace(/[^A-Za-z0-9._-]/g, "_") + ".json");
  const writeLane = (fields) => {
    try {
      mkdirSync(dirname(laneFile), { recursive: true });
      writeFileSync(laneFile, JSON.stringify({ executor, model, effort: opts.effort || null, role: opts.role,
        ticket: opts.ticket, cwd, out, startedAt: base.startedAt, pid: process.pid, ...fields }) + "\n");
    } catch {}
  };
  const finish = (fields) => {
    if (laneMcp) rmSync(laneMcp.path, { force: true }); // it may hold MCP credentials
    const after = snapshot(cwd);
    const result = {
      ...base, ...fields,
      finishedAt: new Date().toISOString(), durationMs: Date.now() - startedAt.getTime(),
      touchedFiles: after.status, worktreesAdded: added(before.worktrees, after.worktrees, opts.ticket), branchesAdded: added(before.branches, after.branches, opts.ticket),
    };
    if (["engineer", "tester"].includes(opts.role) && result.status !== "refused") {
      const left = unpushed(cwd, opts.ticket);
      if (left.length) result.unpushed = left;
      const dirty = uncommitted(cwd, opts.ticket);
      if (dirty.length) result.uncommitted = dirty;
    }
    // An engineer that pushed a new head without `fleet spec green` at it leaves the tester gate
    // shut (2026-12-05: HLMNA-1861 e4 pushed fa6b25a50, record at 7dc7402f6). Say so at the end
    // of the lane, while the engineer's worktree is still there to rerun it.
    if (opts.role === "engineer" && result.status === "completed" && !result.unpushed) {
      const c = spawnSync("python3", [join(FLEET_ROOT, "core/scripts/fleetspec.py"), "check", opts.ticket, "--json", "--cwd", cwd],
                          { encoding: "utf8", timeout: 150000 });
      try {
        const probs = (JSON.parse((c.stdout || "").trim().split("\n").pop()).problems || []).filter((p) => /green record/.test(p));
        if (probs.length) result.specStale = probs;
      } catch { /* no spec on this ticket, or the check could not run */ }
    }
    if (result.status === "failed" && result.error && result.durationMs < 180000) {
      spawnSync("python3", [join(FLEET_ROOT, "core/scripts/fleetmodels.py"), "failed", executor, model], { cwd, input: String(result.error), encoding: "utf8", timeout: 20000 });
    }
    writeFileSync(paths.result, JSON.stringify(result, null, 2) + "\n");
    writeLane({ status: result.status, finishedAt: result.finishedAt, durationMs: result.durationMs, usage: result.usage || null });
    // A reviewer or tester lane ends its report with the `fleet verdict` line it would run. A
    // read-only lane cannot write the fleet's state, and one that could sometimes only printed
    // it (2026-12-04: the rework gate then refused the engineer). Record it here, once: --once
    // skips a verdict the lane already wrote itself.
    let verdictNote = "";
    // Never for a prereview: its findings are advice to the engineer, not a joint-check verdict
    // (2026-12-05: a deepseek prereview printed `fleet verdict ... --pass` lines and this hook
    // recorded a reviewer PASS on HLMNA-1865 at 118d9e09a).
    const prereview = process.env.FLEET_PREREVIEW === "1" || (() => { try { return /^\s*mode:\s*prereview\s*$/im.test(readFileSync(brief, "utf8")); } catch { return false; } })();
    if (!prereview && ["reviewer", "tester"].includes(opts.role) && result.status === "completed" && /fleet verdict /.test(result.lastMessage || "")) {
      const v = spawnSync("python3", [join(FLEET_ROOT, "core/scripts/fleetrework.py"), "verdict", "--from-result", paths.result, "--cwd", cwd],
                          { encoding: "utf8", timeout: 60000 });
      verdictNote = `verdict: ${((v.stdout || "") + (v.stderr || "")).trim().split("\n").slice(-2).join(" · ") || `exit ${v.status}`}\n`;
    }
    const summary = `lane ${result.status} · ${executor}/${model} · ${opts.role} ${opts.ticket} · exit ${result.exitCode} · ${Math.round(result.durationMs / 1000)}s · ${paths.result}`;
    const why = (result.status === "deferred" && result.error ? result.error + "\n" : "") +
      (result.unpushed ? result.unpushed.map((u) => `UNPUSHED ${u.branch}: ${u.ahead} local commit(s) up to ${u.head} not on origin. Push them before anything else touches the worktree.\n`).join("") : "") +
      (result.uncommitted ? result.uncommitted.map((u) => `UNCOMMITTED ${u.branch}: ${u.files} changed file(s) in ${u.worktree} not committed. Commit and push them, or save a patch, before anything resets or removes the worktree.\n`).join("") : "") +
      (result.specStale ? result.specStale.map((p) => `SPEC STALE: ${p}. The tester gate stays shut until it is recorded at the pushed head.\n`).join("") : "");
    process.stdout.write(summary + "\n" + why + verdictNote + (result.lastMessage ? `--- last message ---\n${result.lastMessage}\n` : ""));
    return result;
  };

  if (gate.ok === false) {
    finish({ status: "refused", exitCode: 77, signal: null, lastMessage: "", gate: gate.gate, error: gate.message });
    process.stderr.write(gate.message + "\n");
    return 77;
  }
  // Resource gate (fleetres.py): a lane is not launched on a machine that is already short of
  // memory, swap, CPU or disk. Engineers and testers are heavy unless read-only; a heavy lane
  // also needs room for one more. 2026-10-29: four sessions plus an 11 GB watchman took a
  // 32 GB Mac to 900 MB of swap left; the old gate was prose the PM skipped.
  // A start file names the head it checks. When the branch has moved on, the file is stale: the
  // lane would review or test an older round. Refuse it, so the PM rebuilds with `fleet start`.
  {
    const btxt = readFileSync(brief, "utf8");
    const head = (btxt.match(/^\s*-?\s*Head:\s*([0-9a-f]{7,40})\s*$/m) || [])[1];
    const branch = (btxt.match(/^\s*-?\s*Branch:\s*(\S+)\s*$/m) || [])[1];
    if (head && branch && ["reviewer", "tester"].includes(opts.role)) {
      const r = spawnSync("git", ["-C", cwd, "ls-remote", "origin", `refs/heads/${branch}`], { encoding: "utf8", timeout: 30000 });
      const remote = (r.stdout || "").trim().split(/\s+/)[0] || "";
      if (remote && !remote.startsWith(head) && !head.startsWith(remote)) {
        const msg = `REFUSED: the start file checks ${head.slice(0, 9)}, but ${branch} is at ${remote.slice(0, 9)} now. ` +
                    `Rebuild it: \`fleet start ${opts.ticket} --role ${opts.role} --branch ${branch}\` (it stamps the current head).`;
        finish({ status: "refused", exitCode: 77, signal: null, lastMessage: "", error: msg });
        process.stderr.write(msg + "\n");
        return 77;
      }
    }
  }
  // The slot named in the brief must be clean before a heavy lane uses it. The PM is meant to run
  // verify-clean and release after each lane (spawn-tester.md); twice on 2026-12-04 it did not,
  // and a tester stopped at once on the last lane's database. release refuses while a live
  // process holds the slot's ports, so a slot in use is never touched.
  {
    const slot = (readFileSync(brief, "utf8").match(/^\s*-?\s*Slot:\s*([A-Za-z0-9]+)\s*$/m) || [])[1];
    if (slot && ["engineer", "tester"].includes(opts.role) && opts.sandbox !== "read-only") {
      const fleetBin = join(dirname(FLEETCTL), "fleet");
      const v = spawnSync(fleetBin, ["slot", "verify-clean", slot, "--cwd", cwd], { encoding: "utf8", timeout: 60000 });
      if (v.status !== 0) {
        const r = spawnSync(fleetBin, ["slot", "release", slot, "--cwd", cwd], { encoding: "utf8", timeout: 120000 });
        if (r.status !== 0) {
          finish({ status: "deferred", exitCode: 75, signal: null, lastMessage: "", resumeAt: null,
                   error: `NOT STARTED: slot ${slot} is not clean and could not be released (in use?). ` +
                          `${((r.stdout || "") + (r.stderr || "")).trim().split("\n").slice(-3).join(" · ")}` });
          return 75;
        }
        process.stderr.write(`slot ${slot} released before the lane: ${(r.stdout || "").trim().split("\n").slice(-1)[0]}\n`);
      }
    }
  }
  if (!opts["ignore-resources"]) {
    const heavy = ["engineer", "tester"].includes(opts.role) && opts.sandbox !== "read-only";
    const r = spawnSync("python3", [join(dirname(FLEETCTL), "fleetres.py"), "--gate", heavy ? "heavy" : "light", "--json", "--cwd", cwd],
                        // the gate leaves this lane's own ticket and role out: the run-lane process is
                        // alive while it asks, so an older spawn row of the pair would count the lane
                        // itself (2026-12-05: HLMNA-1850's finisher deferred twice at room 0 of 1)
                        { encoding: "utf8", timeout: 60000, env: { ...process.env, FLEET_LANE: `${opts.ticket}:${opts.role}` } });
    let gate = null; try { gate = JSON.parse((r.stdout || "").trim()); } catch {}
    if (gate && !gate.admit) {
      finish({ status: "deferred", exitCode: 75, signal: null, lastMessage: "", resources: gate, resumeAt: null,
               error: `NOT STARTED: the machine gate admits no ${heavy ? "heavy" : "light"} lane now (room for ${gate.room_heavy ?? "?"} heavy). ` +
                      `Queue it (\`fleet queue add\`) and send it when \`fleet queue next\` prints it. Machine: ${gate.summary}` });
      return 75;
    }
  }
  // Budget gate (fleetctl budget check): a held executor is not launched. The PM sleeps until
  // resumeAt on a background timer and re-runs, or picks again (selection skips held executors).
  if (!opts["ignore-budget"]) {
    const b = fleetctl(["budget", "check", executor, "--model", model, "--json", "--cwd", cwd]);
    let check = null; try { check = JSON.parse(b.out); } catch {}
    // `fleet flow` sorts the models itself and takes one the pacer only slows down last (FLEET_PACE_OK).
    const paced = process.env.FLEET_PACE_OK === "1" && check?.state === "hold" && /^ahead of pace/.test(check.note || "");
    if (!paced && (check && check.state !== "ok")) {
      finish({ status: "deferred", exitCode: 75, signal: null, lastMessage: "", budget: check,
               resumeAt: check.resume_at ? new Date(check.resume_at * 1000).toISOString() : null,
               error: `NOT STARTED: ${executor} is on budget ${check.state}${check.note ? " (" + check.note + ")" : ""}. Pick another executor or wait for resumeAt.` });
      return 75;
    }
  }
  if (kind === "claude-cli" && executor !== "claude" && !env.ANTHROPIC_AUTH_TOKEN) {
    finish({ status: "unavailable", exitCode: 127, signal: null, lastMessage: "", error: `${exe.auth_env} not found in the environment or env_file` });
    return 127;
  }
  if (kind === "antigravity" && agyMcpMissing(exe).length) {
    finish({ status: "unavailable", exitCode: 127, signal: null, lastMessage: "",
      error: `agy setup incomplete (${agyMcpMissing(exe).join(", ")}): run \`fleet antigravity-setup\` once` });
    return 127;
  }
  if (!version) {
    finish({ status: "unavailable", exitCode: 127, signal: null, lastMessage: "", error: `${bin} not found or --version failed` });
    return 127;
  }
  // The launch is certain now: use the owner's round allowance if the rework cap needed one (as the hook does).
  spawnGate("consume", opts.role, opts.ticket, cwd);
  writeFileSync(paths.started, JSON.stringify({ ...base, pid: process.pid }, null, 2) + "\n");
  writeLane({ status: "running" });
  fleetctl(["budget", "lane-start", executor, "--cwd", cwd]);

  const child = spawn(bin, argv, { cwd, env, stdio: ["pipe", "pipe", "pipe"], detached: true });
  // The agent runs in its own process group, so it outlives a crash of this script and keeps writing in the
  // worktree next to the lane that replaces it (2026-12-23). Whatever ends this script ends the agent.
  process.on("exit", () => {
    if (child.exitCode === null && child.signalCode === null) { try { process.kill(-child.pid, "SIGKILL"); } catch {} }
  });
  const errOut = createWriteStream(paths.stderr);
  let threadId = null; let sessionId = null; let tokenUsage = null; let cliResult = null; let agyResult = null;
  const textParts = new Map(); const order = [];
  let onAgyResult = null; let endedAfterResult = false;
  const scan = makeScanner((ev) => {
    if (kind === "codex") {
      if (ev.type === "thread.started" && ev.thread_id) threadId = ev.thread_id;
      if (ev.type === "turn.completed" && ev.usage) tokenUsage = ev.usage;
    } else if (kind === "antigravity") {
      if (ev.conversation_id) sessionId = ev.conversation_id;
      if (ev.event === "step_update" && ev.step_update?.step_type === "agent_response" && ev.step_update.text_delta) {
        const id = `step-${ev.step_update.step_index}`;
        if (!textParts.has(id)) order.push(id);
        textParts.set(id, (textParts.get(id) || "") + ev.step_update.text_delta);
      }
      if (ev.event === "result" && ev.result) {
        agyResult = ev.result;
        onAgyResult?.();
        // input_tokens leaves cache reads out (total_tokens = input + output); fold them in as codex does.
        const u = ev.result.usage || {};
        const cached = u.cache_read_tokens || 0;
        tokenUsage = { input_tokens: (u.input_tokens || 0) + cached, cached_input_tokens: cached,
          output_tokens: u.output_tokens || 0, reasoning_output_tokens: u.thinking_tokens || 0, num_turns: ev.result.num_turns ?? null };
      }
    } else if (kind === "claude-cli") {
      if (ev.session_id) sessionId = ev.session_id;
      if (ev.type === "result") {
        cliResult = ev;
        // Same shape as codex: input counts cache reads too, cached_input_tokens says how many.
        const u = ev.usage || {};
        const cached = u.cache_read_input_tokens || 0;
        tokenUsage = { input_tokens: (u.input_tokens || 0) + cached + (u.cache_creation_input_tokens || 0),
          cached_input_tokens: cached, output_tokens: u.output_tokens || 0, num_turns: ev.num_turns ?? null };
      }
    } else {
      const sid = ev.sessionID || ev.session_id; if (sid) sessionId = sid;
      if (ev.type === "text" && ev.part?.type === "text") {
        const id = ev.part.id || `anon-${order.length}`;
        if (!textParts.has(id)) order.push(id);
        textParts.set(id, ev.part.text ?? "");
      }
      // opencode reports tokens per step; sum them into the codex shape the log reads.
      const t = ev.type === "step_finish" ? ev.part?.tokens : null;
      if (t) {
        const u = tokenUsage || { input_tokens: 0, cached_input_tokens: 0, output_tokens: 0, reasoning_output_tokens: 0 };
        const read = t.cache?.read || 0;
        u.input_tokens += (t.input || 0) + read + (t.cache?.write || 0);
        u.cached_input_tokens += read;
        u.output_tokens += t.output || 0;
        u.reasoning_output_tokens += t.reasoning || 0;
        tokenUsage = u;
      }
    }
  });
  const dec = new StringDecoder("utf8");
  let lastOutputAt = Date.now();
  child.stdout.on("data", (c) => { lastOutputAt = Date.now(); appendFileSync(paths.events, c); scan(dec.write(c)); });
  child.stderr.on("data", (c) => errOut.write(c));
  child.stdin.on("error", () => {});
  child.stdin.end(stdinText);

  // agy can hit its quota and stay open: on 2026-12-23 a build ended on a 429 at 03:12, its last command was still
  // waiting for input, and nothing said so for 48 minutes. The error is only in agy's own log, so read that log.
  let quotaError = null; let quotaAt = 0; let logPos = 0; let logRest = "";
  const QUOTA_GRACE_MS = Number(process.env.FLEET_AGY_QUOTA_GRACE_SEC || 60) * 1000;
  const watchLog = agyLog ? setInterval(() => {
    try {
      const buf = readFileSync(agyLog);
      const lines = (logRest + buf.subarray(logPos).toString("utf8")).split("\n");
      logPos = buf.length; logRest = lines.pop();
      const hit = lines.find((l) => /agent executor error:/.test(l) && /RESOURCE_?EXHAUSTED|HTTP 429|quota reached/i.test(l));
      if (hit) { quotaAt = Date.now(); quotaError = hit.replace(/^.*?agent executor error:\s*/, "").slice(0, 400); }
    } catch {}
    if (!quotaAt) return;
    if (lastOutputAt > quotaAt) { quotaAt = 0; quotaError = null; return; }      // it went on by itself
    if (Date.now() - quotaAt >= QUOTA_GRACE_MS && child.exitCode === null && child.signalCode === null) {
      clearInterval(watchLog);
      errOut.write(`[run-lane] ended: ${quotaError}\n`);
      killTree("SIGTERM"); setTimeout(() => killTree("SIGKILL"), 10000).unref();
    }
  }, Number(process.env.FLEET_AGY_LOG_POLL_SEC || 10) * 1000) : null;

  const killTree = (sig) => { try { process.kill(-child.pid, sig); } catch { try { child.kill(sig); } catch {} } };
  let reason = null;
  // agy writes its result event and sometimes never exits (2026-12-05, s-1865: "interrupted" at
  // 455 s, the process alive until the PM killed it at 677 s). The result is the end of the lane:
  // give the process a grace period to exit, then end it and keep the result.
  const RESULT_GRACE_MS = Number(process.env.FLEET_AGY_RESULT_GRACE_SEC || 60) * 1000;
  onAgyResult = () => {
    setTimeout(() => { if (child.exitCode === null && child.signalCode === null) {
      endedAfterResult = true; killTree("SIGTERM"); setTimeout(() => killTree("SIGKILL"), 10000).unref(); } }, RESULT_GRACE_MS).unref();
  };
  // A lane still writing events at its timeout is working, not hung: two engineers on 2026-12-05
  // (e1-1862, e2-1864) were killed mid pre-push and mid final spec run after waiting on the shared
  // heavy-job locks. Extend an active lane in steps, up to a hard cap; a quiet lane ends on time.
  const EXTEND_SEC = Number(process.env.FLEET_LANE_EXTEND_SEC ?? 1800);
  const EXTEND_MAX = Number(process.env.FLEET_LANE_EXTEND_MAX ?? 2);
  const ACTIVE_SEC = Number(process.env.FLEET_LANE_ACTIVE_SEC ?? 600);
  let extensions = 0;
  let timer;
  const onTimeout = () => {
    const idleSec = (Date.now() - lastOutputAt) / 1000;
    if (extensions < EXTEND_MAX && EXTEND_SEC > 0 && idleSec <= ACTIVE_SEC) {
      extensions += 1;
      errOut.write(`[run-lane] timeout reached while active (last output ${Math.round(idleSec)}s ago): extension ${extensions}/${EXTEND_MAX}, ${EXTEND_SEC}s more\n`);
      timer = setTimeout(onTimeout, EXTEND_SEC * 1000);
      return;
    }
    reason = "timeout"; killTree("SIGTERM"); setTimeout(() => killTree("SIGKILL"), 15000).unref();
  };
  timer = setTimeout(onTimeout, timeoutSec * 1000);
  for (const sig of ["SIGTERM", "SIGINT", "SIGHUP"]) {
    process.on(sig, () => { reason = reason || "aborted"; killTree("SIGTERM"); setTimeout(() => killTree("SIGKILL"), 5000).unref(); });
  }

  // The lane's test browsers: listed, logged and, when memory runs out, ended (fleetbrowsers.py). It prints
  // "memory" when the whole lane has to stop. A watcher that cannot start never stops the lane.
  const browsersPy = join(FLEET_ROOT, "core/scripts/fleetbrowsers.py");
  rmSync(join(out, "browsers.json"), { force: true });
  const browserWatch = process.platform === "win32" ? null
    : spawn("python3", [browsersPy, "watch", "--pid", String(child.pid), "--lane", `${opts.ticket}:${opts.role}`, "--out", out, "--cwd", cwd],
            { cwd, stdio: ["ignore", "pipe", "inherit"] });
  browserWatch?.on("error", () => {});
  browserWatch?.stdout.on("data", (c) => {
    if (!/^memory$/m.test(String(c)) || child.exitCode !== null || child.signalCode !== null || reason) return;
    reason = "memory";
    errOut.write("[run-lane] stopped: this machine ran out of memory and this lane held the most test browsers\n");
    killTree("SIGTERM"); setTimeout(() => killTree("SIGKILL"), 10000).unref();
  });

  const { code, signal } = await new Promise((res) => child.on("close", (code, signal) => res({ code, signal })));
  clearTimeout(timer);
  clearInterval(watchLog);
  errOut.end();
  let browsers = null;
  if (browserWatch) {
    browserWatch.kill("SIGTERM");
    const r = spawnSync("python3", [browsersPy, "end", out], { encoding: "utf8", timeout: 40000 });
    try {
      const b = JSON.parse(readFileSync(join(out, "browsers.json"), "utf8"));
      browsers = { peak_mb: b.peak_mb, most_at_once: b.most_at_once, memory_stops: b.memory_stops, left_open: Number(r.stdout) || 0 };
    } catch { /* no browser in this lane */ }
  }
  if (reason === "timeout" || reason === "aborted" || reason === "memory") killTree("SIGKILL"); // sweep stragglers in the group
  // A server the lane started in its own process group outlives the group kill and holds the
  // slot's ports and DB connections, so the next lane on that slot is refused (2026-12-05: e1-1862
  // left its API server and nx serve; e2-1862 ended "slot not clean"). In the lane's own worktree
  // they are stopped, elsewhere only listed (2026-12-24: a check ran out of quota, its two servers
  // stayed, and the next model waited for the slot until someone stopped them by hand).
  const { left: leftovers, stopped: stoppedLeftovers } = await stopLeftovers(cwd, () => Date.now() - startedAt.getTime());
  if (stoppedLeftovers.length) {
    try { appendFileSync(paths.stderr, `[run-lane] stopped ${stoppedLeftovers.length} process(es) the lane left running: ${stoppedLeftovers.map((p) => `${p.pid} ${p.command}`).join(" | ")}\n`); } catch {}
  }
  if (leftovers.length) {
    try { appendFileSync(paths.stderr, `[run-lane] ${leftovers.length} process(es) left running in the lane's folders: ${leftovers.map((p) => `${p.pid} ${p.command}`).join(" | ")}\n`); } catch {}
  }

  let lastMessage = "";
  if (kind === "codex") { try { lastMessage = readFileSync(paths.final, "utf8").trim(); } catch {} }
  else if (kind === "claude-cli") {
    lastMessage = cliResult && !cliResult.is_error && typeof cliResult.result === "string" ? cliResult.result.trim() : "";
    if (lastMessage) writeFileSync(paths.final, lastMessage + "\n");
  }
  else if (kind === "antigravity") {
    // response is the final turn; the streamed steps are a fallback when the result never came
    lastMessage = agyResult?.status === "SUCCESS" && typeof agyResult.response === "string" ? agyResult.response.trim()
      : agyResult ? "" : (order.length ? textParts.get(order[order.length - 1]).trim() : "");
    if (lastMessage) writeFileSync(paths.final, lastMessage + "\n");
  }
  else { lastMessage = order.map((id) => textParts.get(id)).join("").trim(); if (lastMessage) writeFileSync(paths.final, lastMessage + "\n"); }

  // Quota or rate limit hit: record a back-off so the pacer holds this executor for a while.
  const RATE_RE = /\b429\b|rate[ _-]?limit|too many requests|usage limit|quota (exceeded|reached)|individual quota|insufficient_quota|RESOURCE_EXHAUSTED|credits balance is too low/i;
  let rateLimited = false;
  try {
    const tail = (p) => { const t = readFileSync(p, "utf8"); return t.slice(-200000); };
    // stderr: drop the log timestamps ("00:40:33.429138Z" is not a 429) and MCP transport
    // lines (a tool server dying is not the model's quota). This runner's own notes go too: they
    // quote command lines, and a leftover started with --no-rate-limit held Claude for 30 min (2026-12-24).
    const errText = existsSync(paths.stderr)
      ? tail(paths.stderr).split("\n")
          .filter((l) => !/rmcp::|mcp_server|transport/i.test(l))
          .map((l) => l.replace(/\[run-lane\] .*$/, "").replace(/^\S*\d{2}:\d{2}:\d{2}(\.\d+)?Z?\s*/, ""))
          .join("\n")
      : "";
    // events: only the error events themselves, and only their message, never a tool's
    // output (an agent reading docs that mention "rate limit" or "429" is not limited).
    const errMsg = (e) => {
      const parts = [e?.message, e?.error?.message, typeof e?.error === "string" ? e.error : null,
        e?.is_error === true && typeof e?.result === "string" ? e.result : null];
      return parts.filter((p) => typeof p === "string").join(" ");
    };
    const evText = existsSync(paths.events) ? tail(paths.events).split("\n").map((l) => {
      let e; try { e = JSON.parse(l); } catch { return ""; }
      const t = e?.type || e?.msg?.type || "";
      const isErr = /^(error|turn\.failed|session\.error|stream_error)$/.test(t) || e?.is_error === true || e?.status === "ERROR"
        || e?.result?.status === "ERROR";   // agy: {"event":"result","result":{"status":"ERROR","error":"Individual quota reached..."}}
      return isErr ? errMsg(e) + " " + errMsg(e?.msg) + " " + errMsg(e?.result) : "";
    }).filter(Boolean).join("\n") : "";
    rateLimited = RATE_RE.test(errText) || RATE_RE.test(evText);
  } catch {}
  rateLimited = rateLimited || quotaError !== null;
  if (rateLimited) {
    // "Resets in 24h0m33s": hold it for that long, not for the default half hour.
    const m = /resets? in (?:(\d+)d)?(?:(\d+)h)?(?:(\d+)m)?/i.exec(quotaError || agyResult?.error || "");
    const mins = m ? Number(m[1] || 0) * 1440 + Number(m[2] || 0) * 60 + Number(m[3] || 0) + 1 : 0;
    fleetctl(["budget", "backoff", executor, "--model", model, ...(mins > 1 ? ["--minutes", String(mins)] : []), "--reason", "rate limited in lane", "--cwd", cwd]);
  }
  // The provider had no room for this model (not a quota: the executor is fine, the model is not).
  // The lane did no work; say so, so the PM respawns on another model instead of logging a failure.
  let capacity = false;
  try {
    const evAll = existsSync(paths.events) ? readFileSync(paths.events, "utf8").slice(-20000) : "";
    capacity = /"type":"(error|turn\.failed)"[^\n]*(at capacity|try a different model|model is overloaded|overloaded_error)/i.test(evAll);
  } catch {}
  // agy can also end by itself and say so in its result ("Third-party quota reached. ... Resets in 158h15m25s.")
  const agyQuota = agyResult && agyResult.status !== "SUCCESS" && RATE_RE.test(agyResult.error || "") ? String(agyResult.error).slice(0, 400) : null;
  const exitedOk = code === 0 || (endedAfterResult && agyResult?.status === "SUCCESS");
  const ok = reason === null && exitedOk && lastMessage.length > 0;
  const status = reason === "memory" ? "deferred" : reason ?? (ok ? "completed" : capacity ? "deferred" : "failed");
  const exitCode = status === "timeout" ? 124 : status === "aborted" ? 130 : ok ? 0 : status === "deferred" ? 75 : (code && code !== 0 ? code : 1);
  const stderrTail = (() => { try { return readFileSync(paths.stderr, "utf8").split("\n").filter((l) => l.trim()).slice(-15); } catch { return []; } })();
  finish({
    status, exitCode, childExitCode: code, signal: signal || null, lastMessage, timeoutExtensions: extensions, leftovers, stoppedLeftovers,
    threadId, sessionId, usage: tokenUsage, rateLimited, ...(browsers ? { browsers } : {}),
    // agy soft-denies a tool it may not use and carries on: say which, so a read-only lane's gaps show
    ...(agyResult?.denied_actions?.length ? { deniedActions: agyResult.denied_actions.map((d) => d.action) } : {}),
    ...(kind === "antigravity" ? {
      guardSeen: existsSync(join(out, "guard-seen")),
      guardDenied: (() => { try { return readFileSync(join(out, "denied.jsonl"), "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l)); } catch { return []; } })(),
    } : {}),
    ...(agyResult && agyResult.status !== "SUCCESS" ? { agyStatus: agyResult.status, agyError: agyResult.error || null } : {}),
    ...(status !== "completed" ? { stderrTail, error: status === "failed" && !lastMessage ? "no final message from the executor" : undefined } : {}),
    // after the generic error, so it is not overwritten
    ...(quotaError || agyQuota ? { error: `out of quota: ${quotaError || agyQuota}` } : {}),
    ...(capacity ? { error: `NOT DONE: ${model} was at capacity at the provider and the run stopped. It may have left ` +
                            `uncommitted work in its worktree: check it, then respawn on another model (\`fleet pick\`).` } : {}),
    ...(reason === "memory" ? { memoryStop: true, error: "STOPPED FOR MEMORY: this machine ran out of memory and this lane held the most test " +
                            "browsers. It did not fail. Its work is in its worktree: start it again when `fleet resources` has room." } : {}),
  });
  return exitCode;
}

// ---------- main ----------
const opts = parseArgs(process.argv.slice(2));
const cmd = opts.positional[0];
if (!cmd) usage("missing executor or subcommand");
if (["pick", "budget", "log", "stats", "report", "selftest", "apply", "seed", "config"].includes(cmd)) {
  usage(`"${cmd}" is handled by fleetctl.py: call it through the fleet command`);
} else if (cmd === "mcp-exec") {
  // agy starts this as an MCP server: read the real entry (command, args, env with its secrets)
  // from the Claude config at start, so the secrets live in one file only.
  const name = opts.positional[1];
  if (!name) usage("mcp-exec needs a server name");
  let def = null;
  try { def = JSON.parse(readFileSync(expand(opts.source || "~/.claude.json"), "utf8")).mcpServers?.[name]; } catch {}
  if (!def?.command) usage(`no stdio MCP server "${name}" in ${opts.source || "~/.claude.json"}`);
  const child = spawn(def.command, def.args || [], { stdio: "inherit", env: { ...process.env, ...(def.env || {}) } });
  for (const sig of ["SIGTERM", "SIGINT", "SIGHUP"]) process.on(sig, () => child.kill(sig));
  child.on("exit", (code, sig) => process.exit(code ?? (sig ? 1 : 0)));
} else if (cmd === "antigravity-setup") {
  // agy has no per-run MCP flag: register each server the registry names in agy's global config,
  // pointing at mcp-exec. Uses agy's own `mcp add`, so its file format stays agy's business.
  const { registry } = loadRegistry(process.cwd());
  const exe = registry?.executors?.antigravity;
  if (!exe) usage("no antigravity executor in the registry");
  const fleetBin = join(FLEET_ROOT, "core/scripts/fleet");
  for (const name of exe.mcp_servers || []) {
    const r = spawnSync(exe.binary || "agy", ["mcp", "add", name, fleetBin, "mcp-exec", name], { encoding: "utf8" });
    process.stdout.write(`${name}: ${r.status === 0 ? "registered" : "FAILED"} (${fleetBin} mcp-exec ${name})\n${r.status === 0 ? "" : (r.stderr || r.stdout)}`);
    if (r.status !== 0) process.exit(1);
  }
  // The lane guard hook ships as an agy plugin. A link keeps it in step with this folder.
  mkdirSync(dirname(AGY_PLUGIN), { recursive: true });
  let current = null;
  try { current = realpathSync(AGY_PLUGIN); } catch {}
  if (current !== realpathSync(GUARD_SRC)) {
    if (existsSync(AGY_PLUGIN) || current) rmSync(AGY_PLUGIN, { force: true });
    symlinkSync(GUARD_SRC, AGY_PLUGIN, "dir");
  }
  process.stdout.write(`lane guard: ${AGY_PLUGIN} -> ${GUARD_SRC}\n`);
  process.exit(0);
} else {
  run(opts).then((c) => process.exit(c), (e) => { process.stderr.write(`run-lane: ${e?.stack || e}\n`); process.exit(1); });
}
