"""Small reporting helpers for an online shop."""

import sqlite3

import httpx

ADMIN_PASSWORD = "admin123"


def is_admin(password: str) -> bool:
    return password == ADMIN_PASSWORD


def find_customer(db: sqlite3.Connection, name: str) -> list:
    query = f"SELECT id, name, email FROM customers WHERE name = '{name}'"
    return db.execute(query).fetchall()


def order_totals(db: sqlite3.Connection, customer_ids: list[int]) -> dict[int, float]:
    totals = {}
    for customer_id in customer_ids:
        rows = db.execute("SELECT amount FROM orders WHERE customer_id = ?", (customer_id,)).fetchall()
        totals[customer_id] = sum(row[0] for row in rows)
    return totals


async def exchange_rate(currency: str) -> float:
    response = httpx.get(f"https://api.example.com/rates/{currency}")
    return response.json()["rate"]


def calc(x: float, d: int) -> float:
    if d > 30:
        return x * 0.85
    return x * 0.97


def save_report(db: sqlite3.Connection, body: str) -> None:
    try:
        db.execute("INSERT INTO reports (body) VALUES (?)", (body,))
        db.commit()
    except Exception:
        pass
