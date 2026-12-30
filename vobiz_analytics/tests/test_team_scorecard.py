"""Team totals and permitted rosters use the same pre-filtered report facts."""

from unittest import TestCase

from frappe import _dict

from vobiz_analytics import api, roles


class TestTeamScorecard(TestCase):
    def setUp(self):
        self.out = _dict(groups=_dict())
        self.mappings = [
            _dict(user=f"agent{i}", team="A", sr_medical_department="Clinic") for i in range(26)
        ]
        self.mappings.append(_dict(user="idle", team="B", sr_medical_department="Other"))
        self.records = {}
        for mapping in self.mappings[:26]:
            row = api.scorecard_agent(mapping.user)
            row.update(
                sales=100,
                encounters=3,
                completed=1,
                calls=5,
                lead_calls=3,
                patient_calls=2,
                leads=2,
                patients=1,
            )
            row.counts.update(Order=1, Appointment=1, Followup=1)
            self.records[row.user] = row

    def test_complete_team_includes_agent_beyond_first_page_and_idle_team(self):
        api.team_scorecard(self.out, self.records, self.mappings, roles.ADMIN)
        first, second = self.out.groups.team_summary
        self.assertEqual(len(self.out.rows), 27)
        self.assertEqual(
            (first.team, first.agents, first.sales, first.encounters, first.completed),
            ("A", 26, 2600, 78, 26),
        )
        self.assertEqual(first.counts, {"Order": 26, "Appointment": 26, "Followup": 26})
        self.assertEqual(
            (first.calls, first.lead_calls, first.patient_calls, first.leads, first.patients),
            (130, 78, 52, 52, 26),
        )
        self.assertEqual((second.team, second.agents, second.sales), ("B", 1, 0))

    def test_missing_and_inactive_team_activity_is_separate(self):
        self.records["former"] = api.scorecard_agent("former")
        self.records["former"].sales = 5000
        self.records["former"].team = "Inactive"
        self.records[""] = api.scorecard_agent(None)
        self.records[""].calls = 2
        api.team_scorecard(self.out, self.records, self.mappings, roles.SYSTEM)
        group = self.out.groups.team_summary[-1]
        self.assertEqual((group.team, group.agents, group.sales, group.calls), ("", 1, 5000, 2))
        self.assertEqual(sum(r.sales for r in self.out.groups.team_summary), 7600)

    def test_one_team_has_totals_in_manager_scope(self):
        api.team_scorecard(self.out, self.records, self.mappings, roles.TM, department="Clinic")
        self.assertEqual([g.team for g in self.out.groups.team_summary], ["A"])
        self.assertEqual({r.team for r in self.out.rows}, {"A"})

    def test_agent_and_leader_keep_scoped_agent_rows_without_comparison(self):
        for role in (roles.TL, roles.REPEAT_TL, "Agent", roles.AGENT):
            with self.subTest(role=role):
                api.team_scorecard(self.out, {"agent0": self.records["agent0"]}, self.mappings[:1], role)
                self.assertNotIn("team_summary", self.out.groups)
                self.assertEqual([(r.user, r.team) for r in self.out.rows], [("agent0", "A")])

    def test_empty_scope_does_not_list_another_team(self):
        api.team_scorecard(self.out, {}, [], roles.TM)
        self.assertEqual(self.out.rows, [])
        self.assertEqual(self.out.groups.team_summary, [])

    def test_encounter_comparison_keeps_register_and_counts_matching_creators(self):
        self.out.stats = _dict()
        self.out.rows = ["current page"]
        facts = [
            _dict(created_by_agent=f"agent{i}", sr_encounter_type="Order", state="Completed", qty=1)
            for i in range(26)
        ]
        facts.extend(
            [
                _dict(created_by_agent="agent25", sr_encounter_type="Followup", state="Draft", qty=3),
                _dict(
                    created_by_agent="former", sr_encounter_type="Appointment", state="Completed", qty=2
                ),
            ]
        )
        api.encounter_summary(self.out, facts, by_agent=True, mappings=self.mappings, role=roles.TM)
        self.assertEqual(self.out.rows, ["current page"])
        self.assertEqual(self.out.stats.encounters, 31)
        team, empty, unmapped = self.out.groups.team_summary
        self.assertEqual((empty.team, empty.agents, empty.encounters), ("B", 0, 0))
        self.assertEqual(self.out.groups.scorecard_teams, ["A", "B"])
        self.assertEqual((team.team, team.agents, team.encounters, team.completed), ("A", 26, 29, 26))
        self.assertEqual(team.counts, {"Order": 26, "Followup": 3})
        self.assertEqual((unmapped.team, unmapped.encounters), ("", 2))
        self.assertEqual(len(self.out.groups.by_agent), 27)
        first = self.out.groups.by_agent[0]
        self.assertEqual(
            (first.user, first.team, first.encounters, first.completed), ("agent25", "A", 4, 1)
        )

    def test_encounter_leader_only_sees_matching_agents_without_team_comparison(self):
        self.out.stats = _dict()
        facts = [_dict(created_by_agent="agent2", sr_encounter_type="Followup", state="Draft", qty=1)]
        api.encounter_summary(self.out, facts, by_agent=True, mappings=self.mappings, role=roles.TL)
        self.assertNotIn("team_summary", self.out.groups)
        self.assertEqual([(r.user, r.team) for r in self.out.groups.by_agent], [("agent2", "A")])

    def test_encounter_teams_without_matching_sales_stay_within_department(self):
        self.out.stats = _dict()
        api.encounter_summary(
            self.out, [], by_agent=True, mappings=self.mappings, role=roles.SYSTEM, department="Clinic"
        )
        self.assertEqual(self.out.groups.scorecard_teams, ["A"])
        self.assertEqual([(g.team, g.encounters) for g in self.out.groups.team_summary], [("A", 0)])
        self.assertEqual(self.out.groups.by_agent, [])
