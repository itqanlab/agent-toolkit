# Changelog

Latest: https://agent-toolkit.itqanlab.com/s/plane-fleet/CHANGELOG.md

What changed in `plane-fleet`, newest version first. To see if a newer version exists, open the address above and compare its top version with the one installed.

## [5.2.0] - 2027-01-02

### Added
- `fleet flow accept <T> --text "<why>" --not-serious <numbers> --allowed-by <who>`: a small, harmless finding that was refused only because it names money, stock, data or access can become a follow-up. Each finding is named by its number. A P1 and a difference from the approved demo are refused as before. Why: a finding about a cut label on an invoice filter was refused for the word "invoice", and the only step left was another round.
- `fleet flow overrides [--since ISO]` lists every use: the finding, the reason, who allowed it and when. The PM names each one in the next report to the owner.

### Changed
- A refusal of `fleet flow accept` lists every finding with such a word, with its number and all the words that matched. Why: it named only the first one.

## [5.1.1] - 2026-12-31

### Fixed
- `fleet land` marks every waiting ticket whose commits were all inside the branch it merged, not only the ticket it was called for. One that had passed its own check also moves on the board. One that had not is named on the screen, and its board ticket stays for the PM to look at. Why: a ticket that failed its check was repaired in a second ticket's branch and landed with it, and `fleet flow show` still asked the PM about it.

## [5.1.0] - 2026-12-30

### Added
- Each lane watches its own test browsers. Every 12 seconds it writes their number and memory to `{state_home}/browsers.jsonl`, and the peak to the lane's `result.json`. When the lane ends, the browsers it left open are ended. Why: one component test run can take 14 GB. Three at once filled a 32 GB machine and it restarted, and no log said which session it was.
- When memory runs out, the lane with the most browser memory ends its own browsers after three looks in a row. At critical memory that lane stops after two, and starts again with the same model on the same work: a stop for memory is no failed session. After three stops in one step the PM is asked. Only a process that the lane saw itself, with the same start time, is ever ended. `fleet.browsers.end_on_low_memory: false` ends nothing for memory, neither the browsers nor the lane, and writes down when a limit would have acted. Browsers left open at the end of a lane are ended either way. `fleet browsers report [hours]` gives the lowest free memory, the largest lane and both counts. Why: the machine check stops new sessions, but nothing watched a browser that was already open.
- `fleet browsers turn -- <command>` runs one browser test at a time on the whole machine. It exits 75 and says NOT A FAILED TEST when the browser was ended for memory. The standing brief tells every session to use it. A project's push hook has to call it too, or keep a turn of its own.
- `fleet browsers` lists the browsers of the running lanes and the last ones that were ended.
- Not covered yet: two browsers in one lane are counted (`most_at_once`) but not ended, because one of them may be in the middle of a test. On Windows the turn works and the watching does not.

## [5.0.13] - 2026-12-30

### Fixed
- `fleet flow accept`: a refusal names the word that matched and says that it is a word match. What it refuses is the same. Why: a finding about a developer's guard was refused as "money, stock, data or access" because its example was an invoice, and nobody could see that from the message.
- `fleet flow wait`: a session that started a process in the last 25 minutes is no longer reported as quiet. Why: some CLIs write no event while an earlier command, such as a web server, stays open. A tester was reported while it worked, two minutes before it finished.
- `fleet flow` says when a session does not run on the model pinned for it, and why: in the ticket's log, as the event `pin_not_used`, and at `flow start` when two roles are pinned to the same model. Why: the tester never takes the reviewer's model while another one has budget, so four tickets with equal pins got another tester without a word, and it looked like a lost setting.
- A fix that was cut off before its push only has to push. Why: the next session was measured from the commit it started on, so finished work was sent back as "no new commit since the check", up to three times.

### Changed
- The dispatcher reads the project's settings again on each round. Why: a changed `fleet.flow.parallel` had no effect until somebody restarted it by hand. A settings file that is half written or gone keeps the old values.

## [5.0.12] - 2026-12-28

### Fixed
- `fleet selftest` can no longer start a real dispatcher. Why: a new case of 5.0.11 called `flow wait` with queued test tickets. That started the real dispatcher in the test's folder, which ran a paid review session for a made-up ticket, tried to move that ticket on the board, and stayed alive after the test had passed.

## [5.0.11] - 2026-12-28

### Fixed
- `fleet flow wait` and `fleet flow show` print an `intake:` line when no `fleet intake` pass ran for 24 hours and the project has a Sentry block or another feed. The PM's role says what to do with it. Why: the step stood in the old chain's rules only, so the one-owner flow never read the errors. In one project nobody had read them for five weeks.

## [5.0.10] - 2026-12-28

### Fixed
- `fleet land`: when a push, gate or build is red once and passes the second time, the event and the screen name the test that failed. The first log stays beside the second one, as `land-push-first.log`. Why: the second try wrote over the log, and the event kept only its end. Three pushes were red once, and nobody could say which test it was.

## [5.0.9] - 2026-12-28

### Changed
- One-owner flow: the tester's answer has an `APP` line: used, not needed and why, or not started and why. An answer without the line, or one that says not started, is no finished check: another tester starts over, and what the first one found still goes to the fix. When no tester can start the app, the PM is asked. Why: a check counted although its tester had never opened the app.

### Fixed
- One-owner flow: every brief with a slot prints the slot's ports and database. Why: they come from two files, the project's config and the user's own project file. Two testers read only the second, did not find their slot there and skipped the app.

## [5.0.8] - 2026-12-28

### Changed
- One-owner flow: the brief of a fix holds the PM's ruling and says that every point of it is part of the round. The recheck looks at those points too. Why: the brief spoke of the findings only, and rows that a ruling had added were left out.
- One-owner flow: the briefs of the builder and both checkers say how to run a single test file, with the option that Jest 30 takes. Why: the old option is ignored, so the whole suite ran, seven times in three days.

### Fixed
- A lane is no longer counted as rate limited because of the runner's own note. That note quotes the commands a lane left running, and one of them held the words `--no-rate-limit`.

## [5.0.7] - 2026-12-27

### Fixed
- One-owner flow: a builder no longer removes the ticket's worktree and local branch after its push. The briefs say that both stay, and the engineer's role, card and `open-pr` step name the exception. Why: two builders followed the clean-up step of their role file, and the flow then crashed on the folder that was gone.
- One-owner flow: a worktree that is gone anyway no longer crashes the ticket. Pushed work counts as finished, commits that were not pushed are picked up again from the local branch, and the next session gets a new worktree.

## [5.0.6] - 2026-12-24

### Changed
- When a lane ends, for any reason, the runner stops what it left running in its own worktree and names it in `result.json` (`stoppedLeftovers`). In the main checkout, or in a worktree that another lane works in, it still only lists. Why: a checker ran out of quota, its API and web servers stayed up, and the next model was refused the slot until someone stopped them by hand.

### Fixed
- An Antigravity lane that ends on its quota says `out of quota` and the reset time, not `no final message from the executor`.
- A fleet script with a long path is no longer listed as something the lane left behind.

## [5.0.5] - 2026-12-24

### Changed
- `fleet land`: the report of a red build, gate or push starts with the lines of the whole log that name a failure, and says where the log is (`land-push.log` is kept now too). Why: a push hook ran 13 suites, the failing one was not the last to print, and the report held 1,630 passed tests and not the name of the one that failed.

## [5.0.4] - 2026-12-24

### Added
- `executors.claude.level_effort`: the effort of a Claude lane by level, for lanes without `--effort`. Why: a lane took the user's own default, so picking a higher effort in one session made every new worker slower and dearer.

## [5.0.3] - 2026-12-23

### Added
- `fleet.flow.build_cmd`: `fleet land` runs it before every merge, also when nothing had to be merged in. Name the production build that the deploy makes. Why: with CI skipped nothing built the client before the merge, one style file was 943 bytes over its limit, and the dev environment stayed on the commit before.
- `deploy.environments[].status`: a command that `fleet deploy` asks while it waits. When the platform says the build failed, the wait ends and the reason is printed. Why: that build had failed after 3 minutes, and the landing waited 15 and could not say why.

### Changed
- After a failed deploy `fleet land` refuses the next ticket until the environment serves the merged commit. `--fixes-trunk` lands the repair. Before, the message said so and nothing held it.

## [5.0.2] - 2026-12-23

### Changed
- Missing demo pictures stop a ticket before its two checkers start, with the reason `demo`. They no longer count as a failed check, and `fleet flow accept` answers with what to do. Why: a ticket that both checkers had passed was reported as failed twice, with a new design asked for.

### Fixed
- `Demo: none` in a ticket is final. Before, the demo gate read on into the old work pack, found the parent ticket's demo there and blocked the ticket.
- The builder's brief and the gate find the demo in the same way. Before, a demo that only the work pack named blocked the check without the builder ever hearing of it.

## [5.0.1] - 2026-12-23

### Added
- `fleet land`: when the gate or the push hook fails, the message names the files in its output that came in with the trunk and are not in the ticket's diff, with the commit that changed each one last. Why: a ticket went back to its owner for two lines of the ticket that had landed before it.

### Changed
- A tester that needs a busy machine loads at most a quarter of the cores, for a few minutes, and each load process has its own time limit. Why: one test ran 12 of them, load went to 260 on 12 cores and no other session could start.

### Fixed
- A check, a fix and a landing read the ticket from Plane again when its saved text is gone, and a step that stopped goes on as that step. Why: the PM deletes the text when the ticket changed, only the first steps wrote it back, and a finished branch died in its check.
- `fleet land` runs the gate and the push hook without the Nx daemon. Why: one stayed for 38 minutes at 70% of a core after the landing was done.

## [5.0.0] - 2026-12-23

### Breaking
- The default way to work a ticket is one owner from start to finish, not the chain of planner, spec tester, engineer, pre-review, tester and reviewer. `core/pm/role.md` is new and short. Tickets already in the chain finish with `core/pm/chain.md` (the old role file), or move over with `fleet flow start <T> --branch <branch> --from check`.
- `fleet pm` starts a small session of its own: only the PM's role, a short tool list and the Plane server. A PM that needs another MCP server or a skill gets it through `fleet.pm.args`.
- `fleet.pm.autocompact` defaults to 200k (was 150k). Remove a 150k you set by hand.
- No config, brief or doc names a model version. A candidate is an executor and a level (`{"executor": "codex", "level": "strong"}`), and the registry's `models`, `default_model` and price lists are gone. An entry that names a model still works while the CLI offers it; move it to a level.

### Added
- `fleet models`: asks each CLI what it offers this account now, reads public list prices and release dates (models.dev), and turns a level (`top`, `strong`, `light`, `cheap`) into a model when it is needed. A retired model is never picked; one whose lane failed because the model is not there is left out for a day; the list is asked again every 6 hours. `--model strong` works on a lane. Why: hand-written lists started pipelines on models that did not exist, more than once.
- `fleet flow start|wait|show|decide|accept|stop|stats`: a script carries each ticket through attack, build, check, fix and passed. It picks the model per step, moves to the next one on a budget stop, a rate limit or a crash, waits when the machine or the slots are full, and survives a restart. Nobody checks work of their own model. It wakes the PM only for a real question, a second failed check, or three failed tries. Faults of other tickets that an owner or a checker sees never stop the ticket: the PM gets them as a list to file when it passes. A branch that an earlier worktree still holds is worked there, with whatever was not committed. An Antigravity session that hits its quota ends within a minute, and only that quota pool waits, for as long as the provider says. `fleet flow wait` reports a session that has sent nothing for 25 minutes. A lane script that crashes takes its agent down with it, and a crash is never reported as a budget wait. A start that the machine gate refuses is no longer logged as a running session (47 of them had shut the gate on an idle machine), and `fleet flow wait` reports a ticket that could not start for 10 minutes, for the machine or for budget, also when it is one half of a check that waits. A session that runs out of time with work done goes on once with the same model. The answer to a builder's question goes back to the builder, `fleet flow decide` also works on a queued ticket, and a restarted ticket keeps its earlier sessions and time. `fleet flow stop` takes several tickets, `fleet flow start <T> --first` goes ahead of the queue, and `fleet budget backoff EXE --minutes 0` lifts a hold. Why: on one project 36 tickets built by one owner took a median of 5 sessions and 2.5 h over 1,000 lines, 32 in the chain 11 sessions and 11.8 h. The tickets were not matched, so `fleet flow stats` keeps measuring.
- The owner's list: a file with one ticket id per line. The dispatcher starts tickets in that order, after what blocks the others and work already begun. `fleet flow show` says how much of it has landed.
- Faults that lanes find on the way are tagged `[now]` or `[later]`. Only `[now]` becomes a ticket. The rest is kept and shown by `fleet flow found`. The same line named by the builder and both checkers counts once. Why: 12 tickets handed over 54 such lines in one night, and each was to be filed.
- `fleet flow stats` counts landed tickets per day.
- `fleet flow accept`: small open findings become follow-ups and the ticket passes. Refused for a P1, a demo difference, and money, stock, data or access.
- `fleet land <T>`: merges one passed ticket at exactly the checked commit, after merging the trunk in and running the gate. A conflict or a red gate goes back to the owner. When the trunk's full test run is red nothing lands but its repair. With `fleet.flow.land_on_known_red`, which only the owner switches on, a red run whose failures all have tickets (`fleet land known-red <RUN> --tickets ...`) does not hold the others; a newer red run does. Never into a production branch. On the same project 56% of a ticket's hours were spent waiting for a group merge.
- `fleet pm serve`: with nobody there, a script waits and each event gets a fresh PM that answers and ends.
- Claude runs as a lane like the other CLIs (`fleet claude --model ...`), on the user's own login. A lane starts at about 19k tokens instead of 63k.
- Prices are read live, so a new model is priced the day it ships. Before this more than half of the spend was reported as zero.
- Config: `fleet.flow`, `fleet.pm.model|args|serve_hours`, `fleet.joint_check.demo_pairs`.

### Changed
- A ticket that names an approved demo cannot pass a joint check without demo and built picture pairs. The rule was text since 4.7.0: 18 tickets named a demo in five days and none had a pair.
- A check goes to another vendor than the builder when one has budget. When every configured checker is out, the strongest other model with budget takes it (`top` of the builder's own vendor, if that is all there is). The builder's own model still never checks its work. Why: three built tickets stood for two hours because the only vendor with budget had built them.
- One more round after the cap is the PM's ruling, not a question to the owner. The fleet does not stop for it.

### Fixed
- `fleet land` runs a red gate or a refused push once more before it sends the ticket back, and `--again` lands a ticket whose send-back was not about its code. Why: a push hook ran out of time at load 36, four minutes after the same gate had passed, and a finished ticket went back to a model.
- `fleet land` stops when the worktree holds commits that were never pushed and checked.
- Builders push once and let the repo's hook run its checks, and nobody runs a whole test suite inside a session. Why: sessions ran the same gate twice per push, and 20 to 45 minutes of suite per ticket. The trunk's own run covers the rest. Leave `fleet.flow.gate_cmd` out when the push hook runs the same command.
- The compaction hook told any session that mentioned the PM's files that it was the PM. It now acts only in a session started by `fleet pm`, or one that did a PM's work.
- An Antigravity lane started from a second checkout of the toolkit was refused because its guard was linked to the first. The guard's content is compared now, not its path.
- A lane's budget check reads the pool of the model it will run on, not the executor's first pool.
- `fleet-sweep.sh --caches` left the Jest cache alone for as long as a hung Jest process existed. One that lost its parent and sat idle for six hours no longer counts as running. Two of them had kept a cache growing to 43 GB.

## [4.7.3] - 2026-12-23

### Fixed
- A branch that passed its check and then fell behind develop could not land: the engineer gate refused the merge round with "nothing blocking at head". It now lets one engineer in to merge develop when being behind is the only thing in the way (2026-12-13: HLMNA-2048).

## [4.7.2] - 2026-12-23

### Changed
- Testers write a ticket's tests at the layer of its change, from the repo's test rules (the QA or test strategy doc its CLAUDE.md names): rules in unit tests, money, stock, permissions and tenancy in server tests, one component in a component test. When the rules keep the browser for business journeys, a ticket adds no browser spec and edits a journey only when it changes that process. Browser grids come from the rules too, not every locale and width by default; the case-list example is one language at one width with a phone row (`case-list.md`, `spec.md`, `review-and-test.md`).
- Joint-check cases go into the feature's spec file, recorded with `fleet spec amend`, never into a new file named after the ticket or the round. The tester's card says the same. Measured on one project on 2026-12-06: 2,725 browser tests and 211 test-minutes, 43% of it a test repeated per language, 327 of 345 files citing a ticket, and about 10 new e2e files a day that were never merged back.

## [4.7.1] - 2026-12-23

### Added
- `fleet deploy <env> --sha <sha> [--cwd DIR] [--timeout 900] [--no-trigger] [--json]`. With CI skipped, a merge into the trunk deploys nothing by itself, and the PM ran the dev deploy, polled health for the merged commit and checked the web URL by hand after every merge. The command runs the env's `trigger`, polls `health` every 15 s until it reports the sha, then checks `url` and `health` return 200. One line per stage, then `DEPLOYED` or `FAILED`. Exit 0 deployed, 1 failed, 3 refused.
- Config: `deploy.environments[].trigger` (a shell command, `{sha}` becomes the full sha; it reads its own secrets) and `health_commit_field` (default tries `commit`, `version.commit`, `gitSha`). The per-user override may hold an env's trigger; its environments merge by name.
- `fleet.deploy_blocked`: envs the command refuses with exit 3, for an owner rule such as no prod deploy.
- Secret-looking values in the trigger's output (token, secret, password, key, bearer) are masked; its exit code is printed.

## [4.7.0] - 2026-12-17

### Added
- The approved demo is the acceptance test for a UI ticket built from one. The rules live in one place, `engineering/references/demo-acceptance.md`, and each role points to its section. The planner names the demo file and case ids, each checked against the demo itself, writes "build to the demo" and never "move", and the demo is committed in the repo before the ticket starts (`write-ticket.md`, the work pack's new `Demo:` line). The engineer captures each case at the target widths before any code, maps every piece to the UI kit, and ships `demo-compare/<case>-demo.png` and `<case>-built.png` pairs with every difference fixed or waived by a ruling. The tester opens the running screen and compares it with the demo case itself, and the reviewer checks the template uses the pieces the case shows. The PM merges only after an image-capable check of the pairs and a look of its own, checks pieces split from one screen together before any merges, and reports `demo` findings at the final check next to the rounds.
- A new finding tag, `demo`: a visible difference from the approved demo that no ruling waives. A P2 `demo` blocks. `fleet verdict`, `fleet prereview` and `fleet check merge` accept it. Brief checklist item 25 covers the same class.

Why: seen on one project, 16 Dec. Eight drawer areas merged that did not match the owner-approved demos. The tickets were framed as moves of old screens, the demo was only a reference link, the final tester and the reviewer checked diffs and behaviour only, briefs for split tickets never named the demo, nobody put screenshots next to the demo, split pieces of one screen were checked alone, and the demo file was not in the repo.

## [4.6.26] - 2026-12-16

### Fixed
- A lane whose runner was killed before it wrote its end (reboot, kill -9, closed terminal) stayed "running" forever, and `fleet status` listed it as `PROCESS GONE` on every call. Status now writes the lane's end as `died` the first time it sees the process gone, and lists it once under ended lanes. Seen on one project, 16 Dec: 13 such rows, some 71 hours old, had to be cleared by hand.

## [4.6.25] - 2026-12-16

### Added
- The standing brief now has engineers run the e2e specs their change can break before the last push: grep the e2e folders for every changed string, translation key, route, test id and API path, run only those specs, fix stale ones in a `test(...)` commit, and report the counts. Seen on one project, 15 Dec: with CI skipped on ticket and group PRs, 21 server suites and five groups of client specs broke unseen and were all found at release.

## [4.6.24] - 2026-12-13

### Fixed
- `fleet status` and every gate check waited 20 seconds on a Jest cache too big to measure in that time. The size was read with `du` and a 20 second limit, and a timeout was never remembered, so the next call paid it again. The walk now runs in the background, one at a time, and the caller gets the last known size at once. An oversized cache is now reported; before, it was the one case that stayed silent. Measured on one project: the status took 25 to 30 seconds, which the PM also waited after every context compaction (82 times in 9 days).

## [4.6.23] - 2026-12-05

### Fixed
- `fleet spec green` now refuses a HEAD that is behind its base (the PR's base, or the trunk for a joint-check branch), the same check the tester gate makes. Before, a fix round could record green, push, and only find out at the tester gate a round later. build.md says every round, fix and prereview rounds included, ends with the merge, the spec run, spec green, pre-push and push. Seen on 2026-12-05: 1862 and 1864 each lost a round this way.

## [4.6.22] - 2026-12-05

### Added
- Light joint check for small UI-only tickets (owner, 2026-12-05). When `fleet.joint_check.light_ui` is on (or `{state_home}/light-ui-joint-on` exists), a ticket whose diff touches only client paths, with nothing on the server, the data, a contract, permissions, money, audit or tenancy, and whose prereview at that head is a real clean run, passes on the tester alone. `fleet check merge` puts the prereview in the reviewer's place and names it in the report. Every other ticket keeps both halves. Measured that day: 70% of tickets failed their first joint check and each extra round cost about 2 hours.

### Fixed
- `leftovers` (4.6.21) listed other live lanes' processes. Lanes are detached, so their run-lane's parent is pid 1 and a lane started later looked orphaned. A chain that passes through any run-lane or fleet script now belongs to that lane. Seen on g21-text: 44 pids, including the live 1829 joint check and three spec testers.

## [4.6.21] - 2026-12-05

### Added
- At the end of every lane, run-lane lists processes the lane left running: started during the lane, orphaned (their parent chain reaches pid 1), with a working directory inside the lane's folders. They go in `result.json` as `leftovers` and a line in stderr.log. Nothing is killed. Seen on 2026-12-05: the timed-out e1-1862 left its API server and nx serve holding slot D, and the next lane on that slot was refused.

## [4.6.20] - 2026-12-05

### Fixed
- A lane that is still writing events when its timeout hits gets more time instead of being killed: up to two 30-minute extensions (`FLEET_LANE_EXTEND_SEC`, `FLEET_LANE_EXTEND_MAX`), only while its last output is under 10 minutes old (`FLEET_LANE_ACTIVE_SEC`). A quiet lane still ends on time. Each extension is noted in stderr.log, and `result.json` records `timeoutExtensions`. Seen on 2026-12-05: e1-1862 was killed during its final spec run and e2-1864 during pre-push, both after long waits on the shared heavy-job locks.

## [4.6.19] - 2026-12-05

### Fixed
- An amend lane that leads straight into a joint check merges develop in first when the branch is behind it, then records green at the final head. The tester gate refuses a head behind its base or with an older green, so a stale amend needed a second lane. Seen on HLMNA-1829 after group 20 merged.

## [4.6.18] - 2026-12-05

### Fixed
- The joint-check tester writes its extra cases in a new test file, never in a file the ticket's spec record locks. An edit to a locked file refused the next joint check until a spec amend recorded it. Same class as 4.6.16, from the tester's side. Seen on HLMNA-1829: joint 1 added five cases to the locked e2e spec.

## [4.6.17] - 2026-12-05

### Fixed
- The spec tester puts a named expect on each object the ticket's own migration creates (a table, a catalog key, a system tag) before seeding or querying it. The case then fails on an assertion before the build instead of dying in setup, which `fleet spec mark` refuses. The spec skill also says to assert an error envelope before reading it and to send the bearer token on `page.request` calls. The setup refusal message points to this. Seen on HLMNA-1830: five cases died in setup.

## [4.6.16] - 2026-12-05

### Fixed
- A class round puts its row tests in a new test file, not in the spec files the tester wrote. Those files are locked, so an edit there refused the joint check and cost a spec amend round. A row that needs a spec file changed (a fixture, a case a ruling changed) is reported as `SPEC` and goes to a spec amend. Seen on HLMNA-1829: the class round changed three spec files.

## [4.6.15] - 2026-12-05

### Fixed
- A test lock now wins over "a test per case". When a ticket or work pack locks the tests ("no new tests", "unpark the parked cases only"), the spec tester maps each case to an existing test or to a numbered evidence check (`V1`, `V2` ...). A PM start note asking for a test per case no longer lifts the lock or turns into a scope question. Seen on HLMNA-1862: seven locked tests, a start note asking for 28.
- The joint tester treats each `V` evidence check in the `SPEC:` comment as a case. A check with no evidence at the head fails like a red test, so the cases a lock leaves to evidence are still proven.

## [4.6.14] - 2026-12-05

### Fixed
- Any `<area>/group-<date>-<n>` branch now counts as a group branch, as the 4.x note already said. The check only knew `kernel/group`, so `build/group-…` PRs got a false "ticket PR out of draft" warning in `fleet status`. Cost and retro also counted them as ticket PRs, and the idle check from 4.6.13 did not skip their tickets. Seen on group 20 (#1755).

## [4.6.13] - 2026-12-05

### Added
- `fleet status` shows an `IDLE after lane end` line: a ticket whose last lane ended over 15 minutes ago with nothing started since. It skips tickets whose latest joint check passed and tickets on a qa-approved or group PR, since those wait on CI. On 2026-12-05 the HLMNA-1829 spec amend finished green and sat 30 minutes, because the PM's waiter was armed on another lane.

## [4.6.12] - 2026-12-05

### Changed
- The joint check after a failed joint check no longer needs a prereview. The prereview gate passes a new head on its own once the ticket has a REWORK joint row, because the recheck reads the failed report and checks those items itself. A prereview the engineer did run at that head still decides. On 2026-12-05 the PM waived it by hand three times for this reason (HLMNA-1850 twice, HLMNA-1860).

## [4.6.11] - 2026-12-05

### Added
- `fleet check stats [--since DAY] [--json]` counts the joint-check numbers from the logs, so the PM stops keeping them by hand. It gives:
  - the first-pass rate, from each ticket's first joint check;
  - each reviewer and tester model's misses, meaning heads where it passed and the other half blocked;
  - the prereview: what it caught, what it passed that the joint check then failed, and fix rounds after a blocking prereview that still failed.
  On 2026-12-05 the PM's hand count drifted from 8/25 to 8/26, and mistral passed HLMNA-1860 item 5 after checking one screen of several. Neither showed anywhere.

## [4.6.10] - 2026-12-05

### Fixed
- An engineer or tester lane that ended with edits never committed looked clean: the lane only counted unpushed commits. The lane now also checks every worktree of its ticket and prints `UNCOMMITTED <branch>: N changed file(s) in <worktree>` with `uncommitted` in result.json, so the PM saves the work before anything resets the worktree (HLMNA-1850 e5 ended BLOCKED with 11 files of prereview fixes uncommitted).

## [4.6.9] - 2026-12-05

### Fixed
- `fleet check merge` refused a ticket when the tester pushed its own tests after its PASS, because the tester verdict sat on the older head. The tester verdict now carries to the new head when every file changed since is a test file, the old head is an ancestor, and the reviewer has a verdict at the new head. The joint report says the verdict was carried. Code changes after the verdict still need a new tester run (HLMNA-1861 at 7c104f125).

## [4.6.8] - 2026-12-05

### Added

- `fleet ruling <T> --text "..." --source <comment id>` records a ruling in the ticket's pack
  folder (rulings.md). Every start file now carries those rulings under the work pack, plus a line
  telling the agent that comments after the WORK PACK comment are part of the ticket. HLMNA-1865
  failed its joint check on a scope ruling that lived only in a Plane comment. No start file had
  it, so the engineer, the prereview and the reviewer missed it; only the tester found it.
- PM role: record every ruling on a packed ticket with `fleet ruling`.

## [4.6.7] - 2026-12-05

### Added

- run-lane prints `SPEC STALE` when an engineer lane completes with its branch pushed but the
  spec green record is missing or at an older head. HLMNA-1861's engineer pushed fa6b25a50 with
  the record still at 7dc7402f6, and the tester gate refused the joint check. The PM now sees
  it when the lane ends, while the engineer's worktree is still there to rerun the spec.

## [4.6.6] - 2026-12-05

### Fixed

- `fleet spec check` finds the pushed branch in the joint-check flow, as the tester gate does.
  It said "no open PR names the ticket yet" for every joint ticket. It now reports the real
  state (HLMNA-1848 and HLMNA-1865 ready, HLMNA-1850 behind develop with no green record).

## [4.6.5] - 2026-12-05

### Fixed

- run-lane no longer records a prereview's report as a reviewer verdict. The first Ollama
  prereview (deepseek, HLMNA-1865 at 118d9e09a) printed `fleet verdict ... --pass` lines, and the
  auto-record hook wrote a joint-check reviewer PASS from them. The prereview sets
  FLEET_PREREVIEW=1 and run-lane also reads `Mode: prereview` in the brief. The brief now also
  says not to print verdict commands. The two rows were moved to the removed log.

## [4.6.4] - 2026-12-05

### Changed

- The prereview gate lets a class round through. A head with no prereview of its own passes when
  an earlier head was a CLASS run (it also works out CLASS for rows logged before 4.6.0). A run at
  the new head still decides if someone made one. The PM no longer waives by hand after a class
  round (HLMNA-1848 at 3e684499d passes on its CLASS row at 0e141c125).

## [4.6.3] - 2026-12-05

### Changed

- The prereview chain tries Ollama (deepseek-v4-pro, then mistral-large-4) after Neon and
  before Codex. It is read-only work, Codex is the scarce engineer budget, and the engineers are
  mostly on Codex, so a different family reads their code. With Neon on hold, every prereview
  this morning ran on Codex.

## [4.6.2] - 2026-12-05

### Fixed

- The unpushed flag also covers a deferred lane (4.6.1 checked only completed, failed and
  timeout). sa2-1850 stopped on provider capacity with 4 local commits and 2 edited specs, and its
  result said nothing.

## [4.6.1] - 2026-12-05

### Added

- run-lane flags work an engineer or tester lane left unpushed. When the lane ends, each local
  branch naming the ticket that is ahead of origin goes into result.json as `unpushed`, and the
  summary prints an `UNPUSHED` line with the branch and head. HLMNA-1850's engineer ended
  BLOCKED with gate-green commit 7e1e461dc never pushed, and nothing in the result said so.

## [4.6.0] - 2026-12-05

### Added

- Prereview class signal. A run that still blocks after a fix round was pushed (an earlier
  finished run at another head blocked too) prints a `CLASS` line and records `class_signal`.
  The engineer then reports `CAP · CLASS` and stops, and the PM sends one round that lists every
  place or state the rule must hold in, with a test per row, then the joint check. On this
  morning's log it flags HLMNA-1865 and HLMNA-1848 at their second run; both had gone on to find
  one new line per run.

### Changed

- The engineer never runs a third prereview (HLMNA-1865 ran four).

## [4.5.11] - 2026-12-05

### Fixed

- A spec amend that only corrects existing cases has no red run, so `--report` refused it and
  HLMNA-1861's 4 corrections went unrecorded, which would read as engineer edits at the next
  tester gate. The refusal now names `--no-report "correction: ..."`, and the tester's spec skill
  says to record corrections that way.

## [4.5.10] - 2026-12-05

### Fixed

- The rework gate and the spec-first gate could wait on each other: the tester refused a branch
  behind develop, and the engineer who would merge develop was refused for want of a tester
  verdict. When the tester gate's only reason is "behind", an engineer merge round may start.
- `fleet verdict` refuses to record a head that only a prereview checked (no lane of that role
  spawned on the ticket since the prereview), unless it is a PM `--ruling`. A prereview line
  recorded as a reviewer verdict counted as a rework round and blocked HLMNA-1865's next engineer.

## [4.5.9] - 2026-12-05

### Fixed

- `fleet spec mark` and `amend` refuse a `--sha` that does not hold every spec file. The sha is
  the base the spec-first gate diffs from; HLMNA-1865's local helper spec was recorded at the
  pushed head, so once the engineer pushed it the gate refused the tester as "the engineer
  changed spec files". The tester's spec skill now says to record a local spec at its local commit.

## [4.5.8] - 2026-12-05

### Fixed

- run-lane's own machine gate, asked before the agent starts, did not say which lane it was. The
  run-lane process is alive while it asks, so since 4.5.5 an older spawn row of the same ticket and
  role counted the lane itself. HLMNA-1850's finisher deferred twice at a real room of 1. The gate
  call now carries FLEET_LANE.

## [4.5.7] - 2026-12-05

### Fixed

- 4.5.5 made a lane count itself: a live lane counts on its process, and the self-exclusion
  skipped only one spawn row of the caller's ticket and role, so an older row of the same pair
  counted the caller. HLMNA-1861's spec amend lane deferred itself at load 5 of 12. A lane now
  leaves out every row of its own ticket and role.

## [4.5.6] - 2026-12-05

### Changed

- Engineer open-pr: a prereview blocking line in a spec file the tester wrote goes to a spec
  amend through the PM (`SPEC` in the handoff), and the rerun after it does not count toward the
  two-run cap. From HLMNA-1861, whose four lines were all in its spec files.

## [4.5.5] - 2026-12-05

### Fixed

- The machine gate's running count dropped a live lane when the PM logged a `decision` row (a
  model override) after its spawn: any later row ended the spawn. Decision and deferred rows are
  notes now, not ends. For a lane, the process decides: a live run-lane counts as running even
  after a result row, and once however many spawn rows its ticket and role have. hlmna-sys showed
  "3 running" with five lanes live at load 17 of 12.

## [4.5.4] - 2026-12-05

### Fixed

- The rework hard limit counted one round twice when the reviewer recorded a short sha and the
  tester the full one. HLMNA-1861 had two failed rounds and was refused as if it had three. Five
  hlmna-sys tickets were over-counted by one (1811, 1825, 1831, 1842, 1861). `rounds_done` now
  joins a short and a full sha of one commit, as `head_verdicts` already did.

## [4.5.3] - 2026-12-05

### Changed

- The tester's spec skill covers a unit spec for a module that does not exist yet: commit it on
  the local branch, do not push (the import fails the pre-push hook), record with
  `--no-report "unit-only: N cases, local <sha>"`, keep the local branch. The engineer pushes the
  spec with the module. From HLMNA-1865.

## [4.5.2] - 2026-12-05

### Fixed

- An antigravity lane ends once agy writes its result event. agy sometimes stays alive after it
  (s-1865: "interrupted" at 455 s, still running at 677 s when the PM killed it). After a 60 s
  grace (`FLEET_AGY_RESULT_GRACE_SEC`) the lane ends the process and writes result.json from the
  result it already has.
- A quota error inside agy's result event (`result.status: ERROR`, "Individual quota reached")
  now sets the executor's budget backoff. Before, only top-level error fields were read, so a
  Neon quota never held the executor on its own.

## [4.5.1] - 2026-12-05

### Fixed

- `fleet prereview run` skips an executor that is on a budget hold or disabled, instead of
  starting a lane on it. With Neon on a 429 hold, the first lane would hang until its 40 minute
  timeout before Codex was tried.

## [4.5.0] - 2026-12-05

### Changed

- `fleet spec mark` and `fleet spec amend` need the red run's JSON report (`--report`, Jest
  `--json` or Playwright `--reporter=json`), or `--no-report "<why>"` for unit-only planned files.
  They refuse a report with no failing test, and refuse when any red test failed in its setup (a
  Prisma error such as P2002, a beforeEach or beforeAll hook, a module that does not load) instead
  of on an assertion. 2026-12-05, HLMNA-1860a: 9 of 29 spec reds died on a seed collision and
  stopped the engineer with a spec dispute.
- The tester's spec skill shows the report flags in the mark and amend commands.

## [4.4.0] - 2026-12-05

### Changed

- `fleet pick` fails over for every role. When the first choice is held (quota, 429, backoff),
  testers, reviewers and planners now move to the next candidate with budget, then to the role's
  fallback, the way engineers and scanners already did. An owner pin moves too unless it says
  `"strict": true`. `selection.wait_roles` lists any role that should wait instead;
  `portable_roles` is retired. On 2026-12-05 Gemini hit its quota and spec, review and planner
  work sat waiting for a routing decision for about 3.5 hours of reset.
- PM role: a routing note that sends a role to one provider is a preference. When that provider
  is out, take the next pick and keep going; never park work or ask because one provider is out.

### Added

- `executors.<exe>.disabled: true` (or `selection.disabled_executors`) takes an executor out of
  every candidate list and every fallback. Before, a role whose candidates were all held fell back
  to Claude even when the owner had ruled Claude out.

## [4.3.1] - 2026-12-05

### Fixed

- `Ticket lines` is due only for packs written after 4.3.0 went live (2026-12-05 04:37 UTC). A pack
  written earlier that day and not edited since keeps passing; any later edit, a Reread for one,
  makes the section due.

## [4.3.0] - 2026-12-05

### Added

- Work pack section `## Ticket lines`: the planner saves the ticket body and every comment that
  decides a rule to `ticket.md` next to the pack, and quotes each sentence of its required,
  must-not, invariant, test, decision and amendment sections as one row, `→ <case ids>` or
  `→ out: <why>`. `fleet pack lines <T>` prints the rows; `fleet pack init` fills them when
  `ticket.md` is already there. `fleet pack check` refuses a ticket sentence with no row, a row
  with no target, a case id the case list does not have, and a full pack with no `ticket.md`.
  Packs planned before 2026-12-05 keep passing without it; a Reread adds it.

## [4.2.0] - 2026-12-05

### Added

- `fleet prereview run <T>`: after its push, the engineer runs the reviewer's own start file
  (card, work pack bug classes, path list, the last failed joint report) on another model,
  read-only, in a fresh process. Default Antigravity gemini-4-neon, then Codex
  (`fleet.prereview.executors`). Two checks run without a model: spec files changed by a
  non-test commit after the spec record (blocking), and changed files the work pack and path
  list never name (a warning for the handoff). Exit 0 clean, 3 blocking, 4 not finished. It never
  records a `fleet verdict`, so the joint counts stay clean. Cap: 2 runs, then `CAP`.
- Spawn gate `prereview`: with `fleet.joint_check.gates` on, a tester (not spec mode) and the
  reviewer are refused until the ticket's branch head on origin has a clean prereview or a PM
  waiver (`fleet prereview waive <T> --head <sha> --reason`). Test-only commits after a clean
  run pass. The branch is found on origin by the ticket id. Off: `fleet.prereview.gate: false`,
  or `touch <state_home>/prereview-gate-off` on the owner's word.
- Work pack, late replies class: when the stack pack names a shared helper, every load uses it,
  and a hand-rolled counter is a finding.
- Prereview reads a stacked ticket's base from the engineer's start file (`Base: origin/<ref>`).

  Why: 2026-12-04/05, one project, 23 tickets under the joint check, 8 passed the first check;
  the reviewer found 36 of the 47 blocking findings. The engineer met that checklist only after
  a failed round.

### Fixed

- Antigravity read-only lane guard: a pipe, `;`, `<`, `>` or `&` inside quotes is literal, so
  `grep -n "a\|b"` runs. `$` and backticks inside double quotes are still refused.

## [4.1.6] - 2026-12-05

### Fixed

- Every lane gets `FLEET_LANE_PID`, the lane runner's pid, alive for the whole lane. A lock holder
  should name it. A Codex or Antigravity command runs in a fresh shell, so `$$` written into a
  heavy-lock holder was dead at once and a stale check could free a lock the lane still held.
  The standing brief says so.

## [4.1.5] - 2026-12-05

### Fixed

- The planner role may write to Plane: its one write is the WORK PACK comment, as its role file
  already said. The registry had it as read-only, so a Gemini Neon planner followed the registry
  and left the post to the PM while a Codex planner posted anyway.
- In a read-only Antigravity lane, a role whose Plane access is `write` (board, and the planner
  when it runs read-only) keeps its Plane writes; read-only is about files. Other read-only lanes
  still get reads only.
- The non-Claude adapter now points a lane with no plane tools at `fleet plane` before it stops
  with "plane MCP unavailable".

## [4.1.4] - 2026-12-05

### Fixed

- Antigravity lanes start in the repo. The runner passes the lane's repo as the first workspace
  and the fleet folder second; agy makes the first one the shell's cwd. Before, a reviewer's git
  ran in the toolkit repo and could not see the ticket's branch.
- A read-only Antigravity lane may run `git -C <dir> <read subcommand>`; the guard checks it as
  the same read from <dir>. Pushes, chained commands and flags that write stay denied.

## [4.1.3] - 2026-12-04

### Added

- `fleet plane <tool> '<json>'` calls the plane MCP server's tools from a shell (`fleet plane tools`
  lists them). It starts the same server, from the "plane" entry in `~/.claude.json`, over stdio.
  Same tools and arguments as the MCP.

### Fixed

- Codex lanes reach Plane again. Codex's model catalog moved every model to tool_mode
  `code_mode_only`, and lanes stopped seeing any MCP server from the user's config (they stopped
  with "plane MCP unavailable"). A Codex lane that writes or reads Plane is now told to use
  `fleet plane` when no plane tool is in its list. A read-only Codex lane has no network in its
  sandbox, so it puts its Plane comment in its report under `PLANE COMMENT:` and the PM posts it.

## [4.1.2] - 2026-12-04

### Fixed

- `fleet slot verify-clean` and `fleet slot release` now find the per-worker copies of a slot's
  databases (`<db>_w<n>`, `<db>_e2e_w<n>`) that a test run's global setup clones. Before, verify
  said clean while every slot of one project still held a `_test_w1`, and a spec tester stopped on
  it. Release drops them under the same rule as the rest: no live connection, no forced drop.

## [4.1.1] - 2026-12-04

### Fixed

- The spec-first refusal for a tester now says that a tester in spec mode is not gated, and gives
  the `fleet start <T> --role tester --mode spec` line. A PM checked a Reread's spec tester
  without its mode, read the refusal as a deadlock with the reread gate, and asked the owner for
  the off switch. The mode was all it needed.

## [4.1.0] - 2026-12-04

### Added

- Bug classes. Every full work pack has a `## Bug classes` section with one line for each of six
  classes: late replies, access baseline, every path, failure paths, money values, order and
  edges. Each line is "yes, cases N.." or "no, why". `fleet pack check` refuses a pack without it.
  The spec tester writes cases for every "yes", against the real code paths. The reviewer checks
  every class, and every instance of it, in its first pass, and reports them all at once.
  Why: on 2026-12-04 only 7 of 17 tickets passed their first joint check, and most later rounds
  found the next instance of a class the first round had already seen (late replies in three
  tickets, one access change over three rounds, leaks on some write paths, failure paths). The
  round cap hid this: no ticket went past three rounds because the cap stopped them, not because
  they were done.

## [4.0.27] - 2026-12-04

### Fixed

- The engineer's size ceiling is the allowance its work pack or start file names, and only else the
  generic 20 files or 2000 lines. An engineer with an approved 30-file allowance stopped at 20.

## [4.0.26] - 2026-12-04

### Fixed

- A tester stops for a ticket change only when the description or an owner decision changed after
  the build, not for a later `updated_at` alone. A state move or a PM comment also moves it, and a
  tester stopped because the PM had moved the ticket to Testing.

## [4.0.25] - 2026-12-04

### Added

- A group-fix mode: `fleet start <T> --role engineer --mode group --branch <group branch>`. The
  lane fixes the group branch (a merge, a conflict, a migration order) and skips the ticket gates,
  which judge one ticket's branch. The machine gate still applies. A group needed a merge and a
  migration rename, and every ticket gate refused the lane.

## [4.0.24] - 2026-12-04

### Changed

- A spec dispute on one case doesn't stop the build. The engineer files it, builds the rest, and
  stops only when the dispute changes what the code must do. An off-by-one in one assertion stopped
  a 21-file build before any code was written.

## [4.0.23] - 2026-12-04

### Changed

- An engineer up to 2 files or 10% of lines over the work pack's or the PM's allowance finishes
  and names the overrun in the handoff, and the PM records `fleet size allow`. Beyond that it still
  stops. Three engineers stopped at 1 to 3 files over, and each stop cost a lane and a ruling.

## [4.0.22] - 2026-12-04

### Fixed

- The rework gate reads a short and a full sha of one commit as one head. It refused an engineer
  with "no reviewer verdict" when the reviewer recorded the full sha and the tester a short one.
  The PM found it in fleetrework's `head_verdicts`.

## [4.0.21] - 2026-12-04

### Changed

- A spec whose cases only unit tests can reach is a case table, not a stop. The tester writes the
  table in the `SPEC:` comment with the planned test files and names, the engineer writes those
  tests in the build, and the joint check confirms each one. Two specs stopped on this.

## [4.0.20] - 2026-12-04

### Changed

- A spec over about 25 cases is written in passes of about 25 on one branch, highest risk first,
  and the engineer may start on pass 1. Only over about 60 cases is a ticket too wide for the
  planner. Six tickets between 29 and 64 cases were refused at 25 on one night.

## [4.0.19] - 2026-12-04

### Fixed

- A lane starts with its slot's database in `DATABASE_URL` (from `fleet.slots.<slot>.db` and
  `fleet.slot_db_template.url_template`), plus `FLEET_SLOT` and `FLEET_SLOT_DB`. A command run
  without exporting the URL now hits the slot, not the repo default. A rerun used the default URL
  and its teardown tried to delete rows in the owner's shared local database, and only a foreign
  key stopped it.

## [4.0.18] - 2026-12-04

### Added

- `fleet.resources.cores_per_heavy` (default 3) sets the CPU cap on heavy sessions: at most
  cores / this. The cap was fixed at cores / 3. On a 12-core machine whose repo lock serializes the
  test runs, that held the fleet at 4 lanes with the load at 3 of 12 and memory 77% free.
  Memory, `max_heavy` and the level checks still apply.

## [4.0.17] - 2026-12-04

### Fixed

- A reviewer or tester never checks an old round's head. `fleet start` stamps the branch's current
  remote head on a review or verify start file when none is given, and run-lane refuses a start file
  whose `Head:` is no longer the branch head, with the command that rebuilds it. A reviewer re-reviewed
  the previous round's head from a start file nobody rebuilt, and repeated four findings already fixed.

## [4.0.16] - 2026-12-04

### Changed

- A spec asserts the status and error code the repo already returns for the situation, found in the
  shared error constants and the existing specs. A new code or status is a question, not an
  assertion. Six amended cases asserted codes the API never used, and the engineer stopped on a
  spec dispute.

## [4.0.15] - 2026-12-04

### Fixed

- A lane that stops because its model was at capacity keeps its message. A generic field later in
  the result overwrote it, so the PM saw "deferred" with no reason. The message now also says the
  run may have left uncommitted work in its worktree: the capacity error can come mid-run.

## [4.0.14] - 2026-12-04

### Fixed

- A Reread binds the next engineer however it was ordered. With spec first on, the engineer spawn
  is refused until the tester records `fleet spec amend` after the Reread, also when the PM or the
  owner ordered the Reread on an old-flow ticket with no failed joint checks. One such ticket had
  its amend skipped, and the engineer built without the 24 new cases.

## [4.0.13] - 2026-12-04

### Fixed

- `fleet resources --wait` exits 0 when the machine is ok or tight. Both admit work, but "tight"
  returned 1, and the standing brief tells agents to retry a nonzero exit three times and then
  stop. Two testers stopped with 0 cases run on a machine that had room.

## [4.0.12] - 2026-12-04

### Added

- `fleet verdict <T> --role R --head H --pass --ruling "<evidence>"`: the PM settles one half's
  findings at a head when the other half's evidence answers them, for example a reviewer's "not
  run" that the tester's full run at the same head answers. The latest verdict per role counts,
  and the joint report lists the ruling. Before, the only way out was a pointless engineer round.

## [4.0.11] - 2026-12-04

### Changed

- The spec session adds cases to the feature's existing spec file and names a new file after the
  feature, never a ticket, round or retest. It checks that no existing test already asserts a
  case before writing it. When the repo walks journeys in one language, a screen gets one walk
  and a light text check per other locale, not a walk per locale. The spec session had none of
  the reuse rule the verify session had, and a spec added three new files for one ticket.

## [4.0.10] - 2026-12-04

### Fixed

- A heavy lane starts on a clean slot. run-lane reads the slot from the start file, runs
  `fleet slot verify-clean`, and on a dirty slot runs `fleet slot release`, which refuses while a
  live process holds the slot. If the slot still isn't clean, the lane is deferred and does not
  start. Twice a tester stopped at once on the last lane's database, because the PM had skipped
  the release.

## [4.0.9] - 2026-12-04

### Fixed

- An agent inside a lane that asks the machine gate (`fleet resources --wait`) is no longer
  counted against itself. run-lane sets `FLEET_LANE` to its ticket and role, and the gate leaves
  that one spawn out. A tester saw "room for 0", counting its own lane, and stopped.

## [4.0.8] - 2026-12-04

### Fixed

- A reviewer never raises "not run" as a finding. Running the spec is the tester's half of the
  joint check. Two reviewers each sent a P1 "0/35 not run" because the PM's note asked them to
  run the cases. The reviewer card says so, and `fleet start --role reviewer` adds a line under a
  PM note that asks the reviewer to run tests, and warns the PM.
- A lane whose model was at capacity at the provider ("Selected model is at capacity") ends
  `deferred` (exit 75) with "respawn on another model", not `failed`. It did no work.

## [4.0.7] - 2026-12-04

### Changed

- The engineer's last spec run is the `SPEC:` comment's full run command, word for word, and
  the handoff count must equal the spec's case count. An engineer reported "spec 25/25" on a
  35-case spec, and the reviewer had to send it back as a P1 for the 12 regressions not run.

## [4.0.6] - 2026-12-04

### Fixed

- A deferred lane says so in plain words: "NOT STARTED", which gate held it, and what to do
  (queue it, or pick another executor). The summary line prints the reason. Before, the
  reason was the machine summary alone, and a PM read its "disk 59 GB free" as a disk failure.

## [4.0.5] - 2026-12-04

### Fixed

- A reviewer or tester lane's verdict is recorded when the lane ends. The lane prints its
  `fleet verdict` line; run-lane now records it (`fleet verdict --from-result`, once). A Codex
  reviewer had only printed it, and the rework gate refused the engineer until the PM copied it.
- A short and a full sha of one commit are one head. `--once` missed a verdict recorded with
  the short sha, and the round count took the two spellings as two rounds.
- `fleet queue next` drops an item whose ticket and role were spawned after it was queued,
  instead of serving it. New: `fleet queue front <id>` moves an item to the front, and
  `fleet queue drop <id> --reason` removes one. The PM had kept the order by hand.

## [4.0.4] - 2026-12-04

### Fixed

- The machine gate no longer counts an ended lane as a running heavy session. It counted every
  engineer or tester spawn with no result row as running for 4 hours, so two Codex lanes that
  ended unreported held the gate at "room for 0" with the machine at load 6 of 12 and 24 spawns
  queued. A spawn on another executor now counts only while its run-lane process is alive.

## [4.0.3] - 2026-12-04

### Fixed

- A lane no longer puts its executor on a 30-minute hold when the agent only read the words
  "rate limit" or "429". run-lane scanned every event line that had an `error` key, tool output
  included, and agents read the Plane MCP notes that mention both. Now it reads only the error
  events' messages, and stderr without log timestamps or MCP transport lines. A real 429 or
  usage-limit message still holds the executor. Found live: Codex at 2% of its week sat on hold.
- The spec session says where red tests go: in a suite the push hook does not run, usually the
  end-to-end suites. A spec of 30 red unit tests was refused at push, and hooks are never skipped.

## [4.0.2] - 2026-12-04

### Fixed

- A tester in spec mode (the spec session, a Reread's amend, a spec dispute) passes the verify
  gates. It still needs the work pack, but not a green build, a current branch or a PR size.
  The gate reads the mode from the spawn prompt, the brief, or the start file's `Mode:` line
  (`fleet start --mode spec`); `fleetgates check` takes `--mode` and `--brief`, and run-lane
  passes its brief. Found on the first live run: amends for two tickets were refused.

## [4.0.1] - 2026-12-04

### Fixed

- `fleet start` includes a stack pack file once when several globs name it (the client app and
  the client libs both map to one Angular pack). The first live start file had it twice.

## [4.0.0] - 2026-12-04

The order of one ticket changes: planner work pack, then the spec tester writes failing tests,
then one engineer builds to green and pushes a branch, then a joint check (the tester and the
reviewer separately, one merged report), then the PR and the group. After two failed joint
checks the ticket goes to Reread instead of another round. Every agent starts from one small
start file, and any role runs on Claude or Codex: the PM picks per spawn from history.

Built from one project's run (2026-12-03): rounds that each found the next neighbour (one
ticket took eight), a lost feature no spec listed, prod data met only at release, slot
databases that drifted from CI, a machine held by orphaned jobs, unsaved work, and ticket and
PR numbers mixed up. Tickets: ATK-60 to ATK-67.

The new gates are off until a project turns them on (`fleet.plan_first.gates`,
`fleet.joint_check.gates`). A ticket already in flight finishes under the old rules.

### Added

- Work pack (ATK-61). The planner writes one per code ticket before any test or build, at
  `<state_home>/packs/<project>/<TICKET>/work-pack.md`, from the template
  `core/planner/work-pack.md`. Sections: Tasks, Owned paths, Case list by class, Flows that exist
  today, Data check, Size and allowance, Open questions. A pointer comment `WORK PACK:` goes on
  the ticket.
- `fleet pack path|init|show|check <TICKET>`. `check` exits 3 on a missing section or a left
  placeholder. "Flows that exist today" is required when the ticket changes an existing screen or
  endpoint, "Data check" when the planner tags it money, report or migration. A ticket the
  planner marks trivial may use a light pack.
- `fleet check merge <TICKET> --head SHA` (ATK-62): reads the tester's and the reviewer's tagged
  verdicts at one head and writes one report, duplicates folded, highest severity kept, grouped
  by class, one PASS or REWORK. A finding may name its class in brackets.
- `fleet check angles <TICKET>`: the reviewer's angles (client, server, data) from the touched
  paths. `fleet check reread <TICKET>`: what the Reread gate will say.
- Reread: after two failed joint checks the engineer spawn is refused until the planner rereads
  the area as a class and records `fleet pack reread <TICKET> --outcome cases|plan|split|question`.
  With spec first on, the tester then amends the spec with the new cases. That Reread lets one
  round past the rounds cap without an owner allowance. `fleet rounds allow` stays for the owner.
- Config: `fleet.plan_first.gates`, `fleet.joint_check` (`gates`, `reread_after`, `angles`),
  `plane.states.reread` and the label fallback `plane.labels.reread`.

### Changed

- With `fleet.plan_first.gates` on, the spawn hook refuses the spec tester (the first engineer,
  when spec first is off) until `fleet pack check` passes. Switch file: `pack-gate-off`.
- With `fleet.joint_check.gates` on, the engineer builds to green, runs the local gate, commits
  and pushes, and opens no PR. The tester and fleet-reviewer check that head separately, the PM
  runs `fleet check merge`, and only PASS gets a draft PR and a group. The engineer never ends
  without a pushed branch. Switch file: `reread-gate-off`.
- The verify tester gate finds the spec mark's branch when there is no PR yet.
- Docs: SKILL.md, the planner, PM, engineer and tester roles, the standing brief, ticket rules,
  the brief checklist and verdict tags read planner → spec → engineer → joint check → PR → group.

Both gates are off until a project turns them on, between runs. A ticket already in flight (an
engineer spawned, a spec marked, or no joint check logged) carries on under the old rules.

- `fleet start <T> --role engineer|tester|reviewer|planner`: one start file per agent, at
  `<state_home>/packs/<project>/<T>/start-<role>.md`. In order: the role card, the ticket's work
  pack (or a note and the ticket body when there is none), the spec or check list with the path
  list, the stack packs picked by the paths the ticket owns, the PM's own lines (`--extra`), and
  links to the long files. Prints its size in bytes and tokens.
- Role cards, one page each: `engineering/engineer/card.md`, `engineering/tester/card.md`,
  `engineering/reviewer/card.md`, `core/planner/card.md`. The long role files stay as references.
- Config `fleet.stack_packs` (glob → pack file in the repo, optional `roles`, `always`) and
  `fleet.start_budget` (first-call tokens per role; defaults engineer 25k, tester 25k, reviewer
  20k, planner 25k, scanner 15k).
- `fleet startsize [--since ISO]`: each sub-agent's first-call context per role against the
  budget, read from the transcripts; Codex lanes from their session files, opencode and Claude
  CLI lanes from `events.jsonl`. Names every agent over. `fleet status` and `fleet retro` carry a
  one-line summary.

### Changed

- The PM writes a start file and spawns with a one-line prompt; a lane gets the same file as
  `--brief`. Only fleet agents are spawned (engineer, tester, reviewer, planner, scanner, board);
  no general-agent fallback. A reviewer's angle is a stack pack.
- `fleet-engineer`, `fleet-tester`, `fleet-reviewer` and `fleet-planner` read their start file
  first; with an old-style brief they read the long role file as before.
- `run-lane` drops its "read the whole role file" and standing-brief lines when the brief is a
  start file. The spawn hook also reads the role from a start file path.

Measured 2026-12-03 to 12-04 on one project, 104 sub-agents: fleet agents start at a median of
20.7k tokens, `general-purpose` at 53k, `code-logic-reviewer` at 55.8k.

From one project's run on 2026-12-03 (ATK-64, ATK-65): four 42-hour ffmpeg orphans held load 28
on 12 cores while the gate only said "closed"; ended agents left their Nx daemons running; the
slot template's steps had drifted from CI and skipped the e2e fixtures, so test users got 403; a
ticket sat In Progress 3 days with unpushed work and no agent; a group CI went red on specs that
depended on rows earlier specs left behind; a ticket and a PR with the same number were mixed up
three times; a question the owner had answered was asked again; and a split parent stayed open.

### Added

- `fleet resources --hogs`: the top CPU and memory users outside the fleet, and orphaned
  processes (parent 1) older than `fleet.resources.orphan_hours` (default 6), with the exact kill
  command. A refused `--gate`, a `--wait` that stays closed and a plain run past ok print the
  same "why". Nothing is killed.
- `fleet agent-end <TICKET> | --slot S | --ended`: stops an ended agent's Nx daemons (only those
  running from its own worktrees) and the watchers named after the ticket. A new SubagentStop
  hook runs the `--ended` sweep; `fleet.agent_end_hook: false` turns it off. `fleet slot release`
  stops the daemons in the slot's worktrees first.
- `fleet slot-template`: `build_cmd` runs the project's own script (the one CI uses) instead of
  the step list, with `build_after` for local extras. `ci_fixtures` names the files CI applies;
  they join the template key, their hashes are recorded on the template, and the new
  `fleet slot-template check` (also build, clone and status) warns when the slot's fixtures can
  differ from CI's.
- `fleet stale [--save]`: worktrees with uncommitted or unpushed work and no live agent, and In
  Progress tickets nobody works on (from `--in-progress` or `--board`, else the run log).
  `--save` commits as is with `fleet.stale.commit_type` (default `chore`) and pushes, never with
  `--no-verify`; a refusing hook is reported. `fleet status` shows the count.
- `fleet group-precheck`: runs `fleet.group_precheck_cmd` on a group branch before its CI, with
  the base ref and the changed files. Documented in the PM's merge-queue skill.
- `fleet lint-report <file|->`: flags bare 3 to 5 digit numbers that should be `PROJ-N` or `#N`;
  years, times, dates, money, counts with units, line numbers, ports, code and URLs pass.
- `fleet questions add --comments`: refuses (exit 3, `--force` to override) when the ticket's
  comments already carry an owner ruling or a closed question on it has an answer.
  `fleet questions check` closes open questions with the ruling found; `close` records it
  (`--source`) and prints the `Owner ruling (qN): ...` line to post.
- `fleet held sync --relations <file|->`: held tickets from Plane relations fed in
  (`workitem tree`, `workitem_relation list`, or a plain map). Done blockers do not hold.

### Changed

- The PM role has a section "Environment and board hygiene": lint-report on every report and
  owner message, questions with the ticket's comments, agent-end after a final report, stale
  checks, exact held counts and the group precheck. The scanner, pick.md and plane-api.md count
  blocked tickets from relations, never as a lower bound.
- fleet-board closes a split ticket's parent in the same pass, with a comment naming the
  children (role file and agent definition).

### Added

- Any role on any executor (ATK-67). `executors.json` has a role entry for planner, engineer,
  tester, reviewer, scanner and board: card, start file role, sandbox, timeout, Plane access
  (`plane`: read or write) and the executors that can do the whole job. `scan` stays as the old
  name of scanner. `run-lane` refuses an executor a role does not list.
- One spawn gate, `fleetgates.check_spawn()`, for the Claude hook and every lane: Reread, rework
  cap, rework gates, spec first, plan first, size. A refused lane exits 77 with status `refused`
  and the hook's message word for word. `fleet gates check --role R --ticket T` asks it by hand.
- `fleet pick` defaults from history: first pass on the joint check or test, failed rounds per
  ticket, minutes and cost per role and kind, with the reasons. Owner pins (`pins.<role>.<kind>`)
  win. With little history it keeps the configured default and says so. `--ticket` reads the
  ticket's rounds and its engineer; `--text` prints the numbers.
- `fleet log --picked <default> [--override "<why>"]`: the row records whether the PM took the
  default and why not.
- `fleet verdict --executor --model`, and `--from-result <out>/result.json` to record the verdict
  lines a read-only lane ends its report with, once per head.
- `fleet start` writes start files for the scanner and the board too.

### Changed

- The spawn hook decides its ticket gates through `fleetgates`. The switch files are unchanged.
- `fleet check merge` names who ran each half and writes its result onto the engineer's row in
  the outcome log (`joint_pass`, `joint_first_pass`), so `fleet pick` and `fleet stats` learn
  from it.
- `fleet startsize` and `fleet cost` report per role and executor as well as per role.
- A lane's prompt names its card and how it reaches Plane. A read-only lane hands its state
  writes to the PM in its report.
- Docs: the PM role and spawn skills read pick, decide, start file, gate check, spawn.
  `executors.md` holds the role table and the Plane decision: every lane uses its own plane MCP
  server, and the PM records what a read-only lane cannot write.

## [3.4.0] - 2026-12-03

### Added

- Agent `fleet-frontend` (engineering): direct frontend work from any session, built on the
  project's own UI primitives. Replaces the old general `frontend-developer`, which loaded every
  tool on the machine and started at about 47k tokens.
- Agent `fleet-research` (core): read-only research with sources. Replaces `researcher-expert`
  (about 52k tokens at start).

## [3.3.1] - 2026-12-03

### Added

- Agent `fleet-reviewer`: reads one PR's diff at one head against the ticket, spec and path list,
  and records a tagged `fleet verdict`. Read-only, short tool list. On 2026-12-02 the PM used the
  general `code-logic-reviewer` instead: it started at 56k tokens against 20k for fleet agents,
  and 52 of its 53 runs compacted mid-review.

### Changed

- The PM spawns `fleet-reviewer` for the review that runs beside the tester. `fleet cost` counts
  it as role `review`; the cache keeper holds it like the other fleet agents.

## [3.3.0] - 2026-12-03

One project, run 11-30 to 12-02: 37 tickets started, 3 merged, $1,374, 54 failed checks. The
reviewer failed PRs 34 times and the tester 18, one after the other, each with its own list.
Most heavy tickets were one rule over many paths, and each round found the next path. Rounds
were also spent on P3s, a missing test, a fault already on base, and a case the PM overruled.
12 of the 15 spec-first tickets still failed. The round cap stopped two spawns, and then owner
allowances piled up: one ticket ran 8 rounds on a cap of 2. The owner stopped the run.

### Added

- `fleet paths set | none | add | show`: every place a ticket's rule must hold, listed before the
  build. The first engineer of a ticket needs a list or a `none`.
- `fleet verdict <T> --role reviewer|tester --head <sha>`: findings with a tag (`diff`, `case:N`,
  `ticket:"..."`, `path:N`, `newpath`, `other`). Only a P1, or a P2 the ticket asked for, blocks.
  P3s and untagged findings go to `followups-<project>.jsonl`.
- `fleet rework check | show`, and the spawn hook gate under `fleet.rework.gates`: a rework engineer
  needs a reviewer and a tester verdict at the same head with a blocking finding (a P1 alone is
  enough), and no engineer starts after `fleet.rework.hard_max` failed rounds (default 3), whatever
  the allowances. Switch files: `rework-gates-off`, `rework-hard-off`.
- `engineering/references/verdict-tags.md`: the tags, the path list and the combined round.

### Changed

- With the gates on, the PM runs the reviewer and the tester in parallel on one head, and the
  engineer gets one combined list.
- Money, stock, permission and security tickets no longer get "as many rounds as it takes".
- At the round cap the recommended option is merge plus a follow-up, never one more round.

### Fixed

- An owner allowance for one more round is for the round it was given at. Unused allowances no
  longer carry to later rounds.

## [3.2.0] - 2026-12-01

523 failed test rounds and 57 ticket threads on one project: first tests failed 35-52% of the
time, some tickets took 4 to 11 rounds, and real work was 18% of a ticket's time. Almost every
failure was a case the engineer could have run, and the tester found it in minutes, after the
build. Briefs had grown to 26 checklist items and rework did not move. This release moves the
tester's work before the build: done is a set of failing tests, and the spawn hook keeps the order.

### Added

- Trial `fleet.trials.spec_first`. A tester in spec mode (`engineering/tester/skills/spec.md`)
  turns the ticket into failing tests on the ticket branch, with the cases each kind of ticket
  needs: every write path and a change between read and write for money and state; the racing
  command for locks and sends; widths, languages, roles and states for a screen; every instance
  for a sweep; documented payloads for an outside service. The engineer builds on that branch to
  green and never edits the tests. The PM's order is in `core/pm/skills/spec-first.md`.
- `fleet spec mark | amend | waive | green | check | show`, with the state kept locally (Plane is
  MCP only).
- Spawn hook gates under the trial: a ticket's first engineer needs the spec mark and no open
  owner question; a tester after the build needs a green spec run recorded at the branch head,
  the spec files unchanged since the tester's commit, and the branch current with its base.
  Tickets already in flight are not gated. Switch file: `spec-gate-off`.
- Trial `fleet.trials.warm_rework`: a rework resumes the engineer that built the ticket instead
  of a fresh one.

### Changed

- Under spec first, the engineer's code review is one pass on its own diff. A finding blocks only
  when the diff introduces it or it breaks a spec case; the rest are follow-ups.
- Under spec first, a ticket is frozen once its spec is marked: a new idea is a follow-up unless
  it is an s1, and a ruling that changes done is a spec amendment first.
- The planner makes each ticket ready to spec: rules decided, widths and test ids named, the sweep
  search, the payloads to copy, the contracts checked.
- The brief checklist goes to the spec tester under the trial, not into engineer briefs.

## [3.1.1] - 2026-12-01

### Fixed

- An unattended run skips while any `claude` process has its working folder in the repo. Before,
  it skipped only on a recent PM heartbeat, and on one project the attended PM had never written
  one, so resuming the timer would have started a second PM next to it.

## [3.1.0] - 2026-12-01

On one project, tickets over the planner's size ceiling came back for rework 58% of the time and
cost $39 each on average. Tickets under it came back 21% of the time at $15. The ceiling was only
text, and the median merged PR was 2,921 lines.

### Added

- `fleet size <PR | TICKET>` measures a ticket PR the same way every time: code lines and files,
  with tests, docs, lock files, snapshots and generated files counted apart. It exits 3 when the
  PR is over the ceiling. `fleet size allow <TICKET> --reason "..."` records the owner's yes to
  test an over-ceiling ticket as it is.
- `fleet.size` in the config: `ceiling_lines` (2000), `ceiling_files` (20), `enforce` (false),
  `test_globs`, `ignore_globs`.
- `fleet status` flags an open ticket PR over the ceiling with `OVER SIZE`.
- With `fleet.size.enforce` on, the spawn hook refuses a first tester for an over-ceiling PR
  until the ticket is split or the owner allows it. A retest is never gated. Switch file:
  `size-gate-off`. It is off by default because 50 of the project's last 92 tested tickets were
  over the ceiling.

- A trial, `fleet.trials.small_groups`: a merge group holds at most N tickets, a red group drops
  the failing branch before anyone fixes it in place, and work stacks one level only. In the last
  finished run on one project, pass to merge was 67% of merged tickets' time.
- `fleet status` prints the deepest chain of ticket PRs stacked on ticket PRs, warns past one
  level, and shows how long each group PR has been open.

- `fleet cost`, `fleet retro` and `fleet review` count Codex runs started inside Claude sessions
  (an engineer's `codex review`, a tester's `codex exec`), read from `~/.codex/sessions` and
  shown as `codex-inline` lanes. On one project, 2,825 such runs since 11-16 came to about
  $1,090 at API list prices plus 140M tokens on models with no price, and none of it was counted.
  A run inside a logged Codex lane is left out, so nothing counts twice. `fleet.cost.codex_inline:
  false` turns it off.
- `fleet pm` starts an attended PM session as `claude --autocompact <fleet.pm.autocompact>` (150k
  by default) and `/plane-fleet run`, or `--resume <id>`. `fleet status` prints `PM CONTEXT:`
  when the claude session running it compacts later than that. On one project the PM ran with
  `--autocompact 300k`, averaged 191k to 255k context per call, and was 22% of spend.
- `fleet status` lists engineer and tester sessions 4 to 48 hours old with no result row.
- `fleet review` has a row for merged tickets with no tester session, and leaves them out of
  the rework split, where they had counted as first-pass.

- Prices for `gpt-6-sol`, `gpt-6.1-terra`, `gpt-6.2-astra`, `gpt-6-astra` and `gpt-5.6-terra`,
  read 2026-12-01 from OpenAI's pricing page.

### Changed

- `gpt-5.6-sol` is priced at its list price, 5 / 0.5 / 30. The promotional price ended
  2026-11-30, and older runs are priced the same way so runs compare on one price.
- The engineer runs `fleet size` after opening the PR and writes `OVER SIZE` at the top of the
  handoff when it is over. The PM sends such a PR to the planner, or to the owner, before a
  tester starts on it.
- The size rules in the planner, the ticket rules, the PM spawn step and the engineer role count
  code only, with tests apart.

### Fixed

- `fleet schedule install` on macOS loads a one-off probe job through launchd first and refuses
  to install when the probe does not report back, with the fix when the fleet or the repo is on
  an external volume. `fleet schedule status` and `fleet status` count launches that failed
  before they reached `run-once`. On one project the timer had failed 110 of 110 launches with
  "Operation not permitted", because launchd may not read an external volume without Full Disk
  Access.
- The launchd agent starts `/bin/bash` with the fleet script, not the script itself. Started
  through the script's `#!/usr/bin/env bash`, macOS checked access against `/usr/bin/env`, so
  Full Disk Access given to `/bin/bash` did not apply. A working install moves the old
  `launchd.log` aside, so status counts only failures after it.
- `fleet status` shows a check GitHub never started (failed payment, spending limit) as `not
  started`, with GitHub's reason on one line, instead of a failure. A required job not started
  counts as missing, not red. On one project it had shown as a failed title check on every PR.
- A group branch named `<area>/group-<date>-<n>` (for example `kernel/group-…`) is a group PR
  everywhere. Before, only `release/` and `group/` were, so status never checked
  `group.must_run` on such a PR, the retro left it out of the pass-to-merge split, and cost could
  take it for a ticket's own PR.

## [3.0.1] - 2026-11-29

### Changed

- The PM opens the release pull request to production from a frozen release branch, never from the trunk, so a push to the trunk cannot cancel the run that proves the release passed.

## [3.0.0] - 2026-11-21

On one project, tickets waited 30 to 46 percent of their cycle time for someone to open a fleet
session. Engineers were also judged on failures that were not theirs. This release runs the
fleet on a timer with production fenced off, re-ranks executors on their own failures without
anyone asking, and makes the PM's two biggest files hold rules only.

### Breaking

- `scripts/lanes/run-lane.sh` is removed. It only forwarded to the fleet command since 2.0.0.
  Call `scripts/fleet` (or `core/scripts/fleet`) instead.

### Added

- `fleet schedule install --every 2h`: unattended PM runs from a launchd agent (macOS) or a
  crontab line (Linux), with `status`, `pause`, `resume` and `remove`. `run-once` takes a lock,
  skips while paused or while an attended PM's heartbeat is recent, stops after
  `fleet.unattended.max_hours` and calls `fleet.alert_command` on failure. See
  `core/references/unattended.md`.
- The `unattended-guard` hook, on only in an unattended run. It always denies a push, PR, merge
  or release tag on a production branch and a production deploy command. It allows merging and
  client messages only when `fleet.unattended.allow` lists them.
- `fleet schedule heartbeat`, run by an attended PM each loop.
- `core/references/pm-history.md`: the incidents and measurements behind the PM's rules.

### Changed

- An engineer run is scored only on a fail with cause `missed`. A fail the tester put on the
  ticket, the spec, the environment or a PM ruling is not scored either way.
- `selection.demote_window` is 20 (was 5).
- The PM runs `fleet apply` at preflight and after each merge group, and applies it.
- `preflight.md` (25.5 to 17.8 KB) and `spawn.md` (27.3 to 19.1 KB) keep every rule, and their
  history moved to `pm-history.md`.

### Fixed

- `spawn.md` said both "do not log `tokens`" and "pass `tokens`" for a Claude spawn. It now says
  not to: `tokens` is the last call's size, and `cost --backfill` writes the real usage.

## [2.16.0] - 2026-11-21

On one project, Sentry emailed every new production issue for five weeks. Of 14 open issues,
none had a ticket, and two of them had hit 11 and 9 staff members. This release lets the fleet
pull such feeds itself. Each new item goes through the planner and lands on the board as a
normal ticket.

### Added

- `fleet intake`: every intake source's new items as JSON. A broken source shows `ok: false`
  and never fails the pass. See `core/references/intake-sources.md`.
- A built-in Sentry source, on whenever the project config has a `sentry` block. It reads only
  the Sentry projects the block names, in its one environment. A new issue qualifies when it is
  first seen inside `window_days` or regressed, and passes `min_users` or `min_events` (any issue
  for `always` projects). Severity comes from users, `urgent_paths` and regressions. Evidence
  carries the link, counts, release, in-app frames and breadcrumbs, with query strings, emails,
  phone-like numbers and `token=`-style values removed.
- Command sources in `fleet.intake_sources`, for any other feed. The command prints
  `{"items": [...]}`, and an optional `resolve_command` closes the item.
- `fleet intake check` at run start. It warns when a repo ships a Sentry SDK but has no `sentry`
  block, so the PM tells the owner.
- `fleet intake mark` and `fleet intake resolve`. A filed item is not offered again. A merged fix
  resolves the Sentry issue in the deployed release with a note naming the ticket, and an issue
  that comes back is offered again with `regression_of` set to the old ticket.
- The token comes from `$SENTRY_AUTH_TOKEN` or a mode-600 `token_file` in the per-user override,
  never the repo.

### Changed

- PM preflight runs `fleet intake check` and the first pass. Each loop runs a pass before
  pre-pick triage. deploy-and-done resolves the source item. The planner and fleet-board have
  rules for intake items (`external_source` and `external_id` set, deduped on the board first).
- On Plane MCP versions before the fix for PMCP-24, `workitem list` by `external_source` and
  `external_id` returns a validation error on a match instead of the row. The docs say how to
  read it.

## [2.15.0] - 2026-11-20

A 20 hour run on one project: 22 of 38 tickets failed their first test, 35 tests failed, and one
ticket took 10 rework sessions. Most rounds did not bring the same fault back. Each round found a
new one, because done was never a fixed list and the PM's retest briefs added checks. The skill
already said to stop at two reworks and ask the owner. Nothing enforced it and the PM went past it
on three tickets. So this release moves the rules that were skipped from text into the tools.

### Added

- Rework cap in the spawn hook. An engineer spawn for a ticket with `fleet.test_rounds_max`
  failed test rounds (default 2, 0 turns it off) is refused until the owner's answer is recorded
  with `fleet rounds allow <TICKET> --reason "..."`. One allowance covers one more round.
  `fleet rounds` lists the count per ticket. Switch file: `rework-cap-off`.
- Two trials in `fleet.trials`, off by default:
  - `case_list`: before a build, a tester turns the ticket into a numbered `CASE LIST:` comment,
    with a state table for a screen and the grid each rule holds over. The engineer builds to it
    and reports pass or fail per case from a real run. A list over about 25 cases goes back to
    the planner to split.
  - `closed_retest`: a retest runs the failed cases and the list's regression, nothing new. A
    finding outside the list is graded `s1`, `s2` or `s3`. Only `s1` blocks (data loss, money, a
    wrong or duplicate send, security, a blocked main path). The rest become a follow-up ticket
    that lands before the release carrying the feature.
- `group.must_run` and `group.labels` in the config. `fleet gate-stamp check` fails a group PR
  when a required job was skipped or missing, or a label is absent. A group PR had gone green in
  17 minutes with its full suites skipped.
- `fleet slot verify-clean <S>` and `fleet slot release <S>`. Engineers and testers paste the
  verify line as their teardown report. `release` never kills a process and refuses when a port
  or a database is in use.
- `fleet queue add | list | next`: a spawn the machine gate refused is parked with its brief and
  offered again when there is room. "Room for N heavy" now also counts sessions already running.
- `fleet questions add | list | close`: open owner decisions, the PR each one holds, and its age.
  Every status to the owner starts with them.
- `log add`: `--outcome spawn` for the row written at the start of a session, so the result row
  needs no `--force`. `--cause pm_ruling`. `--in-list`, `--severity` and `--repeat` on a failure.
- `fleet status` shows failed rounds per open PR, slots with leftovers, "required ran: x of y" on
  a group PR, queued spawns and open owner questions.
- `fleet retro` counts PM-ruling failures (`pm_ruling_failures`), splits failures into new and
  raised before, reports how long queued spawns waited, and splits tester pass to merge into
  waiting for a group, CI and waiting for the owner.
- `core/pm/skills/ruling.md`: a PM scope decision quotes the contract or spec line it rests on,
  or is marked a guess to verify, and lists the tests it retargets.
- Brief checklist items 22 to 24: codes from an outside service, a fault in a shared component,
  two tickets in flight on the same locks.
- Planner: one screen per UI ticket, a rule criterion names its grid, a contract change is an
  owner question in the ticket.
- `fleet.session_soft_cap` (default 300) and `fleet.client_engines`.

### Changed

- The soft cap on self-review is 2 passes, down from 3, and comes after the cases are green.
- An agent asked for progress answers with counts, never only "waiting".
- `fleet cost`, `fleet review` and `fleet retro` do not count a `spawn` start row as a session.
## [2.14.0] - 2026-11-19

In one run the PM held a ticket about 3 hours while its blocker sat in a group PR in CI. 16 more
tickets were chained behind it, and the machine had room for 4 heavy jobs while 1 or 2 ran.
pick.md already said to start such a ticket stacked on the pushed branch. Nothing checked it.

### Added

- `fleet held set|clear|list`: the PM records each Todo ticket it skips for its blockers, from
  the relations it already read at pick time. No extra Plane call.
- `fleet status` prints a `held work` line when every blocker of a held ticket has an open PR
  (draft, approved or in a group PR), a slot is free, and the machine is ok or tight with room.
  It names the ticket, the blocker PR and the branch to stack on. No line while a blocker has no
  pushed branch, no slot is free, or the machine is closed or critical. The compact-resume hook
  shows it too.
- `fleet retro` counts the hours a ticket sat held with a slot free, from the sightings status
  writes: `held_hours`, a PM alert over half an hour. A run with nothing recorded says so
  instead of showing zero, since the outcome log has no field for it.
- A `STACKED ON` block for the engineer brief: start from the blocker branch, rebase onto trunk
  after it merges, open the PR against trunk.

### Changed

- role.md and pick.md: a held-work line is answered in the same turn, by a stacked spawn or a
  reason logged as `--outcome decision`. Waiting for the blocker to merge is not a reason.
- The engineer's worktree skill allows a blocker branch as the base when the brief has a
  `STACKED ON` block.

## [2.13.0] - 2026-11-16

The second review looked at rework and merge wait in one project. Rework stayed at 39-67% in every
run, through three releases of "fix the class" brief rules, and most failed test rounds were the
same rule breaking on a path nobody had listed. So this release changes the pipeline itself, behind
switches a project turns on between runs, and measures what each failure was.

### Added

- `fleet.trials` in the config, all off by default. Turn one on only between runs. `fleet review`
  shows a "trials on" row, so each trial is judged against the runs without it.
  - `path_map`: on a money, stock, state or permission ticket the engineer posts a `PATH MAP:`
    comment before code, with every entry point and writer the rule touches. The blind tester may
    read it and checks every row in round 1.
  - `money_ceiling`: the planner splits money, stock and state outcomes at 1000 lines.
  - `own_commits_only`: a branch carries only its own ticket's work, in rework too. One ticket's
    branch took in a group branch and three other tickets' fixes, and went through 9 test rounds.
  - `group_cut_minutes`: the PM cuts a merge group no later than this many minutes after the first
    approval starts waiting. Approved to group opened was a median 1.5h, and for 54% of it no other
    group was open.
- `--defect` on `log add` for a missed `verify_fail`: `criterion`, `other_path`, `stale_state`,
  `concurrency`, `money_rule`, `out_of_scope` or `stacked`. The tester names it in its report, and
  the review counts missed failures by kind.
- `fleet status` warns about each ticket PR out of draft, with `gh pr ready --undo`. A draft runs
  almost no CI; ticket PRs out of draft used about 3,600 runner minutes in 18 days.

### Changed

- A `verify_fail` row needs `--reason`, like `blocked`. 67 of 186 failures had none.

## [2.12.0] - 2026-11-16

The first review across five runs of one project showed the fleet's cost figures were wrong in
three ways. A run done almost all on Codex lanes showed $1.66 per merged ticket; priced, it was
$24.41.

### Fixed

- `fleet cost` and `fleet retro` left lane spend out. Lane tokens were read, but Codex had no
  price, and lanes were never added to Spend, so a Codex-only run showed agents at $0. Lanes are
  now priced and counted in Spend, the per-ticket cost and the PM share.
- A lane row with no token counts was priced as $0. It is now counted as a session whose cost is
  unknown, and the report says how many there are.
- `fleet cost` dropped the PM's last day: a window ending 2026-11-14 17:00 left out all of the
  14th, while `fleet retro` kept it. PM spend now follows the window to the 10 minute, like the
  context per call already did. Whole days remain only for sessions known from an old cache entry.
- `fleet cost` counted every PM session the repo ever had as the run's sessions (213 for a run
  that had 1). It now counts the sessions with calls in the window.
- `fleet retro` showed no lost time both when nothing was lost and when `fleet guard` never ran.
  The guard now writes a start event, and the retro says "not checked" when no guard covered the
  window.

### Added

- Prices for `gpt-6.1-sol` and `gpt-5.6-sol` (OpenAI standard tier, short context, read
  2026-11-16). A price can carry its own `source` and a `valid_until` date. `fleet cost` names a
  price whose date has passed. The `gpt-5.6-sol` price is promotional until 2026-11-30.
- `fleet review`: finds the runs in the log, measures each with the same code as `cost` and
  `retro`, keeps one scorecard per finished run in `{state_home}/reviews/<project>.jsonl`, and
  prints the last runs side by side with what got better, what got worse, the toolkit versions
  released between runs, the session mix and the decisions logged. `--md` writes it for the
  owner's records. Config: `fleet.review`.
- The review judges a run on three goals that count the same: time (merged tickets per run hour,
  spawn to merge), results (rework rate, merged of started, escapes logged) and cost ($ per merged
  ticket). A run better on one goal and worse on another is called a trade, never an improvement.
- The review splits each merged ticket's time into stages: building, testing, rework, waiting for
  an engineer, a tester or rework, pass to merge, and waiting while no fleet session ran. It also
  gives cycle time and cost by rework rounds (0, 1, 2+).
- Ticket timelines in the review use all of a ticket's sessions, and a ticket counts in the run
  where its first engineer or tester work started. A reviewer that only names the ticket, or a
  group merge, is not its work. Before, a ticket worked across two runs counted in both, and one
  reviewer mention moved a ticket's start 13 days early.
- Merges are read per run (up to 7 days after it), not in one call capped at 1000 PRs. A run whose
  merges could not be read is not kept, and `--rebuild` keeps nothing when any run failed.
- `--outcome decision`: a PM marker row for a routing choice or an owner's order, with a time
  and a reason. Never scored, never refused as a repeat.
- The PM's retro skill has a review section: when it runs, what to do with it, and when to
  propose a bigger change than a tweak.

### Changed

- `fleet log add` refuses a `blocked`, `lane_failed`, `deferred` or `decision` row without
  `--reason`. A lane row takes the lane's last message when no reason is given, marked
  `lane said:`.

## [2.11.1] - 2026-11-10

### Fixed

- `fleet retro` read the PM context per call for the whole UTC day, whatever `--since` said. It now follows the window, to the 10 minute. The cost figures stay counted by whole UTC day, as before. A session that only an old cache entry remembers still counts by day.
- `fleet findings` reported an empty or missing review file as clean. It now says the review did not finish and exits 4, the same as a usage limit. A file with a marker but no final message does the same.
- Waiting on a group PR with `gh pr checks --watch` could end early. A workflow can leave a skipped duplicate under the same check name, and `--watch` reads it as done while the real check still runs. The merge queue now waits on the run for the head commit (`gh run watch <id> --exit-status`) and confirms the required check concluded success on that head. `fleet status` and `fleet gate-stamp check` no longer let a skipped duplicate hide a running or passed check of the same name.
- The `fleet-planner` and `fleet-scanner` agents could not read ticket comments. They now have `workitem_comment`, and their roles say they only list and retrieve.

### Added

- `engineering/references/brief-checklist.md` item 21: a rule about whether something may happen, or who may see or do something, gets one function every caller goes through, with the callers listed by grep before coding. It is numbered last so the numbers in existing briefs stay the same.

## [2.11.0] - 2026-11-09

Lessons from one project's 27 hour run of 15 tickets. About 5 hours of that was agents thinking. The rest was the machine asleep, an expired login, merges in series and repeated checks.

### Added

- `fleet guard`: one background process per run that holds off system sleep, checks that an agent call still works, and alerts through `fleet.alert_command` and a desktop notification.
- `fleet retro` reports lost time (asleep, agents down, tester pass to merge) and a `lost_hours` finding.
- `ci.group_is_the_gate` and `quality.pre_push_full` config: the group PR's CI is the one full run, and the hook can check only what the branch changed.

### Changed

- A run lands in a few bigger groups, and a chain of dependent tickets lands as one group.
- `blocked_by` needs a named code dependency. A real chain is built stacked on the previous branch and does not wait for its merge.
- The PM's focused review runs before the tester starts, not alongside it.

## [2.10.0] - 2026-11-05

Lessons from one project's run. 9 of 16 tested tickets went to rework, and each defect class behind them had come back at least twice. The machine ran into swap while the gate still showed room, two full gates at once pushed swap past 10 GB, and the release needed three e2e runs (a stale spec, every visual baseline after a shared header change, a `[skip ci]` commit that kept checks from starting).

This release changes documents only. Four script changes are still to come: `fleet gate-stamp post` accepting a push that landed (remote head equal to HEAD) in place of the log line, a `fleet gate-lock` command, `fleet status` and the spawn checks enforcing `fleet.max_heavy_sessions` with swap counted against the room figure, and `fleet watch` reporting a PR that gets no checks after a push.

### Added

- `engineering/references/brief-checklist.md`: the defect classes that caused repeat rework, grouped (before code, UI, money, dates and concurrency, review before handoff, testers, PRs and CI). The PM copies the items that apply into each engineer brief under `CHECKLIST:`, and the engineer names in the handoff which ones it checked.
- `fleet.max_heavy_sessions` (default 3, read by the PM): at most that many engineers or testers with servers and a test DB at once, even when the machine gate shows room. The gate's room figure ignores swap that is already high.
- A gate lock: one full pre-push gate at a time on the machine. Sessions and the PM's group gate take `/tmp/<identifier>-gate.lock` with `mkdir` before a push and wait while it is held.
- A release PR section in the merge queue: regenerate visual baselines on the CI runner when a release changes something drawn on every page, and never merge a `[skip ci]` commit last before a release PR.

### Changed

- Test workers are capped per session: half the cores divided by `fleet.max_heavy_sessions`, at least 1, in place of a fixed 2.
- Ticket PRs stay drafts. Nobody marks one ready or adds the e2e label to it. CI runs on the group PR, and the full e2e suite runs on the release PR. The standing brief's old "add the e2e label before your last push" rule is gone.
- The brief states per role who sees which screen, button and field, before round 1.
- A PR past about 40 files, or with several features, is split before its next round.
- Group PRs are checked for mergeable before anyone waits on them. A conflicting group gets the trunk merged in, the full gate again, and a look for clashes a text merge cannot see. A watcher with no checks after N minutes reports a fault.
- Gate-stamp proof: a plain git pre-push hook does not print the line `fleet gate-stamp post` looks for. Until the script changes, the PM proves the gate by the remote branch head matching the local HEAD after a push without `--no-verify`. Nobody writes the log line by hand.
- Stop-the-line names the runner first: PR checks can run on another runner than trunk jobs, a checkout error means a damaged work folder there, and `pgrep` inside `sh -c` matches itself.
- An engineer whose ticket changes what a screen shows greps every e2e spec for the old text or figure and updates them in the same PR.

## [2.9.1] - 2026-11-02

### Fixed

- `fleet gate-stamp check` read a stale re-run. `gh pr checks` keeps one row per check name. After a PR title edit it kept a re-run attempt of the old workflow run, which still carried the old title and failed, over the newer run that passed. The check said NOT READY while GitHub showed the PR as clean. It now also reads the PR's `statusCheckRollup` and, for each check name, uses the run with the highest workflow run id. An older passing run never hides a newer failure.

## [2.9.0] - 2026-11-01

Two waits that bought nothing. On one project every engineer or tester session built its slot from zero (worktree, install, database, migrate, seed, servers): 8 to 10 minutes of a 20 to 45 minute session. Then each group PR waited about 15 minutes for a CI job that re-ran the lint, typecheck, test and build the PM's own pre-push gate had just passed on the same commit.

### Added

- `fleet slot-template build|clone|status`: one migrated, seeded Postgres template per schema state. `build` makes `<prefix>_<key12>` from `origin/<trunk>` in a throwaway worktree with the configured commands. The key hashes the migration and seed files and the build commands, not the commit, so a template is reused until they change. A lock stops two builds at once, and only `keep` templates stay. `clone <slot> [--test]` drops the slot's DB (and its test DB) and copies the template in seconds. It touches only slot DBs named in `fleet.slots`, never the shared row's, and exits 3 when no ready template matches so the session runs its recipe. Off unless `fleet.slot_db_template.enabled`.
- `fleet gate-stamp post|check`: `post` puts a `local-gate` commit status on a SHA, only when HEAD is that SHA, the tracked tree is clean and the gate log shows success for it. `check --pr N` exits 0 when the PR head has the stamp and every check outside `ci.covered_by_local_gate` passed or skipped. A skip after a covered job was cancelled does not count as passed. Off while that list is empty.

### Changed

- Engineers and testers clone their slot DB with `fleet slot-template clone` and skip migrate and seed when it works. Otherwise they run the recipe.
- Before any migrate, seed, reset or e2e command, echo `DATABASE_URL` and every test URL, check each names your slot DB, and export each in its own statement. On one project a combined export left the test URL on its old value, and the test harness migrated the owner's shared DB.
- The PM rebuilds the template in the background after a group that changed migrations or seed.
- A group PR into the trunk may merge when `fleet gate-stamp check` passes, even while a covered job still runs. Never the release PR to production, and never when the head moved after the stamp. Trunk CI still runs everything and stays the deploy gate.

## [2.8.0] - 2026-11-01

Engineers and testers were paying for the same checks over and over. In one run a rework engineer pushed 4 times and ran the server e2e set 4 times, another engineer ran it 5 times, and three agents pushing at once held a 12-core machine at load 60 to 78.

### Added

- `fleet cache-server start|stop|status|env`: a small Nx remote cache on 127.0.0.1 (Nx 20.8+ self-hosted cache API), one per project, so every engineer, tester and group worktree reuses the others' lint, typecheck, unit-test and build results. Off unless `fleet.nx_cache_server.enabled`. `eval "$(fleet cache-server env --cwd <repo>)"` starts it and exports the two Nx variables. Oldest entries go past `max_gb` (default 20). Checked with two worktrees: the second got `[remote cache]`.

### Changed

- Push once per session, after the last clean review pass. Review fixes stay local commits. Every push runs the whole pre-push gate and starts PR CI.
- While working, run only the spec files you touched, never a whole project or suite, and nothing by hand right before a push.
- Never run the same tests twice on one commit. While fixing a failure, re-run only the failing spec; run the full needed set once, after the last change. A rework or tester round re-runs only what its new commits touch.
- Reports carry the push count and the number of full server or browser spec-set runs.
- Testers push their test commits once, together.
- Sharing one Nx cache folder across worktrees does not help on Nx 22 (each worktree's database ignores entries it did not write), which is why the cache server exists.
- `--skipNxCache` is for a result that looks wrong for the change, not for every green: cached lint, unit tests and build are real results.
- If the cache server is down, Nx runs the task and still exits 1 (`Failed to send request ... /v1/cache`). The brief says to restart the server and run again, never to skip the hook.

## [2.7.0] - 2026-11-01

The fleet now checks itself while it runs. In one night's run the PM spent more than every agent together, mostly by carrying big outputs in its context. One engineer ran 576 tool calls on one UI ticket, a finished agent kept sending its report, and two tickets went to rework because of the ticket text.

### Added

- `fleet retro [--since ISO | --hours N] [--cwd repo] [--json]`: per ticket rounds, spend, tool calls, time and outcome, totals, the PM's share and context per call, rework and its causes, lanes and the Codex burn rate, then numbered findings, each with a cause, a fix and who owns it (pm, toolkit, owner). Exit 3 on an alert. A finding seen in the previous window is marked REPEAT. Thresholds and levels are set under `fleet.retro` in config.
- The PM's `retro` skill: one watcher runs the retro every 30 minutes, and again after each group merge and at the end of a run. The PM says each finding to the owner in one line, applies `pm` fixes at once and logs them as `retro_fix`, and proposes the rest with evidence.
- `fleet findings <file>`: the final findings block of a `codex review` or `codex exec` transcript, deduplicated, with one count line. Exit 3 on an open P1 or P2, 4 when the review did not finish.
- `fleet watch --stop-prefix <prefix>` stops every live watcher whose name starts with it.

### Changed

- The PM runs with auto-compact near 150k. Its state lives in Plane, the resume note and `fleet status`.
- Every review transcript (the engineer's passes, the PM's focused review, the group review) goes to a file and is read only through `fleet findings`.
- Engineers stop at a soft cap, 3 self-review passes or about 300 tool calls, and report `CAP` with what is done, what is open and the findings left. Testers stop at about 300 tool calls. The PM decides the next step.
- Engineers and testers stop every background job they started before the final report. Watch names start with the ticket id.
- An out-of-scope P1 is never pushed silently: the engineer comments the P1 and its scope argument and reports `In Review · needs PM scope call`. The PM decides before a tester starts.
- Tickets with screenshots, visual baselines or e2e checks on counts and dates must say how each shot gets fresh data, a test clock and no leftovers, and ask for N unchanged reruns green.
- Pre-pick triage: a missing cited path, or a named file, setting, preset or config that does not exist, sends the ticket to the planner to fix the text before anyone claims it. The planner checks each named thing exists before filing.
- Merge groups stay small (about 5) when they carry a shared UI or dependency change, since per-PR CI skips most jobs on drafts.

### Fixed

- `fleet log add` refuses a row that repeats one already in the log (same agent id and outcome, or same project, ticket, role, executor and outcome within 10 minutes). `--force` logs a real second session.
- Backfilled usage rows keep the failure cause and task kind of the row they copy, so a test failure no longer looks like a second failure without a cause.

## [2.6.0] - 2026-11-01

Two fixes from one night's run: the machine gate held every spawn for 3 hours on a Mac that had plenty of free memory, and one engineer left 28 copies of the same wait running.

### Added

- `fleet watch <name> --until '<test>'` and `fleet watch <name> -- <command>` run a background wait under a name. A second start under a name that is still running starts nothing and exits 75, with the holder's pid and output file. `--show`, `--list` and `--stop` read and end them. Engineers and testers wait only through it (standing brief), and the PM waits for CI with `fleet watch <TICKET>-ci -- gh run watch <id>`.
- The sweep flags duplicate waits: the same `until` or `while ... sleep` loop running more than once from the repo. `--kill` keeps the newest copy.

### Fixed

- On macOS the gate no longer reads "swap nearly full" as critical. macOS adds 1 GB swap files as it needs them, so less than 1 GB left is normal once any swap is in use, and pages from apps open for days sit there at no cost. Swap in use now counts as tight at most. The kernel's memory-pressure level (warn closes, critical is critical) and the swap-out rate since the last probe (`fleet.resources.swapout_mb_s`, default 5, 25 and 100 MB/s) decide. Linux, Windows and a Mac that gives no pressure reading keep the old rule.

## [2.5.0] - 2026-10-30

Fewer rework rounds. In one run, three tickets took 2 to 4 test rounds each. Every round fixed only the one case the tester named, a tester approval was overturned by the group review, and the bugs it found were already in the engineer's own notes.

### Added

- `fleet.tool_caches` config: a short `tmpdir` for Jest, Nx and temp files, so a repo on an external disk stops filling the internal one. Lanes and gates get `TMPDIR` from it, `fleet status` names a Jest cache over its limit, and `fleet-sweep.sh --caches` (or the launchd job from `fleet-cache-sweep.plist.template`) clears old caches, temp folders and Docker's build cache. A Jest cache had reached 26 GB.

### Changed

- High-risk PRs (money, schema, API, auth, privacy, audit): a tester APPROVED does not count until the PM's focused review is back clean. That review runs on a different executor from the engineer's. The PM reads the engineer's open notes first, and any note touching totals, balances, permissions or written data is a must-fix before the tester starts.
- Rework briefs ask for the whole class: every path, state and call site with the same shape, listed in the handoff as `class checked:`. Testers name the class with each finding, and the retest tries each one.
- A rework that misses the same class twice moves to a different, stronger executor.
- Two reworks is the cap, and hitting it counts as a fleet defect. Before a third round, the PM finds which step let it through (ticket, build, test, review or the PM's own briefs), logs it with a change to that step, and puts round 3 to the owner. Round 3 fixes the design, on a stronger executor.
- A tester finding the ticket never asked for is a PM scope decision with a rule for the whole class, never a one-case Rework.
- Rework and retest briefs point at one written case list on the ticket.
- When group PRs skip the full suites, the group builder runs every test file that covers changed code, not only the specs the tickets name.
- No release waits on one ticket by default. The PM tells the owner what holding costs, and a ticket with no user-visible change doesn't hold a release unless the owner says so.

## [2.4.1] - 2026-10-29

### Fixed

- 2.4.0 wrote the worktree folders into an untracked `.watchmanconfig` `ignore_dirs` at the repo root. watchman then treats the repo root as the project for every worktree, so Jest inside a worktree found no tests and a pre-push hook passed green with three failing tests. `fleet status` and `run-lane` no longer write any watcher config. The warning now says to drop the watch and turn watchman off for Jest, and the PM docs forbid the `ignore_dirs` fix. If 2.4.0 wrote the file in a repo, delete `<repo>/.watchmanconfig` and the `/.watchmanconfig` line in `.git/info/exclude`.

## [2.4.0] - 2026-10-29

A machine gate that works on any OS and is enforced in code. On 2026-10-29 a 12-core, 32 GB Mac reached a load of 72 with 900 MB of swap left, running only a terminal, Docker and four fleet sessions. The biggest process wasn't a fleet session. watchman, the file watcher Jest uses, held 11 GB: its watch on the repo root covered every worktree's node_modules, and lane churn made it re-crawl the tree 5,863 times. The old gate read one macOS number, ignored swap, and was prose the PM skipped: four sessions were spawned at load 26.

### Added

- `fleet resources` (`core/scripts/fleetres.py`, standard library only). It measures memory the OS can still hand out, swap against RAM, load per core (CPU busy on Windows) and free disk on macOS, Linux (cgroup limits included) and Windows. Limits scale to the machine and can be set in `fleet.resources`. Levels: ok, tight, closed, critical (exit 0 to 3). It names the biggest processes, marks the fleet's own, and says what each usually is and whether its fix is safe (watchman, Nx daemons, headless browsers, VMs, browser tabs, indexers). It warns when a file watcher is rooted over the worktrees.
- "Room for N heavy": how many more engineers or testers with a server, Jest or a browser the machine can take, from free memory less a reserve, capped by cores and `max_heavy`.
- `fleet resources --wait`: blocks until the gate opens, at most 4 minutes. Briefs use it before Jest, Playwright or a server, in place of `uptime` arithmetic.
- `--gate heavy|light` for scripts.
- Briefs run Jest with `--no-watchman`.

### Changed

- `run-lane` defers a lane while the gate won't admit it (exit 75, `resources <level>` in the error). `--ignore-resources` skips the check.
- The usage-pacer hook holds an engineer or tester Claude spawn on the same rule, and any fleet spawn at critical. The owner can switch it off with `resources-off` in `PLANE_FLEET_HOME`.
- `fleet status` opens with a `machine:` line, the reasons, safe fixes for machine hogs, and watcher warnings.
- `fleet-sweep.sh` prints the machine gate instead of the macOS-only check. `--min-free-mem-pct` and `--min-disk-gb` still override it for one run.
- PM: a new hard rule, "never spawn past the machine gate", and a critical-level procedure: sweep, apply the safe fixes, tell the owner what is left, and only then stop the newest session's test run or server.
- Standing brief: "Share the machine" uses `fleet resources --wait`, and no session starts a file watcher in a worktree.

## [2.3.0] - 2026-10-28

Fewer rework rounds, and a machine that doesn't choke. Measured on one project from 2026-10-26 to 28 (34 tickets): only 12 shipped in one round and 14 took three or more. Rework took at least 15 of 25 engineer hours.

### Changed

- The engineer's self-review now loops on P2s as well as P1s. When the brief carries the PM's focused review prompt, the engineer runs that one too, until one full pass reports neither. A P2 the engineer thinks doesn't apply goes to the PM before the push; on money, privacy, auth and audit tickets it blocks (`engineering/engineer/skills/open-pr.md` §3b).
- For every finding, the engineer fixes the whole class: every writer of the field, every booking path, every caller, found by searching the whole repo. The sites checked go in the handoff, and the report line shows the focused pass count (`engineering/engineer/role.md` §6).
- The PM writes the focused review prompt into every engineer brief: the ticket's invariants, the findings deferred to other tickets, and the failure kinds that matter (`core/pm/skills/spawn.md`).
- The PM runs that review on every money, schema, API, privacy, auth and audit PR while the tester works, sends any finding to the running tester, and routes one Rework with everything instead of two (`core/pm/skills/spawn-tester.md` §4). On one project it found a P1 or P2 the tester's blind pass had missed on four PRs in a row.
- After a third round, a ticket isn't patched again. A fresh `opus` engineer rebuilds it against three to five written invariants, or the planner splits it (`core/pm/skills/pick.md` §2).
- A timed-out lane's commits are judged by the fallback engineer (keep, squash or rewrite) before anything is built on them (`core/pm/skills/spawn.md` §3, step 5).
- A failed group PR fixed in place: easy fixes push first, each investigation gets its own lane, every lane gets a check at 30 minutes, and at most one other heavy session runs meanwhile (`core/pm/skills/merge-queue.md` §5).
- The PM never sums up open findings as "nothing serious". Each one is named, with where it went (`core/pm/role.md` §7).

### Added

- A CPU load gate. No heavy spawn while the 1-minute load is over twice the core count, and at most 4 heavy sessions at once. Every session runs Jest at `--maxWorkers=2` and waits out a high load before starting Jest, Playwright or a server (`core/pm/skills/spawn-tester.md`, `engineering/references/standing-brief.md`). Four heavy lanes plus two pre-push hooks had taken a 12-core Mac to a load of 108.
- Ticket section §3c, invariants and every path they cover, required on money, concurrency and audit tickets. Rules the owner has to decide get decided there, not in review (`core/planner/skills/write-ticket.md` §3).

## [2.2.0] - 2026-10-26

### Changed

- Schema tickets build in parallel when the models they touch don't overlap. Before, one schema ticket held every other schema ticket from build to deploy, about 1.5 to 2 hours each. Only the merge is still serial: one schema PR per train, and the next one rebases and re-stamps its migration folder before it merges (`core/pm/skills/pick.md` §2, `merge-queue.md` §5).
- Engineer briefs on a schema ticket name the other schema tickets' models as off-limits and ask for an additive-only migration in its own folder. A migration that drops, renames or rewrites data still builds alone (`engineering/engineer/skills/investigate.md`).
- Testers take the client screenshot and attach it through the Plane MCP only. When the MCP refuses a local file, they save it to `~/.cache/plane-fleet/shots/<IDENTIFIER>-<n>.png` and name that path in the verdict comment. They never open Plane in a browser, never guess its web address, and never open a tunnel or upload host to get a public URL (`engineering/tester/skills/verdict.md`, `engineering/tester/role.md`, `core/references/non-claude-adapter.md`).

### Added

- `fleet.parallel_schema` in the project config: how many schema tickets may build at once. Default 2.

## [2.1.0] - 2026-10-26

### Added

- Antigravity as a lane executor (`fleet antigravity ...`, the `agy` CLI on a Google AI plan). Models: `gemini-4-argon`, `gemini-3.8-flash`, `claude-opus-5-5`, `claude-sonnet-5-5`, `gpt-oss-120b`, with `--effort`. Opt-in: no candidates list names it by default.
- A live meter for it: `agy -p /usage`, cached 5 minutes. Its three pools (Gemini, Claude and GPT, Argon) are judged apart, so `pick` and the lane gate look at the pool of the model being picked. `fleet budget check antigravity --model <m>` does the same by hand.
- `fleet antigravity-setup`, run once: registers Plane with agy through `fleet mcp-exec plane`, which reads the server entry from `~/.claude.json` at start so no key is copied, and links the lane guard plugin into agy.
- The lane guard, an agy `PreToolUse` hook that acts only in fleet lanes. agy cannot set tools per run and its own denials end a headless run, so every lane runs with skip-permissions and the guard denies browser tools, other MCP servers and, in read-only lanes, writes, unlisted commands and Plane writes. A denial reaches the model and the lane still ends on its report. `result.json` says whether the guard ran and what it denied.
- The adapter page covers Antigravity.

## [2.0.0] - 2026-10-25

### Breaking

- The plugin and its skill are renamed `plane-fleet` → `fleet`. Reinstall it under the new name. A linked install relinks `skills/plane-fleet` and each agent card.
- The fleet is organized in sections: `core/` (PM, planner, board specialist, scanner, solo mode, the `fleet` command, shared references), `engineering/` (engineer, tester, their references and scripts) and `social/` (planned). Every role is a folder with `role.md` and `skills/`, one file per thing it does, read only when that step comes.
- The role skills `team-pm`, `team-engineer`, `team-tester`, `team-ticket-writer` and `solo-ship` are gone as separate skills. Start the PM with `/plane-fleet run`; the others are role files reached through `fleet` (table in `SKILL.md`). The ticket writer is now the planner's `skills/write-ticket.md`.
- `scripts/lanes/run-lane.sh` is now the `fleet` command in `core/scripts/`, with `scripts/fleet` as its short path. The old path still forwards to it for this version.
- Agent cards sit in `agents/<section>/`. `fleet-plane` is renamed `fleet-board`. A plugin install names them `plane-fleet:<section>:<agent>`.

### Added

- `fleet-scanner`, a read-only agent for counting, triage and log reading on behalf of the PM and planner.
- A README per section.

### Changed

- Agent cards are short pointers; each role's procedure lives in its `role.md`.
- The engineer's, tester's and PM's long role files are split into skill files by their existing sections, text unchanged. Section numbers (`§3`) stay, and references between files name the file.
- The state folder keeps its name, `~/.config/plane-fleet` (`PLANE_FLEET_HOME`), so the log, cost cache and overrides carry over. Hooks and `cost` still recognize sessions and log rows from before the rename.

## [1.6.0] - 2026-10-25

### Added

- `hooks/pm-recompact.py`, a `SessionStart` hook on `compact`: in a PM session it adds the live `run-lane.sh status` and the PM's hard rules to the compacted context, so the PM continues from facts, not from the summary.

### Changed

- The PM runs with `claude --autocompact 300k`. Its context grew about 1.3k tokens a call, to 650k by call 400, and calls over 400k were 48% of PM spend; the default window on a 1M model compacts near 967k.

## [1.5.0] - 2026-10-25

### Added

- `hooks/cache-keeper.py`: in fleet agents, refuses a foreground Bash timeout over 270000 ms and a Monitor deadline over 270000 ms (or none), and tells the agent to run the job in the background and check it every 4 minutes. An agent's prompt cache lives 5 minutes; waits past it made the next call rewrite the whole context, 12% of agent spend over a month and 24% in its last week. Refusals are logged; `cache-keeper-off` turns it off. `cost` shows the refusals next to the rewrite cost.
- `run-lane.sh status`: budget, slots and who holds them, lanes running and just ended (a dead lane is flagged), open PRs with required checks, labels and mergeability, trunk CI, and worktrees with no open PR, in one call. The PM used about 2,000 separate calls a month for these.

### Changed

- The standing brief limits every wait to 4 minutes and says how to wait longer.
- The PM never reads product code, runs builds or tests, or queries a database itself: 37% of its spend went there, on a context of 300k tokens and more. It reads the fleet with `status` and waits for CI with `gh run watch` in the background.
- On a linked install, register `cache-keeper.py` in user settings like the pacer (README).

## [1.4.0] - 2026-10-25

### Added

- `run-lane.sh free-models refresh` discovers the free models opencode serves today: no cost, tool calls, and at least `min_context`. It keeps each model's first and last day seen in `{state_home}/free-models.json`. `run-lane.sh free-models` lists them. New free models appear almost daily, some only for a short trial; 2 of the 6 listed on 2026-10-22 were gone three days later.
- `free_model_policy` in the registry: the roles that may use free models (default `scan`; a free tier may keep the prompt), the providers to ask, and how old a list may be.

### Changed

- `pick` adds every live free model as a challenger for the allowed roles, and an experiment tries the newest untried one first. A model that is no longer served drops out. Every other role loses free models, whatever a list says.
- `run-lane` refuses a free model outside the allowed roles or outside a read-only sandbox.
- The registry's static `free_models` list is only a fallback when no discovery is fresh.
- The PM runs `free-models refresh` in preflight.

## [1.3.0] - 2026-10-25

### Added

- `run-lane.sh cost`: what tickets really cost and how long they took, read from the Claude Code session files of the PM and its agents, the lanes' usage and GitHub merge times. Per merged ticket: cost, agent + PM share, first spawn to merge, hours agents worked; cost by role and by rework rounds; where the money goes (cache reads and writes, cache rewrites after a wait, first-call context, the PM's calls and context). `--ticket` prints one ticket's sessions in order, `--json` gives the data.
- `cost --backfill [--dry-run]` writes the real usage onto Claude spawn rows, so the scoreboard compares Claude and lanes on the same tokens.
- A `prices` block in the executor registry: API list prices per model, used only by `cost`. A model without a price shows tokens only.
- `log add --cause missed|ticket|spec_changed|environment`, required on every `verify_fail`. Of 114 test failures logged before this, none had a cause.
- `fleet.cost.claude_project_dirs` in the project config, for a repo whose old sessions sit under another folder name.

### Changed

- The PM logs a Claude spawn's `agent_id` and duration, not its `tokens`, names every spawn `<role> <TICKET>`, and runs `cost --backfill` and `cost` in preflight.

### Fixed

- The `tokens` a Claude spawn row carried is the size of the agent's last call, not its spend: measured 2026-10-25, a median engineer session processed 9.8M tokens and a tester 14.3M, 44 and 56 times the logged figure. The docs that built cost claims on it are corrected: the agent types' start is about 17k tokens of context against 72k for `general-purpose` (1.2.0 said 23k against 40k), and the fixed cost of a ticket is now given in measured dollars.
- `cost` keeps a summary of each session it reads, so a session still counts after Claude Code deletes its file (30 days by default).
- A repo that moved had its old run-log rows counted twice: the copy under the new Claude projects folder got a new `source_key`. On one project that was 459 of 1,442 rows, so the scoreboard, reports and promotions worked on doubled samples, and `seed` would copy the rows in again. A legacy row's identity no longer includes the folder.

## [1.2.0] - 2026-10-25

### Added

- Four agent types in `agents/`: `fleet-planner` plans right-sized tickets, `fleet-plane` files and reshapes them on Plane, `fleet-engineer` and `fleet-tester` run the existing roles. Each carries only the tools its role uses. Measured on one project: a spawn starts at about 23k tokens, against about 40k for `general-purpose`.
- Shape rules in `engineering/references/ticket-rules.md` §2: one outcome per ticket, end to end; never split by layer while under the ceiling; siblings on the same screen or component ship together.
- opencode lanes can use opencode's free models and the Z.ai coding plan as `provider/model`. Free models cost 0 in the cost units. Model families ignore the provider prefix.
- `disable_plugins` in the executor registry turns off Codex plugins in a lane. The browser and computer-use plugins bring `cua_repl`, which drives the owner's real Chrome and desktop.
- Every lane writes a small status file under `{state_home}/lanes/`, so a status view can list live and finished lanes without knowing each lane's `--out`.

### Changed

- The PM spawns `fleet-engineer` and `fleet-tester` by `subagent_type`, and sends new work through the planner and the Plane specialist instead of writing tickets itself.
- The ticket floor is about 150 changed lines, up from 50.
- The usage pacer also gates spawns of the four agent types.
- `fleet-sweep.sh` finds slot scratch dirs by `fleet.slot_scratch_prefix` (default `/tmp/<identifier>-slot-`), not one hard-coded project name.
- Examples in the rules and roles name no project.
- Effort is part of a candidate: `executor:model@effort` is scored, explored and promoted on its own. `pick` returns it, `log add --effort` and lane results record it, and opencode lanes pass it as `--variant`.
- Roles on another coding CLI never open Plane in a browser, never control the owner's desktop or browser, and never upload a file to an outside host to get a link. An attachment the MCP refuses stays local.

### Fixed

- opencode lanes logged no tokens: the runner now sums opencode's per-step token counts, so their cost and size show on the scoreboard.
- A row logged with kind `*` was counted twice on the scoreboard.

## [1.1.0] - 2026-10-15

### Added

- `engineering/scripts/fleet-sweep.sh` finds what finished or dead sessions left running (servers on free slots' ports, processes in removed worktrees, Nx daemons, old headless Chromium, wait loops that can never end) and stops it with `--kill`. It also prints a spawn gate on free memory and disk. The PM runs it before every spawn.
- `run-lane.sh report --project <p> --since <iso>`: tokens per Done ticket, first-pass approval, rework rounds and the share of Done work the client can see, for one run.
- `run-lane.sh log add --from-result <result.json>` takes a lane's tokens and duration from its own file. `selftest` checks the log round trip.
- Rework rounds by ticket kind in `engineering/references/ticket-rules.md`.

### Changed

- Testers run targeted specs only. The PM's group PR runs the full server and browser suites, opened as a draft, labelled, then marked ready, so CI sees the label.
- The standing brief asks every session to leave nothing running: one browser per session, closed in a finally, no Nx daemon, and a teardown that checks ports, processes and daemons.

### Fixed

- `log add --set` dropped its values on spawn rows, so the outcomes log had outcomes but no tokens or durations.

## [1.0.0] - 2026-10-09

### Added

- Five roles that work a Plane board together: a PM that claims tickets oldest first and runs the merge queue, engineers that each take one ticket to a draft PR in their own worktree and environment slot, testers that check a PR blind in the browser and then add tests, a ticket writer, and a solo mode for one session.
- Project config in `.plane/config.json`, with a private per-user override for client contacts, server names and timezone, and `run-lane.sh config` to print the merged result.
- Executors: any role can run as a sub-session or as a background lane on another coding CLI, picked per spawn by role, task kind and remaining budget. Lanes write a `result.json` with status, report line, duration and token use, and never commit on their own.
- One budget pacer for every executor: a hard stop and a pace rule on each meter, `pacer-off` and `pace-off` switches, and a lane that has no budget exits as deferred with a resume time.
- One outcomes log for all projects, a scoreboard per role, task kind and executor, and automatic promotion or demotion of executors, written to a decisions file the owner can veto.
- A hook that holds new fleet sub-sessions when the usage window is ahead of pace.
- A Plane MCP server declared by the plugin, run from source with `uvx`.
