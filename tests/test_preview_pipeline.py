import os
import unittest
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.preview_pipeline import check_page, fetch_page, listing


class PreviewTests(unittest.TestCase):
    @patch.dict(os.environ, THEJOBSAPI_KEY="unused")
    @patch("scripts.preview_pipeline.requests.get")
    def test_sample_is_keyless_and_isolated(self, get):
        get.return_value.status_code = 200
        get.return_value.json.return_value = {"jobs": [{"title": "Analyst", "salary": None}]}
        with TemporaryDirectory() as folder:
            with chdir(folder), patch("tempfile.tempdir", folder):
                check_page(fetch_page("sample"))
            self.assertEqual(list(Path(folder).iterdir()), [])
        get.assert_called_once_with("https://api.thejobsapi.com/v1/demo/jobs",
                                    params={"limit": 10}, headers={}, timeout=30,
                                    allow_redirects=False)

    @patch.dict(os.environ, THEJOBSAPI_KEY="")
    @patch("scripts.preview_pipeline.requests.get")
    def test_account_only_uses_header_and_never_retries(self, get):
        with self.assertRaisesRegex(RuntimeError, "THEJOBSAPI_KEY"):
            fetch_page("account")
        get.assert_not_called()
        os.environ["THEJOBSAPI_KEY"] = "test-key"
        get.return_value.status_code = 429
        with self.assertRaisesRegex(RuntimeError, "HTTP 429"):
            fetch_page("account")
        get.assert_called_once_with("https://api.thejobsapi.com/v1/jobs",
                                    params={"limit": 10, "country": "US", "description": "text"},
                                    headers={"Authorization": "Bearer test-key"}, timeout=30,
                                    allow_redirects=False)

    def test_ceiling_without_a_floor_is_not_a_zero_salary(self):
        job = {"title": "Analyst", "salary": {"min": 0, "max": 80000, "period": "YEAR", "currency": "USD"}}
        self.assertIsNone(listing(job)["salary_min"])
        self.assertEqual(listing(job)["salary_max"], 80000)
        job["salary"].update(period="WEEK", max=1500)
        self.assertIsNone(listing(job)["salary_max"])

    def test_only_annual_usd_reaches_salary_parser(self):
        job = {"title": "Analyst", "salary": {"min": 60000, "period": "YEAR", "currency": "USD"}}
        self.assertEqual(listing(job)["salary_min"], 60000)
        job["salary"]["period"] = "HOUR"
        self.assertIsNone(listing(job)["salary_min"])
        job["salary"].update(period="YEAR", currency="CAD")
        self.assertIsNone(listing(job)["salary_min"])

    def test_empty_response_does_not_count_as_a_pass(self):
        with self.assertRaisesRegex(RuntimeError, "No jobs"):
            check_page({"jobs": []})
