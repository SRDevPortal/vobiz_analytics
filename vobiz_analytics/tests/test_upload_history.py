"""Regression tests for the S3 upload history in Analytics Settings."""

from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import patch

from vobiz_analytics import snapshot


PREFIX = "test/"
STAMP = "2026-12-30_17-25-13-747371.json.gz"
MANIFEST = PREFIX + "analytics_snapshot_" + STAMP
BUNDLE = PREFIX + "reports/analytics_reports_" + STAMP


def item(key, size=50, day=30):
    return dict(Key=key, Size=size, LastModified=datetime(2026, 12, day, 12, tzinfo=timezone.utc))


class UploadHistory(TestCase):
    def test_match_exact_stamp_not_previous_or_trailing_files(self):
        caches = [item(PREFIX + "reports/" + str(i) * 64 + ".json.gz", day=22) for i in range(9)]
        later = item(PREFIX + "reports/" + "f" * 64 + "_" + STAMP, day=31)
        rows = snapshot._s3_history(
            [], PREFIX, [item(MANIFEST, 199)], [*caches, item(BUNDLE, 7815), later]
        )
        self.assertEqual(len(rows), 11)
        first = next(row for row in rows if row["kind"] == "snapshot")
        self.assertEqual(first["objects"], [MANIFEST, BUNDLE])
        self.assertEqual((first["size_bytes"], first["file_count"]), (8014, 2))
        self.assertEqual(sum(row["kind"] == "legacy" for row in rows), 9)
        self.assertEqual(sum(row["kind"] == "report" for row in rows), 1)

    def test_older_different_stamps_use_batch_not_proximity(self):
        older = BUNDLE.replace("747371", "123456")
        extra = BUNDLE.replace("747371", "747370")
        events = [dict(status="Success", object=obj, batch_id="same-run") for obj in (MANIFEST, older)]
        events.append(dict(status="Success", object=extra))
        rows = snapshot._s3_history(events, PREFIX, [item(MANIFEST)], [item(extra), item(older)])
        self.assertEqual(rows[0]["objects"], [MANIFEST, older])
        self.assertEqual(rows[1]["kind"], "report")
        self.assertEqual(rows[1]["objects"], [extra])

    def test_incomplete_retry_and_orphan_reports_are_independent(self):
        different = BUNDLE.replace("747371", "747372")
        failure = dict(object=BUNDLE, status="Failed", timestamp="2026-12-30 12:01:00")
        rows = snapshot._s3_history([failure], PREFIX, [item(MANIFEST)], [item(different)])
        self.assertEqual(
            {r["object"]: r["status"] for r in rows},
            {MANIFEST: "Success", different: "Incomplete", BUNDLE: "Failed"},
        )
        self.assertEqual(next(x["file_count"] for x in rows if x["object"] == MANIFEST), 1)

    def test_listing_does_not_download_reports_and_keeps_separate_limits(self):
        caches = [item(PREFIX + "reports/" + "e" * 64 + ".json.gz", day=31)]
        with (
            patch.object(snapshot, "frappe") as frappe,
            patch.object(snapshot, "_s3_prefix", return_value="test"),
            patch.object(snapshot, "_s3_enabled", return_value=True),
            patch.object(snapshot, "_read_local_upload_log", return_value=[]),
            patch.object(snapshot, "_read_s3_upload_log", return_value=[]),
            patch.object(
                snapshot, "_list_s3_objects", side_effect=[[item(MANIFEST)], [*caches, item(BUNDLE)]]
            ) as listing,
            patch.object(snapshot, "_read_s3_bytes") as downloaded,
        ):
            frappe.get_roles.return_value = ["System Manager"]
            result = snapshot.get_upload_history.__wrapped__(limit=1)
            self.assertEqual(listing.call_count, 2)
            downloaded.assert_not_called()
            self.assertEqual(result["entries"][0]["file_count"], 2)
            self.assertEqual(result["caches"][0]["object"], caches[0]["Key"])

    def test_restricted_account_rejected_before_listing(self):
        with (
            patch.object(snapshot, "frappe") as frappe,
            patch.object(snapshot, "_list_s3_objects") as listing,
        ):
            frappe.get_roles.return_value = ["Agent"]
            frappe.throw.side_effect = PermissionError
            with self.assertRaises(PermissionError):
                snapshot.get_upload_history.__wrapped__()
            listing.assert_not_called()
