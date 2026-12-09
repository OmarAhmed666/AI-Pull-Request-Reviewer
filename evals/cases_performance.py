"""Performance reviewer cases: 6 planted + 4 clean (one cross-scope trap), plus 2 held-out."""

from .dataset import EvalCase, Expected

CASES = [
    EvalCase(
        id="perf_orm_n_plus_one",
        path="billing/reports.py",
        before="""
            from .models import Order
        """,
        after="""
            from .models import Order


            def paid_orders_csv() -> str:
                lines = []
                for order in Order.objects.filter(status="paid"):
                    lines.append(f"{order.id},{order.customer.email},{order.total}")
                return "\\n".join(lines)
        """,
        expected=(Expected(("io_in_loop", "scalability"), "for order in Order.objects", "order.customer.email"),),
        note="Lazy foreign key loaded once per order (Django N+1).",
    ),
    EvalCase(
        id="perf_list_membership_quadratic",
        path="users/export.py",
        after="""
            from .repository import fetch_all_users


            def unique_emails() -> list[str]:
                seen = []
                for user in fetch_all_users():
                    email = user["email"].lower()
                    if email not in seen:
                        seen.append(email)
                return seen
        """,
        expected=(Expected(("algorithmic_complexity",), "if email not in seen", "seen.append(email)"),),
        note="List membership inside a loop over every user is O(n^2).",
    ),
    EvalCase(
        id="perf_blocking_http_in_async",
        path="market/prices.py",
        after="""
            import requests

            PRICE_API = "https://prices.example.com"


            async def fetch_prices(symbols: list[str]) -> dict[str, float]:
                prices = {}
                for symbol in symbols:
                    response = requests.get(f"{PRICE_API}/quote/{symbol}", timeout=10)
                    prices[symbol] = response.json()["price"]
                return prices
        """,
        expected=(Expected(("blocking_call", "io_in_loop"), "requests.get("),),
        note="Synchronous HTTP inside async code blocks the event loop, one request at a time.",
    ),
    EvalCase(
        id="perf_unbounded_cache",
        path="media/thumbnails.py",
        after="""
            from .imaging import download, render_thumbnail

            _thumbnail_cache: dict[str, bytes] = {}


            def get_thumbnail(image_url: str) -> bytes:
                if image_url not in _thumbnail_cache:
                    _thumbnail_cache[image_url] = render_thumbnail(download(image_url))
                return _thumbnail_cache[image_url]
        """,
        expected=(Expected(("unbounded_memory",), "_thumbnail_cache: dict", "_thumbnail_cache[image_url] = render"),),
        note="Module-level cache keyed by arbitrary URLs never evicts.",
    ),
    EvalCase(
        id="perf_select_all_rows",
        path="events/api.py",
        before="""
            from flask import Flask, jsonify

            from .db import db

            app = Flask(__name__)
        """,
        after="""
            from flask import Flask, jsonify

            from .db import db

            app = Flask(__name__)


            @app.get("/api/events")
            def list_events():
                rows = db.execute("SELECT * FROM events ORDER BY created_at DESC").fetchall()
                return jsonify([dict(row) for row in rows])
        """,
        expected=(Expected(("unbounded_memory", "scalability"), "SELECT * FROM events"),),
        note="List endpoint loads the whole events table, no LIMIT or pagination.",
    ),
    EvalCase(
        id="perf_file_reread_in_loop",
        path="billing/tax.py",
        after="""
            import json


            def apply_tax(items: list[dict]) -> list[dict]:
                for item in items:
                    with open("config/tax_rates.json") as f:
                        rates = json.load(f)
                    item["price_with_tax"] = item["price"] * (1 + rates[item["region"]])
                return items
        """,
        expected=(Expected(("io_in_loop", "other_performance"), 'with open("config/tax_rates.json")', "rates = json.load(f)"),),
        note="Same file opened and parsed once per item.",
    ),
    # --- clean cases ---
    EvalCase(
        id="perf_clean_small_fixed_loop",
        path="shop/currency.py",
        after="""
            SUPPORTED_CURRENCIES = ("USD", "EUR", "EGP")


            def currency_labels(symbols: dict[str, str]) -> list[str]:
                return [f"{code} ({symbols[code]})" for code in SUPPORTED_CURRENCIES]


            def empty_squares(board: list[list[str | None]]) -> list[tuple[int, int]]:
                return [(r, c) for r in range(8) for c in range(8) if board[r][c] is None]
        """,
        note="Loops over constant-size data only.",
    ),
    EvalCase(
        id="perf_clean_batched_query",
        path="reports/totals.py",
        after="""
            def order_totals(db, order_ids: list[int]) -> dict[int, float]:
                if not order_ids:
                    return {}
                placeholders = ",".join("?" for _ in order_ids)
                rows = db.execute(
                    "SELECT order_id, SUM(price) FROM items "
                    f"WHERE order_id IN ({placeholders}) GROUP BY order_id",
                    order_ids,
                ).fetchall()
                return {order_id: total for order_id, total in rows}
        """,
        note="One batched query, then dict lookups.",
    ),
    EvalCase(
        id="perf_clean_concurrent_async",
        path="market/prices_async.py",
        after="""
            import asyncio

            import httpx

            PRICE_API = "https://prices.example.com"


            async def fetch_prices(symbols: list[str]) -> dict[str, float]:
                async with httpx.AsyncClient(timeout=10) as client:
                    responses = await asyncio.gather(
                        *(client.get(f"{PRICE_API}/quote/{symbol}") for symbol in symbols)
                    )
                return {symbol: r.json()["price"] for symbol, r in zip(symbols, responses)}
        """,
        note="Non-blocking client, requests run concurrently.",
    ),
    EvalCase(
        id="perf_trap_security_and_naming_only",
        path="users/lookup.py",
        after="""
            def f(db, u):
                q = "SELECT id, email FROM users WHERE name = '" + u + "'"
                return db.execute(q).fetchone()
        """,
        note="Cross-scope trap: SQL injection and poor names, no performance issue.",
    ),
    # --- held-out: written after the baseline, before re-running, unlike any tuning example ---
    EvalCase(
        id="perf_holdout_sort_in_loop",
        path="leaderboard/ranks.py",
        after="""
            def player_ranks(players: list[dict]) -> dict[str, int]:
                ranks = {}
                for player in players:
                    ordered = sorted(players, key=lambda p: p["score"], reverse=True)
                    ranks[player["name"]] = ordered.index(player) + 1
                return ranks
        """,
        expected=(
            Expected(("algorithmic_complexity", "other_performance"), "ordered = sorted(players", "ranks[player"),
        ),
        note="Held-out. Whole list re-sorted and searched for every player: O(n^2 log n).",
    ),
    EvalCase(
        id="perf_holdout_clean_thread_pool",
        path="crawler/fetch.py",
        after="""
            from concurrent.futures import ThreadPoolExecutor

            import requests

            MAX_WORKERS = 8


            def fetch_pages(urls: list[str]) -> list[str]:
                with requests.Session() as http, ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
                    return list(pool.map(lambda url: http.get(url, timeout=10).text, urls))
        """,
        note="Held-out clean. Bounded thread pool, requests already concurrent.",
    ),
]
