# PM · spawn-tester

> Part of the PM role (`core/pm/role.md`). Read it when a PR opens. Paths written as
> `core/…` and `engineering/…` are relative to the fleet folder, three levels above this file.

## 4) Spawn a tester the moment a PR opens — no CI wait

**Joint check (`fleet.joint_check.gates` on): this section replaces the PR-first order below for
tickets that started after the gate.** The engineer reports a pushed branch and a head sha, and
no PR. Then:

0. **The prereview comes first.** The engineer's handoff names a `prereview CLEAN` line at the
   pushed head (`fleet prereview check <T>` exits 0). Without it the gate refuses both halves,
   on Claude or on a lane. An engineer `CAP` on the prereview: read its open lines and rule, then
   `fleet prereview waive <T> --head <sha> --reason "..."` or send it back. A tester's test-only
   commit after a clean prereview needs no new one. The recheck after a failed joint check needs
   none either: the gate passes a new head on its own once the ticket has a REWORK joint row, and
   the recheck halves read the failed report themselves (4.6.12; the PM had waived 1850 twice and
   1860 by hand). A prereview the engineer did run at that head still decides.
   (`engineering/engineer/skills/open-pr.md` §4 step 4b)
1. `fleet check angles <T> --head origin/<branch>` prints the review angles (client, server,
   data) from the touched paths.
1b. **Light check (owner, 2026-12-05; on with `fleet.joint_check.light_ui` or `{state_home}/light-ui-joint-on`).**
   A small ticket whose diff against the trunk touches only client paths, with no server, data,
   contract, permission, money, audit or tenant path, and whose prereview at this head is a real
   clean run (not a waiver), needs the tester only. Do not spawn the reviewer: `fleet check merge`
   puts the clean prereview in the reviewer's place and says so in the report. Any other ticket
   keeps both halves.
2. Spawn both on that head, at the same time, each blind to the other: the tester (`fleet-tester`,
   a slot, brief: ticket, branch, head sha, `JOINT CHECK`) and the reviewer (`fleet-reviewer`, no
   slot, brief: ticket, branch, base, head sha, the angles). Never paste one's list into the
   other's brief. Each half goes through the spawn step in `core/pm/skills/spawn.md` (pick,
   decide, start file, gate check, spawn): either one may run on Claude or on a lane, and the
   joint check does not care which. Pass `--ticket <T>` to the pick so the tester pairs against
   the engineer's executor.
   A reviewer lane is read-only and cannot write the fleet's state: its report ends with the
   `fleet verdict` lines it would run. Record them with
   `fleet verdict --from-result <out>/result.json` (once per head, with its executor and model),
   and post its `REVIEW` comment from the report. A Claude agent or a full lane records its own
   verdict and adds `--executor <exe> --model <m>`.
3. When both have recorded `fleet verdict` at that head:
   `fleet check merge <T> --head <sha>`. It writes one report
   (`<state_home>/packs/<project>/<T>/joint-<sha7>.md`): duplicates removed, severity, grouped by
   class, and one PASS or REWORK. Exit 4 means a verdict is missing. The report names the
   executor of each half, and the result goes onto the engineer's row in the outcome log, so
   `fleet pick` learns from it. Nothing to log by hand for that.
4. **PASS** (exit 0): open the PR as a draft,
   `gh pr create --draft --base <trunk> --head <branch> --title "<type>(<scope>): <what> (<T>)" --body "<the report's path and result>"`,
   label it `qa-approved`, set the ticket `Approved` (priority kept), and queue it for a group.
   Run `fleet size <PR>` now; over the ceiling with no allowance is the planner's split, as below.
   Log the tester's row as `verify_pass`.
5. **REWORK** (exit 3): ticket to `Rework`, log `verify_fail` as usual, and spawn ONE engineer
   with the whole report as the brief: every class and every item, nothing added.
6. **Second REWORK: Reread.** The report says so. Set the ticket to the `Reread` state
   (`plane.states.reread`); a project without one keeps `Rework` and gets the label `reread`. The
   hook refuses the engineer. Spawn `fleet-planner` with "Reread <T>" (`core/planner/role.md`,
   "Reread"). Its outcome decides the next step: `cases` or `plan` → the spec tester adds the new
   cases as failing tests (`fleet spec amend`), then one engineer round; `split` → fleet-board
   files the plan; `question` → `fleet questions add`, then the planner records `cases` once it is
   answered. The Reread replaces asking the owner for one more round. `fleet check reread <T>`
   tells you what the hook will say.
7. The round after a Reread fails too: merge what holds and file the rest, or split. Only now is
   it an owner question (`fleet rounds allow`), and `fleet.rework.hard_max` still holds.

The focused review and the review gate below are the reviewer's half of the joint check now;
do not run them again as a separate step.

**With `fleet.rework.gates` on (`engineering/references/verdict-tags.md`), this replaces the
review-then-tester order below.** When a PR opens, start the reviewer and the tester on the same
head at the same time. The reviewer is the `fleet-reviewer` agent type, never a general agent:
it starts at about 20k tokens with a short tool list, where `code-logic-reviewer` started at 56k
and 52 of its 53 runs compacted (2026-12-02). Its start file:
`$L start <T> --role reviewer --cwd <repo> --pr <n> --branch <b> --base <trunk> --head <sha>`; the
branch's changed files pick its stack packs, so a client-only diff gets the client pack. Prompt:
fleet folder, ticket, PR, branch, head sha and the start file path. Both record `fleet verdict <T> --role ... --head <sha>` with tagged findings. When both are in, the rework
brief carries both lists in one message, plus every open path-list item. The spawn hook refuses a
rework engineer while a verdict is missing or nothing blocks, and after `fleet.rework.hard_max`
failed rounds. A finding the tool marked follow-up is not argued back into the round: it goes on
the board after the run. A P1 from either check may send the PR back before the other finishes.

The moment **any** engineer reports "In Review · PR #n" **with a clean review** (below), that
PR is testable. If any slot is free, spawn tester on it right away:

**Review gate before the tester.** The engineer runs `codex review` on its own diff before
pushing (`engineering/engineer/skills/open-pr.md` §4.3b) and reports it in the handoff. Before you spawn a tester, read
that one line of the handoff:
- no review line, or the last pass has an open P1 → back to the same engineer lane (resume it
  or start a new one with the finding). No tester yet.
- the report says `needs PM scope call` → read the P1 and the engineer's scope argument in its
  ticket comment, and decide in a `PM SCOPE DECISION:` comment (`core/pm/skills/ruling.md`): fix
  it in this PR (back to the engineer), or file it as a follow-up with a reason. No tester until you have decided.
- a P2 marked "not applicable" with a reason you disagree with → post a `PM SCOPE DECISION:`
  saying it must be fixed, and send it back.
- the handoff shows no pass count for the brief's focused prompt, or a P2 left open without
  your sign-off → back to the engineer. No tester yet.
- the handoff says `OVER SIZE`, or `fleet size <PR>` exits 3 → do not spawn the tester. Send
  the ticket to the planner to split by outcome (the PR keeps the first outcome, the rest become
  tickets stacked on it), or put it to the owner as a question. Only the owner's yes goes to
  test as it is: `fleet size allow <T> --reason "<the owner's words>"`. With `fleet.size.enforce`
  on, the spawn hook refuses a first tester for such a PR anyway; a retest is never gated.
- otherwise, spawn the tester.

**Run the focused review yourself, before the tester starts.** On every PR of kind
`money-concurrency`, `schema` or `api`, and on any ticket touching privacy, auth or audit: check out
the pushed branch in a review worktree (`.claude/worktrees/pm-review-<pr>`, `git checkout
--detach origin/<branch>`) and run the brief's focused prompt in the background, with its
output going to a file: `codex review "…" > <tmp>/<TICKET>-pm-review.md 2>&1`. It takes about 5
minutes and needs no slot. **Read it only through `fleet findings <tmp>/<TICKET>-pm-review.md`**:
one count line and the findings, deduplicated. Never `cat`, `tail` or Read the file itself; it
holds every file the reviewer read. Exit 4 means the review did not finish (an error, a usage
limit, or a missing, empty or message-less file): run it again or on another executor, it is not a clean pass.
- A finding → back to the engineer before any tester is spawned. A browser pass on code that is
  about to change is wasted.
- Clean → spawn the tester. The tester's slot is the scarce one; the review needs no slot.
- A tester approval followed by a reviewer P1 at group time costs a dropped branch, a rebuild and
  a full extra round. (2026-11-09, one project: group review reopened 7 of 15 tickets after the
  tester had approved them.)
- Run it on a different executor from the engineer's. Two passes by the same model miss the
  same things.
- **Read the engineer's own open notes first.** Its handoff often lists "minor" or P3 notes.
  On these kinds, any note that touches totals, balances, permissions or data written is a
  must-fix before the tester starts, not a later follow-up.
(2026-10-30, one project: a price-confirm ticket took four test rounds. The tester approved
round 1, the group review then found a P1, and that P1 and the next two were all in the
engineer's own round-1 notes.)
(2026-10-27/28, one project: this review found a P1 or P2 the tester's blind pass had not
reached on 993, 1006, 1011 and 1035, among them a double refund, a commit with no carrier
request, and customer data in the logs.)

The group review (`core/pm/skills/merge-queue.md` §5) still runs. It should only find what comes from combining branches.
When it finds a per-PR defect, log it as a review escape (`log add --reason "review escape: …"`):
a run of escapes means the per-PR review isn't working.

```
$L start PROJ-134 --role tester --cwd <repo> --slot C --pr 212 --branch <b> --head <sha> --mode verify
Agent(description: "tester PROJ-134", subagent_type: "fleet-tester", model: "opus",
      run_in_background: true,
      prompt: "Fleet folder: <fleet>. Test PROJ-134, PR #212, branch <b>. Slot C. Read your start file at <path> first; it is your brief.")
```

A spec session is the same with `--mode spec` and no PR. The tester's start file never holds the
diff, the PR body or the engineer's notes; do not add them with `--extra` either.

Pick the tester's executor the same way as an engineer's (`core/pm/skills/spawn.md` §3 Executors). Today's default is
claude `opus` (`sonnet` for copy/i18n-only), so this is usually the `Agent` call above. If the
registry or a project override names a lane, start it with `fleet --role tester`.

- **Do not wait for its CI.** CI runs on the PR while the tester works. It only gates the merge
  queue (`core/pm/skills/merge-queue.md` §5).
- **Order:** oldest `In Review` first; a PR that unblocks other queued work or holds files
  another ticket needs jumps ahead.
- Send ticket id, PR, branch and slot. **Never paste the diff, the PR body or the engineer's
  notes into the brief** — the tester's first phase is blind on purpose.

**When the tester reports:**

- **Any report: run `fleet slot verify-clean <slot> --cwd <repo>` before you free the slot.** The
  report's teardown part is that command's one line, pasted. Exit 3 lists what was left: run
  `fleet slot release <slot> --cwd <repo>` (it refuses while a live process holds the slot's
  ports), and the slot stays taken until verify-clean passes. Run it again before you reuse a
  slot. (2026-11-20, one project: an engineer reported a slot clean that was not.)
- `APPROVED` → ticket is `Approved`, PR labelled. Queue it for `core/pm/skills/merge-queue.md` §5. Free the slot.
- With `fleet.trials.spec_first` on, a rework follows `core/pm/skills/spec-first.md` ("After a failed
  verify"): the failed cases come back as amended spec tests, and the brief is "turn it green".
- `REWORK` → ticket is `Rework`. You route it: it goes back through `core/pm/skills/pick.md` §2 like any pick, at its
  priority, to a **fresh engineer** on the same branch. Free the slot. A ticket sent to Rework
  twice → say so in the pick announcement and escalate the engineer to `opus`.
  - **Log the first finding the way the tester graded it:** `--in-list yes|no`, `--severity
    s1|s2|s3` and `--repeat yes|no` on the `verify_fail` row, from the tester's report line.
    A failure that came from your own ruling or brief is `--cause pm_ruling`.
  - **Every rework brief asks for the class, not the case.** Name the failure, then say: find
    every path, call site, state and entry point with the same shape, fix them all, and list
    each one checked in the handoff. The retest brief hands that list to the tester to try.
  - **Switch executor after one miss.** If a rework comes back and the same class fails again,
    the next round goes to a different, stronger executor. Don't give the same lane a third try.
  - **Rounds cap: `fleet.test_rounds_max` failed test rounds (default 2), and the tool enforces
    it.** `fleet rounds --ticket <T>` prints the count, the cap and whether one more round is
    allowed. At the cap the usage-pacer hook refuses the rework spawn (the owner can turn that
    off with `{state_home}/rework-cap-off`). This rule used to be text
    only ("cap at two reworks"), and in a real run the PM went past it: one ticket had 10 rework
    sessions (2026-11-20, one project). So:
    1. **Before round 2, write the rework ledger entry.** Find the step that let it through: was
       each finding in the ticket or the case list, or added later? Did the rework brief and the
       retest brief name the same cases? Which executors built and tested each round? Write the
       step, what it missed, and the change to its template, brief or rule. Apply changes inside
       the PM routine at once and propose the rest to the owner. `fleet retro` names these
       tickets too (`rework_rounds`, `ticket_cause_failures`); its findings go in the same
       ledger (`core/pm/skills/retro.md`).
    2. **At the cap, put the options to the owner** with that cause: merge what holds and file
       the rest as a follow-up (recommend this one), narrow the ticket, or one more round. Never
       mark "one more round" as the recommended option. Keep it open in `fleet questions`. Don't
       start another round on your own. With `fleet.rework.gates` on, no allowance passes
       `fleet.rework.hard_max`; only a split or a follow-up does.
    3. **Record the answer** with `fleet rounds allow <T> --reason "<the owner's words>"`. It is
       good for one rework spawn at the round it was given; it does not carry to a later round. A round that goes ahead fixes the design, not one more guard
       (one check computed from everything the result depends on, instead of a check per case),
       on a different, stronger executor.
  - **A tester finding outside the ticket is a scope decision, not a Rework.** If the ticket
    never asked for the behaviour, decide it yourself in a `PM SCOPE DECISION:` comment: add it
    to this ticket with a written rule for the whole class, or file a follow-up. Never send it
    back as one case to fix.
  - **The rework brief and the retest brief use the same written list of cases.** Write the
    list once, on the ticket, and point both briefs at it. With `fleet.trials.case_list` on,
    that list is the `CASE LIST:` comment.
  - **Closed retest, only when `fleet.trials.closed_retest` is on:** the retest brief names the
    failed case numbers and the list's regression row, and adds no checks. A new worry of yours
    becomes a case on a follow-up ticket (`engineering/references/case-list.md` §4).
  (2026-10-30, one project: three tickets went 2 to 4 rounds. Each round fixed only the one call
  site or state the tester named, and one lane missed the same class three times.)
- The tester stopped because the ticket text changed after the build → scope is your call.
  Decide, comment the decision on the ticket, then either re-test or send to Rework.

**Sweep and machine gate, before every spawn and after every report.** Run
`engineering/scripts/fleet-sweep.sh --repo <repo> --live <slots in use, e.g. A,C,F>`. It lists what dead
or finished sessions left running (servers on slot ports of slots not in use, processes in
removed worktrees or other slots' scratch dirs, Nx daemons, headless Chromium older than 3
hours or tied to a free slot), lists other projects' servers under "not ours" (never touched;
tell the owner once), and prints the machine gate from `fleet resources`.
- Leftovers → rerun with `--kill`, and say in one line what was stopped. Duplicate waits (the
  same `until`/`while` loop running more than once) are leftovers too; the newest copy is kept.
- **The machine gate** (`fleet resources`, also the `machine:` line of `fleet status`) measures
  memory the OS can still hand out, swap against RAM, load per core (CPU busy on Windows) and
  free disk, on macOS, Linux or Windows, against limits scaled to this machine (config
  `fleet.resources`). It names the biggest processes, says whose they are (`fleet` = inside a
  worktree) and what is safe to do about each. On macOS swap in use counts as tight at most:
  macOS grows swap files on demand and keeps old pages from apps open for days, so the kernel's
  memory-pressure level and the swap-out rate decide instead. (2026-10-31: a "swap nearly full"
  rule held every spawn for 3 hours while RAM was 58% free and nothing was paging out.) Levels:
  - **ok** → spawn as the slot rules allow, up to "room for N heavy".
  - **tight** → a heavy spawn (engineer or tester with a server, Jest or a browser) only while
    "room for N heavy" is at least 1; light work (scans, plans, reviews with no server) goes on.
  - **closed** → spawn nothing heavy, not even a tester. Let running sessions finish; re-check
    after each report.
  - **critical** → spawn nothing, and free memory now, in this order: sweep `--kill`; run every
    fix marked "(safe)" on a machine hog (they free memory without losing anyone's work, for
    example `watchman shutdown-server`); then tell the owner in one message what is still big and
    whose call it is (browsers, a VM's memory limit). If it is still critical after that, stop
    the newest heavy session's test run or server (not its worktree) and say so.
  - `run-lane` and the usage-pacer hook enforce the same gate: a lane is `deferred` and a Claude
    spawn is held. Don't route around it; the owner can switch it off with
    `~/.config/plane-fleet/resources-off`.
  - **Park a refused spawn, don't retry it by hand.** Save the brief to a file and run
    `fleet queue add --ticket <T> --role engineer|tester --slot <S> --brief <file>`. After each
    report, `fleet queue next --pop` prints the oldest item when the gate admits a heavy session
    (exit 3: not yet, exit 4: empty); spawn that one. (2026-11-20, one project: five refused
    spawns were retried by hand.)
  - **Read the whole machine, not only the fleet.** The worst hog is often not a fleet session.
    (2026-10-29: load 72 and 900 MB of swap left on a 32 GB Mac. watchman, the file watcher
    Jest uses, held 11 GB because its watch on the repo root covered every worktree's
    node_modules; lane churn made it re-crawl the tree 5,863 times. The old gate read one macOS
    number and was prose the PM skipped: four sessions were spawned at load 26 on 12 cores.)
  - **Keep watchers off the worktrees.** A `warning:` line means a file watcher (watchman,
    an indexer) is rooted over the worktree folder. Drop that watch now (`watchman watch-del
    <root>`). To stop it coming back, turn watchman off for Jest (`watchman: false` in the Jest
    config; briefs already pass `--no-watchman`) or keep worktrees outside the repo; that is a
    ticket for the repo, not a PM edit. **Never add the worktrees to `ignore_dirs` in a repo-root
    `.watchmanconfig`.** watchman then treats the repo root as the project for every worktree,
    ignores the worktrees, and Jest finds no tests: a pre-push hook passed green with three
    failing tests that way (2026-10-29).
- Size the fleet to the machine, not to the slot list: "room for N heavy" already counts what
  is running. A small laptop may run one heavy session; that is the gate working.
- **At most `fleet.max_heavy_sessions` heavy sessions at once (default 3)**, even when the gate
  shows room for more. A heavy session is an engineer or tester with servers and a test DB. The
  "room" figure comes from free memory and ignores swap that is already high, so it can say 2
  more while the machine is already paging. Count the live heavy sessions in `fleet status`
  before each heavy spawn; at the cap, wait for a report. No script enforces this yet.
  (2026-11-04, one project: the gate showed room for more while swap was already high.)
- **Put the load rules in every brief:** Jest at `--maxWorkers=<cap> --no-watchman`, where the
  cap is half the cores divided by `fleet.max_heavy_sessions`, at least 1 (12 cores and 3
  sessions give 2). An uncapped runner in every session takes all the cores each time. Server
  e2e at the worker count its config sets, and `<fleet> resources --wait` (give the full path of the fleet
  command) before starting Jest, Playwright or a server. It returns when the gate opens or
  after 4 minutes; a nonzero exit means wait again or report. No `uptime` arithmetic in
  briefs: core counts and OS differ. A pre-push hook runs its own
  Jest workers, so two sessions pushing at once is the usual spike.
  (2026-10-27/28: four heavy lanes plus two pre-push hooks drove a 12-core Mac to a load of 108.
  A group-fix engineer's local runs timed out and crashed at loads of 36 to 61, which cost hours.)
- A lane that died (timeout, ENOSPC) leaves its processes behind: sweep right after you
  clean its worktree. (2026-10-14: an Nx daemon from a dead Codex lane ran 3 hours, and a
  Playwright Chromium from another ran 4 hours; seven slots put 17 GB in swap, and swap on
  the system disk was half of why that disk hit 100%.)

**Slot rules that make parallel hold** (each learned from a real collision):

- Never assign the shared row. One slot, one live session. Reuse only after `fleet slot
  verify-clean <slot>` passes, never on the session's word alone.
- The session checks its slot is free before starting and stops if not. An occupied slot means a
  dead session leaked it: clean it (stop the process on the port, drop the slot DB, remove the
  worktree) before handing that slot out again.
- `NX_DAEMON=false` + a per-slot `NX_CACHE_DIRECTORY`. Separate ports and DBs are not enough:
  one slot's build restarted another slot's running API through the shared Nx daemon.
- A worktree needs its own real `node_modules` (`pnpm install --frozen-lockfile`) and its own
  built workspace libs. A worktree that resolves libraries through the main checkout tests the
  fix against the old compiled dependency.
- Each running slot is a server + client + Playwright on this machine. If the machine struggles
  (builds timing out, tests flaking), lower `parallel_workers` or take slots out of `fleet.slots` rather than
  adding retries.

---
