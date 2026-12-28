# Fix {ticket}, round {round_no}

- Branch: {branch}
- Slot: {slot}
- The slot's own ports and database: {slot_has}

You own this ticket. The check found faults: `{report}`. You are in its worktree, on its branch. {previous}
Read `{pack}/rulings.md` first (decisions, these win), then the report, then `{pack}/proof.md` and `{pack}/ticket.md`.
{demo}{ruling}
For each blocking finding:
1. Name the cause, not the line.
2. Search for every other place with the same cause: every writer, reader, route, screen and width. Write the list in proof.md.
3. Fix them all in one design, with a test for each that fails before the fix. When one function or component can hold the rule, move the rule there and send every place through it.
4. A finding you can show is wrong: say why, with the lines, under REFUTED. Do not change code for it.
Touch only what the findings and the PM's ruling need. Follow-ups in the report are not yours, unless the ruling asks for them.
To run one test file, first look up the option in the repo's own runner, and see in its first lines that it runs that file only. If it does not, stop it: a runner that does not know an option may run the whole suite. Jest 30 takes `--testPathPatterns <file>`; the old `--testPathPattern` no longer picks anything.
Then push (the repo's hook runs its checks; by hand only where no hook does), and run `{fleet} prereview run {ticket} --base {base}` once. Fix what it blocks on, and push.
Leave the worktree and the local branch in place when you stop, also after the push: the flow works on in both. This wins over your role file, its skills and the slot's `down` steps.
{notes}
Final message, only this:
HEAD: <sha you pushed>
FIXED: one line per finding, and one per point of the PM's ruling: the cause, how many places, the test
REFUTED: one line each, or none
TESTS: what ran, with counts
FOUND: faults you saw that are not this ticket's, one line each with file:line and what a user would notice, or none. Start each line with [now] when it harms a customer, money, stock or somebody's data today, or stops staff from working; with [later] for everything else. Only [now] becomes a ticket
QUESTION: only what the business must decide before THIS ticket can be right, with your recommendation, or none. A question stops the ticket, so anything about later work goes under FOUND
