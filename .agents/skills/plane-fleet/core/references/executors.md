# Executors — who runs each fleet role

The fleet has **roles** (planner, engineer, tester, reviewer, scanner, board, PM) and **executors** (the
program that runs a role: a Claude subagent, the Codex CLI, opencode on Ollama Cloud, Claude Code
on Ollama Cloud, the Antigravity CLI on a Google AI plan). Any role
can in principle run on any executor. The PM picks one per spawn.

The role skills don't change. An engineer is an engineer whether Claude or Codex runs it: same
skill, same standing brief, same slot rules, same report line. Only the program underneath
differs.

- Registry (machine-readable): `core/references/executors.json`
- Selection, budget, log, scoreboard, config: `core/scripts/fleetctl.py` (through `fleet pick|budget|log|stats|report|apply|seed|config|selftest`)
- User-level state: `{state_home}` = `PLANE_FLEET_HOME`, default `{state_home}/` (outcomes log, decisions, user override, budget override, back-off state, per-project config overrides)
- Runner for non-Claude executors: `core/scripts/fleet`
- What a non-Claude session must know: `core/references/non-claude-adapter.md`

## Roles and executors (4.0)

Owner decision 2026-12-04 (ATK-67): any fleet role runs on Claude or on a lane with the same
start file, card, gates and report. The PM picks per spawn. `roles` in the registry says, per
role, which executors can do the whole job, the sandbox and timeout, and how it reaches Plane.
`run-lane` refuses an executor the role does not list, and `pick` leaves it out.

| role | executors | sandbox | Plane | what it writes |
|---|---|---|---|---|
| planner (work pack, Reread, plan) | claude, codex, claude-ollama, antigravity, opencode | full | read, MCP | the pack or plan under `{state_home}`, `fleet pack check`, `fleet pack reread` |
| engineer | all five | full | read and write, MCP | code, commits, push, PR |
| tester (spec, verify) | all five | full | read and write, MCP | test commits, `fleet spec`, `fleet paths`, `fleet verdict` |
| reviewer | all five | read-only | read, MCP | nothing; the PM records its verdict (`fleet verdict --from-result`) and posts its comment |
| scanner (`scan` is the old name) | all five | read-only | read, MCP | nothing |
| board | claude, codex, claude-ollama | read-only files | read and write, MCP | Plane only |
| PM | claude | none | MCP | never a lane |

**How a lane reaches Plane.** Every executor has the plane MCP server: Codex through its own
config plus `mcp_approve`, claude-ollama through `mcp_servers` copied into the lane, Antigravity
through `fleet antigravity-setup`, opencode through its own config. No lane needs a Plane CLI
or the REST API. MCP calls run outside the file sandbox, so a read-only Codex lane could still
write Plane: the lane prompt says what the role may do (`plane`: read or write), and the role
card holds it.

**What a read-only lane cannot do, the PM does.** A Codex read-only lane cannot write
`{state_home}`, so a reviewer lane ends its report with the `fleet verdict` lines it would run
and its `REVIEW` comment text (`via_pm` in the registry). The PM runs
`fleet verdict --from-result <out>/result.json`, which records them once per head with the
lane's executor and model.

**Why the planner runs full.** The work pack and the Reread are files under `{state_home}`,
outside the repo. Codex read-only and restricted (workspace write) cannot write there, and the
restricted profile cannot commit either. The card forbids code edits.

**Why the board leaves out Antigravity and opencode.** The board writes Plane in a read-only
file sandbox. Antigravity's lane guard denies Plane writes in read-only lanes, and opencode's
`plan` agent was never tested for MCP writes.

## Task kinds

Every spawn is tagged with a role and a **task kind** before the pick. The PM derives the kind
from triage (paths, keywords, schema words) and the ticket text:

| kind | means |
|---|---|
| `api` | server endpoints, services, DTOs, guards; no schema change |
| `ui` | client components, templates, styling, client data access |
| `schema` | schema or migration change (never an experiment, never auto-promoted) |
| `money-concurrency` | money movement, balances, locks, ordering, timing (same) |
| `copy-i18n` | labels, translations, static text only |
| `tests-only` | adds or fixes tests, no product code |
| `infra-deps` | CI, build config, dependencies, tooling |
| `retest` | a tester re-checking a reworked PR |
| `rework` | a second engineer attempt after Rework (never an experiment) |

Add kinds under `task_kinds` in the registry when a new shape of work keeps showing up.

## Champion and challengers

`candidates` in the registry holds, per role and per kind (`*` = any kind without its own
list), a ranked list of `executor:model`. The first is the **champion**; the rest are
**challengers**. Shipped defaults are Claude only, so the fleet works with nothing else
installed:

| role / kind | champion | challengers |
|---|---|---|
| engineer / `*` | claude `sonnet` | claude `opus` |
| engineer / `schema`, `money-concurrency`, `rework` | claude `opus` | — |
| tester / `*` | claude `opus` | — |
| tester / `copy-i18n` | claude `sonnet` | claude `opus` |
| scan / `*` | claude `haiku` | — |
| ticket-writer / `*` | claude `sonnet` | — |

**No model versions, anywhere (5.0).** A config names an executor and a level: `top`, `strong`, `light` or `cheap`.
`fleet models` asks each CLI what it offers this account now, reads public prices, and turns the level into a
model at the moment it is needed (`core/scripts/fleetmodels.py`). A model that is retired, or that failed because
it is not there, is never picked. `--model strong` works on a lane too. A written model name still works while
the CLI offers it.

**Opting in to Codex or opencode** is a user-override edit, for example:

```json
{ "candidates": {
    "engineer": { "*": [ {"executor":"codex","level":"strong"}, {"executor":"claude","level":"strong"} ] },
    "scan":     { "*": [ {"executor":"opencode","level":"cheap"}, {"executor":"claude","level":"cheap"} ] } } }
```

**Opting in to Antigravity** (Google AI Pro plan, the `agy` CLI): run `fleet antigravity-setup`
once (see "Antigravity" below), then name it in a candidates list the same way, for example
`{"executor":"antigravity","level":"light","effort":"low"}` for `scan`.

**Effort is part of a candidate.** A candidate may carry `"effort"`, and then it is its own
entry everywhere: `codex:<model>@low` and `codex:<model>@high` are scored, explored and
promoted separately. `pick` returns the effort; pass it to the lane with `--effort`, or to a
Claude spawn as the `Agent` call's `effort`. A candidate without `"effort"` runs at the
executor's default and keeps the plain `executor:model` key, so older rows still count for it.

That default is the user's own for the Claude CLI: the effort they last picked in one of their
sessions. `executors.claude.level_effort` in the user override keeps the lanes apart from it, for
example `{"executors": {"claude": {"level_effort": {"strong": "medium"}}}}`. It is not part of the
candidate, `--effort` wins over it, and `result.json` names it as `defaultEffort`.

To compare efforts, list the same level twice with different efforts:

```json
"tests-only": [ {"executor":"codex","level":"strong","effort":"medium"},
                {"executor":"codex","level":"strong","effort":"low"} ]
```

**opencode serves three providers.** A bare model id uses the executor's `provider`
(`ollama-cloud`). Name the others as `provider/model`:

| provider | models | cost |
|---|---|---|
| `ollama-cloud` | what `opencode models ollama-cloud` lists | Ollama Cloud plan, shared with `claude-ollama` |
| `opencode` | discovered daily: `fleet free-models` | free, no key; free tiers may keep prompts |
| `zai-coding-plan` | what `opencode models zai-coding-plan` lists | Z.ai GLM coding plan (`opencode auth login`) |

**Free models are discovered, not listed.** New ones appear almost daily, some only for a short
trial before a release, and others go away (2 of the 6 listed on 2026-10-22 were gone three days
later). `fleet free-models refresh` asks opencode (`opencode models opencode --refresh
--verbose`) and keeps the models that cost nothing, call tools and have at least
`free_model_policy.min_context`. It records each one's first and last day seen in
`{state_home}/free-models.json`; `fleet free-models` prints the list. Then:

- `pick` adds every live free model as a challenger for the roles in `free_model_policy.roles`
  (owner decision 2026-10-25: `scan` only, since a free tier may keep the prompt). A new model
  has no runs, so the next experiment tries it, newest first.
- A free model that is no longer served drops out, even where a list names it.
- Every other role loses free models, whatever the registry or an override lists, and
  `run-lane` refuses one outside those roles or outside a read-only sandbox.
- With no refresh in `max_age_days`, nothing is added and `pick` says the list is stale; the
  registry's `free_models` is then only a fallback.

opencode takes effort as `--variant`; the runner passes `--effort` through. Variant names are
the provider's own. Ollama Cloud models are also reachable through Claude Code
(`claude-ollama`), which keeps Claude Code's permission profiles; opencode's write agent runs
with `--auto` and no OS sandbox. Run both routes as separate candidates and let the scoreboard
decide.

Escalation triggers still pin the engineer to claude `opus`: `schema`, `concurrency`,
`unknown_root_cause`, `rework_once`, `architecture`, `disprove_gate`.

**Experiments.** About 1 pick in 5 (`selection.explore_rate`) goes to a challenger, the one with
the fewest logged runs for that role and kind. The pick line says `EXPERIMENT`. Never an
experiment for: an urgent or trunk-red fix (`--urgent`), a kind with `allow_explore: false`, a
second attempt after Rework (`--attempt 1`), or an escalation. When the engineer is an
experiment, its tester stays proven (champion, or n ≥ 5 at ≥ 70%) and, where one exists, from
another model family than the engineer (`--pair-with codex:<model> --pair-experiment`).

## How the PM picks

```bash
L=core/scripts/fleet
$L pick --role engineer --kind api --ticket PROJ-134 --cwd <repo> --text   # default and why
$L pick --role engineer --kind api --triggers concurrency         # escalation
$L pick --role tester --kind ui --ticket PROJ-134                 # pairs against the engineer's executor
$L models                                                         # every selectable model
```

`pick` prints JSON (or a few lines with `--text`) with `decision` (`spawn` or `wait`),
`executor`, `model`, `default`, `source`, `sandbox`, `experiment`, `reason`, `why`, `history`,
`budget`, a ready `pick_line` and a `log_hint`. The default comes from, in order:

1. an **owner pin**: `pins.<role>.<kind>` or `pins.<role>.*` = `{executor, model, effort?, reason}`,
   in the user override or `.plane/config.json` `fleet.executors.pins`. Nothing beats it except
   no budget, which makes the pick wait.
2. an **escalation** trigger.
3. **history**, from `executor-outcomes.jsonl`, for this role and kind (the whole role when the
   kind has fewer than `min_samples` scored runs for the champion): first pass on the joint
   check or the first test, failed rounds per ticket (engineers), mean minutes and mean cost.
   A candidate becomes the default when it and the champion both have `min_samples` runs and it
   beats the champion by more than `selection.history_margin` (5 points); ties go to fewer
   rounds, then lower cost. Kinds with `auto_promote: false` never move. Roles whose own
   verdicts are not scored yet (tester, reviewer) are judged on the share of sessions that
   finished with a result.
4. the **configured champion**, when history is thin. The pick says so.

`history_outside_list` shows executors with enough history for the role that the candidates
list leaves out, for comparison only. `--ticket T` reads the ticket's failed rounds (a rework:
no experiment) and the executor that built it (the tester pairs against it).

The PM decides. It takes the default or overrides it with one line why, and logs the choice:
`$L log add ... --outcome spawn --picked <default> [--override "<why>"]`. A choice that differs
from `--picked` without `--override` is refused. The row keeps `pick_default`, `pick_followed`
and `override_reason`.

Layers, later wins:

1. the shared registry `executors.json`
2. the **user override** `{state_home}/executors.json` (promotions write here)
3. its `projects.<repo-name>` block (project champions write here)
4. the repo's `.plane/config.json` → `fleet.executors`

Objects merge key by key; lists and plain values replace. **No registry, or the executor is
missing on this machine** → a Claude subagent with the `core/pm/skills/spawn.md` §3 model defaults. A broken lane
never stops the fleet. Any listed model can also be forced by hand with `fleet <exe>
--model`; an unlisted one runs with a warning in `result.json`.

## Budget: one pacer for every executor

Same rules for each executor: **hard stop** at `hard_stop_pct` (95), and **pace**: no faster
than the window elapses plus `pace_allowance_pct` (20). Override per user in
`{state_home}/budget.json` (same shape as `budget` in the registry).

| executor | meter | window |
|---|---|---|
| claude | the file in `budget.executors.claude.status_file`: a statusline relay that writes the harness's `rate_limits.five_hour` block. None set = no meter | 5 h |
| codex | newest `~/.codex/sessions/YYYY/MM/DD/*.jsonl` `token_count` event `rate_limits` (`primary`/`secondary` `used_percent`, `window_minutes`, `resets_at`) | as reported (weekly on the current plan) |
| antigravity | `agy -p /usage --output-format json`, cached `cache_minutes` (5). Three pools, each judged on all its windows; a lane is judged on its own model's pool (`pools` maps a model prefix to bucket ids) | 5 h and weekly per pool |
| opencode, claude-ollama / Ollama Cloud | no usage API: a local lane counter per window, plus a back-off after any 429 or quota error. Both draw on one plan, so `state_as: opencode` makes them share the counter and the back-off | 5 h |

Each source answers `ok`, `hold` (pace or back-off) or `stop` (hard stop), with `resume_at`. An
unknown meter is `ok` (no judgement), as before. After a lane, `run-lane` scans its output for
429 / rate-limit / quota text and records a back-off (`backoff_minutes`, 30) for that executor.

Switch files in `{state_home}`: `pacer-off` (no gate) and `pace-off` (hard stop only), for all
executors, or `pacer-off-<executor>` / `pace-off-<executor>` for one. `legacy_switch_dir` on an
executor's budget block adds one more folder to look in.

Gates:
- **Claude spawns:** the `usage-pacer.py` PreToolUse hook on `Agent`, now calling the same
  `fleetctl` check.
- **Codex, opencode and claude-ollama lanes:** `fleet` checks before launching. Held → `result.json` status
  `deferred`, exit 75, `resumeAt`. The PM starts a background `sleep` until then and re-picks.
  It never hands back to the owner.
- **Spawn gates, every executor (4.0):** the ticket gates (Reread, rework cap, rework gates,
  spec first, plan first, size ceiling) are one function, `fleetgates.check_spawn(role, ticket,
  cwd)`. The Claude hook and `run-lane` both call it before a launch, so the refusal is the same
  word for word. A refused lane writes `result.json` status `refused` and exits 77. Ask it by
  hand with `fleet gates check --role R --ticket T`. The switch files (`pack-gate-off`,
  `reread-gate-off`, `rework-cap-off`, `rework-gates-off`, `rework-hard-off`, `spec-gate-off`,
  `size-gate-off`) work for both paths.
- **Routing (4.4.0):** `pick` only chooses executors whose budget is `ok`. When the first choice is
  held (quota, 429, backoff), every role moves to the next candidate with budget, then to its
  `fallback`. An owner pin moves too, unless the pin says `"strict": true`. A role waits only when
  the owner lists it in `selection.wait_roles`, or when no enabled executor has budget.
  `executors.<exe>.disabled: true` (or `selection.disabled_executors`) takes an executor out of
  every list and every fallback. A provider being out never stops work by itself.

One line for preflight and status updates: `fleet budget` →
`Claude 58% (5h) · Codex 9% (wk) · Ollama ok (2 lanes) · Claude Code/Ollama ok (2 lanes) · Antigravity gemini 1% · claude/gpt 6%`.
Antigravity shows the highest window per pool. `fleet budget check antigravity --model <m> --json`
judges one model's pool; `pick` does the same for each Antigravity candidate.

## Running a lane

Claude executor: the `Agent` tool, exactly as `core/pm/skills/spawn.md` §3 shows. Nothing changes.

Codex, opencode or claude-ollama: write the per-spawn brief to a file, then start the lane with **Bash
`run_in_background: true`** so you are told when it exits:

```bash
core/scripts/fleet codex --model strong \
  --role engineer --ticket PROJ-134 --cwd /path/to/repo \
  --brief /tmp/PROJ-134-engineer/brief.md --out /tmp/PROJ-134-engineer/lane
```

The runner builds the real prompt: the adapter note (not for claude-ollama, which is Claude Code), "read and follow <role SKILL.md>", the
standing-brief line (for engineer and tester), then your brief. It feeds it on stdin, enforces
the timeout (role default, or `--timeout <sec>`), and writes `<out>/result.json`:

| field | meaning |
|---|---|
| `status` | `completed` · `failed` · `timeout` · `aborted` · `unavailable` |
| `exitCode` | 0 completed, 124 timeout, 127 binary missing, 130 aborted, else the executor's |
| `lastMessage` | the session's final message, which is its report line |
| `touchedFiles` | `git status --porcelain` in `--cwd` |
| `worktreesAdded`, `branchesAdded` | new worktrees and branches whose name has the ticket id |
| `durationMs`, `usage`, `threadId`/`sessionId`, `executorVersion`, `logPath`, `stderrPath` | for the run log and debugging |

`--dry-run` prints the command, the role's card, its Plane access, whether the brief is a start
file, and the spawn gate's answer, and writes the prompt without running anything. The runner
never commits and never prints secrets. Credentials an executor's own config references as env vars (`env_names`, e.g. `OLLAMA_API_KEY`)
come from the environment, or from the `env_file` your user override names, and go into the
child's environment only.

### Sandbox

| `--sandbox` | Codex | opencode | claude-ollama | antigravity |
|---|---|---|---|---|
| `full` | profile `fleet-engineer-full` + `--dangerously-bypass-approvals-and-sandbox` | `build` agent + `--auto` | `--dangerously-skip-permissions` | `--dangerously-skip-permissions` + the lane guard |
| `restricted` | profile `fleet-engineer` (workspace write, network on, caches, pnpm store, /tmp) | — | — | — |
| `read-only` | `-s read-only` | `plan` agent, no `--auto` | allow Read, Grep, Glob, Bash, `mcp__plane__*`; deny Edit, Write, NotebookEdit | `--dangerously-skip-permissions` + the lane guard's read-only policy |

**Why engineers and testers run `full` on Codex.** Tested 2026-10-09 on codex-cli 0.161.0. The
restricted profile passed network, `gh api user`, `git ls-remote` (keychain), a local Postgres,
the npm registry, `pnpm install --frozen-lockfile` and an nx typecheck. It failed every git
write: `Unable to create .../.git/worktrees/<wt>/HEAD.lock: Operation not permitted`. Codex
keeps every `.git` path read-only in workspace-write, even when the profile grants it `write`.
There is no documented way to lift that. Engineers and testers must commit, so they get full
access. The restricted profile stays for a future role that edits but never commits.

Profiles live in `~/.codex/fleet-engineer.config.toml` and `~/.codex/fleet-engineer-full.config.toml`.
Codex 0.161 loads `-p <name>` from `$CODEX_HOME/<name>.config.toml`. A `[profiles.<name>]`
table in config.toml is not how this version does it.

opencode has no OS sandbox. `plan` is a permission policy: it refuses edits but still ran a
read-only `ls` in the smoke test. Only give opencode read-only roles until that changes.

### Lane-specific settings the runner applies

- Codex: MCP calls need approval and `exec` runs with approval `never`, so every plane call
  failed until the runner passed `mcp_servers.plane.default_tools_approval_mode="approve"`.
  `mcp_overrides` can point the lane's `plane` server at the same server build Claude uses, so
  both see the same tools (only non-secret fields such as `command`; argv is visible in `ps`).
  `disable_mcp` switches off MCP servers a lane never needs. `disable_plugins` does the same
  for Codex plugins (`"browser@openai-bundled"` and so on), which bring tools of their own:
  the computer-use and browser plugins give a lane `cua_repl`, which drives the owner's real
  Chrome and desktop. Turning off the MCP server of the same name does not remove it.
- opencode: a headless run auto-rejects reads outside the working dir, and one rejection ends
  the run. The runner allows the fleet folder (`{fleet_root}/**`, and nothing else outside)
  through `OPENCODE_CONFIG_CONTENT`.
- claude-ollama: runs `claude -p` with the child's env pointed at the provider
  (`ANTHROPIC_BASE_URL` = `base_url`, `ANTHROPIC_AUTH_TOKEN` = the `auth_env` key,
  `ANTHROPIC_API_KEY` removed). Every model alias (opus, sonnet, haiku, the small fast model,
  subagents) is set to the lane's model, so no call falls through to Anthropic and the Claude
  quota is untouched. MCP is `--strict-mcp-config` with only `mcp_servers` (plane), copied from
  `~/.claude.json` into a 0600 `mcp.json` in the out dir and deleted when the lane ends.
  `--add-dir` gives it the fleet folder. Read-only is a tool list, not plan mode: tested
  2026-10-16, plan mode blocks MCP calls even with an allow rule. `--effort` passes through.
  Smoke tested 2026-10-16 on two open models: Bash, Plane reads, a denied Write in
  read-only, and an edit + test run + commit in full mode. No commit trailer is added.
- antigravity: see "Antigravity" below.
- All: `NX_DAEMON=false` in the child environment.

### Ending processes by name

A lane once ran `pkill -f <pattern> -n` and ended programs of other sessions. So a lane has its own `pkill` and
`killall` (`core/lane-bin`, rules in `core/scripts/fleetkill.py`), first in its PATH:

- They find programs the way the real ones do and end only those the lane started. That includes a server that
  runs on after its shell ended: it is known by the lane's number in its environment. macOS hides the environment
  of its own programs (`sleep`, `sh`), so one of those that lost its parent is left alone.
- The agent, its MCP servers and the lane's runner are never ended. What matched and was left alone is counted in
  the message, with a few of the numbers.
- An option after the pattern is refused: on macOS it counts as one more pattern.
- Outside a lane they hand over to the next `pkill` in PATH.

| CLI | How it gets them | Text of the command checked |
|---|---|---|
| Claude | `CLAUDE_ENV_FILE` puts the folder first again after Claude Code restores its own PATH | yes, by a hook in `--settings` |
| Codex | `allow_login_shell=false`, a login shell would put other folders in front | no |
| Antigravity | its shell keeps the lane's PATH | yes, in the lane guard |
| OpenCode | the PATH only, not measured | no |

The text check refuses `/usr/bin/pkill`, killing the hits of a search by name (`kill $(pgrep node)`,
`ps ... | xargs kill`) and `kill -9 -1`. Killing by number or by port stays free. All of this stops mistakes. It does
not stop a script that calls kill itself. Not on Windows. Switch: `fleet.lane_kill_guard`.

### Antigravity

Measured 2026-10-26 on agy 1.3.1, Google AI Pro plan.

**Setup, once per machine:** `fleet antigravity-setup`. agy has no per-run flag for MCP servers
or tools, so setup puts two things in agy's global config:

1. Each server in `mcp_servers` (plane) goes into `~/.gemini/config/mcp_config.json` as
   `fleet mcp-exec <name>`. That launcher reads the real entry (command, args, env) from
   `~/.claude.json` when agy starts it, so the Plane key stays in one file.
2. The lane guard plugin, `core/references/antigravity-plugin/`, is linked as
   `~/.gemini/config/plugins/plane-fleet-lanes`. A link, so it follows this folder.

Run setup again if the fleet folder moves. A lane refuses to start (`unavailable`, naming the
setup command) when a server is missing, or when the guard is not linked or is disabled in agy.

**The lane guard is the gate.** agy has no per-run tool list, and its permission system does not
fit headless lanes. Measured:

| what | result |
|---|---|
| agy's own denial (default mode, no allow rule) | ends the run with no report, even when the brief says carry on |
| a `PreToolUse` hook that answers `deny` | the model gets the reason as a tool error and carries on to its report |
| a hook that answers `allow` or `ask`, with or without `permissionOverrides` | never got past agy's check in headless mode |
| a hook that prints nothing / prints `{}` | neutral / **deny** |
| a custom agent with a `tools:` list | did not shrink the tool list |

So every lane, read-only included, runs with `--dangerously-skip-permissions`, and the guard
(`lane-guard.mjs`, a `PreToolUse` hook) denies what the lane may not do. It reads the policy file
run-lane writes per lane (`FLEET_LANE_POLICY`, from `lane_guard` in the registry). Without that
variable it prints nothing, so the owner's own agy sessions are untouched. If `node` fails, the
hook denies (fails closed).

| lane | the guard denies |
|---|---|
| every lane | browser tools, subagents, scheduling and messaging tools (`deny_tools`); MCP servers other than `mcp_servers`; shell commands that open the owner's browser or desktop or a tunnel (`full_deny_commands`: `open`, `osascript`, `cloudflared`, ...) |
| read-only | any tool outside `read_tools`; shell commands not on `read_only_commands`, or with a pipe, redirect, `&&`, `$(...)`, or a flag that writes or runs something (`--pre`, `--output`, `--web`, ...); Plane actions that are not reads (`mcp_read_actions`) |

The deny list for full lanes is a guard rail, not a sandbox: `sh -c` gets around it, as with
Codex in full mode. `result.json` gets `guardSeen` (the hook ran) and `guardDenied` (each
denial and why). Tested live: a read-only lane told to write, pipe, open a browser and comment on
Plane got four denials, no file, and still ended on a correct report. A full Argon lane made a
branch, a passing test and a commit, and its `open https://example.com` was denied.

**How a lane runs:** `agy --input-format stream-json --output-format stream-json --model <m>
[--effort <e>] --disable-slash-commands --add-dir <fleet root> --dangerously-skip-permissions`.
The prompt goes on stdin as one `{"event":"user","message":{"content":...}}` line; `-p` does not
read stdin. The base model id plus `--effort` works (`--model <id> --effort high`); `agy
models` lists the same models per effort. `result.json` gets `sessionId` (the agy conversation
id) and usage with cache reads folded into input.

**Quota, measured on small smoke lanes (about 30 s each):**

| model | pool | one lane cost |
|---|---|---|
| a light Gemini (low), read-only scan | Gemini | at most 0.35% of 5h, 0.1% of weekly |
| a model with its own weekly limit (low), read-only scan | its own | 0.6% of weekly |
| the same (low), edit + test + commit | its own | 0.6% of weekly |
| a Claude model (low), edit + test + commit | Claude and GPT | 6% of 5h, 3% of weekly |

The Claude pool drains fast: about 30 tiny lanes a week, and real engineer lanes are many times
larger. Flash and Argon are where the Pro plan has room. The pacer stops each pool on its own,
so a Claude candidate on Antigravity just stops being picked when its pool runs low. These are
first readings, not a scoreboard; let `stats` decide.

## Outcomes log, scoreboard, promotion

**One log for all projects:** `{state_home}/executor-outcomes.jsonl`, append-only, every row
tagged `project` (the repo name). Older per-project run logs can be folded in with
`log.legacy_glob` in the user override and `fleet seed` (idempotent). They stay read live,
so rows still written there are not lost.

```bash
# a Claude spawn: duration and agent id from the Agent result, as --set (or bare k=v words)
$L log add --ticket PROJ-134 --role engineer --kind api --executor claude --model sonnet \
   --outcome pr_opened --reason "champion" --set duration_ms=1234000 agent_id=a1b2c3 rework_count=0
# a tester's fail names why: missed | ticket | spec_changed | environment
$L log add --ticket PROJ-134 --role tester --executor claude --model opus --outcome verify_fail --cause missed
# a lane: ticket, role, executor, model, duration and tokens come from its result.json
$L log add --from-result /tmp/PROJ-134-engineer/lane/result.json --kind api --outcome pr_opened --reason "PR 212"
$L log add ... --experiment                                   # an experiment pick
$L log add ... --effort high                                  # a Claude spawn given an effort (lanes: from result.json)
# the PM, when a ticket reaches Done (a marker row, not a session)
$L log add --ticket PROJ-134 --role pm --executor claude --model opus --outcome done --set client_visible=true
$L log backfill --ticket PROJ-134 --role engineer --set verify_first_pass=true ci_first_pass=true
$L log backfill --ticket PROJ-134 --role tester --set reverted=false bug_filed='"PROJ-171"'
$L selftest                                                   # log add round trip in a temp log
```

`--set` values are typed: `duration_ms`, `tokens`, `input_tokens`, `output_tokens`,
`cached_input_tokens` (and `reasoning_output_tokens`, `rework_count`) are stored as numbers
(`1,234` is fine), `true`/`false` as booleans, anything else as a string. Numbers typed on the
line win over `--from-result`. Before 2026-10-15 `log add` dropped `--set` values and refused
bare `k=v` words after an option, so older spawn rows have no tokens or duration.

Row fields: `ts, project, ticket, role, task_kind, executor, model, experiment, reason,
duration_ms, agent_id`, and `tokens` on older Claude rows (the size of the agent's last call,
not its spend; measured 2026-10-25 at a median 44 to 56 times less than the session processed),
or for a lane `input_tokens,
cached_input_tokens, output_tokens, reasoning_output_tokens`, `tokens` = input + output,
`result_path` and `lane_status` when it did not complete. Then `claude_meter_delta_pct` when
known, `outcome` (`pr_opened`, `blocked`, `verify_pass`, `verify_fail`, `done`, `lane_failed`,
`deferred`), `fail_cause` on a `verify_fail` (required), `verify_first_pass, rework_count,
ci_first_pass`, and later `reverted`,
`bug_filed`. `log add` needs `--executor` on every row, the PM's own Done rows included (use the PM's executor and model). A Done row (`--role pm --outcome done`) carries `client_visible`: `true` when the
client can see the change (UI, copy, a report they read), `false` for tests, infra, refactors
and internal tooling. Back-fills are separate rows and apply to the latest matching spawn. A
row with `"usage_only": true` and `for_ts` adds tokens/duration to the spawn row with that ts
(used to back-fill a run logged without numbers); without a match it counts as its own session.

**Report:** `$L report --project <repo> --since <iso> [--until <iso>]` prints, for that window:
tickets Done (`outcome=done` rows) and approved (`verify_pass`), sessions by
role/executor/model with tokens and hours, tokens per Done and per approved ticket (Claude
total; Codex output and input apart, input being ~99% cache reads), first-pass approval (the
first tester verdict per ticket), rework rounds per ticket (tester `verify_fail` count, top 5)
and the share of Done tickets with `client_visible=true`. `$L report -h` defines each line.

**Real cost:** `$L cost [--since <iso>] [--until <iso>]` reads what was actually spent, from the
sessions themselves:

- every Claude call in the repo's Claude Code session files, the PM's own and each agent's,
  deduplicated by message id and priced with the registry's `prices` block (API list prices, to
  compare options; plans bill differently; a model without a price shows tokens only)
- each lane's usage from its log row, priced with the same `prices` block and counted in Spend.
  The Codex models carry OpenAI's standard short-context price (prompts up to 272K tokens). A lane
  row does not say which calls went past 272K, and Codex does not report cache writes, so a lane's
  figure is a floor. A lane row with no token counts is listed as "cost unknown" and is never
  priced as zero. A model with a `valid_until` date that has passed is named in the report, so
  the price gets updated
- merge times from GitHub (`gh`)
- per merged ticket: agent cost and agent + PM share, first spawn → merge, hours agents worked;
  cost by role, and by role and executor (`engineer/claude`, `tester/codex`); cost and cycle
  time by rework rounds; test failures by `fail_cause`
- where the money goes: cache reads, cache writes and output; whole-context cache rewrites after
  a wait of 5 minutes or more (the default cache lifetime); each agent type's first-call context;
  the PM's calls per merged ticket, average context per call and cost by activity

`$L cost --ticket PROJ-134` prints that ticket's sessions in order with cost, calls and outcome.
`--json` gives the same as data. An agent belongs to the tickets in its spawn `description`
(`<role> <TICKET>`, `core/pm/skills/spawn.md` §3), else to those in the first lines of its brief. Repo sessions
are found by folder name under `$CLAUDE_CONFIG_DIR/projects` (default `~/.claude/projects`),
worktrees included. A repo that moved keeps its old sessions under the old folder name: list
it in `.plane/config.json` `fleet.cost.claude_project_dirs`.

Claude Code deletes session files after `cleanupPeriodDays` (30 by default). `cost` keeps a
summary of every session it has read in `{state_home}/cost-cache` and keeps counting a session
after its file is gone, so run it at least every few weeks, or raise `cleanupPeriodDays`.

`$L cost --backfill [--dry-run]` adds the real usage to each Claude spawn row that has none,
matched by `agent_id`, else by the agent of the same ticket and role that ended within 30
minutes before the row. The scoreboard then compares Claude and lanes on the same tokens.

**What a row is scored on.** Engineer: `verify_first_pass`, else its joint check (`joint_pass`,
written by `fleet check merge` onto the engineer's row, once per head), else the first tester
verdict after it on the same ticket. Old rows put the engineer's flag on the tester row. Tester: the
verdict held (not `reverted`, no `bug_filed`), only once those are back-filled. Until then
testers show `—`.

**Scoreboard:** `$L stats [--role R] [--kind K] [--project P]` gives, per (role, kind,
executor:model), n, first-pass rate ("not enough data" under 5), rework rate, mean minutes and
mean cost. Cost is in relative units (`cost_weights`, per million tokens of uncached input,
cache writes and output) and is only for comparing candidates. Until `cost --backfill` gives a
Claude row real usage, its cost comes from `tokens`, the last call's size, and reads far too low.
Scoring is global; `--project` filters.

**Fleet status:** `$L status [--json]` is the PM's view in one call: the budget line, each slot
and the worktree holding its ports, lanes running and ended in the last 6 hours (a running lane
whose process is gone is flagged), open PRs with their required checks (`ci.required_jobs`),
labels and mergeability, the last trunk CI runs, and worktrees with no open PR. The board
itself stays a Plane MCP read.

**Promotion and demotion:** `$L apply` (`--dry-run` to preview). The PM runs it itself at
preflight and again after each merge group lands, and applies what it finds. Nobody has to ask.
- an engineer run is scored by the first tester verdict after it, and only a fail with cause
  `missed` counts against its model. A fail put on the ticket, the spec, the environment or a
  PM ruling is not scored either way. Rows from before causes were required still count
- a challenger with n ≥ 5, first-pass ≥ the champion's and lower mean cost becomes champion
- a champion below 70% over its last 20 scored runs (`selection.demote_window`) swaps with the
  next candidate. A short window swung on a handful of tickets
- a project gets its own champion only when its own runs (≥ 5 for both) disagree with the
  global order; that goes under `projects.<repo>` in the user override
- kinds with `auto_promote: false` (`schema`, `money-concurrency`) are never changed, only
  written as `PROPOSED` for the owner

Each change is a line in `{state_home}/executor-decisions.md` (date, role/kind, old →
new, the numbers), and the new order goes into the user override. The owner vetoes by editing
either file. The PM says every line in its report.

## Limits

- **Meters differ in quality.** Claude's is live. Codex's is only as fresh as the last Codex
  session that logged it. Ollama has no meter at all, only a lane count and back-off after a 429.
  A lane can still hit a quota mid-ticket; `run-lane` records the back-off and marks it
  `rateLimited`, and the PM treats it as a lane failure.
- **Antigravity's own plugins still load in every lane** (browser, chrome-devtools, firebase and
  others on this machine), and so does the global MCP config: there is no per-run switch. The lane
  guard denies their tools. Setting up also gives the owner's own agy sessions the Plane server.
- **No Agent or Skill tools in a Codex or opencode lane.** It reads skill files and follows
  them itself, and cannot spawn helpers. A claude-ollama lane has both, and its subagents run on
  the lane's model.
- **Claude Code hooks do not run in a Codex, opencode or Antigravity lane.** The Plane-API blocker and the
  usage pacer are Claude hooks. The adapter repeats their rules, but nothing enforces them there.
  The spawn gates are the exception: `run-lane` runs them before the lane starts.
  A claude-ollama lane runs them all, which also means the usage pacer can hold its `Agent`
  calls on the Claude meter even though those subagents run on Ollama. Git hooks (husky) run
  everywhere.
- **claude-ollama is not proven.** No candidates list names it by default. It gets real work
  only as a challenger in a user override, and earns champion through the scoreboard like any
  other executor.
- **Cost of context.** A Codex smoke lane used ~650k input tokens, mostly cached, for a 1-minute
  task. Expect real engineer lanes to be large.
- **A lane holds a slot** like any session, and tears it down like any session.

## Adding a role

1. Write its card (or decide its role file is short enough to be one, like the scanner's).
2. Add it under `roles` in `executors.json`: skill and card paths, `start_role`, whether it gets
   the standing brief, what it writes, `plane` (read or write), its default sandbox and timeout,
   and the `executors` that can do the whole job (and `via_pm` for what a read-only lane hands back).
3. Add a `role_defaults` row (executor, model, fallback) and, if needed, an `escalation` entry.
4. Say in the PM role when the PM spawns it.

## Adding an executor

1. Install it and add it under `executors` in `executors.json`: `kind`, binary, models, how
   it maps `full` / `read-only` / `restricted`.
2. Teach `run-lane.mjs` its argv, how to pass the prompt (stdin is best), and how to get the
   final message out of its output. Keep the `result.json` shape.
3. Check `non-claude-adapter.md` still holds for it (MCP access to plane, file reads outside
   the working dir, hooks).
4. Smoke it read-only first, then on a throwaway worktree, before giving it a role default.
