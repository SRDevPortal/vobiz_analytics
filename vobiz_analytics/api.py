"""On-demand, session-scoped queries. No analytics tables, sync jobs or provider calls."""

import json
import re
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

import frappe
from frappe.model import get_permitted_fields as native_fields
from frappe.utils import now_datetime, getdate, get_first_day, cint
from vobiz_click_to_call.api import console

from . import roles, targets, visibility
from .install import MAPPING

PE = "Patient Encounter"
LEAD = "CRM Lead"
CALL = "Vobiz Call Log"
SHIP = "Shipment Tracking Shipment"
PATIENT = "Patient"
TYPES = [PE, LEAD, CALL, SHIP, MAPPING, PATIENT]
SIZE = 25
REGISTER_PAGE_SIZES = dict.fromkeys(
    ("encounters", "sales", "shipping", "leads", "patients", "activity"), 10
)
MAX_AGENTS = 2000
USER_FIELD = {
    PE: "created_by_agent",
    CALL: "user",
    LEAD: "lead_owner",
    MAPPING: "user",
    PATIENT: "created_by_agent",
}
VIEWS = {
    "overview": [],
    "sales": [PE],
    "encounters": [PE],
    "shipping": [PE, SHIP],
    "leads": [LEAD],
    "activity": [CALL],
    "agents": [MAPPING],
    "targets": [MAPPING, PE],
    "patients": [PATIENT],
}


def deny():
    frappe.throw("You do not have access to this report or selection.", frappe.PermissionError)


def read_allowed(dt):
    return visibility.manager_read(dt) or bool(frappe.has_permission(dt, "read"))


def get_permitted_fields(dt, parenttype=None, permission_type="read"):
    if visibility.manager_read(parenttype or dt) and permission_type == "read":
        meta = frappe.get_meta(dt)
        return [col for col in meta.get_valid_columns()
                if not meta.get_field(col) or not meta.get_field(col).permlevel]
    return native_fields(dt, parenttype=parenttype, permission_type=permission_type)


def check_session():
    if not console.ANALYTICS_API_ENABLED or frappe.conf.get("disable_vobiz_analytics_api"):
        deny()
    if (
        frappe.session.user in ("Guest", "", None)
        or "Desk User" not in frappe.get_roles()
        and frappe.session.user != "Administrator"
    ):
        deny()
    if not frappe.get_doc("Page", "vobiz-agent-analytics").is_permitted():
        deny()


def scope():
    return roles.resolve()


def require_fields(dt, fields, parent=None):
    permitted = set(get_permitted_fields(dt, parenttype=parent, permission_type="read"))
    # Table fields are excluded from SQL column permissions. Check their own permlevel.
    for field in set(fields) - permitted:
        meta = frappe.get_meta(dt)
        df = meta.get_field(field)
        if not df or df.fieldtype != "Table" or (df.permlevel not in meta.get_permlevel_access("read") and not (visibility.manager_read(dt) and not df.permlevel)):
            deny()


def compiled(dt, fields, filters=None):
    # Frappe applies role, owner, user-permission, sharing and custom list conditions
    # before a server-selected aggregate or limited register is added.
    if not read_allowed(dt):
        deny()
    fields = fields.split()
    if (
        dt == LEAD
        and "lead_owner" in fields
        and "lead_owner" not in get_permitted_fields(dt, permission_type="read")
    ):
        fields.remove("lead_owner")
    require_fields(dt, fields)
    sql = visibility.listed(
        dt,
        fields=fields,
        filters=filters or [],
        order_by="",
        ignore_ifnull=True,
        limit_start=0,
        limit_page_length=0,
        run=False,
    )
    if not isinstance(sql, str) or not sql.lstrip().lower().startswith("select "):
        deny()
    return sql.strip()


def run(statement, timeout=20):
    try:
        return frappe.db.sql(
            f"SET STATEMENT max_statement_time={int(timeout)} FOR " + statement,
            as_dict=True,
        )
    except Exception as exc:
        if isinstance(exc, frappe.QueryTimeoutError) or exc.args and exc.args[0] == 1969:
            frappe.throw("The report took too long. Choose a shorter period or a specific agent.")
        raise


def text_value(value, limit=180):
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > limit or "\x00" in value:
        frappe.throw("Invalid filter value.")
    return value.strip()


def dates(f):
    today = getdate()
    try:
        start = date.fromisoformat(f.get("from_date") or str(get_first_day(today)))
        end = date.fromisoformat(f.get("to_date") or str(today))
    except (ValueError, TypeError):
        frappe.throw("Choose valid dates.")
    if end < start or (end - start).days >= 366 or end.year >= 9999 or start.year < 1000:
        frappe.throw("Choose an ordered date range of up to 366 days.")
    return start, end


def companies():
    if not read_allowed("Company"):
        # A scoped user may read encounters while HR restricts the Company directory.
        # Only offer company links already visible on the user's permitted rows.
        permitted, agents = visibility.encounter_company_scope()
        if not permitted or not read_allowed(PE) or not {"company", "created_by_agent"}.issubset(
            get_permitted_fields(PE)
        ):
            return []
        from erpnext import get_company_currency

        rows = visibility.listed(
            PE, fields=["company"], distinct=True, order_by="company asc",
            filters={"company": ["in", sorted(permitted)], "created_by_agent": ["in", sorted(agents)]},
            limit_page_length=250,
        )
        # A new agent can open an empty shipment register before their first order.
        # Only use a single explicit Patient Encounter company in personal scope.
        if not rows and len(permitted) == 1 and agents == {frappe.session.user} and read_allowed(SHIP):
            rows = [frappe._dict(company=next(iter(permitted)))]
        return [
            frappe._dict(name=row.company, default_currency=get_company_currency(row.company))
            for row in rows if row.company in permitted
        ]
    return visibility.listed(
        "Company",
        fields=["name", "default_currency"],
        order_by="name asc",
        limit_start=0,
        limit_page_length=250,
    )


def scoped_targets(access):
    """A reporting assignment allows targets only for the resolved team or personal roster."""
    return (
        access.current in (roles.TM, roles.TL, roles.REPEAT_TL, roles.AGENT, roles.REPEAT)
        and access.actor == frappe.session.user
        and bool(access.users)
    )


def mapping_rows(users=None, team="", extended=False):
    if not read_allowed(MAPPING) or users == set():
        return []
    filters = {"enabled": 1}
    if users is not None:
        filters["user"] = ["in", sorted(users)]
    if team:
        filters["team"] = team
    fields = ["name", "user", "team", "team_leader", "sr_medical_department", "pipeline"]
    if extended:
        fields += [
            "queue_source",
            "availability_status",
            "accept_calls",
            "last_status_at",
            *targets.COLUMNS,
        ]
    require_fields(MAPPING, fields)
    rows = visibility.listed(
        MAPPING,
        fields=fields,
        filters=filters,
        order_by="user asc",
        limit_start=0,
        limit_page_length=MAX_AGENTS + 1,
    )
    if len(rows) > MAX_AGENTS:
        frappe.throw("Choose a smaller team.")
    return rows


def user_names(users):
    if not users or not read_allowed("User"):
        return {}
    rows = frappe.get_list(
        "User",
        fields=["name", "full_name"],
        filters={"name": ["in", sorted(users)]},
        limit_start=0,
        limit_page_length=MAX_AGENTS,
        order_by="",
    )
    return {r.name: r.full_name for r in rows}


def choices(dt):
    if not read_allowed(dt):
        return []
    return [
        r.name for r in visibility.listed(dt, fields=["name"], order_by="name asc", limit_page_length=250)
    ]


@frappe.whitelist()
def options(role=None, refresh=0, dataset=None):
    check_session()
    if cint(refresh):
        roles.require_fetch(text_value(role))
    from . import eternity

    demo_available = eternity.available()
    selected = text_value(role)
    if dataset == "eternity":
        return eternity.options(selected)
    permissions = scope()
    with visibility.reporting(permissions):
        return _options(permissions, selected, demo_available)


def _options(permissions, selected, demo_available):
    dimensions = permissions.dimensions
    allowed = permissions.narrow(selected)
    access = {dt: read_allowed(dt) for dt in TYPES}
    # Summary access for a mapped personal or team scope does not grant DocType access.
    access[CALL] = access[CALL] or bool(permissions.users)
    mappings = permissions.filters(allowed)
    cos = companies()
    preferred = frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default(
        "company"
    )
    if preferred not in [x.name for x in cos]:
        preferred = cos[0].name if cos else ""
    from . import snapshot
    return dict(
        snapshot=snapshot.status(),
        demo_available=demo_available,
        today=str(getdate()),
        timezone=frappe.utils.get_system_timezone(),
        company=preferred,
        companies=cos,
        **permissions.menu(selected),
        departments=list(dimensions.departments) if dimensions and dimensions.departments
        else choices("Medical Department")
        if allowed is None
        else sorted({m.sr_medical_department for m in mappings if m.sr_medical_department}),
        sources=choices("SR Lead Source") if allowed is None and (access[LEAD] or access[PE]) else [],
        pipelines=list(dimensions.pipelines) if dimensions and dimensions.pipelines and access[LEAD]
        else choices("SR Lead Pipeline") if allowed is None and access[LEAD] else [],
        followups=choices("SR Followup ID") if allowed is None and access[PATIENT] else [],
        sales_types=choices("SR Sales Type") if allowed is None and access[PE] else [],
        mappings=mappings,
        historical=permissions.unmapped_leaders(allowed),
        scope="Filtered by role"
        if selected
        else "All agents"
        if allowed is None
        else "Team"
        if len(allowed) > 1
        else "My activity",
        user=frappe.session.user,
        access=access,
        edit=targets.can_edit()
        and permissions.current in (roles.ADMIN, roles.SYSTEM)
        and selected in ("", roles.SYSTEM),
        views=[
            k for k, docs in VIEWS.items()
            if (cos or PE not in docs)
            and all(access[t] or (k == "targets" and t == MAPPING and scoped_targets(permissions)) for t in docs)
        ],
        earnings=[
            app for app in ["agent_incentives", "wfh_commission"] if app in frappe.get_installed_apps()
        ],
    )


# Shared with DuckDB. Only the current delivery stage/status indicates an open NDR.
NDR_PATTERN = (
    r"(^|[^a-z])(ndr|un[-_ ]?delivered|non[-_ ]?delivery|delivery[-_ ]+(attempt(ed)?|failed|unsuccessful)"
    r"|failed[-_ ]+delivery|re[-_ ]?attempt(ed)?|attempt[-_ ]+failed)([^a-z]|$)"
)
CANCELLED_PATTERN = r"(^|[^a-z])cancell?ed([^a-z]|$)"
SHIPMENT_SALES = ("In transit", "RTO", "Delivered", "Lost", "Cancelled")
SHIPMENT_SALES_FILTERS = {f"{state} sales": state for state in SHIPMENT_SALES}
ORDER_VALUE_SQL = """(select sum(i.sr_item_qty*i.sr_item_rate) from `tabSR Order Item` i
          where i.parent=e.name and i.parenttype='Patient Encounter' and i.parentfield='sr_pe_order_items')"""
SALES_KINDS = ("Order", "Appointment")
ENCOUNTER_KINDS = (*SALES_KINDS, "Followup")
COUNT_VIEWS = ("overview", "encounters")
STATE_SQL = """case when docstatus=0 then 'Draft' when docstatus=2 then 'Cancelled'
              when docstatus=1 and status='Completed' then 'Completed'
              else coalesce(nullif(status,''),'Submitted') end"""


def shipment_cancelled(shipment):
    text = f"{shipment.normalized_status} {shipment.shipkia_status} {shipment.shipkia_stage}"
    return bool(re.search(CANCELLED_PATTERN, text.lower()))


def current_shipment(history):
    """Keep one current leg. Only show a cancellation when no active leg remains."""
    replaced = {x.replaces_shipment for x in history if x.replaces_shipment}
    return max(
        (x for x in history if x.name not in replaced),
        key=lambda x: (not shipment_cancelled(x), x.creation, x.name),
        default=frappe._dict(),
    )


def shipment_position(place, shipment):
    labels = [
        (value or "").strip().lower()
        for value in (shipment.normalized_status, shipment.shipkia_status, shipment.shipkia_stage)
    ]
    text = " ".join(labels)
    if place == "OPD" or "demo" in text:
        return "Excluded", False
    # The courier can cancel before assigning a tracking number.
    if shipment_cancelled(shipment):
        return "Cancelled", False
    if not shipment.shipkia_awb_number or "not dispatched" in text:
        return "Excluded", False
    if "rto" in text or "return to origin" in text:
        return "RTO", False
    if "lost" in text:
        return "Lost", False
    if "delivered" in labels:
        return "Delivered", False
    if re.search(NDR_PATTERN, text):
        return "In transit", True
    if labels[0] in ("in transit", "out for delivery", "dispatched", "shipped"):
        return "In transit", False
    return "Unknown", False


def shipment_sales(groups, rows):
    """Each row represents one encounter after replacement, return and dispatch checks."""
    result = {state: dict(amount=0, completed=0) for state in SHIPMENT_SALES}
    groups.ndr_sales = dict(amount=0, completed=0)
    for row in rows:
        bucket = result.get(row["state"])
        if bucket is not None and row["encounter_state"] == "Completed":
            bucket["amount"] += row["sales"] or 0
            bucket["completed"] += 1
            if row["ndr"]:
                groups.ndr_sales["amount"] += row["sales"] or 0
                groups.ndr_sales["completed"] += 1
    groups.shipment_sales = result


def followup_counts(rows, field):
    """Combine empty status values without losing patients from the denominator."""
    counts = Counter()
    for row in rows:
        counts[(row.state or "").strip() or "No status"] += row[field]
    return dict(counts)


def set_register_total(out, view, status):
    """Reuse first-page aggregates after permissions and register filters, before pagination."""
    if view == "overview" or (view == "activity" and not out.call_details):
        return
    stats, groups = out.stats, out.groups
    if not out.more:
        total = len(out.rows)
    elif view == "sales":
        if status in ("Priced", "Unpriced", "Conflicts"):
            total = stats[status.lower()]
        elif status:
            total = groups.status.get(status, 0)
        else:
            total = stats.encounters
    elif view == "shipping":
        if status in SHIPMENT_SALES_FILTERS:
            total = groups.shipment_sales[SHIPMENT_SALES_FILTERS[status]]["completed"]
        elif status == "NDR attempts":
            total = stats.ndr
        else:
            total = groups.shipping.get(status, 0) if status else sum(groups.shipping.values())
    elif view == "activity":
        if stats.calls is None:
            return
        total = stats.get(status, 0) if status else stats.calls
    elif view == "agents":
        total = groups.availability.get(status, 0) if status else sum(groups.availability.values())
    elif view == "targets":
        total = stats.mapped
    else:
        total = stats[view]
    out.total_entries = int(total)


def encounter_summary(out, rows, by_agent=False, mappings=(), role="", department=""):
    """Use the same type and document-state counts for the overview and register."""
    types = {kind: Counter() for kind in ENCOUNTER_KINDS}
    agents = {}
    for r in rows:
        types[r.sr_encounter_type][r.state] += r.qty
        if by_agent:
            uid = r.created_by_agent or ""
            if uid not in agents:
                agents[uid] = scorecard_agent(uid)
            row = agents[uid]
            row.counts[r.sr_encounter_type] += r.qty
            row.encounters += r.qty
            if r.state == "Completed":
                row.completed += r.qty
    out.groups.by_type = types
    out.groups.status = sum(types.values(), Counter())
    out.stats.update(
        encounters=sum(out.groups.status.values()),
        completed=out.groups.status["Completed"],
        draft=out.groups.status["Draft"],
    )
    if by_agent:
        if len(agents) > MAX_AGENTS:
            frappe.throw("Choose a team to reduce the number of agents.")
        # Keep the register page separate from the full set of matching creators.
        out.groups.by_agent = scorecard_rows(out.groups, agents, mappings, role, department)


def overview_calls(stats, rows):
    """Count each call log once in its reference queue."""
    stats.update(lead_calls=0, patient_calls=0, lead_connected=0, patient_connected=0)
    for row in rows:
        for key in ("lead_calls", "patient_calls", "lead_connected", "patient_connected"):
            stats[key] += int(row[key] or 0)
    stats.calls = stats.lead_calls + stats.patient_calls
    stats.connected = stats.lead_connected + stats.patient_connected


def scorecard_agent(user):
    return frappe._dict(
        user=user,
        encounters=0,
        sales=0,
        completed=0,
        leads=0,
        patients=0,
        calls=0,
        lead_calls=0,
        patient_calls=0,
        counts=Counter(),
    )


def team_scorecard(out, records, mappings, role, department=""):
    """Group only the authorised roster and facts. Never discard activity without a current team."""
    for mapping in mappings:
        if (
            mapping.team
            and mapping.user not in records
            and (not department or mapping.sr_medical_department == department)
        ):
            records[mapping.user] = scorecard_agent(mapping.user)
    out.rows = scorecard_rows(out.groups, records, mappings, role, department)


def scorecard_rows(output, records, mappings, role, department):
    """Attach current teams and compare only within the permitted role scope."""
    roster = {m.user: m for m in mappings if m.team}
    groups = {}
    compare = role in (roles.ADMIN, roles.SYSTEM, roles.TM)

    def team_row(team):
        if team not in groups:
            group = scorecard_agent(None)
            group.team = team
            group.agents = 0
            groups[team] = group
        return groups[team]

    # Keep teams available even when a sales type has no matching encounters.
    eligible = {
        m.team for m in roster.values() if not department or m.sr_medical_department == department
    }
    if compare:
        for team in eligible:
            team_row(team)
    for uid, row in records.items():
        mapping = roster.get(uid)
        row.team = mapping.team if mapping else ""
        if not compare:
            continue
        group = team_row(row.team)
        group.agents += int(bool(uid))
        for key in (
            "sales",
            "encounters",
            "completed",
            "leads",
            "patients",
            "calls",
            "lead_calls",
            "patient_calls",
        ):
            group[key] += row[key] or 0
        group.counts.update(row.counts)

    def rank(row):
        return (
            -row.sales,
            -row.encounters,
            -row.calls,
            -row.leads,
            -row.patients,
            row.user or row.team or "",
        )

    output.scorecard_teams = sorted(eligible.union(row.team for row in records.values() if row.team))
    if compare:
        output.team_summary = sorted(groups.values(), key=lambda r: (not r.team, rank(r)))
    return sorted(records.values(), key=rank)


class Report:
    daily_cache = None

    def __init__(self, filters, offset, export, *, permissions=None):
        self.f = f = frappe._dict(
            {k: text_value(v, 1024 if k == "after" else 180) for k, v in filters.items()}
        )
        if f.motion not in (None, "", "All", "Fresh", "Repeat"):
            frappe.throw("Choose All, Fresh or Repeat.")
        if f.motion in ("Fresh", "Repeat"):
            f.sales_type = f.motion
        self.start, self.end = dates(f)
        self.stop = self.end + timedelta(days=1)
        self.offset = max(0, cint(offset))
        self.export = bool(cint(export))
        self.limit = 500 if self.export else SIZE
        self.summary = not self.offset and not self.export
        self.permissions = permissions or scope()
        if self.permissions.dimensions:
            self.permissions.dimensions.check(f.pipeline, f.department)
        self.selected_role = f.role or ""
        self.users = self.permissions.narrow(f.role, f.agent, f.team, f.department, motion=f.motion)
        self.company = f.company
        self.dispatch_ids = None
        self.out = frappe._dict(
            rows=[],
            more=False,
            stats=frappe._dict(),
            groups=frappe._dict(),
        )

    def require_company(self):
        co = next((c for c in companies() if c.name == self.company), None)
        if not co:
            deny()
        self.out.currency = co.default_currency

    def department_users(self):
        return {
            m.user
            for m in self.permissions.filters(self.users)
            if m.sr_medical_department == self.f.department or self.f.department in (m.departments or [])
        }

    def base(self, dt, fields, filters=None, dated=True, *, sales_only=False):
        if self.export and not frappe.has_permission(dt, "export"):
            deny()
        criteria = list(filters or [])
        if dated:
            col = "encounter_date" if dt == PE else "creation"
            criteria.extend([[col, ">=", str(self.start)], [col, "<", str(self.stop)]])
        if dt == PE:
            criteria.append(["company", "=", self.company])
            counting = self.view in COUNT_VIEWS and not sales_only
            kinds = ENCOUNTER_KINDS if counting else SALES_KINDS
            require_fields(PE, ["sr_encounter_type"])
            if self.f.kind and self.f.kind not in kinds:
                frappe.throw("Choose an encounter type available in this report.")
            criteria.append(["sr_encounter_type", "in", list(kinds)])
            if counting and self.f.sales_type:
                fields = " ".join(dict.fromkeys([*fields.split(), "sr_encounter_type", "sr_sales_type"]))
            for arg, col in [
                ("sales_type", "sr_sales_type"),
                ("origin", "sr_encounter_source"),
                ("place", "sr_encounter_place"),
                ("kind", "sr_encounter_type"),
            ]:
                if arg == "sales_type" and counting:
                    continue
                if self.f.get(arg):
                    require_fields(PE, [col])
                    criteria.append([col, "=", self.f[arg]])
            if self.f.department:
                require_fields(PE, ["sr_pe_deptt", "medical_department"])
                if "sr_pe_deptt" not in fields.split():
                    fields += " sr_pe_deptt medical_department"
            if self.f.followup:
                if self.export and not frappe.has_permission(PATIENT, "export"):
                    deny()
                require_fields(PE, ["patient"])
                if "patient" not in fields.split():
                    fields += " patient"
        if dt == PATIENT and self.f.department:
            require_fields(PATIENT, ["sr_medical_department"])
            criteria.append(["sr_medical_department", "=", self.f.department])
        if dt == LEAD and self.view == "overview":
            for k, col in [("source", "source"), ("pipeline", "sr_lead_pipeline")]:
                if self.f.get(k):
                    require_fields(LEAD, [col])
                    criteria.append([col, "=", self.f[k]])
        users = self.users
        # Keep Overview drill-downs aligned with the lead and activity reports.
        if (
            self.view == "overview"
            and self.f.department
            and (
                dt == LEAD
                or (dt == PE and sales_only and self.f.motion == "Fresh")
                or (dt == CALL and self.f.motion not in ("Fresh", "Repeat"))
            )
        ):
            users = self.department_users()
        if users is not None and dt in USER_FIELD:
            if users:
                criteria.append([USER_FIELD[dt], "in", sorted(users)])
            else:
                criteria.append(["name", "is", "not set"])
        if self.f.record and not self.overview and dt == VIEWS[self.view][0]:
            criteria.append(["name", "=", self.f.record])
        if dt == PE and self.dispatch_ids is not None:
            criteria.append(["name", "in", self.dispatch_ids or [""]])
        sql = compiled(dt, fields, criteria)
        if dt == PE:
            if counting and self.f.sales_type:
                # Keep the exception inside the already permission-scoped query.
                sales_type = frappe.db.escape(self.f.sales_type, percent=False)
                sql = f"select e.* from ({sql}) e where (e.sr_encounter_type='Followup' or e.sr_sales_type={sales_type})"
            if self.f.department:
                dept = frappe.db.escape(self.f.department, percent=False)
                sql = f"select e.* from ({sql}) e where coalesce(nullif(e.sr_pe_deptt,''),e.medical_department)={dept}"
            if self.f.followup:
                patients = self.base(
                    PATIENT,
                    "name sr_followup_id",
                    [["sr_followup_id", "=", self.f.followup]],
                    dated=False,
                )
                sql = f"select e.* from ({sql}) e join ({patients}) visible on visible.name=e.patient"
        if users == set():
            return f"select empty_scope.* from ({sql}) empty_scope where 1=0"
        return sql

    def page(self, sql, order):
        # Only server-owned order expressions are accepted. The last field is always name.
        keys = [x.split() for x in order.split(",")]
        if self.offset:
            try:
                cursor = json.loads(self.f.after or "[]")
            except ValueError:
                deny()
            if not isinstance(cursor, list) or len(cursor) != len(keys):
                frappe.throw("Refresh the report to restart pagination.")
            predicate = "0"
            for (column, direction), value in reversed(list(zip(keys, cursor))):
                if value is None:
                    predicate = f"({column} is null and {predicate})"
                    continue
                quoted = frappe.db.escape(text_value(value), percent=False)
                advance = (
                    f"{column}>{quoted}"
                    if direction == "asc"
                    else f"{column}<{quoted} or {column} is null"
                )
                predicate = f"({advance} or ({column}={quoted} and {predicate}))"
            sql = f"select page_row.* from ({sql}) page_row where {predicate}"
        rows = run(f"{sql} order by {order} limit 0,{self.limit+1}")
        if len(rows) > self.limit:
            last = rows[self.limit - 1]
            self.out.after = json.dumps(
                [str(last[k]) if last[k] is not None else None for k, _ in keys],
                ensure_ascii=False,
                separators=(",", ":"),
            )
        self.out.more = len(rows) > self.limit
        self.out.rows = rows[: self.limit]
        return self.out.rows

    def page_list(self, rows):
        if self.summary:
            self.out.total_entries = len(rows)
        self.out.more = len(rows) > self.offset + self.limit
        self.out.rows = rows[self.offset : self.offset + self.limit]

    def add_choices(self, **values):
        choices = self.out.groups.setdefault("choices", {})
        for key, items in values.items():
            choices[key] = sorted(set(choices.get(key, [])) | {str(x) for x in items if x})[:250]

    def aggregate_encounters(self, fields, query, grouping, *, priced=False):
        if self.daily_cache:
            return self.daily_cache.encounters(self, fields, query, grouping, priced=priced)
        return run(f"select {fields} from ({query}) e group by {grouping} limit 0,50001")

    def encounters(self):
        fields = "name encounter_date created_by_agent docstatus status sr_encounter_status sr_encounter_type sr_sales_type sr_encounter_place sr_encounter_source sr_pe_deptt medical_department"
        query = self.base(PE, fields)
        if self.f.status:
            state = frappe.db.escape(self.f.status, percent=False)
            query = f"select e.* from ({query}) e where ({STATE_SQL})={state}"
        if self.summary:
            dims = self.encounter_choices()
            options = "".join(
                f"json_arrayagg(distinct {field} limit 250) as {key}," for field, key in dims.items()
            )
            fields = f"created_by_agent,sr_encounter_type,{STATE_SQL} as state,{options} count(*) qty"
            rows = self.aggregate_encounters(fields, query, "1,2,3")
            if len(rows) > 50000:
                frappe.throw("Narrow the date range or select a team.")
            for key in dims.values():
                self.add_choices(**{key: (x for row in rows for x in json.loads(row[key] or "[]"))})
            encounter_summary(
                self.out,
                rows,
                by_agent=True,
                mappings=self.permissions.filters(self.users),
                role=self.selected_role or self.permissions.current,
                department=self.f.department,
            )
        sql = f"""select name,encounter_date,created_by_agent,docstatus,status,sr_encounter_status,
          sr_encounter_type,sr_sales_type,sr_encounter_place,sr_encounter_source,{STATE_SQL} as state,
          coalesce(nullif(sr_pe_deptt,''),medical_department) as department from ({query}) e"""
        self.page(sql, "encounter_date desc,name desc")

    def encounter_query(self, details=False, extra_fields=()):
        cols = "name encounter_date created_by_agent docstatus status sr_encounter_type sr_encounter_status po_total_paid po_total_requested po_total_allocated po_payment_status"
        if details:
            cols += " sr_pe_deptt medical_department sr_encounter_place sr_sales_type sr_encounter_source sr_delivery_type po_total_unallocated"
        base = self.base(PE, " ".join([cols, *extra_fields]))
        require_fields(PE, ["sr_pe_order_items"])
        require_fields("SR Order Item", ["sr_item_qty", "sr_item_rate"], PE)
        # The parent index is already present. Keep payment and shipment joins out of this sum.
        return f"""
        select e.*,
         {STATE_SQL} as state,
         case when e.sr_encounter_type<>'Followup' then {ORDER_VALUE_SQL} end as order_amount
        from ({base}) e"""

    def encounter_choices(self):
        if self.users is None or not self.summary:
            return {}
        permitted = get_permitted_fields(PE, permission_type="read")
        return {
            field: key
            for field, key in (
                ("sr_encounter_source", "sources"),
                ("sr_sales_type", "sales_types"),
            )
            if field in permitted
        }

    def totals(self, by_agent=False):
        dims = self.encounter_choices()
        query = self.encounter_query(extra_fields=dims)
        # Reuse the existing authorised aggregation rather than scanning the encounter table again.
        options = "".join(
            f"json_arrayagg(distinct {field} limit 250) as {key}," for field, key in dims.items()
        )
        dimension = "created_by_agent,sr_encounter_type"
        grouping = "1,2,3"
        if self.overview:
            dimension += (
                ", encounter_date"
                if (self.end - self.start).days <= 69
                else ", date_sub(encounter_date,interval dayofmonth(encounter_date)-1 day) as encounter_date"
            )
            grouping = "1,2,3,4"
        elif self.view == "sales":
            if self.f.status == "Priced":
                # A non-null price can be zero. Match the register's positive-value filter.
                options += "count(case when order_amount>0 then 1 end) positive_qty,"
            dimension += ",po_payment_status"
            grouping = "1,2,3,4"
        fields = f"""{dimension},state,{options} count(*) as qty, count(order_amount) as priced,
          sum(coalesce(order_amount,0)) as amount,
          sum(coalesce(po_total_paid,0)) paid, sum(coalesce(po_total_requested,0)) requested,
          sum(coalesce(po_total_allocated,0)) allocated,
          sum(case when (docstatus=1 and status='Completed' and sr_encounter_status='Draft')
            or (docstatus=0 and status='Completed') then 1 else 0 end) as conflicts"""
        rows = self.aggregate_encounters(fields, query, grouping, priced=True)
        if len(rows) > 50000:
            frappe.throw("Narrow the date range or select a team.")
        for key in dims.values():
            self.add_choices(**{key: (x for row in rows for x in json.loads(row.pop(key) or "[]"))})
        if by_agent:
            return rows
        encounter_summary(self.out, rows)
        trend = defaultdict(Counter)
        payment = Counter()
        amounts = Counter()
        for r in rows:
            if self.overview:
                trend[str(r.encounter_date)][r.state] += r.qty
                if r.state == "Completed":
                    amounts[str(r.encounter_date)] += r.amount
            if self.view == "sales":
                payment[r.po_payment_status or "No status"] += r.qty
        self.out.groups.update(payment=payment, amounts=amounts)
        self.out.groups.trend = trend
        financial = [r for r in rows if r.sr_encounter_type in SALES_KINDS]
        if self.view == "sales" and self.f.status == "Priced":
            self.out.stats.priced = sum(r.positive_qty for r in financial)
        self.out.stats.update(
            paid=sum(r.paid for r in financial),
            requested=sum(r.requested for r in financial),
            allocated=sum(r.allocated for r in financial),
            sales_drafts=sum(r.qty for r in financial if r.state == "Draft"),
            sales_completed=sum(r.qty for r in financial if r.state == "Completed"),
            conflicts=sum(r.conflicts for r in financial),
            unpriced=sum(
                r.qty - r.priced
                for r in financial
                if r.state == "Completed" and r.sr_encounter_type == "Order"
            ),
            sales=sum(r.amount for r in financial if r.state == "Completed"),
            draft_value=sum(r.amount for r in financial if r.state == "Draft"),
        )

        return rows

    def sales(self):
        if self.summary:
            totals = self.totals()
            if self.dispatch_ids is None and read_allowed(SHIP):
                # Reuse the Shipments resolver. Optional tracking fields must not block sales.
                if not self.out.stats.sales_completed:
                    shipment_sales(self.out.groups, [])
                elif not self.daily_cache and self.out.stats.sales_completed > 5000 and not self.use_encounter_tracking():
                    self.out.groups.shipment_sales_limited = True
                else:
                    try:
                        self.shipping(ids_only=True, with_sales=True)
                    except frappe.PermissionError:
                        self.out.groups.shipment_sales_unavailable = True
            if read_allowed(MAPPING) or scoped_targets(self.permissions):
                # Page the permitted roster in the browser, including agents beyond the first eight.
                self.out.groups.scorecard = self.scorecard(totals)
        query = self.encounter_query(details=True)
        conditions = {
            "Completed": "state='Completed'",
            "Draft": "state='Draft'",
            "Cancelled": "state='Cancelled'",
            "Priced": "order_amount>0",
            "Unpriced": "sr_encounter_type='Order' and state='Completed' and order_amount is null",
            "Conflicts": "((docstatus=1 and status='Completed' and sr_encounter_status='Draft') or (docstatus=0 and status='Completed'))",
        }
        where = conditions.get(self.f.status, "1=1")
        if self.f.status and self.f.status not in conditions:
            where = "state=" + frappe.db.escape(self.f.status, percent=False)
        rows = self.page(f"select e.* from ({query}) e where {where}", "encounter_date desc,name desc")
        if not rows:
            return
        priced = [r.name for r in rows if r.order_amount is not None]
        if priced:
            require_fields("SR Order Item", ["sr_item_amount"], PE)
            stored = frappe.get_all(
                "SR Order Item",
                fields=["parent", "sum(sr_item_amount) as total"],
                filters={"parent": ["in", priced], "parenttype": PE, "parentfield": "sr_pe_order_items"},
                group_by="parent",
                order_by="",
                limit_start=0,
                limit_page_length=len(priced),
            )
            amounts = {entry.parent: entry.total for entry in stored}
            for row in rows:
                if row.order_amount is not None:
                    row.stored_order_value = amounts.get(row.name)
                    row.order_check = (
                        "Matches"
                        if row.stored_order_value is not None
                        and round(row.stored_order_value, 2) == round(row.order_amount, 2)
                        else "Check item amounts"
                    )
        require_fields(PE, ["enc_multi_payments"])
        require_fields(
            "SR Multi Mode Payment",
            [
                "mmp_paid_amount",
                "mmp_payment_verification_status",
                "mmp_verified_amount",
                "mmp_mode_of_payment",
                "mmp_orchestrator_status",
            ],
            PE,
        )
        entries = frappe.get_all(
            "SR Multi Mode Payment",
            fields=[
                "parent",
                "sum(mmp_paid_amount) as entered",
                "mmp_payment_verification_status",
                "sum(mmp_verified_amount) as verified",
                "mmp_mode_of_payment",
                "mmp_orchestrator_status",
            ],
            filters={
                "parent": ["in", [r.name for r in rows]],
                "parenttype": PE,
                "parentfield": "enc_multi_payments",
            },
            group_by="parent,mmp_payment_verification_status,mmp_mode_of_payment,mmp_orchestrator_status",
            order_by="",
            limit_start=0,
            limit_page_length=self.limit * 20 + 1,
        )
        if len(entries) > self.limit * 20:
            frappe.throw("Too many payment groups. Choose a smaller selection.")
        related = defaultdict(list)
        for item in entries:
            related[item.parent].append(item)
        for r in rows:
            r.sales = (r.order_amount or 0) if r.state == "Completed" else 0
            r.entered = sum(x.entered or 0 for x in related[r.name])
            r.verified = sum(x.verified or 0 for x in related[r.name])
            for field, column in [
                ("verification", "mmp_payment_verification_status"),
                ("payment_modes", "mmp_mode_of_payment"),
                ("orchestrator", "mmp_orchestrator_status"),
            ]:
                r[field] = ", ".join(sorted({x.get(column) or "Unknown" for x in related[r.name]}))
            r.department = r.sr_pe_deptt or r.medical_department

    def use_encounter_tracking(self):
        conf = getattr(frappe.local, "conf", None) or {}
        return bool(self.company and self.company == conf.get("vobiz_analytics_encounter_tracking_company"))

    def shipping(self, ids_only=False, with_sales=False):
        encounter_tracking = self.use_encounter_tracking()
        max_parents = 12000 if encounter_tracking else 5000
        couriers = ("By Courier", "Courier") if encounter_tracking else ("By Courier",)
        fields = "name encounter_date created_by_agent sr_encounter_place sr_delivery_type pe_shipkia_shipment docstatus status"
        if encounter_tracking:
            fields += " pe_shipkia_stage pe_shipkia_status pe_shipkia_delivered_on pe_shipkia_awb_number"
        followups = (
            not ids_only
            and read_allowed(PATIENT)
            and (not self.export or frappe.has_permission(PATIENT, "export"))
            and "sr_followup_id" in get_permitted_fields(PATIENT, permission_type="read")
            and "patient" in get_permitted_fields(PE, permission_type="read")
        )
        if followups:
            fields += " patient"
        dims = {} if ids_only else self.encounter_choices()
        summary_only = ids_only and with_sales and self.f.channel != "Dispatched"
        filters = [["docstatus", "=", 1], ["status", "=", "Completed"]] if summary_only else []
        source = self.base(PE, " ".join([fields, *dims]), filters)
        if with_sales or not ids_only:
            try:
                require_fields(PE, ["sr_pe_order_items"])
                require_fields("SR Order Item", ["sr_item_qty", "sr_item_rate"], PE)
                with_sales = True
            except frappe.PermissionError:
                if with_sales:
                    raise
                with_sales = False
        amount = (
            f", case when e.docstatus=1 and e.status='Completed' then {ORDER_VALUE_SQL} end as sales"
            if with_sales
            else ""
        )

        def resolve(condition):
            return self._shipment_rows(
                source,
                condition,
                amount,
                max_parents,
                summary_only,
                followups,
                couriers,
                encounter_tracking,
                with_sales,
                dims,
            )

        if self.daily_cache:
            chunks = self.daily_cache.shipments(self, resolve, ids_only, with_sales, followups)
        else:
            chunk = resolve("")
            if chunk is None:
                return
            chunks = [chunk]
        rows = []
        for chunk in chunks:
            rows.extend(chunk.rows)
            if chunk.tracking:
                self.out.groups.encounter_tracking = True
            if not ids_only:
                self.add_choices(**chunk.choices)
        if self.f.channel == "Dispatched":
            rows = [r for r in rows if r["state"] not in ("Excluded", "Cancelled")]
        if with_sales and self.summary:
            shipment_sales(self.out.groups, rows)
        if ids_only:
            return [r["name"] for r in rows]
        counts = Counter(x["state"] for x in rows)
        self.out.groups["shipping"] = counts
        self.out.stats.update(
            dispatched=len(rows) - counts["Excluded"] - counts["Cancelled"],
            delivered=counts["Delivered"],
            transit=counts["In transit"],
            ndr=sum(x["ndr"] for x in rows),
            exceptions=counts["RTO"] + counts["Lost"] + counts["Unknown"],
            excluded=counts["Excluded"],
        )
        selected = SHIPMENT_SALES_FILTERS.get(self.f.status)
        if selected:
            rows = [r for r in rows if r["state"] == selected and r["encounter_state"] == "Completed"]
        elif self.f.status == "NDR attempts":
            rows = [r for r in rows if r["ndr"]]
        elif self.f.status:
            rows = [r for r in rows if r["state"] == self.f.status]
        self.page_list(
            sorted(
                rows,
                key=lambda r: (r["encounter_date"], r["name"]),
                reverse=True,
            )
        )

    def _shipment_rows(
        self,
        source,
        condition,
        amount,
        max_parents,
        summary_only,
        followups,
        couriers,
        encounter_tracking,
        with_sales,
        dims,
    ):
        parents = run(f"select e.*{amount} from ({source}) e {condition} limit 0,{max_parents + 1}")
        if len(parents) > max_parents:
            if summary_only and not self.daily_cache:
                self.out.groups.shipment_sales_limited = True
                return
            frappe.throw(
                f"Over {max_parents:,} encounters. Narrow the date range or choose a team to review shipments."
            )
        links = defaultdict(dict)
        cols = "name company patient_encounter replaces_shipment creation normalized_status shipkia_stage shipkia_status shipkia_delivered_on shipkia_awb_number last_synced_on"
        for i in range(0, len(parents), 500):
            page = parents[i : i + 500]
            names = [r.name for r in page]
            pointers = {r.pe_shipkia_shipment: r.name for r in page if r.pe_shipkia_shipment}
            for column, keys in [("patient_encounter", names), ("name", list(pointers))]:
                if not keys:
                    continue
                sql = compiled(SHIP, cols, [[column, "in", keys]])
                batch = run(f"select s.* from ({sql}) s limit 0,2501")
                if len(batch) > 2500:
                    if summary_only and not self.daily_cache:
                        self.out.groups.shipment_sales_limited = True
                        return
                    frappe.throw("Too many shipment legs. Narrow the report.")
                for item in batch:
                    if item.company and item.company != self.company:
                        continue
                    parent = item.patient_encounter or pointers.get(item.name)
                    if parent in names:
                        links[parent][item.name] = item
        assignments = {}
        if followups:
            ids = sorted(
                {
                    r.patient
                    for r in parents
                    if r.patient and (links[r.name] or r.sr_delivery_type in couriers)
                }
            )
            for i in range(0, len(ids), 500):
                patients = self.base(
                    PATIENT, "name sr_followup_id", [["name", "in", ids[i : i + 500]]], dated=False
                )
                assignments.update(
                    {a.name: a.sr_followup_id for a in run(f"select p.* from ({patients}) p limit 0,500")}
                )
        rows = []
        tracking = False
        for r in parents:
            history = list(links[r.name].values())
            if not history and r.sr_delivery_type not in couriers:
                continue
            shipment = current_shipment(history)
            # Only use permitted fields on unlinked encounters. Never replace a linked leg.
            if encounter_tracking and not history and not r.pe_shipkia_shipment:
                shipment = frappe._dict(
                    normalized_status=(r.pe_shipkia_stage or "").replace("-", " ").capitalize(),
                    shipkia_stage=r.pe_shipkia_stage,
                    shipkia_status=r.pe_shipkia_status,
                    shipkia_delivered_on=r.pe_shipkia_delivered_on,
                    shipkia_awb_number=r.pe_shipkia_awb_number,
                )
                tracking = True
            normalized = shipment.normalized_status or "Unknown"
            state, ndr = shipment_position(r.sr_encounter_place, shipment)
            rows.append(
                dict(
                    name=r.name,
                    encounter_date=r.encounter_date,
                    agent=r.created_by_agent,
                    sr_followup_id=assignments.get(r.patient),
                    place=r.sr_encounter_place,
                    shipment=shipment.name,
                    state=state,
                    raw=shipment.shipkia_status,
                    ndr=ndr,
                    normalized=normalized,
                    stage=shipment.shipkia_stage,
                    delivered=shipment.shipkia_delivered_on,
                    synced=shipment.last_synced_on,
                    has_awb=bool(shipment.shipkia_awb_number),
                    **({"sales": r.sales} if with_sales else {}),
                    encounter_state="Draft"
                    if r.docstatus == 0
                    else "Cancelled"
                    if r.docstatus == 2
                    else r.status,
                )
            )
        choices = {key: {r.get(field) for r in parents} for field, key in dims.items()}
        choices["followups"] = set(assignments.values())
        return frappe._dict(rows=rows, tracking=tracking, choices=choices)

    def summary_calls(self, queue):
        """Fixed aggregate input for authorised teams without raw Call Log rights."""
        users = self.users
        if self.view == "overview" and self.f.department and self.f.motion not in ("Fresh", "Repeat"):
            users = self.department_users()
        if not self.permissions.users or users is None or not users.issubset(self.permissions.users):
            deny()
        c = frappe.qb.DocType(CALL)
        q = (
            frappe.qb.from_(c)
            .select(
                c.name,
                c.user,
                c.reference_doctype,
                c.reference_name,
                c.status,
                c.call_status,
                c.dial_status,
                c.hangup_cause,
                c.billsec,
                c.call_flow,
                c.creation,
                c.answer_time,
                c.end_time,
                c.duration,
            )
            .where(c.user.isin(sorted(users) or [""]))
            .where(c.reference_doctype.isin([queue] if queue in (LEAD, PATIENT) else [LEAD, PATIENT]))
            .where((c.creation >= str(self.start)) & (c.creation < str(self.stop)))
        )
        if not users:
            q = q.where(c.name.isnull())
        if self.f.direction:
            q = q.where(c.direction == self.f.direction)
        statement, values = q.walk()
        sql = frappe.db.mogrify(statement, values)
        if self.permissions.dimensions:
            sql += " AND " + self.permissions.dimensions.condition(CALL, "`tabVobiz Call Log`")
        return sql

    def call_source(self, details=False, extra=None):
        fields = "name creation user reference_doctype reference_name direction status call_status dial_status hangup_cause billsec call_flow answer_time end_time duration"
        if details:
            fields += " disposition recording_status transcript_status"
        elif self.view == "activity" and "customer_number" in get_permitted_fields(
            CALL, permission_type="read"
        ):
            fields += " customer_number"
        filters = list(extra or [])
        queue = LEAD if self.f.queue == "Discontinued" else self.f.queue
        if getattr(self, "aggregate_only", False):
            if details or extra or self.view not in ("overview", "activity") or self.export:
                deny()
            return self.summary_calls(queue)
        filters.append(
            ["reference_doctype", "in", [queue] if queue in (PATIENT, LEAD) else [LEAD, PATIENT]]
        )
        if self.f.direction:
            filters.append(["direction", "=", self.f.direction])
        return self.base(CALL, fields, filters)

    def aggregate_call_source(self):
        query = self.call_source()
        # A user-index walk for a large all-agent GROUP BY can require a
        # random lookup for every call. Keep reference indexes for scoped
        # permissions and the creation index for register pagination.
        if (not self.daily_cache and self.users is None and not self.permissions.dimensions
                and (self.stop - self.start).days > 7 and not self.f.record and not self.f.queue):
            table = "from `tabVobiz Call Log`"
            return query.replace(table, table + " use index ()", 1)
        return query

    def activity(self):
        query = self.aggregate_call_source()
        bucket = console._analytics_bucket_sql()
        talk = console._analytics_talk_sql()
        if self.summary:
            try:
                distinct = (
                    console._analytics_unique_key_sql()
                    if not self.aggregate_only
                    and "customer_number" in get_permitted_fields(CALL, permission_type="read")
                    else "case when ifnull(reference_name,'')='' then name else concat(reference_doctype,':',reference_name) end"
                )
                if self.daily_cache:
                    agents = self.daily_cache.activity(self, query, bucket, talk, distinct)
                else:
                    stats = run(f"""select count(*) as calls,
                        sum(reference_doctype='CRM Lead') lead_calls,
                        sum(reference_doctype='Patient') patient_calls,
                        sum(case when outcome='connected' then 1 else 0 end) connected,
                        sum(case when outcome='connected' then seconds else 0 end) as talk,
                        count(distinct contact) as contacts,
                        sum(outcome='busy') as busy,sum(outcome='failed') as failed,sum(outcome='no_answer') as no_answer,
                        sum(outcome='cancelled') as cancelled,sum(outcome='other') as other
                        from (select reference_doctype,{bucket} as outcome,{talk} as seconds,
                        {distinct} contact
                        from ({query}) logs) totals""", timeout=120 if self.users is None else 30)[0]
                    self.out.stats.update({k: v or 0 for k, v in stats.items()})
                    trend = run(
                        f"select date(creation) as day,count(*) as qty from ({query}) c group by 1 limit 0,366"
                    )
                    self.out.groups.attempts = {str(r.day): r.qty for r in trend}
                if read_allowed(MAPPING):
                    mappings = mapping_rows(self.users, self.f.team, extended=True)
                    # Availability is a live presence value and does not belong
                    # in a historical activity report. The user set was already
                    # narrowed by the selected Analytics role above, so this
                    # roll-up inherits the same permission boundary.
                    if not self.daily_cache:
                        contact_metric = "count(distinct contact)" if self.users is not None else "0"
                        agents = run(
                            f"""select user,count(*) attempts,
                                    sum(outcome='connected') connected,
                                    {contact_metric} contacts,
                                    sum(reference_doctype='CRM Lead') lead_calls,
                                    sum(reference_doctype='Patient') patient_calls,
                                    sum(case when outcome='connected' then seconds else 0 end) talk,
                                    max(creation) last_call
                                    from (select user,reference_doctype,creation,
                                        {bucket} as outcome,{talk} as seconds,
                                        {distinct} as contact
                                        from ({query}) logs) c
                                    group by user limit {MAX_AGENTS+1}""",
                            timeout=120 if self.users is None else 30,
                        )
                    if len(agents) > MAX_AGENTS:
                        frappe.throw("Choose a smaller team.")
                    lookup = {a.user: a for a in agents}
                    mapped = sorted(
                        mappings,
                        key=lambda r: -(lookup.get(r.user) or {}).get("attempts", 0),
                    )
                    self.out.groups.call_agents = [
                        dict(user=r.user, team=r.team, counts=lookup.get(r.user))
                        for r in mapped
                    ]
            except frappe.ValidationError:
                if self.daily_cache:
                    raise
                self.out.groups.call_query_unavailable = True
        if not self.out.call_details:
            return
        query = self.call_source(details=True)
        where = "1=1"
        if self.f.status in ("connected", "busy", "no_answer", "failed", "cancelled", "other"):
            where = "outcome=" + frappe.db.escape(self.f.status)
        rows = self.page(
            f"""select c.* from (select logs.*,{bucket} as outcome,{talk} as seconds
                     from ({query}) logs) c where {where}""",
            "creation desc,name desc",
        )
        if rows:
            self.call_permissions(rows)
        for dt in (LEAD, PATIENT):
            ids = {r.reference_name for r in rows if r.reference_doctype == dt and r.reference_name}
            visible = {}
            if ids and read_allowed(dt) and (not self.export or frappe.has_permission(dt, "export")):
                ref = self.base(
                    dt,
                    "name lead_name" if dt == LEAD else "name",
                    [["name", "in", sorted(ids)]],
                    dated=False,
                )
                visible = {r.name: r for r in run(f"select v.* from ({ref}) v limit 0,{self.limit}")}
            for r in rows:
                if r.reference_doctype != dt:
                    continue
                if r.reference_name not in visible:
                    r.reference_name = None
                else:
                    r.lead_name = visible[r.reference_name].lead_name
                if r.outcome != "connected":
                    r.seconds = 0

    def call_permissions(self, rows):
        # Only decorate call IDs returned by the scoped Frappe list. No provider URLs in JSON.
        from privacy_shield.policy import current_capabilities

        lookup = {}
        if (
            self.permissions.allows("numbers", self.users, self.selected_role)
            and current_capabilities().view_full
            and "customer_number" in get_permitted_fields(CALL, permission_type="read")
        ):
            lookup = {
                r.name: r.customer_number
                for r in frappe.get_list(
                    CALL,
                    fields=["name", "customer_number"],
                    filters={"name": ["in", [r.name for r in rows]]},
                    order_by="",
                    limit_page_length=len(rows),
                )
            }
        for row in rows:
            if row.name in lookup:
                row.customer_number = lookup[row.name]
            if row.user and self.permissions.allows("recordings", {row.user}, self.selected_role):
                row.can_play_recording = True

    def cohort(self, query, dt):
        if not self.aggregate_only and not read_allowed(CALL):
            return
        try:
            if self.aggregate_only:
                # Match Activity's queue totals without exposing individual logs.
                # Count visible records reached separately from repeat attempts.
                if self.export or self.users is None or (self.view, dt) not in (
                    ("leads", LEAD), ("patients", PATIENT)
                ):
                    return
                source = self.summary_calls(dt)
                created = " and c.creation >= visible.creation" if dt == LEAD else ""
                stats = run(f"""select count(*) attempted,
                    count(case when c.outcome='connected' then 1 end) contacted,
                    count(distinct visible.name) touched
                    from (select reference_name,creation,{console._analytics_bucket_sql()} outcome
                        from ({source}) logs) c
                    left join ({query}) visible on visible.name=c.reference_name{created}""")[0]
                self.out.stats.update(stats)
                return
            if self.permissions.actor != roles.ADMIN:
                source = self.call_source(extra=[["reference_doctype", "=", dt]])
                stats = run(f"""select count(*) attempted,
                    sum(coalesce(billsec,0)>0 or status in ('Connected','Completed')
                        or call_status in ('Connected','Completed')) contacted
                    from ({source}) visible_calls""")[0]
                self.out.stats.update(stats)
                return
            # The normal permission-aware call subquery is appropriate for a
            # call register, but it is too expensive for a broad lead cohort.
            # This aggregate uses the same resolved user scope and indexed
            # date/reference columns directly, so the conversion cards remain
            # available without building a large lead-to-call join.
            clauses = ["reference_doctype=%s", "creation >= %s", "creation < %s"]
            values = [dt, str(self.start), str(self.stop)]
            if self.users is not None:
                if not self.users:
                    self.out.stats.update(attempted=0, contacted=0)
                    return
                placeholders = ",".join(["%s"] * len(self.users))
                clauses.append(f"user in ({placeholders})")
                values.extend(sorted(self.users))
            if self.daily_cache:
                return self.daily_cache.cohort(self, dt, clauses, values)
            stats = frappe.db.sql(
                f"""select count(*) attempted,
                    sum(coalesce(billsec,0)>0 or status in ('Connected','Completed')
                        or call_status in ('Connected','Completed')) contacted
                    from `tab{CALL}` where {' and '.join(clauses)}""",
                values,
                as_dict=True,
            )[0]
            self.out.stats.update(stats)
        except frappe.ValidationError:
            if self.daily_cache:
                raise
            self.out.groups.call_query_unavailable = True

    def conversions(self, leads):
        # Only direct links are evidence. Count a lead at most once, after 30 full days.
        upper = min(self.stop + timedelta(days=30), getdate() + timedelta(days=1))
        eligible = self.base(
            PE,
            "name creation encounter_date sr_source_crm_lead",
            [
                ["encounter_date", ">=", str(self.start)],
                ["encounter_date", "<", str(upper)],
                ["sr_source_crm_lead", "is", "set"],
                ["docstatus", "=", 1],
                ["status", "=", "Completed"],
            ],
            dated=False,
            sales_only=True,
        )
        require_fields(PE, ["sr_pe_order_items"])
        require_fields("SR Order Item", ["sr_item_qty", "sr_item_rate"], PE)
        row = run(f"""select count(distinct l.name) linked,
               count(distinct case when l.creation < date '{getdate()}' - interval 30 day
                 and e.creation>=l.creation and e.encounter_date>=date(l.creation)
                 and e.encounter_date < date(l.creation) + interval 30 day
                 and (select sum(i.sr_item_qty*i.sr_item_rate) from `tabSR Order Item` i
                     where i.parent=e.name and i.parenttype='Patient Encounter' and i.parentfield='sr_pe_order_items')>0
                 then l.name end) converted
               from ({eligible}) e join ({leads}) l on e.sr_source_crm_lead=l.name""")[0]
        self.out.stats.direct_links = row.linked
        self.out.stats.converted = row.converted if row.linked else None

    def lead_choices(self, rows):
        # Include historical identifiers that no longer have a matching master.
        self.add_choices(sources=(r.source for r in rows), pipelines=(r.sr_lead_pipeline for r in rows))

    def lead_query(self):
        filters = []
        for k, col in [
            ("pipeline", "sr_lead_pipeline"),
            ("source", "source"),
            ("lead_team", "team"),
            ("status", "status"),
        ]:
            if self.f.get(k):
                filters.append([col, "=", self.f[k]])
        if self.f.search:
            if any(c in self.f.search for c in ["%", "_", chr(92)]):
                frappe.throw("Enter a name prefix without wildcard characters.")
            filters.append(["lead_name", "like", self.f.search + "%"])
        query = self.base(
            LEAD,
            "name creation lead_owner lead_name team status sr_lead_platform sr_lead_pipeline source sr_source_patient",
            filters,
        )
        return query

    def leads(self):
        query = self.lead_query()
        if self.summary:
            rows = run(f"""select status,source,sr_lead_pipeline,count(*) qty,count(nullif(sr_source_patient,'')) linked, count(case when creation < date '{getdate()}' - interval 30 day then 1 end) mature
                        from ({query}) l group by 1,2,3 limit 0,10001""")
            if len(rows) > 10000:
                frappe.throw("Choose a smaller period or team.")
            self.lead_choices(rows)
            self.out.stats.update(leads=sum(r.qty for r in rows), linked=sum(r.linked for r in rows))
            if self.company and read_allowed(PE):
                self.require_company()
                self.out.stats.mature = sum(r.mature for r in rows)
                self.conversions(query)
            self.cohort(query, LEAD)
            counts = Counter()
            for r in rows:
                counts[r.status or "Unset"] += r.qty
            self.out.groups["leads"] = counts
        rows = self.page(f"select l.* from ({query}) l", "creation desc,name desc")
        if rows and read_allowed(CALL) and (not self.export or frappe.has_permission(CALL, "export")):
            # Exclude calls before the lead was created. Limit the join to this visible page.
            refs = [r.name for r in rows]
            calls = self.call_source(
                extra=[["reference_doctype", "=", LEAD], ["reference_name", "in", refs]]
            )
            logs = run(f"""select reference_name,count(*) attempts,sum(c.outcome='connected') connected,
                      min(c.creation) first_call from (select creation,reference_name,{console._analytics_bucket_sql()} outcome from ({calls}) raw_logs) c join `tabCRM Lead` l
                      on l.name=c.reference_name and c.creation>=l.creation group by reference_name""")
            lookup = {r.reference_name: r for r in logs}
            for row in rows:
                entry = lookup.get(row.name, frappe._dict())
                row.update(
                    attempts=entry.attempts or 0,
                    connected=entry.connected or 0,
                    first_call=entry.first_call,
                )
        for r in rows:
            r.patient_link = bool(r.pop("sr_source_patient", None))

    def patient_conversion(self, patients):
        if not (
            (self.view == "patients" or self.f.motion == "Repeat")
            and self.company
            and read_allowed(PE)
            and "patient" in get_permitted_fields(PE, permission_type="read")
        ):
            return
        if not self.overview:
            self.require_company()
        if not self.out.stats.patients or (self.overview and not self.out.stats.sales_completed):
            self.out.stats.reordered = 0
            return
        eligible = self.base(
            PE, "name patient", [["docstatus", "=", 1], ["status", "=", "Completed"]], sales_only=True
        )
        require_fields(PE, ["sr_pe_order_items"])
        require_fields("SR Order Item", ["sr_item_qty", "sr_item_rate"], PE)
        # Only the patient register selects follow-up status. Overview needs one total.
        by_status = self.view == "patients"
        dimension = "p.sr_followup_status as state," if by_status else ""
        sql = f"""select {dimension} count(distinct p.name) as qty
            from ({eligible}) e join ({patients}) p on p.name=e.patient
            where (select sum(i.sr_item_qty*i.sr_item_rate) from `tabSR Order Item` i
               where i.parent=e.name and i.parenttype='Patient Encounter' and i.parentfield='sr_pe_order_items')>0"""
        counts = run(sql + (" group by 1" if by_status else ""))
        self.out.stats.reordered = sum(row.qty for row in counts)
        if by_status:
            self.out.groups.followup_reorders = followup_counts(counts, "qty")

    def patients(self):
        filters = []
        if self.f.followup:
            filters.append(["sr_followup_id", "=", self.f.followup])
        query = self.base(
            PATIENT,
            "name created_by_agent sr_medical_department sr_followup_day sr_followup_id sr_followup_status",
            filters,
            dated=False,
        )
        if self.summary:
            statuses = run(
                f"select sr_followup_status state,count(*) qty, json_arrayagg(distinct sr_followup_id limit 250) ids from ({query}) p group by 1"
            )
            self.add_choices(followups=(x for r in statuses for x in json.loads(r.ids or "[]")))
            self.out.groups.followups = followup_counts(statuses, "qty")
            self.out.stats.patients = sum(r.qty for r in statuses)
            self.cohort(query, PATIENT)
            try:
                self.patient_conversion(query)
            except frappe.PermissionError:
                # Sales field restrictions should leave the permitted patient register available.
                self.out.stats.reordered = None
        rows = self.page(f"select p.* from ({query}) p", "name asc")
        if rows and read_allowed(CALL) and (not self.export or frappe.has_permission(CALL, "export")):
            calls = self.call_source(
                extra=[
                    ["reference_doctype", "=", PATIENT],
                    ["reference_name", "in", [r.name for r in rows]],
                ]
            )
            stats = run(f"""select reference_name,count(*) attempts,sum(({console._analytics_bucket_sql()})='connected') connected,
                   max(creation) last_call from ({calls}) logs group by reference_name""")
            lookup = {r.reference_name: r for r in stats}
            for r in rows:
                log = lookup.get(r.name, frappe._dict())
                r.update(
                    attempts=log.attempts or 0, connected=log.connected or 0, last_call=log.last_call
                )

    def agents(self):
        rows = mapping_rows(self.users, self.f.team, extended=True)
        names = user_names({m.user for m in rows})
        for m in rows:
            if self.permissions.dimensions:
                m.sr_medical_department = self.permissions.mappings[m.user].sr_medical_department
            m.full_name = names.get(m.user)
            for field in targets.COLUMNS:
                m.pop(field, None)
        self.out.groups["availability"] = Counter(m.availability_status or "Unknown" for m in rows)
        if self.f.status:
            rows = [r for r in rows if r.availability_status == self.f.status]
        self.page_list(rows)

    def target_report(self):
        self.f.target_period = self.f.target_period or "Daily"
        if self.f.target_period not in ("Daily", "Monthly", "Selected dates"):
            frappe.throw("Choose Daily, Monthly or Selected dates for the target view.")
        rows = self.scorecard(self.totals(by_agent=True))
        if self.summary:
            # The register filters and paginates all permitted agents in the browser.
            self.out.groups.scorecard = rows
        self.page_list(rows)

    def target_mappings(self):
        if self.users is None or read_allowed(MAPPING):
            return mapping_rows(self.users, self.f.team, extended=True)
        access = self.permissions
        if self.export or not scoped_targets(access) or not self.users.issubset(access.users):
            deny()
        # Only the server-resolved roster can contribute. Never return the mapping
        # document, contact fields or raw target history to an analytics reader.
        roster = {row.user: row for row in access.filters(self.users)}
        if not roster:
            return []
        rows = frappe.get_all(
            MAPPING,
            filters={"enabled": 1, "user": ["in", sorted(roster)]},
            fields=["user", "team", *targets.COLUMNS],
            order_by="user asc",
        )
        return [
            row for row in rows
            if row.user in roster and row.team == roster[row.user].team
            and (not self.f.team or row.team == self.f.team)
        ]

    @property
    def selected_dates(self):
        return self.f.target_period == "Selected dates" or self.start != self.end.replace(day=1)

    def target_pair(self, mapping):
        if self.selected_dates:
            return targets.period_pair(mapping, self.company, self.start, self.end)
        return targets.read_pair(mapping, self.company, self.start)

    def scorecard(self, totals):
        agents = self.target_mappings()
        actual = defaultdict(Decimal)
        counts = Counter()
        for r in totals:
            if r.state == "Completed" and r.sr_encounter_type in SALES_KINDS:
                actual[r.created_by_agent] += Decimal(str(r.amount))
                counts[r.created_by_agent] += r.qty
        rows = []
        elapsed_days = (self.end - self.start).days + 1
        # Selected-date goals are already prorated, including ranges spanning months.
        selected = self.selected_dates
        basis_days = elapsed_days if selected else monthrange(self.start.year, self.start.month)[1]
        for m in agents:
            goal, order_goal = self.target_pair(m)
            qty = counts[m.user]
            sales = float(actual[m.user])
            daily_goal = goal / basis_days if goal is not None else None
            daily_order_goal = order_goal / basis_days if order_goal is not None else None
            daily_goal_to_date = goal
            daily_order_goal_to_date = order_goal
            if not selected:
                daily_goal_to_date = daily_goal * elapsed_days if daily_goal is not None else None
                daily_order_goal_to_date = daily_order_goal * elapsed_days if daily_order_goal is not None else None
            rows.append(
                dict(
                    **({"name": m.name} if m.name else {}),
                    user=m.user,
                    team=m.team,
                    monthly_target=goal,
                    order_target=order_goal,
                    completed_orders=qty,
                    order_achievement=round(qty / order_goal * 100, 2) if order_goal else None,
                    orders_remaining=max(0, order_goal - qty) if order_goal is not None else None,
                    completed=qty,
                    sales=sales,
                    achievement=round(sales / goal * 100, 2) if goal else None,
                    remaining=max(0, goal - sales) if goal is not None else None,
                    daily_target=daily_goal,
                    daily_target_to_date=daily_goal_to_date,
                    daily_order_target=daily_order_goal,
                    daily_order_target_to_date=daily_order_goal_to_date,
                    daily_achievement=round(sales / daily_goal_to_date * 100, 2)
                    if daily_goal_to_date
                    else None,
                    daily_order_achievement=round(qty / daily_order_goal_to_date * 100, 2)
                    if daily_order_goal_to_date
                    else None,
                    daily_remaining=max(0, daily_goal_to_date - sales)
                    if daily_goal_to_date is not None
                    else None,
                    daily_orders_remaining=max(0, daily_order_goal_to_date - qty)
                    if daily_order_goal_to_date is not None
                    else None,
                )
            )
        self.out.stats.segmented = bool(
            any(
                self.f.get(k)
                for k in (
                    "sales_type",
                    "department",
                    "place",
                    "channel",
                    "kind",
                    "origin",
                    "followup",
                    "record",
                    "pipeline",
                    "source",
                )
            )
        )
        self.out.stats.update(self.target_stats(rows))
        grouped = defaultdict(list)
        for r in rows:
            grouped[r["team"] or "Unassigned"].append(r)
        self.out.groups.teams = []
        for team, members in sorted(grouped.items()):
            stats = self.target_stats(members)
            self.out.groups.teams.append(dict(team=team, sales=stats["target_sales"], **stats))
        if self.out.stats.segmented:
            for r in rows:
                r.update(
                    achievement=None,
                    remaining=None,
                    order_achievement=None,
                    orders_remaining=None,
                    daily_achievement=None,
                    daily_remaining=None,
                    daily_order_achievement=None,
                    daily_orders_remaining=None,
                )
        return rows

    @staticmethod
    def target_stats(rows):
        stats = dict(
            mapped=len(rows),
            target_sales=sum(r["sales"] for r in rows if r["monthly_target"] is not None),
            completed_orders=sum(r["completed_orders"] for r in rows if r["order_target"] is not None),
        )
        for field, configured, total in (
            ("monthly_target", "configured", "target"),
            ("order_target", "orders_configured", "order_target"),
        ):
            goals = [r[field] for r in rows if r[field] is not None]
            stats[configured] = len(goals)
            stats[total] = sum(goals) if goals else None
        if rows and "daily_target_to_date" in rows[0]:
            for field, configured, total in (
                ("daily_target_to_date", "daily_configured", "daily_target"),
                ("daily_order_target_to_date", "daily_orders_configured", "daily_order_target"),
            ):
                goals = [r[field] for r in rows if r[field] is not None]
                stats[configured] = len(goals)
                stats[total] = sum(goals) if goals else None
        return stats

    def dashboard(self):
        if not self.summary:
            return
        records = {}
        completed_orders = Counter()

        def actor(user):
            return records.setdefault(user or "", scorecard_agent(user))

        if read_allowed(PE) and self.company:
            for row in self.totals():
                item = actor(row.created_by_agent)
                item.encounters += row.qty
                item.counts[row.sr_encounter_type] += row.qty
                if row.state == "Completed":
                    item.completed += row.qty
                    item.sales += row.amount
                    if row.sr_encounter_type in SALES_KINDS:
                        completed_orders[row.created_by_agent] += row.qty
        if read_allowed(CALL) or self.aggregate_only:
            try:
                source = self.aggregate_call_source()
                if self.daily_cache:
                    agg = self.daily_cache.overview(self, source, console._analytics_bucket_sql())
                elif self.users is None and self.permissions.actor == roles.ADMIN:
                    quick = run(f"""select
                        count(*) calls,
                        sum(reference_doctype='CRM Lead') lead_calls,
                        sum(reference_doctype='Patient') patient_calls,
                        sum(coalesce(billsec, 0)>0) connected,
                        sum(reference_doctype='CRM Lead' and coalesce(billsec, 0)>0) lead_connected,
                        sum(reference_doctype='Patient' and coalesce(billsec, 0)>0) patient_connected
                        from ({source}) logs""")[0]
                    overview_calls(self.out.stats, [quick])
                    self.out.groups.call_query_unavailable = True
                    agg = []
                else:
                    agg = run(f"""select user,
                    sum(reference_doctype='CRM Lead') lead_calls,
                    sum(reference_doctype='Patient') patient_calls,
                    sum(reference_doctype='CRM Lead' and outcome='connected') lead_connected,
                    sum(reference_doctype='Patient' and outcome='connected') patient_connected
                    from (select user,reference_doctype,{console._analytics_bucket_sql()} outcome
                          from ({source}) logs) attempts group by user limit 0,{MAX_AGENTS+1}""", timeout=120 if self.users is None else 30)
                if len(agg) > MAX_AGENTS:
                    frappe.throw("Choose a team to reduce the number of agents.")
                if agg or self.permissions.actor != roles.ADMIN:
                    overview_calls(self.out.stats, agg)
                    for row in agg:
                        item = actor(row.user)
                        item.lead_calls += int(row.lead_calls)
                        item.patient_calls += int(row.patient_calls)
                        item.calls = item.lead_calls + item.patient_calls
            except frappe.ValidationError:
                if self.daily_cache:
                    raise
                self.out.groups.call_query_unavailable = True
        if self.f.motion not in ("Fresh", "Repeat") and read_allowed(PATIENT):
            # The patient register is a current roster and has no registration date filter.
            grouped = "created_by_agent" in get_permitted_fields(PATIENT, permission_type="read")
            patients = self.base(PATIENT, "created_by_agent" if grouped else "name", dated=False)
            select = "created_by_agent," if grouped else ""
            group = "group by created_by_agent" if grouped else ""
            assigned = run(
                f"select {select}count(*) qty from ({patients}) p {group} limit 0,{MAX_AGENTS+1}"
            )
            if len(assigned) > MAX_AGENTS:
                frappe.throw("Choose a team to reduce the number of agents.")
            self.out.stats.patients = sum(r.qty for r in assigned)
            if grouped:
                for row in assigned:
                    actor(row.created_by_agent).patients += row.qty
            else:
                self.out.patient_owner_hidden = True
        if self.f.motion == "Repeat" and read_allowed(PATIENT):
            show_ids = self.users is not None and "sr_followup_id" in get_permitted_fields(
                PATIENT, permission_type="read"
            )
            cohort = self.base(
                PATIENT,
                "name sr_followup_id" if show_ids else "name",
                [["sr_followup_id", "=", self.f.followup]] if self.f.followup else [],
                dated=False,
            )
            ids = ",json_arrayagg(distinct sr_followup_id limit 250) ids" if show_ids else ""
            totals = run(f"select count(*) qty{ids} from ({cohort}) p")[0]
            self.out.stats.patients = totals.qty
            if self.out.stats.encounters is not None:
                self.patient_conversion(cohort)
            if show_ids:
                self.add_choices(followups=json.loads(totals.ids or "[]"))
        if self.f.motion != "Repeat" and read_allowed(LEAD):
            allowed = set(get_permitted_fields(LEAD, permission_type="read"))
            dims = [k for k in ("lead_owner", "source", "sr_lead_pipeline") if k in allowed]
            conversion = (
                self.f.motion == "Fresh"
                and self.out.stats.encounters is not None
                and {"name", "creation"}.issubset(allowed)
                and "sr_source_crm_lead" in get_permitted_fields(PE, permission_type="read")
            )
            source = self.base(
                LEAD, " ".join([*dims, "name", "creation"]) if conversion else " ".join(dims) or "name"
            )
            mature = (
                f",count(case when creation < date '{getdate()}' - interval 30 day then 1 end) mature"
                if conversion
                else ""
            )
            by = ",".join(dims)
            agg = run(
                f"select {by+',' if by else ''}count(*) qty{mature} from ({source}) l {'group by '+by if by else ''} limit 0,10001"
            )
            if len(agg) > 10000:
                frappe.throw("Choose a smaller period or team.")
            self.out.stats.leads = sum(r.qty for r in agg)
            self.lead_choices(agg)
            if conversion:
                self.out.stats.mature = sum(r.mature for r in agg)
                if self.out.stats.mature:
                    self.conversions(source)
            if "lead_owner" in dims:
                for row in agg:
                    actor(row.lead_owner).leads += row.qty
            else:
                self.out.owner_hidden = True
        team_scorecard(
            self.out,
            records,
            self.permissions.filters(self.users),
            self.selected_role or self.permissions.current,
            self.f.department,
        )
        if read_allowed(MAPPING):
            rows = mapping_rows(self.users, self.f.team, extended=True)
            comparable = (
                self.company
                and read_allowed(PE)
                and not any(
                    self.f.get(k)
                    for k in (
                        "sales_type",
                        "department",
                        "place",
                        "channel",
                        "origin",
                        "followup",
                        "kind",
                        "source",
                        "pipeline",
                    )
                )
            )
            goals = []
            for m in rows:
                item = records.get(m.user)
                if item:
                    item.availability_status = m.availability_status
                if comparable:
                    money, count = self.target_pair(m)
                    if item:
                        item.monthly_target = money
                        item.order_target = count
                    goals.append(
                        dict(
                            monthly_target=money,
                            order_target=count,
                            sales=item.sales if item else 0,
                            completed_orders=completed_orders[m.user],
                        )
                    )
            if comparable:
                self.out.stats.update(self.target_stats(goals))

    def compare(self, view):
        # One aggregate, only on explicit request. Never fetch a second register.
        previous = Report(
            dict(
                self.f,
                company=self.company,
                from_date=str(self.start - (self.stop - self.start)),
                to_date=str(self.start - timedelta(days=1)),
            ),
            0,
            0,
            permissions=self.permissions,
        )
        previous.users = self.users
        previous.aggregate_only = self.aggregate_only
        previous.view = self.view
        previous.overview = self.overview
        if view == "sales":
            if self.f.channel == "Dispatched":
                previous.dispatch_ids = previous.shipping(ids_only=True)
            query = previous.encounter_query()
        elif view == "activity":
            query = previous.call_source()
        else:
            query = previous.lead_query()
        self.out.groups.comparison = dict(
            start=str(previous.start),
            end=str(previous.end),
            count=run(f"select count(*) qty from ({query}) x")[0].qty,
        )

    def render(self, view):
        with visibility.reporting(self.permissions):
            return self._render(view)

    def _render(self, view):
        # Call logs seek from the last creation/name pair instead of scanning skipped rows.
        if self.offset > 100000 and not (view == "activity" and self.f.after and not self.export):
            frappe.throw("Narrow the report to view more records.")
        self.aggregate_only = not read_allowed(CALL) and bool(self.permissions.users)
        if view not in VIEWS or not all(
            read_allowed(dt)
            or (dt == CALL and self.aggregate_only)
            or (view == "targets" and dt == MAPPING and not self.export and scoped_targets(self.permissions))
            for dt in VIEWS[view]
        ):
            deny()
        if self.f.lead_team and self.users is not None:
            self.users &= self.permissions.narrow(
                self.f.role, self.f.agent, self.f.lead_team, motion=self.f.motion
            )
        if view in ("agents", "activity", "leads") and self.f.department:
            self.users = self.department_users()
        filters_compare = self.f.comparison == "previous"
        self.view = view
        if view == "patients":
            # Patient conversion always measures repeat purchases, including All > Patients.
            self.f.sales_type = "Repeat"
        if not self.export:
            self.limit = REGISTER_PAGE_SIZES.get(view, SIZE)
        self.overview = view == "overview"
        if self.overview or view == "targets":
            self.f = frappe._dict(
                {
                    k: self.f.get(k)
                    for k in (
                        "agent",
                        "team",
                        "sales_type",
                        "motion",
                        "origin",
                        "source",
                        "pipeline",
                        "department",
                        "place",
                        "channel",
                        "followup",
                        "target_period",
                    )
                }
            )
        if self.f.channel in ("OPD", "Online"):
            self.f.place = self.f.channel
        if self.overview and self.offset:
            deny()
        if view in ("sales", "encounters", "shipping", "targets") or self.overview and self.company:
            self.require_company()
        docs = VIEWS[view]
        self.out.call_details = not self.aggregate_only and self.permissions.allows(
            "details", self.users, self.selected_role
        )
        self.out.exportable = (
            bool(docs)
            and self.permissions.allows("export", self.users, self.selected_role)
            and (view != "activity" or self.out.call_details)
            and all(frappe.has_permission(dt, "export") for dt in docs)
        )
        if view == "activity" and not self.out.call_details and (self.f.record or self.offset):
            deny()
        if self.export and not self.out.exportable:
            deny()
        if (
            self.f.channel == "Dispatched"
            and (
                view in ("overview", "encounters", "sales", "targets")
                or (view == "leads" and self.f.motion == "Fresh")
                or view == "patients"
            )
            and self.company
            and read_allowed(PE)
        ):
            if not read_allowed(SHIP) or (self.export and not frappe.has_permission(SHIP, "export")):
                deny()
            self.dispatch_ids = self.shipping(ids_only=True, with_sales=view == "sales" and self.summary)
        methods = {
            "overview": self.dashboard,
            "sales": self.sales,
            "encounters": self.encounters,
            "shipping": self.shipping,
            "leads": self.leads,
            "activity": self.activity,
            "agents": self.agents,
            "targets": self.target_report,
            "patients": self.patients,
        }
        methods[view]()
        if self.summary and self.out.total_entries is None:
            set_register_total(self.out, view, self.f.status)
        if (
            self.summary
            and filters_compare
            and (
                view in ("sales", "activity", "leads")
                or (self.overview and self.company and read_allowed(PE))
            )
        ):
            self.compare("sales" if self.overview else view)
        return self.out


@frappe.whitelist()
def sales_target_rows(filters):
    """Supply the missing agent breakdown on demand for older eight-row snapshots."""
    check_session()
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    if not isinstance(filters, dict):
        deny()
    # Reapply the same view, company, role and agent permissions as the original sales report.
    result = Report(filters, 0, 0).render("sales")
    return {"teams": result.groups.teams, "scorecard": result.groups.scorecard}


def _complete_target_register(saved, scope_users, role, *, rebuild=False):
    """Use verified rows for older bundles. Rebuild only in an explicit offline backfill."""
    from . import snapshot

    groups = saved.get("groups") or {}
    if groups.get("scorecard") is not None or not saved.get("more"):
        return saved
    for envelope in (snapshot._latest_report_bundle() or {}).values():
        if envelope.get("result") != saved:
            continue
        meta = envelope.get("meta") or {}
        filters = meta.get("filters") or {}
        if (
            meta.get("view") != "targets" or meta.get("offset")
            or meta.get("user") != frappe.session.user
            or meta.get("scope_users") != (sorted(scope_users) if scope_users is not None else None)
            or (filters.get("role") or "") != (role or "")
        ):
            continue
        # Do not overwrite the archived report or mix different snapshot dates.
        key = snapshot.report_key("targets", filters, 0, scope_users, role)
        cache_key = f"vobiz:target-register:{key}:{saved.get('timestamp')}"
        rows = frappe.cache.get_value(cache_key)
        if rows is None:
            if not rebuild:
                return saved
            current = Report(filters, 0, 0).render("targets")
            if (current.stats != saved.get("stats") or current.groups.teams != groups.get("teams")
                    or current.rows != saved.get("rows")):
                return saved
            rows = current.groups.scorecard
            frappe.cache.set_value(cache_key, rows, expires_in_sec=86400 * 7)
        return dict(saved, groups=dict(groups, scorecard=rows))
    return saved


def _personal_report(access, view, filters, offset, export, refresh):
    """Never serve another user's report or a result from an older permission set."""
    from . import incremental, snapshot

    if view not in VIEWS:
        deny()
    report = Report(filters, offset, export, permissions=access)
    if report.export:
        result = report.render(view)
        result.timestamp = str(now_datetime())[:19]
        return result
    with visibility.reporting(access):
        grant = incremental.access_version(access)
    key = snapshot.report_key(view, filters, offset, access.users, filters.get("role"), grant)
    generation = frappe.db.get_single_value(roles.ANALYTICS_SETTINGS, "last_completed", cache=False)
    # Isolate cumulative targets from the former single-day response format.
    prefix = "va-private-mtd" if view in ("targets", "sales") else "va-private"
    private_key = f"{prefix}:{generation}:{key}"
    if not cint(refresh):
        saved = frappe.cache.get_value(private_key, expires=True)
        if saved is not None:
            return saved
        if generation:
            envelope = (snapshot._latest_report_bundle() or {}).get(key)
            if envelope and envelope.get("meta", {}).get("access_version") == grant:
                return envelope["result"]
    # A new role or permission set may have no matching archived view.
    # Compute it once, scoped to this user, without adding another S3 object.
    result = report.render(view)
    result.timestamp = str(now_datetime())[:19]
    if not result.groups.call_query_unavailable:
        frappe.cache.set_value(private_key, result, expires_in_sec=86400 if generation and not offset else 900)
    return result


@frappe.whitelist()
def report(view, filters=None, offset=0, export=0, refresh=0, dataset=None, cached=0, period=None):
    check_session()
    if isinstance(filters, str):
        filters = frappe.parse_json(filters)
    if not isinstance(view, str) or filters is not None and not isinstance(filters, dict):
        deny()
    if cint(refresh):
        roles.require_fetch(text_value((filters or {}).get("role")))
    if dataset == "eternity":
        from . import eternity

        result = eternity.report(view, filters or {}, offset, export)
        result.timestamp = str(now_datetime())[:19]
        return result
    from . import snapshot

    # Report responses are private, permission-bound snapshots.  A page load
    # can therefore reuse the last successful response without touching the
    # source DocTypes.  ``refresh=1`` deliberately bypasses this cache.
    cache_filters = filters or {}
    resolved = scope()
    if frappe.session.user != roles.ADMIN or cache_filters.get("role"):
        return _personal_report(resolved, view, cache_filters, offset, export, refresh)
    cache_key = snapshot.report_key(
        view,
        cache_filters,
        offset,
        resolved.users,
        cache_filters.get("role") if isinstance(cache_filters, dict) else "",
    )
    if not cint(refresh) and not cint(export):
        fallback_users = []
        if set(roles.actual_roles()) & {roles.ADMIN, roles.SYSTEM}:
            fallback_users.append(roles.ADMIN)
        # Prefer the exact metadata match from the latest scheduled bundle.
        # This keeps a permission-bound response usable when the scope set
        # changes and the hash-based key from an older fetch no longer lines
        # up, while still enforcing the stored scope in snapshot.py.
        month_to_date = bool(cint(cached) and period == "Month to date"
                             and cache_filters.get("target_period") != "Monthly")
        saved = snapshot.read_matching_report(
            frappe.session.user,
            view,
            cache_filters,
            resolved.users,
            fallback_users=fallback_users,
            offset=cint(offset),
            cache_key=cache_key,
            allow_earlier=bool(cint(cached) and (
                month_to_date or (view == "overview" and period in (None, "Available"))
                or (view == "sales" and period in (None, "Month to date")
                    and cache_filters.get("target_period") != "Monthly")
            )),
        )
        if not saved:
            saved = snapshot.read_report(cache_key)
        # Older bundles may contain a deliberately incomplete Conversion
        # response that timed out while calculating call metrics. Do not keep
        # serving that stale envelope after the faster cohort query is
        # available.
        if view == "conversion" and isinstance(saved, dict) and saved.get("groups", {}).get("call_query_unavailable"):
            saved = None
        # Reuse a nearby report only for cache-only page/tab loads. Apply
        # Filters must execute the requested filter set instead of silently
        # showing the previous range or team.
        if (not saved and cint(cached) and not month_to_date and period != "Custom"
                and view not in ("overview", "sales")):
            saved = snapshot.read_latest_report(
                frappe.session.user,
                view,
                resolved.users,
                fallback_users=fallback_users,
                allow_unscoped=bool(fallback_users),
                filters=cache_filters,
            )
        if saved and view == "targets" and not cint(offset):
            try:
                return _complete_target_register(saved, resolved.users, cache_filters.get("role"))
            except Exception:
                # An unavailable legacy breakdown must not hide the last good report.
                frappe.log_error(title="Vobiz target register backfill failed")
        if saved:
            return saved
        if cint(cached):
            return None
    result = Report(cache_filters, offset, export).render(view)
    result.timestamp = str(now_datetime())[:19]
    if not cint(export):
        snapshot.write_report(
            cache_key,
            result,
            {
                "user": frappe.session.user,
                "view": view,
                "filters": cache_filters,
                "period": period,
                "offset": int(offset or 0),
                "scope_users": sorted(resolved.users) if resolved.users is not None else None,
            },
        )
    return result


@frappe.whitelist()
def play_recording(call_log):
    """Reauthorize the call on every range request before the existing streaming service."""
    check_session()
    access = scope()
    name = text_value(call_log)
    if not name or not read_allowed(CALL):
        deny()
    with visibility.reporting(access):
        rows = visibility.listed(
            CALL, fields=["user", "reference_doctype"], filters={"name": name}, limit_page_length=1
        )
    if not rows or not rows[0].user or rows[0].reference_doctype not in (PATIENT, LEAD):
        deny()
    if not all(access.allows(k, {rows[0].user}) for k in ("view", "details", "recordings")):
        deny()
    from vobiz_ai.api.private_recordings import stream

    return stream(name)


@frappe.whitelist()
def legacy_activity(
    from_date=None,
    to_date=None,
    queue_source=None,
    agent_user=None,
    team=None,
    department=None,
    status_filter=None,
    lead_owner=None,
    include_calls=0,
    **kwargs,
):
    """The replaced Desk page's two RPCs must use the same scope as the current page."""
    check_session()
    # When the new Analytics app is disabled, the old Desk page is deliberately
    # restored. Use its original data provider in that mode. The legacy page
    # sends checkbox values as JSON arrays, while the new report endpoint uses
    # scalar filters, so routing that request through Report would reject an
    # empty value such as ``[]`` as an unauthorized team.
    from . import snapshot

    if not snapshot.status().get("analytics_enabled", True):
        return console._analytics_data(
            from_date=from_date,
            to_date=to_date,
            status_filter=status_filter,
            queue_source=queue_source,
            agent_user=agent_user,
            lead_owner=lead_owner,
            team=team,
            department=department,
            agent=console._agent_context(),
            include_calls=include_calls,
            call_limit=kwargs.get("call_limit", 50),
            call_offset=kwargs.get("call_offset", 0),
            unique_only=kwargs.get("unique_only", 0),
            calls_only=kwargs.get("calls_only", 0),
        )
    if lead_owner or any(
        kwargs.get(k)
        for k in ("export", "user", "users", "role", "agent", "call_offset", "filters", "dataset")
    ):
        deny()
    filters = dict(
        from_date=from_date,
        to_date=to_date,
        queue=queue_source,
        agent=agent_user,
        team=team,
        department=department,
        status=status_filter,
    )
    data = report("activity", filters)
    return dict(
        summary=data.stats,
        filtered_summary=data.stats,
        agents=data.groups.get("call_agents", []),
        calls=data.rows if cint(include_calls) and data.call_details else [],
        has_more_calls=data.more,
        daily=[dict(day=k, calls=v) for k, v in data.groups.get("attempts", {}).items()],
    )
