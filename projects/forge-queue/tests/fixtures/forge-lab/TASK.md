# Task queue (synthetic fixture)

Ordered by Score.

- [x] (PR #1) **F1 Widget parser.** Parse widgets.
  Done check: `pytest projects/widgets -q`
  Score: 3+3+3+2 = 11
  Blocked by: none

- [ ] **F2 Widget report.** Report on parsed widgets; its blocker F1 has merged.
  Done check: `pytest projects/widgets -q -k report`
  Score: 3+3+3+2 = 11
  Blocked by: F1

- [ ] **F3 Widget export.** Waits for F4, which only has an open PR.
  Done check: `pytest projects/widgets -q -k export`
  Score: 3+3+2+3 = 11
  Blocked by: F1, F4

- [ ] **F4 Widget store.** Someone is building this one.
  Done check: `pytest projects/store -q`
  Score: 3+3+2+2 = 10
  Blocked by: none

- [x] (PR #9) **F5 Checked but never merged.** Its PR was closed without merging.
  Done check: `pytest projects/five -q`
  Score: 3+2+2+2 = 9
  Blocked by: none

- [ ] **F6 Unscored idea.** No score yet.
  Done check: `pytest projects/six -q`
  Blocked by: none

- [ ] **F7 Bad arithmetic.** Parts add to 12, total says 11.
  Done check: `pytest projects/seven -q`
  Score: 3+3+3+3 = 11
  Blocked by: none

- [ ] **F8 Stuck task.** Has an open draft BLOCKED PR.
  Done check: `pytest projects/eight -q`
  Score: 3+3+3+2 = 11
  Blocked by: none
