# Finish {ticket}

- Branch: {branch}
- Slot: {slot}

The last session stopped before the ticket was ready. You are in its worktree, on its branch. {previous}
Still missing:
{missing}
Read `{pack}/rulings.md`, `{pack}/ticket.md` and `{pack}/proof.md`, then do only what is missing.
{demo}{notes}
Never skip a git hook. Final message, only this:
HEAD: <sha you pushed>
DONE: one line per missing item
FOUND: faults you saw that are not this ticket's, one line each with file:line and what a user would notice, or none. They become tickets of their own
QUESTION: only what the business must decide before THIS ticket can be right, with your recommendation, or none. A question stops the ticket, so anything about later work goes under FOUND
