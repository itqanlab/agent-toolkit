# Project config — `.plane/config.json` plus a private per-user override

Two files, merged. Every value the fleet needs about a project lives in them. Nothing about a
project is hard-coded in the skills.

1. **`.plane/config.json`** at the repo root. Committed, so every session sees the same wiring.
   Put here what is safe to share with anyone who can read the repo.
2. **`{state_home}/projects/<repo-name>.json`**, outside the repo (`{state_home}` is
   `PLANE_FLEET_HOME`, default `~/.config/plane-fleet`). Same shape, deep-merged over the repo
   file, and it wins. Put here what is private to you: the client's name and contact ids, server
   names, your timezone, a maintenance window.

Read the merged result with `core/scripts/fleet config [--get a.b.c]`. Objects merge key
by key; lists and plain values replace.

```jsonc
{
  "plane": {
    "workspace_slug": "my-workspace",
    "project_id": "00000000-0000-0000-0000-000000000000",
    "identifier": "PROJ",                // ticket prefix, e.g. PROJ-57
    "mcp_issues": "https://github.com/<org>/<plane-mcp-fork>/issues",  // where a missing MCP capability gets filed
    "states": { "reread": "Reread" },    // OPTIONAL. The state a ticket takes after two failed joint checks.
                                         // A project with no such state keeps the ticket in Rework and adds
    "labels": { "reread": "reread" }     // this label instead (engineering/references/verdict-tags.md §5)
  },

  "owner": {
    "timezone": "Europe/Berlin"          // durations and times in reports use it
  },

  "git": {
    "trunk": "develop",                  // integration branch; PRs target this
    "remote": "origin",
    "merge_strategy": "merge",           // merge | squash | rebase, passed to `gh pr merge`
    "branch_pattern": "<type>/<IDENTIFIER>-<n>-<slug>"
  },

  "quality": {
    "pre_push": "npm run quality:pre-push",   // MUST pass locally before the PR
    "pre_push_full": "npm run quality:pre-push:full",   // OPTIONAL: the whole gate, when `pre_push` checks only what the branch changed
    "pre_push_success_regex": "(?m)^pre-push exit 0 at <sha>\\s*$",   // OPTIONAL, `fleet gate-stamp post`: what a passed
                                         // gate log shows; <sha> is the full commit. This default matches the wrapper
                                         // `{ <pre_push>; echo "pre-push exit $? at $(git rev-parse HEAD)"; } > <log> 2>&1`
    "pre_push_skip_regex": "\\[pre-push\\] skipped",   // OPTIONAL: a log matching this is a gate that checked nothing
    "commit_style": "conventional"
  },

  "ci": {
    "provider": "github-actions",
    "required_green": true,
    "required_jobs": ["lint", "unit", "api-e2e", "browser-e2e", "deploy-dev"],  // a watcher waits for these by name
    "e2e_label": "run-e2e",              // label that makes PR CI run the full browser suite
    "runner": "a single self-hosted runner",   // say so when one runner serves every job
    "runner_cache": "/path/to/runner/build-cache",  // persistent build cache to move aside when it serves stale output
    "group_is_the_gate": true,           // OPTIONAL: the group PR's CI is the one full run. No full local gate, no gate stamp (merge-queue.md)
    "covered_by_local_gate": ["lint-typecheck-test-build"]   // OPTIONAL, `fleet gate-stamp`. CI check names the
                                         // pre-push gate fully covers. A group PR into the trunk may merge once the
                                         // PM's gate stamp is on its head, without waiting for these. Empty = off
  },

  "test": {
    "e2e_dir": "apps/web-e2e",           // browser e2e project
    "e2e_spec_dir": "apps/web-e2e/src",  // where new specs go
    "e2e_run": "npx playwright test <spec>",   // run one spec against your slot's ports
    "e2e_workers": 2,                    // workers the suite runs with in CI
    "login_notes": "Seeded users per role are listed in the README; passwords in .env.local. No PIN."
  },

  "i18n": {
    "default": "en",                     // walk this one first; say if it is right-to-left
    "locales": ["en", "de"]
  },

  "ops": {
    "maintenance_window": { "time": "03:00", "timezone": "UTC", "hosts": ["ci-runner-1", "app-server-1"] }
    // host security upgrades restart the runner and its database; don't merge a group into it
  },

  "deploy": {
    "platform": "github-actions",        // any PaaS or CI; the PM reads the note below
    "note": "dev auto-deploys on every push to develop; scripts/deploy.sh is break-glass only",
    "environments": [
      { "name": "dev",  "branch": "develop", "url": "https://dev.example.com", "health": "https://api.dev.example.com/v1/health",
        "trigger": "ssh deploy@app-server-1 ./deploy-dev.sh {sha}",   // OPTIONAL, `fleet deploy dev --sha <sha>`
        "health_commit_field": "build.commit",                         // OPTIONAL
        "status": "ssh deploy@app-server-1 ./build-status.sh {sha} {since}" },   // OPTIONAL
      { "name": "prod", "branch": "main",    "url": "https://app.example.com", "health": "https://api.example.com/v1/health" }
    ]
    // trigger: a shell command `fleet deploy` runs with bash in the repo; {sha} becomes the full
    //   commit sha. It reads its own secrets (an ssh call to a script on the server, a CLI that is
    //   already signed in). Never put a token in it. No trigger = the platform deploys on push and
    //   `fleet deploy` only waits. The per-user override may hold an env's trigger: its
    //   deploy.environments entries merge into the repo's by "name", not as a replaced list.
    // health_commit_field: dotted path to the deployed commit in the health JSON. Default: tries
    //   commit, version.commit, gitSha. Either side may be a short sha (prefix match, 7 or more).
    // status: asked between two health polls. Exit 3 = the platform's build of {sha} failed, and what
    //   it prints is the reason; any other exit = wait on. {since} is the UTC time the deploy began:
    //   leave out older builds of the same commit. Without it a failed build is a 15 minute wait.
  },

  "client": {                            // usually lives in the per-user override, not the repo
    "name": "Sam (the client)",
    "channel": "none",                   // none | mcp-message | a skill name; see engineering/references/notify.md
    "mcp_server": "my-messaging-server", // channel mcp-message: the MCP server that sends
    "account_id": "…",
    "conversation_id": "…",
    "language": "en",
    "register": "friendly, plain language, no jargon"
  },

  "group": {                            // OPTIONAL. The PM's group PR into the trunk (merge-queue.md)
    "labels": [],                        // labels the group PR must carry, applied when it is opened
    "must_run": []                       // CI job names that must end in success on a group PR; skipped or
                                         // missing = not green. `fleet gate-stamp check` and `fleet status` read it
  },

  "sentry": {                            // OPTIONAL. Turns the built-in Sentry intake source on (`fleet intake`,
    "host": "de.sentry.io",              // core/references/intake-sources.md). Only the projects named are read
    "org": "acme", "projects": ["acme-web", "acme-api"], "environment": "production",
    "always": ["acme-api"], "urgent_paths": ["/payments"], "ignore": [], "max_per_run": 5
    // token: $SENTRY_AUTH_TOKEN (token_env), or "token_file" (mode 600) in the per-user override, never here
  },

  "roles": ["owner", "admin", "manager", "staff"],
  // roles that must be exercised when verifying a permission/scope ticket

  "fleet": {                             // read by the PM role, the engineer role, the tester role
    "merge_train_size": 3,
    "unattended": {                      // OPTIONAL. Scheduled runs with nobody watching (core/references/unattended.md)
      "command": "claude -p \"/plane-fleet run\" --permission-mode bypassPermissions",
      "allow": ["merge", "client_message"],   // [] = build and test only; production is never allowed
      "max_hours": 3, "attended_grace_minutes": 30
    },
    "intake_sources": [                  // OPTIONAL. Feeds turned into tickets each pass (core/references/intake-sources.md)
      { "name": "uptime", "command": "node tools/uptime/incidents.mjs", "max_per_run": 3,
        "resolve_command": "node tools/uptime/close.mjs" }
    ],
    "test_rounds_max": 2,                // OPTIONAL. Failed test rounds per ticket before the PM must rule on one more
                                         // (`fleet rounds allow`); the usage-pacer hook refuses the rework spawn. 0 = off
    "session_soft_cap": 300,             // OPTIONAL. Tool calls after which an engineer or tester stops and reports
    "client_engines": ["chromium"],      // OPTIONAL. Browser engines UI proofs and case-list grids run on; a project
                                         // whose phone app is a webview adds "webkit"
    "alert_command": "notify-me \"$FLEET_ALERT\"",   // OPTIONAL: shell command `fleet guard` runs when the agents stop or recover
    "parallel_workers": 2,               // engineers at once
    "parallel_schema": 2,                // schema tickets building at once, on disjoint models (pick.md §2)
    "max_heavy_sessions": 3,             // OPTIONAL, read by the PM (no script reads it yet). Heavy sessions (engineer or
                                         // tester with servers and a test DB) at once, even when the gate shows more room.
                                         // Also sets the test-worker cap: half the cores / this, at least 1
    "slot_policy": "one pool",           // testers take ANY free slot; no fixed tester cap
    "slots": {                           // one per running engineer/tester; never assign "shared"
      "shared": { "api": 3000, "client": 4200, "db": "app_dev" },
      "A": { "api": 3010, "client": 4210, "db": "app_slot_a", "nx_cache": "$HOME/.cache/plane-fleet/slot-a/nx-cache" },
      "B": { "api": 3020, "client": 4220, "db": "app_slot_b", "nx_cache": "$HOME/.cache/plane-fleet/slot-b/nx-cache" }
      // add redis / bucket keys per slot if the app uses them
      // OPTIONAL per slot, read by `fleet slot verify-clean`: "scratch": "/tmp/proj-slot-<slot>" (overrides the
      // prefix below) and "worktree": ".worktrees/*-<slot>" (a glob relative to the repo; with none, worktrees are not checked)
    },
    "resources": {                       // OPTIONAL. The machine gate (core/scripts/fleetres.py); every key optional.
      "mem_avail_pct": [25, 15, 8],      // tight, closed, critical: memory the OS can still hand out
      "swap_of_ram_pct": [25, 40, 60],   // swap in use as a share of RAM (macOS: tight at most; pressure decides)
      "swapout_mb_s": [5, 25, 100],      // macOS: MB/s swapped out since the last probe
      "load_per_core": [1.5, 2.0, 4.0],  // 1-minute load per core (Windows: "cpu_busy_pct": [85, 92, 98])
      "disk_free_gb": [15, 6, 2],        // where the repo and the temp dir live
      "per_heavy_gb": 3,                 // what one engineer or tester with a server, Jest or a browser takes
      "max_heavy": 4,                    // never more heavy sessions than this, however big the machine
      "orphan_hours": 6,                 // a parent-1 process this old that still uses CPU or memory is named as an
                                         // orphan by a refused gate and `fleet resources --hogs` (fleetproc.py); never killed
      "orphan_min_cpu": 5,               // ... when it uses at least this CPU %, or 1 GB
      "orphan_ignore": [],               // regexes added to the built-in list (system daemons, .app bundles, docker, postgres)
      "hogs_top": 3                      // CPU and memory users named, outside the fleet
    },
    "browsers": {                        // OPTIONAL. Test browsers of the lanes (core/scripts/fleetbrowsers.py); every key optional.
      "turn_port": 28460,                // `fleet browsers turn -- <command>`: the local port that says whose turn it is. One
                                         // number for every project on the machine. A project script that takes a port of its own
                                         // for the same purpose keeps that one: never give both the same number, it would wait for
                                         // itself. It can skip its own wait when FLEET_BROWSER_TURN is set.
      "act_gb": 2,                       // a lane whose browsers use less than this is never touched
      "end_on_low_memory": true          // false: only measure and log, see `fleet browsers report`. The limits are resources.mem_avail_pct: at "closed" three
                                         // looks in a row (36 s) end the browsers of the lane that has the most, at "critical" two
                                         // looks stop that lane, which starts again. Its own browsers only, by pid and start time.
    },
    "lane_kill_guard": true,             // OPTIONAL. false: a lane uses the machine's own pkill and killall, and the text of its
                                         // commands is not checked. See executors.md, "Ending processes by name"
    "agent_end_hook": true,              // OPTIONAL. false: the SubagentStop hook does not sweep ended agents' Nx daemons
    "stale": {                           // OPTIONAL, `fleet stale` (fleetstale.py). Defaults shown
      "worktree_dir": ".claude/worktrees",   // or a list; where ticket worktrees live, relative to the repo
      "idle_minutes": 60,                // a worktree changed more recently is never called stale
      "commit_type": "chore",            // `--save` commit type: one the project's commit-msg hook allows
      "commit_message": "{type}: save unfinished work ({ticket})"
    },
    "group_precheck_cmd": "node tools/e2e/isolation-check.mjs --base <base> --changed <files>",
                                         // OPTIONAL, `fleet group-precheck` (merge-queue.md): the group's touched specs in
                                         // CI order on one shared database, before the group CI. <base> <files> <repo>
    "deploy_blocked": ["prod"],          // OPTIONAL. Envs `fleet deploy` refuses (exit 3), for an owner rule such as
                                         // "no prod deploy by the fleet". Default []
    "tool_caches": {                     // OPTIONAL. Keep tool caches off a small internal disk (fleetres.py, cache-sweep.py, run-lane.mjs)
      "tmpdir": "/Volumes/Big/proj-tmp", // TMPDIR for lanes and gates; keep it SHORT (55 chars max): Nx opens unix sockets under it
      "jest_cache_globs": [],            // default ["<tmpdir>/jest_*"]
      "jest_cache_max_gb": 5,            // over this, `fleet status` names the cache and the sweep removes it
      "temp_globs": [],                  // default ["<tmpdir>/tmp-*", "/tmp/<plane.identifier>-*"]; swept when untouched for 7 days
      "nx_temp_regex": "^[0-9a-f]{20}$", // Nx socket folders directly under tmpdir
      "docker_build_cache": true         // sweep prunes Docker's build cache (never images or volumes)
    },
    "nx_cache_server": {                 // OPTIONAL, Nx 20.8+. One cache for every worktree (fleetcache.py, `fleet cache-server`)
      "enabled": true,                   // default false; `fleet cache-server env` prints nothing while off
      "port": 4590,                      // 127.0.0.1 only; one server per project
      "dir": "/Volumes/Big/nx-remote",   // default <tool_caches.tmpdir or ~/.cache/plane-fleet>/nx-remote-cache/<project>
      "max_gb": 20                       // oldest-read entries go once the folder passes this
    },                                   // e2e targets must stay uncached in nx.json: the server cannot tell targets apart
    "slot_db_template": {                // OPTIONAL. Postgres only (fleettemplate.py, `fleet slot-template`)
      "enabled": true,                   // default false; clone then exits 3 and sessions run the recipe
      "name_prefix": "app_dev_tpl",      // default <shared slot db, or the project>_tpl; templates are <prefix>_<key12>
      "build": [                         // run with bash in a throwaway worktree at the ref, DATABASE_URL=<url>.
        "npm ci",                        // placeholders: <db> <url> <repo> (the --cwd checkout) <dir> (the worktree) <sha>
        "npx prisma migrate deploy",
        "npm run db:seed"
      ],
      "admin_url_env": "FLEET_PG_ADMIN_URL",   // or "admin_url": a URL that may CREATE DATABASE, as psql sees it
      "psql": ["psql"],                  // e.g. ["docker", "exec", "<container>", "psql"] when psql is not on the host
      "url_template": "postgresql://app:app@localhost:5432/<db>",   // default: admin_url with the db swapped
      "key_paths": ["prisma/"],          // default fleet.schema_paths. Include the seed files: the key hashes these and
                                         // the build list, so a template is reused until they change
      "keep": 2,                         // ready templates kept; older ones are dropped after a build
      "build_cmd": "node tools/e2e/template-db.mjs clone --admin-url <admin_url> <db>",
                                         // OPTIONAL: the project's own script, the one CI runs, instead of "build", so the
                                         // steps cannot drift from CI. A string or a list. <admin_url> = "build_admin_url",
                                         // else url_template on database postgres. It may drop and recreate <db>
      "build_after": ["npm run db:seed"],   // OPTIONAL: steps after build_cmd (local-only extras)
      "ci_fixtures": ["tools/e2e/fixtures.sql"]   // OPTIONAL: files CI applies on top of the migrations. They join the key,
                                         // their hashes are recorded, and `fleet slot-template check` warns when the slot's differ
    },
    "slot_scratch_prefix": "/tmp/proj-slot-",  // OPTIONAL. Scratch dir is <prefix><slot>; default /tmp/<plane.identifier lowercased>-slot-
    "cost": {                            // OPTIONAL, for `fleet cost`
      "claude_project_dirs": ["-old-path-to-repo"],  // extra Claude Code project folders (names or globs), for a repo that moved
      "codex_inline": true               // count Codex runs started inside sessions (`codex review`, `codex exec`)
                                         // from ~/.codex/sessions, as executor codex-inline; false leaves them out
    },
    "retro": {                           // OPTIONAL, for `fleet retro`. Every number has a default; set only what differs
      "tool_calls_per_session": 300,     // one engineer or tester session (the soft cap)
      "usd_per_ticket": 15,              // all sessions on one ticket in the window
      "pm_share": 0.45,                  // PM spend over all spend (agents and lanes), same window
      "pm_ctx_per_call": 150000,         // average PM context per call, in tokens
      "rework_rounds": 2,                // rework rounds on one ticket
      "rework_rate": 0.4,                // reworked over tested tickets, checked from 3 tested
      "ticket_cause_failures": 0,        // test failures logged with --cause ticket
      "pm_ruling_failures": 0,           // test failures logged with --cause pm_ruling
      "duplicate_rows": 0,               // outcome rows written twice
      "missing_agent_id": 0,             // Claude spawn rows without agent_id
      "lane_failures": 1,                // other-CLI lanes failed, timed out or stopped
      "rewrite_share": 0.10,             // share of agent spend on cache rewrites after long waits
      "lane_minutes": 75,                // longest lane
      "codex_pts_per_hour": 4.0,         // Codex weekly meter points per hour
      "held_hours": 0.5,                 // hours tickets sat held behind a pushed blocker with a slot free
      "levels": { "lane_minutes": "off" }  // per key: alert (exit 3), warn, or off. Defaults in fleetretro.py
    },
    "review": {                          // OPTIONAL, for `fleet review`. Defaults shown
      "gap_hours": 4,                    // a gap longer than this between log rows starts a new run
      "min_rows": 5,                     // a run needs this many session rows, so a single test spawn is not a run
      "compare_runs": 5,                 // runs shown side by side, and the runs the last one is judged against
      "change_pct": 10                   // a metric that moved more than this against their median is called better or worse
    },
    "pm": {                              // OPTIONAL, `fleet pm` (core/scripts/fleetpm.py)
      "autocompact": "200k",             // the PM session's auto-compact window; `fleet status` warns above it
      "model": "",                       // empty = the CLI's own default
      "args": [],                        // more claude arguments, e.g. ["--permission-mode", "bypassPermissions"]
      "serve_hours": 8                   // how long `fleet pm serve` runs
    },
    "flow": {                            // OPTIONAL, 5.0. One owner per ticket (`fleet flow`, `fleet land`)
      "parallel": 3,                     // tickets at once; default parallel_workers, never more than the slots
      "worktree_dir": ".claude/worktrees",
      "setup": "pnpm install --frozen-lockfile",   // run once in each new worktree
      "notes_file": "~/.config/plane-fleet/flow/app.md",   // project rules added to every brief; keep it short
      "list_file": "~/.config/plane-fleet/flow/<project>-list.md",   // the owner's order, one ticket id per line. This is the default place
      "attack": "auto",                  // auto: a second model attacks the plan of a risky ticket; yes, no
      "risk_rx": "payment|migration",    // which ticket text is risky; the default covers money, stock, data, access
      "branch": "feat/{ticket}",
      "plane": true,                     // false: do not move the ticket on the board
      "gate_cmd": "pnpm quality:pre-push",       // `fleet land`: run after the trunk is merged in. Leave it out when the push hook runs the same
      "build_cmd": "pnpm nx affected -t build --base={trunk} --configuration=production",   // `fleet land`: run before every
                                         // merge, on what will be merged. Name the build that the deploy makes: with CI
                                         // skipped nothing else runs it, and a size limit fails only there
      "trunk_workflow": "nightly-full.yml",      // `fleet land`: when its last run on the trunk failed, nothing lands
                                         // but the ticket that repairs it. Point it at the full daily test run
      "trunk_event": "schedule",         // count only runs started this way; a push run that skipped the suites proves nothing
      "land_on_known_red": false,        // the owner's switch: a red run whose failures all have tickets does not hold
                                         // other landings (`fleet land known-red`); a newer red run does
      "pr_labels": [], "merge_subject": "{title} (#{pr})",
      "deploy_env": "dev"                // `fleet land` deploys here after each merge; empty = no deploy. A failed deploy
                                         // holds the next landing until the environment serves that commit
    },
    "size": {                            // OPTIONAL, `fleet size` and the size gate (fleetsize.py). Defaults shown
      "ceiling_lines": 2000,             // code lines (tests, docs, lock files, snapshots counted apart)
      "ceiling_files": 20,               // code files
      "enforce": false,                  // true: the spawn hook refuses a first tester for an over-ceiling PR
                                         // until `fleet size allow`; false: `fleet status` only warns
      "test_globs": [],                  // more paths counted as tests, fnmatch globs
      "ignore_globs": []                 // more paths not counted at all, e.g. "**/i18n/*.json"
    },
    "trials": {                          // OPTIONAL. Pipeline changes on trial, all off by default. Turn one on
                                         // between runs, never mid-run; `fleet review` records which were on
      "path_map": false,                 // money/stock/state tickets: the engineer posts a PATH MAP before code,
                                         // the tester checks every row in round 1 (engineer build.md §3a)
      "money_ceiling": false,            // planner splits money/stock/state outcomes over 1000 lines (planner role)
      "own_commits_only": false,         // a ticket branch carries only its own ticket's commits (engineer worktree.md)
      "group_cut_minutes": 0,            // cut a merge group no later than this many minutes after the first
                                         // approval waiting; 0 = off (PM merge-queue.md)
      "case_list": false,                // a tester writes the numbered CASE LIST before the build; it is the
                                         // definition of done (engineering/references/case-list.md)
      "closed_retest": false,            // a retest runs only the failed cases and the list's regression row;
                                         // new findings are graded s1/s2/s3 (case-list.md §3, §4)
      "small_groups": 0,                 // N > 0: a merge group holds at most N tickets, a red group drops the
                                         // failing branch first, and work stacks one level only (merge-queue.md)
      "spec_first": false,               // a tester writes the ticket as failing tests before the build; the hook
                                         // gates the first engineer and the verify tester (pm/skills/spec-first.md)
      "warm_rework": false               // a rework resumes the engineer that built the ticket (SendMessage)
                                         // instead of a fresh one, when it ended within about an hour
    },
    "plan_first": {                      // OPTIONAL, 4.0. The planner's work pack before any test or build
      "gates": false                     // true: the spawn hook refuses the spec tester (the first engineer when
                                         // spec_first is off) until `fleet pack check <T>` passes (core/planner/role.md)
    },
    "joint_check": {                     // OPTIONAL, 4.0. Tester and reviewer on one pushed head, one merged report
      "gates": false,                    // true: the engineer pushes a branch and opens no PR; `fleet check merge`
                                         // decides; after reread_after failed checks the engineer waits for a Reread
      "reread_after": 2,                 // failed joint checks before the Reread; 0 = never
      "demo_pairs": true,                // 5.0: a ticket that names a demo needs demo/built picture pairs to pass
      "angles": {}                       // OPTIONAL. {"client": ["apps/web/**"], "server": [...], "data": [...]}:
                                         // globs that pick the reviewer's angles; empty = built-in path rules
    },
    "prereview": {                       // OPTIONAL, 4.2. Only with joint_check.gates on (core/scripts/fleetprereview.py)
      "gate": true,                      // false: the tester and reviewer no longer wait for a clean prereview
      "executors": [                     // first one that finishes wins; a level, never a model version (`fleet models`)
        {"exe": "antigravity", "level": "strong", "effort": "high"}
      ],
      "timeout_sec": 2400
    },
    // Turn both on together, between runs. A ticket already in flight carries on under the old rules.
    "rework": {                          // spawn hook gates on rework rounds (engineering/references/verdict-tags.md)
      "gates": false,                    // first engineer needs `fleet paths`; a rework engineer needs a reviewer and a
                                         // tester `fleet verdict` at one head with a blocking finding (a P1 alone will do)
      "hard_max": 3,                     // no engineer after this many failed rounds, whatever the allowances; 0 = off
      "require_both": true               // false: one verdict with a blocking finding is enough
    },
    "stack_packs": [                     // OPTIONAL, `fleet start`: a pack goes into a start file when a path the ticket
                                         // owns (path list, work pack, --paths, a reviewer's branch diff) matches its glob
      { "glob": "libs/client/**", "file": "docs/agents/packs/angular.md" },   // file relative to the repo root
      { "glob": "libs/server/**", "file": "docs/agents/packs/nestjs.md" },
      { "glob": "**/*.prisma", "file": "docs/agents/packs/data.md", "roles": ["engineer", "reviewer"] },
                                         // roles: only these roles get it; "always": true adds it to every start file
      { "glob": "libs/client/**", "file": "docs/agents/packs/review-client.md", "name": "client review", "roles": ["reviewer"] }
                                         // a reviewer angle is a pack, not another agent type
    ],
    "start_budget": {                    // OPTIONAL, `fleet startsize`, `fleet status`, `fleet retro`: first-call context
      "engineer": 25000, "tester": 25000, // per role, in tokens (input + cache writes + cache reads of the first call).
      "reviewer": 20000, "planner": 25000, // Defaults shown. A Claude agent's floor is its system prompt, tools, CLAUDE.md
      "scanner": 15000                   // and memory, so measure a quiet run before you lower one
    },
    "slot_recipe": {                     // exact per-repo commands, <placeholders> from the slot
      "prereq": [], "free_check": [], "env": [], "up": [], "down": []
    },
    "schema_paths": ["prisma/schema.prisma", "migrations/"],   // a change here makes a ticket a schema ticket
    "schema_notes": "generated columns must be hand-edited out of new migrations; see CONTRIBUTING.md",
    "shared_ui_paths": ["libs/ui/**", "src/app/shared/forms/**"],  // two PRs touching these never merge in one group
    "executors": {                       // OPTIONAL. Deep-merged over core/references/executors.json
      "candidates": {                    // see core/references/executors.md for the layers
        "engineer": { "*": [ { "executor": "claude", "model": "sonnet" } ] }   // e.g. keep this repo on Claude
      }
    }
  }
}
```

## Resolution order when the repo file is missing

1. `project(action="list")` → match repo/dir name → `project_id`, `identifier`.
2. Trunk: compare `origin/main` vs `origin/develop` ahead/behind counts; the ahead one is trunk.
3. `quality.pre_push`: look for a `quality:pre-push` / `verify` / `check` script in `package.json`,
   else the CI workflow's job commands.
4. `deploy.environments`: the deploy platform (its MCP or CLI), else the CI deploy workflow,
   else the repo's docs.
5. `client`: from the per-user override or the project docs. If no client is configured, skip
   the notify step silently rather than asking.

Write the file once resolved, then proceed. Never block the loop on config discovery. Put
anything private in the per-user override, never in the committed file.
