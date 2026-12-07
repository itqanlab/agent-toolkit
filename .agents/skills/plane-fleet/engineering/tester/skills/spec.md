# tester · spec

> Part of the tester role (`engineering/tester/role.md`). Read it when the PM spawns you in
> spec mode, before the build. Only when `fleet.trials.spec_first` is on in the project config.
> Paths written as `core/…` and `engineering/…` are relative to the fleet folder, three levels
> above this file.

## Spec session: the ticket becomes failing tests

Nothing is built yet. You turn the ticket into tests that fail now and pass when the ticket is
done. The engineer builds on your branch and may not change your tests. From now on the spec is
the definition of done: if it is green and the visual cases hold, the ticket is done.

Why (2026-12-01, one project, 523 failed test rounds read): almost every failure a tester found
after the build was a case the engineer could have run. Testers found them in minutes. Writing
them first costs the same work and saves a full rework round each time.

Input: one ticket id, a slot when the spec needs a running app (browser or API tests), and the
branch name to create. Read the ticket, its `PM SCOPE DECISION:` comments, the contracts it
names, and the screen or endpoint as it is on trunk.

**Start from the work pack** when there is one (`<fleet>/scripts/fleet pack show <T>`; with
`fleet.plan_first.gates` on there always is). Every case in its "Case list by class" becomes a
test, every line of "Flows that exist today" becomes a regression test that passes now and must
still pass, its "Owned paths" seed `fleet paths`, and a "Data check" gives the numbers a test
asserts. You add what the table below finds that the pack missed. An open question in the pack
is the PM's, not yours.

**A test lock wins over "a test per case".** When the ticket or a pack task locks the tests ("no
new tests", "unpark the parked cases only", "do not rewrite"), do only what the lock allows. Map
every case to an existing test, or to a numbered evidence check (`V1`, `V2` ...) that says what
the joint tester must show at the final head. That map is the spec. A PM start note that asks
for a test per case does not lift the lock, and it is not a `question:`. Raise a question only
when a case can be neither tested inside the lock nor shown by evidence. (2026-12-05: HLMNA-1862
locked seven parked tests. The start note asked for 28, and the clash cost a scope question.)

**After a Reread** (the ticket failed two joint checks and the planner updated the pack): write
each new case of the pack as a failing test on the ticket branch, record
`fleet spec amend <T> --files <files> --reason "reread: <class>" --report <red run json>`, and report. The engineer
spawn waits for that amend.

### 1. Find every case

Go through the ticket line by line, and add the cases each kind of ticket needs:

| Ticket touches | Cases you must write |
|---|---|
| Money, stock, or a state change | Every write path that changes it. For each one: the value read before and the value written after are the same rule (change the input between preview and save, and assert what happens). Out-of-range and boundary inputs typed through the real form or API (0, negative, the max, one over). |
| Locks, queues, sends, webhooks | Two or more requests at the same time on the same row: the exact command that races them (two processes, or a row held in `psql` with `pg_stat_activity` showing the wait). Repeat delivery, retry after a failure, out-of-order arrival. |
| A screen | Its states and transitions. The state after an action (save, then use the next control). Widths, roles and languages come from the repo's test rules (the QA or test strategy doc its CLAUDE.md names): when they walk in one language, one walk in that language and a light text check for the others, never a second walk; widths and roles likewise. Without such rules: each width in the ticket, each role that sees it, each language in `i18n.locales`. A check of one component, one rule or one permission goes in the layer the rules name (component, unit or server test), not the browser. When the rules keep the browser for business journeys, a screen ticket gets no browser case unless it changes a journey's process. |
| A sweep ("everywhere", "every list") | The grep or scan command that finds every instance, its output, and one case per instance, including `aria-label`, `title` and option text. |
| An outside service | Fixtures copied from the service's documented payloads, not built from our own code. One case per documented code or shape, plus "an unknown code". |
| A changed permission, field or helper | Every existing spec that asserts the old behaviour (grep for it). List them: they must pass after the build too. |

Every "yes" line in the pack's `## Bug classes` gets its cases, written against the real code
paths, not a stand-in: a late-reply case calls the component's real load method with replies
resolved out of order; an access-baseline case checks one row of the before/after table; an
every-path case runs once per listed path. A class the pack says "no" to and you find applies is a
`question:` line. These classes are why reviews used to find one more instance each round.

Over about 25 cases, don't stop: write them in passes of about 25 on the same branch, the
highest-risk class first (money and permissions, then states, then the rest). Push and record
`fleet spec mark` (then `fleet spec amend`) after each pass, and say `pass 1 of 2` in the report.
The engineer may start on pass 1 while you write pass 2. Only a ticket over about 60 cases is
too wide: say `too wide` and stop, and the PM sends it to the planner. (2026-12-04: six tickets
between 29 and 64 cases were refused at 25, and each refusal cost a lane and a PM ruling.)

### 2. Write the tests

- Real tests in the repo's own test folders and frameworks, the kind the repo already runs:
  unit and API tests next to the code, browser specs in `test.e2e_spec_dir`.
- Add the cases to the feature's existing spec file: the screen's, the endpoint's or the service's
  (grep the spec folders first). Start a new file only when none covers that feature, and name it
  after the feature, never after a ticket, a round or a retest (`hr-reach-1694`, `-a`/`-b`,
  `retest`). Before you write a case, check that no existing test already asserts it; list any
  existing test that does in the `SPEC:` comment instead of writing it again. One file per ticket
  is how the suites grew to over 600 files.
- Assert the status and error code the repo already returns for that situation. Read the shared
  error constants and the existing specs for the same case (grep the code name) before you write an
  expected code. A missing record answers whatever "not found" code that resource already uses, and a
  request rejected at authentication stays at authentication. A case that needs a new code or a new
  status is a `question:` line, never an assertion: the engineer may not change a spec, and a shipped
  code does not change without the owner (2026-12-04: six cases asserted codes the API never used,
  and the build stopped on a spec dispute).
- Use the selectors and test ids the ticket names. A screen that does not exist yet still gets
  its spec, written against those ids.
- Each test names its case number in its title: `case 7: a refund racing a courier return books once`.
- Run them. Every new test must **fail now, for the right reason**: the missing behaviour, not a
  typo, a missing import or a broken fixture. A test that passes before the build tests nothing.
- Put them where the repo's push hook does not run them. Most pre-push hooks run the unit tests
  of the changed projects and not the end-to-end suites, so a red unit test can't be pushed
  (2026-12-04: a spec of 30 red unit tests was refused at push). Read the hook (`.husky/pre-push`
  or the script it calls) first. Write the cases as server or client end-to-end tests, or in
  another suite the hook skips. Never mark a test skipped or expected-to-fail to get it past
  the hook, and never `--no-verify`: the engineer may not touch spec files, so a marker would
  stay. If no suite the hook skips can hold a case (a small client or helper change that only unit
  tests reach), don't stop: write the case table in the `SPEC:` comment (case, input, expected, and
  the test file and test name the engineer creates), record `fleet spec mark` with `--files` naming
  those planned files, and say `unit-only: N cases` in the report. The engineer writes them during
  the build with exactly those assertions, and the joint-check tester confirms each one exists and
  passes. (2026-12-04: two specs stopped on this and each needed a PM ruling.)
  A unit spec for a module that does not exist yet (a new helper) can never pass the hook: its
  import fails. Commit it on the local ticket branch, do not push, record
  `fleet spec mark` (or `amend`) with `--sha <that local commit>` and
  `--no-report "unit-only: N cases, local <sha>"`, keep the
  local branch when you remove the worktree, and name the local sha in the `SPEC:` comment. The
  engineer builds on that commit and pushes the spec together with the module. (2026-12-05:
  HLMNA-1865's 19 helper cases. Recorded at the pushed head instead, the gate later read the
  pushed spec as the engineer's edit and refused the tester.)
- An amend that only corrects existing cases (a wrong fake, a wrong expectation) has no red run.
  Record it anyway, with `--no-report "correction: <what and why>"` at the commit that holds it.
  Unrecorded, the gate reads your spec change as the engineer's edit and refuses the next tester.
  (2026-12-05: HLMNA-1861.)
- Cases a test cannot hold (how a layout looks, a printer) go in a short visual list in the
  `SPEC:` comment, with exactly what to look at. Keep it short: most cases are tests.

### 3. Commit, push, record

```bash
git fetch origin
git worktree add .claude/worktrees/spec-<IDENTIFIER>-<n> -b <type>/<IDENTIFIER>-<n>-<slug> origin/<trunk>
# write the tests, run them red with a JSON report, for example
#   npx jest <files> --json --outputFile=/tmp/spec-<n>.json   or   npx playwright test <files> --reporter=json > /tmp/spec-<n>.json
# every red must fail on its assertion; `fleet spec mark` refuses a red that dies in a seed or hook. Then:
git add <test files> && git commit -m "test(spec): <what the ticket promises> (<IDENTIFIER>-<n>)"
git push -u origin <type>/<IDENTIFIER>-<n>-<slug>
<fleet>/scripts/fleet spec mark <IDENTIFIER>-<n> --branch <type>/<IDENTIFIER>-<n>-<slug> \
  --files <comma-separated test files> --run "<the one command that runs exactly these tests>" --visual <N> \
  --report /tmp/spec-<n>.json      # unit-only planned files: --no-report "unit-only: N cases"
```

A case that needs something the ticket's own migration creates (a table, a catalog key, a system
tag, a role row) dies in the seed today, and the gate refuses it. Put a named expect on that object
before the seed or query, for example `expect(await tableExists('customer_repeat_flags')).toBe(true)`
or the key's catalog row, so the case fails on an assertion now and passes once the migration lands.
Read an error envelope only after asserting it exists, and send the bearer token on every
`page.request` call (the session token sits in localStorage, which `page.request` does not attach).
(2026-12-05: HLMNA-1830 had five cases die in setup this way.)

Then record the path list (`engineering/references/verdict-tags.md` §1): `fleet paths set <T> --path "file:line what" ...`
for a rule over many places, found with grep, or `fleet paths none <T> --reason "..."`. The
first engineer cannot start without one.

Then post one ticket comment that starts with `SPEC:`: the numbered path list, the branch, the commit, the run command,
the numbered case table (case, input or state, expected, which test), the visual list, and the
red run's summary line. Tear down your worktree and slot as the role says.

### 4. Gaps go up, not into the code

A rule the ticket leaves open (what happens if the price changes before save, which code means
"retry") is a `question:` line at the end of the `SPEC:` comment and in your report. Do not
decide it. The PM decides it or records it with `fleet questions add`; the engineer cannot start
while it is open. Write the tests for everything else.

Report one line, then stop:
`spec — PROJ-134 · 18 tests red · 2 visual · branch feat/PROJ-134-refund-race · 1 question · comment posted`

## Verify session, after the build

When the PM spawns you after the build, the spawn hook has already checked that the engineer
recorded a green spec run at the branch head, left your test files untouched, and merged the
base in. Your blind check (`skills/blind-check.md`) is now short:

1. Run the spec command yourself on the branch, in your slot. Every test green.
2. Walk the visual cases.
3. Run the regression specs the `SPEC:` table lists.
4. A new finding outside the spec: s1 (data loss, money, wrong send, security, blocked main
   path) blocks; s2 and s3 go on a follow-up ticket (`engineering/references/case-list.md` §3).
   This is not leniency: the spec was the agreement, and a gap in it is fixed in the next
   spec, not by moving the target during this one.

A failed case goes back as a test: commit a failing test for it on the branch, record it with
`fleet spec amend <T> --files <file> --reason "case N: <what failed>"`, and name the case in the
verdict. The rework engineer turns it green; it does not decide what done means.
