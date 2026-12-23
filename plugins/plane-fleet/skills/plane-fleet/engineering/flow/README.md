# The one-owner flow

`fleet flow` (`core/scripts/fleetflow.py`) fills these briefs and runs them. Nobody pastes them by hand.

| File | Who gets it | When |
| --- | --- | --- |
| `attack.md` | a second model, read only | before the build, when the ticket is risky |
| `owner.md`, `demo.md` | the ticket's owner | the build |
| `check.md` with `work-tester.md` or `work-reviewer.md` | two checkers on the same commit | after the build and after every fix |
| `recheck.md` | added to `check.md` | after a fix |
| `fix.md` | the owner | a check found something that blocks |
| `finish.md` | the owner | the session stopped early, or a demo picture is missing |

Project rules go in the file named by `fleet.flow.notes_file`. They are added to every brief, so keep them short.
