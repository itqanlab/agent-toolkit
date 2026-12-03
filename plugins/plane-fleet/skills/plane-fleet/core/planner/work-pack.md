# Work pack: {{TICKET}} {{title}}

Ticket: {{TICKET}}
Pack: full
Tags: none
Changes existing: {{yes or no}}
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

Keep the section headings exactly as written. Other tools read them (`fleet pack check`,
`fleet start`). Replace every {{...}} placeholder; the check fails while one is left.
Delete this comment when you are done.
-->

## Tasks

1. {{a concrete step}} (`{{path/to/file.ts}}`)
2. {{the next step}} (`{{path}}`)

## Owned paths

- `{{path/or/glob/**}}`

## Case list by class

### {{class: for example "every error code the carrier returns"}}

1. {{case}}: {{input or state}} → {{expected}}

### {{class: for example "every role that sees the screen"}}

1. {{case}}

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
