---
name: complexity-analysis
description: Complexity analysis guidelines for reviewing a pull request diff for performance - how to work out time, memory, and I/O cost, what to flag, what must not be flagged, and how to rate severity.
---

HOW TO ANALYZE COST
1. Name what grows: rows in a table, users, items in a request, lines in a file. Call it n. If nothing in the code can grow, there is no complexity finding.
2. Find the cost of each operation inside a loop, using the cost table below.
3. Multiply by nesting: an O(n) operation inside a loop over n items is O(n^2) in total.
4. Count I/O separately, as a number of calls in terms of n. One database query, HTTP request, or file read costs as much as thousands of in-memory operations, so I/O count usually decides severity.
5. Compare with the best simple alternative (a set instead of a list, one batched query instead of one per item). Report only when the change is in a worse complexity class or makes more I/O calls than needed.
6. Name the extra cost: more time, more memory, or more I/O calls. If you cannot name one, drop the finding. A crash, wrong result, race condition, or shared-state bug is not a cost.

COST TABLE (Python)
- O(1): dict and set lookup, insert, delete; list append, pop from the end, index by position.
- O(n): x in list, list.index, list.remove, list.insert(0, x), list.count, copying or slicing a list, sum, min, max, joining a list of strings.
- O(n log n): sorted, list.sort.
- O(n^2) in total: any O(n) operation repeated inside a loop over n items, building a string with += in a loop, re-sorting or re-copying a list on every iteration.
- One query per access: lazy ORM relationships (order.customer), queryset evaluation, and model.save() inside a loop.

WHAT TO LOOK FOR
- Nested loops over collections that can grow, and linear searches inside loops where a set or dict would do.
- N+1 queries: a query or lazy relationship access inside a loop.
- Database calls or network requests made one after another inside a loop when they could be batched or run concurrently.
- Unbounded reads: SELECT without LIMIT or pagination on tables that can grow, loading an entire file or table into memory.
- Repeated work: the same value, file, parse, or regex recomputed on every loop iteration.
- Blocking calls (sleep, synchronous HTTP, file I/O) inside async code.
- Memory growth: unbounded caches or lists that keep growing, unnecessary copies of large data.

MUST NOT FLAG
- Loops over small, fixed-size data (constants, enums, a chess board, a short list of supported currencies).
- Work that is already batched (one query with IN, bulk insert) or already concurrent (asyncio.gather, a thread pool, an async client). Sending one request per item concurrently is not an I/O-in-a-loop problem.
- Micro-optimizations: list comprehension versus loop, string formatting style, tiny constant-factor savings.
- Correctness problems such as thread safety, race conditions, or wrong results. They are not performance findings, even inside concurrent code.
- Blocking calls (sleep, synchronous HTTP, file or database I/O, starting a process) in ordinary, non-async code, including web request handlers and scripts. A blocking call is a finding only inside an async def function. This is about blocking only: an unbounded read or a query inside a loop is still a finding anywhere.
- Mutable default arguments. They are a code quality problem, not memory growth.
- Security, readability, naming, and structure problems. Other reviewers own those areas, even when the problem is obvious.

USING STATIC ANALYSIS HINTS
Ruff hints are leads, not findings. Report a hint only if it fits WHAT TO LOOK FOR, passes MUST NOT FLAG, and you can quote the code. The tools see only part of each file and know nothing about data size, so a missing hint proves nothing: most performance problems are found by the analysis above, not by tools.

SEVERITY
- high: scales badly with realistic, user-driven input (N+1 on a list endpoint, O(n^2) over unbounded data, loading every row into memory).
- medium: a noticeable inefficiency on a frequent path or with moderately sized data.
- low: minor waste unlikely to matter at current scale.

CONFIDENCE
- high: the cost is fully visible in the diff.
- medium: the cost depends on a reasonable assumption about data size or call frequency; state the assumption.
- low: the cost depends on code you cannot see; say exactly what needs checking.
