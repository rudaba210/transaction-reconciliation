import csv
import io
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from .models import ReviewDecision, Run

SAMPLES = Path(__file__).parent / "samples"


class DashboardTest(TestCase):
    def test_sample_batch_covers_all_statuses_and_reuses_run(self):
        for _ in range(2):
            response = self.client.post("/", {"action": "sample"})
            self.assertEqual(response.status_code, 200)
            for status in ("Matched", "Amount mismatch", "Duplicate reference",
                           "Missing from provider", "Missing from ledger"):
                self.assertContains(response, status)
        self.assertEqual(Run.objects.count(), 1)

    def test_two_real_uploads_use_the_same_pipeline(self):
        response = self.client.post("/", {
            source: SimpleUploadedFile(f"{source}.csv", (SAMPLES / f"{source}.csv").read_bytes())
            for source in ("ledger", "provider")
        })
        self.assertContains(response, "Reconciliation results")
        self.assertEqual(Run.objects.count(), 1)

    def test_invalid_rows_leave_no_run(self):
        response = self.client.post("/", {
            "ledger": SimpleUploadedFile(
                "ledger.csv", b"reference,date,amount,currency\nTX-1,2026-01-01,NaN,BDT\n"
            ),
            "provider": SimpleUploadedFile("provider.csv", (SAMPLES / "provider.csv").read_bytes()),
        })
        self.assertContains(response, "Row 2")
        self.assertEqual(Run.objects.count(), 0)


class ExceptionReviewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.reviewer = users.objects.create_user("reviewer", password="only-for-test")
        cls.viewer = users.objects.create_user("viewer")
        cls.reviewer.user_permissions.add(Permission.objects.get(
            content_type__app_label="reconciliation", codename="add_reviewdecision"
        ))

    def setUp(self):
        self.client.post("/", {"action": "sample"})
        self.run = Run.objects.get()
        index = next(index for index, item in enumerate(self.run.findings)
                     if item["reference"] == "TX-101")
        self.url = f"/runs/{self.run.pk}/exceptions/{index}/"

    def test_login_returns_user_to_the_requested_exception(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"/accounts/login/?next={self.url}")
        response = self.client.post("/accounts/login/", {
            "username": "reviewer", "password": "only-for-test", "next": self.url,
        }, follow=True)
        self.assertContains(response, "TX-101")
        self.assertContains(response, "95.00 (row 3)")
        self.assertContains(response, "90.00 (row 3)")

    def test_viewer_has_read_access_but_cannot_post_a_decision(self):
        self.client.force_login(self.viewer)
        self.assertNotContains(self.client.get(self.url), "Mark resolved")
        response = self.client.post(self.url, {"note": "Attempt to resolve"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(ReviewDecision.objects.exists())

    def test_resolution_survives_reload_and_preserves_source_data(self):
        self.client.force_login(self.reviewer)
        response = self.client.post(self.url, {"note": "Confirmed the provider fee."}, follow=True)
        self.assertContains(response, "Resolved by reviewer")
        self.assertContains(response, "Confirmed the provider fee.")
        self.assertContains(response, "95.00 (row 3)")
        self.assertContains(response, "90.00 (row 3)")
        self.assertIsNotNone(ReviewDecision.objects.get().created_at)
        self.assertContains(self.client.get(self.url), "Confirmed the provider fee.")
        self.assertContains(self.client.get(f"/runs/{self.run.pk}/"), "Resolved")

    def test_repeat_post_cannot_overwrite_history(self):
        self.client.force_login(self.reviewer)
        self.client.post(self.url, {"note": "Original decision"})
        self.client.post(self.url, {"note": "Replacement decision"})
        self.assertEqual(ReviewDecision.objects.get().note, "Original decision")

    def test_blank_and_oversized_notes_do_not_resolve(self):
        self.client.force_login(self.reviewer)
        for note in ("   ", "x" * 1001):
            response = self.client.post(self.url, {"note": note})
            self.assertEqual(response.status_code, 200)
            self.assertFalse(ReviewDecision.objects.exists())

    def test_matched_rows_and_unknown_indices_cannot_be_reviewed(self):
        self.client.force_login(self.reviewer)
        for index in (0, 5000):
            response = self.client.post(f"/runs/{self.run.pk}/exceptions/{index}/", {"note": "No"})
            self.assertEqual(response.status_code, 404)
        self.assertFalse(ReviewDecision.objects.exists())


class DashboardToolsTest(TestCase):
    def test_example_downloads_are_the_original_csvs(self):
        for source in ("ledger", "provider"):
            response = self.client.get(f"/samples/{source}/")
            self.assertEqual(response.status_code, 200)
            self.assertIn(f"sample-{source}.csv", response["Content-Disposition"])
            self.assertEqual(b"".join(response.streaming_content),
                             (SAMPLES / f"{source}.csv").read_bytes())
        self.assertEqual(self.client.get("/samples/unknown/").status_code, 404)

    def test_repeated_file_pair_skips_matching(self):
        self.client.post("/", {"action": "sample"})
        with patch("reconciliation.views.reconcile") as matcher:
            response = self.client.post("/", {"action": "sample"})
        self.assertContains(response, "Open exceptions")
        matcher.assert_not_called()
        self.assertEqual(Run.objects.count(), 1)

    def test_export_requires_login_and_reflects_review_state(self):
        self.client.post("/", {"action": "sample"})
        run = Run.objects.get()
        export_url = f"/runs/{run.pk}/exceptions.csv"
        self.assertRedirects(self.client.get(export_url), f"/accounts/login/?next={export_url}")
        user = get_user_model().objects.create_user("csv-viewer")
        self.client.force_login(user)
        index = next(index for index, item in enumerate(run.findings)
                     if item["reference"] == "TX-101")
        ReviewDecision.objects.create(run=run, finding_index=index,
                                      reviewer_name="reviewer", note="Confirmed")
        response = self.client.get(export_url)
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
        self.assertEqual(len(rows), 4)
        states = {row["Reference"]: row["Review status"] for row in rows}
        self.assertEqual(states["TX-101"], "Resolved")
        self.assertEqual(states["TX-102"], "Open")
        self.assertNotIn("TX-100", states)
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertContains(self.client.get(f"/runs/{run.pk}/"), "data-review-state=\"resolved\"")

    def test_export_neutralises_formula_like_references(self):
        user = get_user_model().objects.create_user("csv-viewer")
        self.client.force_login(user)
        run = Run.objects.create(ledger_hash="a", provider_hash="b", findings=[{
            "reference": "=1+1", "currency": "BDT", "ledger": [],
            "provider": ["20.00 (row 2)"], "status": "Missing from ledger",
        }])
        response = self.client.get(f"/runs/{run.pk}/exceptions.csv")
        row, = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
        self.assertEqual(row["Reference"], "'=1+1")


class ExtendedDashboardTest(TestCase):
    def test_corrected_sample_classifies_changes_and_keeps_both_runs(self):
        response = self.client.post("/", {"action": "corrected-sample"})
        self.assertEqual(Run.objects.count(), 2)
        changes = {row["reference"]: row["change"] for row in response.context["changes"]}
        self.assertEqual(changes["TX-101"], "Now matched")
        self.assertEqual(changes["TX-103"], "Still flagged")
        self.assertEqual(changes["CHECK-102-A"], "New exception")
        self.assertContains(response, "2 possible matches")
        before = response.context["baseline"]
        self.assertTrue(any(entry["reference"] == "TX-101" and
                            entry["status"] == "Amount mismatch" for entry in before.findings))

    def test_currency_totals_are_separate_and_include_duplicate_rows(self):
        response = self.client.post("/", {
            "ledger": SimpleUploadedFile("ledger.csv",
                b"reference,date,amount,currency\nA,2026-01-01,0.10,USD\n"
                b"A,2026-01-02,0.20,USD\nB,2026-01-01,10,BDT\n"),
            "provider": SimpleUploadedFile("provider.csv",
                b"reference,date,amount,currency\nP,2026-01-01,0.30,USD\n"
                b"B,2026-01-01,7,BDT\n"),
        })
        totals = {item["currency"]: item for item in response.context["currency_totals"]}
        self.assertEqual(totals["USD"]["ledger"], "0.30")
        self.assertEqual(totals["USD"]["difference"], "0.00")
        self.assertEqual(totals["BDT"]["difference"], "3")
        self.assertNotContains(response, "possible match")

    def test_history_is_private_and_filters_runs_by_number_and_date(self):
        response = self.client.post("/", {"action": "corrected-sample"})
        baseline, current = response.context["baseline"], response.context["run"]
        self.assertRedirects(self.client.get("/runs/"), "/accounts/login/?next=/runs/")
        self.client.force_login(get_user_model().objects.create_user("history-viewer"))
        response = self.client.get("/runs/", {
            "run": baseline.pk, "date": baseline.created_at.date().isoformat(),
        })
        self.assertEqual(list(response.context["page"].object_list), [baseline])
        compare = self.client.get(f"/runs/{current.pk}/", {"baseline": baseline.pk})
        self.assertContains(compare, "Now matched")
        self.assertEqual(self.client.get(f"/runs/{current.pk}/?baseline=invalid").status_code, 404)

    def test_preview_reports_columns_and_every_bad_row_without_creating_run(self):
        ledger = b"reference,date,amount,currency\nA,2026-01-01,3,BDT\n"
        bad = b"reference,date,amount,currency\n" + b"B,bad,three,BDT\n" * 10
        response = self.client.post("/preview/", {
            "ledger": SimpleUploadedFile("ledger.csv", ledger),
            "provider": SimpleUploadedFile("provider.csv", bad),
        })
        results = response.json()
        self.assertEqual(results["ledger"]["columns"], ["reference", "date", "amount", "currency"])
        self.assertEqual(results["ledger"]["count"], 1)
        self.assertEqual(len(results["provider"]["errors"]), 10)
        self.assertIn("Row 11", results["provider"]["errors"][-1])
        self.assertFalse(Run.objects.exists())


class SuggestedMatchTest(TestCase):
    def setUp(self):
        response = self.client.post("/", {"action": "corrected-sample"})
        self.run = response.context["run"]
        self.index = {item["reference"]: index for index, item in enumerate(self.run.findings)}
        reviewer = get_user_model().objects.create_user("match-reviewer")
        reviewer.user_permissions.add(Permission.objects.get(
            content_type__app_label="reconciliation", codename="add_reviewdecision"
        ))
        self.client.force_login(reviewer)

    def url(self, reference):
        return f"/runs/{self.run.pk}/exceptions/{self.index[reference]}/"

    def test_candidate_confirmation_records_both_decisions_and_consumes_pair(self):
        chosen = self.index["CHECK-102-A"]
        response = self.client.post(self.url("TX-102"), {
            "candidate": chosen, "note": "Confirmed against the payment statement.",
        }, follow=True)
        self.assertContains(response, "Confirmed match with")
        self.assertContains(response, "CHECK-102-A")
        self.assertEqual(self.run.decisions.count(), 2)
        mirror = self.run.decisions.get(finding_index=chosen)
        self.assertEqual(mirror.matched_finding_index, self.index["TX-102"])
        self.assertContains(self.client.get(self.url("CHECK-102-A")), "TX-102")
        rejected = self.client.post(self.url("CHECK-102-B"), {
            "candidate": self.index["TX-102"], "note": "Already resolved",
        })
        self.assertContains(rejected, "Select a valid choice")
        self.assertEqual(self.run.decisions.count(), 2)

    def test_forged_candidate_and_unauthorised_post_are_rejected(self):
        response = self.client.post(self.url("TX-102"), {
            "candidate": self.index["TX-100"], "note": "Invalid candidate",
        })
        self.assertContains(response, "Select a valid choice")
        self.client.force_login(get_user_model().objects.create_user("match-viewer"))
        response = self.client.post(self.url("TX-102"), {
            "candidate": self.index["CHECK-102-A"], "note": "Unauthorised decision",
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.run.decisions.exists())


class ComparisonDownloadTest(TestCase):
    def test_comparison_download_requires_login_and_contains_corrected_changes(self):
        result = self.client.post("/", {"action": "corrected-sample"})
        current = result.context["run"]
        baseline = result.context["baseline"]
        url = f"/runs/{current.pk}/compare/{baseline.pk}.csv"
        self.assertRedirects(self.client.get(url), f"/accounts/login/?next={url}")
        viewer = get_user_model().objects.create_user("compare-viewer")
        self.client.force_login(viewer)
        response = self.client.get(url)
        self.assertIn(f"{baseline.pk}-to-{current.pk}.csv", response["Content-Disposition"])
        rows = {row["Reference"]: row for row in csv.DictReader(io.StringIO(
            response.content.decode("utf-8-sig")
        ))}
        self.assertEqual(rows["TX-101"]["Change"], "Now matched")
        self.assertEqual(rows["CHECK-102-B"]["Change"], "New exception")
        html = self.client.get(f"/runs/{current.pk}/?baseline={baseline.pk}")
        self.assertContains(html, url)

    def test_mismatch_exposes_exact_amount_difference_for_sorting(self):
        response = self.client.post("/", {"action": "sample"})
        item = next(value for value in response.context["findings"] if value["reference"] == "TX-101")
        self.assertEqual(item["variance"], "5.00")
        self.assertEqual(item["variance_order"], "50000")
        self.assertContains(response, "Ledger minus provider: 5.00 BDT.")
