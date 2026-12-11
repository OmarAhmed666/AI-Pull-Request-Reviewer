## Reading these results

- On their own cases the agents find every planted issue, and security has no false findings.
- **Performance scored lower than in the previous run (precision 0.78, was 0.88) with nothing changed.** The new false
  finding reports the same HTTP loop a second time, as "N+1 network requests". This is run-to-run variation, and it
  shows that one run of 12 cases can move by 0.1.
- These cases were also used while tuning code quality, so its score here is optimistic. Report 2 shows what happens
  on cases the agents were not tuned on.
