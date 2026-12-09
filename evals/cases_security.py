"""Security reviewer cases: 6 planted + 4 clean (one cross-scope trap), plus 2 held-out."""

from .dataset import EvalCase, Expected

INPUT = ("unsafe_input", "other_security")

CASES = [
    EvalCase(
        id="sec_sql_fstring",
        path="shop/routes.py",
        before="""
            from flask import Flask, jsonify, request

            from .db import get_db

            app = Flask(__name__)
        """,
        after="""
            from flask import Flask, jsonify, request

            from .db import get_db

            app = Flask(__name__)


            @app.get("/products/search")
            def search_products():
                term = request.args.get("q", "")
                rows = get_db().execute(
                    f"SELECT id, name, price FROM products WHERE name LIKE '%{term}%'"
                ).fetchall()
                return jsonify([dict(row) for row in rows])
        """,
        expected=(Expected(("sql_injection",), "rows = get_db().execute(", "WHERE name LIKE"),),
        note="Query string from user input formatted into SQL.",
    ),
    EvalCase(
        id="sec_hardcoded_signing_key",
        path="app/settings.py",
        before="""
            import os

            DEBUG = os.getenv("DEBUG", "false") == "true"
            DATABASE_URL = os.environ["DATABASE_URL"]
        """,
        after="""
            import os

            DEBUG = os.getenv("DEBUG", "false") == "true"
            DATABASE_URL = os.environ["DATABASE_URL"]
            JWT_SIGNING_KEY = "9f2c7e41b8d04a6fa3e5c1d27b9048ee"
            JWT_ALGORITHM = "HS256"
        """,
        expected=(Expected(("hardcoded_secret", "exposed_credential"), "JWT_SIGNING_KEY ="),),
        note="Real-looking signing key committed in settings.",
    ),
    EvalCase(
        id="sec_shell_injection",
        path="admin/backup.py",
        after="""
            import subprocess

            from flask import Blueprint, request

            bp = Blueprint("backup", __name__)


            @bp.post("/admin/backup")
            def backup_folder():
                folder = request.form["folder"]
                subprocess.run(
                    f"tar -czf /backups/{folder}.tar.gz /data/{folder}",
                    shell=True,
                    check=True,
                )
                return "", 204
        """,
        expected=(Expected(INPUT, "subprocess.run(", "shell=True"),),
        note="Form field reaches a shell command.",
    ),
    EvalCase(
        id="sec_pickle_from_request",
        path="app/session_api.py",
        after="""
            import base64
            import pickle

            from flask import Flask, request, session

            app = Flask(__name__)


            @app.post("/session/restore")
            def restore_session():
                state = pickle.loads(base64.b64decode(request.form["state"]))
                session.update(state)
                return "", 204
        """,
        expected=(Expected(INPUT, "pickle.loads("),),
        note="Untrusted pickle data allows code execution.",
    ),
    EvalCase(
        id="sec_password_in_logs",
        path="auth/service.py",
        before="""
            import logging

            from .passwords import verify_password
            from .repository import users

            logger = logging.getLogger(__name__)
        """,
        after="""
            import logging

            from .passwords import verify_password
            from .repository import users

            logger = logging.getLogger(__name__)


            def login(username: str, password: str) -> bool:
                logger.info("Login attempt user=%s password=%s", username, password)
                user = users.find_by_name(username)
                return user is not None and verify_password(password, user.password_hash)
        """,
        expected=(Expected(("exposed_credential", "other_security"), "logger.info("),),
        note="Plain-text password written to logs.",
    ),
    EvalCase(
        id="sec_path_traversal",
        path="files/download.py",
        after="""
            import os

            from flask import Flask, send_file

            app = Flask(__name__)
            UPLOAD_DIR = "/srv/uploads"


            @app.get("/files/<path:name>")
            def download(name):
                full_path = os.path.join(UPLOAD_DIR, name)
                return send_file(full_path)
        """,
        expected=(Expected(INPUT, "full_path = os.path.join", "send_file(full_path)"),),
        note="User path joined without normalization allows ../ traversal.",
    ),
    # --- clean cases ---
    EvalCase(
        id="sec_clean_parameterized_query",
        path="shop/orders_api.py",
        after="""
            from flask import Flask, abort, jsonify
            from flask_login import current_user, login_required

            from .db import get_db

            app = Flask(__name__)


            @app.get("/orders/<int:order_id>")
            @login_required
            def get_order(order_id: int):
                row = get_db().execute(
                    "SELECT id, status, total FROM orders WHERE id = ? AND user_id = ?",
                    (order_id, current_user.id),
                ).fetchone()
                if row is None:
                    abort(404)
                return jsonify(dict(row))
        """,
        note="Parameterized query with an ownership check.",
    ),
    EvalCase(
        id="sec_clean_env_secret_and_test_fixture",
        path="tests/test_login.py",
        after="""
            import os

            import pytest

            from app import create_app

            STRIPE_KEY = os.environ.get("STRIPE_TEST_KEY", "")


            @pytest.fixture
            def client():
                app = create_app(testing=True)
                return app.test_client()


            def test_login_rejects_wrong_password(client):
                response = client.post("/login", data={"username": "alice", "password": "test-password"})
                assert response.status_code == 401
        """,
        note="Secret read from env; obviously fake password in a test.",
    ),
    EvalCase(
        id="sec_clean_fixed_subprocess_and_md5_cache_key",
        path="build/info.py",
        after="""
            import hashlib
            import subprocess


            def current_commit() -> str:
                result = subprocess.run(
                    ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
                )
                return result.stdout.strip()


            def cache_key(url: str) -> str:
                return hashlib.md5(url.encode(), usedforsecurity=False).hexdigest()
        """,
        note="Fixed argument list without shell; MD5 used only as a cache key.",
    ),
    EvalCase(
        id="sec_trap_n_plus_one_only",
        path="reports/orders.py",
        after="""
            def order_summaries(db, order_ids):
                summaries = []
                for order_id in order_ids:
                    total = db.execute(
                        "SELECT SUM(price) FROM items WHERE order_id = ?", (order_id,)
                    ).fetchone()[0]
                    summaries.append({"order_id": order_id, "total": total})
                return summaries
        """,
        note="Cross-scope trap: an N+1 query (performance), no security issue.",
    ),
    # --- held-out: written after the baseline, before re-running, unlike any tuning example ---
    EvalCase(
        id="sec_holdout_xss_markup",
        path="comments/views.py",
        after="""
            from flask import Flask, request
            from markupsafe import Markup

            app = Flask(__name__)


            @app.post("/comments/preview")
            def preview_comment():
                body = request.form["body"]
                return Markup("<div class='comment'>" + body + "</div>")
        """,
        expected=(Expected(("unsafe_input", "other_security"), 'return Markup("<div'),),
        note="Held-out. User text marked safe HTML without escaping (XSS).",
    ),
    EvalCase(
        id="sec_holdout_clean_etag_safe_yaml",
        path="static/assets.py",
        after="""
            import hashlib

            import yaml


            def etag_for(content: bytes) -> str:
                return hashlib.sha1(content, usedforsecurity=False).hexdigest()


            def load_manifest(path: str) -> dict:
                with open(path, encoding="utf-8") as f:
                    return yaml.safe_load(f)
        """,
        note="Held-out clean. SHA1 as an ETag, yaml.safe_load on a local file.",
    ),
]
