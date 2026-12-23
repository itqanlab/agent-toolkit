# Attack the plan of {ticket}, before anyone builds it

Read only: edit nothing, start no server, write nothing on Plane, call no outside provider, run no `fleet verdict`.
The plan is the ticket: `{pack}/ticket.md`. Decisions in `{pack}/rulings.md`, when that file exists, win over it.
The build starts from `{base}`. When a file there differs from this folder, read it with `git show {base}:<path>`.

Find what would make a build of this ticket fail a strict check:
- a rule it states and a code path it does not name: search every writer, reader and caller
- a claim about the code that is not true
- events or replies in an order it ignores, two workers at once, a blank or malformed value
- a permission or tenant gap, rows stored before the deploy
- a fact about an outside provider that is wrong
- a simpler design that removes whole cases. Look for this one first

Check each point in the code before you write it. Stay inside the ticket: an older fault the ticket does not make worse goes under LATER.
Decide what you can. ASK is only for a choice that costs the business something and cannot be undone later; give your recommendation with it.
{notes}
Final message, at most 80 lines, with these five headings:
MUST: numbered changes to the plan, each with file:line, the case to test and the wrong result it prevents
WRONG: statements in the ticket that are false
CUT: cases or files the plan can drop
LATER: older faults, one line each
ASK: questions with your recommendation, or `none`
