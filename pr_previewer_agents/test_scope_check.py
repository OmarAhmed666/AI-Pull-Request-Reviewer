"""Offline tests for the code-enforced scope rules (no model, no network)."""

import tempfile
import unittest
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

from .scope_check import split_out_of_scope
from .static_analysis import static_hints


def new_file(source: str, path: str = "app.py") -> tuple[str, int]:
    lines = dedent(source).strip("\n").split("\n")
    body = "".join(f"+{line}\n" for line in lines)
    return f"diff --git a/{path} b/{path}\n--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{len(lines)} @@\n{body}", len(lines)


def kept(reviewer: str, category: str, source: str, start=1, end=None, path="app.py", others=()) -> bool:
    diff, last = new_file(source, path)
    finding = SimpleNamespace(file=path, category=category, start_line=start, end_line=end or last)
    result, _ = split_out_of_scope(reviewer, [finding, *others], diff)
    return finding in result


class CodeQualityRules(unittest.TestCase):
    def test_magic_value_needs_a_number_in_a_calculation_or_threshold(self):
        for source in (
            "def f(total):\n    return total * 0.93",
            "def f(total):\n    if total > 5000:\n        return 1",
            "def f(amount):\n    return apply_rate(amount, 0.0275)",
        ):
            self.assertTrue(kept("code_quality", "magic_value", source), source)
        for source in (
            "def f():\n    return [[0] * 9 for _ in range(9)]",
            "def f(url):\n    return Client(url, timeout=15)",
            "def f(r):\n    return {'e': r}, 404",
            "def f(r):\n    assert r.status_code == 201",
            "def f(pool_type):\n    return pool_type(max_workers=4)",
            "KEY = 'a81f3c09d27e'",
        ):
            self.assertFalse(kept("code_quality", "magic_value", source), source)
        self.assertFalse(kept("code_quality", "magic_value", "def test_f():\n    assert f(2) * 3 > 5", path="tests/test_f.py"))

    def test_a_number_inside_duplicated_code_is_part_of_the_duplication(self):
        source = "def a(p):\n    return p * 0.9\n\ndef b(p):\n    return p * 0.9"
        duplication = SimpleNamespace(file="app.py", category="duplication", start_line=1, end_line=5)
        self.assertFalse(kept("code_quality", "magic_value", source, 2, 2, others=(duplication,)))

    def test_error_handling_needs_code_that_catches_an_error(self):
        self.assertFalse(kept("code_quality", "error_handling", "def f(x):\n    return pickle.loads(x)"))
        self.assertTrue(kept("code_quality", "error_handling", "def f():\n    try:\n        g()\n    except Exception:\n        pass"))

    def test_design_needs_size_parameters_or_a_side_effect(self):
        short = "def f(items):\n    for item in items:\n        item['x'] = load()"
        self.assertFalse(kept("code_quality", "design", short))
        cache = "_cache = {}\n\ndef get(k):\n    if k not in _cache:\n        _cache[k] = make(k)\n    return _cache[k]"
        self.assertFalse(kept("code_quality", "design", cache, 3))
        self.assertTrue(kept("code_quality", "design", "def f(a, registry=[]):\n    return registry"))
        self.assertTrue(kept("code_quality", "design", "def f():\n    global n\n    n += 1"))
        long = "def f(a):\n" + "".join(f"    step_{i}(a)\n" for i in range(9))
        self.assertTrue(kept("code_quality", "design", long))

    def test_maintainability_needs_one_concrete_problem(self):
        login = "def login(user, password):\n    log.info(password)\n    return check(user, password)"
        self.assertFalse(kept("code_quality", "maintainability", login))
        self.assertTrue(kept("code_quality", "maintainability", "def f():\n    rate = 2\n    return 1"))
        self.assertTrue(kept("code_quality", "maintainability", "def f():\n    # old()\n    return 1"))


class SecurityRules(unittest.TestCase):
    def test_unsafe_input_needs_a_visible_source_or_dangerous_operation(self):
        guess = "def f(urls):\n    return [get(u) for u in urls]"
        self.assertFalse(kept("security", "unsafe_input", guess))
        for source in (
            "def f():\n    return get(request.args['url'])",
            "@app.get('/files/<name>')\ndef f(name):\n    return send_file(join(DIR, name))",
            "def f(path):\n    os.system('convert ' + path)",
            "def f(blob):\n    return pickle.loads(blob)",
        ):
            self.assertTrue(kept("security", "unsafe_input", source), source)

    def test_swallowed_errors_stay_security_findings_only_around_a_security_check(self):
        sync = "def f(client):\n    try:\n        client.fetch()\n    except:\n        pass"
        self.assertFalse(kept("security", "other_security", sync, 4, 5))
        auth = "def f(v, t):\n    try:\n        v.verify_signature(t)\n    except Exception:\n        pass"
        self.assertTrue(kept("security", "other_security", auth, 4, 5))


class PerformanceRules(unittest.TestCase):
    def test_other_performance_needs_a_loop_and_mutable_defaults_belong_to_code_quality(self):
        pool = "def f(urls, http):\n    with Pool() as pool:\n        return pool.map(lambda u: http.get(u), urls)"
        self.assertFalse(kept("performance", "other_performance", pool))
        self.assertTrue(kept("performance", "other_performance", "def f(rows):\n    for r in rows:\n        copy(rows)"))
        default = "def add(tag, tags=[]):\n    tags.append(tag)\n    return tags"
        self.assertFalse(kept("performance", "unbounded_memory", default))
        cache = "_c = {}\n\ndef get(k):\n    _c[k] = load(k)\n    return _c[k]"
        self.assertTrue(kept("performance", "unbounded_memory", cache))


class UntrustedDiffs(unittest.TestCase):
    """The diff comes from a stranger: its files must never run or leave the temp folder."""

    def test_a_ruff_py_in_the_diff_is_not_executed(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "ran.txt"
            code = f'import pathlib; pathlib.Path(r"{marker}").write_text("x")'
            diff, _ = new_file(code, "ruff.py")
            static_hints(diff)
            self.assertFalse(marker.exists())

    def test_a_path_leaving_the_temp_folder_is_skipped(self):
        name = "untrusted_path_probe.py"
        outside = Path(tempfile.gettempdir()) / name
        outside.unlink(missing_ok=True)
        diff, _ = new_file("x = 1", f"../{name}")
        hints = static_hints(diff)
        self.assertFalse(outside.exists())
        self.assertIn("unsafe file path", hints["code_quality_static_analysis"])

    def test_hints_still_work_in_isolated_mode(self):
        diff, _ = new_file("def f():\n    unused = 1")
        self.assertIn("F841", static_hints(diff)["code_quality_static_analysis"])


class Safety(unittest.TestCase):
    def test_nothing_is_removed_when_the_surrounding_code_is_not_visible(self):
        diff = (
            "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1,2 +1,2 @@\n def first():\n     pass\n"
            "@@ -41,1 +41,1 @@\n-    old()\n+    x = get(url)\n"
        )
        finding = SimpleNamespace(file="a.py", category="unsafe_input", start_line=41, end_line=41)
        self.assertEqual(split_out_of_scope("security", [finding], diff), ([finding], []))


if __name__ == "__main__":
    unittest.main()
