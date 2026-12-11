## What was changed

1. **Skill rules (all three reviewers)** now list the noise seen in the baseline as "must not flag"; security's rule about
   unseen data sources was tightened.
2. **A code check for performance** (`pr_previewer_agents/scope_check.py`): a `blocking_call` finding is removed when the
   code is certainly not inside an `async` function. Removed findings are kept in the result, with the reason.

## What it shows

- **A modest real gain:** precision 0.61 to 0.68, F1 0.75 to 0.79, with recall down from 0.98 to 0.94.
- **The code check worked reliably** (6 removals, none of them a real issue). **Written rules often did not:** the model
  still reports thread safety, mutable defaults, guessed attacks and magic values that its rules forbid.
- **Code quality barely changed** (precision 0.48 to 0.50). "Magic value" reports are 15 of its 27 false findings.
- **Misses after the fix (5):** 2 on `sec_sql_fstring`, caused by one of the new rules; 2 on `new_city_search`, which
  were already missed before; 1 naming issue, once.

## One change made after these numbers

The rule that caused the `sec_sql_fstring` miss was reworded after the two "after" runs. A targeted check (12 calls)
found the issue again in 2 of 2 runs (`system-20261210-223403.json`, `-223428.json`). **The tables above do not include
this last wording**, and the full set was not run again with it.

## Limitations

- The 13 new cases were written by Claude, who also knew which mistakes they should provoke, and judged the duplicates.
- Two runs per setting on one model; small differences of one or two findings are noise.
