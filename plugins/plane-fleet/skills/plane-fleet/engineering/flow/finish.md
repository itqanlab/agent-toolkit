# Finish {ticket}

- Branch: {branch}
- Slot: {slot}
- The slot's own ports and database: {slot_has}

The last session stopped before the ticket was ready. You are in its worktree, on its branch. {previous}
Still missing:
{missing}
Read `{pack}/rulings.md`, `{pack}/ticket.md` and `{pack}/proof.md`, then do only what is missing.
{demo}{notes}
Never skip a git hook. Leave the worktree and the local branch in place when you stop, also after the push: the flow works on in both. This wins over your role file, its skills and the slot's `down` steps.
Final message, only this:
HEAD: <sha you pushed>
DONE: one line per missing item
FOUND: faults you saw that are not this ticket's, one line each with file:line and what a user would notice, or none. Start each line with [now] when it harms a customer, money, stock or somebody's data today, or stops staff from working; with [later] for everything else. Only [now] becomes a ticket
QUESTION: only what the business must decide before THIS ticket can be right, with your recommendation, or none. A question stops the ticket, so anything about later work goes under FOUND
