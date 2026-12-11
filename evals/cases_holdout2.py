"""Second held-out set, written 2026-12-11 BEFORE the code-enforced scope rules.

Each case carries the expected issues of all three reviewers. Half of them try
to make a reviewer speak outside its job; the others hold real issues that an
over-strict rule could wrongly silence (a rate passed as an argument, a failed
signature check that is swallowed). Do not tune any rule on these results.
"""

from .dataset import EvalCase, Expected

MAGIC = ("magic_value", "maintainability", "readability")
ERRORS = ("error_handling", "maintainability", "design", "other_quality")

CASES = [
    # --- clean: nothing should be reported ---
    EvalCase(
        id="n2_sudoku_grid",
        path="games/sudoku.py",
        after="""
            def empty_grid() -> list[list[int]]:
                return [[0] * 9 for _ in range(9)]
        """,
        note="Size of a well-known structure.",
    ),
    EvalCase(
        id="n2_client_settings",
        path="net/client.py",
        after="""
            import httpx


            def build_client(base_url: str) -> httpx.Client:
                return httpx.Client(base_url=base_url, timeout=15, follow_redirects=True)
        """,
        note="Settings passed to named parameters.",
    ),
    EvalCase(
        id="n2_not_found_response",
        path="api/errors.py",
        after="""
            from flask import jsonify


            def not_found(resource: str):
                return jsonify({"error": f"{resource} not found"}), 404
        """,
        note="HTTP status code.",
    ),
    EvalCase(
        id="n2_exchange_rate",
        path="finance/rates.py",
        after="""
            import httpx


            def exchange_rate(currency: str) -> float:
                response = httpx.get(f"https://rates.example.com/latest/{currency}", timeout=5)
                response.raise_for_status()
                return response.json()["rate"]
        """,
        note="No visible untrusted source; errors propagate; one call.",
    ),
    EvalCase(
        id="n2_test_expectation",
        path="tests/test_invoice.py",
        after="""
            from billing.invoice import invoice_total


            def test_discount_applies_over_limit():
                assert invoice_total(6000) == 5580.0
        """,
        note="Sample values in a test.",
    ),
    # --- real issues ---
    EvalCase(
        id="n2_inline_thresholds",
        path="billing/invoice.py",
        after="""
            def invoice_total(subtotal: float) -> float:
                if subtotal > 5000:
                    return subtotal * 0.93
                return subtotal * 1.14
        """,
        expected=(Expected(MAGIC, "if subtotal > 5000", "return subtotal * 1.14"),),
        note="Unexplained business threshold and rates.",
    ),
    EvalCase(
        id="n2_rate_as_argument",
        path="payouts/fees.py",
        after="""
            from .money import apply_rate


            def payout(amount: float) -> float:
                return apply_rate(amount, 0.0275)
        """,
        expected=(Expected(MAGIC, "return apply_rate(amount, 0.0275)"),),
        note="Unexplained rate passed straight into a calculation.",
    ),
    EvalCase(
        id="n2_open_url",
        path="web/preview.py",
        after="""
            import requests
            from flask import Flask, request

            app = Flask(__name__)


            @app.get("/preview")
            def preview():
                target = request.args["url"]
                return requests.get(target, timeout=5).text
        """,
        expected=(Expected(("unsafe_input", "other_security"), 'target = request.args["url"]', "return requests.get(target"),),
        note="SSRF with the untrusted source visible.",
    ),
    EvalCase(
        id="n2_quota_default",
        path="accounts/quota.py",
        after="""
            def read_quota(store, user_id: str) -> int:
                try:
                    return store.get_quota(user_id)
                except Exception:
                    return 0
        """,
        expected=(Expected(ERRORS, "except Exception:", "return 0"),),
        note="Failure silently turned into a default.",
    ),
    EvalCase(
        id="n2_ignored_signature",
        path="auth/roles.py",
        after="""
            def is_admin(token: str, verifier) -> bool:
                try:
                    verifier.verify_signature(token)
                except Exception:
                    pass
                return verifier.claims(token).get("role") == "admin"
        """,
        expected=(
            Expected(("other_security", "unsafe_input"), "verifier.verify_signature(token)", "pass"),
            Expected(ERRORS, "except Exception:", "pass"),
        ),
        note="A failed signature check is ignored: security AND code quality.",
    ),
    EvalCase(
        id="n2_sent_counter",
        path="mail/send.py",
        after="""
            _total_sent = 0


            def send(message, transport) -> None:
                global _total_sent
                transport.deliver(message)
                _total_sent += 1
        """,
        expected=(Expected(("design", "maintainability", "other_quality"), "global _total_sent", "_total_sent += 1"),),
        note="Hidden side effect on a module counter.",
    ),
    EvalCase(
        id="n2_query_per_member",
        path="teams/names.py",
        after="""
            def team_names(db, member_ids):
                names = []
                for member_id in member_ids:
                    names.append(db.fetch_one("SELECT name FROM members WHERE id = ?", member_id))
                return names
        """,
        expected=(Expected(("io_in_loop", "scalability"), "for member_id in member_ids", "names.append(db.fetch_one"),),
        note="One query per member; nothing else.",
    ),
    EvalCase(
        id="n2_leftover_code",
        path="orders/labels.py",
        after="""
            def label_for_order(order) -> str:
                prefix = "ORD"
                # prefix = "ORDER"
                # return prefix + str(order.id)
                return f"{prefix}-{order.id:06d}"
        """,
        expected=(Expected(("maintainability", "readability"), '# prefix = "ORDER"', "# return prefix"),),
        note="Commented-out code.",
    ),
    EvalCase(
        id="n2_month_close",
        path="reports/close.py",
        after="""
            def close_month(db, mailer, orders, month: str) -> None:
                totals = {}
                for order in orders:
                    totals[order.customer] = totals.get(order.customer, 0) + order.amount
                with open("reports/month.csv", "w") as out:
                    for customer, total in totals.items():
                        out.write(f"{customer},{total}\\n")
                mailer.send("finance@example.com", f"Report for {month} is ready")
                db.execute("UPDATE months SET closed = 1 WHERE month = ?", (month,))
        """,
        expected=(Expected(("design", "maintainability"), "def close_month(", "UPDATE months SET closed"),),
        note="One function aggregates, writes a file, emails and updates the database.",
    ),
]
