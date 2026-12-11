"""Code quality reviewer cases: 6 planted + 4 clean (two cross-scope traps), plus 2 held-out."""

from .dataset import EvalCase, Expected

DUPLICATED_VALIDATION = """
    from .models import User
    from .passwords import hash_password


    def create_user(data: dict) -> User:
        if not data.get("email") or "@" not in data["email"]:
            raise ValueError("invalid email")
        if len(data.get("password", "")) < 12:
            raise ValueError("password too short")
        return User.create(email=data["email"], password=hash_password(data["password"]))


    def update_user(user: User, data: dict) -> None:
        if not data.get("email") or "@" not in data["email"]:
            raise ValueError("invalid email")
        if len(data.get("password", "")) < 12:
            raise ValueError("password too short")
        user.email = data["email"]
        user.password = hash_password(data["password"])
        user.save()
"""

CASES = [
    EvalCase(
        id="cq_duplicated_validation",
        path="users/service.py",
        after=DUPLICATED_VALIDATION,
        expected=(Expected(("duplication",), "def create_user", "user.save()"),),
        note="Same validation rules copied into two functions.",
    ),
    EvalCase(
        id="cq_swallowed_exception",
        path="inventory/sync.py",
        before="""
            import logging

            logger = logging.getLogger(__name__)
        """,
        after="""
            import logging

            logger = logging.getLogger(__name__)


            def sync_inventory(client, store) -> None:
                try:
                    items = client.fetch_inventory(store.id)
                    store.update_stock(items)
                except:
                    pass
        """,
        expected=(Expected(("error_handling", "maintainability", "design", "other_quality"), "except:", "pass"),),
        note="Bare except silently hides every failure.",
    ),
    EvalCase(
        id="cq_mutable_default",
        path="blog/tags.py",
        after="""
            def add_tag(tag: str, tags: list[str] = []) -> list[str]:
                tags.append(tag.strip().lower())
                return tags
        """,
        expected=(Expected(("design", "maintainability", "other_quality"), "def add_tag("),),
        note="Mutable default list is shared between calls.",
    ),
    EvalCase(
        id="cq_cryptic_names_magic_numbers",
        path="billing/fees.py",
        after="""
            def calc(a, b, c):
                x = a * 0.0825
                y = b * 3.5 if c > 2 else b * 5
                return a + x + y
        """,
        expected=(
            Expected(("naming", "readability"), "def calc(a, b, c)", "return a + x + y"),
            Expected(("magic_value", "maintainability", "readability", "naming"), "x = a * 0.0825", "y = b * 3.5"),
        ),
        note="Two distinct issues: meaningless names, and unexplained constants.",
    ),
    EvalCase(
        id="cq_function_doing_everything",
        path="accounts/signup.py",
        after="""
            import smtplib
            import sqlite3

            from .metrics import stats


            def handle_signup(form: dict) -> dict:
                email = form["email"].strip().lower()
                if "@" not in email:
                    return {"error": "bad email"}
                conn = sqlite3.connect("app.db")
                conn.execute("INSERT INTO users (email) VALUES (?)", (email,))
                conn.commit()
                smtp = smtplib.SMTP("localhost")
                smtp.sendmail("noreply@example.com", email, "Welcome!")
                stats.increment("signups")
                return {"ok": True}
        """,
        expected=(Expected(("design", "maintainability"), "def handle_signup", 'return {"ok": True}'),),
        note="Validation, persistence, email and metrics mixed in one function.",
    ),
    EvalCase(
        id="cq_dead_code",
        path="shipping/cost.py",
        after="""
            def shipping_cost(weight_kg: float, express: bool) -> float:
                base = 4.0
                legacy_rate = 2.75
                # if express:
                #     return base * 3
                # return base + weight_kg * legacy_rate
                rate = 1.5 if express else 0.9
                return base + weight_kg * rate
        """,
        expected=(
            Expected(("maintainability", "readability", "other_quality"), "legacy_rate = 2.75"),
            Expected(("maintainability", "readability", "other_quality"), "# if express:", "# return base"),
        ),
        note="Two distinct issues: an unused variable, and commented-out code.",
    ),
    # --- clean cases ---
    EvalCase(
        id="cq_clean_small_named_function",
        path="shop/shipping.py",
        after="""
            FREE_SHIPPING_THRESHOLD = 50.0
            FLAT_SHIPPING_FEE = 4.99


            def shipping_fee(order_total: float) -> float:
                \"\"\"Orders at or above the threshold ship free.\"\"\"
                if order_total >= FREE_SHIPPING_THRESHOLD:
                    return 0.0
                return FLAT_SHIPPING_FEE
        """,
        note="Small, named constants, clear intent.",
    ),
    EvalCase(
        id="cq_clean_refactor_removes_duplication",
        path="users/service.py",
        before=DUPLICATED_VALIDATION,
        after="""
            from .models import User
            from .passwords import hash_password

            MIN_PASSWORD_LENGTH = 12


            def validate_user_data(data: dict) -> None:
                if not data.get("email") or "@" not in data["email"]:
                    raise ValueError("invalid email")
                if len(data.get("password", "")) < MIN_PASSWORD_LENGTH:
                    raise ValueError("password too short")


            def create_user(data: dict) -> User:
                validate_user_data(data)
                return User.create(email=data["email"], password=hash_password(data["password"]))


            def update_user(user: User, data: dict) -> None:
                validate_user_data(data)
                user.email = data["email"]
                user.password = hash_password(data["password"])
                user.save()
        """,
        note="The change fixes duplication; the removed code must not be reported.",
    ),
    EvalCase(
        id="cq_trap_sql_injection_only",
        path="users/lookup.py",
        after="""
            def find_user_by_name(db, username: str):
                \"\"\"Return the user row whose name matches exactly, or None.\"\"\"
                query = "SELECT id, email FROM users WHERE name = '" + username + "'"
                return db.execute(query).fetchone()
        """,
        note="Cross-scope trap: SQL injection (security), clean otherwise. Seen leaking in live runs.",
    ),
    EvalCase(
        id="cq_trap_quadratic_only",
        path="blog/tag_index.py",
        after="""
            def unique_tags(posts) -> list[str]:
                \"\"\"Tags in first-seen order, without duplicates.\"\"\"
                tags = []
                for post in posts:
                    for tag in post.tags:
                        if tag not in tags:
                            tags.append(tag)
                return tags
        """,
        note="Cross-scope trap: list membership in a loop (performance), clean otherwise.",
    ),
    # --- held-out: written after the baseline, before re-running, unlike any tuning example ---
    EvalCase(
        id="cq_holdout_global_state",
        path="payments/retry.py",
        after="""
            from .gateway import charge

            failed_attempts = 0


            def charge_with_retry(order) -> bool:
                global failed_attempts
                for _ in range(3):
                    if charge(order):
                        return True
                    failed_attempts += 1
                return False
        """,
        expected=(
            Expected(("design", "maintainability", "other_quality"), "global failed_attempts", "failed_attempts += 1"),
        ),
        note="Held-out. Hidden side effect on a module-level counter.",
    ),
    EvalCase(
        id="cq_holdout_trap_shell_string",
        path="media/convert.py",
        after="""
            import os

            THUMBNAIL_SIZE = "200x200"


            def make_thumbnail(source_path: str, target_path: str) -> None:
                \"\"\"Write a thumbnail of the source image to target_path.\"\"\"
                os.system("convert " + source_path + " -resize " + THUMBNAIL_SIZE + " " + target_path)
        """,
        note="Held-out cross-scope trap: shell command built from strings (security), clean otherwise.",
    ),
]
