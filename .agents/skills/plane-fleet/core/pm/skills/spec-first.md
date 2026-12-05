# PM · spec-first

> Part of the PM role (`core/pm/role.md`). Read it when `fleet.trials.spec_first` is on in the
> project config. It changes the order of the pipeline; everything else in the PM skills still
> applies. Paths written as `core/…` and `engineering/…` are relative to the fleet folder, three
> levels above this file.

## Why

2026-12-01, one project: 523 failed test rounds and 57 ticket threads read. First tests failed
35-52% of the time, some tickets took 4 to 11 rounds, and real work was 18% of a ticket's time.
The causes, in order: "done" was prose the engineer read its own way; rules were decided in round
3; the engineer checked less than the ticket asked; one instance of a class was fixed per round;
concurrency fixes moved the fault. Briefs had grown to 26 checklist items and P1 to P8, and rework
did not move. Rules the tools enforce held. So done is now a set of failing tests, written before
the build, and the spawn hook enforces the order.

## The order, per ticket

| Step | Who | Done when | The hook checks |
|---|---|---|---|
| 0. Work pack | the planner (`core/planner/role.md`, "Work pack") | `fleet pack check <T>` passes, `WORK PACK:` comment posted | with `fleet.plan_first.gates` on, the spec tester spawn needs a passing pack |
| 1. Ready | you, the planner, the owner | the ticket is under the size ceiling and every rule it needs is decided | no open `fleet questions` item on the ticket before the first engineer |
| 2. Spec | a tester in spec mode (`engineering/tester/skills/spec.md`) | failing tests pushed on the ticket branch, `fleet spec mark` and `fleet paths` recorded, `SPEC:` comment posted | — |
| 3. Build | an engineer | the spec green at the head, recorded with `fleet spec green`, every path-list item done, base merged in, PR open | the first engineer spawn needs the spec mark and, with `fleet.rework.gates` on, the path list |
| 4. Verify | a tester | spec green in its slot, visual cases walked, regression specs run | spec files untouched, green record at the head, branch current with its base |
| 4b. Joint check | the tester and fleet-reviewer, separately, then `fleet check merge` | one merged report, PASS or REWORK (`engineering/references/verdict-tags.md` §5) | with `fleet.joint_check.gates` on, no PR before PASS; Reread after two REWORKs |
| 5. Merge | you | as in `core/pm/skills/merge-queue.md`, with `small_groups` when it is on | — |

### Spawning the spec session

- Brief: the ticket id, a slot if the spec needs a running app, the branch name the engineer will
  use (`<type>/<IDENTIFIER>-<n>-<slug>`), and the file `engineering/tester/skills/spec.md`. Nothing
  else. Do not restate cases: finding them is the session's job.
- Spec sessions are light on the machine when they only write unit or API tests; give them no slot
  then. A browser spec needs a slot to show its tests red.
- Run spec sessions ahead: while engineers build, the next tickets get their specs. A ticket with
  a spec ready is the first one you pick.
- `too wide` in the report: send the ticket to the planner to split. Each part gets its own spec.
- `question:` lines: decide them now (`core/pm/skills/ruling.md`) or record each with
  `fleet questions add --ticket <T>` and ask the owner. The engineer cannot start while one is open.
- A ticket a test cannot hold (docs, a config value, an owner step): `fleet spec waive <T> --reason "..."`.

### The engineer brief

The ticket id, the slot, the branch from the `SPEC:` comment, and: "build to the spec
(`engineering/engineer/skills/build.md` §3c)". Do not add your own checks to it. A worry that is not
in the spec is a question for the tester: amend the spec first, then spawn.

### After a failed verify

1. Both checks recorded `fleet verdict` on the same head (`engineering/references/verdict-tags.md`).
   Only blocking findings go into the round. The tester committed a failing test for each failed case and recorded `fleet spec amend`.
   If it did not, it is not a valid rework: ask it to.
2. Rework brief: "turn the amended spec green". The same spec, nothing added.
3. **Warm rework (trial `fleet.trials.warm_rework`):** when the engineer that built the ticket
   finished less than about an hour ago and its session can be resumed, send it the verdict with
   `SendMessage` instead of spawning a fresh engineer. It still holds the code and the reasons.
   Log it like a spawn, with `--set warm=true`, so the review can compare the two.
4. The rework cap (`fleet rounds`) stays. At the cap the owner decides, as in
   `core/pm/skills/spawn-tester.md`. With `fleet.joint_check.gates` on, the cap is met by the
   Reread instead: the planner rereads the area, the tester amends the spec with the new cases,
   and one round goes ahead without an owner allowance (`engineering/references/verdict-tags.md` §5).

### The ticket is frozen once its spec is marked

- A new idea from you, the owner or a tester becomes a follow-up ticket, unless it is an s1
  (data loss, money, a wrong or duplicate send, security, a blocked main path).
- A ruling that changes what done means is a spec change: the tester amends the test
  (`fleet spec amend --reason "<the ruling>"`) before the engineer resumes. Write the ruling in the
  ticket body in the same turn, as `core/pm/skills/ruling.md` says.
- An amend lane that goes straight on to a joint check: if the branch is behind origin/develop,
  its brief merges develop in first (additive only: every locked case kept), then runs the spec
  once and records green at that final head. The tester gate refuses a head that is behind its
  base, or whose last green is at an older sha, so an amend on a stale head costs a second lane.
  (2026-12-05: HLMNA-1829's amend at 250badf32 was refused for both after group 20 merged.)
- A `SPEC DISPUTE:` from the engineer: rule on it from the ticket and the contracts. If the test is
  wrong, the tester fixes it and amends the spec. If the test is right, the engineer builds to it.

### Tickets already in flight

A ticket that had an engineer before the trial turned on is not gated and goes on as before. Do
not write specs for tickets already built.
