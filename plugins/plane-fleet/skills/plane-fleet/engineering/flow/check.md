# Check {ticket}: the {half} half

- Branch: {branch}
- Head: {head}
{slot_line}
You did not build this. Someone else checks the same commit; you do not see their list. You are in a detached copy of that commit. Its base is `{base}`.
Read in `{pack}/`: `rulings.md` (decisions, these win), `ticket.md` (the order). Read `proof.md` last: it is the builder's own claim, so check it, do not trust it. A file that is missing does not apply.
Change no product code, push nothing, write nothing on Plane, never touch production or a real provider.
To run one test file, first look up the option in the repo's own runner, and see in its first lines that it runs that file only. If it does not, stop it: a runner that does not know an option may run the whole suite. Jest 30 takes `--testPathPatterns <file>`; the old `--testPathPattern` no longer picks anything.

{work}
{demo}{round}
Count only faults that are really there. Prove each one with a run, a failing test in a scratch file, or the exact lines. Name the cause, and every other place you find with the same cause.
P1: the wrong customer, lost or leaked data, another business's data, wrong money, or the main job does not work. P2: wrong in a case that can really happen. P3: small.
A fault that is older than the ticket and not made worse by it goes under OLDER, not under the verdict.
{notes}
Final message, only this:
VERDICT: PASS or REWORK
{app_line}FINDING: P1|P2|P3 <tag>: [<cause in 2 to 5 words>] <file:line> <what goes wrong, how to see it, what is right>   (one line per fault, or no line)
  <tag> is one of: diff (added by this change), ticket:"<the sentence it breaks>", demo (differs from the approved demo), newpath (a place the change missed)
OLDER: one line each with file:line, or none. Start each line with [now] when it harms a customer, money, stock or somebody's data today, or stops staff from working; with [later] for everything else. Only [now] becomes a ticket
CHECKED: what you ran, with counts; roles, languages, widths; what you could not check
