"""Smoke-test transform and load with one US page in a disposable DuckDB."""

import argparse
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import requests

from src.load import load
from src.transform import transform


def fetch_page(mode: str) -> dict:
    params = {"limit": 10}
    headers = {}
    if mode == "sample":
        path = "demo/jobs"
    elif mode == "account":
        key = os.getenv("THEJOBSAPI_KEY", "").strip()
        if not key:
            raise RuntimeError("Set THEJOBSAPI_KEY for account mode.")
        headers["Authorization"] = f"Bearer {key}"
        params.update(country="US", description="text")
        path = "jobs"
    else:
        raise ValueError("Choose sample or account.")

    response = requests.get(f"https://api.thejobsapi.com/v1/{path}", params=params,
                            headers=headers, timeout=30, allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError(f"The Jobs API returned HTTP {response.status_code}")
    return response.json()


def listing(job: dict) -> dict:
    # The dashboard expects annual dollar amounts, never hourly rates.
    salary = job.get("salary") or {}
    if salary.get("period") != "YEAR" or salary.get("currency") != "USD":
        salary = {}
    return {
        "title": job["title"],
        "description": job.get("description_text"),
        "salary_min": salary.get("min") or None,
        "salary_max": salary.get("max"),
    }


def check_page(page: dict) -> None:
    listings = [listing(job) for job in page["jobs"]]
    if not listings:
        raise RuntimeError("No jobs returned, cannot check the pipeline.")
    rows, meta = transform([{
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "tech_stack": "preview",
        "location": "US",
        "job_count": len(listings),
        "listings": listings,
    }])
    with TemporaryDirectory() as folder:
        path = Path(folder) / "preview.duckdb"
        load(rows, meta, db_path=path)
        with duckdb.connect(str(path), read_only=True) as db:
            result = db.execute("""
                SELECT job_count, status
                FROM job_market_history JOIN pipeline_runs USING (run_id)
            """).fetchall()
            if result != [(len(listings), "success")]:
                raise RuntimeError("The preview run did not round-trip through DuckDB.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["sample", "account"])
    mode = parser.parse_args().mode
    try:
        page = fetch_page(mode)
        check_page(page)
        source = f"sample of {page['sample']['size']} US jobs" if mode == "sample" else "US account"
    except (requests.RequestException, KeyError, TypeError, ValueError):
        parser.error("Could not read the preview page.")
    except RuntimeError as exc:
        parser.error(str(exc))
    print(f"Transform and load passed with {len(page['jobs'])} listings from the {source}.")


if __name__ == "__main__":
    main()
