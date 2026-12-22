# Work pack: {{TICKET}} {{title}}

Ticket: {{TICKET}}
Pack: full
Tags: none
Changes existing: {{yes or no}}
Demo: {{none, or the demo file in the repo and its case ids}}
Planner: {{agent or name}}, {{YYYY-MM-DD}}

<!--
The planner writes one of these per code ticket, before any test or build (ATK-61).
It lives at <state_home>/packs/<project>/<TICKET>/work-pack.md (`fleet pack path <TICKET>`).
`fleet pack check <TICKET>` must pass before the spec tester starts.

Header lines, each on its own line above the first section:
- Pack: full, or light for a ticket you mark trivial. A light pack also needs a line
  "Trivial: <why>" and may leave out "Case list by class" and "Size and allowance".
  A ticket tagged money, report or migration is never light.
- Tags: none, or any of money, report, migration. Each of them makes "Data check" required.
- Changes existing: yes when the ticket changes a screen or endpoint that exists on the trunk
  today. Then "Flows that exist today" is required.
- Demo: for a UI ticket built from an approved demo, the demo's path in the repo and the case ids,
  each checked against the demo itself (`engineering/references/demo-acceptance.md` §1). Add a
  class "every demo case at every target width" to the case list. Write "none" otherwise.

Keep the section headings exactly as written. Other tools read them (`fleet pack check`,
`fleet start`). Replace every {{...}} placeholder; the check fails while one is left.
Delete this comment when you are done.
-->

## Tasks

1. {{a concrete step}} (`{{path/to/file.ts}}`)
2. {{the next step}} (`{{path}}`)

## Owned paths

- `{{path/or/glob/**}}`

## Ticket lines

<!-- Save the ticket body, and every comment that decides a rule, to ticket.md next to this pack
first; `fleet pack lines <TICKET>` then prints one row per testable line (§3, §3b, §3c and any
"decision" or "rule" heading). Quote each line as written, then name its cases, or "out:" and why
(the ticket that owns it). `fleet pack check` refuses a ticket line with no row, a row with no
target, and a case id the case list does not have. -->

- "{{a line of the ticket, quoted as written}}" → {{case ids, or out: why}}

## Case list by class

### {{class: for example "every error code the carrier returns"}}

1. {{case}}: {{input or state}} → {{expected}}

### {{class: for example "every role that sees the screen"}}

1. {{case}}

## Bug classes

<!-- One line per class. "yes" names the cases above that cover it; "no" says why it can't happen
here. These are the kinds of bug a review otherwise finds one instance per round.
- late replies: a screen or drawer loads data while the user can act (select, switch, submit). An
  older reply must never replace newer state or decide what gets submitted. One case per load,
  with replies resolved out of order, driving the real component method. When the project's
  stack pack names a shared helper for it, every load uses that helper; a hand-rolled counter
  is a finding. (2026-12-04/05, one project: 17 of 47 blocking findings were this class.)
- access baseline: the ticket touches permissions, guards, menus or seeds. Write the table of who
  can see and do what on the trunk today, and the same table after. Every row that changes must be
  one the ticket asks for; every other row stays the same, with a case.
- every path: a rule (tenant, confidentiality, branch reach, a validation) must hold on every read
  and write path that touches the data, found by grep, each listed with a case.
- failure paths: every error, timeout and partial failure leaves the state consistent: loading
  flags cleared, the previous screen kept, writes and their audit rows in one transaction.
- money values: no null or zero amount written by omission, the value saved equals the value
  shown (preview), decimals compared by value.
- order and edges: time and order invariants (first ≤ last, Cairo day bounds, ranges, counts,
  99+), boundaries and empty states. -->
- late replies: {{yes, cases N.. | no, why}}
- access baseline: {{yes, cases N.. | no, why}}
- every path: {{yes, cases N.. | no, why}}
- failure paths: {{yes, cases N.. | no, why}}
- money values: {{yes, cases N.. | no, why}}
- order and edges: {{yes, cases N.. | no, why}}

## Flows that exist today

<!-- Required when "Changes existing: yes". What the touched screens and endpoints do on the
trunk now. Each one is a regression case the build must keep. Write "none: new screen" only
when nothing that exists is touched. -->

1. {{screen or endpoint}}: {{what it does today}} → keep

## Data check

<!-- Required for money, report and migration tickets. A read-only query on prod or a prod copy,
the numbers before, the numbers you expect after, and every null or missing field it found.
Write "not needed: <why>" for other tickets. -->

Query:
```sql
{{read-only query}}
```
Before: {{counts and sums today}}
After: {{what the change should show}}
Gaps: {{nulls or missing fields, or none}}

## Size and allowance

Estimate: {{n}} code lines, {{n}} files
Allowance: none

<!-- A known-big ticket with one outcome: "Allowance: <lines> lines, <files> files, because <why>".
The PM records it with `fleet size allow` at pick, so nobody rules on size mid-run. -->

## Open questions

none

<!-- Or a numbered list. Each question carries its recommendation:
1. {{question}} Recommendation: {{what you would decide and why}}
They are asked once, before the spec tester starts. -->
