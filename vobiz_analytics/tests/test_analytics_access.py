"""Role Profile mapping, permission boundaries and private report isolation."""

import json
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe
from frappe import _dict

from vobiz_analytics import api, roles, snapshot, visibility
from vobiz_analytics.visibility import Dimensions


class TestRoleMappings(TestCase):
    def test_only_configured_roles_and_fixed_managers_are_recognized(self):
        with patch.object(frappe, "db", Mock()) as db:
            db.get_single_value.return_value = None
            initial = roles.role_map()
            self.assertEqual(roles.FILTER_LEVEL[initial["Repeat TL"]], roles.TL)
            self.assertEqual(roles.FILTER_LEVEL[initial["Vobiz Agent"]], "Agent")
            db.get_single_value.return_value = json.dumps(
                dict(roles.defaults(), mappings={"Supervisor": roles.TL, "Caller": roles.AGENT})
            )
            mapping = roles.role_map()
            self.assertEqual(mapping["Supervisor"], roles.TL)
            self.assertEqual(mapping["Caller"], roles.AGENT)
            self.assertNotIn("Vobiz Agent", mapping)
            db.get_single_value.return_value = json.dumps(dict(roles.defaults(), mappings={}))
            self.assertEqual(roles.role_map(), roles.FIXED)
            with patch.object(frappe, "session", _dict(user="supervisor")):
                db.sql.return_value = [(roles.ANALYTICS_MANAGER,), ("Caller",)]
                self.assertEqual(roles.actual_roles(), {roles.SYSTEM})
                self.assertEqual(roles.actual_roles(mapping), {roles.SYSTEM, roles.AGENT})

    def test_forbidden_mappings_fail_closed(self):
        with patch.object(frappe, "throw", side_effect=ValueError):
            for values in (
                "bad",
                [],
                {"Guest": roles.AGENT},
                {"All": roles.TL},
                {roles.SYSTEM: roles.AGENT},
                {"Caller": roles.SYSTEM},
                {"Caller": roles.ADMIN},
                {roles.ANALYTICS_MANAGER: roles.TL},
            ):
                with self.subTest(values=values), self.assertRaises(ValueError):
                    roles.parse(json.dumps(dict(roles.defaults(), mappings=values)))

    def test_scope_and_team_edits_preserve_existing_role_assignments(self):
        config = dict(roles.defaults(), mappings={**roles.DEFAULT_MAP, "Supervisor": roles.TM})
        config["managers"]["A"] = "boss"
        doc = Mock()
        doc.get.return_value = json.dumps(config)
        with (
            patch.object(frappe, "db", Mock()) as db,
            patch.object(frappe, "has_permission", return_value=True),
            patch.object(roles, "actual_roles", return_value={roles.SYSTEM}) as actor,
            patch.object(roles, "active_teams", return_value={"A": "leader"}),
            patch.object(roles, "assignment_directory", return_value=({}, {})),
            patch.object(roles, "directory", return_value=({"boss": {roles.TM}}, {})) as directory,
            patch.object(roles, "deny", side_effect=PermissionError),
            patch.object(frappe, "throw", side_effect=ValueError),
        ):
            db.get_single_value.return_value = None
            with self.assertRaises(PermissionError):
                roles.validate_settings(doc)
            actor.return_value = {roles.ADMIN}
            with self.assertRaises(ValueError):
                roles.validate_settings(doc)
            db.get_single_value.return_value = json.dumps(config)
            config["rules"][roles.TL]["scope"] = "Self"
            doc.get.return_value = json.dumps({k: v for k, v in config.items() if k != "mappings"})
            roles.validate_settings(doc)
            self.assertEqual(directory.call_args.args[0]["Supervisor"], roles.TM)
            self.assertEqual(json.loads(doc.set.call_args.args[1]), config)
            self.assertEqual(doc.set.call_args.args[0], roles.FIELD)

    def test_existing_rules_and_legacy_role_assignments_survive_upgrade(self):
        previous = roles.defaults()
        previous["rules"][roles.TL]["details"] = False
        previous["managers"]["existing"] = "manager"
        for old in ({"Repeat TL": "Team Leader", "Repeat Agent": "Agent", "Support": "Agent"}, {}):
            with self.subTest(old=old), patch.object(frappe, "db", Mock()) as db:
                db.get_single_value.return_value = json.dumps(previous)
                db.sql.return_value = [(json.dumps(old),)]
                roles.migrate_role_mappings()
                self.assertEqual(db.set_single_value.call_args.args[:2], (roles.SETTINGS, roles.FIELD))
                saved = roles.parse(db.set_single_value.call_args.args[2])
                self.assertEqual(saved["rules"], previous["rules"])
                self.assertEqual(saved["managers"], previous["managers"])
                self.assertEqual(
                    saved["mappings"],
                    {"Repeat TL": roles.REPEAT_TL, "Repeat Agent": roles.REPEAT, "Support": roles.AGENT}
                    if old
                    else {},
                )
                db.delete.assert_called_once()

    def test_existing_site_without_custom_roles_keeps_defaults(self):
        with patch.object(frappe, "db", Mock()) as db:
            db.sql.return_value = []
            db.get_single_value.return_value = json.dumps(roles.defaults())
            roles.migrate_role_mappings()
            db.set_single_value.assert_not_called()
            self.assertEqual(roles.role_map(), {**roles.ALIASES, roles.ANALYTICS_MANAGER: roles.SYSTEM})
            db.get_single_value.assert_called_with(roles.SETTINGS, roles.FIELD, cache=False)

    def test_repeat_leader_can_see_mapped_agent_only_on_assigned_team(self):
        members = {"lead": {roles.REPEAT_TL}, "mine": {roles.AGENT}, "other": {roles.AGENT}}
        maps = {uid: _dict(user=uid, team=team) for uid, team in [("mine", "A"), ("other", "B")]}
        scope = roles.Access(
            "lead", members["lead"], roles.defaults(), members, maps, {"A": "lead", "B": "other-lead"}
        )
        self.assertEqual(scope.menu("")["current_role"], roles.TL)
        self.assertEqual(scope.menu("")["roles"], ["Agent"])
        self.assertEqual(scope.narrow("Agent"), {"mine"})


class TestDimensionAccess(TestCase):
    def test_restricted_manager_cannot_request_other_agents_or_dimensions(self):
        dimensions = Dimensions(("P1",), ("D1",))
        maps = {
            uid: _dict(user=uid, team=uid, pipeline=p, sr_medical_department=d)
            for uid, p, d in [
                ("mine", "P1", "D1"),
                ("wrong_department", "P1", "D2"),
                ("wrong_pipeline", "P2", "D1"),
            ]
        }
        scope = roles.Access(
            "mgr",
            {roles.SYSTEM},
            roles.defaults(),
            {},
            maps,
            {uid: "lead" for uid in maps},
            dimensions=dimensions,
            fetch_allowed=False,
        )
        self.assertTrue(scope.menu("")["dimension_restricted"])
        self.assertFalse(scope.menu("")["can_fetch"])
        self.assertEqual([m.user for m in scope.filters(None)], ["mine"])
        self.assertEqual(scope.narrow(agent="mine"), {"mine"})
        with patch.object(roles, "deny", side_effect=PermissionError):
            for invalid in (
                {"agent": "wrong_department"},
                {"team": "wrong_pipeline"},
                {"department": "D2"},
            ):
                with self.assertRaises(PermissionError):
                    scope.narrow(**invalid)
            with self.assertRaises(PermissionError):
                dimensions.check("P2")
        with patch.object(frappe, "session", _dict(user="mgr")):
            with visibility.reporting(scope):
                self.assertTrue(visibility.manager_read(api.CALL))
                self.assertFalse(visibility.manager_read("User"))
            self.assertFalse(visibility.manager_read(api.CALL))

    def test_frappe_permissions_and_linked_sources(self):
        grants = {
            visibility.PIPELINE: [
                _dict(doc="P2"),
                _dict(doc="P1"),
                _dict(doc="unrelated", applicable_for="Invoice"),
            ],
            visibility.DEPARTMENT: [_dict(doc="D1", applicable_for=api.PE)],
        }
        with patch.object(visibility, "get_user_permissions", return_value=grants):
            scope = Dimensions.current()
            self.assertEqual(scope.pipelines, ("P1", "P2"))
            self.assertEqual(scope.departments, ("D1",))
        with patch.object(frappe, "db", Mock()) as db:
            db.escape.side_effect = lambda s, **kwargs: repr(s)
            for dt in (api.CALL, api.LEAD, api.PATIENT, api.PE):
                clause = scope.condition(dt, "src")
                for key in ("'P1'", "'P2'", "'D1'"):
                    self.assertIn(key, clause)
            self.assertIn("src.reference_name", scope.condition(api.CALL, "src"))
            self.assertIn("src.sr_source_crm_lead", scope.condition(api.PE, "src"))

    def test_restricted_report_never_falls_back_to_an_administrator_result(self):
        with (
            patch.object(frappe, "session", _dict(user="manager")),
            patch.object(api, "check_session"),
            patch.object(api, "scope", return_value=_dict(users=None)),
            patch.object(api, "_personal_report", return_value="mine"),
            patch.object(snapshot, "read_matching_report") as fallback,
            patch.object(snapshot, "read_latest_report") as latest,
        ):
            self.assertEqual(api.report.__wrapped__("overview", {}, cached=1), "mine")
            fallback.assert_not_called()
            latest.assert_not_called()
            keys = {snapshot.report_key("overview", {}, 0, None, "", v) for v in (None, "P1", "P2")}
            self.assertEqual(len(keys), 3)


class TestManagedHistory(TestCase):
    def setUp(self):
        self.config = roles.defaults()
        self.config["managers"] = {"A": "manager"}
        self.maps = {
            key: _dict(user=key, team=team, team_leader="lead", membership_active=active)
            for key, team, active in (("former", "A", 1), ("left", "A", 0), ("other", "B", 1))
        }
        self.members = {"lead": {roles.TL}, "manager": {roles.TM}}

    def scope(self, inactive):
        return roles.Access(
            "manager",
            {roles.TM},
            self.config,
            self.members,
            self.maps,
            {"A": "lead", "B": "lead"},
            inactive_agents=inactive,
        )

    def test_history_is_opt_in_and_checks_membership(self):
        with (
            patch.object(frappe, "session", _dict(user="manager")),
            patch.object(frappe, "db", Mock()) as db,
            patch.object(frappe, "get_roles", return_value=[roles.TM]) as effective,
        ):

            def eligible():
                return roles.inactive_team_agents(self.config, self.maps, {roles.TM}, {"A": "lead"})

            self.assertFalse(eligible())
            db.sql.assert_not_called()
            effective.return_value = [roles.TM, roles.TEAM_HISTORY]
            db.sql.return_value = [("former",)]
            self.assertEqual(eligible(), {"former"})
            self.assertEqual(db.sql.call_args.args[1], (("former",),))
            self.config["rules"][roles.TM]["scope"] = "Self"
            self.assertFalse(eligible())

    def test_history_grants_only_view_under_manager(self):
        self.assertEqual(self.scope(set()).users, {"lead"})
        scope = self.scope(set(self.maps))
        self.assertEqual(scope.users, {"lead", "former"})
        self.assertNotIn("former", scope.narrow("Agent"))
        self.assertNotIn("former", scope.narrow(roles.TL))
        for key in ("details", "numbers", "recordings", "export"):
            self.assertFalse(scope.allows(key, {"former"}))
        self.maps["former"].team_leader = "conflict"
        self.assertNotIn("former", self.scope({"former"}).users)
        self.maps["former"].team_leader = "lead"
        self.config["rules"][roles.REPEAT]["view"] = False
        self.assertNotIn("former", self.scope({"former"}).users)

    def test_company_link_requires_explicit_encounter_permission_and_scoped_user(self):
        scope = self.scope({"former"})
        with (
            patch.object(frappe, "session", _dict(user="manager")) as session,
            patch.object(
                visibility,
                "get_user_permissions",
                return_value={
                    "Company": [
                        _dict(doc="A", applicable_for=api.PE),
                        _dict(doc="B", applicable_for="Sales Invoice"),
                    ]
                },
            ),
        ):
            self.assertEqual(visibility.encounter_company_scope(), (set(), set()))
            with visibility.reporting(scope):
                self.assertEqual(visibility.encounter_company_scope(), ({"A"}, scope.users))
                session.user = "other"
                self.assertEqual(visibility.encounter_company_scope(), (set(), set()))

    def test_new_shipment_reader_needs_one_explicit_company_and_personal_scope(self):
        with (
            patch.object(frappe, "session", _dict(user="agent")),
            patch.object(api, "read_allowed", side_effect={api.PE, api.SHIP}.__contains__) as read,
            patch.object(api, "get_permitted_fields", return_value=["company", "created_by_agent"]),
            patch.object(visibility, "listed", return_value=[]),
            patch.object(visibility, "encounter_company_scope") as scope,
            patch("erpnext.get_company_currency", return_value="INR"),
        ):
            for permitted, users in [(set(), {"agent"}), ({"A", "B"}, {"agent"}), ({"A"}, {"other"})]:
                scope.return_value = (permitted, users)
                self.assertEqual(api.companies(), [])
            scope.return_value = ({"A"}, {"agent"})
            self.assertEqual(api.companies(), [dict(name="A", default_currency="INR")])
            read.side_effect = {api.PE}.__contains__
            self.assertEqual(api.companies(), [])

    def test_leader_history_respects_overrides_and_self_scope(self):
        teams = {"A": "previous", "B": "lead"}
        self.config["leaders"] = {"A": "lead", "B": None}
        with (
            patch.object(frappe, "session", _dict(user="lead")),
            patch.object(frappe, "db", Mock()) as db,
            patch.object(frappe, "get_roles", return_value=[roles.TEAM_HISTORY]),
        ):
            db.sql.return_value = [("former",)]
            for role in (roles.TL, roles.REPEAT_TL):
                with self.subTest(role=role):
                    inactive = roles.inactive_team_agents(self.config, self.maps, {role}, teams)
                    self.assertEqual(db.sql.call_args.args[1], (("former",),))
                    scope = roles.Access(
                        "lead",
                        {role},
                        self.config,
                        {"lead": {role}},
                        self.maps,
                        teams,
                        inactive_agents=inactive,
                    )
                    self.assertEqual(scope.users, {"former"})
                    self.assertFalse(scope.allows("details", {"former"}))
                    self.assertEqual(scope.narrow("Agent"), set())
                    self.config["rules"][role]["scope"] = "Self"
                    self.assertFalse(roles.inactive_team_agents(self.config, self.maps, {role}, teams))
            self.assertFalse(roles.inactive_team_agents(self.config, self.maps, {roles.AGENT}, teams))

    def test_crm_agent_department_requires_explicit_mapping_permission(self):
        maps = {
            u: _dict(user=u, team="A", pipeline=p, sr_medical_department=d)
            for u, p, d in [
                ("agent", "P", None),
                ("other", "Q", None),
                ("different", "P", "D2"),
                ("outside", "P", None),
            ]
        }
        with patch.object(frappe, "db", Mock()) as db:
            db.sql.return_value = [("agent", "D"), ("agent", "D2")]
            result = Dimensions(("P",), ("D",)).roster(maps, {"agent", "other", "different"})
            self.assertEqual(
                db.sql.call_args.args[1], (("agent",), visibility.DEPARTMENT, visibility.MAPPING)
            )
            self.assertEqual(set(result), {"agent"})
            self.assertEqual(result["agent"].sr_medical_department, "D")
            self.assertEqual(result["agent"].sr_medical_departments, "D")
            self.assertIsNone(maps["agent"].sr_medical_department)
            db.sql.return_value = [("agent", "D2")]
            self.assertFalse(Dimensions(("P",), ("D",)).roster(maps, {"agent"}))

    def test_agent_scope_never_inherits_team_history(self):
        self.maps["agent"] = _dict(user="agent", team="A", team_leader="lead", membership_active=1)
        self.members["agent"] = {roles.AGENT}
        scope = roles.Access(
            "agent",
            {roles.AGENT},
            self.config,
            self.members,
            self.maps,
            {"A": "lead"},
            inactive_agents={"former"},
        )
        self.assertEqual(scope.narrow(team="A"), {"agent"})
        with patch.object(roles, "deny", side_effect=PermissionError):
            for uid in ("lead", "former", "manager"):
                with self.assertRaises(PermissionError):
                    scope.narrow(agent=uid)
