"""Read a local, private analytics copy. No ERP credentials, background sync or document writes."""

from datetime import timedelta
from pathlib import Path

import frappe
from frappe.utils import cint

from . import api, roles
import json
from collections import defaultdict


# The original saved copy grouped pre-dispatch cancellations under Excluded.
CANCELLED = """(coalesce(sr_encounter_place,'') <> 'OPD' and
    regexp_matches(lower(concat_ws(' ', pe_shipkia_stage, pe_shipkia_status)),getvariable('cancelled_pattern')))"""
SHIPPED = "(nullif(pe_shipkia_shipment,'') is not null or sr_delivery_type in ('Courier','By Courier'))"


def _path():
    return Path(frappe.get_site_path("private", "vobiz_analytics", "eternity.duckdb")).resolve()


def _approved_origin():
    """Only this private copy may opt in to the site's configured HTTPS origin."""
    try:
        origin = _path().with_name("allowed_origin").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    configured = str(frappe.conf.get("host_name") or "").rstrip("/")
    if origin.startswith("https://") and origin == configured:
        return origin
    return None


def _trusted_request(req):
    headers = req.headers
    # ProxyFix can replace remote_addr with the public client address.
    original = req.environ.get("werkzeug.proxy_fix.orig") or {}
    peer = original.get("REMOTE_ADDR", req.remote_addr)
    if peer not in ("127.0.0.1", "::1"):
        return False
    host = req.host.lower()
    if host.split(":")[0] in ("localhost", "127.0.0.1", "site1.local"):
        return not any(headers.get(h) for h in ("Forwarded", "X-Forwarded-Host", "X-Forwarded-For"))

    origin = _approved_origin()
    return bool(
        origin
        and req.method == "POST"
        and "https://" + host == origin
        and headers.get("Origin") == origin
        and headers.get("X-Forwarded-Host") == host
        and headers.get("X-Forwarded-Proto") == "https"
        and headers.get("X-Forwarded-For")
        and not headers.get("Forwarded")
        and headers.get("Sec-Fetch-Site", "same-origin") == "same-origin"
    )


def available():
    req = getattr(frappe.local, "request", None)
    return bool(
        frappe.local.site == "site1.local"
        and frappe.session.user == "Administrator"
        and req
        and _trusted_request(req)
        and _path().is_file()
    )


def _db():
    if not available():
        api.deny()
    import duckdb

    return duckdb.connect(
        str(_path()),
        read_only=True,
        config={"threads": 2, "memory_limit": "512MB", "enable_external_access": False},
    )


def _rows(db, sql, params=None):
    result = db.execute(sql, params or [])
    cols = [c[0] for c in result.description]
    return [frappe._dict(zip(cols, row)) for row in result.fetchall()]


def _access(db):
    # These are remote role memberships used solely for filtering. No local login is granted.
    members = defaultdict(set)
    names = {}
    config = roles.policy()
    aliases = roles.role_map(config)
    records, teams = json.loads(_path().with_name("roster.json").read_text())
    for uid, full, role, enabled, _leader in records:
        if role in aliases and enabled:
            members[uid].add(aliases[role])
            names[uid] = full
    agents = {
        r.user: r
        for r in _rows(
            db, 'select "user",full_name,team,team_leader,sr_medical_department,pipeline from agents'
        )
    }
    active = {r["name"]: r["team_lead"] for r in teams if r["is_active"]}
    access = roles.Access(roles.ADMIN, {roles.ADMIN}, config, members, agents, active, names)
    access.historical = _rows(db, 'select "user", full_name from historical')
    return access


def _selected(access, role, f):
    if (
        f.agent
        and access.level_grants(role)["view"] is None
        and f.motion in (None, "", "All", "Fresh", "Repeat")
        and not f.team
        and not f.department
        and any(r.user == f.agent for r in access.historical)
    ):
        return {f.agent}
    users = access.narrow(role, f.agent, f.team, f.department, motion=f.motion)
    if f.lead_team and users is not None:
        users &= access.narrow(role, f.agent, f.lead_team, motion=f.motion)
    return users


def options(selected=""):
    with _db() as db:
        access = _access(db)
        users = access.narrow(selected)
        mappings = access.filters(users)
        historical = {r.user: r for r in access.historical if users is None or r.user in users}
        historical.update({r.user: r for r in access.unmapped_leaders(users)})
        meta = _rows(db, "select * from meta")[0]
        choices = {
            key: []
            if users is not None
            else [r[0] for r in db.execute(f"select name from {key} order by name").fetchall()]
            for key in ("departments", "sales_types", "sources", "pipelines", "followups")
        }
        if users is not None:
            choices["departments"] = sorted(
                {m.sr_medical_department for m in mappings if m.sr_medical_department}
            )
        return dict(
            cutoff=meta.cutoff,
            demo=True,
            demo_available=True,
            first_day=meta.first_day,
            today=meta.cutoff[:10],
            timezone="Asia/Kolkata",
            company=meta.company,
            companies=[dict(name=meta.company, default_currency=meta.currency)],
            **access.menu(selected),
            edit=False,
            mappings=mappings,
            historical=list(historical.values()),
            scope="Filtered by role" if selected else "All agents",
            user=frappe.session.user,
            access={dt: True for dt in api.TYPES},
            views=list(api.VIEWS),
            earnings=[],
            **choices,
        )


def report(view, filters, offset, export):
    if view not in api.VIEWS or cint(export) or not 0 <= cint(offset) <= 5000000:
        api.deny()
    with _db() as db:
        return Snapshot(db, view, filters, cint(offset)).render()


class Snapshot:
    def __init__(self, db, view, filters, offset):
        self.db, self.view, self.offset = db, view, offset
        f = self.f = frappe._dict({k: api.text_value(v) for k, v in filters.items()})
        meta = self.one("select * from meta")
        start, end = api.dates(f)
        if (
            f.company
            and f.company != meta.company
            or str(start) < meta.first_day
            or str(end) > meta.cutoff[:10]
        ):
            frappe.throw("Choose a date inside the saved period.")
        if view == "patients":
            f.sales_type = "Repeat"
        elif f.motion in ("Fresh", "Repeat"):
            f.sales_type = f.motion
        if f.channel in ("OPD", "Online"):
            f.place = f.channel
        if f.queue == "Discontinued":
            f.queue = "CRM Lead"
        self.out = frappe._dict(
            timestamp=meta.cutoff,
            currency=meta.currency,
            rows=[],
            more=False,
            exportable=False,
            stats=frappe._dict(),
            groups=frappe._dict(),
        )
        self.stats, self.groups = self.out.stats, self.out.groups
        # Each connection gets its own temporary views. Only fixed keys and SQL names are used.
        for key, value in (
            ("first", start),
            ("stop", end + timedelta(days=1)),
            ("saved_date", meta.cutoff[:10]),
        ):
            db.execute(f'set variable "{key}" = ?', [value])
        for key in (
            "agent",
            "team",
            "sales_type",
            "place",
            "kind",
            "origin",
            "source",
            "department",
            "followup",
            "pipeline",
            "lead_team",
            "record",
            "queue",
            "direction",
            "search",
            "status",
        ):
            if f.get(key):
                db.execute(f'set variable "{key}" = ?', [f[key]])
        access = _access(db)
        self.users = _selected(access, f.role, f)
        if view == "overview" or (view == "encounters" and not self.offset):
            self.scorecard_mappings = access.filters(self.users)
            self.scorecard_role = f.role or access.current
        self.out.call_details = access.allows("details", self.users, f.role)
        if view == "activity" and not self.out.call_details and (f.record or self.offset):
            api.deny()
        if self.users is not None:
            db.execute(
                "create temp table selected_users as select unnest(?::varchar[]) as uid",
                [sorted(self.users)],
            )
        self.scope()

    def rows(self, sql):
        return _rows(self.db, sql)

    def one(self, sql):
        return self.rows(sql)[0]

    def counts(self, table, col, unset="Unset"):
        return {
            k or unset: n
            for k, n in self.db.execute(
                f"select {col},count(*) from {table} group by 1 order by 2 desc,1"
            ).fetchall()
        }

    def page(self, sql):
        size = api.REGISTER_PAGE_SIZES.get(self.view, api.SIZE)
        rows = _rows(self.db, sql + " limit ? offset ?", [size + 1, self.offset])
        self.out.rows = rows[:size]
        self.out.more = len(rows) > size

    def scope(self):
        f, v = self.f, self.view

        def create(name, table, filters, conds=()):
            where = list(conds)
            for key, col in filters.items():
                if f.get(key):
                    where.append(f"{col}=getvariable('{key}')")
            self.db.execute(
                f"create temp view {name} as select * from {table} where "
                + (" and ".join(where) or "true")
            )

        mapped_dept = v in ("agents", "activity", "leads") and f.department
        create(
            "a",
            "agents",
            dict(
                team="team",
                agent='"user"',
                **({"department": "sr_medical_department"} if mapped_dept else {}),
            ),
            ['"user" in (select uid from selected_users)'] if self.users is not None else [],
        )

        def scoped(user, tab):
            cond = [f"{user} in (select uid from selected_users)"] if self.users is not None else []
            if f.team or mapped_dept:
                cond.append(f'{user} in (select "user" from a)')
            elif f.agent:
                cond.append(f"{user}=getvariable('agent')")
            if (
                v == "overview"
                and f.motion not in ("Fresh", "Repeat")
                and f.department
                and tab in ("leads", "activity")
            ):
                cond.append(
                    f"""{user} in (select "user" from a where sr_medical_department=getvariable('department'))"""
                )
            if v == tab and f.record:
                cond.append("name=getvariable('record')")
            return cond

        dates = "creation>=getvariable('first') and creation<getvariable('stop')"
        pe = scoped("created_by_agent", v if v in ("encounters", "shipping") else "sales")
        counting = v in api.COUNT_VIEWS
        kinds = api.ENCOUNTER_KINDS if counting else api.SALES_KINDS
        if f.kind and f.kind not in kinds:
            frappe.throw("Choose an encounter type available in this report.")
        pe.append(f"sr_encounter_type in {kinds}")
        if f.sales_type:
            match = "sr_sales_type=getvariable('sales_type')"
            pe.append(f"({match} or sr_encounter_type='Followup')" if counting else match)
        if v == "encounters" and f.status:
            pe.append("state=getvariable('status')")
        if f.channel == "Dispatched" or v == "shipping" or (v == "sales" and not self.offset):
            self.db.execute("set variable cancelled_pattern = ?", [api.CANCELLED_PATTERN])
        if f.channel == "Dispatched":
            pe.append("ship_state not in ('Excluded','Cancelled') and not (" + CANCELLED + ")")
        create(
            "eligible",
            "pe",
            dict(
                place="sr_encounter_place",
                kind="sr_encounter_type",
                department="department",
                origin="sr_encounter_source",
                followup="sr_followup_id",
            ),
            pe,
        )
        create("e", "eligible", {}, [dates.replace("creation", "encounter_date")])
        if v == "shipping" or (v == "sales" and not self.offset):
            # The saved stage already includes most undelivered shipments in transit.
            # Only promote unresolved exceptions, never a terminal or excluded shipment.
            self.db.execute("set variable ndr_pattern = ?", [api.NDR_PATTERN])
            self.db.execute(
                """create temp view tracked as
                select * replace (case when cancelled_shipment then 'Cancelled' when ndr then 'In transit' else ship_state end as ship_state) from (
                select *, """
                + CANCELLED
                + """ as cancelled_shipment, ship_state in ('In transit','Unknown')
                 and lower(trim(coalesce(pe_shipkia_status,''))) <> 'delivered'
                 and regexp_matches(lower(concat_ws(' ', pe_shipkia_stage, pe_shipkia_status)), getvariable('ndr_pattern')) as ndr
                from e where """
                + SHIPPED
                + ")"
            )
        create(
            "c",
            "calls",
            dict(queue="reference_doctype", direction="direction"),
            scoped('"user"', "activity") + [dates, "reference_doctype in ('CRM Lead','Patient')"],
        )
        create(
            "p",
            "patients",
            dict(department="sr_medical_department", followup="sr_followup_id"),
            scoped("created_by_agent", "patients"),
        )
        lead_conditions = scoped("lead_owner", "leads")
        if v == "leads" or v == "overview" and f.motion == "Fresh":
            conditions = ["sr_encounter_type in ('Order','Appointment')", "state='Completed'"]
            if v == "overview" and f.department:
                mapped = (
                    """(select "user" from a where sr_medical_department=getvariable('department'))"""
                )
                lead_conditions.append(f"lead_owner in {mapped}")
                conditions.append(f"created_by_agent in {mapped}")
            create("conversion_sales", "eligible", {}, conditions)
        lead = dict(pipeline="sr_lead_pipeline", source="source", lead_team="team")
        if v == "leads":
            lead["status"] = "status"
        create(
            "l",
            "leads",
            lead,
            lead_conditions
            + [dates]
            + (["starts_with(lower(lead_name),lower(getvariable('search')))"] if f.search else []),
        )

    def render(self):
        if not self.offset and self.view in ("sales", "overview"):
            self.stats.update(
                self.one("""select count(*) encounters,countif(state='Completed') completed,
                 countif(state='Draft') draft,countif(conflict) conflicts,
                 countif(order_amount>0) priced,
                 countif(sr_encounter_type='Order' and state='Completed' and order_amount is null) unpriced,
                 countif(state='Completed') sales_completed,countif(state='Draft') sales_drafts,
                 coalesce(sum(entered),0) entered,sum(sales) sales,sum(if(state='Draft',order_amount,0)) draft_value,sum(po_total_paid) paid,
                 sum(po_total_requested) requested,sum(po_total_allocated) allocated from e where sr_encounter_type<>'Followup'""")
            )
            for key, value in self.stats.items():
                if value is None:
                    self.stats[key] = 0
            if self.view == "sales":
                self.shipment_totals()
                self.groups.status = self.counts("e", "state")
                self.groups.payment = self.counts("e", "po_payment_status", "No status")
        if not self.offset and self.view in api.COUNT_VIEWS:
            agent = self.view == "encounters"
            rows = self.rows(f"""select sr_encounter_type,state,{"created_by_agent," if agent else ""}
                    count(*) qty from e group by all""")
            api.encounter_summary(
                self.out,
                rows,
                by_agent=agent,
                mappings=self.scorecard_mappings if agent else (),
                role=self.scorecard_role if agent else "",
                department=self.f.department,
            )
        if self.users is not None and not self.offset:
            self.filter_choices()
        getattr(self, self.view)()
        if not self.offset:
            api.set_register_total(self.out, self.view, self.f.status)
        return self.out

    def filter_choices(self):
        # These temporary views already include the selected role, team, dates and agent.
        values = defaultdict(set)

        def collect(table, **columns):
            fields = ",".join(f"list(distinct {col})" for col in columns.values())
            for key, items in zip(columns, self.db.execute(f"select {fields} from {table}").fetchone()):
                values[key].update(str(x) for x in items or () if x)

        if self.view in ("overview", "encounters", "sales", "shipping", "targets"):
            collect(
                "e",
                sources="sr_encounter_source",
                sales_types="sr_sales_type",
                followups="sr_followup_id",
            )
        if self.view == "leads" or self.view == "overview" and self.f.motion != "Repeat":
            collect("l", sources="source", pipelines="sr_lead_pipeline")
        if self.view == "patients" or self.view == "overview" and self.f.motion == "Repeat":
            collect("p", followups="sr_followup_id")
        self.groups.choices = {key: sorted(items)[:250] for key, items in values.items()}

    def overview(self):
        self.groups.amounts = {
            str(day): s
            for day, s in self.db.execute(
                "select encounter_date,sum(sales) from e where sr_encounter_type<>'Followup' group by 1"
            ).fetchall()
        }
        repeat = self.f.motion == "Repeat"
        all_queues = self.f.motion not in ("Fresh", "Repeat")
        if repeat:
            self.patient_conversion()
        elif not all_queues:
            self.lead_conversion()
        # One grouped scan per source, shared by the summary cards and team scorecard.
        records = self.rows(f"""with facts as (
              select coalesce(created_by_agent,'') uid,count(*) encounters,sum(if(sr_encounter_type='Followup',0,sales)) sales,countif(state='Completed') completed,
                countif(sr_encounter_type='Order') orders,countif(sr_encounter_type='Appointment') appointments,countif(sr_encounter_type='Followup') followups from e group by 1
              union all by name select coalesce("user",'') uid,count(*) calls,
                countif(reference_doctype='CRM Lead') lead_calls,countif(reference_doctype='Patient') patient_calls,
                countif(reference_doctype='CRM Lead' and outcome='connected') lead_connected,
                countif(reference_doctype='Patient' and outcome='connected') patient_connected from c group by 1
              union all by name select coalesce(lead_owner,'') uid,count(*) leads from l where {not repeat} group by 1
              union all by name select coalesce(created_by_agent,'') uid,count(*) patients from p where {all_queues} group by 1)
              select uid as "user",coalesce(sum(sales),0) sales,coalesce(sum(encounters),0) encounters,
               coalesce(sum(completed),0) completed,coalesce(sum(leads),0) leads,coalesce(sum(patients),0) patients,
               coalesce(sum(calls),0) calls,coalesce(sum(lead_calls),0) lead_calls,coalesce(sum(patient_calls),0) patient_calls,
               coalesce(sum(lead_connected),0) lead_connected,coalesce(sum(patient_connected),0) patient_connected,
               {{'Order':coalesce(sum(orders),0),'Appointment':coalesce(sum(appointments),0),'Followup':coalesce(sum(followups),0)}} as counts
               from facts group by uid""")
        api.overview_calls(self.stats, records)
        if all_queues:
            self.stats.leads = sum(row.leads for row in records)
            self.stats.patients = sum(row.patients for row in records)
        by_user = {r.user: r for r in records}
        api.team_scorecard(
            self.out, by_user, self.scorecard_mappings, self.scorecard_role, self.f.department
        )
        for m in self.rows('select "user",availability_status from a'):
            if m.user in by_user:
                by_user[m.user].availability_status = m.availability_status

    def encounters(self):
        self.page(
            """select name,encounter_date,created_by_agent,docstatus,status,sr_encounter_status,state,
              sr_encounter_type,sr_sales_type,sr_encounter_place,sr_encounter_source,department
              from e"""
            + " order by encounter_date desc,name desc"
        )

    def sales(self):
        where = {
            "Priced": "order_amount>0",
            "Unpriced": "sr_encounter_type='Order' and state='Completed' and order_amount is null",
            "Conflicts": "conflict",
        }.get(self.f.status, "state=getvariable('status')" if self.f.status else "true")
        self.page(
            """select name,encounter_date,created_by_agent,docstatus,status,sr_encounter_status,state,
             sr_encounter_place,sr_encounter_type,sr_sales_type,sr_encounter_source,sr_delivery_type,department,
             order_amount,stored_order_value,order_check,sales,entered,payment_modes,orchestrator,
             po_payment_status,po_total_paid,po_total_requested,po_total_allocated,po_total_unallocated
             from e where """
            + where
            + " order by encounter_date desc,name desc"
        )

    def shipment_totals(self):
        rows = self.rows(
            """select ship_state, count(*) qty, countif(state='Completed') completed,
           coalesce(sum(sales) filter (where state='Completed'),0) amount,
           countif(ndr) ndr_count, countif(ndr and state='Completed') ndr_completed,
           coalesce(sum(sales) filter (where ndr and state='Completed'),0) ndr_amount
           from tracked group by ship_state order by qty desc, ship_state"""
        )
        by_state = {r.ship_state: r for r in rows}
        transit = by_state.get("In transit")
        self.stats.ndr = transit.ndr_count if transit else 0
        self.groups.ndr_sales = dict(
            amount=transit.ndr_amount if transit else 0, completed=transit.ndr_completed if transit else 0
        )
        self.groups.shipment_sales = {
            state: dict(amount=by_state[state].amount, completed=by_state[state].completed)
            if state in by_state
            else dict(amount=0, completed=0)
            for state in api.SHIPMENT_SALES
        }
        return {r.ship_state or "Unknown": r.qty for r in rows}

    def shipping(self):
        if not self.offset:
            counts = self.groups.shipping = self.shipment_totals()
            excluded = counts.get("Excluded", 0)
            self.stats.update(
                dispatched=sum(counts.values()) - excluded - counts.get("Cancelled", 0),
                excluded=excluded,
                delivered=counts.get("Delivered", 0),
                transit=counts.get("In transit", 0),
                exceptions=sum(counts.get(k, 0) for k in ("RTO", "Lost", "Unknown")),
            )
        selected = api.SHIPMENT_SALES_FILTERS.get(self.f.status)
        where = self.status("state")
        if selected:
            self.db.execute("set variable delivery_state = ?", [selected])
            where = " where state=getvariable('delivery_state') and encounter_state='Completed'"
        elif self.f.status == "NDR attempts":
            where = " where ndr"
        self.page(
            """select * from (select name,encounter_date,created_by_agent agent,
          sr_followup_id,sr_encounter_place place,pe_shipkia_shipment shipment,state encounter_state,
          case when state='Completed' then sales end as sales,
          ship_state as state,pe_shipkia_status raw,pe_shipkia_stage stage,pe_shipkia_delivered_on delivered,
          pe_shipkia_awb_number has_awb, ndr from tracked) shipments"""
            + where
            + " order by encounter_date desc,name desc"
        )

    def status(self, col):
        return f" where {col}=getvariable('status')" if self.f.status else ""

    def cohort(self, leads):
        table, dt = ("l", "CRM Lead") if leads else ("p", "Patient")
        timing = " and c.creation>=b.creation" if leads else ""
        self.db.execute(f"""create temp table cohort as
           select b.*,coalesce(n.attempts,0) attempts,coalesce(n.connected,0) connected,
           {"first_call" if leads else "last_call"} from {table} b left join (
           select c.reference_name,count(*) attempts,countif(c.outcome='connected') connected,
             min(c.creation) first_call,max(c.creation) last_call
           from c join {table} b on b.name=c.reference_name {timing}
           where c.reference_doctype='{dt}' group by 1) n on b.name=n.reference_name""")
        self.stats.update(
            self.one("""select count(*) filter(where attempts>0) attempted,
           count(*) filter(where connected>0) contacted from cohort""")
        )
        self.page("select * from cohort order by " + ("creation desc,name desc" if leads else "name"))

    def leads(self):
        self.cohort(True)
        self.groups.leads = self.counts("l", "status")
        self.lead_conversion()

    def lead_conversion(self):
        self.stats.update(
            self.one(
                """select count(*) leads,count(*) filter(where creation<getvariable('saved_date')::date-30) mature from l"""
            )
        )
        self.stats.update(
            self.one("""select count(distinct l.name) direct_links,
          count(distinct case when l.creation<getvariable('saved_date')::date-30 and e.creation>=l.creation
              and e.encounter_date>=l.creation::date and e.encounter_date<l.creation::date+30
              and e.sales>0 then l.name end) converted
          from conversion_sales e join l on e.sr_source_crm_lead=l.name
          where e.encounter_date>=getvariable('first') and e.encounter_date<getvariable('stop')+30""")
        )
        if not self.stats.direct_links:
            self.stats.converted = None

    def patient_conversion(self):
        by_status = self.view == "patients"
        dimension = "p.sr_followup_status as state," if by_status else ""
        rows = self.rows(
            f"""select {dimension} count(*) patients, count(m.patient) reordered from p
            left join (select distinct patient from e
                where sr_encounter_type in ('Order','Appointment') and sr_sales_type='Repeat'
                  and state='Completed' and sales>0) m on m.patient=p.name"""
            + (" group by 1" if by_status else "")
        )
        self.stats.patients = sum(r.patients for r in rows)
        self.stats.reordered = sum(r.reordered for r in rows)
        if by_status:
            self.groups.followups = api.followup_counts(rows, "patients")
            self.groups.followup_reorders = api.followup_counts(rows, "reordered")

    def patients(self):
        self.cohort(False)
        if not self.offset:
            self.patient_conversion()

    def activity(self):
        if not self.offset:
            counts = self.counts("c", "outcome")
            for k in ("connected", "busy", "failed", "no_answer", "other", "cancelled"):
                self.stats[k] = counts.get(k, 0)
            contact = "coalesce(reference_doctype||':'||nullif(reference_name,''),name)"
            self.stats.update(
                self.one(f"""select count(*) calls,coalesce(sum(seconds),0) talk,
                countif(reference_doctype='CRM Lead') lead_calls,
                countif(reference_doctype='Patient') patient_calls,
                count(distinct {contact}) contacts from c""")
            )
            self.groups.attempts = {
                str(day): qty
                for day, qty in self.db.execute(
                    "select creation::date,count(*) from c group by 1"
                ).fetchall()
            }
            self.groups.availability = self.counts("a", "availability_status", "Unknown")
            self.groups.call_agents = self.rows(f"""select a.user,a.team,a.availability_status availability,
                struct_pack(attempts:=coalesce(attempts,0),connected:=coalesce(connected,0),
                  contacts:=coalesce(contacts,0),lead_calls:=coalesce(lead_calls,0),
                  patient_calls:=coalesce(patient_calls,0),talk:=coalesce(talk,0),last_call:=last_call) counts
                from a left join (select "user",count(*) attempts,countif(outcome='connected') connected,
                  countif(reference_doctype='CRM Lead') lead_calls,countif(reference_doctype='Patient') patient_calls,
                  sum(case when outcome='connected' then seconds else 0 end) talk,max(creation) last_call,
                  count(distinct {contact}) contacts from c group by 1) x on a.user=x.user order by attempts desc nulls last,a.user""")
        if not self.out.call_details:
            return
        self.page("select * from c" + self.status("outcome") + " order by creation desc,name desc")
        refs = [
            r.reference_name
            for r in self.out.rows
            if r.reference_doctype == "CRM Lead" and r.reference_name
        ]
        if refs:
            names = dict(
                self.db.execute(
                    "select name,lead_name from l where name in (select unnest(?))", [refs]
                ).fetchall()
            )
            for r in self.out.rows:
                if r.reference_doctype == "CRM Lead":
                    r.lead_name = names.get(r.reference_name)

    def agents(self):
        self.groups.availability = self.counts("a", "availability_status", "Unknown")
        self.page("select * from a" + self.status("availability_status") + ' order by full_name,"user"')

    def targets(self):
        self.db.execute("""create temp view goals as
          select a.name,a.user,a.team,coalesce(t.sales,0) sales,coalesce(t.completed,0) completed,
                 coalesce(t.completed,0) completed_orders from a left join
            (select created_by_agent,sum(sales) sales,countif(state='Completed') completed from e group by 1) t
             on t.created_by_agent=a.user""")
        self.stats.update(
            self.one("select count(*) mapped,coalesce(sum(sales),0) target_sales from goals")
        )
        self.stats.update(configured=0, target=None, segmented=True)
        self.groups.teams = self.rows("""select coalesce(nullif(team,''),'Unassigned') team,count(*) mapped,
             0 configured,null as target,sum(sales) sales,sum(completed_orders) completed_orders from goals group by 1 order by 1""")
        self.page('select * from goals order by sales desc,"user"')
