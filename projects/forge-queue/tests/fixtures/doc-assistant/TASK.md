# Task backlog (synthetic fixture)

- [x] (PR #1) **T1 Old task.** Written before scores existed; merged, so it is not linted.
  Done check: `pytest -q`
  Blocked by: none

- [ ] **T2 Same score as F2.** Ties with F2 at 11.
  Done check: `pytest -q -k two`
  Score: 3+3+3+2 = 11
  Blocked by: none

- [ ] **T3 Top task.** Highest score.
  Done check: `pytest -q -k three`
  Score: 3+3+3+3 = 12
  Blocked by: T1

- [ ] **T4 Too low.** Belongs in the backlog.
  Done check: `pytest -q -k four`
  Score: 2+2+2+1 = 7
  Blocked by: none

- [ ] **T5 Part out of range.** A part above 3.
  Done check: `pytest -q -k five`
  Score: 4+2+2+1 = 9
  Blocked by: none

- [ ] **T6 Unknown blocker.** Names a task that exists nowhere.
  Done check: `pytest -q -k six`
  Score: 3+3+3+2 = 11
  Blocked by: T99

- [ ] **T10 Not done by T1's PR.** A merged `[loop] T1:` PR must not count for T10.
  Done check: `pytest -q -k ten`
  Score: 2+2+2+2 = 8
  Blocked by: none
