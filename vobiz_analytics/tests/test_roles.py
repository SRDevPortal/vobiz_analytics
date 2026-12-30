"""Role and assignment boundaries independent of the installed roster."""

import json
from unittest import TestCase
from unittest.mock import Mock, patch
from frappe import _dict
from vobiz_analytics import roles as r


class TestAnalyticsRoles(TestCase):
    def setUp(self):
        denial = patch.object(r, "deny", side_effect=PermissionError)
        denial.start()
        self.addCleanup(denial.stop)
        self.config = r.defaults()
        self.config["managers"] = {"normal": "tm", "reorders": "tm"}
        self.teams = {"normal": "tl", "reorders": "rtl", "other": "other-tl"}
        self.members = {
            "tm": {r.TM},
            "tl": {r.TL},
            "other-tl": {r.TL},
            "rtl": {r.REPEAT_TL},
            "a": {r.AGENT},
            "b": {r.AGENT},
            "c": {r.REPEAT},
            "d": {r.REPEAT},
            "sm": {r.SYSTEM, r.TL, r.AGENT},
            "outsider": {r.AGENT},
        }
        self.mapping = {
            u: _dict(user=u, team=t, team_leader=self.teams[t], sr_medical_department=t)
            for u, t in (
                ("a", "normal"),
                ("b", "normal"),
                ("c", "reorders"),
                ("d", "reorders"),
                ("outsider", "other"),
                ("sm", "normal"),
            )
        }

    def resolve(self, user):
        return r.Access(
            user, self.members.get(user, set()), self.config, self.members, self.mapping, self.teams
        )

    def test_admin_alias_and_system_manager(self):
        self.assertEqual(r.ALIASES["Admin"], r.ADMIN)
        self.assertNotIn("Admin", r.ORDER)
        self.members["boss"] = {r.ADMIN}
        a = self.resolve("boss")
        self.assertIsNone(a.users)
        self.assertEqual(a.menu("")["roles"], [r.SYSTEM, r.TM, r.TL, "Agent"])
        self.assertEqual(self.resolve("sm").menu("")["roles"], [r.TM, r.TL, "Agent"])
        self.assertIn(r.SYSTEM, a.groups)
        self.assertNotIn(r.ADMIN, a.groups)
        self.assertNotIn(r.SYSTEM, self.resolve("sm").groups)
        self.assertFalse(a.allows("export", None))
        self.assertFalse(a.allows("recordings", None))
        self.assertFalse(a.allows("numbers", None))

    def test_manager_needs_explicit_assignment(self):
        a = self.resolve("tm")
        self.assertEqual(a.users, {"tl", "rtl", "a", "b", "c", "d"})
        self.assertEqual(a.narrow("Agent", team="reorders"), {"c", "d"})
        self.assertEqual(a.narrow("Agent", agent="c"), {"c"})
        self.assertEqual(a.narrow(team="normal"), {"a", "b"})
        self.assertTrue(a.allows("details", a.users))
        del self.config["managers"]["normal"]
        self.assertEqual(self.resolve("tm").users, {"rtl", "c", "d"})
        self.config["managers"].clear()
        with self.assertRaises(PermissionError):
            self.resolve("tm")

    def test_team_leader_selection_replaces_default_only_for_that_team(self):
        self.config["leaders"] = {"normal": "rtl"}
        self.assertEqual(self.resolve("rtl").narrow(team="normal"), {"a", "b"})
        self.assertEqual(self.resolve("rtl").narrow(team="reorders"), {"c", "d"})
        self.assertEqual(self.resolve("tm").users, {"rtl", "a", "b", "c", "d"})
        self.assertEqual(self.teams["normal"], "tl")
        self.assertEqual(self.mapping["a"].team_leader, "tl")
        with self.assertRaises(PermissionError):
            self.resolve("tl")
        self.mapping["a"].team_leader = "other-tl"
        self.mapping["b"].membership_active = 0
        self.assertEqual(self.resolve("rtl").users, {"c", "d"})
        self.mapping["b"].membership_active = 1
        self.mapping["b"].team_leader = "rtl"
        self.assertEqual(self.resolve("rtl").users, {"b", "c", "d"})

    def test_team_leader_clear_revoke_and_restore_default(self):
        self.config["leaders"] = {"normal": None}
        self.assertEqual(self.resolve("tm").users, {"rtl", "c", "d"})
        with self.assertRaises(PermissionError):
            self.resolve("tl")
        self.config["leaders"]["normal"] = "other-tl"
        self.assertEqual(self.resolve("other-tl").narrow(team="normal"), {"a", "b"})
        del self.members["other-tl"]
        self.assertEqual(self.resolve("tm").users, {"rtl", "c", "d"})
        with self.assertRaises(PermissionError):
            self.resolve("tl")
        del self.config["leaders"]["normal"]
        self.assertEqual(self.resolve("tl").users, {"a", "b"})

    def test_assignment_directory_matches_explicit_roles_only(self):
        with patch.object(r.frappe, "db", Mock()) as db:
            db.sql.return_value = [
                ("dual", "Dual", r.TM),
                ("dual", "Dual", r.TL),
                ("dual", "Dual", r.TL),
                (r.ADMIN, "Administrator", r.TL),
            ]
            members, _ = r.assignment_directory()
            self.assertEqual(set(db.sql.call_args.args[1][0]), {r.TM, r.TL, r.REPEAT_TL})
            self.assertEqual(members["dual"], {r.TM, r.TL})
            self.assertEqual(members[r.ADMIN], {r.ADMIN, r.TL})
            self.assertNotIn(r.ADMIN, r.directory(r.ALIASES)[0])

    def test_dual_role_leader_does_not_expose_privileged_activity(self):
        for role in (r.TM, r.SYSTEM, r.ADMIN):
            self.members["dual"] = {r.TL, role}
            self.config["leaders"] = {"normal": "dual"}
            self.assertEqual(self.resolve("tm").users, {"a", "b", "rtl", "c", "d"})
            self.assertEqual(
                self.resolve("dual").assigned_users("dual", r.TL, "Assigned Teams"), {"a", "b"}
            )

    def test_team_leader_policy_validation(self):
        self.members["dual"] = {r.TL, r.TM}
        doc = Mock()
        before = r.defaults()
        before.pop("leaders")
        with (
            patch.object(r.frappe, "db", Mock()) as db,
            patch.object(r, "manage"),
            patch.object(r, "active_teams", return_value=self.teams),
            patch.object(r, "directory", return_value=(self.members, {u: u for u in self.members})),
            patch.object(r.frappe, "throw", side_effect=ValueError),
        ):
            db.get_single_value.return_value = json.dumps(before)
            payload = r.editor.__wrapped__()
            self.assertEqual(
                {m["user"] for m in payload["leaders"]}, {"tl", "sm", "other-tl", "dual", "rtl"}
            )
            self.assertEqual({m["user"] for m in payload["managers"]}, {"tm", "dual"})
            doc.get.return_value = json.dumps(dict(self.config, managers={"normal": "tl"}))
            with self.assertRaises(ValueError):
                r.validate_settings(doc)
            doc.get.return_value = json.dumps(dict(self.config, managers={"normal": "dual"}))
            r.validate_settings(doc)
            self.assertEqual(payload["team_leads"], self.teams)
            for uid in ("tl", "sm", "dual", "rtl", None):
                doc.get.return_value = json.dumps(dict(self.config, leaders={"normal": uid}))
                r.validate_settings(doc)
                self.assertEqual(json.loads(doc.set.call_args.args[1])["leaders"], {"normal": uid})
            for team, uid in (
                ("closed", "tl"),
                ("normal", "a"),
                ("normal", "tm"),
                ("normal", "unknown"),
            ):
                doc.get.return_value = json.dumps(dict(self.config, leaders={team: uid}))
                with self.assertRaises(ValueError):
                    r.validate_settings(doc)
            db.get_single_value.return_value = json.dumps(dict(before, leaders={"normal": "rtl"}))
            doc.get.return_value = json.dumps(dict(self.config, leaders={"normal": "rtl"}))
            r.validate_settings(doc)
            for bad in ([], {"normal": 42}, {"normal": ""}, {"": "tl"}):
                with self.assertRaises(PermissionError):
                    r.parse(json.dumps(dict(self.config, leaders=bad)))

    def test_role_menu_and_scoped_agent_filter(self):
        access = self.resolve("tm")
        menu = access.menu("Agent")
        self.assertEqual(menu["current_role"], r.TM)
        self.assertEqual(menu["roles"], [r.TL, "Agent"])
        self.assertNotIn("role_users", menu)
        permitted = access.narrow(menu["selected_role"])
        self.assertEqual({m.user for m in access.filters(permitted)}, {"a", "b", "c", "d"})
        self.assertEqual(access.narrow(r.TL), {"tl", "rtl", "a", "b", "c", "d"})
        self.assertEqual(
            {r.user for r in access.unmapped_leaders(access.narrow("Team Leader"))}, {"tl", "rtl"}
        )
        self.assertFalse(access.unmapped_leaders(access.narrow("Agent")))
        for attempt in (
            dict(selected="user:a"),
            dict(selected="Agent", agent="tl"),
            dict(selected="Agent", agent="outsider"),
            dict(selected="Agent", team="other"),
            dict(selected="Agent", department="other"),
            dict(selected=r.TL, agent="outsider"),
        ):
            with self.assertRaises(PermissionError):
                access.narrow(**attempt)
        self.config["rules"][r.AGENT]["view"] = False
        changed = self.resolve("tm")
        self.assertEqual(changed.narrow("Agent"), {"c", "d"})
        self.config["rules"][r.REPEAT]["view"] = False
        changed = self.resolve("tm")
        self.assertNotIn("Agent", changed.menu("")["roles"])
        with self.assertRaises(PermissionError):
            changed.narrow("Agent")

    def test_role_selection_uses_assignments_and_the_viewers_ceiling(self):
        self.members["boss"] = {r.ADMIN}
        self.teams["other"] = "tl"
        self.mapping["outsider"].team_leader = "tl"
        boss = self.resolve("boss")
        manager = self.resolve("tm")
        self.assertIn("outsider", boss.narrow(r.TL))
        self.assertNotIn("outsider", manager.narrow(r.TL))
        self.assertEqual(manager.narrow(r.TL, team="normal"), {"a", "b"})
        self.assertEqual(manager.narrow(r.TL, agent="c", motion="Repeat"), {"c"})
        self.assertEqual(manager.narrow(r.TL, motion="Fresh"), manager.narrow(r.TL))
        self.assertIsNone(boss.narrow(r.SYSTEM))
        self.assertEqual(boss.narrow(r.TM), manager.users)
        self.config["managers"].clear()
        self.assertEqual(self.resolve("boss").narrow(r.TM), set())

    def test_role_scope_respects_self_only_and_invalid_assignments(self):
        self.mapping["tl"] = _dict(user="tl", team="normal", team_leader="tl")
        self.config["rules"][r.TL]["scope"] = "Self"
        self.mapping["d"].membership_active = 0
        self.mapping["c"].team_leader = "other-tl"
        access = self.resolve("tm")
        self.assertEqual(access.narrow(r.TL), {"tl", "rtl"})
        self.config["rules"][r.REPEAT_TL]["view"] = False
        self.assertEqual(self.resolve("tm").narrow(r.TL), {"tl"})

    def test_selected_actions_never_exceed_either_role(self):
        self.members["boss"] = {r.ADMIN}
        self.config["rules"][r.TL]["export"] = True
        boss = self.resolve("boss")
        self.assertFalse(boss.allows("export", {"a"}, r.TL))
        self.assertTrue(boss.allows("details", {"a"}, r.TL))
        self.assertFalse(boss.allows("details", {"a"}, "Agent"))
        self.assertFalse(boss.menu("Agent")["can_fetch"])
        self.assertTrue(boss.menu(r.SYSTEM)["can_fetch"])
        with patch.object(r, "can_fetch", return_value=True):
            with self.assertRaises(PermissionError):
                r.require_fetch(r.TL)

    def test_shared_labels_preserve_leader_assignment_boundaries(self):
        for leader, group, outside in (("tl", {"a", "b"}, "c"), ("rtl", {"c", "d"}, "a")):
            access = self.resolve(leader)
            self.assertEqual(access.menu("")["current_role"], "Team Leader")
            self.assertEqual(access.menu("")["roles"], ["Agent"])
            self.assertEqual(access.narrow("Agent"), group)
            with self.assertRaises(PermissionError):
                access.narrow("Agent", agent=outside)

    def test_overlapping_roles_are_counted_once(self):
        self.members["boss"] = {r.ADMIN}
        self.members["a"].add(r.REPEAT)
        access = self.resolve("boss")
        self.assertEqual(access.menu("")["roles"].count("Agent"), 1)
        agents = access.filters(access.narrow("Agent"))
        self.assertEqual([m.user for m in agents].count("a"), 1)

    def test_retired_sales_setting_does_not_override_role_scope(self):
        saved = r.defaults()
        for row in saved["rules"].values():
            row["sales_access"] = "Fresh"
        self.config = r.parse(json.dumps(saved))
        self.assertEqual(self.config, r.defaults())
        access = self.resolve("rtl")
        for motion in ("Fresh", "Repeat", "All"):
            self.assertEqual(access.narrow(motion=motion), {"c", "d"})
            with self.assertRaises(PermissionError):
                access.narrow(agent="a", motion=motion)

    def test_sales_type_never_changes_the_permitted_roster(self):
        manager = self.resolve("tm")
        for motion in ("Fresh", "Repeat", "All"):
            with self.subTest(motion=motion):
                self.assertEqual(manager.narrow("Agent", motion=motion), {"a", "b", "c", "d"})
                self.assertEqual(manager.narrow("Agent", team="normal", motion=motion), {"a", "b"})
                self.assertEqual(manager.narrow("Agent", team="reorders", motion=motion), {"c", "d"})
                self.assertEqual(manager.narrow("Agent", agent="c", motion=motion), {"c"})
                self.assertEqual(self.resolve("tl").narrow("Agent", motion=motion), {"a", "b"})
                self.assertEqual(self.resolve("rtl").narrow("Agent", motion=motion), {"c", "d"})
                self.assertEqual(self.resolve("a").narrow(motion=motion), {"a"})
                with self.assertRaises(PermissionError):
                    manager.narrow("Agent", motion=motion, team="other")
                with self.assertRaises(PermissionError):
                    self.resolve("tl").narrow(motion=motion, agent="c")
        with self.assertRaises(PermissionError):
            manager.narrow("Agent", motion="Invalid")

    def test_team_names_and_missing_mappings_do_not_classify_sales(self):
        self.members["boss"] = {r.ADMIN}
        self.teams["REPEAT - North"] = "tl"
        self.mapping["a"].team = "REPEAT - North"
        self.mapping["b"].team = ""
        self.mapping["c"].membership_active = 0
        self.mapping["d"].team = "closed"
        access = self.resolve("boss")
        for motion in ("Fresh", "Repeat"):
            self.assertIsNone(access.narrow(motion=motion))
            self.assertEqual(access.narrow("Agent", motion=motion), access.narrow("Agent"))
            self.assertEqual(access.narrow("Agent", motion=motion, team="REPEAT - North"), {"a"})
        options = {m.user: m.team for m in access.filters(access.narrow("Agent"))}
        self.assertEqual(options["a"], "REPEAT - North")
        self.assertIsNone(options["d"])

    def test_own_team_and_revocation(self):
        self.assertEqual(self.resolve("tl").users, {"a", "b"})
        self.assertEqual(self.resolve("rtl").users, {"c", "d"})
        a = self.resolve("tl")
        for attempt in (
            dict(agent="c"),
            dict(selected="user:c"),
            dict(selected=r.REPEAT),
            dict(team="other"),
            dict(department="other"),
            dict(selected=r.SYSTEM),
        ):
            with self.assertRaises(PermissionError):
                a.narrow(**attempt)
        self.mapping["a"].team = "other"
        self.mapping["a"].team_leader = "other-tl"
        self.assertEqual(self.resolve("tl").users, {"b"})
        self.assertIn("a", self.resolve("other-tl").users)
        self.mapping["b"].membership_active = 0
        with self.assertRaises(PermissionError):
            self.resolve("tl")

    def test_roles_do_not_substitute_for_assignments(self):
        self.members["tl"].add(r.REPEAT_TL)
        self.assertEqual(self.resolve("tl").users, {"a", "b"})
        self.members["a"].add(r.TM)
        a = self.resolve("a")
        self.assertEqual(a.users, {"a"})
        self.assertFalse(a.allows("details", a.users))
        self.assertNotIn("a", self.resolve("tl").users)
        self.mapping["c"].team_leader = "tl"
        self.assertNotIn("c", self.resolve("rtl").users)

    def test_self_only_and_no_fallback(self):
        for uid in ("a", "c"):
            access = self.resolve(uid)
            self.assertEqual(access.users, {uid})
            self.assertEqual(access.narrow(agent=uid), {uid})
            with self.assertRaises(PermissionError):
                access.narrow(selected="user:" + uid)
            self.assertEqual(access.menu("")["current_role"], "Agent")
            self.assertEqual(access.menu("")["roles"], [])
            self.assertFalse(access.groups)
            for action in ("details", "numbers", "recordings", "export"):
                self.assertFalse(access.allows(action, access.users))
        del self.mapping["a"]
        self.config["rules"][r.REPEAT]["view"] = False
        for user in ("none", "a", "c"):
            with self.assertRaises(PermissionError):
                self.resolve(user)

    def test_cannot_expand_policy(self):
        for role, scope in ((r.TM, "All"), (r.TL, "Managed Teams"), (r.AGENT, "All")):
            data = r.defaults()
            data["rules"][role]["scope"] = scope
            with self.assertRaises(PermissionError):
                r.parse(json.dumps(data))
        with patch.object(r, "actual_roles", return_value={r.SYSTEM}):
            with self.assertRaises(PermissionError):
                r.manage()

    def test_fetch_requires_enabled_admin_or_system_manager(self):
        with patch.object(r, "policy", return_value=self.config):
            for role in r.ORDER:
                with patch.object(r, "actual_roles", return_value={role}):
                    if role in (r.ADMIN, r.SYSTEM):
                        r.require_fetch()
                    else:
                        with self.assertRaises(PermissionError):
                            r.require_fetch()
            self.config["rules"][r.SYSTEM]["view"] = False
            with patch.object(r, "actual_roles", return_value={r.SYSTEM}):
                with self.assertRaises(PermissionError):
                    r.require_fetch()
