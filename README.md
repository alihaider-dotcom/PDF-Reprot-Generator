# PDF Report Generator

This project turns seed data into a real PDF report using SQLite, SQL aggregation, HTML templating, Playwright PDF rendering, and an API that serves the generated file by link. It also includes the requested background-job stretch pattern so the report can be generated asynchronously instead of blocking the request.

## Dataset

This project uses the little-shop demo dataset:
- table: `orders`
- columns: `id`, `customer`, `product`, `amount`, `created_at`
- seed data: 200 generated orders from the last 30 days

## Quick start

1. Install dependencies:
   ```bash
   python -m venv .venv
   . .venv/bin/activate
   python -m pip install -r requirements.txt
   python -m playwright install chromium
   ```

2. Seed the database:
   ```bash
   python seed.py
   ```

3. Start the API:
   ```bash
   uvicorn app:app --host 0.0.0.0 --port 8000
   ```

4. Check the API root:
   ```bash
   curl http://localhost:8000/
   ```

5. Generate a report:
   ```bash
   curl -i -X POST http://localhost:8000/reports
   ```

6. Poll the job status:
   ```bash
   curl http://localhost:8000/reports/1/status
   ```

7. Download the file:
   ```bash
   curl -o my-report.pdf http://localhost:8000/reports/1/file
   ```

## SQL used

```sql
SELECT COUNT(*) AS total_orders FROM orders;

SELECT COALESCE(SUM(amount), 0) AS total_revenue FROM orders;

SELECT product, SUM(amount) AS revenue
FROM orders
GROUP BY product
ORDER BY revenue DESC
LIMIT 5;

SELECT date(created_at) AS day, COUNT(*) AS order_count
FROM orders
WHERE created_at >= datetime('now', '-6 days')
GROUP BY date(created_at)
ORDER BY day ASC;
```

## API endpoints

- `GET /` → API home info
- `GET /health` → returns `{"status":"ok"}`
- `POST /reports` → creates or reuses a report for the day, then returns the report id and file link
- `GET /reports/{id}/status` → shows `queued`, `running`, `completed`, or `failed`
- `GET /reports/{id}` → returns report metadata
- `GET /reports/{id}/file` → downloads the PDF file

## Notes from the workshop

At the point where a user waits several seconds for the response, this work should move out of the request and into a background job or queue. That is exactly the problem the workshop was teaching: the request should acknowledge the task quickly, while the expensive export runs separately.

The duplicate-check protects against accidental double-clicks and retry storms. A missing check can cause the same report to be generated twice, which can easily lead to duplicate email sends or duplicate invoices for the same customer.

## Screenshot proof

![Page 1 of the generated PDF](docs/report-screenshot.png)

The screenshot is generated from the report PDF after running the pipeline successfully.
