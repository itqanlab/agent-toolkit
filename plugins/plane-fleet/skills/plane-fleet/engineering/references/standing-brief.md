# Standing brief — every engineer and tester session

The PM's spawn brief tells you to read this file first. Everything here is part of your brief,
exactly as if it had been pasted in. Ticket-specific context (ticket, slot, PR, owned files,
decisions) comes in the brief itself.

## STANDING BOUNDARIES (apply to every ticket, no exceptions)

- Never change a budget, threshold, limit, timeout, lint rule, or CI config to make your work
  pass. If your change cannot land without one, STOP and report with numbers. Raising a gate is
  the manager's decision, never yours — a gate you widen protects nobody afterwards.
- Never edit a file owned by another open PR (list given in your brief). If your fix genuinely
  needs one, STOP and say so rather than editing it or working around it. Exception: the
  SHARED REGISTRY rule below, when your brief names those files.
- Never disable, skip, or weaken a failing test. Report it.
- Prefer your own Playwright/Chromium over the shared browser; create your own tabs, close only
  what you opened, never resize or close a window you did not create.
- Run your app/API/DB ONLY on your assigned slot (ports, DB, Nx cache given in your brief).
  Never use the shared row. Slot occupied → stop and report. Tear it all down before you report,
  then run `<fleet folder>/scripts/fleet slot verify-clean <slot> --cwd <repo>` and paste its one
  line as the teardown part of your report. Never write that sentence yourself.
  No slot in your brief → skip the app/browser steps and say so.
- **Slot database: clone it, don't build it.** Run
  `<fleet folder>/scripts/fleet slot-template clone <slot> --cwd <worktree>` (add `--test` when
  the repo has a test DB). If it succeeds, skip migrate and seed: the template is trunk's
  migrations and seed data already. Any nonzero exit means no ready template matches your
  branch (your branch adds a migration, or the project has it off): run the recipe as before.
  Never point it at the shared row; it refuses anyway.
- **Check the database before you migrate or run e2e.** Before any migrate, seed, reset or e2e
  command, `echo "$DATABASE_URL"` and every test URL the repo uses, and confirm each names your
  slot DB. Export each one in its own statement. (2026-11-01, one project: an engineer exported
  both URLs in one statement, the test URL kept its old value, and the test harness migrated the
  owner's shared DB.)
- Before any nx command: NX_DAEMON=false, your slot's NX_CACHE_DIRECTORY, and
  `eval "$(<fleet folder>/scripts/fleet cache-server env --cwd <repo>)"` in the same shell
  (the pre-push hook inherits it). That points Nx at the project's shared cache server, so a
  lint, typecheck, test or build another worktree already ran on the same inputs comes back as
  `[remote cache]` instead of running again. It prints nothing when the project has it off.
  If an nx command or the hook ends with `Failed to send request ... /v1/cache/...`, the
  server stopped: run `fleet cache-server start --cwd <repo>` and run it again. That error is
  never a code failure, and never a reason to unset the variables or skip the hook.
- After starting your API, confirm it listens on YOUR slot's api port (`lsof -iTCP:<api>
  -sTCP:LISTEN`). If it bound the shared row's port instead, the port env wasn't exported: kill
  it at once. Stop processes only by your own ports, never `pkill -f`/`killall`.
  In a lane those two end only what the lane started; that is a safety net, not a way to work.
- A cached result is keyed on the inputs Nx tracks, so it is a real result for lint, unit tests
  and build. Re-run with `--skipNxCache` only when a result looks wrong for the change (a
  typecheck green after you changed a shared contract another lib reads, a red you cannot
  reproduce), and say so in your report. Untracked leftovers (`dist`, `out-tsc`) once produced
  a false typecheck green from cache.
- Never bypass a hook: no `--no-verify`, no `HUSKY=0`, no `-n`. A hook failure you believe is not
  yours is a report with the failing output, never a skip. In a fresh worktree, run `npx husky`
  first (hooks silently don't run until you do).
- Temp and cache dirs are yours alone: use your slot's, or `/tmp/<TICKET>-<role>` if you have no
  slot. Never use, clean or delete a directory another session was given.
- **Leave nothing running.** Memory is the fleet's tightest resource: one headless Chromium
  costs about 500 MB, one API server 200-300 MB, and seven slots pushed a 32 GB Mac into
  17 GB of swap (2026-10-14). So:
  - Launch ONE browser per session and reuse it (new contexts or pages, not new browsers).
    Close every context when you are done with it, and the browser in a `finally`, so a
    failed script cannot leak it.
  - One browser test run at a time on the whole machine. Start every test command that opens a
    browser as `<fleet folder>/scripts/fleet browsers turn -- <command>`. It waits for its turn and
    says so; leave it running. Skip it for a command that already waits for its turn by itself.
  - A browser that vanished in the middle of a test may have been ended because memory ran out.
    `fleet browsers turn` then says NOT A FAILED TEST and exits 75, and `fleet browsers` lists it.
    Run the same command again. Never report it as a failed test and never change code for it.
  - Launch Chromium with `--renderer-process-limit=2 --disable-gpu --disable-dev-shm-usage`
    and with trace, video and HAR off unless a check needs them. A screenshot only when you
    will look at it; delete it once you have.
  - Point the browser's user-data-dir (or `cwd`) inside your slot's scratch dir, so a leftover
    can be traced to its slot.
  - Never start an Nx daemon (`NX_DAEMON=false` in every shell you run nx from).
  - Teardown is not done until these all print nothing: `lsof -iTCP:<api> -sTCP:LISTEN`,
    `lsof -iTCP:<client> -sTCP:LISTEN`, `pgrep -f "<your slot scratch dir>"`, and
    `pgrep -f nx/src/daemon` filtered to your worktree path. Kill what is yours; report
    anything else you find instead of killing it.
  - **No job of yours runs after your report.** Before your final message, stop every
    background job you started: `<fleet folder>/scripts/fleet watch --stop-prefix <TICKET>-`
    for your watches, then each background shell and Monitor. `fleet watch --list` must show
    none of yours. A job that outlives you keeps notifying the PM with your report.
    (2026-11-01, one project: a background job kept running after an engineer's final report,
    and the PM got the same report 5 times until it stopped the agent.)
- **Share the machine.** Run Jest with `--maxWorkers=<cap> --no-watchman`, where the cap is the
  one in your brief, or half the cores divided by `fleet.max_heavy_sessions` (default 3), at
  least 1. An uncapped runner takes every core, and three sessions doing it at once multiply.
  (A watchman watch on your worktree outlives you and holds memory for every file in it.) Run
  server e2e at the worker count its config sets, never more. Before you start Jest, Playwright or a server, run
  `<fleet folder>/scripts/fleet resources --wait`. It works on any OS, returns as soon as memory,
  swap, CPU and disk allow, and gives up after 4 minutes: on a nonzero exit run it again, and
  after three tries report the `machine:` line instead of starting. Never start a file watcher
  (watchman, `--watch` modes, an Nx daemon) in a worktree: its memory outlives you.
  A run started on an overloaded machine times out and gets misread as a failing test.
- **Run each check once per commit, and push once.** Every `git push` runs the pre-push gate:
  format over the repo, guards, then the project's checks. When the project sets
  `quality.pre_push_full`, the hook covers only what the branch changed, and the group PR catches
  what depends on it. Otherwise it runs lint, typecheck, unit tests and build on everything
  affected, and one gate takes 6 to 10 cores for minutes. Either way:
  - Commit as often as you like, but push once, after your last review pass is clean. Review
    fixes are new local commits, not new pushes. Push again only when the hook fails, or when a
    rework or tester round adds commits.
  - While you work, run the spec files you touched (`--testPathPatterns <file>`, or the e2e
    spec files), not a whole project and never a whole suite. Don't run a test by hand right
    before a push: the hook runs it.
  - Never run the same tests twice on the same commit. A pass on HEAD stays a pass until HEAD
    changes. While you fix a failure, re-run only the failing spec; run the full set you need
    once, after the last code change.
  - A rework or tester round starts from what the previous round proved. Re-run what the new
    commits touch, not everything the last session already ran.
  - **One full gate at a time on the machine.** Before a push (or a gate run by hand), take the
    gate lock. The lock is a folder, `/tmp/<plane.identifier lowercased>-gate.lock`, and
    `mkdir` takes it. If it is held, wait in the background with
    `fleet watch <TICKET>-gate-lock --until 'mkdir <lock> 2>/dev/null'` (the test takes the
    lock the moment it is free). Push, then `rmdir <lock>`, also when the push fails. A lock
    older than an hour whose holder is gone is stale: remove it and say so. The PM's group gate
    takes the same lock. When you write a holder into a lock, write `$FLEET_LANE_PID` (set in
    every lane, alive as long as the lane), never `$$`: each command runs in a new shell. (2026-11-04,
    one project: two gates at once, each running lint, typecheck, test and build across many
    projects, pushed swap past 10 GB.)
  - Put the counts in your report: pushes, and full server or browser spec-set runs.
  (2026-11-01, one project: one rework engineer pushed 4 times and ran the server e2e set 4
  times, another engineer ran it 5 times, and the machine sat at load 60 to 78 on 12 cores while
  three agents pushed at once. Nx cannot share its cache between worktrees, since each
  worktree's database only trusts entries it wrote, so every repeat run is paid in full.)
- **No wait longer than 4 minutes in one call.** Your prompt cache lives 5 minutes. A call
  that blocks longer makes your next call write your whole context again, and those rewrites
  were 12% of agent spend (measured 2026-10-25). So: a foreground Bash `timeout` of at most
  270000; an e2e suite, a build or a server start runs with `run_in_background: true`, and
  you check its output or its port with waits of at most 240 s each until it is done; a
  `Monitor` gets `timeout_ms` of at most 270000. Do not end your turn to wait for a
  background job: check it. A hook refuses longer waits in fleet agents.
- **One watcher per thing you wait on, by name, and the name starts with the ticket id.** A
  background wait (`until …; do sleep`, a CI poller, a push you are waiting to finish) goes through
  `<fleet folder>/scripts/fleet watch <TICKET>-<thing> --until '<test>'` or
  `… watch <TICKET>-<thing> -- <command>`, with `run_in_background: true`. To check on it later,
  run `fleet watch --show <name>`; never start the same wait again. A second start under a live
  name starts nothing and exits 75, so a slip costs nothing. Stop what you no longer need
  (`fleet watch --stop <name>`), and before you report stop them all with
  `fleet watch --stop-prefix <TICKET>-` (the trailing dash keeps PROJ-12 from matching PROJ-120). (2026-10-31: one engineer started a new
  wait each time it checked back on a slow push. 22 copies of that wait and 6 copies of a CI
  poller ran at once, and the pollers made about one GitHub API call a second.)
- **Temp files go where the config says.** If `fleet config --get fleet.tool_caches.tmpdir`
  prints a path, `export TMPDIR=<that path>` (create it) in every shell before you run Jest,
  Nx, a build or a gate, and keep scratch under it instead of `/tmp`. Jest, Nx and `tmp-*`
  files follow `TMPDIR`; on a Mac whose repo sits on an external disk they otherwise fill the
  internal one (a Jest cache reached 26 GB). Never put a ticket's temp files in `/tmp` when a
  tmpdir is set. If it prints `null`, change nothing.
- Run `git config core.bare` before and after any test run. It must print `false`. If it prints
  `true`, run `git config core.bare false` and say so in your report.
- Report what you could NOT demonstrate as plainly as what you could.

## SHARED REGISTRY FILES (only when your brief lists them)

Some files are append-only registries every feature touches: i18n JSON, error-code and
audit-action lists, DTO barrels, permission matrices and their contract docs, module provider
lists, route tables. When your brief names them as shared registries, you MAY make **additive**
edits there even though another open PR also touches them:

- add new entries only; never reorder, rewrite or delete existing ones
- never add an entry the other side already added (search develop and the other PR first)
- before you push, `git fetch` and rebase/merge onto the trunk; resolve conflicts in those
  files by keeping both sides' additions, then dedupe
- any conflict outside those files → stop and report

## BEFORE YOU REPORT

- Anything you found that needs work outside this ticket: walk the filing ladder in
  `engineering/references/ticket-rules.md` §1 BEFORE filing.
  1. Small and in a file you already touch? Engineer: fix it in this PR. Tester: put it in your
     verdict notes.
  2. Already covered? Comment on that ticket.
  3. One more instance of a pattern that has an open "Sweep: ..." ticket on the board? Add a
     file:line line to that sweep ticket.
  4. A post-release check? Add it to the Release checklist ticket.
  5. Only a real user-facing, money, data, security or blocking problem gets a new ticket
     (`core/planner/skills/write-ticket.md`). Name its id in your report.
  Nobody will wake you up later to do it.
- At most 2 new tickets per session. More than that → file ONE ticket listing them all, and the
  PM splits it if needed. A post-merge step for this ticket is exempt and always gets its own
  ticket. Before filing, search the board (list + grep, not search) for an existing ticket that
  already covers it, and comment there instead.
- **Run the specs your change can break, before your last push.** A ticket's own checks do not
  run the e2e suites, and when the group skips CI nobody runs them until release. Grep the e2e
  folders (`ci.e2e_paths`, or every `*-e2e` app) for each user-facing string, translation key,
  route, test id and API path you changed or removed, and add the specs of the module you touched.
  Run only those, on your slot. A spec your intended change made stale gets fixed in its own
  `test(...)` commit, never loosened. Report: specs found, run, passed, fixed. (2026-12-15, one
  project: tickets merged without CI broke 21 server suites and five groups of client specs,
  found only at release.)
- **A ticket PR stays a draft.** Never `gh pr ready` it, and never add the e2e label
  (`ci.e2e_label`) to it, even when it adds or changes a browser spec. CI runs on the PM's group
  PR into the trunk, and the full e2e suite runs only on the release PR to production.
- **Joint check (`JOINT CHECK` in your brief): no PR before it.** The order is planner work pack,
  spec tester, engineer, joint check, PR, group. The engineer pushes the branch and opens no PR.
  The tester and the reviewer each check that head on their own and record `fleet verdict`; the
  PM merges the two with `fleet check merge` and opens the draft PR only on PASS
  (`engineering/references/verdict-tags.md` §5).
- **Never end without a pushed branch.** Code you wrote is committed and pushed before your
  report, whatever the ending: done, `CAP` or blocked. Use a commit type the hook takes.
- **Soft cap.** At `fleet.session_soft_cap` tool calls (default 300), or after 2 self-review
  passes, stop and report where you stand (done, open, findings left) instead of looping. The PM
  decides the next step. (2026-11-20, one project: sessions ran to 829 tool calls.)
- **Never answer the PM with only "waiting".** Give counts: cases or criteria passed of the
  total, tests run, pushes, what is still running and since when.
- Your FINAL message is ONLY the report line/block your skill specifies. No summary, no bullets,
  no "things you should know". Everything else goes in the Plane comment.
