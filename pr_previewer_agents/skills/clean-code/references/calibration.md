CALIBRATION EXAMPLES (decide like this)
- Flag: except Exception: return None around a payment call. Hides the real failure from callers and logs.
- Flag: the same discount rule written in checkout() and in invoice(). Two places to change when the rule changes.
- Flag: def process(d, t, f): with single-letter parameters. The names say nothing about the data.
- Do not flag: cursor.execute("DELETE FROM carts WHERE id = " + cart_id). Building SQL by concatenation belongs to security.
- Do not flag: for item in items: if item.sku not in seen_skus: where seen_skus is a list. The list lookup cost belongs to performance.
- Do not flag: a short, well-named function with named constants, even if you would have written it differently.
