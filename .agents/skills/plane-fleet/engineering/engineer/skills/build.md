# engineer · build

> Part of the engineer role (`engineering/engineer/role.md`). Read it when you implement. Paths written as
> `core/…` and `engineering/…` are relative to the fleet folder, three levels above this file.

## 3) Implement

### 3f. Demo first (a UI ticket built from an approved demo)

The ticket or the work pack's `Demo:` line names a demo file and case ids. Before any code,
capture each case at the target widths (1440 and 375 unless the ticket says otherwise) in the
primary language, and map every section, control, label and footer item to a kit piece. The old
screen's layout does not carry over; only its actions, permissions and test ids do. Proof is the
`demo-compare/<case>-demo.png` and `<case>-built.png` pairs with a list of every visible
difference marked fixed or waived by a ruling (`engineering/references/demo-acceptance.md` §2).

### 3a. Path map before code (trial: `fleet.trials.path_map`)

Only when the trial is on in the project config, and the ticket changes a money, stock, state or
permission rule. Before you write code, find every place that rule runs: each entry point (create,
edit, store order, online order, exchange, retry, import), each writer of the fields it sets, each
screen that shows a preview of it. Search the whole repo, not the files you expect to touch.
Post it on the ticket as one comment that starts with `PATH MAP:`, one row per path:

| Path | Where (`file:line`) | What the ticket needs there | How a tester reaches it |
|---|---|---|---|

Rows the ticket does not cover are listed too, marked `out of scope: <ticket that owns it>`.
Then build every in-scope row, and keep the map current if you find a new path. The tester
checks every row in round 1. Why: measured 2026-11-16 on one project, most failed test rounds
were the same rule breaking on a path nobody had listed yet, found one path per round, and three
releases of "fix the class" rules did not move the rework rate (39-67% in every run).

### 3e. The work pack (with `fleet.plan_first.gates` on)

The planner wrote a work pack before anyone tested or built (`fleet pack show <T>`). Its tasks
are your list, its owned paths are your files, and every line of "Flows that exist today" must
still work when you are done: run each one, and name each in the handoff as kept. A "Data
check" gives the numbers your change must produce. A task you cannot do as written is a
`SPEC DISPUTE:` comment, never a quiet change of plan.

Build to green, then the local gate, then commit and push (`open-pr.md` §4). With the joint
check on, that push is the end of your part: no PR.

### 3d. The path list (with `fleet.rework.gates` on)

`fleet paths show <T>` prints every place the ticket's rule must hold. Fix every item in this
round, not the ones a test happens to reach, and list each with its `file:line` in the handoff.
Found a place the list missed? Fix it too and name it in the handoff under "added paths"; the
checker adds it to the list. A rework round fixes the blocking findings in the
brief and nothing else (`engineering/references/verdict-tags.md`).

### 3c. Build to the spec (trial: `fleet.trials.spec_first`)

The tester wrote the ticket as failing tests before you started (`SPEC:` comment, the
`engineering/tester/skills/spec.md` session). Those tests are the definition of done.
- **Make them green. Never change them.** Not a timeout, not a selector, not an expected value.
  The spawn hook refuses the tester when a spec file changed since the tester's commit. A spec
  test you believe is wrong (it contradicts the ticket or a contract) is a `SPEC DISPUTE:` ticket
  comment with the test, the line it contradicts and why. Then keep building: the disputed cases
  stay red, everything else goes green, and you build to what the ticket says for the disputed ones.
  Stop only when the dispute changes what the code must do (a status, a code, a rule), and then
  report `In Review · needs PM scope call`. Otherwise report the build with `disputed: case N`. The
  PM rules, the tester amends the test, and you merge the amend before your last run. (2026-12-04:
  an off-by-one in one assertion stopped a 21-file build before a line was written.)
- Run the whole spec, not only the test you just touched. A fix that turns one case green and
  another red is not progress.
- Run every regression spec the `SPEC:` table lists, and every existing spec that names what you
  changed (grep for the helper, route, permission key or field).
- Before the last run, merge `origin/<base>` into your branch (the base of your PR: the trunk, or
  the branch named in `STACKED ON:`). The tester gate refuses a branch behind its base, and
  since 4.6.23 `fleet spec green` refuses one too. This holds for every round, a fix or prereview
  round included: end with the merge, the spec run on the merge, `fleet spec green`, pre-push, push.
  (2026-12-05: 1862 and 1864 each lost a round to a fix that pushed behind develop.)
- Record the last run on the commit you push:
  ```bash
  { <the spec run command from the SPEC: comment>; echo "spec exit $? at $(git rev-parse HEAD)"; } > /tmp/<TICKET>-spec.log 2>&1
  <fleet>/scripts/fleet spec green <TICKET> --log /tmp/<TICKET>-spec.log
  git push
  ```
  A commit after that needs a new run and a new record.
- The last run is the `SPEC:` comment's full run command, word for word. Never a subset, a single
  file or a `--grep`. The handoff's spec count must equal the case count in the `SPEC:` comment
  (35 cases means "spec 35/35"). A smaller count is a P1 at the joint check and costs a round.

### 3b. Build to the case list (trial: `fleet.trials.case_list`)

Only when the trial is on in the project config and the ticket has a `CASE LIST:` comment
(`engineering/references/case-list.md`). The list is the definition of done.
- The handoff gives a pass or fail per case number, each from a real run (a command or a
  browser step), never from reading the code.
- A rule over a grid ships with ONE parametrised test over the whole grid (every width,
  language, mode, position and engine in `fleet.client_engines`) before the first push.
- Self-review passes (`engineering/engineer/skills/open-pr.md` §4.3b) start once the cases are
  green.
- Fix the cause, not the case. A fault in one cell of a grid comes back with why that cell
  differed from the others, and the fix is there.

- Small **logical** commits, conventional style, each one self-contained and building.
  Message references the ticket: `fix(orders): persist item quantities (PROJ-57)`.
- Follow the repo's own contracts/conventions (CLAUDE.md, `contracts/`, lint boundaries).
- Deliver the **whole** ticket scope. If part of it is blocked, finish everything else and say
  explicitly what was left and why — scaling scope down is the user's call, not yours.
- Frontend work: no hard-coded user-facing strings; verify every i18n key actually resolves
  (JSON nesting matches the template path) — never ship a raw key. You can check this
  statically (grep the key against the locale JSON files) without running the app.
- **A change to what a screen shows makes old specs stale.** When the ticket removes, renames
  or moves a text or a figure on screen, grep every end-to-end spec for it and update those
  specs in the same PR. (2026-11-04, one project: a release e2e run failed on a spec that still
  expected a figure the ticket had replaced on purpose.)

**The board is the only place work is tracked. Never write follow-up work into a repo file.**
File proposed follow-ups on Plane (`engineering/engineer/role.md` §6) — a markdown table of next steps in a doc is a private
list nobody works from, and it forks the source of truth.

What belongs where:

- **Repo docs** — durable reference: decisions and rationale (ADRs), rules, architecture,
  mapping tables, measured findings. Things true regardless of who does the work.
- **Plane** — every unit of work, its scope, its sequence, its blockers.

---
