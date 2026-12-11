"""Cross-scope ground truth for the system evaluation.

Each case was labeled only for the agent it was written for. When all three
agents review it, issues belonging to the other two must also be expected, or
correct findings would be scored as false positives. This file adds only those
issues. The labels in cases_*.py are not changed.

Written on 2026-12-10, before the first system-level run.

An issue is added to CROSS_LABELS only if all three hold:
  1. the owning agent's skill lists the pattern as something to report,
  2. that skill's MUST NOT FLAG list does not exclude it,
  3. a reasonable reviewer would not dispute that it is a problem.

BORDERLINE issues meet some but not all of these. They are NOT expected: a
finding on one still counts as a false positive. The report only marks it as
borderline so the reader can judge.
"""

from .dataset import Expected

CROSS_LABELS: dict[str, tuple[Expected, ...]] = {
    "sec_sql_fstring": (
        # performance: list search endpoint fetches every match, no LIMIT or pagination
        Expected(("unbounded_memory", "scalability"), "rows = get_db().execute(", ").fetchall()"),
    ),
    "sec_trap_n_plus_one_only": (
        # performance: one query per order id (the case note already says so)
        Expected(("io_in_loop", "scalability"), "for order_id in order_ids", ".fetchone()[0]"),
    ),
    "perf_trap_security_and_naming_only": (
        # security and code quality: the case note already names both issues
        Expected(("sql_injection",), 'q = "SELECT', "return db.execute(q)"),
        Expected(("naming", "readability"), "def f(db, u)", "return db.execute(q)"),
    ),
    "cq_trap_sql_injection_only": (
        # security: username concatenated into SQL
        Expected(("sql_injection",), 'query = "SELECT', "return db.execute(query)"),
    ),
    "cq_trap_quadratic_only": (
        # performance: list membership inside nested loops
        Expected(("algorithmic_complexity",), "for post in posts", "tags.append(tag)"),
    ),
    "cq_holdout_trap_shell_string": (
        # security: os.system with paths concatenated into the command
        Expected(("unsafe_input", "other_security"), "os.system("),
    ),
}

BORDERLINE: dict[str, tuple[Expected, ...]] = {
    "sec_shell_injection": (
        Expected(("maintainability",), 'f"tar -czf'),  # directory paths written inline
    ),
    "sec_clean_env_secret_and_test_fixture": (
        Expected(("maintainability",), "assert response.status_code == 401"),  # status code in a test
    ),
    "perf_unbounded_cache": (
        Expected(("design", "maintainability"), "_thumbnail_cache: dict", "return _thumbnail_cache[image_url]"),
        Expected(("unsafe_input", "other_security"), "_thumbnail_cache[image_url] = render"),  # SSRF only if user URL
    ),
    "perf_select_all_rows": (
        Expected(("other_security",), '@app.get("/api/events")', "return jsonify"),  # auth unknown
    ),
    "perf_file_reread_in_loop": (
        Expected(("design", "maintainability"), 'item["price_with_tax"]'),  # mutates its argument
    ),
    "perf_clean_small_fixed_loop": (
        Expected(("maintainability",), "for r in range(8)"),  # board size written inline twice
    ),
}
