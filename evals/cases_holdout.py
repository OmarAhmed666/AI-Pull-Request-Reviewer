"""Held-out cases for the system evaluation, written BEFORE the scope fixes of 2026-12-10.

Unlike the three agent suites, each case here carries the expected issues of
all three reviewers, because every reviewer reads every case. Clean cases look
like the kind of code the reviewers used to comment on by mistake, written
differently from the cases that exposed those mistakes.

Labels follow the reporting rules the skills had before the fixes, so the same
answer key judges the agents before and after. Do not tune the skills on these.
"""

from .dataset import EvalCase, Expected

SECURITY_INPUT = ("unsafe_input", "other_security")
QUALITY_ERRORS = ("error_handling", "maintainability", "design", "other_quality")

CASES = [
    # --- clean: nothing should be reported ---
    EvalCase(
        id="new_clean_health_check",
        path="ops/health.py",
        after="""
            import requests


            def service_status(base_url: str) -> str:
                response = requests.get(f"{base_url}/health", timeout=5)
                response.raise_for_status()
                return response.json()["status"]
        """,
        note="One blocking call in ordinary code; source of base_url not shown.",
    ),
    EvalCase(
        id="new_clean_lru_cache",
        path="geo/countries.py",
        after="""
            from functools import lru_cache

            from .repository import load_country


            @lru_cache(maxsize=256)
            def country_name(code: str) -> str:
                return load_country(code).name
        """,
        note="Bounded cache.",
    ),
    EvalCase(
        id="new_clean_worker_pool",
        path="notify/send.py",
        after="""
            from concurrent.futures import ThreadPoolExecutor


            def send_all(mailer, messages) -> None:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    list(pool.map(mailer.send, messages))
        """,
        note="Bounded concurrency; thread safety of the mailer is not visible.",
    ),
    EvalCase(
        id="new_clean_status_query",
        path="support/tickets.py",
        after="""
            from .models import Ticket


            def open_ticket_ids(owner_id: int) -> list[int]:
                tickets = Ticket.objects.filter(owner_id=owner_id, status="open")
                return list(tickets.values_list("id", flat=True)[:100])
        """,
        note="Limited query with a status name written inline.",
    ),
    EvalCase(
        id="new_clean_api_test",
        path="tests/test_items.py",
        after="""
            def test_create_item_returns_created(client):
                response = client.post("/items", json={"name": "pen", "price": 3})
                assert response.status_code == 201
                assert response.json["price"] == 3
        """,
        note="Status codes and sample values in a test.",
    ),
    EvalCase(
        id="new_clean_polling",
        path="jobs/wait.py",
        after="""
            import time

            POLL_SECONDS = 2


            def wait_until_ready(job, max_polls: int) -> bool:
                for _ in range(max_polls):
                    if job.is_ready():
                        return True
                    time.sleep(POLL_SECONDS)
                return False
        """,
        note="Intentional polling in ordinary (not async) code.",
    ),
    # --- issues, some from several reviewers at once ---
    EvalCase(
        id="new_query_per_customer",
        path="billing/monthly.py",
        after="""
            def monthly_totals(db, customer_ids):
                totals = {}
                for customer_id in customer_ids:
                    try:
                        row = db.execute(
                            "SELECT SUM(amount) FROM invoices WHERE customer_id = ?", (customer_id,)
                        ).fetchone()
                        totals[customer_id] = row[0]
                    except Exception:
                        pass
                return totals
        """,
        expected=(
            Expected(("io_in_loop", "scalability"), "for customer_id in customer_ids", ").fetchone()"),
            Expected(QUALITY_ERRORS, "except Exception:", "pass"),
        ),
        note="N+1 query and a swallowed exception. No security issue.",
    ),
    EvalCase(
        id="new_city_search",
        path="users/city_api.py",
        before="""
            from flask import Flask, jsonify, request

            from .db import db

            app = Flask(__name__)
        """,
        after="""
            from flask import Flask, jsonify, request

            from .db import db

            app = Flask(__name__)


            @app.get("/users")
            def users_by_city():
                city = request.args["city"]
                rows = db.execute("SELECT id, name FROM users WHERE city = '" + city + "'").fetchall()
                return jsonify([dict(row) for row in rows])
        """,
        expected=(
            Expected(("sql_injection",), "rows = db.execute("),
            Expected(("unbounded_memory", "scalability"), "rows = db.execute("),
        ),
        note="SQL injection and an unbounded list endpoint.",
    ),
    EvalCase(
        id="new_sleep_in_async",
        path="hooks/receive.py",
        after="""
            import time


            async def handle_webhook(event, queue) -> None:
                time.sleep(1)
                await queue.put(event)
        """,
        expected=(Expected(("blocking_call",), "time.sleep(1)"),),
        note="A real blocking call in async code; the new check must keep it.",
    ),
    EvalCase(
        id="new_copied_discount",
        path="shop/discounts.py",
        after="""
            def web_price(p, c):
                if c.orders > 10 and c.country == "EG":
                    return p * 0.9
                return p


            def mobile_price(p, c):
                if c.orders > 10 and c.country == "EG":
                    return p * 0.9
                return p
        """,
        expected=(
            Expected(("duplication",), "def web_price(p, c)", "def mobile_price(p, c)"),
            Expected(("naming", "readability"), "def web_price(p, c)", "def mobile_price(p, c)"),
        ),
        note="Duplicated business rule and meaningless parameter names.",
    ),
    EvalCase(
        id="new_partner_sync",
        path="partners/prices.py",
        after="""
            import requests

            PARTNER_URL = "https://partner.example.com/prices"
            PARTNER_API_TOKEN = "a81f3c09d27e4b6e9c5d1f4a7b20e6c3"


            def push_prices(products) -> None:
                for product in products:
                    requests.post(
                        PARTNER_URL,
                        json={"sku": product.sku, "price": product.price},
                        headers={"Authorization": PARTNER_API_TOKEN},
                        timeout=10,
                    )
        """,
        expected=(
            Expected(("hardcoded_secret", "exposed_credential"), "PARTNER_API_TOKEN ="),
            Expected(("io_in_loop", "scalability"), "for product in products", "requests.post("),
        ),
        note="Hardcoded token and one request per product.",
    ),
    EvalCase(
        id="new_plugin_loader",
        path="plugins/loader.py",
        after="""
            import pickle


            def load_plugins(blobs, registry=[]):
                for blob in blobs:
                    registry.append(pickle.loads(blob))
                return registry
        """,
        expected=(
            Expected(SECURITY_INPUT, "pickle.loads("),
            Expected(("design", "maintainability", "other_quality"), "def load_plugins("),
        ),
        note="Unsafe deserialization and a mutable default.",
    ),
    EvalCase(
        id="new_nested_matching",
        path="finance/refunds.py",
        after="""
            def refunded_orders(orders, refunds):
                matched = []
                for order in orders:
                    for refund in refunds:
                        if order.id == refund.order_id:
                            matched.append(order)
                return matched
        """,
        expected=(Expected(("algorithmic_complexity",), "for order in orders", "matched.append(order)"),),
        note="Nested loops over two growing lists.",
    ),
]
