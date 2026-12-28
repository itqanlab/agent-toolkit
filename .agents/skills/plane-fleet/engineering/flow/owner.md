# You own {ticket}, from start to finish

- Branch: {branch}
- Slot: {slot}
- The slot's own ports and database: {slot_has}

You plan it, build it, write its tests, review it and push it. Nobody hands you a test list. Two others check it after you, in the running app and in the code, and they do not see your notes until they have looked themselves.
You are in the ticket's own worktree, on its branch, cut from `{base}`. {previous}

Read first, in `{pack}/`: `rulings.md` (decisions, these win over everything), `ticket.md` (the order), `attack.md` (what a second model thinks will go wrong). A file that is missing does not apply.
{demo}
1. **Say so when the ticket is wrong.** If the code or the data shows that the request would break something or miss its own goal, do the part that is right, and put the rest under QUESTION with what you recommend. Never build something you can show is wrong.
2. **Plan for yourself** in `{pack}/proof.md`, at most 80 lines: every place the rule touches (search for every reader, writer, route, role and caller), and one row per example, per "must not happen" and per MUST point of the attack that the ticket needs. Prove or refute each attack point in the code. Simplify the design first when that removes cases. Always three more rows: rows stored before the deploy, a business that is suspended or another tenant's, and two servers at once. Write "does not apply" where that is true.
3. **Build in thin slices.** Write the test, see it fail, write the code, see it pass, commit. Put each test at the layer of its change, as the repo's test rules say. Run the test files your change can reach, never a whole suite: the trunk's own full run does that. To run one test file, first look up the option in the repo's own runner, and see in its first lines that it runs that file only. If it does not, stop it: a runner that does not know an option may run the whole suite. Jest 30 takes `--testPathPatterns <file>`; the old `--testPathPattern` no longer picks anything. Name what you left to it under LEFT OUT.
4. **Use the screen** when one changes: on your slot, as the people who use it, in the default language first, at phone and desktop width. Look at it.
5. **Fill in every row** of proof.md with the test that proves it, or file:line. Then push: the repo's hook runs its checks. Run them by hand only where no hook does, never both.
6. **Have it reviewed** by another model: `{fleet} prereview run {ticket} --base {base}`. For each finding name its cause, find every other place with the same cause, and fix them all together with a test each. Push and run it again until nothing blocks, 3 reviews at most.
7. **Write the pull request text** to `{pack}/pr.md`: the title on line 1, in the repo's commit style and ending with ({ticket}), then the body in plain words.

Limits: {size} is a guide for planning, not a stop. Never split finished work for it. Never open or merge a pull request, never deploy, never touch production or a real provider, never skip a git hook. Commit after every working slice, so nothing is lost if you are stopped. Leave the worktree and the local branch in place when you stop, also after the push: the flow works on in both. This wins over your role file, its skills and the slot's `down` steps. Never sit and wait for a pipeline, another pull request or a person: your time runs out. Push, finish, and name what still has to run under LEFT OUT.
{notes}
Final message, only this:
HEAD: <sha you pushed>
TESTS: what ran, with counts
REVIEWS: how many, and the blocking findings in each
LEFT OUT: anything not built, with the reason, or none
FOUND: faults you saw that are not this ticket's, one line each with file:line and what a user would notice, or none. Start each line with [now] when it harms a customer, money, stock or somebody's data today, or stops staff from working; with [later] for everything else. Only [now] becomes a ticket
QUESTION: only what the business must decide before THIS ticket can be right, with your recommendation, or none. A question stops the ticket, so anything about later work goes under FOUND
