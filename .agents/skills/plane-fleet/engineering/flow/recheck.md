**This is a recheck.** The last check was at `{old_head}`. Its report is `{report}`. The fix is `git diff {old_head}...{head}`.
Check three things, and not the whole ticket again: each blocking finding is gone; the same cause is gone in every other place it can occur; the fix broke nothing next to it. A new fault counts when the fix added it, or when it is a P1.
