"""Analytics-only read scope and the site's pipeline and department boundaries."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

import frappe
from frappe.core.doctype.user_permission.user_permission import get_user_permissions
from frappe.model.db_query import DatabaseQuery
from frappe.core.doctype.server_script.server_script_utils import get_server_script_map

from . import roles

PIPELINE = "SR Lead Pipeline"
DEPARTMENT = "Medical Department"
LEAD = "CRM Lead"
PATIENT = "Patient"
ENCOUNTER = "Patient Encounter"
CALL = "Vobiz Call Log"
MAPPING = "Vobiz User Mapping"
SOURCES = {LEAD, PATIENT, ENCOUNTER, CALL, MAPPING, "Shipment Tracking Shipment"}
MANAGER_READ = SOURCES | {
    PIPELINE,
    DEPARTMENT,
    "Company",
    "SR Lead Source",
    "SR Followup ID",
    "SR Sales Type",
}
_context = ContextVar("analytics_access", default=None)


@contextmanager
def reporting(access):
    token = _context.set(access)
    try:
        yield
    finally:
        _context.reset(token)


def manager_read(dt):
    access = _context.get()
    return (
        dt in MANAGER_READ
        and access is not None
        and access.current == roles.SYSTEM
        and access.actor == frappe.session.user
    )


def encounter_company_scope():
    """Explicit company filters on readable encounters confer no Company document access."""
    access = _context.get()
    if (
        not access
        or access.actor != frappe.session.user
        or access.current not in {roles.TM, roles.TL, roles.REPEAT_TL, roles.AGENT, roles.REPEAT}
        or not access.users
    ):
        return set(), set()
    companies = {
        row.doc for row in get_user_permissions().get("Company", []) if row.applicable_for == ENCOUNTER
    }
    return companies, access.users


def literals(values):
    return ", ".join(frappe.db.escape(v, percent=False) for v in sorted(values))


@dataclass(frozen=True)
class Dimensions:
    pipelines: tuple = ()
    departments: tuple = ()

    @classmethod
    def current(cls):
        permissions = get_user_permissions()

        def allowed(key):
            return tuple(
                sorted(
                    {
                        row.doc
                        for row in permissions.get(key, [])
                        if not row.applicable_for or row.applicable_for in SOURCES | {key}
                    }
                )
            )

        result = cls(allowed(PIPELINE), allowed(DEPARTMENT))
        return result if result.pipelines or result.departments else None

    def check(self, pipeline=None, department=None):
        if (pipeline and self.pipelines and pipeline not in self.pipelines) or (
            department and self.departments and department not in self.departments
        ):
            roles.deny()

    def condition(self, dt, table):
        """Filter source rows before totals, pagination, exports and drill-downs.

        A blank link is not proof of permission. Patient and lead queues use
        their actual references, not the (often empty) call metadata.
        """
        p = literals(self.pipelines)
        d = literals(self.departments)
        clauses = []
        if dt == ENCOUNTER:
            if d:
                clauses.append(
                    f"coalesce(nullif({table}.sr_pe_deptt,''),{table}.medical_department) in ({d})"
                )
            if p:
                clauses.append(
                    f"{table}.sr_source_crm_lead in (select name from `tabCRM Lead` where sr_lead_pipeline in ({p}))"
                )
        elif dt == LEAD:
            if p:
                clauses.append(f"{table}.sr_lead_pipeline in ({p})")
            if d:
                clauses.append(f"""({table}.sr_source_patient in
                    (select name from `tabPatient` where sr_medical_department in ({d}))
                    or {table}.name in (select sr_source_crm_lead from `tabPatient Encounter`
                    where coalesce(nullif(sr_pe_deptt,''),medical_department) in ({d})))""")
        elif dt == PATIENT:
            if d:
                clauses.append(f"{table}.sr_medical_department in ({d})")
            if p:
                clauses.append(f"""({table}.name in (select pe.patient from `tabPatient Encounter` pe
                    join `tabCRM Lead` l on l.name=pe.sr_source_crm_lead where l.sr_lead_pipeline in ({p}))
                    or {table}.name in (select sr_source_patient from `tabCRM Lead` where sr_lead_pipeline in ({p})))""")
        elif dt == CALL:
            if d:
                for field in ("medical_department", "patient_medical_department"):
                    clauses.append(f"(ifnull({table}.{field},'')='' or {table}.{field} in ({d}))")
            # Materialize permitted reference pairs once so MariaDB can use
            # the call log's (reference_doctype, reference_name) index.
            queues = " union all ".join(
                f"select '{queue}' kind,ref.name from `tab{queue}` ref where {self.condition(queue, 'ref')}"
                for queue in (LEAD, PATIENT)
            )
            clauses.append(
                f"({table}.reference_doctype,{table}.reference_name) in "
                f"(select kind,name from ({queues}) permitted)"
            )
        return " and ".join(clauses) or "1=1"

    def roster(self, mappings, users):
        # Legacy mappings often have no pipeline. Only show those agents
        # when there is a matching record, never infer all-pipeline access.
        visible = {}
        candidates = {}
        # CRM-only mappings clear the Patient queue's department fields on save.
        # Use only explicit department assignments for Vobiz User Mapping, and
        # only for agents already in scope with an assigned pipeline.
        missing = [
            uid
            for uid, m in mappings.items()
            if self.departments
            and (users is None or uid in users)
            and m.pipeline
            and (not self.pipelines or m.pipeline in self.pipelines)
            and not m.sr_medical_department
            and not m.sr_medical_departments
        ]
        assigned = {}
        if missing:
            for uid, department in frappe.db.sql(
                """select user,for_value from `tabUser Permission`
                   where user in %s and allow=%s and applicable_for=%s and apply_to_all_doctypes=0""",
                (tuple(missing), DEPARTMENT, MAPPING),
            ):
                assigned.setdefault(uid, set()).add(department)
        for uid, m in mappings.items():
            if users is not None and uid not in users:
                continue
            departments = assigned.get(uid, set()) or set((m.sr_medical_departments or "").splitlines())
            if m.sr_medical_department:
                departments.add(m.sr_medical_department)
            if self.departments and departments and not departments.intersection(self.departments):
                continue
            if self.pipelines and m.pipeline and m.pipeline not in self.pipelines:
                continue
            row = frappe._dict(m)
            if self.departments:
                allowed = sorted(departments.intersection(self.departments))
                row.sr_medical_departments = "\n".join(allowed)
                if row.sr_medical_department not in allowed:
                    row.sr_medical_department = allowed[0] if allowed else None
            if (self.pipelines and not m.pipeline) or (self.departments and not departments):
                candidates[uid] = row
            else:
                visible[uid] = row
        for dt, field in (
            (ENCOUNTER, "created_by_agent"),
            (LEAD, "lead_owner"),
            (PATIENT, "created_by_agent"),
        ):
            if not candidates:
                break
            query = f"""select distinct src.{field} from `tab{dt}` src
                where src.{field} in ({literals(candidates)}) and {self.condition(dt, 'src')}"""
            for (uid,) in frappe.db.sql(query):
                if uid in candidates:
                    visible[uid] = candidates.pop(uid)
        return visible


class AnalyticsQuery(DatabaseQuery):
    """Read only server-selected analytics columns, without granting Desk rights."""

    def _set_permission_map(self, doctype, parent_doctype=None):
        if manager_read(doctype):
            self.permission_map[doctype] = "read"
        else:
            super()._set_permission_map(doctype, parent_doctype)

    def apply_fieldlevel_read_permissions(self):
        if not manager_read(self.doctype):
            return super().apply_fieldlevel_read_permissions()
        # Only plain, fixed field lists are accepted on the manager path.
        allowed = set(self.doctype_meta.get_valid_columns())
        if any(
            f not in allowed
            or self.doctype_meta.get_field(f)
            and self.doctype_meta.get_field(f).permlevel
            for f in self.fields
        ):
            roles.deny()

    def get_permission_query_conditions(self):
        # These Desk hooks implement owner/team visibility. Inside manager
        # reports Access supplies that boundary. Preserve all other hooks,
        # including archived-lead exclusions, privacy checks and site scripts.
        if not manager_read(self.doctype):
            return super().get_permission_query_conditions()
        owner_hooks = {
            LEAD: "sriaas_clinic.api.crm_lead.access.crm_lead_pqc",
            CALL: "vobiz_ai.permissions.get_call_log_permission_query_conditions",
            ENCOUNTER: "mobile_app.online_permissions.encounter_query",
        }
        conditions = []
        hooks = frappe.get_hooks("permission_query_conditions", {})
        for method in hooks.get(self.doctype, []) + hooks.get("*", []):
            if method != owner_hooks.get(self.doctype):
                conditions.append(frappe.call(frappe.get_attr(method), self.user, doctype=self.doctype))
        script = get_server_script_map().get("permission_query", {}).get(self.doctype)
        if script:
            conditions.append(
                frappe.get_doc("Server Script", script).get_permission_query_conditions(self.user)
            )
        return " and ".join(f"({c})" for c in conditions if c)

    def build_match_conditions(self, as_condition=True):
        if not manager_read(self.doctype):
            return super().build_match_conditions(as_condition)
        self.match_conditions = []
        self.match_filters = []
        self.add_user_permissions(get_user_permissions())
        if not as_condition:
            return self.match_filters
        return " and ".join(
            f"({c})" for c in [*self.match_conditions, self.get_permission_query_conditions()] if c
        )

    def build_conditions(self):
        super().build_conditions()
        access = _context.get()
        if access and access.dimensions:
            if self.doctype == MAPPING:
                users = access.mappings
                self.conditions.append(
                    f"`tabVobiz User Mapping`.user in ({literals(users)})" if users else "1=0"
                )
            else:
                self.conditions.append(access.dimensions.condition(self.doctype, f"`tab{self.doctype}`"))


def listed(dt, **kwargs):
    if _context.get() is None:
        return frappe.get_list(dt, **kwargs)
    return AnalyticsQuery(dt).execute(**kwargs)
