# engineer · open-pr

> Part of the engineer role (`engineering/engineer/role.md`). Read it when the change is built: local gate, browser review in your slot, PR. Paths written as
> `core/…` and `engineering/…` are relative to the fleet folder, three levels above this file.

## 4) Local gate, browser review, PR — then stop, do not wait for CI

**Joint check (`fleet.joint_check.gates` on, or `JOINT CHECK` in your brief): no PR.** Build to
green, run the local gate, commit and push the branch. That is the end of your part. The tester
and the reviewer then check that pushed head, each on its own, and `fleet check merge` writes one
report. Only a clean report gets a PR, which the PM opens as a draft. So in this section:
- step 3b: one self-review pass on your own diff, as with spec first. A P1 or P2 your diff adds
  or that breaks a spec case is fixed; the rest is named in the handoff.
- **step 4b, after the push: the prereview.** Run the reviewer's own brief on another model
  against your pushed head:
  ```bash
  <fleet>/scripts/fleet prereview run <T> --cwd <worktree>     # base: your brief's Base line
  ```
  It runs the reviewer card, the work pack's bug classes, the path list and the last failed joint
  report, read-only, in a fresh process, plus two checks without a model (spec files you changed,
  files outside the pack). Exit 0 CLEAN, 3 BLOCKING (each blocking line is printed), 4 it did not
  finish. On 3: fix every blocking line and its siblings, commit, push, run it again. **Cap: 2
  runs.** Still blocking after the second, or exit 4 twice: report `CAP` with the open lines;
  the PM rules or waives (`fleet prereview waive`). A run that prints a `CLASS` line ends the
  loop at once: report `CAP · CLASS` with the open lines, even on the first rerun, and do not
  fix them one by one. The rule holds in more places than your fixes reached, and the PM sends
  one round that lists them all. In that class round, put each row's test in a new test file,
  never in a spec file the tester wrote: those are locked, and an edit there refuses the joint
  check. A row that needs a spec file changed (a fixture, a case a ruling changed) goes in your
  report as `SPEC`, and the PM sends it to a spec amend. (2026-12-05: HLMNA-1829.) Never run a third prereview. A blocking line in a spec file the tester
  wrote (a spec case that is wrong, not your code) is not yours to fix: fix your own lines, push,
  and report `SPEC` with the spec lines. The PM sends them to a spec amend (the tester's
  `fleet spec amend --report`), then you run the prereview again; that run does not count
  toward the cap. (2026-12-05: HLMNA-1861's four lines were all in its spec files.) The tester and the reviewer are refused
  until the pushed head has a clean prereview or a waiver; a test-only commit after it is fine.
  A rework round after a failed joint check skips this step: the joint recheck covers the failed
  items and the gate lets it start without a prereview.
  Your handoff carries the line it printed. (2026-12-04/05, one project: 7 of 22 tickets passed
  their first joint check, and the reviewer found 36 of the 47 blocking findings, each a full
  round with a heavy tester lane. This shows you that checklist before the round.)
- step 4: push the branch, do not run `gh pr create`. `fleet size` takes the ticket id
  (`fleet size <T>`) once a PR exists; before that, report the estimate from the work pack and
  your own `git diff --stat origin/<base>...HEAD` count.
- step 5: the ticket goes to `In Review` with the branch and the head sha in the handoff.
- **You cannot end without a pushed branch.** Commit what you have (any type the hook takes,
  `fix:` or `feat:`, never a `wip` type it refuses) and push before any report, a `CAP` or a
  blocker included. Work that is only in your worktree is lost when the worktree goes.
  (2026-12-03, one project: a ticket sat In Progress three days with unpushed work and no agent;
  another engineer ended without a PR.)
- A rework round after a failed joint check gets the whole merged report. Fix every item in
  every class it lists, push the same branch, and stop. Do not open a PR in a rework either.

1. **Local gate — run it once, through the push.** The repo's pre-push hook runs exactly
   `quality.pre_push`. Don't run the gate by hand and then push, which runs it again. On
   2026-09-29 that double run cost about 8 minutes between commit and PR. While iterating, run
   only the spec files you touched (`nx test <project> --testPathPatterns <file>`), and lint or
   typecheck only the project you changed. The full gate runs once, when you push (step 4), and
   you push once, after the last review pass (standing brief, "Run each check once per commit"). First make sure the hook is installed in your worktree:
   `ls .husky/_` and, if it's missing, run `npx husky` (hooks silently skip in a fresh worktree).
   If the hook is missing and can't be installed, run the gate by hand once instead. Never
   bypass hooks (`--no-verify`); if a hook is wrong, fix the hook. Set `NX_DAEMON=false` and your
   slot's `NX_CACHE_DIRECTORY` first.

2. **Run it in your slot and look at it.** Bring up your slot with the repo's recipe
   (`fleet.slot_recipe` in config): your ports, your slot DB, migrated and seeded, server and
   client from your worktree. If `fleet slot-template clone <slot>` succeeds, skip migrate and
   seed; otherwise run the recipe (standing brief). Check the slot is free first; if a port or the DB is taken, stop
   and report — never fall back to the shared ports.

   Then review your own change in a browser (your own Playwright/Chromium, never the owner's
   Chrome):
   - walk every acceptance criterion **as the role it is about**, not owner
   - **every role, language and entry point the DoD names, not the first one that works.** If
     the DoD names two roles, walk both. If it names two languages, walk both. If
     the screen opens from the list and from a detail page, open it from both. A combination
     you skip goes in your handoff as `not walked: <what> (<why>)`. It never goes silently.
   - **a ticket that says "everywhere", "all", or "every X" needs a scripted sweep**, not a look
     at the sites you remember. Write the grep/AST search that finds every instance, run it
     after your change, and paste the command and its (empty or allowlisted) output into the
     handoff.
   - **a rework fixes the class, not the reported case.** For each finding, search for every
     other path, state or call site with the same shape, fix them all, and list each one in the
     handoff as `class checked: <where> (fixed | already fine)`. A rework that fixes only the
     named line comes back.
   - the empty state, the error path, the other role, the default locale (`i18n.default`;
     right-to-left if it is one)
   - no raw i18n keys on screen, no console errors, no 4xx/5xx you did not expect
   - fix what you find, re-run the gate, look again

   Why this is spelled out: in the 2026-09-29→10-01 run, 7 of 7 rework fails were thoroughness
   gaps (a missing retry button, a focus bug, a confirm that survived Back, a missing print total),
   one role, one language or one path. A "one digit style everywhere" ticket failed twice because
   each pass fixed only the sites the engineer looked at.

   Take a screenshot per criterion for your handoff. This is **your** check. It does not replace
   the tester's, and the tester will not read it before doing their own. Write down plainly
   anything you could not reach.

3. **Tear down the slot** — stop both servers, drop your slot DB, free the ports. A slot you
   leave running blocks the next session assigned to it. Then run
   `<fleet>/scripts/fleet slot verify-clean <slot> --cwd <repo>`. Exit 3 lists what is left:
   clear it and run it again. Its one line (`slot A clean: ...`) is the teardown part of your
   report, pasted as printed. Never write that sentence yourself.

   **3b. Independent code review, before you push.** Commit, then run a fresh review of your
   whole diff against the trunk:
   ```bash
   codex review --base origin/<trunk> > /tmp/<TICKET>-review.md 2>&1   # or your TMPDIR
   ```
   It runs in a new process with none of your reasoning, so it is not you marking your own
   work. Start it in the background as soon as you commit, next to your narrow tests, so it
   costs little wall time.

   **When your brief carries a focused review prompt, run that one too**, the same way:
   `codex review "<the prompt from your brief>" > /tmp/<TICKET>-review-focused.md 2>&1`. It
   names the ticket's invariants and the findings already deferred elsewhere, and it is the
   review the PM runs after you. A generic pass calls a PR clean far more often than a focused
   one does.
   - **Read each pass through `<fleet>/scripts/fleet findings <file>`**, never the whole file.
     It prints one count line and the findings; the file holds every file the reviewer read.
     Exit 4 means the review did not finish, which is not a clean pass.
   - **When `fleet.trials.spec_first` is on: one pass, on your own diff.** A P1 or P2 blocks only
     when your diff introduces it or it breaks a spec case. Fix those, run the spec again, and
     push. Anything else the review finds is a follow-up (`engineering/engineer/skills/follow-ups.md`),
     named in the handoff, never another loop. (2026-11-22, one project: HLMNA-1519 took seven
     engineer rounds and HLMNA-1575 six, each pass of an open-ended review finding something new
     outside the ticket.) The rest of this list applies when the trial is off.
   - **Every P1 and every P2: fix it, commit, and run both reviews again.** Repeat until one
     full pass of each reports no P1 and no P2. Report how many passes it took.
   - **Soft cap: 2 passes, or `fleet.session_soft_cap` tool calls in the session (default
     300).** If the second self-review pass still has findings, or the session nears the cap,
     stop looping. Commit and push
     what you have, post a ticket comment with what is done, what is open and every finding
     left, and report `CAP` (`engineering/engineer/role.md` §6). The PM decides the next step:
     another round, a split, a scope call or a stronger executor. (2026-11-01, one project: one
     UI ticket took 576 tool calls, 7 self-review passes and $20 in one engineer session.)
   - **Fix the class, not the line.** For every finding, find its siblings before you fix it:
     every writer of that field, every path that books that money, every caller of that
     function (grep the whole repo, not the files you touched). Fix all of them, and put the
     list of sites you checked in the handoff.
   - **A P2 you believe does not apply: stop and ask the PM before you push.** Never leave one
     open with a note. On money, privacy, auth and audit tickets a P2 blocks.
   - **A P1 you judge out of scope is never pushed silently.** Push the branch and open the
     draft PR as usual, then comment on the ticket: the P1 as the review wrote it, and your
     scope argument (which ticket owns it, or why the ticket never asked for it). Move the
     ticket to `In Review` and report `In Review · needs PM scope call`. The PM decides before
     any tester starts. (2026-11-01, one project: an engineer pushed a PR with two P1 findings it
     judged out of scope without asking, and the rule says an open P1 goes back before a tester.)
   - P3 and style notes: your call.
   - A finding that is real but outside the ticket goes through `engineering/engineer/skills/follow-ups.md` §5 (file it, don't work it).
   - The review being unavailable (CLI missing, auth error) is a blocker to report (`engineering/engineer/role.md` §7), not a
     step to skip.

   Why: on 2026-10-15/16 two Sentry tickets each passed engineer and tester, then the group
   review found 5 privacy defects, then 2 more, then a race. That was three full
   engineer + tester rounds, about 50 minutes each, for defects a 5 to 10 minute review on the
   engineer's own diff would have caught in the first run.

   Why it loops on P2s and wants the whole class (2026-10-26 to 28, one project, 34 tickets):
   only 12 shipped in one round and 14 took three or more; rework was at least 15 of 25
   engineer hours. Each review pass found one or two new issues next to the last fix. One
   audit event was missing on one path, then on a second, then written twice on a third
   (9 rounds). Two P2s left open "on purpose" came back as blockers.

4. Push once, after the last clean review pass. Review fixes stay local commits until then. The
   hook runs the full gate here; a failure means fix and push again. With the joint check on,
   stop after the push: no PR (above). Otherwise open the PR:
   ```bash
   git push -u origin <branch>
   gh pr create --draft --base <trunk> --title "<type>(<scope>): <what> (<TICKET>)" \
     --body "<what / why / how you checked it: gate + browser walk>"
   ```
   **Always open it as a DRAFT, and leave it one.** On repos whose CI skips heavy jobs for drafts, a draft runs only the cheap checks, and the full CI runs once, on the PM's
   group PR. Nobody marks a single ticket's PR ready (owner, 2026-10-16), and nobody adds the
   e2e label to it: the full e2e suite runs on the release PR to production. Take the gate lock
   before the push (standing brief). Your local pre-push gate already ran the full suite. A rework
   engineer pushes to the same draft PR and leaves it as a draft. If the PR is already ready (a
   rework after approval), leave its state alone.

   Then measure it: `fleet size <PR>` prints code lines and files, with tests, docs and lock
   files counted apart, against the ceiling (`fleet.size`, default 2,000 lines or 20 files). Put
   its first line in the handoff. When it says OVER, write `OVER SIZE` at the top of the handoff
   and name the outcomes that could leave the PR, so the PM can send it to the planner before a
   tester spends a session on it. (2026-12-01, one project, 92 tested tickets: over the ceiling
   58% came back for rework, under it 21%.) If you see the diff pass the ceiling while you
   build, stop and report it then. Finishing a ticket that will be split wastes the session.

5. **Ticket → `In Review`** (priority preserved), post the handoff comment (`engineering/engineer/role.md` §6), hand back.
   Do **not** poll `gh pr checks`. CI runs on one self-hosted runner and queues behind every
   other push; waiting for it inside your session re-serializes the work. The tester starts on
   your PR now, and the manager checks CI in the merge queue.

6. **Remove your worktree and your local branch** once the branch is pushed. Not in the
   one-owner flow (your start file says so on its first line): there both stay, because the
   flow works on in them. Elsewhere the PR lives on
   the remote, and a rework engineer starts from `origin/<branch>`:
   ```bash
   cd <repo-root> && git worktree remove .claude/worktrees/<slug> --force
   git branch -D <branch>     # safe: it's on origin; check `git ls-remote --heads origin <branch>` first
   ```
   Never stash to set work aside. Commit it (WIP is fine) and push. A stash is invisible to
   everyone else and outlives its reason. (2026-10-02: 96 local branches and 3 stashes up to 4
   months old had piled up in the main checkout, all of it already landed or abandoned.)

---
