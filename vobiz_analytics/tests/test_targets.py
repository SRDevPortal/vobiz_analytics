"""Run without a site or database using the Bench virtual environment."""

from datetime import date
from unittest import TestCase
from unittest.mock import patch

from frappe import _dict
from vobiz_analytics import targets


class TestTargets(TestCase):
    def setUp(self):
        mock = patch.object(targets, "frappe")
        self.site = mock.start()
        self.addCleanup(mock.stop)
        self.site.throw.side_effect = ValueError("validation error")
        self.site.get_list.return_value = [{"name": "Clinic"}]

    def target(self, previous=None, month="2026-12-01", value="100.25", company="Clinic", clear=False):
        return _dict(targets.changes(previous, company, month, value, clear))

    def test_range_uses_each_month_length_and_configured_targets(self):
        row = _dict(custom_target_company="Clinic", custom_target_month="2028-03-01",
                    custom_monthly_target=31000, custom_order_target_enabled=1, custom_order_target=62,
                    custom_target_history='{"2028-02|Clinic":{"amount":14500,"orders":29}}')
        self.assertEqual(targets.period_pair(row, "Clinic", date(2028, 2, 28), date(2028, 3, 3)), (4000, 8))
        self.assertEqual(targets.period_pair(row, "Other", date(2028, 2, 28), date(2028, 3, 3)), (None, None))

    def test_zero_target_and_unset_order_target_with_no_activity(self):
        row = self.target(value=0)
        self.assertEqual(targets.period_pair(row, "Clinic", date(2026, 12, 23), date(2026, 12, 24)), (0, None))

    def test_month_and_company_history(self):
        first = self.target()
        january = self.target(first, "2027-01-01", 0)
        other = self.target(january, "2027-01-01", 250, "Second")
        self.assertEqual(targets.read(other, "Clinic", date(2026, 12, 1)), 100.25)
        self.assertEqual(targets.read(other, "Clinic", "2027-01-01"), 0)
        self.assertEqual(targets.read(other, "Second", "2027-01-01"), 250)
        self.assertIsNone(targets.read(other, "Second", "2026-12-01"))
        revised = self.target(other, value=300)
        self.assertEqual(targets.read(revised, "Clinic", "2026-12-01"), 300)
        self.assertEqual(len(targets.history(revised)), 2)

    def test_clear_previous_or_active(self):
        current = self.target(self.target(), "2027-01-01", 500)
        cleared = self.target(current, clear=True)
        self.assertIsNone(targets.read(cleared, "Clinic", "2026-12-01"))
        self.assertEqual(targets.read(cleared, "Clinic", "2027-01-01"), 500)
        cleared = self.target(current, "2027-01-01", clear=True)
        self.assertIsNone(targets.read(cleared, "Clinic", "2027-01-01"))
        self.assertEqual(targets.read(cleared, "Clinic", "2026-12-01"), 100.25)

    def test_invalid_amounts(self):
        for value in [-1, "NaN", "Infinity", "0.001", "", None, "1e100"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.target(value=value)

    def test_invalid_period_and_company(self):
        for month in ["", "2026-12-03", "2026-02-29", "not-a-date"]:
            with self.subTest(month=month), self.assertRaises(ValueError):
                self.target(month=month)
        self.site.get_list.return_value = []
        with self.assertRaises(ValueError):
            self.target()

    def test_permission_and_stale_edits(self):
        self.site.session.user = "agent"
        self.site.get_roles.return_value = ["Vobiz Manager"]
        args = ("mapping", "Clinic", "2026-12-01", 200, "unset")
        with self.assertRaises(ValueError):
            targets.save_target.__wrapped__(*args)
        self.site.db.get_value.assert_not_called()
        self.site.get_roles.return_value = ["System Manager"]
        self.site.db.get_value.return_value = _dict(self.target(), enabled=1, user="someone")
        with patch.object(
            targets.roles, "resolve", return_value=_dict(current="System Manager", users=None)
        ):
            with self.assertRaises(ValueError):
                targets.save_target.__wrapped__(*args)
        with (
            patch.object(
                targets.roles, "resolve", return_value=_dict(current="System Manager", users={"me"})
            ),
            patch.object(targets.roles, "deny", side_effect=PermissionError),
        ):
            with self.assertRaises(PermissionError):
                targets.save_target.__wrapped__(*args)
        self.site.db.set_value.assert_not_called()

    def mapping(self, old=None, **fields):
        doc = _dict(fields)
        doc.get_doc_before_save = lambda: old
        doc.has_value_changed = lambda key: not old or old.get(key) != doc.get(key)
        return doc

    def test_amount_only_uses_default_company_and_current_month(self):
        self.site.session.user = "Administrator"
        self.site.defaults.get_user_default.return_value = "Clinic"
        self.site.utils.today.return_value = "2026-12-21"
        doc = self.mapping(custom_monthly_target="12000.75")
        targets.validate_mapping(doc)
        self.assertEqual(targets.read(doc, "Clinic", "2026-12-01"), 12000.75)
        self.assertIsNone(targets.read(doc, "Clinic", "2026-11-01"))
        self.assertIsNone(targets.read(doc, "Other", "2026-12-01"))

    def test_blank_mapping_does_not_create_or_clear_a_goal(self):
        new = self.mapping(custom_monthly_target=0)
        targets.validate_mapping(new)
        self.assertIsNone(new.custom_target_month)
        previous = self.target(self.target(), "2027-01-01", 500)
        doc = self.mapping(
            previous, custom_target_company="", custom_target_month="", custom_monthly_target=0
        )
        targets.validate_mapping(doc)
        self.assertEqual(targets.read(doc, "Clinic", "2026-12-01"), 100.25)
        self.assertEqual(targets.read(doc, "Clinic", "2027-01-01"), 500)

    def test_mapping_only_accepts_authorized_current_period_changes(self):
        self.site.session.user = "agent"
        self.site.get_roles.return_value = ["Vobiz Agent"]
        with self.assertRaises(ValueError):
            targets.validate_mapping(self.mapping(custom_monthly_target=100))
        self.site.get_roles.return_value = ["System Manager"]
        self.site.defaults.get_user_default.return_value = "Clinic"
        self.site.utils.today.return_value = "2026-12-21"
        for fields in [{"custom_target_company": "Other"}, {"custom_target_month": "2026-11-01"}]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                targets.validate_mapping(self.mapping(custom_monthly_target=100, **fields))

    def test_latest_pair_replaces_month_and_preserves_legacy_history(self):
        first = self.target(value=1000)
        first.custom_target_history = '{"2026-11|Clinic": 375}'
        revised = _dict(targets.changes(first, "Clinic", "2026-12-01", 2000, order_value=20))
        latest = _dict(targets.changes(revised, "Clinic", "2026-12-01", 1500, order_value=30))
        self.assertEqual(targets.read_pair(latest, "Clinic", "2026-12-14"), (1500, 30))
        self.assertEqual(targets.read_pair(latest, "Clinic", "2026-11-01"), (375, None))
        future = _dict(targets.changes(latest, "Clinic", "2027-01-01", "unset", order_value=8))
        self.assertEqual(targets.read_pair(future, "Clinic", "2027-01-01"), (None, 8))
        self.assertEqual(targets.read_pair(future, "Clinic", "2026-12-01"), (1500, 30))
        self.assertEqual(targets.read_pair(future, "Other", "2026-12-01"), (None, None))
        cleared = self.target(future, clear=True)
        self.assertEqual(targets.read_pair(cleared, "Clinic", "2027-01-01"), (None, 8))
        self.assertEqual(targets.read_pair(cleared, "Clinic", "2026-12-01"), (None, None))

    def test_orders_are_whole_and_independent_of_amount(self):
        for bad in ("1.5", "-1", "NaN", "2147483648", "Infinity", ""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                targets.orders(bad)
        both = _dict(targets.changes(None, "Clinic", "2026-12-01", 0, order_value=0))
        self.assertEqual(targets.read_pair(both, "Clinic", "2026-12-01"), (0, 0))
        amount_only = _dict(targets.changes(both, "Clinic", "2026-12-01", 250, order_value="unset"))
        self.assertEqual(targets.read_pair(amount_only, "Clinic", "2026-12-01"), (250, None))

    def test_order_target_can_be_disabled_without_disabling_amount(self):
        enabled = _dict(
            targets.changes(None, "Clinic", "2026-12-01", 250, order_value=10, order_enabled=True)
        )
        disabled = _dict(
            targets.changes(enabled, "Clinic", "2026-12-01", 250, order_value=10, order_enabled=False)
        )
        self.assertEqual(targets.read_pair(disabled, "Clinic", "2026-12-01"), (250, None))
        self.assertEqual(disabled.custom_order_target_enabled, 0)

    def test_stale_order_target_cannot_overwrite_either_value(self):
        self.site.session.user = "Administrator"
        self.site.db.get_value.return_value = _dict(
            targets.changes(None, "Clinic", "2026-12-01", 500, order_value=30), enabled=1, user="a"
        )
        with (
            patch.object(
                targets.roles, "resolve", return_value=_dict(current="Administrator", users=None)
            ),
            self.assertRaises(ValueError),
        ):
            targets.save_target.__wrapped__(
                "a", "Clinic", "2026-12-01", 600, 500, order_value=40, expected_orders=20
            )
        self.site.db.set_value.assert_not_called()
