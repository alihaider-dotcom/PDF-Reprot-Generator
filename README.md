# PDF Report Generator

This project builds a small report pipeline from SQLite data into a real PDF document. It follows the workshop sequence: query data with SQL, render the report as HTML, print it to PDF with Playwright, store the file on disk, and serve it by link from the API.

## Dataset chosen

This project uses the little shop dataset: a SQLite table named `orders` with `id`, `customer`, `product`, `amount`, and `created_at`. The seed script creates 200 random orders covering the last 30 days.

## Run it locally

1. Install dependencies:
   ```bash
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
4. Generate a report:
   ```bash
   curl -i -X POST http://localhost:8000/reports
   ```
5. Download the PDF:
   ```bash
   curl -o my-report.pdf http://localhost:8000/reports/1/file
   ```

## SQL aggregation used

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

## API behaviour

- `GET /health` → returns `{ "status": "ok" }`
- `POST /reports` → enqueues a PDF report job and immediately returns `202` with the job id and status while the PDF is built in the background
- `GET /reports/:id/status` → returns the job status (`queued`, `running`, `completed`, `failed`)
- `GET /reports/:id` → returns the metadata row including the downloadable link
- `GET /reports/:id/file` → serves the PDF file from disk
- Duplicate requests on the same day return the same `id` and create only one file unless `force` is supplied.

## Background-job pattern

This version demonstrates the exact job pattern discussed in the workshop: the request accepts the work quickly, stores the job state in SQLite, and a background task performs the PDF rendering off-thread instead of blocking the HTTP response. A scheduled daily job also runs at 02:00 to generate a report automatically when needed.

The point where I would move this work out of the request is when the report takes long enough to block a user or when multiple users submit it at once; that is where a queue or scheduler becomes the right production pattern.

## Proof of download

```bash
curl -i -X POST http://localhost:8000/reports
```

Example response:

```json
{"id":1,"file":"/reports/1/file"}
```

```bash
curl -o my-report.pdf http://localhost:8000/reports/1/file
```

This downloads a real PDF generated from the seeded SQLite data.

## Stage 4 and Stage 5 notes

At what point would I move this work out of the request? I would move it out when the endpoint begins to block users for several seconds or when multiple requests could pile up at once, because the web request becomes fragile and keeps the user waiting.

What problem does the duplicate-check protect against? It protects against accidental double-clicks and retry storms, which can create duplicate invoice or email jobs for the same person; a missing check can easily trigger the same report twice and cost money.

## Stretch: job scheduler notes

The background job pattern is now implemented with a queued status and an automatic daily report task. This mirrors the workshop's AI/job lesson: the HTTP request returns immediately, while the heavy PDF work runs asynchronously in the background.

## Screenshot

![Page 1 of the generated PDF](docs/report-screenshot.png)

The screenshot is generated from the report PDF after running the pipeline successfully.
