"""Incremental dashboard refresh. Only compact dependency signatures go into the archive."""

import hashlib
import json
from collections import Counter, defaultdict
from datetime import timedelta

import frappe
from frappe.utils import getdate

from . import api, targets

# Some providers deliberately write without advancing modified. Check the report
# inputs as well as the document identifiers. No field values leave MariaDB here.
SOURCES = {
    api.CALL: (
        "creation",
        """user reference_doctype reference_name direction status call_status
        dial_status hangup_cause billsec call_flow answer_time end_time duration disposition
        recording_status transcript_status customer_number medical_department patient_medical_department""",
    ),
    api.LEAD: (
        "creation",
        """lead_owner lead_name team status sr_lead_platform sr_lead_pipeline
        source sr_source_patient""",
    ),
    api.PE: (
        "encounter_date",
        """company patient created_by_agent docstatus status sr_encounter_status
        sr_encounter_type sr_sales_type sr_encounter_place sr_encounter_source sr_pe_deptt
        medical_department sr_delivery_type po_total_paid po_total_requested po_total_allocated
        po_payment_status po_total_unallocated sr_source_crm_lead pe_shipkia_shipment pe_shipkia_stage
        pe_shipkia_status pe_shipkia_delivered_on pe_shipkia_awb_number""",
    ),
    api.PATIENT: (
        None,
        """created_by_agent sr_medical_department sr_followup_day sr_followup_id
        sr_followup_status""",
    ),
    api.SHIP: (
        None,
        """company patient_encounter replaces_shipment normalized_status shipkia_stage
        shipkia_status shipkia_delivered_on shipkia_awb_number last_synced_on""",
    ),
    "SR Order Item": (None, "parent parenttype parentfield sr_item_qty sr_item_rate sr_item_amount"),
    "SR Multi Mode Payment": (
        None,
        """parent parenttype parentfield mmp_paid_amount mmp_verified_amount
        mmp_payment_verification_status mmp_mode_of_payment mmp_orchestrator_status""",
    ),
    api.MAPPING: (
        None,
        "enabled user team team_leader sr_medical_department pipeline queue_source "
        + " ".join(targets.COLUMNS),
    ),
}

DEPENDENCIES = {
    "overview": (api.PE, "SR Order Item", api.LEAD, api.PATIENT, api.CALL),
    "encounters": (api.PE,),
    "sales": (api.PE, "SR Order Item", "SR Multi Mode Payment", api.SHIP),
    "shipping": (api.PE, "SR Order Item", api.SHIP, api.PATIENT),
    "targets": (api.PE, "SR Order Item"),
    "leads": (api.LEAD, api.PE, "SR Order Item", api.CALL),
    "patients": (api.PATIENT, api.PE, "SR Order Item", api.CALL),
    "activity": (api.CALL, api.LEAD, api.PATIENT),
    "agents": (),
}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()
    ).hexdigest()


def source_versions():
    versions = {}
    for dt, (date_field, fields) in SOURCES.items():
        columns = set(frappe.db.get_table_columns(dt))
        selected = ["name", "owner", "creation", *fields.split()]
        if dt != api.MAPPING:
            selected.append("modified")
        if date_field and date_field not in selected:
            selected.append(date_field)
        inputs = ",".join(f"`{col}`" for col in selected if col in columns)
        day = f"date(`{date_field}`)" if date_field else "'*'"
        source = f"`tab{dt}`"
        if dt in ("SR Order Item", "SR Multi Mode Payment"):
            source = f"(select c.*,p.encounter_date as va_day from `tab{dt}` c join `tabPatient Encounter` p on p.name=c.parent where c.parenttype='Patient Encounter') x"
            day = "va_day"
        # An order-independent checksum detects row edits, moves and deletions.
        # Transfer one version per day, including a separate group for undated rows.
        rows = frappe.db.sql(f"""select day_key,count(*),sum(sig),bit_xor(sig)
            from (select {day} as day_key, crc32(json_array({inputs})) as sig
                  from {source}) as src group by day_key""")
        versions[dt] = {str(d): digest(values) for d, *values in rows}
    # Presence changes should only invalidate the two views displaying it.
    versions["presence"] = frappe.db.sql("""select name, availability_status, accept_calls, last_status_at
        from `tabVobiz User Mapping` where enabled=1 order by name""")
    return versions


def access_version(permissions):
    """Recheck Frappe rights and effective assignments before reusing a result."""
    from privacy_shield.policy import current_capabilities

    privileges = {}
    for dt in [*api.TYPES, "Company"]:
        if api.read_allowed(dt):
            privileges[dt] = [
                api.compiled(dt, "name"),
                sorted(api.get_permitted_fields(dt, permission_type="read")),
                bool(frappe.has_permission(dt, "export")),
            ]
    if api.MAPPING not in privileges and api.scoped_targets(permissions):
        privileges[api.MAPPING] = "scoped-targets-v1"
    if api.CALL not in privileges and permissions.users:
        # Invalidate old scoped reports that omitted Conversion's call totals.
        privileges[api.CALL] = "summary-v1"
    for child in ("SR Order Item", "SR Multi Mode Payment"):
        privileges[child] = sorted(
            api.get_permitted_fields(child, parenttype=api.PE, permission_type="read")
        )
    return digest(
        [
            frappe.session.user,
            sorted(frappe.get_roles()),
            privileges,
            permissions.config,
            permissions.dimensions,
            sorted(permissions.own),
            permissions.teams,
            permissions.mappings,
            permissions.names,
            {k: sorted(v) for k, v in permissions.members.items()},
            {k: sorted(v) if v is not None else None for k, v in permissions.grants.items()},
            current_capabilities().view_full,
            api.companies(),
            frappe.conf.get("vobiz_analytics_encounter_tracking_company"),
        ]
    )


def signature(view, report, versions, access, today):
    start, end = report.start, report.end
    if report.f.comparison == "previous":
        start -= report.stop - start
    deps = set(DEPENDENCIES[view]) | {api.MAPPING}
    if report.f.channel == "Dispatched":
        deps.add(api.SHIP)
    if report.f.followup:
        deps.add(api.PATIENT)
    parts = {}
    conversion = view == "leads" or (view == "overview" and report.f.motion == "Fresh")
    for dt in deps:
        values = versions[dt]
        if dt in (api.MAPPING, api.SHIP, api.PATIENT) or view == "activity" and dt == api.LEAD:
            parts[dt] = values
            continue
        through = (
            min(end + timedelta(days=30), today)
            if conversion and dt in (api.PE, "SR Order Item")
            else end
        )
        parts[dt] = {d: v for d, v in values.items() if str(start) <= d <= str(through)}
    # Indirect links can change on a different day than the call or encounter.
    if getattr(getattr(report, "permissions", None), "dimensions", None):
        for dt in (api.LEAD, api.PATIENT, api.PE):
            parts[dt] = versions[dt]
    # Lead maturity changes even if no documents were saved overnight.
    if view in ("overview", "agents"):
        parts["presence"] = versions.get("presence")
    if conversion:
        parts["mature_before"] = min(today - timedelta(days=30), report.stop)
    users = sorted(report.users) if report.users is not None else None
    return digest([1, view, report.start, report.end, report.f, report.offset, users, access, parts])


class DailyCache:
    """Worker-only, site-scoped cache. A miss recomputes a day from the authorised query."""

    def __init__(self, versions, access):
        self.versions = versions
        self.access = access

    def collect(self, report, dt, metric, load, *, priced=False):
        # Include every non-date filter, the effective user set and permission version.
        # Only scope/queue/direction and exact-record filters affect call aggregates.
        # Do not repeat them for each payment, cohort, or status selection.
        filters = {k: report.f.get(k) for k in ("queue", "direction", "record", "department", "motion")}
        if dt == api.CALL and metric.startswith("cohort-"):
            filters = {}
        users = sorted(report.users) if report.users is not None else None
        if dt != api.CALL:
            filters = {k: v for k, v in report.f.items() if k not in ("from_date", "to_date")}
            if report.f.followup:
                filters["_patient_version"] = self.versions[api.PATIENT]
            if report.dispatch_ids is not None:
                filters["_dispatched"] = sorted(report.dispatch_ids)
        root = digest(
            [1, self.access, report.view, report.selected_role, users, report.company, filters, metric]
        )
        versions = self.versions[dt]
        if dt == api.PE and priced:
            versions = {
                day: digest([version, self.versions["SR Order Item"].get(day)])
                for day, version in versions.items()
            }
        keys = {
            day: f"va-day:{root}:{day}:{version}"
            for day, version in versions.items()
            if str(report.start) <= day <= str(report.end)
        }
        result = {}
        missing = []
        for day, key in keys.items():
            rows = frappe.cache.get_value(key, expires=True)
            if rows is None:
                missing.append(day)
            else:
                result[day] = rows
        # Cap cold activity sorts and checkpoint finished batches so a retry
        # after a query timeout can pick up the days that are still missing.
        batch_size = 7 if metric == "activity" else max(1, len(missing))
        missing.sort()
        for i in range(0, len(missing), batch_size):
            days = missing[i : i + batch_size]
            pending = {day: [] for day in days}
            for row in load(days):
                pending[str(row.pop("slice_day"))].append(row)
            for day, rows in pending.items():
                frappe.cache.set_value(keys[day], rows, expires_in_sec=14 * 86400)
            result.update(pending)
        return [(day, row) for day in sorted(result) for row in result[day]]

    def encounters(self, report, fields, query, grouping, *, priced=False):
        # Keep the authorised query and original dimensions, adding a day
        # only for the worker. Existing additive rollups consume the rows.
        def load(days):
            return api.run(f"""select {fields}, e.encounter_date as slice_day
                from ({query}) e where {ranges(days, 'e.encounter_date')}
                group by {grouping},slice_day""")

        metric = ["encounters", bool(priced), report.overview and (report.end - report.start).days > 69]
        return [row for _, row in self.collect(report, api.PE, metric, load, priced=priced)]

    def shipments(self, report, resolve, ids_only, priced, followups):
        # Replacement legs can point across days, and patient assignments have
        # no encounter date. Revalidate those dependencies across the whole range.
        metric = [
            "shipments",
            priced,
            ids_only,
            self.versions[api.SHIP],
            self.versions[api.PATIENT] if followups else None,
        ]

        def load(days):
            for day in days:
                chunk = resolve(f"where e.encounter_date = '{getdate(day)}'")
                chunk.slice_day = day
                yield chunk

        return [chunk for _, chunk in self.collect(report, api.PE, metric, load, priced=priced)]

    def overview(self, report, query, bucket):
        unrestricted = report.users is None
        connected = "coalesce(billsec,0)>0" if unrestricted else f"({bucket})='connected'"

        def load(days):
            source = call_plan(query, days, self.versions[api.CALL], report.users)
            return api.run(
                f"""select date(creation) slice_day,{"null" if unrestricted else "user"} as user,
                sum(reference_doctype='CRM Lead') lead_calls,
                sum(reference_doctype='Patient') patient_calls,
                sum(reference_doctype='CRM Lead' and ({connected})) lead_connected,
                sum(reference_doctype='Patient' and ({connected})) patient_connected
                from ({source}) logs where {ranges(days)} group by 1,2""",
                timeout=120,
            )

        agents = {}
        for _, row in self.collect(report, api.CALL, "overview", load):
            item = agents.setdefault(row.user, frappe._dict(user=row.user))
            for field in ("lead_calls", "patient_calls", "lead_connected", "patient_connected"):
                item[field] = (item.get(field) or 0) + (row[field] or 0)
        if unrestricted:
            api.overview_calls(report.out.stats, agents.values())
            report.out.groups.call_query_unavailable = True
            return []
        return list(agents.values())

    def activity(self, report, query, bucket, talk, distinct):
        def load(days):
            source = call_plan(query, days, self.versions[api.CALL], report.users)
            # Keep exact cross-day distinct counts. Only opaque contact identifiers
            # enter the private working cache, never numbers or call log details.
            for row in api.run(
                f"""select date(creation) slice_day,user,count(*) attempts,
                sum(reference_doctype='CRM Lead') lead_calls, sum(reference_doctype='Patient') patient_calls,
                sum(outcome='connected') connected,sum(if(outcome='connected',seconds,0)) talk,
                sum(outcome='busy') busy, sum(outcome='failed') failed,sum(outcome='no_answer') no_answer,
                sum(outcome='cancelled') cancelled,sum(outcome='other') other,max(creation) last_call,
                count(distinct contact) contact_count,group_concat(distinct contact separator '') contacts
                from (select creation,user,reference_doctype,{bucket} outcome,{talk} seconds,
                      left(sha2(weight_string(({distinct})),256),32) contact
                      from ({source}) logs where {ranges(days)}) q group by 1,2""",
                timeout=120,
            ):
                if len(row.contacts or "") != 32 * row.contact_count:
                    raise RuntimeError("Incomplete activity contact group. Check group_concat_max_len.")
                yield row

        totals, attempts, agents, contacts = Counter(), Counter(), {}, set()
        by_agent = defaultdict(set)
        for day, row in self.collect(report, api.CALL, "activity", load):
            ids = row.contacts or ""
            batch = {ids[i : i + 32] for i in range(0, len(ids), 32)}
            contacts.update(batch)
            if report.users is not None:
                by_agent[row.user].update(batch)
            attempts[day] += row.attempts
            agent = agents.setdefault(row.user, frappe._dict(user=row.user, last_call=row.last_call))
            agent.last_call = max(agent.last_call, row.last_call)
            for field in (
                "attempts",
                "lead_calls",
                "patient_calls",
                "connected",
                "talk",
                "busy",
                "failed",
                "no_answer",
                "cancelled",
                "other",
            ):
                qty = row[field] or 0
                totals[field] += qty
                if field in ("attempts", "lead_calls", "patient_calls", "connected", "talk"):
                    agent[field] = (agent.get(field) or 0) + qty
        for user, agent in agents.items():
            agent.contacts = len(by_agent[user])
        stats = {
            k: totals[k]
            for k in (
                "lead_calls",
                "patient_calls",
                "connected",
                "talk",
                "busy",
                "failed",
                "no_answer",
                "cancelled",
                "other",
            )
        }
        report.out.stats.update(calls=totals["attempts"], contacts=len(contacts), **stats)
        report.out.groups.attempts = dict(attempts)
        return list(agents.values())

    def cohort(self, report, dt, clauses, values):
        def load(days):
            source = call_plan("from `tabVobiz Call Log`", days, self.versions[api.CALL], report.users)
            return frappe.db.sql(
                f"""select date(creation) slice_day,count(*) attempted,
                sum(coalesce(billsec,0)>0 or status in ('Connected','Completed')
                    or call_status in ('Connected','Completed')) contacted
                {source} where {' and '.join(clauses)} and ({ranges(days)}) group by 1""",
                values,
                as_dict=True,
            )

        rows = self.collect(report, api.CALL, "cohort-" + dt, load)
        report.out.stats.update(
            attempted=sum(r.attempted for _, r in rows),
            contacted=sum(r.contacted or 0 for _, r in rows) if rows else None,
        )


def call_plan(query, days, versions, users):
    # MariaDB can choose hundreds of thousands of random index lookups for
    # a broad cold start. Keep the indexes for incremental ranges and small teams.
    if len(days) > 7 and len(days) * 3 >= len(versions) and (users is None or len(users) > 1):
        table = "from `tabVobiz Call Log`"
        return query.replace(table, table + " use index ()", 1)
    return query


def ranges(days, field="creation"):
    """Collapse consecutive days into sargable half-open creation ranges."""
    spans = []
    for day in sorted(getdate(d) for d in days):
        if not spans or spans[-1][1] != day:
            spans.append([day, day])
        spans[-1][1] = day + timedelta(days=1)
    return " or ".join(f"({field} >= '{a}' and {field} < '{b}')" for a, b in spans) or "0"
