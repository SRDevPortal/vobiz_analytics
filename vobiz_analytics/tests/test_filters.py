"""Sales type and queue checks independent of a site's particular records."""

from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

from frappe import _dict
from vobiz_analytics import api


class TestFilters(TestCase):
    def report(self, **filters):
        with (
            patch.object(api, "scope", return_value=Mock(narrow=Mock(return_value=None))),
            patch.object(api, "dates", return_value=(date(2026, 1, 1), date(2026, 1, 31))),
            patch.object(api, "now_datetime", return_value="2026-01-31"),
        ):
            return api.Report(dict(company="Clinic", **filters), 0, 0)

    def conditions(self, report):
        report.view = "sales"
        report.overview = False
        with (
            patch.object(api, "require_fields"),
            patch.object(api, "compiled", return_value="SELECT name") as compile_query,
        ):
            report.base(api.PE, "name")
        return compile_query.call_args.args[2]

    def test_motion_is_an_exact_encounter_sales_type(self):
        for motion in ["Fresh", "Repeat"]:
            with self.subTest(motion=motion):
                criteria = self.conditions(self.report(motion=motion, sales_type="Whatsapp"))
                self.assertIn(["sr_sales_type", "=", motion], criteria)
                self.assertIn(["sr_encounter_type", "in", ["Order", "Appointment"]], criteria)

    def test_all_includes_empty_and_other_types(self):
        criteria = self.conditions(self.report(motion="All"))
        self.assertNotIn("sr_sales_type", [col for col, *_ in criteria])
        self.assertIn(
            ["sr_sales_type", "=", "Whatsapp"],
            self.conditions(self.report(motion="All", sales_type="Whatsapp")),
        )

    def test_encounters_include_unclassified_followups_inside_agent_scope(self):
        report = self.report(motion="Fresh")
        report.view = "encounters"
        report.overview = False
        report.users = {"permitted"}
        with (
            patch.object(api, "require_fields"),
            patch.object(api, "compiled", return_value="select * from scoped") as query,
            patch.object(api.frappe, "db", Mock(escape=Mock(return_value="'Fresh'"))),
        ):
            sql = report.base(api.PE, "name")
        fields, criteria = query.call_args.args[1:]
        self.assertIn("sr_sales_type", fields.split())
        self.assertIn(["created_by_agent", "in", ["permitted"]], criteria)
        self.assertIn(["sr_encounter_type", "in", ["Order", "Appointment", "Followup"]], criteria)
        self.assertNotIn("sr_sales_type", [c for c, *_ in criteria])
        self.assertIn(
            "from (select * from scoped) e where (e.sr_encounter_type='Followup' or e.sr_sales_type='Fresh')",
            sql,
        )

    def test_sales_reject_followup_filter(self):
        with patch.object(api.frappe, "throw", side_effect=ValueError), self.assertRaises(ValueError):
            self.conditions(self.report(kind="Followup"))

    def test_followups_count_even_with_stray_order_amounts(self):
        def row(kind, state, agent, qty, value):
            return _dict(
                sr_encounter_type=kind,
                state=state,
                created_by_agent=agent,
                qty=qty,
                amount=value,
                paid=value,
                allocated=value,
                requested=value,
                conflicts=0,
                priced=int(bool(value)),
                encounter_date="2026-01-05",
            )

        rows = [
            row("Order", "Completed", "a", 1, 100),
            row("Appointment", "Completed", "a", 1, 25),
            row("Appointment", "Completed", "b", 1, 0),
            row("Followup", "Draft", "b", 3, 500),
            row("Followup", "Completed", "a", 1, 0),
        ]
        report = self.report(motion="All")
        report.view = "overview"
        report.overview = True
        with patch.object(report, "encounter_query"), patch.object(api, "run", return_value=rows):
            report.totals()
        t = report.out.stats
        self.assertEqual(
            (t.encounters, t.completed, t.draft, t.sales_completed, t.sales_drafts), (7, 4, 3, 3, 0)
        )
        self.assertEqual(
            (t.sales, t.paid, t.requested, t.allocated, t.draft_value, t.unpriced),
            (125, 125, 125, 125, 0, 0),
        )
        self.assertEqual(report.out.groups.by_type["Followup"], {"Draft": 3, "Completed": 1})
        api.encounter_summary(report.out, rows, by_agent=True)
        self.assertEqual(report.out.groups.by_agent[0]["user"], "b")
        self.assertEqual(report.out.groups.by_agent[0]["counts"], {"Followup": 3, "Appointment": 1})

    def test_motion_does_not_change_activity_queue(self):
        for motion in ["Fresh", "Repeat", "All"]:
            for queue, expected in [
                ("Discontinued", ["CRM Lead"]),
                ("Patient", ["Patient"]),
                ("", ["CRM Lead", "Patient"]),
            ]:
                report = self.report(motion=motion, queue=queue)
                with patch.object(report, "base") as base:
                    report.call_source(details=True)
                self.assertIn(["reference_doctype", "in", expected], base.call_args.args[2])

    def test_fresh_conversion_uses_sale_types_and_department_mapping(self):
        report = self.report(motion="Fresh", department="Clinic")
        report.view = "overview"
        report.overview = True
        report.users = {"permitted", "other"}
        report.permissions.filters.return_value = [
            _dict(user="permitted", sr_medical_department="Clinic"),
            _dict(user="other", sr_medical_department="Other"),
        ]
        with (
            patch.object(api, "require_fields"),
            patch.object(api, "compiled", return_value="select name") as query,
            patch.object(api.frappe, "db", Mock(escape=Mock(return_value="'Clinic'"))),
        ):
            report.base(api.LEAD, "name creation")
            self.assertIn(["lead_owner", "in", ["permitted"]], query.call_args.args[2])
            report.base(api.PE, "name", sales_only=True)
            criteria = query.call_args.args[2]
            self.assertIn(["created_by_agent", "in", ["permitted"]], criteria)
            self.assertIn(["sr_encounter_type", "in", ["Order", "Appointment"]], criteria)
            self.assertIn(["sr_sales_type", "=", "Fresh"], criteria)

    def test_repeat_needs_readable_patient_link(self):
        report = self.report(motion="Repeat")
        report.view = "overview"
        report.overview = True
        report.out.stats.update(patients=5, sales_completed=3)
        with (
            patch.object(api, "read_allowed", return_value=True),
            patch.object(api, "get_permitted_fields", return_value=["name"]),
            patch.object(api, "run") as run,
        ):
            report.patient_conversion("select name from visible_patients")
            run.assert_not_called()
            self.assertNotIn("reordered", report.out.stats)

    def test_repeat_only_counts_distinct_visible_buyers(self):
        import sqlite3
        from contextlib import closing

        report = self.report(motion="Repeat")
        report.view = "overview"
        report.overview = True
        report.out.stats.update(patients=2, sales_completed=4)
        with (
            closing(sqlite3.connect(":memory:")) as db,
            patch.object(api, "read_allowed", return_value=True),
            patch.object(api, "get_permitted_fields", return_value=["patient"]),
            patch.object(api, "require_fields"),
            patch.object(api, "compiled", return_value="select name, patient from eligible") as query,
            patch.object(api, "run", side_effect=lambda sql: [_dict(qty=db.execute(sql).fetchone()[0])]),
        ):
            db.executescript("""
                create table eligible (name text, patient text);
                insert into eligible values ('a','one'),('b','one'),('c','two'),('d','hidden');
                create table "tabSR Order Item" (parent text, parenttype text, parentfield text, sr_item_qty int, sr_item_rate int);
                insert into "tabSR Order Item" select name, 'Patient Encounter', 'sr_pe_order_items', 1,
                  case when name='c' then 0 else 10 end from eligible;
            """)
            report.patient_conversion("select 'one' as name union all select 'two'")
            self.assertEqual(report.out.stats.reordered, 1)
            report.view = "patients"
            report.overview = False
            with (
                patch.object(report, "require_company"),
                patch.object(
                    api,
                    "run",
                    side_effect=lambda sql: [_dict(state=key, qty=n) for key, n in db.execute(sql)],
                ),
            ):
                report.patient_conversion(
                    "select 'one' as name, 'Follow up' as sr_followup_status union all select 'two','Pending'"
                )
            self.assertEqual(report.out.stats.reordered, 1)
            self.assertEqual(report.out.groups.followup_reorders, {"Follow up": 1})
            for condition in [
                ["sr_encounter_type", "in", ["Order", "Appointment"]],
                ["sr_sales_type", "=", "Repeat"],
                ["status", "=", "Completed"],
                ["docstatus", "=", 1],
            ]:
                self.assertIn(condition, query.call_args.args[2])

    def test_overview_calls_include_both_queues_before_scorecard_limit(self):
        stats = _dict()
        rows = [
            _dict(lead_calls=3, patient_calls=2, lead_connected=1, patient_connected=2) for _ in range(26)
        ]
        api.overview_calls(stats, rows)
        self.assertEqual((stats.calls, stats.lead_calls, stats.patient_calls), (130, 78, 52))
        self.assertEqual((stats.connected, stats.lead_connected, stats.patient_connected), (78, 26, 52))

    def test_overview_empty_queue_counts(self):
        stats = _dict()
        api.overview_calls(stats, [])
        self.assertEqual((stats.calls, stats.lead_calls, stats.patient_calls), (0, 0, 0))
        self.assertEqual((stats.connected, stats.lead_connected, stats.patient_connected), (0, 0, 0))

    def test_all_overview_matches_activity_and_lead_department_scope(self):
        report = self.report(motion="All", department="Clinic")
        report.view = "overview"
        report.overview = True
        report.users = {"permitted", "other"}
        report.permissions.filters.return_value = [
            _dict(user="permitted", sr_medical_department="Clinic"),
            _dict(user="other", sr_medical_department="Other"),
        ]
        with (
            patch.object(api, "require_fields"),
            patch.object(api, "compiled", return_value="select name") as query,
        ):
            report.call_source()
            filters = query.call_args.args[2]
            self.assertIn(["user", "in", ["permitted"]], filters)
            self.assertIn(["reference_doctype", "in", ["CRM Lead", "Patient"]], filters)
            report.base(api.LEAD, "name")
            self.assertIn(["lead_owner", "in", ["permitted"]], query.call_args.args[2])
            report.base(api.PATIENT, "name", dated=False)
            filters = query.call_args.args[2]
            self.assertIn(["sr_medical_department", "=", "Clinic"], filters)
            self.assertNotIn("creation", [key for key, *_ in filters])

    def test_shipment_sales_match_latest_active_leg_and_exclude_drafts(self):
        def leg(name, parent, status, **extra):
            return _dict(
                name=name,
                patient_encounter=parent,
                normalized_status=status,
                company="Clinic",
                shipkia_awb_number="tracked",
                creation=1,
                **extra,
            )

        parents = [
            _dict(
                name=name,
                sr_delivery_type="By Courier",
                docstatus=0 if name == "draft" else 1,
                status="Completed",
                sales=value,
                encounter_date="2026-01-15",
            )
            for name, value in [
                ("out", 100),
                ("returned", 200),
                ("delivered", 300),
                ("draft", 400),
                ("lost", 500),
                ("cancelled", 600),
            ]
        ]
        legs = [
            leg("old", "out", "Delivered"),
            leg("new", "out", "Out for delivery", replaces_shipment="old"),
            leg("back", "returned", "Delivered", shipkia_stage="RTO Delivered"),
            leg("done", "delivered", "Delivered"),
            leg("open", "draft", "Delivered"),
            leg("missing", "lost", "Lost"),
            leg("void", "cancelled", "Cancelled"),
        ]
        report = self.report(status="Delivered sales")
        report.view = "shipping"
        report.overview = False
        with (
            patch.object(api, "read_allowed", return_value=False),
            patch.object(api, "require_fields"),
            patch.object(report, "base", return_value="select encounters"),
            patch.object(api, "compiled", return_value="select shipments"),
            patch.object(api, "run", side_effect=[parents, legs]),
        ):
            report.shipping()
        self.assertEqual(
            report.out.groups.shipment_sales,
            {
                "In transit": dict(amount=100, completed=1),
                "RTO": dict(amount=200, completed=1),
                "Delivered": dict(amount=300, completed=1),
                "Lost": dict(amount=500, completed=1),
                "Cancelled": dict(amount=600, completed=1),
            },
        )
        self.assertEqual(report.out.stats.delivered, 2)
        self.assertEqual(report.out.stats.dispatched, 5)
        self.assertEqual(report.out.stats.excluded, 0)
        self.assertEqual([r["name"] for r in report.out.rows], ["delivered"])

    def test_unlinked_courier_uses_permitted_encounter_tracking_only_when_configured(self):
        for enabled in (False, True):
            report = self.report()
            report.view = "shipping"
            report.overview = False
            parents = [
                _dict(
                    name=name, sr_delivery_type="Courier", docstatus=1, status="Completed",
                    sales=100, encounter_date="2026-01-15", pe_shipkia_stage="In-Transit",
                    pe_shipkia_awb_number="tracking", pe_shipkia_shipment=link,
                )
                for name, link in [("unlinked", None), ("restricted", "private")]
            ]
            with (
                patch.object(report, "use_encounter_tracking", return_value=enabled),
                patch.object(api, "read_allowed", return_value=False),
                patch.object(api, "require_fields"),
                patch.object(report, "base", return_value="select encounters") as base,
                patch.object(api, "compiled", return_value="select shipments"),
                patch.object(api, "run", side_effect=[parents, [], []]),
            ):
                report.shipping()
            self.assertEqual("pe_shipkia_stage" in base.call_args.args[1], enabled)
            self.assertEqual(report.out.stats.transit, int(enabled))
            self.assertEqual(bool(report.out.groups.encounter_tracking), enabled)
            if enabled:
                self.assertEqual(report.out.groups.shipment_sales["In transit"]["amount"], 100)
                self.assertEqual(report.out.stats.excluded, 1)
                self.assertTrue(all("pe_shipkia_awb_number" not in r for r in report.out.rows))

    def test_shipment_summary_limit_never_reports_a_partial_amount(self):
        report = self.report()
        report.view = "sales"
        report.overview = False
        with (
            patch.object(api, "read_allowed", return_value=False),
            patch.object(api, "require_fields"),
            patch.object(report, "base", return_value="select encounters"),
            patch.object(api, "run", return_value=[_dict()] * 5001),
        ):
            report.shipping(ids_only=True, with_sales=True)
        self.assertTrue(report.out.groups.shipment_sales_limited)
        self.assertNotIn("shipment_sales", report.out.groups)

    def test_open_ndr_is_in_transit_and_final_delivery_takes_precedence(self):
        for value in (
            "Undelivered",
            "NDR",
            "NDR Attempt 2",
            "Delivery Attempted",
            "Re-attempt",
            "Delivery failed",
        ):
            with self.subTest(value=value):
                shipment = _dict(
                    shipkia_awb_number="tracked", normalized_status="Unknown", shipkia_status=value
                )
                self.assertEqual(api.shipment_position("Online", shipment), ("In transit", True))
                self.assertEqual(api.shipment_position("OPD", shipment), ("Excluded", False))
                for stage in ("RTO", "Delivered", "Lost"):
                    shipment.shipkia_stage = stage
                    self.assertEqual(api.shipment_position("Online", shipment), (stage, False))
                shipment.shipkia_awb_number = None
                self.assertEqual(api.shipment_position("Online", shipment), ("Excluded", False))

    def test_ndr_is_a_subset_of_transit_sales(self):
        groups = _dict()
        api.shipment_sales(
            groups,
            [
                dict(state="In transit", encounter_state="Completed", sales=150, ndr=True),
                dict(state="In transit", encounter_state="Completed", sales=200, ndr=False),
                dict(state="In transit", encounter_state="Draft", sales=400, ndr=True),
            ],
        )
        self.assertEqual(groups.shipment_sales["In transit"], dict(amount=350, completed=2))
        self.assertEqual(groups.ndr_sales, dict(amount=150, completed=1))

    def test_cancelled_shipment_can_precede_awb_and_does_not_replace_active_delivery(self):
        cancelled = _dict(name="void", creation=2, shipkia_stage="Cancelled")
        active = _dict(
            name="live", creation=1, normalized_status="Delivered", shipkia_awb_number="tracked"
        )
        self.assertEqual(api.shipment_position("Online", cancelled), ("Cancelled", False))
        self.assertEqual(api.shipment_position("OPD", cancelled), ("Excluded", False))
        self.assertEqual(api.current_shipment([active, cancelled]), active)
        cancelled.replaces_shipment = active.name
        self.assertEqual(api.current_shipment([active, cancelled]), cancelled)
        cancelled.shipkia_stage = "Cancellation requested"
        self.assertFalse(api.shipment_cancelled(cancelled))

    def test_cancelled_encounters_have_no_shipment_sales(self):
        groups = _dict()
        api.shipment_sales(
            groups,
            [
                dict(state="Cancelled", encounter_state="Cancelled", sales=150, ndr=False),
                dict(state="Lost", encounter_state="Draft", sales=200, ndr=False),
            ],
        )
        for state in ("Cancelled", "Lost"):
            self.assertEqual(groups.shipment_sales[state], dict(amount=0, completed=0))

    def test_target_register_preserves_all_scoped_rows_and_first_page(self):
        report = self.report()
        agents = [dict(user=f"agent-{i}") for i in range(36)]
        with (
            patch.object(report, "totals", return_value=[]),
            patch.object(report, "scorecard", return_value=agents),
        ):
            report.target_report()
        self.assertEqual(report.out.groups.scorecard, agents)
        self.assertEqual(report.out.rows, agents[:report.limit])
        self.assertEqual(report.out.total_entries, len(agents))

    def test_legacy_register_only_uses_matching_permitted_rows(self):
        from vobiz_analytics import snapshot

        saved = _dict(more=True, rows=[{"user": "a"}], stats={"mapped": 2}, groups={"teams": []})
        envelope = {"result": saved, "meta": {"view": "targets", "user": "lead", "scope_users": ["a", "b"]}}
        rows = [*saved.rows, {"user": "b"}]
        cache = Mock()
        cache.get_value.return_value = None
        with (
            patch.object(api.frappe, "session", _dict(user="lead")),
            patch.object(api.frappe, "cache", cache),
            patch.object(snapshot, "_latest_report_bundle", return_value={"key": envelope}),
            patch.object(api, "Report") as report,
        ):
            def read(**kwargs):
                return api._complete_target_register(saved, {"a", "b"}, "", **kwargs)

            self.assertIs(read(), saved)
            report.assert_not_called()
            current = _dict(rows=saved.rows, stats=saved.stats, groups=_dict(teams=[{}], scorecard=rows))
            report.return_value.render.return_value = current
            self.assertIs(read(rebuild=True), saved)
            cache.set_value.assert_not_called()
            current.groups.teams = []
            self.assertEqual(read(rebuild=True)["groups"]["scorecard"], rows)
            cache.set_value.assert_called_once()
            cache.get_value.return_value = rows
            self.assertEqual(read()["groups"]["scorecard"], rows)
            self.assertIs(api._complete_target_register(saved, {"a"}, ""), saved)
            self.assertIs(api._complete_target_register(saved, {"a", "b"}, "Agent"), saved)
            self.assertNotIn("scorecard", saved.groups)

    def test_sales_scorecard_keeps_all_permitted_agents_for_local_paging(self):
        report = self.report()
        agents = [dict(user=f"agent-{i}") for i in range(23)]
        with (
            patch.object(api, "read_allowed", return_value=True),
            patch.object(report, "totals", return_value=[]),
            patch.object(report, "scorecard", return_value=agents),
            patch.object(report, "encounter_query", return_value="select * from eligible"),
            patch.object(report, "page", return_value=[]),
        ):
            report.sales()
        self.assertEqual(report.out.groups.scorecard, agents)

    def test_sales_page_uses_tenth_record_as_cursor(self):
        report = self.report()
        report.out.stats.encounters = 11
        rows = [_dict(name=f"order-{i:02d}", encounter_date="2026-01-01") for i in range(11, 0, -1)]
        with (
            patch.object(api, "read_allowed", return_value=True),
            patch.object(report, "require_company"),
            patch.object(report, "totals"),
            patch.object(report, "scorecard", return_value=[]),
            patch.object(report, "encounter_query", return_value="select * from eligible"),
            patch.object(api.frappe, "has_permission", return_value=True),
            patch.object(api, "run", return_value=rows) as run,
            patch.object(api, "require_fields"),
            patch.object(api.frappe, "get_all", return_value=[]),
        ):
            result = report.render("sales")
        self.assertTrue(run.call_args.args[0].endswith("limit 0,11"))
        self.assertEqual(result.rows, rows[:10])
        self.assertEqual(result.total_entries, 11)
        self.assertTrue(result.more)
        self.assertEqual(result.after, '["2026-01-01","order-02"]')

    def test_shipment_register_pages_after_status_filter(self):
        parents = [
            _dict(
                name=f"order-{i:02d}",
                sr_delivery_type="By Courier",
                docstatus=1,
                status="Completed",
                encounter_date="2026-01-15",
                sales=100,
            )
            for i in range(13)
        ]
        legs = [
            _dict(
                name=f"leg-{i}",
                patient_encounter=parent.name,
                shipkia_awb_number="tracked",
                normalized_status="Delivered" if i % 6 else "Lost",
                company="Clinic",
                creation=1,
            )
            for i, parent in enumerate(parents, 1)
        ]
        seen = []
        for offset, expected, more in ((0, 10, True), (10, 1, False)):
            report = self.report(status="Delivered")
            report.offset = offset
            report.summary = not offset
            with (
                patch.object(api, "read_allowed", side_effect=lambda dt: dt != api.PATIENT),
                patch.object(api, "require_fields"),
                patch.object(report, "require_company"),
                patch.object(report, "base", return_value="select encounters"),
                patch.object(api, "compiled", return_value="select shipments"),
                patch.object(api.frappe, "has_permission", return_value=True),
                patch.object(api, "run", side_effect=[parents, legs]),
            ):
                result = report.render("shipping")
            self.assertEqual(len(result.rows), expected)
            self.assertEqual(result.more, more)
            self.assertEqual(result.stats.delivered, 11)
            if not offset:
                self.assertEqual(result.total_entries, 11)
            seen.extend(r["name"] for r in result.rows)
        self.assertEqual(
            seen,
            [
                r.name
                for r, leg in reversed(list(zip(parents, legs)))
                if leg.normalized_status == "Delivered"
            ],
        )

    def test_register_total_tracks_selected_status_across_pages(self):
        out = _dict(
            more=True,
            rows=[{}] * 10,
            call_details=True,
            stats=_dict(
                encounters=115, priced=80, unpriced=14, conflicts=11, ndr=20, calls=500, connected=212
            ),
            groups=_dict(
                status={"Completed": 70},
                shipping={"Delivered": 80, "In transit": 45},
                shipment_sales={"Delivered": {"completed": 69}},
                availability={"Available": 40, "Offline": 30},
            ),
        )
        for view, status, expected in [
            ("encounters", "", 115),
            ("sales", "Completed", 70),
            ("sales", "Priced", 80),
            ("sales", "Unpriced", 14),
            ("sales", "Conflicts", 11),
            ("shipping", "", 125),
            ("shipping", "Delivered", 80),
            ("shipping", "Delivered sales", 69),
            ("shipping", "NDR attempts", 20),
            ("activity", "connected", 212),
            ("agents", "", 70),
            ("agents", "Available", 40),
        ]:
            with self.subTest(view=view, status=status):
                api.set_register_total(out, view, status)
                self.assertEqual(out.total_entries, expected)
        out.more = False
        out.rows = []
        api.set_register_total(out, "sales", "Cancelled")
        self.assertEqual(out.total_entries, 0)

    def test_call_summary_only_has_no_register_count(self):
        out = _dict(call_details=False, stats=_dict(calls=500))
        api.set_register_total(out, "activity", "")
        self.assertNotIn("total_entries", out)

    def test_all_patients_conversion_only_uses_repeat_sales(self):
        report = self.report(motion="All")
        report.out.stats.patients = 20
        with (
            patch.object(api, "read_allowed", return_value=True),
            patch.object(api, "get_permitted_fields", return_value=["patient"]),
            patch.object(report, "require_company"),
            patch.object(api, "require_fields"),
            patch.object(api.frappe, "has_permission", return_value=True),
            patch.object(api, "compiled", return_value="select name, patient from eligible") as query,
            patch.object(api, "run", return_value=[_dict(qty=2)]),
            patch.object(
                report,
                "patients",
                side_effect=lambda: report.patient_conversion("select name from visible_patients"),
            ),
        ):
            out = report.render("patients")
        self.assertEqual(out.stats.reordered, 2)
        self.assertEqual(out.stats.patients, 20)
        self.assertIn(["sr_sales_type", "=", "Repeat"], query.call_args.args[2])

    def test_followup_counts_include_missing_status_and_zero_orders(self):
        rows = [
            _dict(state=None, patients=3, reordered=1),
            _dict(state=" ", patients=2, reordered=0),
            _dict(state="Pending", patients=6, reordered=0),
        ]
        self.assertEqual(api.followup_counts(rows, "patients"), {"No status": 5, "Pending": 6})
        self.assertEqual(api.followup_counts(rows, "reordered"), {"No status": 1, "Pending": 0})

    def test_patient_followups_use_ten_rows_and_total_patient_count(self):
        report = self.report(motion="All")
        patients = [_dict(name=f"patient-{i:02d}") for i in range(1, 12)]
        statuses = [_dict(state="Pending", qty=12, ids="[]"), _dict(state="Done", qty=5, ids="[]")]
        with (
            patch.object(api, "read_allowed", side_effect=lambda dt: dt == api.PATIENT),
            patch.object(api.frappe, "has_permission", return_value=True),
            patch.object(report, "base", return_value="select patients"),
            patch.object(api, "run", side_effect=[statuses, patients]) as run,
        ):
            result = report.render("patients")
        self.assertTrue(run.call_args.args[0].endswith("limit 0,11"))
        self.assertEqual(result.rows, patients[:10])
        self.assertTrue(result.more)
        self.assertEqual(result.total_entries, 17)
        self.assertEqual(result.after, '["patient-10"]')

    def test_crm_lead_followups_page_by_creation_and_name_with_filtered_total(self):
        report = self.report(motion="Fresh", status="Open")
        leads = [_dict(name=f"lead-{i:02d}", creation="2026-01-10") for i in range(11, 0, -1)]
        groups = [_dict(status="Open", qty=17, linked=0)]
        with (
            patch.object(api, "read_allowed", side_effect=lambda dt: dt == api.LEAD),
            patch.object(api.frappe, "has_permission", return_value=True),
            patch.object(api, "getdate", return_value=date(2026, 1, 31)),
            patch.object(report, "base", return_value="select leads") as base,
            patch.object(api, "run", side_effect=[groups, leads]) as run,
        ):
            result = report.render("leads")
        self.assertIn(["status", "=", "Open"], base.call_args.args[2])
        self.assertTrue(run.call_args.args[0].endswith("order by creation desc,name desc limit 0,11"))
        self.assertEqual(result.rows, leads[:10])
        self.assertTrue(result.more)
        self.assertEqual(result.total_entries, 17)
        self.assertEqual(result.after, '["2026-01-10","lead-02"]')

    def test_conversion_uses_scoped_activity_totals_without_call_log_access(self):
        for view, queue in (("leads", api.LEAD), ("patients", api.PATIENT)):
            report = self.report(motion="All")
            report.view = view
            report.users = {"member"}
            report.aggregate_only = True
            counts = _dict(attempted=4, contacted=3, touched=1)
            with (
                patch.object(report, "summary_calls", return_value="select scoped_calls") as source,
                patch.object(api, "run", return_value=[counts]) as run,
            ):
                report.cohort("select visible_records", queue)
            source.assert_called_once_with(queue)
            sql = run.call_args.args[0]
            self.assertIn("count(distinct visible.name)", sql)
            self.assertIn("left join (select visible_records)", sql)
            self.assertEqual("c.creation >= visible.creation" in sql, view == "leads")
            self.assertEqual(report.out.stats, counts)
            self.assertEqual(report.out.rows, [])

    def test_conversion_summary_requires_personal_or_team_scope_and_matching_queue(self):
        report = self.report(motion="All")
        report.view = "leads"
        report.aggregate_only = True
        with patch.object(report, "summary_calls") as source:
            report.users = None
            report.cohort("select visible", api.LEAD)
            report.users = {"member"}
            report.cohort("select visible", api.PATIENT)
            report.export = True
            report.cohort("select visible", api.LEAD)
            source.assert_not_called()

    def test_activity_includes_all_scoped_mappings_even_without_calls(self):
        report = self.report(motion="All", team="North")
        mappings = [
            _dict(user=f"agent-{i:02d}", team="North", availability_status="Offline") for i in range(12)
        ]
        report.users = {r.user for r in mappings}
        report.aggregate_only = True
        report.out.call_details = False
        counts = [_dict(user="agent-10", attempts=5), _dict(user="unmapped", attempts=7)]
        with (
            patch.object(report, "call_source", return_value="select calls"),
            patch.object(api, "read_allowed", side_effect=lambda dt: dt == api.MAPPING),
            patch.object(api, "mapping_rows", return_value=mappings) as roster,
            patch.object(api, "run", side_effect=[[_dict(calls=12)], [], counts]),
        ):
            report.activity()
        roster.assert_called_once_with(report.users, "North", extended=True)
        agents = report.out.groups.call_agents
        self.assertEqual(len(agents), 12)
        self.assertEqual({a["user"] for a in agents}, report.users)
        self.assertEqual(agents[0]["user"], "agent-10")
        self.assertIsNone(agents[-1]["counts"])
        self.assertEqual(report.out.stats.calls, 12)
        self.assertEqual(report.out.rows, [])

    def test_call_logs_page_by_creation_and_name_with_outcome_total(self):
        report = self.report(motion="All", status="connected")
        calls = [
            _dict(name=f"call-{i:02d}", creation="2026-01-10", outcome="connected")
            for i in range(11, 0, -1)
        ]
        with (
            patch.object(api, "read_allowed", side_effect=lambda dt: dt == api.CALL),
            patch.object(api.frappe, "has_permission", return_value=True),
            patch.object(api.frappe, "db", Mock(escape=lambda value, **kw: repr(value))),
            patch.object(api, "get_permitted_fields", return_value=[]),
            patch.object(report, "call_source", return_value="select calls"),
            patch.object(report, "call_permissions") as permissions,
            patch.object(api, "run", side_effect=[[_dict(calls=80, connected=13)], [], calls]) as run,
        ):
            result = report.render("activity")
            self.assertTrue(run.call_args.args[0].endswith("order by creation desc,name desc limit 0,11"))
            self.assertEqual(result.rows, calls[:10])
            self.assertTrue(result.more)
            self.assertEqual(result.total_entries, 13)
            self.assertEqual(result.after, '["2026-01-10","call-02"]')
            permissions.assert_called_once_with(calls[:10])
            report.offset = 10
            report.f.after = result.after
            report.summary = False
            run.side_effect = [calls[-1:] + [_dict(name="older-1"), _dict(name="older-2")]]
            result = report.render("activity")
            self.assertFalse(result.more)
            self.assertEqual(len(result.rows), 3)
            self.assertIn("where outcome='connected'", run.call_args.args[0])
            self.assertIn("name<'call-02'", run.call_args.args[0])

    def test_dual_targets_use_latest_values_for_all_qualifying_encounters(self):
        report = self.report(motion="All")
        mapped = _dict(
            name="a",
            user="a",
            team="North",
            custom_target_company="Clinic",
            custom_target_month="2026-01-01",
            custom_monthly_target=2000,
            custom_order_target=20,
            custom_target_history='{"_set":["amount","orders"]}',
        )
        totals = [
            _dict(created_by_agent="a", sr_encounter_type=kind, state=state, amount=amount, qty=qty)
            for kind, state, amount, qty in [
                ("Order", "Completed", 750, 4),
                ("Appointment", "Completed", 250, 1),
                ("Appointment", "Completed", 0, 1),
                ("Appointment", "Draft", 250, 2),
                ("Appointment", "Cancelled", 250, 3),
                ("Followup", "Completed", 0, 7),
                ("Order", "Cancelled", 100, 1),
                ("Order", "Draft", 500, 3),
            ]
        ]
        with patch.object(api, "mapping_rows", return_value=[mapped]):
            first = report.scorecard(totals)[0]
            self.assertEqual((first["sales"], first["completed_orders"]), (1000, 6))
            self.assertEqual((first["achievement"], first["order_achievement"]), (50, 30))
            mapped.update(custom_monthly_target=1250, custom_order_target=5)
            revised = report.scorecard(totals)[0]
            self.assertEqual((revised["achievement"], revised["order_achievement"]), (80, 120))
            self.assertEqual((revised["remaining"], revised["orders_remaining"]), (250, 0))
            self.assertEqual(report.out.groups.teams[0]["order_target"], 5)
            self.assertEqual(report.out.groups.teams[0]["completed_orders"], 6)
            self.assertEqual(report.out.stats.completed_orders, 6)
            self.assertEqual(report.out.stats.target, 1250)
            report.f.sales_type = "Fresh"
            segment = report.scorecard(totals)[0]
            self.assertIsNone(segment["order_achievement"])
            self.assertIsNone(segment["achievement"])

    def test_overview_target_counts_orders_and_appointments_only(self):
        report = self.report(motion="All")
        report.aggregate_only = False
        mapped = _dict(
            user="a",
            custom_target_company="Clinic",
            custom_target_month="2026-01-01",
            custom_monthly_target=2500,
            custom_order_target=10,
        )
        rows = [
            _dict(created_by_agent="a", sr_encounter_type=kind, state=state, qty=qty, amount=amount)
            for kind, state, qty, amount in (
                ("Order", "Completed", 3, 900),
                ("Appointment", "Completed", 2, 100),
                ("Appointment", "Draft", 4, 100),
                ("Appointment", "Cancelled", 7, 100),
                ("Followup", "Completed", 9, 0),
            )
        ]
        with (
            patch.object(api, "read_allowed", side_effect=lambda dt: dt in (api.PE, api.MAPPING)),
            patch.object(api, "mapping_rows", return_value=[mapped]),
            patch.object(api, "team_scorecard"),
            patch.object(report, "totals", return_value=rows),
        ):
            report.dashboard()
        self.assertEqual(report.out.stats.completed_orders, 5)
        self.assertEqual(report.out.stats.order_target, 10)
        self.assertEqual(report.out.stats.target_sales, 1000)

    def test_team_targets_require_independent_coverage(self):
        rows = [
            dict(monthly_target=50, order_target=20, sales=30, completed_orders=8),
            dict(monthly_target=None, order_target=10, sales=12, completed_orders=4),
        ]
        totals = api.Report.target_stats(rows)
        self.assertEqual(totals["order_target"], 30)
        self.assertEqual(totals["completed_orders"], 12)
        self.assertEqual(totals["target"], 50)
        self.assertEqual(totals["target_sales"], 30)
        self.assertEqual((totals["configured"], totals["mapped"]), (1, 2))

    def test_daily_target_to_date_includes_elapsed_calendar_days(self):
        report = self.report(motion="All")
        report.end = date(2026, 1, 23)
        mapped = _dict(user="a", team="North", custom_target_company="Clinic",
                       custom_target_month="2026-01-01", custom_monthly_target=31000,
                       custom_order_target=124, custom_order_target_enabled=1)
        with patch.object(api, "mapping_rows", return_value=[mapped]):
            row = report.scorecard([])[0]
        self.assertEqual(row["daily_target_to_date"], 23000)
        self.assertEqual(row["daily_order_target_to_date"], 92)
        self.assertEqual(report.out.stats.daily_target, 23000)
        self.assertEqual(report.out.groups.teams[0]["daily_target"], 23000)
        self.assertEqual(report.out.stats.target, 31000)

    def test_selected_dates_use_identical_targets_in_sales_and_agent_analytics(self):
        mapped = _dict(user="a", team="North", custom_target_company="Clinic",
                       custom_target_month="2026-12-01", custom_monthly_target=31000,
                       custom_order_target=124, custom_order_target_enabled=1)
        totals = [_dict(created_by_agent="a", sr_encounter_type="Order", state="Completed", amount=500, qty=2)]
        for view in ("sales", "targets"):
            for first, last in ((23, 24), (18, 18), (1, 2)):
                with self.subTest(view=view, first=first, last=last):
                    report = self.report(target_period="Selected dates")
                    report.start, report.end = date(2026, 12, first), date(2026, 12, last)
                    days = last - first + 1
                    with (
                        patch.object(api, "read_allowed", return_value=True),
                        patch.object(report, "totals", return_value=totals),
                        patch.object(report, "target_mappings", return_value=[mapped]),
                        patch.object(report, "encounter_query", return_value="select * from eligible"),
                        patch.object(report, "page", return_value=[]),
                    ):
                        if view == "sales":
                            report.sales()
                        else:
                            report.target_report()
                    for group in (report.out.stats, report.out.groups.teams[0]):
                        self.assertEqual(group["target"], 1000 * days)
                        self.assertEqual(group["order_target"], 4 * days)
                        self.assertEqual(group["target_sales"], 500)
                    row = report.out.groups.scorecard[0]
                    self.assertEqual(row["remaining"], 1000 * days - 500)
                    self.assertEqual(row["achievement"], 50 / days)
                    self.assertEqual(row["orders_remaining"], 4 * days - 2)

    def test_partial_daily_targets_and_explicit_zero(self):
        rows = [
            dict(monthly_target=value, daily_target_to_date=value, order_target=None,
                 daily_order_target_to_date=None, sales=10, completed_orders=3)
            for value in (None, 0, 250)
        ]
        missing = api.Report.target_stats(rows[:1])
        self.assertIsNone(missing["daily_target"])
        self.assertIsNone(missing["target"])
        self.assertEqual(api.Report.target_stats(rows[:2])["daily_target"], 0)
        totals = api.Report.target_stats(rows)
        self.assertEqual(totals["daily_target"], 250)
        self.assertEqual(totals["daily_configured"], 2)
        self.assertEqual(totals["target_sales"], 20)
        self.assertIsNone(totals["daily_order_target"])

    def test_scoped_target_rows_exclude_mapping_details_and_other_teams(self):
        report = self.report(motion="All")
        report.users = {"member"}
        report.permissions = _dict(
            users={"member"}, actor="lead", current=api.roles.TL,
            filters=lambda users: [_dict(user="member", team="North")],
        )
        row = _dict(user="member", team="North", custom_monthly_target=100,
                    custom_target_month="2026-01-01", custom_target_company="Clinic")
        with (
            patch.object(api.frappe, "session", _dict(user="lead")) as session,
            patch.object(api, "read_allowed", return_value=False),
            patch.object(api.frappe, "get_all", return_value=[
                row, _dict(user="other", team="North"), _dict(user="member", team="South")
            ]) as lookup,
            patch.object(api, "deny", side_effect=PermissionError),
        ):
            result = report.scorecard([])
            self.assertEqual([r["user"] for r in result], ["member"])
            self.assertEqual(result[0]["monthly_target"], 100)
            self.assertFalse({"name", "custom_target_history", "availability_status"} & result[0].keys())
            self.assertEqual(lookup.call_args.kwargs["filters"]["user"], ["in", ["member"]])
            self.assertEqual(lookup.call_args.kwargs["fields"], ["user", "team", *api.targets.COLUMNS])
            report.users = {"other"}
            with self.assertRaises(PermissionError):
                report.target_mappings()
            report.users = {"member"}
            report.export = True
            with self.assertRaises(PermissionError):
                report.target_mappings()
            report.export = False
            session.user = "another"
            with self.assertRaises(PermissionError):
                report.target_mappings()
            lookup.assert_called_once()
