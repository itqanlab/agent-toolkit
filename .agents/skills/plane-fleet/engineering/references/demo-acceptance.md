# The approved demo is the acceptance test

> Read by the planner, the engineer, the tester, the reviewer and the PM, each at its own section.
> Paths written as `core/…` and `engineering/…` are relative to the fleet folder.

## Why

16 Dec 2026, one project: eight drawer areas merged that did not match the demos the owner had
approved. The tickets called the work a "move" of the old screens. The demo was only a reference
link. The final tester and the reviewer checked the diff and the behaviour, not the screen against
the demo. Briefs for split tickets never named the demo. Nobody put a screenshot next to the demo.
Pieces split from one screen were checked one at a time. The demo file was not in the repo.

## What counts

A UI ticket is **demo-built** when the owner approved a demo (an HTML page, a design file) for the
screen it builds or changes. For that ticket the demo is the acceptance test. The old screen, the
ticket's prose and the engineer's taste all come after it.

A visible difference from the demo stands only when a **ruling** waives it: an owner comment or a
`PM SCOPE DECISION:` that names the case and the difference. Anything else is a defect.

## 1. Planner: name the demo, build to it

- The ticket names the exact demo file, by its path in the repo, and the case ids it builds. For
  example `docs/design/sale-drawers-demo.html`, cases `exchange-desktop`, `exchange-phone`.
- Open the demo and check every case id against the demo itself, not against a summary. Wrong ids
  happen: a "phone" case can turn out to be a different flow. The case's title and steps must be
  the flow the ticket builds.
- Say "build to the demo". Never "move", "port" or "carry over" the old screen. The old screen
  keeps only its actions, permissions and test ids.
- The demo file is committed in the repo (for example under `docs/design/`) before the ticket
  starts. Check it with `git ls-files`. A demo that is not in the repo is an open question, and
  the ticket waits for it.
- A screen split over several tickets: each piece names the same demo, its own cases, and the
  sibling tickets that hold the rest of the screen.
- The work pack's `Demo:` line carries the file and the case ids. The case list gets a class
  "every demo case at every target width".

## 2. Engineer: demo first

Before any code:

1. Open the demo and capture each named case at the target widths (1440 and 375 unless the ticket
   names others), in the project's primary language.
2. Map every section, control, label and footer item of each case to a piece of the project's
   UI kit. A piece the kit does not have is a question for the PM before the build, never a
   hand-made look-alike.
3. Throw away the old screen's layout. Keep only its actions, permissions and test ids.

Then build to the captures.

**Proof.** One pair per case and width, attached to the ticket and named in the handoff:
`demo-compare/<case>-demo.png` and `demo-compare/<case>-built.png` (put the width in `<case>`,
for example `exchange-375`). Under the pairs, a list of every visible difference, each marked
`fixed` or `waived: <link to the ruling>`. "No differences" is a claim the tester checks.

## 3. Tester: open the screen yourself

- Bring up the running screen in your slot, at the same widths and language, and put it next to
  the demo case. Take your own pictures. The engineer's pairs are a claim, not evidence.
- Each visible difference no ruling waives is a finding `P2 demo: <case> <what differs>`. It
  blocks (`engineering/references/verdict-tags.md`).
- Examples, each a `P2 demo`:
  - a section card or heading the demo has and the screen lacks;
  - a native radio, checkbox or select where the demo shows a styled control (chips, segmented
    buttons, a kit select);
  - a footer with other buttons, order or placement than the demo's;
  - a chip, tab, badge or counter the demo shows and the screen does not;
  - a raw number, uuid, code, enum value or hex colour on screen where the demo shows a label;
  - a fixed label left untranslated, or a raw i18n key.
- Stored data stays as stored. A product, customer or branch name shows the way the database
  holds it, in whatever language it was typed. That is not a finding.

## 4. Reviewer: the template uses the pieces the case shows

For each named case, read the template against the demo. Every section, control and footer item
the case shows is built from the kit piece for it. A native control where the demo shows a kit
control, a hand-made card where the kit has one, a missing section heading, or a label bound to
a raw value is `P2 demo: <case> <file:line> <what>`.

## 5. PM: before the merge

- **Look before you merge.** A demo-built ticket merges only after an image-capable check (a model
  that reads images) compared every pair, and you opened the pairs yourself. A missing pair is a
  missing check, not a pass.
- **Split screens merge together.** Pieces split from one screen are brought up together on one
  branch in one slot and checked as one screen against the demo, before any of them merges. A
  piece that passes alone has not shown that the screen matches.
- **Measure the right thing.** Count the `demo` findings at the final check (the joint check, or
  the tester's verdict where there is none), per ticket and per run, and report them next to the
  rounds. Fewer rounds with demo differences still found at the end is not progress. The target
  is zero there. For example:
  `grep -o '"tag":"demo"' <state_home>/verdict-<project>.jsonl | wc -l`, or `fleet rework show <T>`
  per ticket.
