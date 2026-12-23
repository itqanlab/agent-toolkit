# plane-fleet

Run a [Plane](https://plane.so) board with teams of agent roles, one section per kind of work.
In engineering, a PM picks tickets oldest
first and fires engineers in parallel, each in its own git worktree and environment slot. The
moment a PR opens, a tester checks it blind in the browser against the ticket, then reviews the
code and adds tests. The PM merges approved PRs in groups, confirms CI and the deploy, moves
tickets to Done and tells the client. Nobody waits for anybody.

Since 5.0 the default is **one owner per ticket**: one agent plans, builds, tests and reviews a ticket, two
others check it on other models, and a script carries it between the steps (`fleet flow`, `fleet land`). The
separate engineer and tester roles below stay for work started by hand and for tickets from 4.x.

## Sections and roles

| Section | Role | File | Ends at |
| --- | --- | --- | --- |
| core | PM | `core/pm/role.md` | merged, deployed, CI/CD green, `Done`, client told |
| core | planner | `core/planner/role.md` | a plan of right-sized tickets; writes ticket bodies with `skills/write-ticket.md` |
| core | board specialist | `core/board/role.md` | the plan filed, merged or reshaped on Plane |
| core | scanner | `core/scanner/role.md` | a read-only answer with the commands behind each number |
| core | solo | `core/solo/role.md` | the whole loop in one session, ticket by ticket |
| engineering | engineer | `engineering/engineer/role.md` | draft PR open, browser-reviewed, ticket `In Review` |
| engineering | tester | `engineering/tester/role.md` | `Approved` (label `qa-approved`) or `Rework` |
| social | planned | `social/README.md` | its roles are built and tested before they run |

Every role folder has the same parts: `role.md` (who it is, its limits, its report, and an index
of its skills) and `skills/`, one file per thing it does, read only when that step comes. The
entry point is `SKILL.md`, which routes a request to the right role. Each role finds the shared
files by resolving the fleet folder physically, so a symlinked install works.

## Requirements

- **A Plane MCP server named `plane`** with the resource tools `workitem`, `workitem_comment`,
  `workitem_relation`, `workitem_attachment`, `state` and `label`, each taking an `action`. The
  plugin declares one in `.mcp.json`: the
  [itqanlab/plane-mcp-server](https://github.com/itqanlab/plane-mcp-server) fork, run from source
  with `uvx`, pinned to a commit until the fork has a release tag. It reads three environment
  variables:
  - `PLANE_API_KEY`: Workspace Settings → API tokens
  - `PLANE_WORKSPACE_SLUG`
  - `PLANE_BASE_URL`: only for a self-hosted Plane (default `https://api.plane.so`)
- `git`, the GitHub CLI `gh` (signed in), `python3`, and `node` 18 or newer.
- An agent that can start sub-sessions for the PM role. Without one, use the solo role, or run
  one engineer or tester role by hand.
- `uv` for the MCP server (`uvx`).

## Setup

1. Install the plugin, or link `skills/plane-fleet` into your agent's skills folder. A plugin install
   finds the agent cards in `agents/<section>/` by itself, named `plane-fleet:<section>:<agent>`. On a
   linked install, link each card file (`agents/core/*.md`, `agents/engineering/*.md`) straight
   into your agents folder, without the section folder: user agents are named by their file, so
   the PM spawns `fleet-engineer`, `fleet-tester`, `fleet-reviewer`, `fleet-planner`, `fleet-board` and
   `fleet-scanner`. New agent types show up in the next session.
2. Set the three Plane variables in the environment your agent starts from.
3. In each repo, let the PM or solo role write `.plane/config.json` on first run, or write it
   from `core/references/config-schema.md`. Keep private values (client contact, server names,
   timezone) in `~/.config/plane-fleet/projects/<repo-name>.json` instead of the repo.
4. Optional: give engineers and testers environment slots (`fleet.slots` and
   `fleet.slot_recipe`) so they can run the app and check their work in a browser.

## Executors, budget and the outcomes log

Every role runs as a sub-session by default. A role can also run on another coding CLI as a
background lane:

```bash
core/scripts/fleet pick --role engineer --kind api --cwd <repo>
core/scripts/fleet codex --model <model> --role engineer --ticket PROJ-12 \
  --cwd <repo> --brief brief.md --out /tmp/PROJ-12-engineer
core/scripts/fleet budget          # one line: Claude 46% (5h) · Codex 20% (wk) · Ollama ok
core/scripts/fleet stats           # first-pass rate per role, task kind and executor
core/scripts/fleet apply           # promote or demote executors, logged for veto
```

`core/references/executors.md` has the whole design. In short:

- **Registry.** `core/references/executors.json` lists executors, models, roles, task kinds and
  ranked candidates (champion first). It ships Claude-only. Opt in to other CLIs in
  `~/.config/plane-fleet/executors.json`.
- **Selection.** Mostly the champion, about one pick in five a challenger, never an experiment
  for schema, money, concurrency, urgent work or a second attempt.
- **Budget.** One pacer for every executor: a hard stop and a pace rule on each meter. The
  Claude meter is a statusline relay file you point it at. Codex reads its own session logs.
  Services with no usage API get a lane counter and back-off on 429.
- **Outcomes.** One log for all projects at `~/.config/plane-fleet/executor-outcomes.jsonl`,
  tagged by project, back-filled as tickets move.

User-level state lives in `~/.config/plane-fleet/`, or wherever `PLANE_FLEET_HOME` points.

### Other coding CLIs

| CLI | Needs |
| --- | --- |
| Codex | the `codex` CLI, signed in, and the two profiles from `core/references/codex-profiles/` copied into `$CODEX_HOME` |
| opencode | the `opencode` CLI and a provider in its config, for example an OpenAI-compatible `ollama-cloud` provider with `baseURL` `https://ollama.com/v1` and `apiKey` `{env:OLLAMA_API_KEY}` |
| Antigravity | the `agy` CLI signed in to a Google AI plan, then `fleet antigravity-setup` once (registers Plane with agy and links the lane guard plugin) |

Engineer and tester lanes on Codex run with full access, because Codex's sandbox keeps every
`.git` path read-only and a lane must commit. opencode has no OS sandbox; give it read-only
roles. Antigravity's Claude models draw on a small pool of the Google plan; Gemini Flash and
Argon have far more room (numbers in `core/references/executors.md`).

## The usage pacer hook

`hooks/usage-pacer.py` runs before every sub-session spawn, through the plugin's
`hooks/hooks.json`. It holds new fleet sessions when the Claude window is ahead of pace or past
the hard stop. Without a meter configured it judges nothing. Turn it off with
`touch ~/.config/plane-fleet/pacer-off`, or keep only the hard stop with `pace-off`.

## The cache keeper hook

`hooks/cache-keeper.py` runs before every `Bash` and `Monitor` call and acts only inside the
fleet agents (`fleet-engineer`, `fleet-tester`, `fleet-reviewer`, `fleet-planner`, `fleet-board`, `fleet-scanner`). An agent's
prompt cache lives 5 minutes, and a call that waits longer makes the next call write the whole
context again. So it refuses a foreground Bash timeout over 270000 ms and a Monitor deadline
over 270000 ms, and tells the agent to run the job in the background and check it every 4
minutes. Refusals are logged to `~/.config/plane-fleet/cache-keeper.jsonl`. Turn it off with
`touch ~/.config/plane-fleet/cache-keeper-off`.

## Running the PM: compact at 300k

Start the PM with `claude --autocompact 300k`, then `/plane-fleet run`. Its context grows with every call, and the
default window on a 1M model only compacts near 967k, so late calls cost about twice early
ones. `hooks/pm-recompact.py` (a `SessionStart` hook on `compact`) then adds the live
`fleet status` and the PM's hard rules to the compacted context. It acts only in a session
whose transcript shows the PM role.

On a linked install (agents linked into your agents folder instead of a plugin install), the
plugin's `hooks/hooks.json` does not run. Register the hooks in your user settings the same
way: a `PreToolUse` entry with matcher `Agent` for `usage-pacer.py`, one with matcher
`Bash|Monitor` for `cache-keeper.py`, and a `SessionStart` entry with matcher `compact` for
`pm-recompact.py`.

## Example

> fleet run

The PM reads `.plane/config.json`, checks the board, claims the three oldest workable tickets,
gives each engineer a slot, and spawns a tester the moment a PR opens. It merges approved PRs
in a group, waits for trunk CI and the deploy, moves the tickets to `Done`, and keeps going
until the queue is empty or a real blocker stops it.

## Changelog

See `CHANGELOG.md`.
