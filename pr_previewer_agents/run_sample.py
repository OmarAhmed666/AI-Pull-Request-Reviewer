"""Run the three reviewers on a sample diff with the configured free Gemini model.

Usage (from the repository root):
    python -m pr_previewer_agents.run_sample

Needs LLM_MODEL and GOOGLE_API_KEY in the environment or in
pr_previewer_agents/.env. One run makes 3 LLM calls (one per reviewer); a
reviewer is retried once only on a transient 5xx/timeout, never on 429.
"""

import asyncio
import json
import time

from .execution import review_diff

# One planted problem per reviewer: SQL injection (security), a query per
# order inside a loop (performance), and duplicated discount logic (quality).
SAMPLE_DIFF = """diff --git a/shop/orders.py b/shop/orders.py
index 1234567..abcdef0 100644
--- a/shop/orders.py
+++ b/shop/orders.py
@@ -1,5 +1,28 @@
 import sqlite3


 def get_connection():
     return sqlite3.connect("shop.db")
+
+
+def find_user(conn, username):
+    query = "SELECT id, email FROM users WHERE name = '" + username + "'"
+    return conn.execute(query).fetchone()
+
+
+def order_totals(conn, order_ids):
+    totals = []
+    for order_id in order_ids:
+        row = conn.execute(
+            "SELECT SUM(price) FROM items WHERE order_id = ?", (order_id,)
+        ).fetchone()
+        totals.append(row[0])
+    return totals
+
+
+def member_price(price):
+    return price - price * 0.15 if price > 100 else price
+
+
+def checkout_price(price):
+    return price - price * 0.15 if price > 100 else price
"""


async def main() -> None:
    started = time.perf_counter()
    results = await review_diff(SAMPLE_DIFF)
    elapsed = time.perf_counter() - started

    print(json.dumps({name: r.model_dump(mode="json") for name, r in results.items()}, indent=2))
    print()
    for name, result in results.items():
        if result.report is not None:
            print(f"{name:13} ok     {len(result.report.findings)} finding(s)")
        else:
            print(f"{name:13} error  {result.error.code}: {result.error.message}")
    print(f"{elapsed:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
