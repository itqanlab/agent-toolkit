---
name: plane-fleet
description: "Run work from a Plane board with teams of agent roles, one section per kind of work. Triggers: 'plane fleet', 'fleet run', 'run the board', 'work the tickets', 'work PROJ-12', 'test PR 212', 'plan this', 'write a ticket for this', 'ship the queue on my own'. Engineering: a PM claims tickets oldest first, engineers each take one ticket into their own git worktree and environment slot and open a PR, testers check every PR blind in the browser and add tests, and the PM merges approved PRs in groups, confirms CI and deploy, and moves tickets to Done. Core: a planner turns requests into right-sized tickets, a board specialist files and reshapes them, a scanner does read-only counting. Roles can run on other coding CLIs too, picked per spawn by task kind and remaining budget, with real cost and time measured per ticket. Needs a Plane MCP server and the GitHub CLI."
license: MIT
compatibility: "Needs git, the GitHub CLI (gh) signed in, python3 and node 18 or newer, and a Plane MCP server named plane (see README.md). Optional: other coding CLIs for non-default executors. Network access to Plane and GitHub."
metadata:
  author: itqanlab
  version: 5.1.0
  category: devops
  short: "Run a Plane board with sections of agent roles"
  starter: "fleet run: work the board until the queue is empty"
---

# plane-fleet

Teams of agent roles that work a Plane board, one section per kind of work.

**One owner per ticket (5.0, the default).** `fleet flow start <T>` gives a ticket to one agent that
plans, builds, tests and reviews it. A second model attacks a risky plan first. A tester and a
reviewer on other models check the pushed commit. A script carries the ticket between the steps and
moves to another model when one is out of budget. The PM orders the queue, rules on questions, and
merges each passed ticket with `fleet land <T>`.

**The role chain (4.x)** stays for tickets that started in it (`core/pm/chain.md`). With the 4.0 gates on (`fleet.plan_first.gates`, `fleet.joint_check.gates`), one ticket runs:
planner work pack → spec tester → engineer (pushes a branch, no PR) → joint check (tester and
reviewer separately, one merged report) → draft PR → group. Two failed joint checks send the
ticket to Reread: the planner rereads the area as a class, then one round against the full list.

Any role (planner, engineer, tester, reviewer, scanner, board) can run on Claude or on another
coding CLI with the same start file, gates and report. The PM picks per spawn: `fleet pick`
gives a default from owner pins and history, the PM takes it or overrides it with a reason,
then `fleet start`, `fleet gates check` and the spawn (`core/pm/skills/spawn.md` §3).

All paths below are relative to this folder, the one that holds this file.

## Sections

| Section | What it does | Folder |
| --- | --- | --- |
| core | runs the fleet: the PM, the planner, the board specialist, the scanner, solo mode, the `fleet` command, the shared references | `core/` |
| engineering | ships code: an engineer per ticket, a tester per PR, the merge queue | `engineering/` |
| social | posters, carousels and reels (planned: its roles are built and tested before they run) | `social/` |

Each section's `README.md` says what it holds. Each role is a folder with the same parts:
`role.md` (who it is, its limits, its report, and an index of its skills) and `skills/` (one file
per thing it does, read only when that step comes).

## Pick the role, then read its file

| The user asks | Role | File |
| --- | --- | --- |
| fleet run, run the board, work the tickets, keep the fleet going | PM | `core/pm/role.md` |
| plan this, break this down, size or regroup tickets | planner | `core/planner/role.md` |
| write a ticket for this, turn notes into tickets | planner, writing | `core/planner/skills/write-ticket.md` |
| file this plan, merge these tickets, board report | board specialist | `core/board/role.md` |
| count, triage, read these logs | scanner | `core/scanner/role.md` |
| work one ticket to a PR | engineer | `engineering/engineer/role.md` |
| test one open PR | tester | `engineering/tester/role.md` |
| ship the queue alone, one ticket at a time, no team | solo | `core/solo/role.md` |

Read the role file and follow it exactly. It names its skill files and when to read each.

## Agents

The plugin's `agents/` folder holds one short card per role, grouped by section, each carrying
only the tools its role uses: `core/` holds `fleet-planner`, `fleet-board` and `fleet-scanner`;
`engineering/` holds `fleet-engineer`, `fleet-tester`, `fleet-reviewer` and `fleet-frontend`; `core/` also holds `fleet-research`. A card points its agent at the role
file. The PM spawns them as sub-sessions, one per ticket or PR. With no sub-sessions, run solo
mode, or one engineer or tester role by hand. Install notes are in `README.md`.

## Shared references

In the `core` section's references folder:

- `config-schema.md` — the project config and the private per-user override
- `plane-api.md` — the Plane MCP calls and what a board read costs
- `usage-budget.md` — spending a usage window on purpose and stopping safely
- `executors.md` and `executors.json` — which program runs which role, and prices
- `non-claude-adapter.md` — what a role running on another coding CLI must know

In the `engineering` section's references folder:

- `standing-brief.md` — the boundaries every engineer and tester keeps
- `ticket-rules.md` — when to file a ticket, and how big one may be
- `brief-checklist.md`: defect classes that caused repeat rework; the planner turns the ones that apply into work pack classes
- `verdict-tags.md`: tagged findings, the joint check and the Reread
- `demo-acceptance.md`: a UI ticket built from an approved demo is accepted against that demo

The work pack template is `core/planner/work-pack.md`; `fleet pack init <TICKET>` copies it.
- `notify.md` — telling the client, with a screenshot

## The fleet command

`scripts/fleet` runs lanes on other coding CLIs and holds the shared tools:

```bash
scripts/fleet config --cwd <repo>          # the project config, merged
scripts/fleet status                       # machine gate, budget, slots, lanes, held work, open PRs, trunk CI
scripts/fleet flow start PROJ-12 PROJ-14    # one owner per ticket: queue them, the script carries each to passed
scripts/fleet flow wait                    # block until a ticket needs the PM or has passed; costs nothing meanwhile
scripts/fleet flow decide PROJ-12 --text "..."   # the PM's ruling; the ticket goes on
scripts/fleet flow stats                   # sessions, hours and rounds per landed ticket
scripts/fleet land PROJ-12                 # merge one passed ticket into the trunk; never into production
scripts/fleet models                       # what each CLI offers this account now, and which model each level means today
scripts/fleet pm                           # start the PM small, with Plane only (--resume <id> to continue one)
scripts/fleet pm serve                     # nobody there: a script waits, a fresh PM answers each event
scripts/fleet spec check PROJ-12            # tests first: may a tester start on this ticket's build? exit 3 = no
scripts/fleet pack lines PROJ-12            # one 'Ticket lines' row per sentence of the saved ticket.md
scripts/fleet pack check PROJ-12            # the planner's work pack has every required section; exit 3 = no
scripts/fleet prereview run PROJ-12 --cwd <worktree>   # the engineer, after its push: the reviewer's brief on another model; tester and reviewer wait for CLEAN
scripts/fleet check merge PROJ-12 --head <sha>   # tester + reviewer verdicts at one head -> one report, PASS or REWORK
scripts/fleet size 212                     # a ticket PR's code lines and files against the size ceiling; exit 3 = over
scripts/fleet start PROJ-12 --role engineer --cwd <repo> --slot A   # one start file: role card, work pack, tests, stack packs, links
scripts/fleet startsize --since <run start>   # each agent's first-call tokens per role against fleet.start_budget; exit 3 = over
scripts/fleet held set PROJ-12 --blocked-by PROJ-11   # a ticket skipped for its blockers; status says when to stack it
scripts/fleet resources                    # memory, swap, CPU and disk on any OS, the biggest processes, the fixes
scripts/fleet cache-server env --cwd <repo> # one Nx cache for every worktree (eval its output)
scripts/fleet slot-template clone A --cwd <repo>   # slot A's DB from the migrated, seeded template; exit 3 = run the recipe
scripts/fleet gate-stamp check --pr 212    # a group PR may merge on the local gate stamp
scripts/fleet watch PROJ-12-ci -- gh run watch 123   # one background watcher per name; a second start is refused
scripts/fleet pick --role engineer --kind api --ticket PROJ-12 --cwd <repo> --text   # a default executor and model, and why
scripts/fleet gates check --role engineer --ticket PROJ-12   # the spawn gate the Claude hook and every lane run; exit 3 = refused
scripts/fleet cost --since 2026-10-01      # real spend and time per merged ticket
scripts/fleet cost --ticket PROJ-12        # one ticket's sessions in order
scripts/fleet retro --since <run start> --cwd <repo>   # numbered findings on the run: cause, fix, owner; exit 3 on an alert
scripts/fleet review --cwd <repo> --md <file>          # every run measured the same way, kept, compared with the runs before
scripts/fleet findings /tmp/PROJ-12-review.md          # only the findings of a review transcript, deduplicated
scripts/fleet watch --stop-prefix PROJ-12-  # stop every watcher of one ticket, before the report
scripts/fleet free-models refresh          # today's free models, for read-only scans
scripts/fleet stats --role engineer        # the executor scoreboard
# machine, environment and board hygiene (ATK-64, ATK-65)
scripts/fleet browsers                     # the test browsers of the running lanes, and which were ended because memory ran out
scripts/fleet browsers turn -- <command>   # a browser test, one at a time on the whole machine; exit 75 = ended for memory, run it again
scripts/fleet resources --hogs             # who holds the machine outside the fleet, orphans, the kill command (never run)
scripts/fleet agent-end PROJ-12            # stop an ended agent's Nx daemons and watchers; --ended sweeps them all
scripts/fleet stale --save                 # unsaved worktrees with no live agent: commit as is and push
scripts/fleet group-precheck --cwd <group worktree>   # the project's isolation check before a group CI
scripts/fleet deploy dev --sha <merge sha> --cwd <repo>   # trigger dev, wait for health to show the sha, url and health 200; exit 3 = blocked
scripts/fleet lint-report <file|->         # bare numbers that should be PROJ-N or #N, before any report goes out
scripts/fleet held sync --relations <file|->          # held tickets from Plane relations (workitem tree), exact
```

The token counts the log keeps for a sub-session are the size of its last call, not its spend;
`cost` reads the spend from the session files. Engineering's own tools (board drift, pre-pick
triage, git tidy, the leftover sweep) are in its scripts folder.

## Project config

Each repo carries `.plane/config.json` (Plane project, trunk, quality gate, CI, deploy, slots).
Private values (client contact, server names, timezone) go in a per-user override outside the
repo. When a repo has no config yet, the PM and solo roles build it from the board and the repo.

## Updates

This skill is versioned. Its version is `metadata.version` in the header of this file. `CHANGELOG.md` in this folder lists what changed in each version, newest first.

To check for a newer version, open the address on the `Latest:` line of `CHANGELOG.md` and compare its top version with the installed one. If the newer one is ahead, read every entry between the two and tell the user what changed before anything is updated. A `Breaking` section means the user has to do something. To update, reinstall the skill from its source repository, the same way it was installed.
