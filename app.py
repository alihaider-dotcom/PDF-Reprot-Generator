from __future__ import annotations

import asyncio
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from playwright.sync_api import sync_playwright

DB_PATH = Path("report.db")
REPORTS_DIR = Path("reports")
REPORTS_DIR.mkdir(exist_ok=True)

app = FastAPI(title="PDF Report Generator")
scheduler = AsyncIOScheduler()


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer TEXT NOT NULL,
                product TEXT NOT NULL,
                amount REAL NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                payload TEXT,
                error TEXT
            )
            """
        )
        columns = [row[1] for row in conn.execute("PRAGMA table_info(reports)").fetchall()]
        if "status" not in columns:
            conn.execute("ALTER TABLE reports ADD COLUMN status TEXT NOT NULL DEFAULT 'pending'")
        if "payload" not in columns:
            conn.execute("ALTER TABLE reports ADD COLUMN payload TEXT")
        if "error" not in columns:
            conn.execute("ALTER TABLE reports ADD COLUMN error TEXT")
        conn.commit()


@app.on_event("startup")
def startup_event() -> None:
    init_db()
    if not scheduler.running:
        scheduler.start()
    scheduler.add_job(
        generate_daily_report,
        "cron",
        hour=2,
        minute=0,
        id="daily_report_job",
        replace_existing=True,
        max_instances=1,
    )


@app.on_event("shutdown")
def shutdown_event() -> None:
    if scheduler.running:
        scheduler.shutdown()


def seed_database() -> None:
    init_db()
    random.seed(42)
    with get_connection() as conn:
        conn.execute("DELETE FROM orders")
        product_names = [
            "Laptop Sleeve",
            "Mechanical Keyboard",
            "Wireless Mouse",
            "Monitor Stand",
            "USB-C Hub",
            "Noise Cancelling Headphones",
        ]
        start_date = datetime.utcnow() - timedelta(days=29)
        for _ in range(200):
            customer = f"Customer {random.randint(1, 40)}"
            product = random.choice(product_names)
            amount = round(random.uniform(5, 200), 2)
            created_at = start_date + timedelta(
                days=random.randint(0, 29),
                hours=random.randint(0, 23),
                minutes=random.randint(0, 59),
                seconds=random.randint(0, 59),
            )
            conn.execute(
                "INSERT INTO orders (customer, product, amount, created_at) VALUES (?, ?, ?, ?)",
                (customer, product, amount, created_at.strftime("%Y-%m-%d %H:%M:%S")),
            )
        conn.commit()


def get_report_data() -> dict[str, Any]:
    with get_connection() as conn:
        total_orders = conn.execute("SELECT COUNT(*) AS total_orders FROM orders").fetchone()["total_orders"]
        total_revenue = conn.execute("SELECT COALESCE(SUM(amount), 0) AS total_revenue FROM orders").fetchone()["total_revenue"]
        top_products = conn.execute(
            """
            SELECT product, SUM(amount) AS revenue
            FROM orders
            GROUP BY product
            ORDER BY revenue DESC
            LIMIT 5
            """
        ).fetchall()

        orders_per_day = conn.execute(
            """
            SELECT date(created_at) AS day, COUNT(*) AS order_count
            FROM orders
            WHERE created_at >= datetime('now', '-6 days')
            GROUP BY date(created_at)
            ORDER BY day ASC
            """
        ).fetchall()

        all_orders = conn.execute(
            "SELECT id, customer, product, amount, created_at FROM orders ORDER BY created_at DESC"
        ).fetchall()

    start_day = datetime.utcnow().date() - timedelta(days=6)
    ordered_days: list[dict[str, Any]] = []
    for index in range(7):
        current_day = start_day + timedelta(days=index)
        key = current_day.strftime("%Y-%m-%d")
        found = next((row for row in orders_per_day if row["day"] == key), None)
        ordered_days.append({"day": key, "order_count": found["order_count"] if found else 0})

    return {
        "total_orders": total_orders,
        "total_revenue": round(float(total_revenue), 2),
        "top_products": [
            {"product": row["product"], "revenue": round(float(row["revenue"]), 2)}
            for row in top_products
        ],
        "orders_per_day": ordered_days,
        "all_orders": [
            {
                "id": row["id"],
                "customer": row["customer"],
                "product": row["product"],
                "amount": round(float(row["amount"]), 2),
                "created_at": row["created_at"],
            }
            for row in all_orders
        ],
    }


def build_report_html(report: dict[str, Any]) -> str:
    today = datetime.utcnow().strftime("%Y-%m-%d")
    top_rows = "".join(
        f"<tr><td>{item['product']}</td><td>${item['revenue']:.2f}</td></tr>"
        for item in report["top_products"]
    )
    order_rows = "".join(
        f"<tr><td>{item['id']}</td><td>{item['customer']}</td><td>{item['product']}</td><td>${item['amount']:.2f}</td><td>{item['created_at']}</td></tr>"
        for item in report["all_orders"]
    )
    daily_rows = "".join(
        f"<tr><td>{item['day']}</td><td>{item['order_count']}</td></tr>"
        for item in report["orders_per_day"]
    )

    return f"""
    <!DOCTYPE html>
    <html lang="en">
      <head>
        <meta charset="UTF-8" />
        <title>Sales Report</title>
        <style>
          body {{
            font-family: Arial, sans-serif;
            margin: 24px;
            color: #111827;
          }}
          h1 {{ margin-bottom: 8px; }}
          .summary {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 12px;
            margin: 20px 0;
          }}
          .stat {{
            border: 1px solid #d1d5db;
            border-radius: 8px;
            padding: 12px;
            background: #f9fafb;
          }}
          .stat strong {{ display: block; font-size: 14px; margin-bottom: 6px; }}
          table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 11px;
            margin-top: 10px;
          }}
          th, td {{
            border: 1px solid #e5e7eb;
            padding: 8px;
            text-align: left;
          }}
          thead {{
            display: table-header-group;
          }}
          tr {{
            break-inside: avoid;
            page-break-inside: avoid;
          }}
          @media print {{
            body {{ margin: 0; }}
            tr {{ break-inside: avoid; page-break-inside: avoid; }}
            thead {{ display: table-header-group; }}
          }}
        </style>
      </head>
      <body>
        <h1>FlyRank Sales Report</h1>
        <p>Generated on: {today}</p>

        <div class="summary">
          <div class="stat">
            <strong>Total Orders</strong>
            <span>{report['total_orders']}</span>
          </div>
          <div class="stat">
            <strong>Total Revenue</strong>
            <span>${report['total_revenue']:.2f}</span>
          </div>
        </div>

        <h2>Top 5 Products by Revenue</h2>
        <table>
          <thead>
            <tr><th>Product</th><th>Revenue</th></tr>
          </thead>
          <tbody>
            {top_rows}
          </tbody>
        </table>

        <h2>Orders per Day (Last 7 Days)</h2>
        <table>
          <thead>
            <tr><th>Day</th><th>Orders</th></tr>
          </thead>
          <tbody>
            {daily_rows}
          </tbody>
        </table>

        <h2>All Orders</h2>
        <table>
          <thead>
            <tr><th>ID</th><th>Customer</th><th>Product</th><th>Amount</th><th>Created At</th></tr>
          </thead>
          <tbody>
            {order_rows}
          </tbody>
        </table>
      </body>
    </html>
    """


async def generate_report_pdf(report_id: int) -> str:
    report_data = get_report_data()
    html = build_report_html(report_data)
    output_path = REPORTS_DIR / f"{report_id}.pdf"

    def render_pdf() -> str:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path="/usr/bin/google-chrome",
                headless=True,
                args=["--no-sandbox", "--disable-dev-shm-usage"],
            )
            page = browser.new_page(viewport={"width": 1200, "height": 1600}, device_scale_factor=2)
            page.emulate_media(media="print")
            page.set_content(html, wait_until="load")
            page.pdf(path=str(output_path), format="A4", print_background=True)
            browser.close()
        return str(output_path)

    return await asyncio.to_thread(render_pdf)


def get_latest_report_for_today() -> dict[str, Any] | None:
    with get_connection() as conn:
        report = conn.execute(
            "SELECT * FROM reports WHERE date(created_at) = date('now') ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if report is None:
        return None
    return dict(report)


async def generate_report_job(report_id: int) -> None:
    try:
        with get_connection() as conn:
            conn.execute("UPDATE reports SET status = ? WHERE id = ?", ("running", report_id))
            conn.commit()

        file_path = await generate_report_pdf(report_id)

        with get_connection() as conn:
            conn.execute(
                "UPDATE reports SET path = ?, status = ?, error = ? WHERE id = ?",
                (file_path, "completed", None, report_id),
            )
            conn.commit()
    except Exception as exc:
        with get_connection() as conn:
            conn.execute(
                "UPDATE reports SET status = ?, error = ? WHERE id = ?",
                ("failed", str(exc), report_id),
            )
            conn.commit()


def enqueue_report_task(report_id: int) -> None:
    asyncio.create_task(generate_report_job(report_id))


def generate_daily_report() -> None:
    existing = get_latest_report_for_today()
    if existing is not None:
        return
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO reports (path, created_at, status, payload) VALUES (?, ?, ?, ?)",
            (None, datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), "pending", "scheduled"),
        )
        report_id = cursor.lastrowid
        conn.commit()
    enqueue_report_task(report_id)


@app.get("/")
def root() -> dict[str, str | dict[str, str]]:
    return {
        "message": "PDF Report Generator API",
        "endpoints": {
            "health": "/health",
            "create_report": "/reports",
            "report_status": "/reports/{id}/status",
            "download_report": "/reports/{id}/file",
        },
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/reports")
async def create_report(request: Request) -> JSONResponse:
    payload = await request.json() if await request.body() else {}
    force = bool(payload.get("force", False))

    existing = get_latest_report_for_today()
    if existing and not force:
        return JSONResponse(
            status_code=200,
            content={"id": existing["id"], "file": f"/reports/{existing['id']}/file"},
        )

    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO reports (path, created_at, status, payload) VALUES (?, ?, ?, ?)",
            (None, datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"), "queued", "manual"),
        )
        report_id = cursor.lastrowid
        conn.commit()

    enqueue_report_task(report_id)

    return JSONResponse(
        status_code=202,
        content={"id": report_id, "status": "queued", "file": f"/reports/{report_id}/file"},
    )


@app.get("/reports/{report_id}/status")
def get_report_status(report_id: int) -> dict[str, Any]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return {
        "id": row["id"],
        "status": row["status"],
        "path": row["path"],
        "error": row["error"],
        "file": f"/reports/{row['id']}/file" if row["path"] else None,
    }


@app.get("/reports")
def list_reports() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM reports ORDER BY id DESC").fetchall()
    return [{
        "id": row["id"],
        "path": row["path"],
        "created_at": row["created_at"],
        "file": f"/reports/{row['id']}/file",
    } for row in rows]


@app.get("/reports/{report_id}")
def fetch_report(report_id: int) -> dict[str, Any]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return {
        "id": row["id"],
        "path": row["path"],
        "created_at": row["created_at"],
        "file": f"/reports/{row['id']}/file",
    }


@app.get("/reports/{report_id}/file")
def serve_report(report_id: int) -> FileResponse:
    with get_connection() as conn:
        row = conn.execute("SELECT path FROM reports WHERE id = ?", (report_id,)).fetchone()
    if row is None or not row["path"]:
        raise HTTPException(status_code=404, detail="Report not found")
    file_path = Path(row["path"])
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Report file missing")
    return FileResponse(file_path, media_type="application/pdf", filename=f"report-{report_id}.pdf")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
