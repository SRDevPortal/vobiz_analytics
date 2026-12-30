"""Vobiz Analytics permissions. Reporting relationships come from current assignments."""

from collections import defaultdict
import json

import frappe

SETTINGS = "SRIAAS Role Permission Settings"
FIELD = "custom_vobiz_analytics_policy"
ADMIN = "Administrator"
SYSTEM = "System Manager"
ANALYTICS_MANAGER = "Vobiz Analytics System Manager"
ANALYTICS_SETTINGS = "Vobiz Analytics Settings"
TEAM_HISTORY = "Vobiz Analytics Team History"
TM = "Team Manager"
TL = "Team Leader"
REPEAT_TL = "Repeat TL"
AGENT = "Vobiz Agent"
REPEAT = "Repeat Agent"
ORDER = (ADMIN, SYSTEM, TM, TL, REPEAT_TL, AGENT, REPEAT)
ALIASES = {**{k: k for k in ORDER}, "Admin": ADMIN, "TM": TM, "TL": TL, "Agent": AGENT}
# Dashboard levels combine only users who pass the underlying role and assignment checks.
FILTER_LEVEL = {
    ADMIN: ADMIN,
    SYSTEM: SYSTEM,
    TM: TM,
    TL: TL,
    REPEAT_TL: TL,
    AGENT: "Agent",
    REPEAT: "Agent",
}
FILTER_ORDER = tuple(dict.fromkeys(FILTER_LEVEL[role] for role in ORDER))
BRANCH = {TL: AGENT, REPEAT_TL: REPEAT}
MAX_SCOPE = {
    ADMIN: "All",
    SYSTEM: "All",
    TM: "Managed Teams",
    TL: "Assigned Teams",
    REPEAT_TL: "Assigned Teams",
    AGENT: "Self",
    REPEAT: "Self",
}
CHILDREN = {
    ADMIN: ORDER[1:],
    SYSTEM: ORDER[2:],
    TM: ORDER[3:],
    TL: (AGENT, REPEAT),
    REPEAT_TL: (AGENT, REPEAT),
}
ACTIONS = ("view", "details", "recordings", "numbers", "export")


def deny():
    frappe.throw("This selection is outside your Vobiz Analytics access.", frappe.PermissionError)


def defaults():
    return {
        "rules": {
            name: dict(
                view=True,
                scope=MAX_SCOPE[name],
                details=name not in (AGENT, REPEAT),
                recordings=False,
                numbers=False,
                export=False,
            )
            for name in ORDER
        },
        "managers": {},
        "leaders": {},
    }


def scope_options(name):
    return (
        ["Self"]
        if MAX_SCOPE[name] == "Self"
        else (["All"] if name == ADMIN else ["Self", MAX_SCOPE[name]])
    )


def parse(raw):
    if not raw:
        return defaults()
    try:
        data = json.loads(raw)
        if (
            set(data) - {"mappings", "leaders"} != {"rules", "managers"}
            or set(data["rules"]) != set(ORDER)
            or not isinstance(data["managers"], dict)
            or not isinstance(data.get("leaders", {}), dict)
        ):
            deny()
        if "mappings" in data:
            check_mappings(data["mappings"])
        for name, row in data["rules"].items():
            if not isinstance(row, dict):
                deny()
            # Drop the retired field from older saved policies and open settings forms.
            row.pop("sales_access", None)
            if (
                set(row) != {*ACTIONS, "scope"}
                or row["scope"] not in scope_options(name)
                or any(type(row[key]) is not bool for key in ACTIONS)
            ):
                deny()
            if name == ADMIN and not (row["view"] and row["details"]):
                deny()
            if not row["details"] and (row["recordings"] or row["numbers"]):
                deny()
        if any(
            not isinstance(k, str) or not isinstance(v, str) or not k or not v
            for k, v in data["managers"].items()
        ):
            deny()
        # An absent entry inherits Team.team_lead. Explicit null means unassigned.
        for team, uid in data.get("leaders", {}).items():
            if (
                not isinstance(team, str)
                or not team.strip()
                or (uid is not None and (not isinstance(uid, str) or not uid.strip()))
            ):
                deny()
        return data
    except (KeyError, ValueError, TypeError):
        deny()


def policy():
    return parse(frappe.db.get_single_value(SETTINGS, FIELD, cache=False))


FIXED = {ADMIN: ADMIN, "Admin": ADMIN, SYSTEM: SYSTEM, ANALYTICS_MANAGER: SYSTEM}
MAPPABLE = (TM, TL, REPEAT_TL, AGENT, REPEAT)
RESERVED = {*FIXED, TEAM_HISTORY, "Guest", "All", "Desk User", "System User", "Website User"}
DEFAULT_MAP = {name: role for name, role in ALIASES.items() if name not in FIXED}


def check_mappings(values, allowed=MAPPABLE):
    if not isinstance(values, dict) or any(
        not isinstance(name, str) or not name.strip() or name in RESERVED or role not in allowed
        for name, role in values.items()
    ):
        frappe.throw("Choose an eligible Frappe role and an analytics permission row.")


def role_map(config=None):
    if config is None:
        config = policy()
    return {**FIXED, **config.get("mappings", DEFAULT_MAP)}


def migrate_role_mappings():
    """Move an explicit old role selection, including {}, before removing its field."""
    rows = frappe.db.sql(
        "select value from `tabSingles` where doctype=%s and field='role_mappings'",
        (ANALYTICS_SETTINGS,),
    )
    if not rows or not rows[0][0]:
        return
    config = policy()
    if "mappings" not in config:
        old = json.loads(rows[0][0])
        levels = {TM: TM, TL: TL, "Agent": AGENT}
        check_mappings(old, tuple(levels))
        config["mappings"] = {
            name: name if name in (REPEAT_TL, REPEAT) and FILTER_LEVEL[name] == level else levels[level]
            for name, level in old.items()
        }
        frappe.db.set_single_value(SETTINGS, FIELD, json.dumps(config, sort_keys=True))
    frappe.db.delete("Singles", {"doctype": ANALYTICS_SETTINGS, "field": "role_mappings"})


def actual_roles(aliases=None):
    # User is the authority. A profile name, System User type or an email called admin confers no access.
    if frappe.session.user == ADMIN:
        return {ADMIN}
    aliases = aliases or role_map()
    return {
        aliases[r]
        for (r,) in frappe.db.sql(
            """
        select h.role from `tabHas Role` h join `tabRole` r on r.name=h.role and r.disabled=0 and r.desk_access=1
        join `tabUser` u on u.name=h.parent and u.enabled=1 and u.user_type='System User'
        where h.parenttype='User' and h.parentfield='roles' and h.parent=%s and h.role in %s""",
            (frappe.session.user, tuple(aliases)),
        )
        if r in aliases
    }


def can_fetch():
    policy_rows = policy()["rules"]
    return any(policy_rows[k]["view"] for k in actual_roles() & {ADMIN, SYSTEM})


def require_fetch(selected=""):
    if selected not in ("", SYSTEM) or not can_fetch():
        deny()


def directory(aliases=None, *, include_administrator=False):
    aliases = aliases or role_map()
    membership = defaultdict(set)
    names = {}
    for user, full, role in frappe.db.sql(
        """
        select u.name,u.full_name,h.role from `tabHas Role` h
        join `tabRole` r on r.name=h.role and r.disabled=0 and r.desk_access=1
        join `tabUser` u on u.name=h.parent and u.enabled=1 and u.user_type='System User'
        where h.parenttype='User' and h.parentfield='roles' and h.role in %s
        and u.name != 'Guest'""",
        (tuple(aliases),),
    ):
        if user == ADMIN:
            if not include_administrator:
                continue
            membership[user].add(ADMIN)
        if role in aliases:
            membership[user].add(aliases[role])
            names[user] = full
    return membership, names


def assignment_directory():
    # Match the actual User roles, independent of dashboard aliases and role precedence.
    return directory({TM: TM, TL: TL, REPEAT_TL: REPEAT_TL}, include_administrator=True)


def roster():
    rows = frappe.db.sql(
        """select m.user,m.team,m.team_leader,m.sr_medical_department,m.sr_medical_departments,m.pipeline,
               u.full_name,tu.is_active as membership_active
        from `tabVobiz User Mapping` m
        left join `tabUser` u on u.name=m.user
        left join `tabTeam User` tu on tu.parenttype='Team' and tu.parent=m.team and tu.user=m.user
        where m.enabled=1 and ifnull(m.user,'')!='' limit 2001""",
        as_dict=True,
    )
    if len(rows) > 2000:
        frappe.throw("Too many Vobiz mappings for this report.")
    return {m.user: m for m in rows}


def active_teams():
    return dict(frappe.db.sql("select name,team_lead from `tabTeam` where is_active=1"))


def eligible_leader(assigned):
    return bool(assigned.intersection(BRANCH))


def inactive_team_agents(config, mappings, assigned, teams):
    """Optional read-only history within the signed-in manager's or leader's teams."""
    actor = frappe.session.user
    scopes = {
        role
        for role in assigned & {TM, TL, REPEAT_TL}
        if config["rules"][role]["view"] and config["rules"][role]["scope"] == MAX_SCOPE[role]
    }
    if not scopes or TEAM_HISTORY not in frappe.get_roles():
        return set()
    allowed_teams = set()
    if TM in scopes:
        allowed_teams.update(team for team, manager in config["managers"].items() if manager == actor)
    if scopes.intersection(BRANCH):
        overrides = config.get("leaders", {})
        allowed_teams.update(
            team for team, default in teams.items() if overrides.get(team, default) == actor
        )
    candidates = tuple(
        uid
        for uid, m in mappings.items()
        if m.team in allowed_teams and m.membership_active == 1 and uid not in (ADMIN, "Guest", actor)
    )
    if not candidates:
        return set()
    # A disabled, role-less account can still have an active agent mapping and Team User.
    # Never reinterpret an enabled account or a retained privileged role as an agent.
    return {
        uid
        for (uid,) in frappe.db.sql(
            """select u.name from `tabUser` u where u.enabled=0 and u.user_type='System User'
               and u.name in %s and not exists (
                  select 1 from `tabHas Role` h where h.parenttype='User' and h.parent=u.name
               )""",
            (candidates,),
        )
    }


class Access:
    def __init__(
        self,
        actor,
        assigned,
        config,
        members,
        mappings,
        teams,
        names=None,
        dimensions=None,
        fetch_allowed=True,
        inactive_agents=frozenset(),
    ):
        self.inactive_agents = inactive_agents
        self.fetch_allowed = fetch_allowed
        self.dimensions = dimensions
        self.config = config
        self._levels = {}
        self.actor = actor
        self.members = members
        self.names = names or {}
        self.mappings = mappings
        self.team_defaults = teams
        overrides = config.get("leaders", {})
        self.teams = {}
        for team, default in teams.items():
            if team not in overrides:
                self.teams[team] = default
                continue
            uid = overrides[team]
            # Revoked assignments must neither grant access nor restore the old lead.
            self.teams[team] = uid if uid and eligible_leader(members.get(uid, set())) else None
        self.own = [r for r in ORDER if r in assigned and config["rules"][r]["view"]]
        if not self.own:
            deny()
        self.selectable = set()
        for role in self.own:
            self._add_selectable_children(role)
        self.current = None
        self.grants = {k: set() for k in ACTIONS}
        self.groups = defaultdict(set)
        for role in self.own:
            rule = config["rules"][role]
            permitted = self.assigned_users(actor, role, rule["scope"])
            if permitted is not None and not permitted:
                continue
            self.current = self.current or role
            for key in ACTIONS:
                if not rule[key] or self.grants[key] is None:
                    continue
                if permitted is None:
                    self.grants[key] = None
                else:
                    # Archived agents contribute reports only. No call details or export grants.
                    self.grants[key].update(
                        permitted if key == "view" else permitted - self.inactive_agents
                    )
            for child in CHILDREN.get(role, ()):
                if not config["rules"][child]["view"]:
                    continue
                for uid, roles in (
                    members.items()
                    if permitted is None
                    else ((u, members.get(u, set())) for u in permitted)
                ):
                    if uid == actor or child not in roles or ADMIN in roles:
                        continue
                    if role != ADMIN and roles.difference(CHILDREN.get(role, ())):
                        continue
                    if child in (AGENT, REPEAT) and uid not in mappings and permitted is not None:
                        continue
                    self.groups[FILTER_LEVEL[child]].add(uid)
        self.users = self.grants["view"]
        if self.users == set():
            deny()
        if dimensions:
            self.mappings = dimensions.roster(mappings, self.users)
            self.teams = {
                m.team: self.teams[m.team] for m in self.mappings.values() if m.team in self.teams
            }
            for grant in self.grants.values():
                if grant is not None:
                    grant.intersection_update(self.mappings)

    def _add_selectable_children(self, role):
        for child in CHILDREN.get(role, ()):
            if not self.config["rules"][child]["view"]:
                continue
            self.selectable.add(FILTER_LEVEL[child])
            self._add_selectable_children(child)

    def assigned_users(self, actor, role, scope):
        if scope == "All":
            return None
        users = {actor} if actor in self.mappings else set()
        if scope == "Self":
            return users
        assigned = False
        for team, leader in self.teams.items():
            if not leader:
                continue
            if role == TM:
                if self.config["managers"].get(team) != actor:
                    continue
                leader_roles = self.members.get(leader, set())
                if not eligible_leader(leader_roles):
                    continue
                # A dual-role leader can lead the team without becoming a manager's subordinate.
                if not leader_roles.intersection((ADMIN, SYSTEM, TM)):
                    users.add(leader)
            elif role not in BRANCH or leader != actor:
                continue
            assigned = True
            # The assignment determines the team. Both mapped agent roles
            # belong to the Agent level, regardless of sales motion.
            valid = {r for r in (AGENT, REPEAT) if self.config["rules"][r]["view"]}
            for uid, m in self.mappings.items():
                if (
                    m.team != team
                    # A local override can replace the original team lead without
                    # rewriting Vobiz User Mapping. Other conflicting leads stay excluded.
                    or (m.team_leader and m.team_leader not in (leader, self.team_defaults[team]))
                    or m.get("membership_active") == 0
                ):
                    continue
                roles = self.members.get(uid, set())
                if (
                    actor == self.actor
                    and uid in self.inactive_agents
                    and not roles
                    and m.membership_active == 1
                    and valid == {AGENT, REPEAT}
                ):
                    users.add(uid)
                if roles & valid and not roles.intersection((ADMIN, SYSTEM, TM, TL, REPEAT_TL)):
                    users.add(uid)
        return users if assigned else set()

    def level_grants(self, selected):
        """Combine assignments for this level, capped by the signed-in user's own grants."""
        if not selected:
            return self.grants
        if selected not in self.selectable:
            deny()
        if selected in self._levels:
            return self._levels[selected]
        grants = {key: set() for key in ACTIONS}
        for uid in self.groups[selected]:
            for role in self.members.get(uid, ()):
                if FILTER_LEVEL.get(role) != selected:
                    continue
                rule = self.config["rules"][role]
                if not rule["view"]:
                    continue
                people = self.assigned_users(uid, role, rule["scope"])
                if role in BRANCH and rule["scope"] == "Assigned Teams" and uid in self.teams.values():
                    # A team can have a designated leader without a calling-agent mapping.
                    people.add(uid)
                for key in ACTIONS:
                    if not rule[key] or grants[key] is None:
                        continue
                    if people is None:
                        grants[key] = None
                    else:
                        grants[key].update(people)
        for key, ceiling in self.grants.items():
            if ceiling is not None:
                grants[key] = ceiling if grants[key] is None else grants[key] & ceiling
        self._levels[selected] = grants
        return grants

    def allows(self, key, users, selected=""):
        grant = self.level_grants(selected)[key]
        return grant is None or bool(users and users.issubset(grant))

    def narrow(self, selected="", agent="", team="", department="", motion=""):
        if self.dimensions:
            self.dimensions.check(department=department)
        users = self.level_grants(selected)["view"]
        if users is not None:
            users = set(users)
        # Sales type belongs to the encounter. Every permitted team can handle both types.
        if motion not in (None, "", "All", "Fresh", "Repeat"):
            deny()
        if team:
            if team not in self.teams:
                deny()
            users = {
                uid
                for uid, m in self.mappings.items()
                if m.team == team and (users is None or uid in users)
            }
            if not users:
                deny()
        if agent:
            if (
                users is not None
                and agent not in users
                or users is None
                and agent not in self.mappings
                and (self.dimensions or agent not in self.members)
            ):
                deny()
            users = {agent}
        if (
            department
            and not (self.dimensions and self.dimensions.departments)
            and users is not None
            and not any(
                self.mappings[u].sr_medical_department == department for u in users if u in self.mappings
            )
        ):
            deny()
        return users

    def menu(self, selected):
        return dict(
            current_role=FILTER_LEVEL[self.current],
            selected_role=selected,
            # Role choices come from the signed-in role hierarchy. Empty
            # assignment groups remain selectable and simply return no rows.
            roles=[k for k in FILTER_ORDER if k in self.selectable],
            can_fetch=self.current in (ADMIN, SYSTEM) and selected in ("", SYSTEM) and self.fetch_allowed,
            dimension_restricted=bool(self.dimensions),
            restricted=self.level_grants(selected)["view"] is not None,
        )

    def unmapped_leaders(self, users):
        # Assignment grants access to these leaders, without inventing an agent mapping.
        if users is None:
            return []
        leaders = users.intersection(self.teams.values()).difference(self.mappings)
        return [
            frappe._dict(user=uid, full_name=self.names.get(uid) or uid)
            for uid in sorted(leaders)
            if self.members.get(uid, set()).intersection(BRANCH)
        ]

    def filters(self, users):
        result = []
        for uid, m in self.mappings.items():
            if users is not None and uid not in users:
                continue
            row = frappe._dict(
                {k: m.get(k) for k in ("user", "team", "full_name", "sr_medical_department", "pipeline")}
            )
            if self.dimensions and self.dimensions.departments:
                row.departments = (m.sr_medical_departments or "").splitlines()
            if row.team not in self.teams:
                row.team = None
            result.append(row)
        return sorted(result, key=lambda m: (m.full_name or m.user).lower())


def resolve():
    from .visibility import Dimensions

    config = policy()
    aliases = role_map(config)
    assigned = actual_roles(aliases)
    if not assigned:
        deny()
    members, names = directory(aliases, include_administrator=ADMIN in config.get("leaders", {}).values())
    mappings = roster()
    teams = active_teams()
    return Access(
        frappe.session.user,
        assigned,
        config,
        members,
        mappings,
        teams,
        names,
        Dimensions.current(),
        frappe.session.user == ADMIN or SYSTEM in frappe.get_roles(),
        inactive_agents=inactive_team_agents(config, mappings, assigned, teams),
    )


def manage():
    if ADMIN not in actual_roles() or not frappe.has_permission(SETTINGS, "write"):
        deny()


@frappe.whitelist()
def editor():
    manage()
    config = policy()
    members, names = assignment_directory()

    def options(*roles):
        users = (uid for uid in members if members[uid].intersection(roles))
        return [
            dict(user=uid, full_name=names[uid] or uid, roles=[r for r in roles if r in members[uid]])
            for uid in sorted(users, key=lambda uid: ((names[uid] or uid).casefold(), uid))
        ]

    teams = active_teams()
    return dict(
        policy=config,
        roles=list(ORDER),
        scopes={r: scope_options(r) for r in ORDER},
        teams=sorted(teams),
        team_leads=teams,
        leaders=options(TL, REPEAT_TL),
        managers=options(TM),
    )


def validate_settings(doc, method=None):
    old = frappe.db.get_single_value(SETTINGS, FIELD, cache=False)
    value = doc.get(FIELD)
    if (old or "") == (value or ""):
        return
    manage()
    previous = parse(old)
    config = parse(value)
    # Keep pre-existing role associations intact when editing scopes or teams.
    if "mappings" in config and config["mappings"] != previous.get("mappings"):
        frappe.throw("Role assignments cannot be changed here. Reload the permission settings.")
    if "mappings" in previous:
        config["mappings"] = previous["mappings"]
    members, _ = assignment_directory()
    # Keep previously valid alias assignments editable without offering them as new choices.
    legacy = None

    def valid_assignment(field, team, uid, role):
        nonlocal legacy
        required = {TM} if role == TM else set(BRANCH)
        if members.get(uid, set()) & required:
            return True
        if previous.get(field, {}).get(team) != uid:
            return False
        if legacy is None:
            legacy, _ = directory(role_map(config))
        return bool(legacy.get(uid, set()) & required)

    teams = active_teams()
    for team, uid in config["managers"].items():
        if team not in teams or not valid_assignment("managers", team, uid, TM):
            frappe.throw("Choose an active team and an enabled Team Manager.")
    if "leaders" in previous:
        config.setdefault("leaders", previous["leaders"])
    for team, uid in config.get("leaders", {}).items():
        if team not in teams or (uid is not None and not valid_assignment("leaders", team, uid, TL)):
            frappe.throw("Choose an active team and an enabled Team Leader or Repeat TL.")
    doc.set(FIELD, json.dumps(config, sort_keys=True, separators=(",", ":")))
