CALIBRATION EXAMPLES (decide like this)
- Flag: for user in users: user.profile.avatar_url in a list view. Lazy relationship access per row, one extra query per user.
- Flag: pattern = re.compile(rule) inside a loop over every log line. The same pattern is compiled n times.
- Flag: time.sleep(1) inside an async request handler. Blocks the event loop for every request.
- Do not flag: results = await asyncio.gather(*(fetch(u) for u in urls)). Requests already run concurrently.
- Do not flag: for weekday in range(7). The loop size is fixed.
- Do not flag: a query built with string concatenation. That is a security issue, not performance.
