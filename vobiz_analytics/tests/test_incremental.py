import gzip
import json
from datetime import date, datetime
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from vobiz_analytics import api, incremental as inc, snapshot


class TestIncremental(TestCase):
    def setUp(self):
        self.report = SimpleNamespace(
            f=frappe._dict(),
            users=None,
            view="activity",
            offset=0,
            selected_role="",
            company="Clinic",
            start=date(2026, 12, 1),
            end=date(2026, 12, 2),
            stop=date(2026, 12, 3),
            out=frappe._dict(stats=frappe._dict(), groups=frappe._dict()),
        )
        self.versions = {k: {} for k in inc.SOURCES}
        self.logs = self.versions[api.CALL]
        self.logs.update({"2026-12-01": "a", "2026-12-02": "b"})
        self.cache = inc.DailyCache(self.versions, "access")
        self.data = {}
        self.cache_mock = patch.object(
            frappe,
            "cache",
            SimpleNamespace(
                get_value=lambda k, **kw: self.data.get(k),
                set_value=lambda k, v, **kw: self.data.update({k: v}),
            ),
        )
        self.cache_mock.start()
        self.addCleanup(self.cache_mock.stop)

    def version(self, view="activity", access="user", today=date(2026, 12, 3)):
        return inc.signature(view, self.report, self.versions, access, today)

    def test_dependencies_include_previous_period_and_permissions(self):
        before = self.version()
        self.logs["2026-11-30"] = "x"
        self.assertEqual(before, self.version())
        self.assertNotEqual(before, self.version(access="role-changed"))
        self.report.f.comparison = "previous"
        compared = self.version()
        self.logs.pop("2026-11-30")
        self.assertNotEqual(compared, self.version())
        previous = self.version("encounters")
        self.logs.clear()
        self.assertEqual(previous, self.version("encounters"))
        self.assertNotEqual(before, self.version())

    def test_late_orders_and_maturity(self):
        today = date(2027, 1, 1)
        before = self.version("leads", today=today)
        self.versions["SR Order Item"]["2026-12-20"] = "changed"
        self.assertNotEqual(before, self.version("leads", today=today))
        self.assertNotEqual(
            self.version("leads", today=today), self.version("leads", today=date(2027, 1, 2))
        )

    def test_only_changed_days_and_removed_rows(self):
        def load(days):
            return [frappe._dict(slice_day=d, value=self.logs[d]) for d in days]

        source = Mock(side_effect=load)

        def collect():
            return [r.value for _, r in self.cache.collect(self.report, api.CALL, "activity", source)]

        self.assertEqual(collect(), ["a", "b"])
        self.assertEqual(collect(), ["a", "b"])
        source.assert_called_once()
        self.logs["2026-12-01"] = "updated"
        self.assertEqual(collect(), ["updated", "b"])
        source.assert_called_with(["2026-12-01"])
        del self.logs["2026-12-02"]
        self.assertEqual(collect(), ["updated"])
        self.assertEqual(source.call_count, 2)
        self.report.users = {"agent"}
        collect()
        self.assertEqual(source.call_count, 3)

    def test_shipping_reuses_days_until_item_or_tracking_changes(self):
        self.report.dispatch_ids = None
        self.report.view = "shipping"
        self.versions[api.PE] = dict(self.logs)
        resolve = Mock(side_effect=lambda clause: frappe._dict(rows=[clause]))

        def read():
            return self.cache.shipments(self.report, resolve, False, True, True)

        self.assertEqual(len(read()), 2)
        read()
        self.assertEqual(resolve.call_count, 2)
        self.versions["SR Order Item"]["2026-12-01"] = "changed"
        read()
        self.assertEqual(resolve.call_count, 3)
        resolve.assert_called_with("where e.encounter_date = '2026-12-01'")
        self.versions[api.SHIP]["*"] = "replacement"
        read()
        self.assertEqual(resolve.call_count, 5)

    def test_empty_cache_day_is_reused_and_new_dates_append(self):
        source = Mock(return_value=[])
        self.cache.collect(self.report, api.CALL, "activity", source)
        self.report.end = date(2026, 12, 3)
        self.logs["2026-12-03"] = "new"
        self.cache.collect(self.report, api.CALL, "activity", source)
        source.assert_called_with(["2026-12-03"])
        self.assertEqual(inc.ranges(self.logs), "(creation >= '2026-12-01' and creation < '2026-12-04')")

    def test_cold_activity_retry_keeps_complete_batches(self):
        self.report.end = date(2026, 12, 8)
        self.logs.update({f"2026-12-0{n}": str(n) for n in range(3, 9)})
        load = Mock(side_effect=[[], RuntimeError("interrupted"), []])
        with self.assertRaises(RuntimeError):
            self.cache.collect(self.report, api.CALL, "activity", load)
        self.cache.collect(self.report, api.CALL, "activity", load)
        load.assert_called_with(["2026-12-08"])

    def test_distinct_contacts_across_days(self):
        rows = [
            (
                d,
                frappe._dict(
                    user="a",
                    attempts=1,
                    contact_count=1,
                    contacts="f" * 32,
                    last_call=d,
                    connected=1,
                    talk=60,
                    lead_calls=1,
                    patient_calls=0,
                    busy=0,
                    failed=0,
                    no_answer=0,
                    cancelled=0,
                    other=0,
                ),
            )
            for d in self.logs
        ]
        self.report.users = {"a"}
        with patch.object(self.cache, "collect", return_value=rows):
            agent = self.cache.activity(self.report, "", "", "", "")[0]
        self.assertEqual(agent.contacts, 1)
        self.assertEqual(agent.last_call, "2026-12-02")
        self.assertEqual(self.report.out.stats.contacts, 1)
        self.assertEqual(self.report.out.stats.calls, 2)
        self.assertEqual(self.report.out.stats.talk, 120)

    def test_rolling_dates_and_explicit_filters(self):
        meta = dict(view="activity", period="Available", filters={"team": "red", "to_date": "2026-12-01"})
        moved = snapshot._rolling_period(meta, "2026-11-01", "2026-12-28")
        self.assertEqual(moved["filters"]["team"], "red")
        self.assertEqual(moved["filters"]["to_date"], "2026-12-28")
        for fixed in [dict(meta, period="Custom"), dict(meta, offset=10), dict(meta, view="targets")]:
            self.assertEqual(snapshot._rolling_period(fixed, "2026-11-01", "2026-12-28"), fixed)

    def test_lock_contention_and_failed_job_release(self):
        db = Mock()
        db.sql.side_effect = [[(0,)], [(1,)], [(1,)]]
        with (
            patch.object(frappe, "local", SimpleNamespace(site="test")),
            patch.object(frappe, "db", db),
            patch.object(snapshot, "_build_locked", side_effect=RuntimeError("failed")) as build,
        ):
            self.assertEqual(snapshot.build(True), {"status": "running"})
            build.assert_not_called()
            with self.assertRaises(RuntimeError):
                snapshot.build(True)
            self.assertIn("release_lock", db.sql.call_args.args[0])
            self.assertEqual(db.sql.call_args_list[1].args[1], db.sql.call_args.args[1])

    def test_partial_upload_preserves_previous_committed_pair(self):
        names = [snapshot._report_bundle_name(datetime(2026, 12, i)) for i in (5, 4)]
        objects = {name: dict(version=2, reports={"key": name}) for name in names}
        objects[snapshot._snapshot_object_name(datetime(2026, 12, 4))] = dict(
            status="ready", reports_object=names[1]
        )

        def read(name):
            if name not in objects:
                raise FileNotFoundError()
            return gzip.compress(json.dumps(objects[name]).encode())

        with (
            patch.object(snapshot, "_s3_enabled", return_value=True),
            patch.object(snapshot, "_list_s3_objects", return_value=[dict(Key=name) for name in names]),
            patch.object(snapshot, "_read_s3_bytes", side_effect=read),
        ):
            self.assertEqual(snapshot._published_bundle(strict=True)["reports"]["key"], names[1])

    def test_reuse_and_revocation(self):
        self.report.permissions = SimpleNamespace(users=None)
        self.report.render = Mock(return_value={"stats": {"calls": 42}})
        before = {"old": {"meta": dict(user="admin", view="activity", filters={})}}

        def merge(envelopes):
            return snapshot._merge_reports(
                envelopes, "2026-12-01", "2026-12-02", None, datetime(2026, 12, 3), "test"
            )

        with (
            patch.object(frappe, "session", SimpleNamespace(user="admin")),
            patch.object(frappe, "set_user"),
            patch.object(frappe, "db", Mock()),
            patch.object(inc, "access_version", return_value="ok"),
            patch.object(inc, "source_versions", return_value=self.versions),
            patch.object(api, "check_session"),
            patch.object(api, "scope"),
            patch.object(api, "Report", return_value=self.report) as make,
            patch.object(snapshot, "_write_report_bundle", return_value="test.gz") as write,
        ):
            self.assertEqual(merge(before)["reports_refreshed"], 1)
            saved = write.call_args.args[0]
            self.assertEqual(merge(saved)["reports_reused"], 1)
            self.report.render.assert_called_once()
            self.logs["2026-12-01"] = "changed"
            self.assertEqual(merge(saved)["reports_refreshed"], 1)
            make.side_effect = frappe.PermissionError()
            with self.assertRaises(RuntimeError):
                merge(saved)
            self.assertEqual(write.call_count, 3)
