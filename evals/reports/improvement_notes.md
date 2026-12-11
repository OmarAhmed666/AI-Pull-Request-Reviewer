## What changed in this round

- **A code check for every reviewer** (`pr_previewer_agents/scope_check.py`). A finding is kept only if the code it cites
  really holds that kind of problem: for example, a magic value needs a number used in a calculation or threshold, an
  "unsafe input" finding needs a visible input source or a dangerous operation, and a blocking call needs an async
  function. Removed findings stay in the result with the reason. Nothing is removed when the surrounding code is not
  visible in the diff.
- **Two new code quality categories**, `magic_value` and `error_handling`, so the check knows what a finding claims.
  Existing labels now also accept them.
- Still three independent agents, three calls per review, no manager.

## How to read the numbers

- The checks were designed by looking at the mistakes on the first 49 cases, so those rows are **optimistic**.
- The 14 newest cases were written before the checks and no rule was tuned on their results, but the same author wrote
  both and knew the plan. They are not an independent test.
- The cases are small, single-file Python. A check can silence a real problem that no case contains, for example a
  design problem inside a short function, or an injection that reaches the code through a plain parameter.
- Security reports the swallowed signature check and code quality reports it too; the labels expect both, so it is
  counted as a repeated report but not as a mistake.
- One call of the 378 in the second "after" run was refused by the free quota (performance, last case).
