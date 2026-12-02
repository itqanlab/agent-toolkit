# Verdicts, tags and the path list (fleet.rework.gates)

> Read by the tester (verdict and spec), the reviewer the PM starts, the engineer and the PM.
> The spawn hook enforces it (`core/scripts/fleetrework.py`).

## Why

2026-12-03, one project, run 11-30 to 12-02: 37 tickets, 3 merged, 54 failed checks. Most heavy
tickets were one rule over many paths, and each round found the next path. The reviewer and the
tester sent the PR back one after the other, each on its own list. Rounds were spent on P3s, a
missing test, a fault that was already on base, and a case the PM overruled. The stop rule
against that was text, and it did not hold. One ticket ran 8 rounds.

## 1. The path list, before the build

A ticket whose rule must hold in many places (tenant on every write, a permission key on every
screen, one error rule on every carrier call, one refund rule on every exchange) gets a list of
every place, before any engineer starts. The spec tester writes it, or a scanner when spec first
is off. Find them with grep (services, controllers, jobs, workers, screens, guards, e2e specs that
assert the old rule), one line each:

```bash
fleet paths set <T> --path "libs/server/x/bosta.ts:777 sendCodUpdate, 403 after the read" --path "..."
fleet paths none <T> --reason "one endpoint, one screen"     # not a rule over many places
```

Post the numbered list in the `SPEC:` comment too. The engineer fixes every item in the same round
and lists each with its file:line in the handoff. The first engineer of a ticket cannot start
without a list or a `none`.

## 2. Every finding carries a tag

Reviewer and tester write each finding as `<P1|P2|P3> <tag>: <text>`:

| Tag | Means | Blocks |
|---|---|---|
| `diff` | this diff added it (not on base: check base before you write it) | P1, P2 |
| `case:N` | spec or case-list case N fails | P1, P2 |
| `ticket:"<sentence>"` | breaks a keep, never or only sentence of the ticket, quoted | P1, P2 |
| `path:N` | item N of the path list is not done | P1, P2 |
| `newpath` | a place the list missed | P1; P2 only in round 1, then it is added to the list |
| `other` | anything else: a missing test, a nicer design, an old fault | P1 only |

P3 never blocks. A missing test is `other` unless the ticket or the spec asks for it. A finding
the PM has already ruled on, the way the PM ruled, is not a finding.

Record it, every time, pass or not, with the head you checked:

```bash
fleet verdict <T> --role reviewer|tester --head <sha> --finding "P2 path:3: COD path rethrows raw auth" --finding "P3 other: name"
fleet verdict <T> --role tester --head <sha> --pass
```

It prints REWORK or PASS (exit 3 or 0). That printed verdict is your verdict: write the same in
your report and in Plane. Non-blocking findings go to `followups-<project>.jsonl`; the board files
them after the run.

## 3. One combined list per round

The PM starts the reviewer and the tester on the same head, at the same time. The engineer gets
both lists in one brief. The hook refuses a rework engineer until both verdicts for that head are
recorded and at least one finding blocks. A P1 alone is enough to send it back early.

## 4. The hard limit

After `fleet.rework.hard_max` failed rounds (default 3, so at most two reworks) no engineer
starts on the ticket again. An owner allowance does not pass it. The PM merges what holds and
files the open findings as a follow-up ticket, or sends the ticket to the planner to split.
