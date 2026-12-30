"""Check the gates on the private local report without loading business records."""

from types import SimpleNamespace
from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

from vobiz_analytics import eternity, snapshot


class TestSnapshot(TestCase):
    def test_activity_coverage_counts_calls_separately_from_contacts(self):
        try:
            import duckdb
        except ImportError:
            self.skipTest("Private snapshot reader requires DuckDB")
        report = eternity.Snapshot.__new__(eternity.Snapshot)
        report.db = duckdb.connect(":memory:")
        self.addCleanup(report.db.close)
        report.offset = 0
        report.out = SimpleNamespace(call_details=False)
        report.groups = SimpleNamespace()
        report.stats = {}
        report.db.execute("""
            create table a as select 'agent' as "user", 'team' as team, 'Offline' as availability_status;
            create table c as select 'agent' as "user", 'connected' as outcome,
                timestamp '2026-11-01 09:00:00' as creation, 30 as seconds, *
                from (values ('1','CRM Lead','same'), ('2','CRM Lead','same'), ('3','Patient','same'))
                as calls(name, reference_doctype, reference_name)
        """)
        report.activity()
        self.assertEqual(report.stats["lead_calls"], 2)
        self.assertEqual(report.stats["patient_calls"], 1)
        self.assertEqual(report.stats["contacts"], 2)
        self.assertEqual(report.stats["connected"], 3)
        counts = report.groups.call_agents[0]["counts"]
        self.assertEqual(counts["lead_calls"], 2)
        self.assertEqual(counts["patient_calls"], 1)
        self.assertEqual(counts["talk"], 90)
        self.assertEqual(counts["last_call"], datetime(2026, 11, 1, 9))

    def test_snapshot_archive_name_contains_timestamp(self):
        name = snapshot._snapshot_object_name(datetime(2026, 12, 22, 16, 34, 58, 491528))
        self.assertEqual(name, "analytics_snapshot_2026-12-22_16-34-58-491528.json.gz")

    def available(
        self,
        user="Administrator",
        site="site1.local",
        host="localhost:8000",
        addr="127.0.0.1",
        headers=None,
        installed=True,
        method="POST",
        environ=None,
    ):
        request = SimpleNamespace(
            host=host, remote_addr=addr, headers=headers or {}, method=method, environ=environ or {}
        )
        with patch.object(eternity, "frappe") as frappe, patch.object(eternity, "_path") as path:
            frappe.local = SimpleNamespace(request=request, site=site)
            frappe.session.user = user
            path.return_value.is_file.return_value = installed
            return eternity.available()

    def test_local_administrator(self):
        self.assertTrue(self.available())
        self.assertTrue(self.available(host="127.0.0.1:8000"))
        self.assertFalse(self.available(installed=False))
        self.assertFalse(self.available(site="other.local"))
        for user in ("Guest", "System Manager", "agent"):
            self.assertFalse(self.available(user=user))

    def test_proxy_and_network_denied(self):
        self.assertFalse(self.available(host="public.example"))
        self.assertFalse(self.available(addr="192.0.2.1"))
        for key in ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host"):
            self.assertFalse(self.available(headers={key: "localhost"}))

    def test_https_origin_must_match_config_and_private_opt_in(self):
        with patch.object(eternity, "frappe") as frappe, patch.object(eternity, "_path") as path:
            frappe.conf = {"host_name": "https://demo.example"}
            pin = path.return_value.with_name.return_value.read_text
            pin.return_value = "https://another.example"
            self.assertIsNone(eternity._approved_origin())
            pin.return_value = "https://demo.example"
            self.assertEqual(eternity._approved_origin(), "https://demo.example")
            pin.side_effect = FileNotFoundError
            self.assertIsNone(eternity._approved_origin())

    def test_tunnel_requires_admin_and_same_origin_post(self):
        host = "demo.example"
        origin = "https://" + host
        headers = {
            "Origin": origin,
            "X-Forwarded-Host": host,
            "X-Forwarded-Proto": "https",
            "X-Forwarded-For": "192.0.2.1",
            "Sec-Fetch-Site": "same-origin",
        }
        with patch.object(eternity, "_approved_origin", return_value=origin):
            self.assertTrue(self.available(host=host, headers=headers))
            self.assertTrue(
                self.available(
                    host=host,
                    headers=headers,
                    addr="192.0.2.1",
                    environ={"werkzeug.proxy_fix.orig": {"REMOTE_ADDR": "127.0.0.1"}},
                )
            )
            for args in (
                {"user": "Guest"},
                {"user": "System Manager"},
                {"method": "GET"},
                {"addr": "192.0.2.1"},
                {"site": "other.local"},
            ):
                self.assertFalse(self.available(host=host, headers=headers, **args))
            for key in headers:
                self.assertFalse(
                    self.available(
                        host=host, headers={**headers, key: "" if key == "X-Forwarded-For" else "other"}
                    )
                )
            self.assertFalse(self.available(host="other.example", headers=headers))
        with patch.object(eternity, "_approved_origin", return_value=None):
            self.assertFalse(self.available(host=host, headers=headers))

    def test_export_and_unauthorized_role_switch_rejected(self):
        with (
            patch.object(eternity, "available", return_value=False),
            patch.object(eternity.api, "deny", side_effect=PermissionError),
        ):
            for filters, export in [({}, 1), ({"role": "Agent"}, 0)]:
                with self.assertRaises(PermissionError):
                    eternity.report("sales", filters, 0, export)

    def test_direct_report_checks_access(self):
        with (
            patch.object(eternity, "available", return_value=False),
            patch.object(eternity.api, "deny", side_effect=PermissionError),
        ):
            with self.assertRaises(PermissionError):
                eternity.report("overview", {}, 0, 0)
            with self.assertRaises(PermissionError):
                eternity.options()

    def test_auto_source_uses_live_data_even_with_saved_copy(self):
        with (
            patch.object(eternity.api, "check_session"),
            patch.object(eternity, "available", return_value=True),
            patch.object(eternity, "options", return_value={"demo": True}) as saved,
            patch.object(eternity.api, "scope", side_effect=LookupError("live scope")),
        ):
            for dataset in (None, "live", "auto"):
                with self.assertRaisesRegex(LookupError, "live scope"):
                    eternity.api.options.__wrapped__(dataset=dataset)
            saved.assert_not_called()
            self.assertEqual(eternity.api.options.__wrapped__(dataset="eternity"), {"demo": True})


class TestOverviewCache(TestCase):
    start = "2026-11-01"
    last = "2026-12-24"
    today = "2026-12-28"

    def setUp(self):
        self.filters = dict(company="Clinic", from_date=self.start, to_date=self.today,
                            comparison="none", target_period="Daily", motion="All", team="", agent="")
        self.bundle = {}
        for name, value in (("_latest_report_bundle", self.bundle),
                            ("_read_local_upload_log", []), ("_read_s3_upload_log", [])):
            mock = patch.object(snapshot, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def add(self, encounters, day=None, stamp="13:57", **filters):
        saved = dict(company="Clinic", from_date=self.start, to_date=day or self.last)
        saved.update(filters)
        meta = dict(user="Administrator", view="overview", offset=0, scope_users=None, filters=saved)
        result = dict(stats=dict(encounters=encounters), timestamp=self.last + " " + stamp)
        self.bundle[len(self.bundle)] = dict(meta=meta, result=result)
        return meta

    def read(self, scope=None, allow_earlier=True, **filters):
        return snapshot.read_matching_report(
            "Administrator", "overview", dict(self.filters, **filters), scope,
            allow_earlier=allow_earlier,
        )

    def test_rollover_does_not_select_another_role_or_older_snapshot(self):
        self.add(0, role="Team Manager")
        self.add(80000, day="2026-12-22")
        self.add(90000, stamp="13:56")
        self.add(21737, stamp="13:57")
        data = self.read()
        self.assertEqual(data["stats"]["encounters"], 21737)
        self.assertEqual(data["report_through"], self.last)
        self.assertEqual(self.read(role="Team Manager")["stats"]["encounters"], 0)
        self.assertNotIn("report_through", self.bundle[3]["result"])

    def test_exact_empty_result_is_valid(self):
        self.add(21737)
        self.add(0, self.today)
        self.assertEqual(self.read()["stats"]["encounters"], 0)
        self.assertNotIn("report_through", self.read())

    def test_fixed_dates_and_filters_are_never_relaxed(self):
        self.add(21737)
        self.assertIsNone(self.read(allow_earlier=False))
        self.assertIsNone(self.read(to_date="2026-12-23"))
        for field in ("role", "company", "team", "agent", "department", "motion", "comparison", "from_date"):
            with self.subTest(field=field):
                self.assertIsNone(self.read(**{field: "different"}))

    def test_user_scope_and_offset_must_match(self):
        meta = self.add(21737)
        self.assertIsNone(self.read(scope=set()))
        self.assertIsNone(self.read(scope={"agent1"}))
        meta["scope_users"] = ["agent1"]
        self.assertIsNone(self.read(scope={"agent2"}))
        self.assertIsNotNone(self.read(scope={"agent1"}))
        meta["offset"] = 10
        self.assertIsNone(self.read(scope={"agent1"}))
        meta.update(offset=0, user="other")
        self.assertIsNone(self.read(scope={"agent1"}))

    def test_dashboard_defaults_roll_to_first_of_current_month(self):
        envelopes = {}
        with (
            patch.object(snapshot, "frappe") as site,
            patch.object(eternity.api, "companies", return_value=[SimpleNamespace(name="Clinic")]),
        ):
            site.defaults.get_user_default.return_value = "Clinic"
            snapshot._ensure_defaults(envelopes, self.start, self.today)
        self.assertEqual(len(envelopes), 8)
        for envelope in envelopes.values():
            meta = envelope["meta"]
            self.assertEqual(meta["period"], "Month to date")
            self.assertEqual(meta["filters"]["from_date"], "2026-12-01")
            self.assertEqual(meta["filters"]["to_date"], self.today)
            moved = snapshot._overview_for_refresh(meta, self.start, "2027-01-03", self.today)
            moved = snapshot._sales_for_refresh(moved, "2027-01-03", self.today)
            moved = snapshot._rolling_period(moved, self.start, "2027-01-03")
            self.assertEqual(moved["filters"]["from_date"], "2027-01-01")
            self.assertEqual(moved["filters"]["to_date"], "2027-01-03")

    def test_month_to_date_cache_never_uses_a_longer_range(self):
        self.add(21737)
        self.assertIsNone(self.read(from_date="2026-12-01"))
        self.add(3400, from_date="2026-12-01")
        earlier = self.read(from_date="2026-12-01")
        self.assertEqual(earlier["stats"]["encounters"], 3400)
        self.assertEqual(earlier["report_through"], self.last)

    def test_only_rolling_overview_moves_on_fetch(self):
        def refreshed(meta):
            return snapshot._overview_for_refresh(meta, self.start, self.today, self.last)

        meta = self.add(21737)
        moved = refreshed(meta)
        self.assertEqual(moved["filters"]["to_date"], self.today)
        self.assertEqual(meta["filters"]["to_date"], self.last)
        self.assertEqual(moved["period"], "Available")
        for fixed in (dict(meta, period="Custom"), dict(meta, view="sales"),
                      self.add(0, team="A"), self.add(1, day="2026-12-22")):
            self.assertEqual(refreshed(fixed), fixed)
        team = dict(self.add(12, team="B"), period="Available")
        self.assertEqual(refreshed(team)["filters"]["to_date"], self.today)
        self.assertEqual(refreshed(team)["filters"]["team"], "B")

    def test_cache_only_overview_never_falls_back_to_another_role_or_live_data(self):
        self.add(0, role="Team Manager")
        api = eternity.api
        with (
            patch.object(api, "check_session"),
            patch.object(api, "scope", return_value=SimpleNamespace(users=None)),
            patch.object(api.roles, "actual_roles", return_value=["Administrator"]),
            patch.object(api, "frappe") as site,
            patch.object(snapshot, "report_key", return_value="key"),
            patch.object(snapshot, "read_report", return_value=None),
            patch.object(snapshot, "read_latest_report") as fuzzy,
            patch.object(api, "Report") as live,
        ):
            site.session.user = "Administrator"
            read = api.report.__wrapped__
            self.assertIsNone(read("overview", self.filters, cached=1, period="Available"))
            self.add(21737)
            self.assertIsNone(read("overview", self.filters, cached=1, period="Custom"))
            for view in ("activity", "shipping", "leads", "patients", "encounters", "targets"):
                self.assertIsNone(read(view, self.filters, cached=1, period="Custom"))
            result = read("overview", self.filters, cached=1, period="Available")
            self.assertEqual(result["stats"]["encounters"], 21737)
            fuzzy.assert_not_called()
            live.assert_not_called()


class TestSalesTeamCache(TestCase):
    def setUp(self):
        self.filters = dict(company="Clinic", from_date="2026-12-01", to_date="2026-12-28",
                            motion="All", target_period="Daily", comparison="none", team="", agent="")
        self.bundle = {}
        self.log = []
        for name, value in (("_latest_report_bundle", self.bundle), ("_read_local_upload_log", self.log),
                            ("_read_s3_upload_log", [])):
            mock = patch.object(snapshot, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def sales(self, count, **filters):
        return {
            "meta": dict(user="Administrator", scope_users=None, offset=0, view="sales", filters=filters),
            "result": {"stats": {"mapped": count}, "timestamp": "2026-12-24 16:06:34"},
        }

    def test_all_teams_prefers_matching_dated_report_over_team_specific_bundle(self):
        self.bundle["team"] = self.sales(31, **dict(self.filters, team="Team A"))
        self.bundle["fresh"] = self.sales(20, **dict(self.filters, motion="Fresh"))
        self.bundle["old"] = self.sales(200, **dict(self.filters, to_date="2026-12-20"))
        self.log.append(dict(status="Success", report_key="all", object="report.json.gz"))
        all_teams = self.sales(223, company="Clinic", from_date="2026-12-01", to_date="2026-12-24")
        with (
            patch.object(snapshot, "_s3_enabled", return_value=True),
            patch.object(snapshot, "_s3_client"),
            patch.object(snapshot, "_s3_settings", return_value={"bucket": "test"}),
            patch.object(snapshot, "_read_report_envelope", return_value=all_teams),
        ):
            result = snapshot.read_matching_report("Administrator", "sales", self.filters, allow_earlier=True)
        self.assertEqual(result["stats"]["mapped"], 223)
        self.assertEqual(result["report_through"], "2026-12-24")

    def test_no_sales_fallback_to_wrong_team_role_or_mode(self):
        api = eternity.api
        for field, value in (("team", "Team A"), ("agent", "agent"), ("department", "Other"),
                             ("role", "Team Manager"), ("target_period", "Monthly"), ("status", "Draft")):
            self.bundle[field] = self.sales(31, **dict(self.filters, **{field: value}))
        with (
            patch.object(api, "check_session"),
            patch.object(api, "scope", return_value=SimpleNamespace(users=None)),
            patch.object(api.roles, "actual_roles", return_value=["Administrator"]),
            patch.object(api, "frappe") as site,
            patch.object(snapshot, "report_key", return_value="key"),
            patch.object(snapshot, "read_report", return_value=None),
            patch.object(snapshot, "read_latest_report") as fuzzy,
            patch.object(api, "Report") as live,
        ):
            site.session.user = "Administrator"
            read = api.report.__wrapped__
            self.assertIsNone(read("sales", self.filters, cached=1, period="Month to date"))
            team = read("sales", dict(self.filters, team="Team A"), cached=1, period="Month to date")
            self.assertEqual(team["stats"]["mapped"], 31)
            self.bundle["all"] = self.sales(223, **dict(self.filters, to_date="2026-12-24"))
            self.assertIsNone(read("sales", self.filters, cached=1, period="Custom"))
            result = read("sales", self.filters, cached=1, period="Month to date")
            self.assertEqual(result["stats"]["mapped"], 223)
            fuzzy.assert_not_called()
            live.assert_not_called()

    def test_default_sales_refresh_moves_month_without_changing_custom_or_monthly_dates(self):
        meta = self.sales(223, **self.filters)["meta"]
        def refresh(entry):
            return snapshot._sales_for_refresh(entry, "2027-01-04", "2026-12-28")

        result = refresh(meta)
        self.assertEqual(result["filters"]["from_date"], "2027-01-01")
        self.assertEqual(result["filters"]["to_date"], "2027-01-04")
        for fixed in (dict(meta, period="Custom"), dict(meta, offset=10),
                      dict(meta, filters=dict(self.filters, target_period="Monthly")),
                      dict(meta, filters=dict(self.filters, team="Team A"))):
            self.assertEqual(refresh(fixed), fixed)
