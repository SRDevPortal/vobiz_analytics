// This app is installed after the page owner. Replace both lifecycle callbacks.
(() => {
  const route = "vobiz-agent-analytics",
    page = frappe.pages[route],
    legacy_page_load = page.on_page_load,
    legacy_page_show = page.on_page_show;
  const style = `{% include "vobiz_analytics/public/analytics.css" %}`;
  const titles = {
    overview: "Overview",
    encounters: "Encounters",
    sales: "Sales & Payments",
    shipping: "Shipments",
    leads: "Conversion  ·  CRM leads",
    patients: "Follow-ups",
    activity: "Activity",
    agents: "Agent details",
    targets: "Agent Analytics",
  };
  const encounterTypes = {
    Order: "Order",
    Appointment: "Appointment",
    Followup: "Follow-up",
  };
  const kinds = Object.keys(encounterTypes);
  const compactRegisters = ["patients"];
  const exactCacheViews = ["overview", "sales", "shipping", "leads"];
  const headerRegisters = ["encounters", "sales", "shipping", "leads", "activity"];
  const tenRowRegisters = [...headerRegisters, ...compactRegisters];
  const states = ["Completed", "Draft", "Cancelled"];
  const shipmentStates = [
    "In transit",
    "RTO",
    "Delivered",
    "Lost",
    "Cancelled",
  ];
  const fields = {
    encounters:
      "name encounter_date sr_encounter_type state created_by_agent sr_sales_type sr_encounter_place department sr_encounter_source",
    overview:
      "user sales encounters Order Appointment Followup completed monthly_target order_target leads patients calls team availability_status",
    sales:
      "name encounter_date sr_encounter_type sr_sales_type state sales created_by_agent sr_encounter_place order_amount entered verified verification po_total_paid",
    shipping:
      "name encounter_date agent sr_followup_id encounter_state sales shipment state raw has_awb delivered",
    leads:
      "name lead_name lead_owner team status creation source sr_lead_pipeline attempts connected",
    patients:
      "name created_by_agent sr_medical_department sr_followup_id sr_followup_day sr_followup_status attempts connected last_call",
    activity:
      "name creation user reference_doctype reference_name lead_name direction outcome seconds disposition",
    agents:
      "user full_name team team_leader availability_status queue_source sr_medical_department accept_calls last_status_at",
    targets:
      "user team monthly_target sales achievement remaining order_target completed_orders order_achievement orders_remaining daily_target daily_target_to_date daily_achievement daily_remaining daily_order_target daily_order_target_to_date daily_order_achievement daily_orders_remaining",
  };
  const labels = {
    user: "Agent",
    monthly_target: "Amount target",
    order_target: "Order target",
    completed_orders: "Completed orders and appointments",
    order_achievement: "Order achievement",
    orders_remaining: "Orders remaining",
    daily_target: "Daily amount target",
    daily_target_to_date: "Daily amount target to date",
    daily_order_target: "Daily order target",
    daily_order_target_to_date: "Daily order target to date",
    achievement: "Amount achievement",
    remaining: "Amount remaining",
    leads: "CRM leads",
    lead_calls: "CRM lead call attempts",
    patient_calls: "Patient call attempts",
    Order: "Orders",
    Appointment: "Appointments",
    Followup: "Follow-ups",
    sr_encounter_type: "Type",
    sr_encounter_place: "Place",
    sr_encounter_source: "Encounter source",
    sr_sales_type: "Sales type",
    sr_encounter_status: "Workflow status",
    sr_delivery_type: "Delivery",
    sr_medical_department: "Department",
    sr_lead_pipeline: "Pipeline",
    sr_lead_platform: "Platform",
    state: "Status",
    ndr: "Open NDR attempt",
    docstatus: "Document state",
    creation: "Created",
    created_by_agent: "Creator",
    order_amount: "Order value",
    sales: "Encounter sales",
    availability_status: "Presence",
    po_total_paid: "Provider paid",
    po_payment_status: "Provider status",
    po_total_requested: "Requested",
    po_total_allocated: "Allocated",
    verified: "Verified amount",
    po_total_unallocated: "Unallocated",
    entered: "Payment entered",
    has_awb: "AWB present",
    seconds: "Talk (s)",
    reference_doctype: "Queue",
    reference_name: "Reference",
    sr_followup_id: "Follow-up ID",
    sr_followup_day: "Weekday",
    sr_followup_status: "Follow-up status",
    queue_source: "Queue",
    status: "Source status",
  };
  const docs = {
    encounters: "Patient Encounter",
    sales: "Patient Encounter",
    shipping: "Patient Encounter",
    leads: "CRM Lead",
    patients: "Patient",
    activity: "Vobiz Call Log",
    targets: "Vobiz User Mapping",
    agents: "Vobiz User Mapping",
  };
  const esc = (x) =>
    String(x ?? "").replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        }[c])
    );
  const num = (x) =>
    x == null || !Number.isFinite(Number(x))
      ? "—"
      : Number(x).toLocaleString("en-IN", { maximumFractionDigits: 2 });
  const entrySummary = (offset, shown, total, detail = "") =>
    `<div class="entry-summary" role="status">${
      shown
        ? `<span>Showing ${num(offset + 1)}–${num(offset + shown)}</span>`
        : ""
    }
      <span class="entry-total">Total entries <strong>${num(
        total
      )}</strong></span>${detail ? `<span>${esc(detail)}</span>` : ""}</div>`;
  const pct = (x, y) => (y && x != null ? num((x * 100) / y) + "%" : "—");
  const btn = (text, a, v = "", cl = "", disabled = false) =>
    `<button type="button" data-action="${a}" data-value="${esc(v)}" class="${
      cl === "link" ? "link" : "btn " + cl
    }" ${disabled ? "disabled" : ""}>${esc(text)}</button>`;
  const link = (t, a, v) => btn(t, a, v, "link");
  const heading = (t, sub = "", extra = "") =>
    `<div class="panel-head"><div><h2>${esc(t)}</h2><p class="subtitle">${esc(
      sub
    )}</p></div>${extra}</div>`;
  const panel = (t, sub, body, extra = "") =>
    `<section class="panel full">${heading(t, sub, extra)}${body}</section>`;
  const note = (msg, warn = false) =>
    `<div class="notice ${warn ? "" : "info"}">${esc(msg)}</div>`;
  const pretty = (x) =>
    String(x)
      .replaceAll("_", " ")
      .replace(/^./, (c) => c.toUpperCase());
  const badge = (v) =>
    `<span class="pill ${
      ["Completed", "Available", "connected", "Delivered", "Closed", "Verified"].includes(v)
        ? "good"
        : v === "busy"
        ? "busy"
        : ["RTO", "Lost", "failed", "Cancelled", "Rejected"].includes(v)
        ? "bad"
        : "warn"
    }">${esc(pretty(v))}</span>`;
  // Inline the reference dashboard's Lucide paths so the icons also render in the shadow root.
  const summaryPaths = {
    "info": '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    "target": '<circle cx="12" cy="12" r="10"></circle><circle cx="12" cy="12" r="6"></circle><circle cx="12" cy="12" r="2"></circle>',
    "package-check": '<path d="M12 22V12"></path><path d="m16 17 2 2 4-4"></path><path d="M21 11.127V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.729l7 4a2 2 0 0 0 2 .001l1.32-.753"></path><path d="M3.29 7 12 12l8.71-5"></path><path d="m7.5 4.27 8.997 5.148"></path>',
    "truck": '<path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18H9"/><path d="M19 18h2a1 1 0 0 0 1-1v-3.65a1 1 0 0 0-.22-.624l-3.48-4.35A1 1 0 0 0 17.52 8H14"/><circle cx="17" cy="18" r="2"/><circle cx="7" cy="18" r="2"/>',
    "rotate-ccw": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    "alert-triangle": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "credit-card": '<rect width="20" height="14" x="2" y="5" rx="2"></rect><line x1="2" x2="22" y1="10" y2="10"></line><path d="M6 14h2"></path>',
    "package": '<path d="m12 2 9 5v10l-9 5-9-5V7l9-5Z M3 7l9 5 9-5M12 12v10M7.5 4.5l9 5"/>',
    "calendar": '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M8 2v4m8-4v4M3 10h18m-12 5 2 2 4-4"/>',
    "follow-up": '<path d="M3 11a9 9 0 1 1 2.64 7.36M3 5v6h6M12 7v5l3 2"/>',
    "indian-rupee": '<path d="m14 20-8-8h4c5.333 0 5.333-8 0-8"></path><path d="M6 4h12"></path><path d="M6 8h12"></path>',
    "arrow-up-right": '<path d="M7 7h10v10"></path><path d="M7 17 17 7"></path>',
    "file-text": '<path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"></path><path d="M14 2v5a1 1 0 0 0 1 1h5"></path><path d="M10 9H8"></path><path d="M16 13H8"></path><path d="M16 17H8"></path>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"></path><path d="M16 3.128a4 4 0 0 1 0 7.744"></path><path d="M22 21v-2a4 4 0 0 0-3-3.87"></path><circle cx="9" cy="7" r="4"></circle>',
    "phone-outgoing": '<path d="m16 8 6-6"></path><path d="M22 8V2h-6"></path><path d="M13.832 16.568a1 1 0 0 0 1.213-.303l.355-.465A2 2 0 0 1 17 15h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2A18 18 0 0 1 2 4a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v3a2 2 0 0 1-.8 1.6l-.468.351a1 1 0 0 0-.292 1.233 14 14 0 0 0 6.392 6.384"></path>',
    "phone-call": '<path d="M13 2a9 9 0 0 1 9 9"/><path d="M13 6a5 5 0 0 1 5 5"/><path d="M13.832 16.568a1 1 0 0 0 1.213-.303l.355-.465A2 2 0 0 1 17 15h3a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2A18 18 0 0 1 2 4a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2v3a2 2 0 0 1-.8 1.6l-.468.351a1 1 0 0 0-.292 1.233 14 14 0 0 0 6.392 6.384"></path>',
    "trending-up": '<path d="M16 7h6v6"/><path d="m22 7-8.5 8.5-5-5L2 17"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  };
  const summaryIcon = name =>
    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${summaryPaths[name]}</svg>`;

  const summaryCard = (view, label, value, icon, tone, detail) =>
    `<${view ? 'button type="button" data-action="view" data-value="' + view + '"' : "div"} class="kpi card">
      <span class="kpi-head"><span class="label">${esc(label)}</span>
        <span class="kpi-icon ${tone}">${summaryIcon(icon)}</span>
      </span>
      <span class="value">${esc(value)}</span>
      <span class="meta">${detail}</span>
    </${view ? "button" : "div"}>`;

  const kpiIcon = (label) => {
    const text = String(label || "").toLowerCase();
    let path = "M8 1v14M4 4h7a3 3 0 010 6H5a3 3 0 000 6h7";
    let tone = "green";
    if (text.includes("sales")) {
      path = "M8 1v14M4 4h7a3 3 0 010 6H5a3 3 0 000 6h7";
      tone = "green";
    } else if (text.includes("encounter")) {
      path = "M4 2h8l2 2v10H4zM6 7h4M6 10h4M6 13h3";
      tone = "blue";
    } else if (text.includes("lead") || text.includes("patient") || text.includes("agent")) {
      path = "M6 7a3 3 0 116 0 3 3 0 01-6 0M3 15a5 5 0 0110 0M13 4h3M14.5 2.5v3";
      tone = "purple";
    } else if (text.includes("call") || text.includes("activity")) {
      path = "M5 2h2l1 4-2 1a11 11 0 005 5l1-2 4 1v2a2 2 0 01-2 2A12 12 0 013 4a2 2 0 012-2z";
      tone = "amber";
    } else if (text.includes("target")) {
      path = "M8 1a7 7 0 110 14A7 7 0 018 1zm0 3a4 4 0 100 8A4 4 0 008 4zm0 3a1 1 0 100 2 1 1 0 000-2z";
      tone = "blue";
    }
    return `<span class="kpi-icon ${tone}" aria-hidden="true"><svg viewBox="0 0 16 16" fill="none"><path d="${path}" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/></svg></span>`;
  };
  const screenIcon = (key) => {
    const paths = {
      overview: "M2 2h5v5H2zM9 2h5v5H9zM2 9h5v5H2zM9 9h5v5H9z",
      encounters: "M4 2h8v12H4zM6 5h4M6 8h4M6 11h3",
      sales: "M2 4h12v9H2zM2 6h12M5 10h3",
      shipping: "M2 4h8v7H2zM10 7h2l2 2v2h-4zM5 13a1.5 1.5 0 100-3 1.5 1.5 0 000 3M12 13a1.5 1.5 0 100-3 1.5 1.5 0 000 3",
      leads: "M2 12c2-6 4-6 6-2s4 4 6-2M2 14h12",
      activity: "M3 2l2 4-2 2 4 6 2-2 4 2",
      targets: "M8 1a7 7 0 110 14A7 7 0 018 1zm0 3a4 4 0 100 8A4 4 0 008 4zm0 3a1 1 0 100 2 1 1 0 000-2z",
    };
    return `<svg class="tab-icon" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="${paths[key] || paths.overview}" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  };
  const cards = (items, { variant = "", icons = true } = {}) =>
    `<div class="kpis${variant ? " " + variant : ""}" data-count="${items.length}" style="--count:${
      items.length
    }">${items
      .map(
        ([label, value, meta, view, warn]) =>
          `<${view ? "button" : "div"} class="kpi card" ${
            view
              ? 'type="button" data-action="view" data-value="' + view + '"'
              : ""
          }><div class="kpi-head"><div class="label">${esc(label)}</div>${icons ? kpiIcon(label) : ""}</div><div class="value ${
            warn ? "warn" : ""
          }"><strong>${esc(value)}</strong></div><div class="meta">${esc(
            meta
          )}</div></${view ? "button" : "div"}>`
      )
      .join("")}</div>`;

  const table = (cols, rows, total = null, keys = null) => {
    const stat = (i) => (keys ? ` data-stat="${esc(keys[i])}"` : "");
    const cells = (row) =>
      row
        .map(
          (value, i) =>
            `<td${stat(i)} data-label="${esc(
              cols[i]
            )}"><div class="cell">${value}</div></td>`
        )
        .join("");
    return `<div class="table-wrap" tabindex="0" role="region" aria-label="${esc(
      cols[0]
    )} table">
      <table><thead><tr>${cols
        .map((x, i) => `<th${stat(i)} scope="col">${esc(x)}</th>`)
        .join("")}</tr>
      ${total ? `<tr class="score-total">${cells(total)}</tr>` : ""}</thead>
      <tbody>${rows
        .map((row) => `<tr>${cells(row)}</tr>`)
        .join("")}</tbody></table></div>`;
  };
  const facts = (rows) =>
    `<div class="details-grid">${rows
      .map(([a, b]) => `<div><small>${esc(a)}</small><b>${esc(b)}</b></div>`)
      .join("")}</div>`;
  const day = (d, n) =>
    new Date(Date.parse(d + "T00:00:00Z") + n * 86400000)
      .toISOString()
      .slice(0, 10);
  const endMonth = (m) => day(day(m + "-28", 4).slice(0, 7) + "-01", -1);
  const query = async (method, args = {}, silent = false) =>
    (
      await frappe.call({
        method,
        args,
        type: "POST",
        ...(silent ? { error_handlers: [] } : {}),
      })
    ).message;
  const parseSiteTimestamp = (value, timezone = "Asia/Kolkata") => {
    if (!value) return null;
    let text = String(value).trim().replace(" ", "T");
    // Frappe local datetimes have no offset. Treat them as site time rather
    // than letting the browser interpret them in the user's local timezone.
    if (!/[zZ]|[+-]\d\d:?\d\d$/.test(text))
      text += ["Asia/Kolkata", "Asia/Calcutta"].includes(timezone) ? "+05:30" : "Z";
    text = text.replace(/\.(\d{3})\d+/, ".$1");
    const parsed = new Date(text);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  };
  const formatSiteTimestamp = (value, timezone = "Asia/Kolkata") => {
    const parsed = parseSiteTimestamp(value, timezone);
    if (!parsed) return String(value || "—");
    return new Intl.DateTimeFormat("en-GB", {
      dateStyle: "short",
      timeStyle: "medium",
      timeZone: timezone,
    }).format(parsed);
  };
  const unique = (items) => [...new Set(items.filter(Boolean))].sort();
  const moneyCols = new Set(
    "monthly_target daily_target daily_target_to_date sales order_amount stored_order_value entered verified po_total_unallocated po_total_paid po_total_requested po_total_allocated remaining daily_remaining".split(
      " "
    )
  );

  class Analytics {
    constructor(wrapper) {
      const app = frappe.ui.make_app_page({
        parent: wrapper,
        title: "Vobiz Analytics",
        single_column: true,
      });
      $(wrapper).find(".page-head").hide();
      $(wrapper).find(".page-body").css("max-width", "100%");
      // Raven is a Desk overlay outside the shadow root. Constrain it to this route only.
      const dock = document.createElement("style");
      dock.textContent = `
        /* Let Desk scroll the full page, including Raven's bottom padding. */
        body[data-route="vobiz-agent-analytics"] .main-section:has(.raven-chat) {
          background-color: #f4f7fb;
        }
        body[data-route="vobiz-agent-analytics"] .raven-chat {
          --raven-content-width: min(400px, calc(100vw - 24px));
          left: 60px;
        }
        body[data-route="vobiz-agent-analytics"] .raven-chat:has(.raven-container[data-open-state="false"]) {
          width: max-content; max-width: calc(100vw - 24px);
        }
        body[data-route="vobiz-agent-analytics"] .raven-container[data-open-state="false"] .raven-content-container {
          contain: inline-size;
        }
        body[data-route="vobiz-agent-analytics"] .raven-header { gap: 8px; padding-inline: 10px; }
      `;
      wrapper.appendChild(dock);
      const host = document.createElement("div");
      host.className = "va-dashboard";
      app.main.empty().append(host);
      this.root = host.attachShadow({ mode: "open" });
      this.root.innerHTML = `<style>${style}</style><div class="shell">
<header class="header"><div class="heading"><div class="title-stack"><span class="eyebrow">APP / VOBIZ CALL CENTER / ANALYTICS</span><span id="identity"></span><h1>Vobiz Analytics</h1></div><div class="segmented" id="motion" aria-label="Sales motion"></div><div class="scope"><select id="role" aria-label="Analytics role" disabled></select><span class="scope-note" id="scope"></span></div></div><div class="actions"><span id="stamp" role="status" aria-live="polite"></span><span id="actions"></span></div></header>
<div class="navrow"><nav class="tabs" id="nav" role="tablist" aria-label="Analytics screens"></nav></div>
<div id="filters"></div><main id="result" aria-live="polite"></main><footer class="footer">Vobiz Analytics  ·  Cached data within your permissions</footer></div>
<dialog id="modal" aria-labelledby="title"><div class="modal-head"><h2 id="title"></h2>${btn(
        "Close",
        "close"
      )}</div><div class="modal-body" id="body"></div></dialog>`;

      this.el = (k) => this.root.getElementById(k);
      this.view = "overview";
      this.activityMode = "Daily";
      this.resetActivityAgents();
      this.seq = 0;
      this.allowReportLoad = false;
      this.cacheOnly = false;
      this.offset = 0;
      this.agentRegisterFilter = { team: "", query: "", page: 0 };
      this.targetTeams = [];
      this.targetSummaryOffset = 0;
      this.reportData = null;
      this.f = {};
      this.root.addEventListener("click", (e) => {
        const b = e.target.closest("button[data-action]");
        if (b && !b.disabled) {
          if (b.matches(".tab")) return this.go(b.dataset.value, {}, { tab: true });
          this.click(b.dataset.action, b.dataset.value);
        }
      });
      this.el("modal").addEventListener("close", () => {
        if (!this.el("modal").open) this.el("body").replaceChildren();
      });
      this.root.addEventListener("submit", (e) => {
        e.preventDefault();
        if (e.target.id === "score-choices") {
          const teams = new FormData(e.target).getAll("team");
          if (this.view === "targets") this.setTargetTeams(teams);
          else this.setScoreTeams(teams);
        } else if (e.target.id === "agent-register-filters") this.filterAgentRegister();
        else this.apply(e.target.id === "registerFilters" && headerRegisters.includes(this.view));
      });
      this.root.addEventListener("change", (e) => {
        if (e.target.id === "sales-target-team") {
          this.salesTargetTeam = e.target.value;
          this.salesTargetPage = 0;
          this.updateSalesTargets("#sales-target-team");
        } else if (e.target.id === "role") {
          const role = e.target.value;
          // A role can disappear while the page is open when the permission
          // policy or the user's assignments are changed. Do not send that
          // stale value back to the server. The server still enforces the
          // same boundary for every report request.
          const permitted = new Set(["", ...(this.o?.roles || [])]);
          if (!permitted.has(role)) {
            e.target.value = this.o?.selected_role || "";
            frappe.show_alert({
              message: __("That analytics role is no longer available for your account."),
              indicator: "orange",
            });
            return;
          }
          if (role !== this.o.selected_role) {
            const dates = { ...this.f, ...this.values() };
            this.f = {
              ...this.defaults(),
              from_date: dates.from_date,
              to_date: dates.to_date,
              period: dates.period,
              month: dates.month,
              company: dates.company,
              motion: this.f.motion,
            };
            this.show({ role });
          }
        } else if (e.target.id === "status-filter") this.apply(headerRegisters.includes(this.view));
        else this.change(e.target);
      });
      this.charts = [];
      this.chartSpecs = [];
      this.drawnCharts = new Map();
      this.chartLibrary = import("/assets/vobiz_analytics/js/vendor/chart-4.6.3.js")
        .then(({ default: Chart }) => {
          Chart.defaults.font.family = "'Inter', sans-serif";
          Chart.defaults.color = "#64748b";
          Object.assign(Chart.defaults.plugins.tooltip, {
            backgroundColor: "#0f172a", padding: 10, cornerRadius: 8,
          });
          return Chart;
        }).catch(error => {
          console.error("Unable to load Vobiz charts", error);
          return null;
        });
      $(wrapper).on("hide.vobizAnalytics", () => {
        this.destroyCharts();
        this.drawnCharts.clear();
        this.seq++;
        this.el("modal").close();
        this.el("period-calendar")?.close();
        this.el("result").innerHTML = "";
        this.rows = [];
      });
    }
    async show({ role = "", refresh = false, keepView = false } = {}) {
      this.allowReportLoad = false;
      this.destroyCharts();
      this.drawnCharts.clear();
      this.el("role").disabled = true;
      this.el("stamp").textContent = refresh ? "Fetching latest data…" : "";
      this.el("motion").replaceChildren();
      this.el("scope").textContent = "";
      this.el("identity").textContent = "";
      this.el("modal").close();
      this.rows = [];
      this.agentRegisterFilter = { team: "", query: "", page: 0 };
      this.targetTeams = [];
      this.targetSummaryOffset = 0;
      this.reportData = null;
      this.o = null;
      const ticket = ++this.seq,
        routeFilters = frappe.route_options || {};
      frappe.route_options = null;
      this.el("result").innerHTML =
        '<div id="notice">Loading permitted reports…</div>';
      this.el("filters").innerHTML =
        this.el("nav").innerHTML =
        this.el("actions").innerHTML =
          "";
      try {
        let o;
        try {
          o = await query(
            "vobiz_analytics.api.options",
            {
              role,
              // Live Frappe documents are the default. The saved copy is opt-in.
              dataset:
                routeFilters.dataset === "live" ||
                routeFilters.view === "targets" ||
                routeFilters.company ||
                routeFilters.agent
                  ? "live"
                  : routeFilters.dataset === "eternity"
                  ? "eternity"
                  : this.dataset || "live",
              refresh: refresh ? 1 : 0,
            },
            Boolean(role)
          );
        } catch (error) {
          // A browser can retain a role that was revoked after the last page
          // load. Reset to the signed-in user's own scope without displaying
          // the server exception repeatedly. Permission checks remain active
          // on the server for all subsequent requests.
          const text = JSON.stringify(error || "").toLowerCase();
          if (
            role &&
            text.includes("outside your vobiz analytics access") &&
            ticket === this.seq
          ) {
            this.el("role").value = "";
            return this.show({ role: "", refresh });
          }
          throw error;
        }
        if (ticket !== this.seq) return;
        this.o = o;
        this._roleRecovery = false;
        if (!refresh && o.snapshot?.last_completed)
          this.setStamp(o.snapshot.last_completed);
        this.observed = {};
        this.leadStatuses = [];
        this.names = Object.fromEntries(
          [...o.mappings, ...(o.historical || [])].map((a) => [
            a.user,
            a.full_name,
          ])
        );
        this.dataset = o.demo ? "eternity" : "live";
        // A fresh page load always opens Overview unless a route explicitly
        // requests another screen. Do not let the last browser cache decide
        // which tab opens after a refresh.
        const preferredView = o.views.includes(routeFilters.view)
          ? routeFilters.view
          : keepView && o.views.includes(this.view) ? this.view : "overview";
        this.view = preferredView;
        this.scopeSignature = [
          o.user,
          o.selected_role || "",
          ...(o.mappings || []).map((m) => m.user).sort(),
        ].join("|");
        this.root.querySelector(".shell").classList.toggle("demo", !!o.demo);
        this.root.querySelector(".footer").textContent = o.demo
          ? "Eternity  ·  Saved ERP data  ·  Read-only  ·  Administrator only"
          : "Vobiz Analytics  ·  Cached data within your permissions";
        if (this.user !== o.user || this.lastDataset !== this.dataset) {
          this.lastDataset = this.dataset;
          this.user = o.user;
          this.f = this.defaults();
          this.view = "overview";
        }
        // Do not restore an old browser report before contacting the server.
        // The server-side snapshot is the source of truth and applies the
        // selected permission scope and filters. localStorage remains only a
        // timeout fallback inside load().
        this.cachedReport = null;
        if (!this.cachedReport && o.views.includes(routeFilters.view)) {
          this.view = routeFilters.view;
          this.f = this.defaults();
          if (this.view === "sales" && routeFilters.status === "Completed")
            this.f.status = "Completed";
          if (o.mappings.some((a) => a.user === routeFilters.agent))
            this.f.agent = routeFilters.agent;
          if (o.companies.some((c) => c.name === routeFilters.company))
            this.f.company = routeFilters.company;
          if (routeFilters.month)
            this.f.month = String(routeFilters.month).slice(0, 7);
          if (
            o.demo &&
            ["overview", "encounters", "sales"].includes(this.view)
          ) {
            if (["Fresh", "Repeat", "All"].includes(routeFilters.motion))
              this.f.motion = routeFilters.motion;
            const month = routeFilters.month;
            if (
              month === o.today.slice(0, 7) ||
              month === o.first_day.slice(0, 7)
            ) {
              this.f.from_date = month + "-01";
              const current = month === o.today.slice(0, 7);
              this.f.to_date = current ? o.today : endMonth(month);
              this.f.period = current ? "Month to date" : "Last month";
            }
          }
        }
        if (!o.views.includes(this.view) || this.view === "earnings") this.view = "overview";
        if (keepView && this.f.period === "Available" && this.view !== "targets") {
          this.f.from_date = o.snapshot?.from_date || o.first_day || day(o.today, -365);
          this.f.to_date = o.snapshot?.to_date || o.today;
        } else if (keepView && this.f.period === "Month to date" && this.f.target_period !== "Monthly") {
          const { from_date, to_date, month } = this.defaults();
          Object.assign(this.f, { from_date, to_date, month });
        }
        if (refresh) {
          this.allowReportLoad = true;
          const queued = await query("vobiz_analytics.snapshot.fetch_now");
          if (queued?.status === "queued" || queued?.status === "running") {
            this.el("stamp").textContent = queued.status === "running"
              ? "Fetch is already running. Showing the last fetched report…"
              : "Fetch queued. Showing the last fetched report…";
            this.cacheOnly = true;
            await this.load(0, false);
            this.cacheOnly = false;
            this.waitForFetch(queued.started, role);
          } else {
            await this.load(0, true);
          }
        } else {
          this.form();
          // A page refresh and tab navigation always read the server-side
          // cached snapshot. They never query source DocTypes.
          this.allowReportLoad = true;
          this.cacheOnly = true;
          await this.load(0, false);
          this.cacheOnly = false;
        }
      } catch (e) {
        if (ticket === this.seq) {
          const cached = this.readReportCache();
          if (
            cached &&
            cached.dataset === this.dataset &&
            cached.scope === this.scopeSignature
          ) {
            this.restoreReportCache(cached);
            this.el("result").insertAdjacentHTML(
              "afterbegin",
              note("Latest fetch took too long. Showing the last fetched report.", true)
            );
          } else this.error();
        }
      }
    }
    async waitForFetch(started, role) {
      const watch = this.fetchWatch = Symbol();
      const deadline = Date.now() + 3600000;
      for (let attempt = 0; Date.now() < deadline; attempt++) {
        await new Promise((resolve) => setTimeout(resolve, attempt < 15 ? 2000 : 10000));
        if (this.fetchWatch !== watch || frappe.get_route()[0] !== route || role !== (this.o?.selected_role || "")) return;
        try {
          const status = await query("vobiz_analytics.snapshot.fetch_progress", {}, true);
          if (this.fetchWatch !== watch) return;
          if (status.last_status === "Failed") {
            this.el("stamp").textContent = "Latest fetch failed. Showing the last fetched report.";
            return;
          }
          if (
            status.last_status === "Ready" &&
            status.last_completed &&
            (!started || status.last_completed.replace("T", " ") >= started.replace("T", " "))
          ) {
            await this.show({ role, refresh: false, keepView: true });
            return;
          }
        } catch (error) {
          // A dropped progress response must not prevent the final update.
          continue;
        }
      }
      this.el("stamp").textContent = "Fetch is still running. Showing the last fetched report.";
    }
    async refreshLatest() {
      const role = this.o?.selected_role || "";
      try {
        const queued = await query("vobiz_analytics.snapshot.fetch_now");
        if (queued?.status === "queued" || queued?.status === "running") {
          this.el("stamp").textContent = queued.status === "running"
            ? "Fetch is already running. Showing the last fetched report…"
            : "Fetch queued. Showing the last fetched report…";
          // Keep the current report and its controls mounted during the job.
          this.waitForFetch(queued.started, role);
          return;
        }
        await this.load(0, true);
      } catch (error) {
        this.el("stamp").textContent = "Latest fetch could not be started.";
        frappe.show_alert({
          message: error?.message || __("Latest fetch could not be started."),
          indicator: "red",
        });
      }
    }
    defaults() {
      const d = this.o.today;
      return {
        from_date: d.slice(0, 7) + "-01",
        to_date: d,
        month: d.slice(0, 7),
        motion: "All",
        comparison: "none",
        period: "Month to date",
        target_period: "Daily",
        company: this.o.company,
        team: "",
        agent: "",
      };
    }
    money(x) {
      if (x == null) return "—";
      return new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: this.currency || "INR",
        minimumFractionDigits: this.o.demo ? 0 : 2,
        maximumFractionDigits: 2,
      }).format(x);
    }
    label(k) {
      return k === "name"
        ? docs[this.view] || "Record"
        : labels[k] || pretty(k);
    }
    agent(id) {
      const full = this.names[id];
      return full && full !== id ? full + "  ·  " + id : id || "Unassigned";
    }
    val(k, x) {
      if (x == null || x === "")
        return ["monthly_target", "order_target"].includes(k) ? "Not set" : "—";
      if (k === "sr_encounter_type") return encounterTypes[x] || x;
      if (moneyCols.has(k)) return this.money(x);
      if (["achievement", "order_achievement"].includes(k)) return num(x) + "%";
      if (
        [
          "agent",
          "user",
          "created_by_agent",
          "lead_owner",
          "team_leader",
        ].includes(k)
      )
        return this.agent(x);
      if (["has_awb", "accept_calls", "patient_link", "ndr"].includes(k))
        return x ? "Yes" : "No";
      if (k === "docstatus") return ["Draft", "Submitted", "Cancelled"][x];
      if (typeof x === "number") return num(x);
      if (/^\d{4}-\d\d-\d\d /.test(x)) return x.slice(0, 19);
      return x;
    }
    usesEncounters(view) {
      return (
        ["sales", "encounters", "shipping", "overview", "targets"].includes(
          view
        ) ||
        (view === "leads" && this.f.motion === "Fresh") ||
        (view === "patients" && this.f.motion === "Repeat")
      );
    }
    form() {
      const v = this.view,
        o = this.o,
        f = this.f,
        has = (k) => o.views.includes(k),
        repeat = f.motion === "Repeat";
      const conversion =
        (repeat || (v === "patients" && f.motion === "All")) && has("patients")
          ? "patients"
          : has("leads")
          ? "leads"
          : "patients";
      const tabs = [
        ["overview", "Overview"],
        ["encounters", "Encounters"],
        ["sales", "Sales & Payments"],
        ["shipping", "Shipments"],
        [conversion, "Conversion"],
        ["activity", "Activity"],
        ["targets", "Agent Analytics"],
      ].filter(([k]) => has(k));
      this.el("nav").innerHTML = tabs
        .map(
          ([k, t]) =>
            `<button class="tab ${
              k === v ? "active" : ""
            }" data-action="view" data-value="${k}" role="tab" aria-selected="${
              k === v
            }">${screenIcon(k)}<span>${t}</span></button>`
        )
        .join("");
      this.el("motion").innerHTML = ["Fresh", "Repeat", "All"]
        .map(
          (k) =>
            `<button class="${
              f.motion === k ? "active" : ""
            }" data-motion="${k}" data-action="motion" data-value="${k}" aria-pressed="${
              f.motion === k
            }">${k}</button>`
        )
        .join("");
      const selectRole = this.el("role");
      const roleScope = (role) =>
        role === "Agent" ? (o.current_role === role ? "My data" : "Permitted agents")
          : role === "Team Leader" ? (o.current_role === role ? "My team" : "Permitted teams")
          : role === "Team Manager" ? "Managed teams"
          : o.dimension_restricted ? "Permitted data" : "All agents";
      selectRole.replaceChildren(
        new Option(`${o.current_role} (${roleScope(o.current_role)})`, ""),
        ...o.roles.map((role) => new Option(`${role} (${roleScope(role)})`, role))
      );
      selectRole.value = o.selected_role;
      selectRole.disabled = false;
      selectRole.title =
        selectRole.selectedOptions[0]?.textContent || o.current_role;
      this.el("scope").textContent = o.scope;
      const identity = this.el("identity");
      identity.textContent = "";
      this.el("actions").innerHTML = o.can_fetch
        ? `<button type="button" class="btn primary" data-action="refresh">
            <svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none"
                 stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8M21 3v5h-5"/>
              <path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16M8 16H3v5"/>
            </svg>Fetch latest data
          </button>`
        : "";
      this.el("filters").innerHTML = "";
      if (v === "earnings") return;
      const pe = this.usesEncounters(v) && has("sales"),
        cohort = ["overview", "leads"].includes(v) && has("leads") && !repeat;
      const follow = has("patients") && (v === "patients" || (pe && repeat));
      const select = (key, title, list, placeholder = "", disabled = false) => {
        const opts = list.map((x) => (Array.isArray(x) ? x : [x, x]));
        if (placeholder) opts.unshift(["", placeholder]);
        if (
          f[key] &&
          !opts.some(([k]) => k === f[key]) &&
          !disabled &&
          !["department", "team", "agent", "lead_team", "company"].includes(key)
        )
          opts.push([f[key], f[key]]);
        if (placeholder && opts.length === 1) disabled = true;
        return `<div><label for="${key}">${esc(
          title
        )}</label><select id="${key}" name="${key}" ${
          disabled ? "disabled" : ""
        }>${opts
          .map(
            ([k, t]) =>
              `<option value="${esc(k)}" ${
                !disabled && f[key] === k ? "selected" : ""
              }>${esc(t)}</option>`
          )
          .join("")}</select></div>`;
      };
      const mappings = o.mappings,
        inDepartment = mappings.filter(
          (m) =>
            !f.department ||
            (!o.restricted && pe) ||
            m.sr_medical_department === f.department || m.departments?.includes(f.department)
        ),
        team = unique(inDepartment.map((m) => m.team)),
        agents = inDepartment
          .filter((m) => !f.team || m.team === f.team)
          .map((m) => [m.user, this.agent(m.user)]);
      if (
        o.historical?.length &&
        !f.team &&
        (!f.department || (!o.restricted && pe)) &&
        !["agents", "targets"].includes(v)
      )
        agents.push(
          ...o.historical.map((m) => [
            m.user,
            this.agent(m.user) + "  ·  No current mapping",
          ])
        );
      const common = [
        select(
          "department",
          "Department",
          unique([
            ...o.departments,
            ...mappings.map((m) => m.sr_medical_department),
          ]),
          "All departments",
          !pe && v !== "patients" && !mappings.length
        ),
        select("team", "Team", team, "All permitted teams", !team.length),
        select(
          "agent",
          "Agent",
          agents,
          "All permitted agents",
          !agents.length
        ),
      ].filter(Boolean);
      const periods =
        v === "agents"
          ? []
          : [
              this.periodField(f),
              select("comparison", "Comparison", [
                ["none", "No comparison"],
                ["previous", "Previous period"],
              ]),
            ];
      const advanced = [];
      const info =
        v === "targets"
          ? `${f.target_period === "Daily" ? "Daily" : "Monthly"}  ·  ${f.month}`
          : v === "agents"
          ? "Current availability"
          : f.from_date + " to " + f.to_date;
      const more = Boolean(f.lead_team || f.sales_type);
      const visibleFields = common.concat(periods);
      this.el("filters").innerHTML = `<form class="filters" id="selection">
        <button type="button" class="filter-toggle" data-action="filters" aria-controls="filter-body" aria-expanded="${!!this
          .filtersExpanded}">
          <strong>Filters</strong><span>${esc(info)}</span>
        </button>
        <div id="filter-body">
        <div class="filter-grid" data-size="${visibleFields.length + 1}">${visibleFields.join("")}<div class="filter-actions">
            ${
              advanced.length
                ? `<button type="button" class="btn quiet" data-action="more" aria-controls="advanced" aria-expanded="${more}">More filters</button>`
                : ""
            }
            ${btn(
              "Reset",
              "reset"
            )}<button class="btn primary" type="submit">Apply</button>
          </div></div>
        ${
          advanced.length
            ? `<div id="advanced" class="period-fields ${
                more ? "" : "hide"
              }">${advanced.join("")}</div>`
            : ""
        }
        </div>
      </form>`;
      const selection = this.el("selection");
      const activeCount = Array.from(
        selection.querySelectorAll(
          ".filter-grid select, #advanced select, #status"
        )
      ).filter((el) => el.value && !el.disabled).length;
      if (activeCount)
        selection.querySelector(".filter-toggle strong").textContent +=
          " (" + activeCount + ")";
      if (o.demo) {
        const info = {
          shipping:
            "Shipping uses encounter tracking fields only. Returns are counted as RTO even when the courier reports delivery. Cancelled shipments are shown separately and excluded from the delivery rate.",
          sales:
            "Sales include completed RTO and Discontinue orders under All. Payment verification fields are unavailable.",
          targets:
            "The saved data contains actual sales and orders. Set and track targets in the local ERP.",
          leads:
            "Patient links on leads are unavailable. Conversion uses the source lead recorded on each encounter.",
          patients:
            "Patient assignments reflect the saved roster. Dates apply to calls and repeat purchases.",
          agents: "Availability reflects the time of capture.",
        };
        this.el("filters").insertAdjacentHTML(
          "beforeend",
          note(
            "Eternity  ·  Data through " +
              o.cutoff +
              " IST. " +
              (info[v] ||
                (o.can_fetch
                  ? "Fetch latest data rereads this saved copy."
                  : ""))
          )
        );
      }
      if (v === "activity" && f.queue === "Discontinued")
        this.el("filters").insertAdjacentHTML(
          "beforeend",
          note(
            "Discontinued uses the CRM Lead queue. This report has no separate discontinued flag."
          )
        );
    }
    registerTools() {
      const v = this.view,
        f = this.f;
      const lists = {
        sales: unique([
          ...states,
          "Priced",
          "Unpriced",
          "Conflicts",
          ...Object.keys(this.groups.status || {}),
        ]),
        shipping: [
          ...shipmentStates.map((state) => state + " sales"),
          ...shipmentStates,
          "NDR attempts",
          "Unknown",
          "Excluded",
        ],
        agents: ["Available", "Busy", "Away", "Offline"],
        activity: [
          "connected",
          "busy",
          "no_answer",
          "failed",
          "cancelled",
          "other",
        ],
        leads: unique([...(this.leadStatuses || []), f.status]),
      };
      if (v !== "encounters" && !lists[v]) return "";
      const statusSelect = lists[v]
        ? `<select id="status-filter" name="status" aria-label="Status">
            <option value="">All statuses</option>${lists[v].map(k =>
              `<option value="${esc(k)}" ${f.status === k ? "selected" : ""}>${esc(pretty(k))}</option>`
            ).join("")}</select>`
        : "";
      if (headerRegisters.includes(v)) {
        const leads = v === "leads";
        const hint = leads ? "Exact CRM Lead ID or name" : `Exact ${docs[v]} ID`;
        return `<form id="registerFilters" class="encounter-search" data-view="${v}">
          ${statusSelect}
          <input id="record" name="record" aria-label="${hint}"
            placeholder="${hint}" value="${esc(leads ? f.record || f.search : f.record)}">
          <button type="submit" class="btn primary">Apply</button>
          ${this.exportable ? btn("Export filtered CSV", "csv") : ""}
        </form>`;
      }
      const statusFilter = `<div><label for="status-filter">Status</label>${statusSelect}</div>`;
      return `<form id="registerFilters" class="toolbar">${statusFilter}${
        v === "agents"
          ? ""
          : `<div class="search"><label for="record">Find a record</label><input name="record" id="record" placeholder="Exact ${esc(
              docs[v]
            )} ID" value="${esc(f.record)}"></div>`
      }<button class="btn" type="submit">Apply</button>${
        this.exportable ? btn("Export filtered CSV", "csv") : ""
      }</form>`;
    }
    values() {
      const values = Object.assign(
        {},
        ...["selection", "registerFilters"].map((id) =>
          this.el(id) ? Object.fromEntries(new FormData(this.el(id))) : {}
        )
      );
      if (this.view === "activity" && values.record != null) values.record = values.record.trim();
      if (this.view === "leads" && values.record != null) {
        // The report accepts an exact record ID or a lead-name prefix, never both.
        const term = values.record.trim();
        const byId = /^CRM-LEAD-/i.test(term) || this.rows.some(row => row.name === term);
        values.record = byId ? term : "";
        values.search = byId ? "" : term;
      }
      return values;
    }

    periodField(f) {
      const date = value => new Date(value + "T00:00:00Z");
      const label = new Intl.DateTimeFormat("en-GB", {
        day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
      }).formatRange(date(f.from_date), date(f.to_date));
      const preset = { "Month to date": "This month", "Last month": "Last month", Available: "Till date" }[f.period];
      return `<div class="period-control">
        <label for="period-trigger">Period</label>
        <button type="button" id="period-trigger" data-action="choose-period" aria-haspopup="dialog"
          title="${esc(label)}">${summaryIcon("calendar")}<span>${esc(preset || label)}</span>
          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>
        </button>
        ${["period", "from_date", "to_date"].map(key =>
          `<input type="hidden" name="${key}" id="${key}" value="${esc(f[key])}">`).join("")}
      </div>`;
    }

    choosePeriod() {
      const trigger = this.el("period-trigger");
      const fields = this.el("selection").elements;
      const today = this.o.today;
      const first = today.slice(0, 7) + "-01";
      const last = day(first, -1);
      const min = this.o.demo ? this.o.first_day : "1000-01-01";
      const max = this.o.demo ? today : "9998-12-31";
      const presets = [
        ["Month to date", "This month", first, today],
        ["Last month", "Last month", last.slice(0, 7) + "-01", last],
        ["Available", "Till date", this.o.snapshot?.from_date || this.o.first_day || day(today, -365),
          this.o.snapshot?.to_date || today],
      ];
      const calendar = document.createElement("dialog");
      calendar.id = "period-calendar";
      calendar.setAttribute("aria-label", "Select date range");
      calendar.innerHTML = `<div class="range-content">
        <div class="range-presets">${presets.map(([key, label]) =>
          `<button type="button" data-preset="${key}">${label}</button>`).join("")}</div>
        <div class="range-dates">
          <label>From date<input type="date" id="range-from" min="${min}" max="${max}" required></label>
          <label>To date<input type="date" id="range-to" min="${min}" max="${max}" required></label>
        </div>
        <div class="range-month">
          <button type="button" data-step="-1" aria-label="Previous month">&#8249;</button>
          <strong aria-live="polite"></strong>
          <button type="button" data-step="1" aria-label="Next month">&#8250;</button>
        </div>
        <div class="range-week" aria-hidden="true">${["Mo","Tu","We","Th","Fr","Sa","Su"].map(d => `<span>${d}</span>`).join("")}</div>
        <div class="range-days"></div>
        <p class="range-hint" role="status"></p>
        <div class="range-actions">
          <button type="button" class="btn" data-cancel>Cancel</button>
          <button type="button" class="btn primary" data-apply>Apply</button>
        </div>
      </div>`;
      this.el("filters").append(calendar);
      const find = selector => calendar.querySelector(selector);
      const from = find("#range-from"), to = find("#range-to");
      from.value = fields.from_date.value;
      to.value = fields.to_date.value;
      let period = fields.period.value;
      let month = to.value.slice(0, 7);
      let pickingEnd = false;
      const monthFormat = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
      const dayFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "long", timeZone: "UTC" });
      const draw = focusDate => {
        const a = from.value, b = to.value;
        const start = month + "-01";
        const offset = (new Date(start).getUTCDay() + 6) % 7;
        const length = Number(endMonth(month).slice(-2));
        find(".range-month strong").textContent = monthFormat.format(new Date(start));
        find('[data-step="-1"]').disabled = start <= min;
        find('[data-step="1"]').disabled = endMonth(month) >= max;
        for (const button of calendar.querySelectorAll("[data-preset]"))
          button.setAttribute("aria-pressed", button.dataset.preset === period);
        const days = [];
        const active = focusDate || (b.startsWith(month) ? b : a.startsWith(month) ? a : start < min ? min : start);
        for (let i = 1; i <= length; i++) {
          const date = month + "-" + String(i).padStart(2, "0");
          const selected = a && b && date >= a && date <= b;
          const classes = [date === a ? "start" : "", date === b ? "end" : ""].join(" ");
          days.push(`<button type="button" class="${classes}" data-date="${date}"
            aria-label="${dayFormat.format(new Date(date))}" aria-pressed="${!!selected}" tabindex="${date === active ? 0 : -1}"
            ${date === today ? 'aria-current="date"' : ""} ${date < min || date > max ? "disabled" : ""}>
            ${i}</button>`);
        }
        const grid = find(".range-days");
        grid.innerHTML = days.join("");
        grid.firstElementChild.style.gridColumnStart = String(offset + 1);
        let error = "";
        if (!from.validity.valid || !to.validity.valid) error = "Enter two valid dates.";
        else if (a > b) error = "From date must be on or before To date.";
        else if (b > day(a, 365)) error = "Choose up to 366 days.";
        else if (this.view === "targets" && !this.o.demo && period === "Custom" && a !== b.slice(0, 7) + "-01")
          error = "For agent targets, start on the 1st and end in the same month.";
        const hint = find(".range-hint");
        hint.classList.toggle("invalid", Boolean(error));
        hint.textContent = error || (pickingEnd ? "Select an end date or apply for one day." : "Select a start date, then an end date.");
        find("[data-apply]").disabled = Boolean(error);
        if (focusDate) find(`[data-date="${focusDate}"]`)?.focus({ preventScroll: true });
      };
      calendar.oninput = event => {
        period = "Custom";
        pickingEnd = false;
        if (event.target.validity.valid) month = event.target.value.slice(0, 7);
        draw();
      };
      calendar.onclick = event => {
        if (event.target === calendar) return calendar.close();
        const button = event.target.closest("button");
        if (!button) return;
        const { date, step, preset } = button.dataset;
        if (date) {
          period = "Custom";
          if (!pickingEnd) from.value = to.value = date;
          else [from.value, to.value] = [from.value, date].sort();
          pickingEnd = !pickingEnd;
          draw(date);
        } else if (step) {
          month = (step === "1" ? day(endMonth(month), 1) : day(month + "-01", -1)).slice(0, 7);
          draw();
        } else if (preset) {
          const [, , a, b] = presets.find(([key]) => key === preset);
          period = preset;
          from.value = a;
          to.value = b;
          month = b.slice(0, 7);
          pickingEnd = false;
          draw();
        } else if (button.hasAttribute("data-apply")) {
          fields.period.value = period;
          fields.from_date.value = from.value;
          fields.to_date.value = to.value;
          calendar.close();
          this.apply();
        } else calendar.close();
      };
      calendar.onkeydown = event => {
        const date = event.target.dataset.date;
        const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key];
        if (!date || !step) return;
        event.preventDefault();
        const next = day(date, step);
        if (next < min || next > max) return;
        if (month === next.slice(0, 7)) {
          event.target.tabIndex = -1;
          const target = find(`[data-date="${next}"]`);
          target.tabIndex = 0;
          target.focus();
        } else {
          month = next.slice(0, 7);
          draw(next);
        }
      };
      const position = () => {
        if (window.innerWidth < 640) {
          calendar.removeAttribute("style");
          return;
        }
        const box = trigger.getBoundingClientRect();
        calendar.style.left = Math.max(8, Math.min(box.left, window.innerWidth - calendar.offsetWidth - 8)) + "px";
        calendar.style.top = Math.max(8, Math.min(box.bottom + 6, window.innerHeight - calendar.offsetHeight - 8)) + "px";
        calendar.style.margin = "0";
      };
      const resize = new ResizeObserver(position);
      calendar.onclose = () => {
        resize.disconnect();
        calendar.remove();
      };
      draw();
      calendar.showModal();
      position();
      resize.observe(calendar);
      resize.observe(trigger);
      find(`[data-date="${to.value}"]`)?.focus({ preventScroll: true });
    }

    change(input) {
      const form = this.el("selection");
      if (!form || !form.contains(input)) return;
      const k = input.name;
      if (k === "department" || k === "team") {
        const values = this.values();
        const saved = this.f;
        this.f = {
          ...saved,
          ...values,
          agent: "",
          lead_team: "",
          ...(k === "department" ? { team: "" } : {}),
        };
        this.form();
        this.f = saved;
      }
    }
    apply(focusRegister = false) {
      const next = { ...this.f, ...this.values() };
      if (next.period === "Custom" && (!next.from_date || !next.to_date)) {
        frappe.msgprint(__("Choose both dates for the date range."));
        return;
      }
      if (next.from_date > next.to_date) {
        frappe.msgprint(__("From date must be on or before To date."));
        return;
      }
      if (next.period === "Custom" && next.to_date > day(next.from_date, 365)) {
        frappe.msgprint(__("Choose a date range of up to 366 days."));
        return;
      }
      if (next.to_date) next.month = next.to_date.slice(0, 7);
      if (this.view === "sales" && (next.from_date !== this.f.from_date || next.to_date !== this.f.to_date)) {
        this.salesCutoff = null;
        next.target_period = next.from_date === next.month + "-01" &&
          next.to_date === endMonth(next.month) ? "Monthly" : "Daily";
      }
      if (this.view === "sales" && (next.period === "Custom" || this.f.period === "Custom"))
        this.beforeSales = null;
      this.f = next;
      this.filtersExpanded = false;
      this.allowReportLoad = true;
      // Apply filters is an explicit refresh request. Never let a pending
      // cache-only tab load turn this into another cached response.
      this.cacheOnly = false;
      this.load(0, false, { focusRegister });
    }
    payload() {
      const { period, month, ...filters } = this.f;
      if (this.o.selected_role) filters.role = this.o.selected_role;
      if (this.view === "targets" && period !== "Custom") {
        filters.from_date = month + "-01";
        const monthEnd = endMonth(month);
        filters.to_date =
          filters.target_period === "Daily" && month === this.o.today.slice(0, 7)
            ? this.o.today
            : monthEnd;
      }
      const v = this.view;
      if (!this.usesEncounters(v) && v !== "leads") {
        for (const k of [
          "sales_type",
          "source",
          "origin",
          "pipeline",
          "channel",
        ])
          delete filters[k];
      }
      if (this.usesEncounters(v) && filters.source)
        filters.origin = filters.source;
      if (!["overview", "leads"].includes(v)) delete filters.pipeline;
      if (!["overview", "leads"].includes(v)) delete filters.source;
      if (v !== "patients" && filters.motion !== "Repeat")
        delete filters.followup;
      if (this.offset && this.cursors?.[this.offset])
        filters.after = this.cursors[this.offset];
      return filters;
    }
    get registerSize() {
      return tenRowRegisters.includes(this.view) ? 10 : 25;
    }
    async load(
      offset = 0,
      refresh = false,
      { paging = false, focusRegister = false, keepTeams = false } = {}
    ) {
      // Always ask the report endpoint for this view. Browser localStorage is
      // only a last-resort fallback after the cached S3 response times out.
      // Restoring it before the request made filters and tabs appear frozen
      // because an old report was rendered and the new response was skipped.
      this.destroyCharts();
      const ticket = ++this.seq;
      this.offset = offset;
      if (this.view === "targets" && !this.o.demo && this.f.period === "Custom" &&
          this.f.from_date !== this.f.to_date.slice(0, 7) + "-01") {
        this.reportData = null;
        this.filtersExpanded = true;
        this.form();
        this.el("result").removeAttribute("aria-busy");
        this.el("result").innerHTML = note(
          "Agent targets are monthly. Choose the first day of the month as From date and an end date in the same month.", true);
        return;
      }
      if (!offset && this.view === "targets" && !paging) {
        this.agentRegisterFilter = { team: "", query: "", page: 0 };
        this.targetTeams = [];
        this.targetSummaryOffset = 0;
      }
      if (!offset && this.view === "sales") {
        this.salesTargetPage = 0;
        this.salesTargetTeam = "";
        this.salesTargetAgents = false;
        this.salesTargetError = "";
      }
      const {
        motion,
        team,
        agent,
        department,
        company,
        from_date,
        to_date,
        month,
      } = this.f;
      const key = JSON.stringify([
        this.view,
        this.f.kind,
        motion,
        team,
        agent,
        department,
        company,
        from_date,
        to_date,
        month,
      ]);
      if (this.choiceKey !== key) {
        this.observed = {};
        this.leadStatuses = [];
        this.choiceKey = key;
      }
      this.reportData = null;
      this.form();
      this.el("stamp").textContent = refresh
        ? "Fetching latest data…"
        : "Loading…";
      this.el("result").setAttribute("aria-busy", "true");
      this.el("result").innerHTML =
        this.reportHeader() +
        '<div id="notice">Reading local records…</div>';
      try {
        if (this.view === "earnings") {
          await this.earnings(ticket);
          if (ticket === this.seq) {
            this.setStamp(new Date().toISOString());
          }
          return;
        }
        if (!offset) this.cursors = {};
        const browserFallback = !offset && this.readReportCache();
        const cachedRequest = query("vobiz_analytics.api.report", {
          view: this.view,
          filters: JSON.stringify(this.payload()),
          dataset: this.dataset,
          offset,
          refresh: refresh ? 1 : 0,
          cached: this.cacheOnly ? 1 : 0,
          period: this.f.period,
        });
        // A slower snapshot lookup must not restore an unrelated filter or page.
        const d = await cachedRequest;
        if (ticket !== this.seq) return;
        if (!d) {
          this.allowReportLoad = false;
          this.rows = [];
          this.setStamp(this.o?.snapshot?.last_completed);
          const fallback = browserFallback;
          if (fallback && fallback.view === this.view) {
            this.restoreReportCache(fallback);
            this.el("result").insertAdjacentHTML(
              "afterbegin",
              note("Showing the last cached report. Click Fetch latest data to update it.", true)
            );
            return;
          }
          this.el("result").removeAttribute("aria-busy");
          this.el("result").innerHTML = note(
            this.f.period === "Custom"
              ? "Select Apply to load this tab for the chosen date range."
              : this.o.can_fetch
                ? "Ready. Click Fetch latest data to read local records."
                : "No report loaded yet. An Administrator or System Manager must fetch the latest data."
          );
          return;
        }
        this.reportData = d;
        if (d.report_through) {
          // Keep pagination and drill-downs on the same saved cutoff.
          if (this.f.period === "Month to date" || this.view === "sales") this.f.to_date = d.report_through;
          this.form();
        }
        this.cursors[offset + this.registerSize] = d.after;
        this.rows = d.rows;
        this.exportable = d.exportable;
        if (this.view === "encounters" && !offset) {
          const status = this.el("status");
          if (status) {
            for (const state of Object.keys(d.groups.status || {})) {
              if (![...status.options].some((o) => o.value === state))
                status.add(new Option(state, state));
            }
          }
        }
        if (this.view === "leads" && !offset)
          this.leadStatuses = unique([...this.leadStatuses, ...Object.keys(d.groups.leads || {})]);
        if (d.groups.choices) {
          const keys = ["source", "pipeline", "followup", "sales_type"];
          for (const k of keys.map((key) => key + "s"))
            this.observed[k] = unique([
              ...(this.observed[k] || []),
              ...(d.groups.choices[k] || []),
            ]).slice(0, 250);
          for (const k of keys) {
            const select = this.el(k);
            if (
              !select ||
              (k === "pipeline" &&
                (this.f.motion === "Repeat" ||
                  !["overview", "leads"].includes(this.view) ||
                  !this.o.views.includes("leads")))
            )
              continue;
            for (const item of this.observed[k + "s"]) {
              if (k === "sales_type" && ["Fresh", "Repeat"].includes(item))
                continue;
              if (![...select.options].some((o) => o.value === item))
                select.add(new Option(item, item));
            }
            if (select.options.length > 1) select.disabled = false;
          }
        }
        this.currency =
          d.currency ||
          this.o.companies.find((c) => c.name === this.f.company)
            ?.default_currency;
        if (!offset) {
          this.stats = d.stats;
          this.totalEntries = d.total_entries;
          if (!paging) {
            this.followupOffset = 0;
            this.resetActivityAgents();
          }
          this.groups = d.groups;
          this.ownerHidden = d.owner_hidden;
          this.patientOwnerHidden = d.patient_owner_hidden;
        }
        if (this.view === "encounters" || this.view === "overview") {
          this.prepareScorecard(paging, keepTeams);
        }
        this.renderReport(d);
        if (focusRegister || (paging && tenRowRegisters.includes(this.view)))
          this.el("register-footer")
            ?.closest(".panel")
            .scrollIntoView({ block: "start" });
        this.saveReportCache(d.timestamp);
        this.setStamp(d.timestamp);
      } catch (e) {
        if (ticket === this.seq) {
          const text = JSON.stringify(e || "").toLowerCase();
          if (
            text.includes("outside your vobiz analytics access") &&
            this.o?.selected_role &&
            !this._roleRecovery
          ) {
            this._roleRecovery = true;
            this.el("role").value = "";
            this.show({ role: "" });
          } else this.error();
        }
      } finally {
        if (ticket === this.seq) {
          this.el("result").removeAttribute("aria-busy");
          const fetch = this.el("actions").querySelector("button");
          if (fetch) fetch.disabled = false;
        }
      }
    }
    setStamp(value) {
      const stamp = this.el("stamp");
      const timeZone = this.o?.timezone || "Asia/Kolkata";
      const instant = parseSiteTimestamp(value, timeZone);
      if (!instant) {
        stamp.textContent = "No sync time available";
        return;
      }
      const date = new Intl.DateTimeFormat("en-GB", {
        day: "2-digit", month: "short", year: "numeric", timeZone,
      }).format(instant);
      const time = new Intl.DateTimeFormat("en-IN", {
        hour: "2-digit", minute: "2-digit", hour12: true, timeZone, timeZoneName: "short",
      }).format(instant).toUpperCase();
      stamp.innerHTML = `<span class="sync-card">
        <span class="sync-label">Last synced</span>
        <time datetime="${instant.toISOString()}">${esc(date)} &middot; ${esc(time)}</time>
      </span>`;
    }
    reportCacheKey() {
      const value = JSON.stringify({
        dataset: this.dataset,
        scope: this.scopeSignature,
        view: this.view,
        filters: this.f,
      });
      let hash = 2166136261;
      for (let i = 0; i < value.length; i++) {
        hash ^= value.charCodeAt(i);
        hash = Math.imul(hash, 16777619);
      }
      // The HTML renderer is versioned separately from the report payload so
      // a browser never restores a pre-redesign string after an asset update.
      const prefix = exactCacheViews.includes(this.view) ? "vobiz-analytics:report:v7:" : "vobiz-analytics:report:v6:";
      return prefix + (hash >>> 0).toString(16);
    }
    readReportCache() {
      if (frappe.session.user !== "Administrator" || this.o?.selected_role) return null;
      try {
        return JSON.parse(localStorage.getItem(this.reportCacheKey()) || "null");
      } catch (e) {
        return null;
      }
    }
    saveReportCache(timestamp) {
      if (frappe.session.user !== "Administrator" || this.o?.selected_role) return;
      // Only the first page can be restored without a preceding page cursor.
      if (headerRegisters.includes(this.view) && this.offset) return;
      try {
        localStorage.setItem(
          this.reportCacheKey(),
          JSON.stringify({
            dataset: this.dataset,
            scope: this.scopeSignature,
            view: this.view,
            filters: this.f,
            rows: this.rows,
            stats: this.stats,
            groups: this.groups,
            totalEntries: this.totalEntries,
            exportable: this.exportable,
            currency: this.currency,
            ownerHidden: this.ownerHidden,
            patientOwnerHidden: this.patientOwnerHidden,
            more: this.reportData?.more,
            after: this.reportData?.after,
            callDetails: this.reportData?.call_details,
            reportThrough: this.reportData?.report_through,
            timestamp,
          })
        );
      } catch (e) {
        localStorage.removeItem(this.reportCacheKey());
      }
    }
    restoreReportCache(cache) {
      this.view = cache.view;
      this.f = cache.filters;
      if (["targets", "sales"].includes(this.view) && !this.f.target_period)
        this.f.target_period = "Daily";
      this.rows = cache.rows || [];
      // Restore the first-page cursor, including older copies that only saved rows.
      let after = cache.after;
      if (headerRegisters.includes(this.view)) {
        this.offset = 0;
        const last = this.rows.at(-1);
        const date = ["leads", "activity"].includes(this.view) ? last?.creation : last?.encounter_date;
        if (this.view !== "shipping" && !after && cache.more && date && last.name && !this.o.demo)
          after = JSON.stringify([date, last.name]);
        this.cursors = { [this.registerSize]: after };
      }
      this.stats = cache.stats || {};
      this.groups = cache.groups || {};
      this.resetActivityAgents();
      if (this.view === "leads" && !this.f.status)
        this.leadStatuses = Object.keys(this.groups.leads || {});
      this.totalEntries = cache.totalEntries;
      this.exportable = cache.exportable;
      this.currency = cache.currency;
      this.ownerHidden = cache.ownerHidden;
      this.patientOwnerHidden = cache.patientOwnerHidden;
      this.agentRegisterFilter = { team: "", query: "", page: 0 };
      this.targetTeams = [];
      this.targetSummaryOffset = 0;
      this.reportData = {
        rows: this.rows,
        more: !!cache.more,
        after,
        total_entries: this.totalEntries,
        stats: this.stats,
        groups: this.groups,
        call_details: cache.callDetails ?? (this.view !== "activity" || this.rows.length > 0),
        exportable: this.exportable,
      };
      this.form();
      this.el("result").removeAttribute("aria-busy");
      if (["overview", "encounters"].includes(this.view)) this.prepareScorecard(false, false);
      this.renderReport(this.reportData);
      this.setStamp(cache.timestamp);
    }
    error() {
      this.rows = [];
      this.el("stamp").textContent = "Update unavailable";
      this.el("result").removeAttribute("aria-busy");
      this.el("result").innerHTML = note(
        "Report unavailable. Check your permissions and date range.",
        true
      );
      if (!this.o) {
        this.el("role").replaceChildren();
        this.el("result").innerHTML += btn("Back to my reports", "home");
      }
    }
    person(id, action, index) {
      const label = this.names[id] || id || "Unassigned",
        initial = label[0]?.toUpperCase() || "–";
      const content = `<span class="person" title="${esc(
        id
      )}"><span class="avatar">${esc(initial)}</span>${esc(label)}</span>`;
      return action
        ? `<button class="link" data-action="${action}" data-value="${esc(
            index
          )}">${content}</button>`
        : content;
    }
    renderReport(d) {
      this.destroyCharts();
      const trackingNote = this.groups?.encounter_tracking
        ? note("For orders without a linked shipment, tracking comes from the patient encounter. Shipment history is unavailable for those orders.")
        : "";
      const callNote = this.groups?.call_query_unavailable &&
        (this.view === "conversion" || this.stats?.calls == null)
        ? note("Call metrics are unavailable for this broad date range. Narrow the period or select a team.", true)
        : "";
      const header = this.reportHeader();
      this.el("result").innerHTML = header + trackingNote + callNote + this.summary() + this.register(d);
      if (this.el("activity-agent-select")) this.bindActivityAgentPicker();
      this.mountCharts();
    }

    destroyCharts() {
      for (const chart of this.charts) chart.destroy();
      this.charts = [];
      this.chartSpecs = [];
    }

    plot(id, title, height, type, labels, datasets, options = {}) {
      if (!datasets.some(d => d.data.some(n => n != null)))
        return '<div class="chart-empty">No matching records</div>';
      this.chartSpecs.push({ id, type, data: { labels, datasets }, options });
      const description = labels.map((label, i) =>
        label + ": " + datasets.map(d => [d.label, num(d.data[i])].filter(Boolean).join(" ")).join(", ")
      ).join("; ");
      return `<div class="plot" style="height:${height}px"><canvas id="${id}" role="img" aria-label="${esc(title + ". " + description)}"></canvas></div>`;
    }

    async mountCharts() {
      // Rendering replaces the whole report. Ignore a pending import if the user switched tabs.
      const specs = this.chartSpecs;
      if (!specs.length) return;
      const Chart = await this.chartLibrary;
      if (specs !== this.chartSpecs) return;
      const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      for (const { id, type, data, options } of specs) {
        const canvas = this.el(id);
        if (!canvas?.isConnected) continue;
        // Match the reference's first animation without replaying it on table pagination.
        const signature = JSON.stringify(data);
        const animate = !reduced && this.drawnCharts.get(id) !== signature;
        try {
          if (!Chart) throw new Error("Chart.js could not load");
          const chart = new Chart(canvas, {
            type, data,
            options: {
              responsive: true, maintainAspectRatio: false,
              animation: animate ? { duration: 1000, easing: "easeOutQuart" } : false,
              plugins: { legend: { display: false } },
              ...options,
            },
          });
          this.charts.push(chart);
          this.drawnCharts.set(id, signature);
        } catch (error) {
          Chart?.getChart(canvas)?.destroy();
          console.error("Vobiz chart unavailable", id, error);
          canvas.parentElement.className = "chart-fallback";
          canvas.parentElement.style.height = "auto";
          canvas.replaceWith(canvas.getAttribute("aria-label"));
        }
      }
    }

    axes(horizontal = false, money = false, stacked = false) {
      const values = { stacked, beginAtZero: true, grid: { color: "#f1f5f9" } };
      if (money) values.ticks = { callback: value => this.lakhs(value) };
      const categories = { stacked, grid: { display: false } };
      return horizontal ? { x: values, y: categories } : { x: categories, y: values };
    }

    lakhs(value) {
      return (this.currency && this.currency !== "INR" ? this.currency + " " : "₹") + num(value) + "L";
    }

    chart(calls = false) {
      const source = (calls ? this.groups.attempts : this.groups.amounts) || {};
      const start = this.f.from_date;
      const end = this.reportData?.report_through || this.f.to_date;
      const monthlyCalls = calls && this.activityMode === "Monthly";
      const monthlySales = !calls && Date.parse(end) - Date.parse(start) >= 70 * 86400000;
      const formatDate = value => new Date(value + "T00:00:00Z").toLocaleDateString("en-US", {
        timeZone: "UTC", month: "short", day: "numeric",
      });
      const series = [];
      let sum = 0;
      for (let d = start; d <= end; d = day(d, 1)) {
        if (monthlySales && d !== endMonth(d.slice(0, 7)) && d !== end) continue;
        sum += Number(source[monthlySales ? d.slice(0, 7) + "-01" : d] || 0);
        if (monthlyCalls) {
          if (d === end || d === endMonth(d.slice(0, 7))) {
            const label = new Date(d + "T00:00:00Z").toLocaleDateString("en-US", {
              timeZone: "UTC", month: "short", year: "numeric",
            });
            series.push([label, sum]);
            sum = 0;
          }
          continue;
        }
        series.push([formatDate(d), calls ? sum : sum / 100000]);
      }
      const limit = monthlyCalls ? series.length : calls ? 7 : 9;
      const sampled = series.length <= limit ? series : Array.from({ length: limit },
        (_, i) => series[Math.round((series.length - 1) * i / (limit - 1))]);
      const title = calls ? "Call activity trend" : "Cumulative Encounter Sales Trend";
      const range = formatDate(start) + " – " + formatDate(end);
      const total = calls ? this.stats.calls : this.stats.sales;
      if (total == null && !Object.keys(source).length)
        return panel(title, range, '<div class="chart-empty">No matching records</div>');
      const chart = this.plot(calls ? "callTrendChart" : "overviewSalesChart", title,
        calls ? 256 : 288, "line", sampled.map(([date]) => date), [{
          label: monthlyCalls ? "Monthly Attempts" : calls ? "Cumulative Attempts" : "Cumulative Sales (₹ Lakhs)",
          data: sampled.map(([, value]) => value),
          borderColor: "#2563eb", backgroundColor: "rgba(37, 99, 235, 0.08)",
          fill: true, tension: calls ? 0.3 : 0.35,
          // Keep the curve within the measured totals when call volume levels off.
          ...(calls && { cubicInterpolationMode: "monotone" }),
          ...(!calls && { borderWidth: 2.5, pointRadius: 3, pointBackgroundColor: "#2563eb" }),
        }], { scales: this.axes(false, !calls) });
      const warning = !calls && this.stats.unpriced
        ? note(num(this.stats.unpriced) + " completed orders without order items.", true) : "";
      return panel(title, (monthlyCalls ? "Monthly call volume" : calls ? "Daily attempts · Creation date" :
        (monthlySales ? "Monthly" : "Encounter date") + " · Actual cumulative revenue") + " (" + range + ")",
        chart + warning, `<span class="chart-total">${esc(total == null ? "—" : calls ? num(total) : this.lakhs(total / 100000))} Total</span>`);
    }


    breakdown(data, max, action = "status", cls = "breakdown-row") {
      return Object.entries(data)
        .map(
          ([key, n]) =>
            `<div class="${cls}">${
              action ? link(pretty(key), action, key) : esc(pretty(key))
            }<meter min="0" max="${Math.max(1, max)}" value="${
              n || 0
            }" aria-label="${esc(key)}"></meter><strong>${num(
              n
            )}</strong></div>`
        )
        .join("");
    }
    typeValues() {
      return [["Order", "Orders"], ["Followup", "Follow-ups"], ["Appointment", "Appointments"]].map(([kind, label]) => {
        const counts = this.groups.by_type?.[kind] || {};
        const total = Object.values(counts).reduce((sum, value) => sum + Number(value || 0), 0);
        const detail = kind === "Followup" ? num(counts.Draft || 0) + " drafts" : num(counts.Completed || 0) + " completed";
        return [label, total, detail];
      });
    }

    ring(id, title, height, entries, colors, cutout, position, onClick) {
      const labels = entries.map(([key]) => key);
      const data = entries.map(([, value]) => value);
      const legend = position ? { display: true, position } : { display: false };
      if (position === "bottom") legend.labels = { boxWidth: 10, font: { size: 11 } };
      const plot = this.plot(id, title, height, cutout ? "doughnut" : "pie", labels, [{
        data, backgroundColor: colors, borderWidth: position === "right" ? 0 : 2,
        borderColor: "#fff", hoverOffset: position ? 0 : 6,
      }], { cutout, plugins: { legend }, ...(onClick && { onClick }) });
      if (position) return plot;
      const items = entries.map(([label, value, detail], i) =>
        `<div><i style="background:${colors[i % colors.length]}"></i><span>${esc(label)}</span><b>${num(value)}${detail ? " <small>(" + esc(detail) + ")</small>" : ""}</b></div>`
      ).join("");
      return `<div class="donut-layout">${plot}<div class="donut-legend">${items}</div></div>`;
    }

    chartTeams() {
      if (this.groups.team_summary?.length) return this.groups.team_summary;
      // Personal and leader reports have scoped agent rows only. Keep these
      // chart totals separate from the scorecard's team comparison controls.
      const teams = new Map();
      for (const row of this.scoreRows || []) {
        const team = row.team?.trim();
        if (!team) continue;
        if (!teams.has(team)) teams.set(team, { team, sales: 0, encounters: 0, counts: {} });
        const total = teams.get(team);
        total.sales += Number(row.sales || 0);
        total.encounters += Number(row.encounters || 0);
        for (const kind of ["Order", "Appointment", "Followup"])
          total.counts[kind] = (total.counts[kind] || 0) + Number(row.counts?.[kind] || 0);
      }
      return [...teams.values()];
    }

    overviewCharts() {
      const g = this.groups;
      const teams = this.chartTeams().filter(r => r.team?.trim() && r.sales > 0)
        .sort((a, b) => b.sales - a.sales).slice(0, 6);
      const statuses = g.status || {};
      const keys = new Set(["Completed", "Draft", "Dispatched", "PRX Pending", "Hold", "Cancelled", "Duplicated", ...Object.keys(statuses)]);
      const rows = Array.from(keys, key => [key, Number(statuses[key] || 0)]);
      const line = this.chart();
      const types = this.ring("overviewTypeChart", "Encounter types", 192, this.typeValues(),
        ["#2563eb", "#10b981", "#f59e0b"], "64%");
      const personal = this.o.current_role === "Agent";
      const bars = this.plot("overviewTeamBarChart", personal ? "Your sales" : "Team sales", 288, "bar", teams.map(r => r.team), [{
        label: "Sales (₹ Lakhs)", data: teams.map(r => r.sales / 100000), backgroundColor: "#3b82f6", borderRadius: 6,
      }], { indexAxis: "y", scales: this.axes(true, true) });
      const status = this.ring("overviewStatusChart", "Encounter status", 224, rows,
        ["#10b981", "#f59e0b", "#3b82f6", "#8b5cf6", "#f97316", "#f43f5e", "#94a3b8"], "62%");
      const total = rows.reduce((sum, [, value]) => sum + value, 0);
      return `<div class="overview-chart-grid overview-primary">${line}${panel("Encounter Type Breakdown", "Orders, Appointments & Follow-ups", types)}</div>` +
        `<div class="overview-chart-grid equal-charts overview-secondary">${panel(personal ? "Your Sales (₹ Lakhs)" : "Top Teams by Sales (₹ Lakhs)", personal ? "Your encounter sales in the selected period" : "Quick revenue comparison across leading teams", bars)}${panel("Encounter Status Details", "Breakdown by workflow & fulfillment status", status, `<span class="chart-total">Total: ${num(total)}</span>`)}</div>`;
    }

    encounterCharts() {
      const subtitle = this.o.current_role === "Agent" ? "Your encounters only" : "Top 6 teams by total encounters";
      const rows = this.chartTeams()
        .filter(r => r.team?.trim() && r.encounters > 0)
        .sort((a, b) => b.encounters - a.encounters || a.team.localeCompare(b.team))
        .slice(0, 6);
      const bars = this.plot("encountersTeamChart", subtitle, 288, "bar", rows.map(r => r.team), [
        { label: "Orders & appointments", data: rows.map(r => Number(r.counts?.Order || 0) + Number(r.counts?.Appointment || 0)), backgroundColor: "#10b981", borderRadius: 4 },
        { label: "Follow-ups", data: rows.map(r => Number(r.counts?.Followup || 0)), backgroundColor: "#3b82f6", borderRadius: 4 },
      ], { scales: this.axes(false, false, true), plugins: { legend: { display: true } } });
      const pie = this.ring("encountersPieChart", "Encounter mix", 256,
        this.typeValues().map(([key, value]) => [key + " (" + num(value) + ")", value]),
        ["#10b981", "#3b82f6", "#f59e0b"], 0, "top");
      return `<div class="overview-chart-grid">${panel("Encounters by Team (Orders vs Follow-ups)", subtitle, bars)}${panel("Status Mix", "Orders vs Follow-ups vs Appointments", pie)}</div>`;
    }

    shipmentVisuals(counts) {
      const statuses = [
        ["Delivered", "#10b981"], ["RTO", "#e11d48"], ["In transit", "#2563eb"],
        ["Cancelled", "#64748b"], ["Unknown", "#9333ea"], ["Lost", "#f59e0b"],
      ];
      const label = key => key === "In transit" ? "In Transit" : key;
      const mix = this.plot("shipmentStatusChart", "Shipment position", 256, "doughnut",
        statuses.map(([key]) => label(key)), [{
          data: statuses.map(([key]) => Number(counts[key] || 0)),
          backgroundColor: statuses.map(([, color]) => color), borderWidth: 0,
        }], {
          cutout: "62%",
          plugins: {
            legend: {
              position: "right",
              labels: {
                generateLabels(chart) {
                  const defaults = chart.constructor.overrides.doughnut.plugins.legend.labels;
                  const values = chart.data.datasets[0].data;
                  return defaults.generateLabels(chart).map(item => ({
                    ...item, text: `${item.text} (${num(values[item.index])})`,
                  }));
                },
              },
            },
          },
          onResize(chart, { width }) {
            const legend = chart.options.plugins.legend;
            legend.position = width < 400 ? "bottom" : "right";
            legend.labels.boxWidth = width < 400 ? 10 : 40;
          },
        });
      const sales = statuses.filter(([key]) => key !== "Unknown");
      const unit = this.currency && this.currency !== "INR" ? this.currency : "₹";
      const bars = this.plot("shipmentValueChart", "Shipment sales", 256, "bar",
        sales.map(([key]) => label(key) + " Sales"), [{
          label: `Sales Value (${unit} Lakhs)`,
          data: sales.map(([key]) => Number(this.groups.shipment_sales?.[key]?.amount || 0) / 100000),
          backgroundColor: sales.map(([, color]) => color), borderRadius: 6,
        }], {
          scales: this.axes(false, true),
          plugins: {
            legend: { display: false },
            tooltip: { callbacks: { label: context => context.dataset.label + ": " + num(context.parsed.y) } },
          },
        });
      return `<div class="overview-chart-grid equal-charts shipment-charts">
        ${panel("Shipment position", "Dispatched shipments · OPD and cancellations excluded", mix)}
        ${panel(`Shipment sales value (${unit} Lakhs)`, "Delivered vs RTO vs In Transit vs Cancelled vs Lost", bars)}
      </div>`;
    }

    teamTargets(id, height, teams = this.groups.teams || this.groups.team_summary || []) {
      const actual = row => Number(row.target_sales ?? row.sales ?? 0);
      const ranked = [...teams]
        .sort((a, b) => actual(b) - actual(a));
      const rows = this.view === "sales"
        ? ranked.filter(r => r.team?.trim() && !["Unassigned", "Unmapped"].includes(r.team.trim())).slice(0, 6)
        : ranked;
      const daily = this.f.target_period === "Daily";
      if (!rows.length && this.view === "sales" &&
          (this.f.from_date.slice(0, 7) !== this.f.to_date.slice(0, 7) || !this.f.from_date.endsWith("-01"))) {
        return '<div class="chart-empty">For team targets, select a period starting on the first day of a month and ending in the same month.</div>';
      }
      const goals = rows.map(r => daily ? r.daily_target : r.target);
      const datasets = [{ label: "Actual Achieved (₹L)", data: rows.map(r => actual(r) / 100000), backgroundColor: "#10b981", borderRadius: 4 }];
      if (goals.some(n => n != null)) datasets.unshift({
        label: daily ? "Daily Target (₹L)" : "Monthly Target (₹L)", data: goals.map(n => n == null ? null : n / 100000),
        backgroundColor: "#cbd5e1", borderRadius: 4,
      });
      return this.plot(id, "Team sales", height, "bar", rows.map(r => r.team || "Unmapped"), datasets,
        { scales: this.axes(false, true), plugins: { legend: { display: true } } });
    }

    reportHeader() {
      const view = this.view;
      const heading = {
        sales: ["Sales & Payments Summary", "Focused revenue, target pace, reconciliation & order tracking"],
        activity: ["Activity Overview", "Call attempts, outcomes, coverage & agent calling activity"],
        targets: ["Agent Analytics Summary", "Targets, achievement pace & individual agent performance"],
      }[view];
      if (!heading || (view === "targets" && this.o.demo)) return "";
      const current = view === "activity" ? this.activityMode : this.targetMode;
      const buttons = ["Daily", "Monthly"].map(mode =>
        `<button type="button" data-action="${view}-mode" data-value="${mode}"
          aria-pressed="${mode === current}">${mode}</button>`
      ).join("");
      return `<section class="panel report-summary ${view}-summary">
        <div><h2>${esc(heading[0])}</h2><p>${esc(heading[1])}</p></div>
        <div class="report-mode ${view}-mode"><span id="${view}-mode-label">View mode</span>
          <div role="group" aria-labelledby="${view}-mode-label">${buttons}</div>
        </div>
      </section>`;
    }

    switchSummaryMode(view, mode) {
      if (view !== this.view || !["Daily", "Monthly"].includes(mode)) return;
      if (view === "activity") {
        if (mode === this.activityMode) return;
        this.activityMode = mode;
      } else {
        // Both target amounts and the actuals come from the same scoped report.
        if (mode === this.f.target_period) return;
        this.f.target_period = mode;
        const info = this.el("selection")?.querySelector(".filter-toggle span");
        if (info) info.textContent = mode + "  \u00b7  " + this.f.month;
      }
      if (this.reportData) {
        const record = this.el("record")?.value;
        this.renderReport(this.reportData);
        if (record != null && this.el("record")) this.el("record").value = record;
      } else {
        this.el("result").querySelector(`.${view}-summary`).outerHTML = this.reportHeader();
      }
      this.el("result").querySelector(`.${view}-mode [aria-pressed="true"]`)?.focus({ preventScroll: true });
    }

    get targetMode() {
      return this.f.target_period === "Monthly" ? "Monthly" : "Daily";
    }

    startSalesMonth(filters) {
      // Start the default Sales tab on the last successful snapshot month,
      // including when the scheduler is off and today is in a later month.
      const through = this.o.snapshot?.last_completed?.slice(0, 10);
      if (!this.o.demo && filters.period === "Available" && through && through < filters.to_date)
        filters.to_date = through;
      const month = filters.to_date.slice(0, 7);
      filters.month = month;
      filters.from_date = month + "-01";
      filters.period = filters.to_date === this.o.today || filters.to_date === through ? "Month to date" : "Custom";
    }

    switchSalesMode(mode) {
      if (this.view !== "sales" || !["Daily", "Monthly"].includes(mode)) return;
      const f = this.f;
      const month = f.to_date.slice(0, 7);
      const first = month + "-01";
      const last = endMonth(month);
      const previousEnd = day(this.o.today.slice(0, 7) + "-01", -1);
      const current = month === this.o.today.slice(0, 7);
      // Remember the selected cutoff when switching back from a full month.
      if (this.targetMode === "Daily" || f.to_date !== last)
        this.salesCutoff = f.to_date;
      const cutoff = this.salesCutoff?.startsWith(month + "-")
        ? this.salesCutoff : current ? this.o.today : last;
      const end = mode === "Monthly" ? last : cutoff;
      const sameRange = f.from_date === first && f.to_date === end;
      if (sameRange && mode === this.targetMode) return;
      this.targetSummaryOffset = 0;
      f.target_period = mode;
      if (sameRange && this.reportData && !this.el("result").hasAttribute("aria-busy")) {
        // A sales response already contains both target amounts for this range.
        this.renderReport(this.reportData);
        return;
      }
      Object.assign(f, {
        month, from_date: first, to_date: end,
        period: mode === "Daily" && (end === this.o.today || end === this.o.snapshot?.last_completed?.slice(0, 10)) ? "Month to date"
          : end === previousEnd
          ? "Last month" : "Custom",
      });
      this.allowReportLoad = true;
      this.cacheOnly = false;
      return this.load();
    }

    salesVisuals() {
      const sales = this.groups.shipment_sales;
      const statuses = ["Delivered", "In transit", "RTO", "Cancelled"];
      if (sales?.Lost?.completed || sales?.Lost?.amount) statuses.push("Lost");
      const names = statuses.map(key => key === "In transit" ? "In Transit" : key);
      const entries = statuses.map((key, i) => {
        const { amount = 0, completed = 0 } = sales?.[key] || {};
        return [`${names[i]} (${num(completed)} · ${this.lakhs(amount / 100000)})`, Number(amount)];
      });
      const mix = sales
        ? this.ring("spFulfillmentChart", "Fulfillment sales mix by completed encounter count and amount", 240,
            entries, ["#10b981", "#2563eb", "#f59e0b", "#f43f5e", "#64748b"], "62%", "bottom")
        : '<div class="chart-empty">Delivery data unavailable</div>';
      const mode = this.targetMode;
      const title = `Team Target vs Actual (${mode === "Daily" ? "Daily Pace" : "Monthly Goal"} · ₹ Lakhs)`;
      const badge = `<span class="chart-total">${mode} View</span>`;
      return `<div class="overview-chart-grid sales-charts">
        ${panel("Fulfillment Sales Mix", names.join(" vs "), mix)}
        ${panel(title, "Compare target vs achieved across leading teams", this.teamTargets("spTeamTargetChart", 240), badge)}
      </div>`;
    }

    outcomes(t) {
      const entries = [
        ["no_answer", "No Answer", "#f59e0b"],
        ["connected", "Connected", "#10b981"],
        ["cancelled", "Cancelled", "#94a3b8"],
        ["busy", "Busy", "#3b82f6"],
        ["failed", "Failed", "#e11d48"],
        ["other", "Other", "#64748b"],
      ].filter(([key]) => key !== "other" || t.other > 0 || this.f.status === key);
      if (!entries.some(([key]) => t[key] > 0))
        return '<div class="chart-empty">No call outcomes available</div>';
      const chart = this.plot("callOutcomesChart", "Call outcomes", 240, "doughnut",
        entries.map(([, label]) => label), [{
          data: entries.map(([key]) => t[key]),
          backgroundColor: entries.map(([, , color]) => color),
          borderWidth: 0,
        }], {
          cutout: "65%",
          onClick: (_, hits) => {
            if (hits.length) this.click("status", entries[hits[0].index][0]);
          },
        });
      // A single HTML legend keeps the counts and log filters keyboard accessible.
      const legend = entries.map(([key, label, color]) =>
        `<button type="button" data-action="status" data-value="${key}" aria-pressed="${this.f.status === key}">
          <i aria-hidden="true" style="background:${color}"></i>${label} (${num(t[key])})
        </button>`
      ).join("");
      return `<div class="outcomes-chart">${chart}
        <div class="outcome-filters" role="group" aria-label="Filter call logs by outcome">${legend}</div>
      </div>`;
    }

    fulfillmentStrip() {
      const sales = this.groups?.shipment_sales || {};
      const rows = [["In Transit", "In transit", "#2563eb"], ["RTO Sales", "RTO", "#f59e0b"], ["Cancelled", "Cancelled", "#ef4444"], ["Lost Sales", "Lost", "#64748b"]];
      return `<div class="fulfillment-strip">${rows.map(([label, key, color]) => `<div><i style="background:${color}"></i><span>${esc(label)}</span><b>${this.money(sales[key]?.amount || 0)} <small>(${num(sales[key]?.completed || 0)})</small></b></div>`).join("")}</div>`;
    }
    salesTargets() {
      const teams = this.groups.teams || [];
      const selected = this.salesTargetTeam || "";
      const agents = !!this.salesTargetAgents;
      const daily = this.targetMode === "Daily";
      const scope = selected || this.f.team || "All permitted teams";
      const subtitle = `${daily ? "Daily target to date" : "Full monthly target"} &middot; ${esc(scope)} &middot; ${esc(this.f.to_date.slice(0, 7))}`;
      const options = teams.map(({ team }) =>
        `<option value="${esc(team)}" ${selected === team ? "selected" : ""}>${esc(team)}</option>`
      ).join("");
      const modes = ["Teams", "Agents"].map((name, i) => {
        const active = agents === Boolean(i);
        return `<button type="button" class="${active ? "active" : ""}" data-action="sales-target-mode"
          data-value="${name}" aria-pressed="${active}">${name}</button>`;
      }).join("");
      const controls = `<div class="score-controls">
        <div class="segmented" role="group" aria-label="Target scope">${modes}</div>
        <div class="scorecard-filter"><label for="sales-target-team">Filter</label>
          <select id="sales-target-team"><option value="">All permitted teams</option>${options}</select>
        </div></div>`;
      const head = `<div class="panel-head"><div><h2>Targets &amp; achievement</h2>
        <p class="subtitle">${subtitle}</p></div>${controls}</div>`;
      if (agents && (this.groups.scorecard || []).length < this.stats.mapped)
        return head + note(this.salesTargetError || "Loading permitted agents?", !!this.salesTargetError);

      const teamName = r => r.team || "Unassigned";
      let rows = agents ? [...(this.groups.scorecard || [])] : teams;
      if (selected) rows = rows.filter(r => teamName(r) === selected);
      if (agents) {
        const name = r => this.names[r.user] || r.user || "";
        rows.sort((a, b) => name(a).localeCompare(name(b)));
      } else if (!selected) rows = [this.stats, ...rows];

      const size = 10;
      const pages = Math.max(1, Math.ceil(rows.length / size));
      const page = Math.min(this.salesTargetPage || 0, pages - 1);
      const start = page * size;
      const headers = ["Scope", daily ? "Daily target" : "Monthly target",
        daily ? "Actual to date" : "Actual", "Achieved", "Remaining", "Agents with targets"];
      if (this.stats.orders_configured > 0) headers.splice(1, 0, "Measure");
      const visible = rows.slice(start, start + size).map(r => {
        const scope = agents
          ? `${link(this.names[r.user] || r.user, "score", r.user)}<small>${esc(teamName(r))}</small>`
          : r === this.stats ? '<span class="permitted-total">Permitted agents</span>' : esc(teamName(r));
        return [scope, ...this.goalCells(r, !agents)];
      });
      const details = visible.length ? table(headers, visible) : '<div class="empty">No records match the selected filter.</div>';
      const footer = `<div class="tablefoot">${entrySummary(start, visible.length, rows.length)}
        <span class="target-scope">${agents ? "Agents" : "Teams"}</span>
        <nav class="row score-pager" aria-label="Targets and achievement pages">
          ${btn("Previous", "sales-target-page", page - 1, "", page === 0)}
          <span role="status">Page ${page + 1} of ${pages}</span>
          ${btn("Next", "sales-target-page", page + 1, "", page + 1 >= pages)}
        </nav></div>`;
      const warning = this.stats.segmented
        ? note("Targets cover all sales types. Clear sales filters to see achievement.") : "";
      return head + warning + `<div class="score-results">${details}${footer}</div>`;
    }

    updateSalesTargets(focus) {
      const panel = this.el("sales-targets");
      if (!panel) return;
      panel.innerHTML = this.salesTargets();
      panel.querySelector(focus)?.focus({ preventScroll: true });
    }

    async switchSalesTargets(agents) {
      this.salesTargetPage = 0;
      this.salesTargetAgents = agents;
      this.salesTargetError = "";
      const focus = '[data-action="sales-target-mode"].active';
      this.updateSalesTargets(focus);
      // Only old reports kept eight rows. New snapshots contain the full permitted roster.
      const groups = this.groups;
      if (!agents || (groups.scorecard || []).length >= this.stats.mapped || this.pendingTargets === groups) return;
      this.pendingTargets = groups;
      try {
        const filters = this.payload();
        delete filters.after;
        const result = await query("vobiz_analytics.api.sales_target_rows", { filters: JSON.stringify(filters) });
        if (groups !== this.groups) return;
        const byTeam = new Map(result.teams.map(row => [row.team, row]));
        const matches = groups.teams.every(row => {
          const current = byTeam.get(row.team);
          return current && ["mapped", "configured", "target", "target_sales", "order_target", "completed_orders"]
            .every(key => current[key] === row[key]);
        });
        if (!matches || result.scorecard.length !== this.stats.mapped) {
          this.salesTargetError = "Agent totals have changed since this snapshot. The next sync will include the full list.";
        } else {
          groups.scorecard = result.scorecard;
        }
      } catch {
        if (groups === this.groups)
          this.salesTargetError = "Agent details are unavailable. Select Agents to retry.";
      } finally {
        if (this.pendingTargets === groups) this.pendingTargets = null;
        if (groups === this.groups && this.salesTargetAgents) this.updateSalesTargets(focus);
      }
    }

    paymentPanels(other) {
      const t = this.stats;
      const count = num(t.encounters);
      const payments = Object.entries(this.groups.payment || {})
        .sort(([a], [b]) => Number(a === "Not Requested") - Number(b === "Not Requested"))
        .map(([status, value]) => {
          const tone = ["Allocated", "Payment Received"].includes(status) ? "green"
            : ["Rejected", "Expired", "Failed"].includes(status) ? "red" : "blue";
          const percent = t.encounters ? 100 * value / t.encounters : 0;
          return `<div class="payment-status ${tone}">
            <div><span>${esc(status)}</span><b>${num(value)} <span>(${percent.toFixed(2)}%)</span></b></div>
            <progress aria-label="${esc(status)}" max="100" value="${percent}"></progress>
          </div>`;
        }).join("");
      const position = panel("Payment position", `Provider allocation status across ${count} matching encounters`,
        `<div class="payment-list">${payments || note("No payments in this selection.")}</div>`,
        `<span class="payment-badge">${count} Total</span>`);
      const amount = (label, value, tone = "") =>
        `<div class="${tone}"><span>${label}</span><b>${esc(this.money(value))}</b></div>`;
      const issue = (label, value, status, tone = "") =>
        `<div class="payment-issue ${tone}"><span>${label}</span>${link(num(value), "status", status)}</div>`;
      const reconciliation = panel("Sales reconciliation", "Stored provider amounts are tracked separately from sales.",
        `<div class="payment-amounts">
          ${amount("Completed encounter sales", t.sales)}
          ${amount("Other encounter sales", other == null ? null : Math.round(other * 100) / 100)}
          ${amount("Provider Requested", t.requested, "blue")}
          ${amount("Provider Allocated", t.allocated, "green")}
          ${issue("Missing items", t.unpriced, "Unpriced")}
          ${issue("Status conflicts", t.conflicts, "Conflicts", "amber")}
        </div>`, `<span class="payment-badge amber">${num(t.conflicts)} Conflicts</span>`);
      return `<div class="payment-panels">${position}${reconciliation}</div>`;
    }

    goalCells(r, group = false) {
      const daily = this.f.target_period === "Daily";
      const amount = group
        ? daily
          ? r.daily_target
          : r.target
        : daily
        ? r.daily_target_to_date
        : r.monthly_target;
      const sales = group ? r.target_sales : r.sales;
      const orders = group
        ? daily
          ? r.daily_order_target
          : r.order_target
        : daily
        ? r.daily_order_target_to_date
        : r.order_target;
      const ordersEnabled = (this.stats.orders_configured || 0) > 0;
      const qty = r.completed_orders;
      const split = (a, b, html = false) =>
        `<div class="goal-values"><span>${html ? a : esc(a)}</span><span>${
          html ? b : esc(b)
        }</span></div>`;
      const comparison = this.view === "targets";
      const show = !this.stats.segmented || (comparison && this.f.motion === "All" &&
        !["sales_type", "department", "place", "channel", "kind", "origin", "followup", "record", "pipeline", "source"].some(k => this.f[k]));
      const progress = (actual, target) => {
        if (!show || target == null || !Number(target)) return "—";
        const value = (Number(actual || 0) * 100) / Number(target);
        if (comparison) return `<span class="target-percent">${value.toFixed(2)}%</span>`;
        const display = value.toFixed(2) + "%";
        return `<span class="sales-progress">${display}<progress max="100"
          value="${Math.max(0, Math.min(100, value))}" aria-label="Achieved" aria-valuetext="${display}"></progress></span>`;
      };
      const cells = ordersEnabled
        ? [
            split("Amount", "Orders"),
            split(this.val("monthly_target", amount), this.val("order_target", orders)),
            split(this.money(sales), num(qty)),
            split(progress(sales, amount), progress(qty, orders), true),
            split(
              show && amount != null ? this.money(Math.max(0, amount - sales)) : "—",
              show && orders != null ? num(Math.max(0, orders - qty)) : "—"
            ),
          ]
        : [
            this.val("monthly_target", amount),
            this.money(sales),
            progress(sales, amount),
            show && amount != null ? this.money(Math.max(0, amount - sales)) : "—",
          ];
      if (group || this.view === "sales") {
        const coverage = group ? num(r.configured) + " / " + num(r.mapped) : (amount == null ? "0 / 1" : "1 / 1");
        const orderCoverage = group ? num(r.orders_configured) + " / " + num(r.mapped) : (orders == null ? "0 / 1" : "1 / 1");
        cells.push(ordersEnabled ? split(coverage, orderCoverage) : coverage);
      }
      return cells;
    }
    setTargetTeams(teams) {
      const permitted = (this.groups.teams || []).map(row => row.team);
      const selected = permitted.filter(team => teams.includes(team));
      this.targetTeams = selected.length === permitted.length ? [] : selected;
      this.targetSummaryOffset = 0;
      this.el("modal").close();
      this.renderReport(this.reportData);
      this.el("scorecard-team")?.focus({ preventScroll: true });
    }
    comparedTeams() {
      const teams = this.groups.teams || [];
      if (!this.targetTeams.length) return { teams, totals: this.stats };
      const selected = teams.filter(row => this.targetTeams.includes(row.team));
      return { teams: selected, totals: this.targetTotals(selected) };
    }
    targetTotals(teams) {
      // Sum the underlying amounts before computing rates. Keep missing targets distinct from explicit zeroes.
      const totals = {};
      for (const key of ["mapped", "configured", "target_sales", "completed_orders", "orders_configured"])
        totals[key] = teams.reduce((sum, row) => sum + Number(row[key] || 0), 0);
      for (const key of ["target", "daily_target", "order_target", "daily_order_target"])
        totals[key] = teams.some(row => row[key] != null)
          ? teams.reduce((sum, row) => sum + Number(row[key]), 0) : null;
      return totals;
    }
    targetComparison(teams, totals) {
      const daily = this.targetMode === "Daily";
      const title = daily ? "Daily target to date" : "Monthly target";
      const headers = ["Scope", title, daily ? "Actual to date" : "Actual", "Achieved", "Remaining", "Agents with targets"];
      if (this.stats.orders_configured > 0) headers.splice(1, 0, "Measure");
      const filtered = this.targetTeams.length > 0;
      const scope = filtered ? this.scoreLabel(this.targetTeams) : this.el("scope").textContent;
      const subtitle = [title, scope, this.f.motion, this.f.month].map(esc).join(" &middot; ");
      const controls = this.groups.teams?.length > 1
        ? this.teamPicker("Compare teams", this.groups.teams, this.targetTeams) : "";
      const message = this.stats.segmented
        ? "Targets cover all sales types. Select All and clear sales filters to see achievement."
        : "Team totals and achievement include only agents with a target for that measure. A zero target has no percentage.";
      const rows = [totals, ...teams];
      const size = 10;
      const pages = Math.ceil(rows.length / size);
      const start = Math.min(this.targetSummaryOffset, (pages - 1) * size);
      const visible = rows.slice(start, start + size).map(r => [
        r === totals ? `<span class="permitted-total">${filtered ? "Selected teams" : "Permitted agents"}</span>` : esc(r.team),
        ...this.goalCells(r, true)
      ]);
      return `<div class="panel-head"><div><h2>Targets &amp; achievement</h2><p class="subtitle">${subtitle}</p></div>
          <div class="score-controls">${controls}</div></div>
        ${note(message)}
        <div class="score-results">${table(headers, visible)}
          <div class="tablefoot">${entrySummary(start, visible.length, rows.length)}
            <span class="target-scope">Teams</span>
            <nav class="row score-pager" aria-label="Team comparison pages">
              ${btn("Previous", "target-page", start - size, "", !start)}
              <span role="status">Page ${start / size + 1} of ${pages}</span>
              ${btn("Next", "target-page", start + size, "", start + size >= rows.length)}
            </nav>
          </div>
        </div>`;
    }
    goals() {
      const g = this.groups, v = this.view;
      if (this.stats.mapped == null) return "";
      if (this.o.demo)
        return panel(
          "Monthly sales, orders and appointments",
          this.f.month + "  ·  " + num(this.stats.mapped) + " mapped agents",
          table(
            ["Team", "Agents", "Sales", "Completed orders and appointments"],
            (g.teams || []).map((r) => [
              esc(r.team),
              num(r.mapped),
              esc(this.money(r.sales)),
              num(r.completed_orders),
            ])
          )
        );
      if (v === "sales")
        return `<section id="sales-targets" class="panel full">${this.salesTargets()}</section>`;
      const { teams, totals: t } = this.comparedTeams();
      const daily = this.targetMode === "Daily";
      const amountTarget = daily ? t.daily_target : t.target;
      const achievedPercent = pct(t.target_sales, amountTarget);
      const remaining =
        amountTarget == null
          ? "—"
          : this.money(Math.max(0, amountTarget - (t.target_sales || 0)));
      const currentMonth = this.o.today.slice(0, 7);
      const remainingDays = this.daysLeftInMonth(this.f.month);
      const month = new Date(this.f.month + "-01T00:00:00Z").toLocaleDateString("en-US", {
        timeZone: "UTC", month: "short", year: "numeric",
      });
      const daysText = this.f.month === currentMonth
        ? `${num(remainingDays)} ${remainingDays === 1 ? "day" : "days"} left in ${daily ? this.f.month : month}`
        : this.f.month < currentMonth ? "Month complete" : `${num(remainingDays)} days in selected month`;
      const targetCards = `<div class="kpis summary-cards targets-cards" data-count="4" style="--count:4">
        ${summaryCard(null, daily ? "Daily Target to Date" : "Monthly Target",
          amountTarget == null ? "Not set" : this.money(amountTarget), "target", "blue",
          t.configured < t.mapped ? `${num(t.configured)} / ${num(t.mapped)} agents with targets` :
          daily ? `Across ${num(t.mapped)} ${this.targetTeams.length ? "selected" : "permitted"} ${t.mapped === 1 ? "agent" : "agents"}` : `Full monthly goal &middot; ${esc(month)}`)}
        ${summaryCard(null, "Actual Achieved", this.money(t.target_sales), "trending-up", "green",
          amountTarget == null ? "No target for this month" : !amountTarget ? "Zero target" :
          `&nearr; ${achievedPercent} of ${daily ? "daily pace" : "monthly goal"}`)}
        ${summaryCard(null, "Remaining Target", remaining, "clock", "amber", esc(daysText))}
        ${summaryCard(null, "Agents With Targets", `${num(t.configured || 0)} / ${num(t.mapped)}`, "users", "purple",
          `${pct(t.configured || 0, t.mapped)} target assignment`)}
      </div>`;
      const targetChart = panel(
            `Team Target vs Actual Achieved (${daily ? "Daily Pace" : "Monthly Goal"}  ·  ₹ Lakhs)`,
            this.targetTeams.length ? "Compare target and achieved sales across selected teams" : "Compare target and achieved sales across permitted teams",
            this.teamTargets("targetVsActualChart", 288, teams)
          );
      return targetCards + targetChart +
        `<section class="panel full" id="agent-targets">${this.targetComparison(teams, t)}</section>`;
    }
    encounterCount(n, kind = "", status = "", agent = "") {
      if (!n || (agent && !Object.hasOwn(this.names, agent)))
        return num(n || 0);
      return link(
        num(n),
        "encounter-count",
        JSON.stringify({ kind, status, agent: agent || this.f.agent || "" })
      );
    }
    encounterMatrix() {
      const { by_type: byType, status } = this.groups;
      const columns = [...new Set([...states, ...Object.keys(status)])];
      const rows = [...kinds, ""].map((kind) => {
        const counts = kind ? byType[kind] : status;
        const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
        return [
          kind ? encounterTypes[kind] : "Total",
          ...columns.map((state) =>
            this.encounterCount(counts[state], kind, state)
          ),
          this.encounterCount(total, kind),
        ];
      });
      return panel(
        "Encounter type and status",
        "Select a count to see the matching records.",
        '<div class="encounter-matrix">' +
          table(["Type", ...columns, "Total"], rows) +
          "</div>" +
          '<div class="funnel-foot">Follow-ups are included in encounters only.</div>',
        link("By agent", "view", "encounters")
      );
    }
    callCards() {
      const t = this.stats;
      const attempt = (title, count, connected, view) => [
        title,
        num(count),
        count
          ? num(connected) + " connected  ·  " + pct(connected, count)
          : "No calls in this period",
        view,
      ];
      return cards([
        attempt("Total call attempts", t.calls, t.connected, "activity"),
        attempt(
          "CRM lead call attempts",
          t.lead_calls,
          t.lead_connected,
          "lead-calls"
        ),
        attempt(
          "Patient call attempts",
          t.patient_calls,
          t.patient_connected,
          "patient-calls"
        ),
      ]);
    }
    conversionCard() {
      const repeat = this.view === "patients" || this.f.motion === "Repeat",
        t = this.stats;
      const converted = repeat ? t.reordered : t.converted,
        total = repeat ? t.patients : t.mature;
      let note;
      if (total == null || (repeat && converted == null))
        note = "Conversion data unavailable";
      else if (!total)
        note = repeat
          ? "No assigned patients"
          : t.leads
          ? "No leads with 30 days of history"
          : "No leads in this period";
      else if (converted == null) note = "No qualifying direct links";
      else
        note =
          num(converted) +
          " of " +
          num(total) +
          (repeat
            ? " assigned reordered"
            : " eligible leads converted in 30 days");
      return [
        "Conversion rate",
        pct(converted, total),
        note,
        total == null || this.view !== "overview"
          ? null
          : repeat
          ? "patients"
          : "leads",
      ];
    }
    followupStatusRows(offset = 0) {
      const statuses = Object.entries(this.groups.followups || {}).sort(
        ([a, n], [b, m]) => m - n || a.localeCompare(b)
      );
      const total = this.stats.patients;
      const showSales = this.stats.reordered != null;
      const orders = this.groups.followup_reorders || {};
      const headings = ["Follow-up status", "Patients", "Share of patients"];
      if (showSales) headings.push("Reordered", "Conversion rate");
      return this.summaryTable({
        items: statuses,
        offset,
        headings,
        action: "followup-page",
        label: "Follow-up status pages",
        empty: "No patients match these filters.",
        row: ([label, patients]) => {
          const reordered = Object.hasOwn(orders, label) ? orders[label] : 0;
          const row = [
            esc(label),
            num(patients),
            `<div class="followup-share"><meter aria-hidden="true" min="0" max="${total}" value="${patients}"></meter><span>${pct(
              patients,
              total
            )}</span></div>`,
          ];
          if (showSales)
            row.push(
              num(reordered),
              `<strong>${pct(reordered, patients)}</strong>`
            );
          return row;
        },
      });
    }
    resetActivityAgents() {
      this.activityAgentOffset = 0;
      this.activityAgentId = "";
    }
    activityAgentControls() {
      const selected = this.activityAgentId;
      const label = selected ? this.names[selected] || selected : "All permitted agents";
      return `<div class="activity-agent-controls">
        <button type="button" id="activity-agent-select" aria-expanded="false"
          aria-controls="activity-agent-menu" aria-label="Select agent: ${esc(label)}">
          <span>${esc(label)}</span>
        </button>
        <div id="activity-agent-menu" hidden>
          <input type="search" id="activity-agent-search" placeholder="Search agent" autocomplete="off"
            role="combobox" aria-autocomplete="list" aria-expanded="true" aria-label="Search by agent name or ID"
            aria-controls="activity-agent-options">
          <div id="activity-agent-options" role="listbox" aria-label="Permitted agents"></div>
          <div role="status" hidden>No matching agents</div>
        </div>
      </div>`;
    }
    bindActivityAgentPicker() {
      const trigger = this.el("activity-agent-select");
      const menu = this.el("activity-agent-menu");
      const search = this.el("activity-agent-search");
      const list = this.el("activity-agent-options");
      // Use only the report's permission-scoped rows, including agents on later pages.
      const agents = this.groups.call_agents.filter(r => r.user).map(({ user }) =>
        ({ user, name: this.names[user] || user })
      ).sort((a, b) => a.name.localeCompare(b.name));
      const names = new Set(), duplicates = new Set();
      for (const { name } of agents) {
        if (names.has(name)) duplicates.add(name);
        names.add(name);
      }
      const all = { user: "", name: "All permitted agents" };
      let active;
      const highlight = option => {
        active?.classList.remove("active");
        active = option;
        if (!active) return search.removeAttribute("aria-activedescendant");
        active.classList.add("active");
        search.setAttribute("aria-activedescendant", active.id);
        active.scrollIntoView({ block: "nearest" });
      };
      const update = () => {
        const term = search.value.trim().toLowerCase();
        const matches = term ? agents.filter(({ name, user }) =>
          name.toLowerCase().includes(term) || user.toLowerCase().includes(term)
        ) : [all, ...agents];
        list.innerHTML = matches.map(({ user, name }, i) => {
          const label = duplicates.has(name) ? name + " (" + user + ")" : name;
          return `<div role="option" id="activity-agent-option-${i}" data-user="${esc(user)}"
            aria-selected="${user === this.activityAgentId}">${esc(label)}</div>`;
        }).join("");
        menu.querySelector('[role="status"]').hidden = !!matches.length;
        list.scrollTop = 0;
        highlight(list.querySelector('[aria-selected="true"]') || list.firstElementChild);
      };
      const toggle = open => {
        menu.hidden = !open;
        trigger.setAttribute("aria-expanded", String(open));
        if (!open) return;
        const rect = trigger.getBoundingClientRect();
        menu.classList.toggle("above", innerHeight - rect.bottom < 300 && rect.top > innerHeight - rect.bottom);
        search.value = "";
        update();
        search.focus({ preventScroll: true });
      };
      const select = option => {
        if (!option) return;
        this.activityAgentId = option.dataset.user;
        this.activityAgentOffset = 0;
        trigger.querySelector("span").textContent = option.textContent;
        trigger.setAttribute("aria-label", "Select agent: " + option.textContent);
        toggle(false);
        trigger.focus({ preventScroll: true });
        this.el("activity-agents").innerHTML = this.activityAgentRows();
      };
      trigger.onclick = () => toggle(menu.hidden);
      trigger.onkeydown = e => {
        if (e.key === "ArrowDown") { e.preventDefault(); toggle(true); }
      };
      trigger.parentElement.addEventListener("focusout", e => {
        if (!trigger.parentElement.contains(e.relatedTarget)) toggle(false);
      });
      search.oninput = update;
      list.onmousedown = e => e.preventDefault();
      list.onclick = e => select(e.target.closest('[role="option"]'));
      search.onkeydown = e => {
        if (e.isComposing || !["ArrowUp", "ArrowDown", "Enter", "Escape"].includes(e.key)) return;
        e.preventDefault();
        e.stopPropagation();
        if (e.key === "Escape") {
          toggle(false);
          trigger.focus({ preventScroll: true });
        } else if (e.key === "Enter") select(active);
        else if (active) highlight((e.key === "ArrowDown" ? active.nextElementSibling : active.previousElementSibling) || active);
      };
    }
    activityAgentRows(offset = 0) {
      const profiles = this.o.views.includes("agents");
      return this.summaryTable({
        items: this.activityAgentId
          ? this.groups.call_agents.filter(r => r.user === this.activityAgentId)
          : this.groups.call_agents,
        offset,
        headings: [
          "Agent",
          "Team",
          "Attempts",
          "Connected",
          "Contact rate",
          "CRM calls",
          "Patient calls",
          "Talk time",
          "Last call",
        ],
        action: "activity-agent-page",
        label: "Agent activity pages",
        empty: "No agent activity matches these filters.",
        row: (r) => {
          const c = r.counts || {},
            attempts = Number(c.attempts || 0),
            connected = Number(c.connected || 0),
            talk = Number(c.talk || 0);
          return [
            this.person(r.user, profiles ? "activity-agent" : null, r.user),
            esc(r.team || "—"),
            num(attempts),
            num(connected),
            attempts ? (100 * connected / attempts).toFixed(2) + "%" : "\u2014",
            num(attempts ? c.lead_calls : 0),
            num(attempts ? c.patient_calls : 0),
            talk ? num(talk / 3600) + " h" : "—",
            c.last_call
              ? esc(formatSiteTimestamp(c.last_call, this.o?.timezone))
              : "—",
          ];
        },
      });
    }
    summaryTable({ items, offset, headings, action, label, empty, row }) {
      const count = items.length,
        size = 10;
      const start = Math.max(
        0,
        Math.min(offset, Math.floor((count - 1) / size) * size)
      );
      const rows = items.slice(start, start + size).map(row);
      const pager =
        count > size
          ? `<nav class="row" aria-label="${esc(label)}">
        ${btn("Previous", action, start - size, "", !start)}
        <span>Page ${num(1 + start / size)} of ${num(
              Math.ceil(count / size)
            )}</span>
        ${btn("Next", action, start + size, "", start + size >= count)}
      </nav>`
          : "";
      const body = rows.length
        ? table(headings, rows)
        : `<div class="empty">${esc(empty)}</div>`;
      return `${body}<div class="tablefoot">${entrySummary(
        start,
        rows.length,
        count
      )}${pager}</div>`;
    }
    shipmentCards() {
      const groups = this.groups;
      if (groups.shipment_sales_unavailable)
        return note(
          "Shipment sales are unavailable with your current tracking permissions."
        );
      if (groups.shipment_sales_limited)
        return note(
          "Choose a shorter period or one team to see shipment sales within the tracking report limit.",
          true
        );
      if (!groups.shipment_sales) return "";
      return cards(
        shipmentStates.map((state, index) => {
          const bucket = groups.shipment_sales[state];
          const label =
            state === "In transit" ? "Sales in transit" : state + " sales";
          const meta =
            num(bucket.completed) +
            " completed encounters" +
            (state === "RTO"
              ? "  ·  Return to origin"
              : state === "In transit" && groups.ndr_sales
              ? "  ·  Includes " +
                num(groups.ndr_sales.completed) +
                " NDR shipments (" +
                this.money(groups.ndr_sales.amount) +
                ")"
              : "");
          return [
            label,
            this.money(bucket.amount),
            meta,
            bucket.completed ? "shipment-sales-" + index : null,
            ["RTO", "Lost", "Cancelled"].includes(state),
          ];
        })
      );
    }
    shipmentExecutive(s, t) {
      const sales = this.groups?.shipment_sales || {};
      const compact = value => {
        if (value == null) return num(null);
        if (value < 100000 || (this.currency && this.currency !== "INR")) return this.money(value);
        const crore = value >= 10000000;
        const scaled = value / (crore ? 10000000 : 100000);
        return "₹" + scaled.toFixed(2) + (crore ? " Cr" : "L");
      };
      const card = (label, icon, tone, value, amount, detail) =>
        `<div class="kpi card ${tone}">
          <div class="kpi-head"><span class="label">${esc(label)}</span>
            <span class="kpi-icon">${summaryIcon(icon)}</span>
          </div>
          <div class="shipment-executive-main">
            <span class="value">${esc(value)}</span>
            <span class="shipment-amount">${esc(compact(amount))}</span>
          </div>
          <div class="meta">${esc(detail)}</div>
        </div>`;
      const eligible = Number(t.dispatched || 0);
      const delivered = Number(t.delivered || 0);
      const deliveryRate = eligible ? ((delivered * 100) / eligible).toFixed(2) + "%" : "—";
      const lost = Number(s.Lost || 0);
      const cancelled = Number(s.Cancelled || 0);
      const unknown = Number(s.Unknown || 0);
      const exceptionAmount = ["Lost", "Cancelled", "Unknown"]
        .reduce((sum, key) => sum + Number(sales[key]?.amount || 0), 0);
      const ndrAmount = this.groups?.ndr_sales?.amount;
      return `<div class="kpis summary-cards shipment-executive" data-count="4" style="--count:4">
        ${card("Patient Delivery", "package-check", "green", deliveryRate, sales.Delivered?.amount,
          `${num(delivered)} / ${num(eligible)} eligible dispatched`)}
        ${card("In Transit", "truck", "blue", num(t.InTransit ?? t.transit ?? s["In transit"]),
          sales["In transit"]?.amount, `Includes ${num(t.ndr)} NDR attempts${ndrAmount == null ? "" : ` (${compact(ndrAmount)})`}`)}
        ${card("RTO (Returned)", "rotate-ccw", "rose", num(s.RTO), sales.RTO?.amount,
          "Return to origin · completed encounters")}
        ${card("Lost & Exceptions", "alert-triangle", "amber", num(lost + cancelled + unknown),
          sales.Lost || sales.Cancelled || sales.Unknown ? exceptionAmount : null,
          `${num(lost)} Lost · ${num(cancelled)} Cancelled · ${num(unknown)} Unknown`)}
      </div>`;
    }
    shipmentSecondary(s) {
      const sales = this.groups?.shipment_sales || {};
      const currency = new Intl.NumberFormat("en-IN", {
        style: "currency", currency: this.currency || "INR", minimumFractionDigits: 0, maximumFractionDigits: 2,
      });
      const amount = key => sales[key]?.amount == null ? num(null) : currency.format(sales[key].amount);
      const orders = count => `${num(count)} ${Number(count) === 1 ? "order" : "orders"}`;
      const item = (tone, label, value, detail) =>
        `<div class="${tone}"><div><span>${esc(label)}</span>
          <strong>${esc(value)} <small>(${esc(detail)})</small></strong>
        </div></div>`;
      return `<div class="shipment-secondary">
        ${item("cancelled", "Cancelled", num(s.Cancelled), "excluded from rate")}
        ${item("unknown", "Unknown", num(s.Unknown), "in denominator")}
        ${item("lost-sales", "Lost Sales", amount("Lost"), orders(s.Lost))}
        ${item("cancelled-sales", "Cancelled Sales", amount("Cancelled"), orders(s.Cancelled))}
      </div>`;
    }
    shipmentExceptions(s, t) {
      const queue = (key, label, value) =>
        `<div class="${key}"><span>${esc(label)}</span><strong>${num(value)}</strong></div>`;
      return panel("Exception queues", "Local tracking records requiring attention",
        `<div class="exception-grid">
          ${queue("ndr", "NDR attempts in transit", t.ndr)}
          ${queue("excluded", "Missing dispatch / OPD", t.excluded)}
          ${queue("cancelled", "Cancelled shipments", s.Cancelled)}
          ${queue("unknown", "Unknown", s.Unknown)}
          ${queue("rto", "RTO", s.RTO)}
          ${queue("lost", "Lost", s.Lost)}
        </div>`, '<span class="rto-note">RTO means returned to origin</span>');
    }
    daysLeftInMonth(month) {
      const last = endMonth(month);
      const current = this.o.today.slice(0, 7);
      if (month < current) return 0;
      if (month > current) return Number(last.slice(-2));
      return (Date.parse(last) - Date.parse(this.o.today)) / 86400000;
    }

    activityCards() {
      const t = this.stats;
      const monthly = this.activityMode === "Monthly";
      const hours = t.talk == null ? num(null) : num(t.talk / 3600) + " h";
      const average = t.talk == null || t.connected == null ? num(null)
        : num(t.connected ? Math.round(t.talk / t.connected) : 0) + " s average";
      return `<div class="kpis summary-cards activity-cards" data-count="4" style="--count:4">
        ${summaryCard(null, "Call attempts", num(t.calls), "phone-outgoing", "blue",
          monthly ? "Total across selected months" : "Distinct Vobiz Call Logs")}
        ${summaryCard(null, "Connected", num(t.connected), "phone-call", "green",
          `${pct(t.connected, t.calls)} connected &middot; ${num(t.no_answer)} unanswered`)}
        ${summaryCard(null, "Distinct contacts", num(t.contacts), "users", "purple",
          monthly ? "Unique across selected months" : "Unique linked records")}
        ${summaryCard(null, "Talk time", hours, "clock", "amber", average)}
      </div>`;
    }

    salesCards() {
      const t = this.stats;
      const daily = this.targetMode === "Daily";
      const target = daily ? t.daily_target : t.target;
      const delivered = this.groups.shipment_sales?.Delivered;
      const currency = new Intl.NumberFormat("en-IN", {
        style: "currency", currency: this.currency || "INR", maximumFractionDigits: 0,
      });
      const amount = value => value == null ? num(null) : currency.format(value);
      const compact = value => {
        if (value == null || value < 100000 || (this.currency && this.currency !== "INR"))
          return amount(value);
        return value >= 10000000 ? "₹" + num(value / 10000000) + " Cr" : this.lakhs(value / 100000);
      };
      const days = this.daysLeftInMonth(this.f.to_date.slice(0, 7));
      const context = daily || t.configured < t.mapped
        ? `${num(t.configured)} / ${num(t.mapped)} agents with targets`
        : `${num(days)} ${days === 1 ? "day" : "days"} remaining`;
      const validPeriod = this.f.from_date.endsWith("-01") &&
        this.f.from_date.slice(0, 7) === this.f.to_date.slice(0, 7);
      const comparable = !t.segmented && target != null && t.target_sales != null;
      const achieved = comparable && target > 0
        ? `&#8599; ${pct(t.target_sales, target)} achieved &middot; ${context}`
        : !validPeriod ? "Choose one month starting on day 1"
        : t.mapped == null ? "Target access unavailable"
        : !t.mapped ? "No permitted agents" : context;
      const remaining = comparable ? Math.max(0, target - t.target_sales) : null;
      return `<div class="kpis summary-cards sales-cards" data-count="4" style="--count:4">
        ${summaryCard("completed-sales", "Encounter Sales", amount(t.sales), "indian-rupee", "green",
          `${num(t.sales_completed ?? t.completed)} completed &middot; <strong>${esc(compact(t.draft_value))} Drafts</strong>`)}
        ${summaryCard("targets", daily ? "Daily Target to Date" : "Monthly Target",
          target == null ? (t.mapped ? "Not set" : "?") : amount(target), "target", "blue", achieved)}
        ${summaryCard("shipping", "Delivered Sales", amount(delivered?.amount), "package-check", "teal",
          delivered ? `${num(delivered.completed)} completed encounters` : "Delivery data unavailable")}
        ${summaryCard("sales", "Provider Paid", amount(t.paid), "credit-card", "purple",
          `Remaining target: <strong>${esc(compact(remaining))}</strong>`)}
      </div>`;
    }

    overviewCards() {
      const t = this.stats;
      const sales = t.sales == null ? num(null) : new Intl.NumberFormat("en-IN", {
        style: "currency", currency: this.currency || "INR", minimumFractionDigits: 0, maximumFractionDigits: 2,
      }).format(t.sales);
      const draft = t.draft_value == null ? num(null) : this.lakhs(t.draft_value / 100000);
      const drafts = t.sales_drafts ?? t.draft;
      const cohort = this.f.motion === "Repeat"
        ? summaryCard("patients", "Patients", num(t.patients), "users", "purple", "Current patient roster")
        : this.f.motion === "Fresh"
        ? summaryCard("leads", "CRM Leads", num(t.leads), "users", "purple", "Created in this period")
        : summaryCard("leads", "CRM Leads & Patients", num(t.leads), "users", "purple",
            `<strong>${num(t.patients)}</strong><span>current patient roster</span>`);
      return `<div class="kpis summary-cards overview-cards" data-count="4" style="--count:4">
        ${summaryCard("sales", "Encounter Sales", sales, "indian-rupee", "green",
          `${summaryIcon("arrow-up-right")}<span>${esc(draft)} in Draft value (${num(drafts)} ${drafts === 1 ? "order" : "orders"})</span>`)}
        ${summaryCard("encounters", "Total Encounters", num(t.encounters), "file-text", "blue",
          `<strong>${num(t.completed)} completed</strong><span>&middot; ${num(t.draft)} drafts</span>`)}
        ${cohort}
        ${summaryCard("activity", "Total Call Attempts", num(t.calls), "phone-outgoing", "amber",
          `<strong>${num(t.connected)} connected</strong><span>&middot; ${pct(t.connected, t.calls)} rate</span>`)}
      </div>`;
    }

    encounterCards() {
      const { kind, status } = this.f;
      const icons = { Order: "package", Appointment: "calendar", Followup: "follow-up" };
      const card = (icon, label, count, detail) =>
        `<div class="kpi card" data-icon="${icon}">
          <div class="kpi-head">
            <span class="label">${esc(label)}</span>
            <span class="kpi-icon">${summaryIcon(icon)}</span>
          </div>
          <div class="value">${num(count)}</div>
          <div class="meta">${esc(detail)}</div>
        </div>`;
      const selection = [encounterTypes[kind], status || "All statuses"].filter(Boolean).join(" · ");
      const breakdown = kinds.map(type => {
        const counts = this.groups.by_type?.[type] || {};
        const total = Object.values(counts).reduce((sum, n) => sum + Number(n || 0), 0);
        const detail = status || `${num(counts.Completed || 0)} completed · ${num(counts.Draft || 0)} drafts`;
        return card(icons[type], labels[type], total, detail);
      });
      return `<div class="kpis summary-cards encounter-cards" data-count="4" style="--count:4">
        ${card("file-text", "Total Encounters", this.stats.encounters, selection)}
        ${breakdown.join("")}
      </div>`;
    }

    missingLeadPipeline() {
      return this.view === "leads" && !this.o.demo && this.o.current_role === "Agent" &&
        this.o.pipelines?.length === 0 && this.stats.leads === 0;
    }

    summary() {
      const v = this.view,
        g = this.groups,
        t = this.stats,
        f = this.f,
        has = (k) => this.o.views.includes(k),
        m = (n) => this.money(n);
      const line = (label, val) =>
        `<div class="amount-line"><span>${esc(
          label
        )}</span><b>${val}</b></div>`;
      const pair = (one, two, variant = "") =>
        `<div class="grid equal${variant ? " " + variant : ""}">${one}${two}</div>`;
      let extra = "",
        items = [],
        before = "";
      const emptyRole =
        this.o.restricted &&
        !this.o.mappings.length &&
        !this.o.historical?.length;
      if (emptyRole) {
        before += note(
          this.o.selected_role === "Team Manager"
            ? "No permitted teams are assigned to a Team Manager."
            : "No assigned people are available for this role.",
          true
        );
      } else if (
        v === "overview" &&
        this.o.current_role === "Agent" &&
        this.o.access?.["Patient Encounter"] &&
        !this.o.company
      ) {
        before += note(
          "You can see only your own activity. Encounters and sales appear once you have a readable encounter for a permitted company."
        );
      } else if (
        ["overview", "sales"].includes(v) &&
        t.sales === 0 &&
        t.encounters != null
      ) {
        const reason = !t.encounters
          ? "No encounters match these filters."
          : !t.sales_completed
          ? "No completed, submitted orders or appointments match these filters."
          : t.unpriced === t.sales_completed
          ? "Every completed order in this selection is missing priced order items."
          : "The completed orders and appointments have no sales value.";
        const source = this.o.demo ? "Eternity" : "Analytics";
        before += note(source + "  ·  " + reason, true);
      }
      if (g.comparison) {
        const q = g.comparison,
          k = { leads: "leads", activity: "calls" }[v] || "encounters";
        before += note(
          `${q.start} to ${q.end}  ·  ${num(q.count)} ${k}  ·  Current period ${num(
            t[k]
          )} (${t[k] > q.count ? "+" : ""}${num(t[k] - q.count)})`
        );
      }
      if (
        !emptyRole &&
        ["sales", "overview"].includes(v) &&
        !this.o.restricted &&
        (f.motion !== "All" || f.sales_type) &&
        t.encounters === 0 &&
        !this.o.sales_types.includes(f.motion) &&
        !f.sales_type
      )
        before += note(
          `No encounters with sales type ${f.motion} in this selection. Choose All to include other and blank sales types.`,
          true
        );
      if (v === "overview") {
        extra = this.overviewCards() + this.overviewCharts() + this.scorecard();
        if (!items.length && !extra)
          before += note(
            "No transactional reports are available to your account."
          );
      }
      if (v === "encounters")
        extra = this.encounterCards() + this.encounterCharts() + this.scorecard();
      if (v === "sales") {
        const other = g.shipment_sales
          ? Number(t.sales) -
            shipmentStates.reduce(
              (sum, state) => sum + Number(g.shipment_sales[state].amount),
              0
            )
          : null;
        extra =
          this.salesCards() +
          this.fulfillmentStrip() +
          this.salesVisuals() +
          this.goals() +
          this.paymentPanels(other);
      }
      if (v === "shipping") {
        const s = {
          Delivered: 0,
          "In transit": 0,
          RTO: 0,
          Lost: 0,
          Cancelled: 0,
          Unknown: 0,
          ...g.shipping,
        };
        items = [];
        extra =
          this.shipmentExecutive(s, t) +
          this.shipmentSecondary(s) +
          this.shipmentVisuals(s) +
          this.shipmentExceptions(s, t);
      }
      if (["leads", "patients"].includes(v)) {
        const fresh = v === "leads",
          total = fresh ? t.leads : t.patients;
        let selector = "";
        if (f.motion === "All" && has("leads") && has("patients")) {
          selector =
            '<div class="segmented" role="group" aria-label="Conversion records">' +
            [
              ["leads", "CRM leads"],
              ["patients", "Patients"],
            ]
              .map(
                ([key, label]) =>
                  `<button type="button" class="${
                    v === key ? "active" : ""
                  }" aria-pressed="${
                    v === key
                  }" data-action="view" data-value="${key}">${label}</button>`
              )
              .join("") +
            "</div>";
        }
        const callsOnly = this.missingLeadPipeline();
        const data = {
          ...(callsOnly ? {} : { [fresh ? "Assigned" : "Patients"]: total }),
          Attempted: t.attempted,
          Connected: t.contacted,
        };
        if (fresh && !callsOnly && t.converted != null) data.Converted = t.converted;
        if (!fresh && t.reordered != null) data.Reordered = t.reordered;
        const explanation = callsOnly
          ? "No CRM pipeline is assigned to your account. You can see call totals, but lead conversion requires pipeline access."
          : total === 0
          ? fresh
            ? "No CRM leads created in this period match your filters and permissions. Call totals cover visible CRM calls in the period."
            : "No assigned patients match your filters and permissions. Call totals cover visible patient calls in the period."
          : fresh
          ? t.direct_links
            ? "Conversion uses directly linked, priced completions in the first 30 days."
            : "No qualifying direct encounter links. Conversion is unavailable for this selection."
          : t.reordered != null
          ? "Each assigned patient counts once if they had a completed Repeat order or appointment with a positive sales value in this period."
          : "Patient conversion requires access to linked Repeat sales.";
        const unavailable = total === 0 || (fresh ? !t.direct_links : t.reordered == null);
        before += `<div class="conversion-header">
          ${selector}
          <div class="notice ${unavailable ? "warning" : "info"}">
            ${summaryIcon("info")}<span>${esc(explanation)}</span>
          </div>
        </div>`;
        before += cards([
          [
            fresh ? "Eligible leads" : "Patients",
            num(callsOnly ? null : total),
            callsOnly ? "Pipeline access required" : fresh
              ? "Creation-date cohort"
              : this.o.demo
              ? "Patient roster at data cutoff"
              : "Current patient roster",
          ],
          fresh
            ? [
                f.motion === "All" ? "Lead conversion" : "Fresh conversion",
                pct(t.converted, t.mature),
                callsOnly ? "Mature lead count unavailable" : t.mature != null
                  ? num(t.mature) + " mature leads"
                  : "Direct links required",
              ]
            : this.conversionCard(),
          [
            "Contact rate",
            t.contacted == null || !t.attempted
              ? "—"
              : pct(t.contacted, t.attempted),
            t.contacted != null && t.attempted > 0
              ? num(t.contacted) + " of " + num(t.attempted) + " calls connected"
              : "Connected / visible call attempts",
          ],
          [
            fresh ? "Untouched leads" : "Unattempted",
            callsOnly || t.attempted == null
              ? "—"
              : num(Math.max(0, total - (t.touched ?? t.attempted))),
            callsOnly ? "Pipeline access required" : "No visible call attempt",
          ],
        ], { variant: "summary-cards conversion-cards", icons: false });
        extra = pair(
          panel(
            callsOnly ? "CRM call activity" : fresh ? "Lead intake to encounter" : "Patient follow-up",
            callsOnly ? "Each call counts separately, including repeat attempts." : fresh
              ? "Lead creation date  ·  Direct links"
              : "Calls and reorders in the selected period",
            this.plot(fresh ? "conversionFunnelChart" : "patientFunnelChart", callsOnly ? "CRM calls" : "Conversion", 224, "bar", Object.keys(data).map(pretty), [{
              label: callsOnly ? "Calls" : fresh ? "Leads" : "Patients", data: Object.values(data),
              backgroundColor: callsOnly ? ["#3b82f6", "#10b981"] : ["#2563eb", "#3b82f6", "#10b981", "#059669"],
              borderRadius: 8,
            }], { indexAxis: "y", scales: this.axes(true) })
          ),
          panel(
            "Coaching opportunities",
            "Visible calls in the selected period",
            '<div class="coaching-metrics">' +
              line(
                "Attempted without connection",
                t.attempted == null || t.contacted == null ? num(null) : num(t.attempted - t.contacted)
              ) +
              line(
                callsOnly ? "Call attempts" : fresh ? "Patient links" : "Follow-up statuses",
                callsOnly ? num(t.attempted) : fresh ? num(t.linked) : num(Object.keys(g.followups || {}).length)
              ) +
              line("Connected", num(t.contacted)) +
              "</div>" +
              note("A connection alone does not establish a sale.")
          ),
          "conversion-insights"
        );
        if (!fresh)
          extra += panel(
            "Patients by follow-up status",
            t.reordered == null
              ? "Current follow-up status for the selected patients."
              : "Conversion rate is the percentage of patients in each status who reordered during the selected period.",
            `<div id="followup-status">${this.followupStatusRows(
              this.followupOffset
            )}</div>`
          );
      }
      if (v === "activity") {
        before += this.activityCards();
        const coverage = [
          ["lead_calls", "CRM calls"],
          ["patient_calls", "Patient calls"],
          ["connected", "Connected"],
          ["contacts", "Contacts"],
        ].map(([key, label]) =>
          `<div class="mini" data-metric="${key}"><strong>${num(t[key])}</strong><span>${label}</span></div>`
        ).join("");
        const insights = pair(
          panel("Call outcomes", "Vobiz call result categories", this.outcomes(t)),
          panel("Activity coverage", "Historical calls in the selected period",
            `<div class="mini-grid">${coverage}</div>`)
        );
        extra = `<div class="activity-charts">${insights}${this.chart(true)}</div>`;
        if (g.agent_activity_limited)
          extra += panel(
            "Agent activity summary",
            "Historical activity in the selected period",
            note(
              "Select a team or a specific agent to load the per-agent activity breakdown. Overall activity totals remain available for the current scope.",
              false
            )
          );
        else if (Array.isArray(g.call_agents))
          extra += panel(
            "Agent activity summary",
            "Historical activity in the selected period",
            `<div id="activity-agents">${this.activityAgentRows(
              this.activityAgentOffset
            )}</div>`,
            this.activityAgentControls()
          );
      }
      if (v === "agents")
        items = ["Available", "Busy", "Away", "Offline"].map((k) => [
          k,
          num(g.availability[k] || 0),
          "Mapped agents",
        ]);
      if (v === "targets") extra = this.goals();
      return before + (items.length ? cards(items) : "") + extra;
    }

    columns() {
      let list = fields[this.view].split(" ");
      if (this.view === "overview") {
        if (this.stats.encounters == null)
          list = list.filter(
            (k) =>
              ![
                "completed",
                "sales",
                "monthly_target",
                "order_target",
                "encounters",
                ...kinds,
              ].includes(k)
          );
        if (this.stats.calls == null) list = list.filter((k) => k !== "calls");
        if (this.stats.leads == null || this.ownerHidden)
          list = list.filter((k) => k !== "leads");
        if (
          this.f.motion !== "All" ||
          this.stats.patients == null ||
          this.patientOwnerHidden
        )
          list = list.filter((k) => k !== "patients");
        if (!this.o.access["Vobiz User Mapping"])
          list = list.filter(
            (k) =>
              ![
                "team",
                "availability_status",
                "monthly_target",
                "order_target",
              ].includes(k)
          );
        if (this.stats.mapped == null)
          list = list.filter(
            (k) => !["monthly_target", "order_target"].includes(k)
          );
      }
      if (this.view === "shipping" && !this.groups.shipment_sales)
        list = list.filter((k) => k !== "sales");
      if (!(this.stats.orders_configured || 0))
        list = list.filter(
          (k) =>
            ![
              "order_target",
              "completed_orders",
              "order_achievement",
              "orders_remaining",
            ].includes(k)
        );
      if (this.o.demo)
        list = list.filter(
          (k) =>
            ![
              "verified",
              "verification",
              "monthly_target",
              "order_target",
              "achievement",
              "remaining",
              "order_achievement",
              "orders_remaining",
            ].includes(k)
        );
      return list;
    }
    prepareScorecard(paging, keepTeams) {
      this.scoreRows =
        this.view === "encounters" ? this.groups.by_agent || [] : this.rows;
      this.scoreOptions = unique(
        this.groups.scorecard_teams || this.scoreRows.map((r) => r.team)
      );
      if (this.scoreRows.some((r) => !r.team)) this.scoreOptions.push("");
      if (
        paging ||
        (keepTeams && this.scoreTeams && !this.f.team && !this.f.agent)
      ) {
        if (!paging) {
          this.scoreOffset = 0;
          this.scoreReturnOffset = 0;
        }
        this.scoreTeams = this.scoreTeams.filter((t) =>
          this.scoreOptions.includes(t)
        );
        if (!this.scoreOptions.includes(this.scoreDrill))
          this.scoreDrill = null;
        return;
      }
      this.scoreOffset = 0;
      this.scoreReturnOffset = 0;
      this.scoreExpanded = false;
      this.scoreTeams =
        this.f.team && this.scoreOptions.includes(this.f.team)
          ? [this.f.team]
          : [];
      this.scoreDrill = null;
      this.scoreAgents = !!(
        this.f.team ||
        this.f.agent ||
        !this.groups.team_summary?.length
      );
    }
    scorecardToggle(summary) {
      return this.groups.team_summary?.length
        ? `<div class="segmented" role="group" aria-label="Scorecard view">${[
            "Teams",
            "Agents",
          ]
            .map((label, i) => {
              const active = summary === (i === 0);
              return `<button type="button" class="${
                active ? "active" : ""
              }" data-action="score-view" data-value="${i}" aria-pressed="${active}">${label}</button>`;
            })
            .join("")}</div>`
        : "";
    }
    teamPicker(label, options, selected) {
      return `<div class="scorecard-filter"><span id="scorecard-label">${esc(label)}</span>
        <button id="scorecard-team" aria-labelledby="scorecard-label scorecard-selection" type="button" class="btn" data-action="pick-teams" aria-haspopup="dialog" aria-controls="modal" ${
          options.length ? "" : "disabled"
        }>
          <span id="scorecard-selection">${esc(this.scoreLabel(selected))}</span>
          <svg width="14" height="14" aria-hidden="true" viewBox="0 0 16 16"><path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>
        </button></div>`;
    }
    scorecard() {
      const encounters = this.view === "encounters";
      const picker = this.teamPicker("Scorecard teams", this.scoreOptions, this.scoreTeams);
      return panel(
        encounters ? "Encounters by team and agent" : "Team scorecard",
        encounters
          ? "Grouped by the creator’s current team. Select a linked count to filter the register."
          : this.groups.team_summary?.length
          ? "Compare one or more teams, or select a team name to see its agents."
          : "Filter your permitted agents by one or more teams.",
        `<div id="scorecard-results" class="score-results ${
          encounters ? "score-encounters" : "score-overview"
        }">${this.scorecardResults(this.scoreOffset)}</div>`,
        `<div class="score-controls">${this.scorecardToggle(!this.scoreAgents)}${picker}</div>`
      );
    }
    scoreLabel(selected) {
      const n = selected.length;
      return n > 1
        ? num(n) + " teams selected"
        : n === 1
        ? selected[0] || "No current team"
        : "All permitted teams";
    }
    pickTeams() {
      const comparing = this.view === "targets";
      const options = comparing ? this.groups.teams.map(row => row.team) : this.scoreOptions;
      const selected = comparing ? this.targetTeams : this.scoreTeams;
      const choices = options
        .map(
          (t) => `<label>
          <input type="checkbox" name="team" value="${esc(t)}" ${
            selected.includes(t) ? "checked" : ""
          }>
          <span>${esc(t || "No current team")}</span>
        </label>`
        )
        .join("");
      this.modal(
        comparing ? "Compare teams" : "Select scorecard teams",
        `<form id="score-choices">
        <input id="score-search" type="search" aria-label="Search teams" placeholder="Search teams" autocomplete="off">
        <div class="score-tools"><span class="meta" id="score-count" aria-live="polite"></span>
          <div class="row">${link("Select all", "score-all", "")}${link(
          "Clear",
          "score-clear",
          ""
        )}</div>
        </div>
        <div id="score-list" role="group" aria-label="Permitted teams">${choices}
          <p class="subtitle" id="score-no-match" hidden>No teams match your search.</p>
        </div>
        <div class="score-tools"><span class="meta">Leave all unchecked to show every permitted team.</span>
          <button type="submit" class="btn primary">Apply teams</button></div>
      </form>`
      );
      const search = this.el("score-search"),
        form = this.el("score-choices");
      const refresh = () => {
        const q = search.value.trim().toLowerCase();
        let count = 0,
          visible = 0;
        for (const box of form.querySelectorAll("input[type=checkbox]")) {
          const label = box.parentElement;
          label.hidden = !label.textContent.toLowerCase().includes(q);
          if (!label.hidden) visible++;
          if (box.checked) count++;
        }
        this.el("score-count").textContent = num(count) + " selected";
        this.el("score-no-match").hidden = !!visible;
        const all = form.querySelector("[data-action=score-all]");
        all.disabled = !visible;
        all.textContent = q ? "Select matches" : "Select all";
      };
      form.addEventListener("input", refresh);
      form.querySelector("[data-action=score-all]").onclick = () => {
        for (const box of form.querySelectorAll("label:not([hidden]) input"))
          box.checked = true;
        refresh();
      };
      form.querySelector("[data-action=score-clear]").onclick = () => {
        for (const box of form.querySelectorAll("input[type=checkbox]"))
          box.checked = false;
        search.value = "";
        refresh();
      };
      refresh();
      search.focus();
    }
    setScoreTeams(teams) {
      this.scoreReturnOffset = 0;
      this.scoreTeams = this.scoreOptions.filter((t) => teams.includes(t));
      this.scoreDrill = null;
      this.scoreAgents =
        this.scoreTeams.length === 1 || !this.groups.team_summary?.length;
      this.updateScorecard();
      if (this.el("modal").open) this.el("modal").close();
    }
    updateScorecard(offset = 0, paging = false) {
      const picker = this.el("scorecard-team");
      picker.querySelector("span").textContent = this.scoreLabel(this.scoreTeams);
      for (const button of this.root.querySelectorAll('.score-controls [data-action="score-view"]')) {
        const active = this.scoreAgents === (button.dataset.value === "1");
        button.classList.toggle("active", active);
        button.setAttribute("aria-pressed", String(active));
      }
      const previousOffset = this.scoreOffset;
      this.el("scorecard-results").innerHTML = this.scorecardResults(offset);
      if (paging) {
        const buttons = this.el("scorecard-results").querySelectorAll(
          '[data-action="score-page"]'
        );
        const index = offset > previousOffset ? 1 : 0;
        const focus = buttons[index]?.disabled
          ? buttons[1 - index]
          : buttons[index];
        focus?.focus({ preventScroll: true });
        this.el("scorecard-results")
          .querySelector("#scorecard-table")
          ?.scrollIntoView({ block: "nearest" });
      } else {
        if (!this.el("modal").open) picker.focus({ preventScroll: true });
        picker
          .closest(".panel")
          .querySelector(".panel-head")
          .scrollIntoView({ block: "nearest" });
      }
    }
    combinedScore(rows) {
      const combined = { counts: {} };
      for (const key of [
        "agents",
        "sales",
        "encounters",
        "completed",
        "calls",
        "lead_calls",
        "patient_calls",
        "leads",
        "patients",
      ])
        combined[key] = rows.reduce((n, row) => n + Number(row[key] || 0), 0);
      for (const kind of kinds)
        combined.counts[kind] = rows.reduce(
          (n, row) => n + Number(row.counts[kind] || 0),
          0
        );
      return combined;
    }
    scorecardResults(offset = 0) {
      const selected =
        this.scoreDrill === null ? this.scoreTeams : [this.scoreDrill];
      const visible = (row) => !selected.length || selected.includes(row.team);
      const specific = selected.length === 1,
        team = specific ? selected[0] : null;
      const totals = (this.groups.team_summary || []).filter(visible);
      const summary = !this.scoreAgents && !!totals.length;
      const combined = selected.length > 1 && totals.length > 1;
      const aggregate = combined
        ? this.combinedScore(totals)
        : specific && !summary
        ? totals[0]
        : null;
      const encounters = this.view === "encounters";
      const columns = (
        encounters
          ? ["user", "encounters", ...kinds, "completed", "team"]
          : this.columns()
      ).filter((k) => !(specific && k === "team"));
      const metrics = columns.filter(
        (k) =>
          ![
            "user",
            "team",
            "availability_status",
            "monthly_target",
            "order_target",
          ].includes(k)
      );
      const byTeam = summary
        ? ["team", "agents", ...metrics]
        : ["user", ...(columns.includes("team") ? ["team"] : []), ...metrics];
      const rows = summary ? totals : this.scoreRows.filter(visible);
      const pageSize = 10;
      const pageCount = Math.ceil(rows.length / pageSize);
      const page = Math.max(
        0,
        Math.min(Math.floor(offset / pageSize), pageCount - 1)
      );
      const start = page * pageSize;
      const end = Math.min(rows.length, start + pageSize);
      this.scoreOffset = start;
      if (!rows.length) {
        const empty = encounters
          ? '<div class="empty">No encounters match these filters.</div>' +
            (this.scoreTeams.length
              ? link("Reset teams", "score-reset", "")
              : "")
          : '<div class="empty">No permitted agents match the current filters.</div>';
        return empty + `<div class="tablefoot">${entrySummary(0, 0, 0)}</div>`;
      }
      const format = (r, k) => {
        if (k === "calls" && this.f.motion === "All") {
          const split = num(r.lead_calls) + " CRM, " + num(r.patient_calls) + " patient";
          return `<span title="${esc(split)}">${num(r.calls)}</span>`;
        }
        if (k === "availability_status" && r[k]) return badge(r[k]);
        if (k === "team") return esc(r.team || "No current team");
        if (kinds.includes(k)) return num(r.counts[k] || 0);
        return esc(this.val(k, r[k]));
      };
      const data = rows.slice(start, end).map((r) =>
        byTeam.map((k) => {
          if (summary && k === "team" && (!encounters || r.encounters))
            return link(
              r.team || "No current team",
              "score-team",
              "team:" + r.team
            );
          if (k === "user")
            return encounters
              ? this.person(r.user)
              : this.person(r.user, "detail", this.rows.indexOf(r));
          if (
            k === "encounters" ||
            kinds.includes(k) ||
            (encounters && k === "completed")
          ) {
            const kind = kinds.includes(k) ? k : "";
            const n = kind ? r.counts[kind] : r[k];
            const status = k === "completed" ? "Completed" : "";
            if (!summary && r.user)
              return this.encounterCount(n, kind, status, r.user);
            if (encounters && summary && r.team && n)
              return link(
                num(n),
                "encounter-count",
                JSON.stringify({ team: r.team, kind, status })
              );
          }
          return format(r, k);
        })
      );
      // The summary belongs to the complete selection, outside the ten detail entries.
      const total = aggregate
        ? byTeam.map((k) =>
            k === (summary ? "team" : "user")
              ? combined
                ? "Combined total"
                : "Team total"
              : metrics.includes(k) || k === "agents"
              ? format(aggregate, k)
              : "—"
          )
        : null;
      const unmapped = summary && totals.some(r => !r.team);
      const pager =
        pageCount > 1
          ? `<nav class="score-pager" aria-label="Scorecard pages">
        ${btn(
          "Previous",
          "score-page",
          Math.max(0, start - pageSize),
          "",
          page === 0
        )}
        <span role="status">Page ${num(page + 1)} of ${num(pageCount)}</span>
        ${btn("Next", "score-page", end, "", end >= rows.length)}</nav>`
          : "";
      const activity =
        !encounters &&
        this.o.views.includes("activity") &&
        specific && team
          ? link("View activity", "score-activity", team || "")
          : "";
      const scope =
        this.scoreDrill !== null
          ? `<strong>${esc(team || "No current team")}</strong> ${link(
              "Back to comparison",
              "score-view",
              "0"
            )}`
          : this.scoreTeams.length
          ? `<span class="meta">${esc(
              selected.map((t) => t || "No current team").join("  ·  ")
            )}</span> ${link("Reset teams", "score-reset", "")}`
          : "";
      const more = `<button type="button" class="link score-more" data-action="score-expand" aria-expanded="${
        this.scoreExpanded
      }" aria-controls="scorecard-table">${
        this.scoreExpanded ? "Compact view" : "Show all metrics"
      }</button>`;
      const unmappedNote = unmapped
        ? '<span class="unmapped-note">&middot; Unmapped activity shown separately</span>' : "";
      return `<div class="score-tools${scope ? " has-selection" : ""}">${more}${scope}${activity}</div>
      <div id="scorecard-table" class="${
        this.scoreExpanded ? "" : "score-compact"
      }">${table(
        byTeam.map((k) => this.label(k)),
        data,
        total,
        byTeam
      )}</div>
      <div class="tablefoot">${entrySummary(start, end - start, rows.length)}${unmappedNote}${pager}</div>`;
    }
    get registerRows() {
      return this.view === "targets" && this.groups?.scorecard ? this.groups.scorecard : this.rows;
    }
    agentRegister() {
      const { team, query } = this.agentRegisterFilter;
      const options = unique(this.registerRows.map(row => row.team || "Unassigned")).map(name =>
        `<option value="${esc(name)}" ${team === name ? "selected" : ""}>${esc(name)}</option>`
      ).join("");
      const controls = `<form class="encounter-search" id="agent-register-filters">
        <select id="agent-register-team" aria-label="Filter agents by team"><option value="">All permitted teams</option>${options}</select>
        <input type="search" id="agent-register-query" placeholder="Search agent name..." aria-label="Search agent name"
          autocomplete="off" value="${esc(query)}">
        <button type="submit" class="btn primary">Apply</button>
      </form>`;
      return panel("Agent analytics", "Select a record to see its details.",
        `<div id="agent-register">${this.agentRegisterTable()}</div>`, controls);
    }
    agentRegisterTable() {
      const { team, query, page } = this.agentRegisterFilter;
      const term = query.toLowerCase();
      const rows = this.registerRows.map((row, index) => ({
        row, index, name: this.names[row.user] || row.user || "Unassigned",
        teamName: row.team || "Unassigned",
      })).filter(agent => (!team || team === agent.teamName) && agent.name.toLowerCase().includes(term))
        .sort((a, b) => a.name.localeCompare(b.name));
      const size = 10;
      const pages = Math.max(1, Math.ceil(rows.length / size));
      const current = Math.min(page, pages - 1);
      const start = current * size;
      const headers = ["Agent", "Team", this.targetMode === "Daily" ? "Target (to date)" : "Monthly target",
        "Actual", "Achieved", "Remaining"];
      if (this.stats.orders_configured > 0) headers.splice(2, 0, "Measure");
      const visible = rows.slice(start, start + size).map(({ row, index, teamName }) => [
        this.person(row.user, "detail", index), esc(teamName), ...this.goalCells(row),
      ]);
      const partial = this.registerRows.length < this.stats.mapped
        ? note("This older snapshot contains only part of the agent list. The next sync will include all permitted agents.", true) : "";
      return partial + (visible.length ? table(headers, visible) : '<div class="empty">No matching agents.</div>') +
        `<div class="tablefoot" id="register-footer">${entrySummary(start, visible.length, rows.length)}
          <nav class="row" aria-label="Agent analytics pages">
            ${btn("Previous", "agent-register-page", current - 1, "", !current)}
            <span role="status">Page ${current + 1} of ${pages}</span>
            ${btn("Next", "agent-register-page", current + 1, "", current + 1 >= pages)}
          </nav></div>`;
    }
    filterAgentRegister(page) {
      if (page == null) {
        this.agentRegisterFilter = {
          team: this.el("agent-register-team").value,
          query: this.el("agent-register-query").value.trim(), page: 0,
        };
      } else this.agentRegisterFilter.page = Math.max(0, page);
      const register = this.el("agent-register");
      register.innerHTML = this.agentRegisterTable();
      if (page != null) {
        register.querySelector("nav button:enabled")?.focus({ preventScroll: true });
        register.closest(".panel").querySelector(".panel-head").scrollIntoView({ block: "nearest" });
      }
    }
    register(d) {
      // Overview renders its scorecard as part of the finalized dashboard body.
      // Do not append a second copy through the generic register renderer.
      if (this.view === "overview") return "";
      if (this.view === "targets" && !this.o.demo) return this.agentRegister();
      if (this.missingLeadPipeline() && !d.rows.length)
        return panel("CRM lead follow-ups", "Pipeline access required",
          note("Ask your administrator to assign a CRM pipeline to view lead records and follow-ups."));
      const v = this.view,
        // Keep verified amounts in record details and CSV, alongside the payment status.
        cols = this.columns().filter(k => v !== "sales" || k !== "verified"),
        compact = compactRegisters.includes(v);
      if (v === "activity" && d.call_details === false)
        return note(
          "Your access includes call totals and trends. Individual call details are restricted."
        );
      const headerRegister = headerRegisters.includes(v);
      const registerLabels = v === "encounters" || v === "sales" ? { encounter_date: "Date", sr_encounter_source: "Source" } : {};
      const headings = cols.map(x => registerLabels[x] || this.label(x));
      const data = d.rows.map((r, i) => cols.map((k, index) => {
        const x = r[k],
          text = this.val(k, x);
        if (index === 0)
          return k === "user"
            ? this.person(x, "detail", i)
            : link(text, "detail", i);
        if (
          [
            "user",
            "created_by_agent",
            "agent",
            "lead_owner",
            "team_leader",
          ].includes(k) &&
          x
        )
          return this.person(x);
        if (v === "leads" && k === "status" && x)
          return `<span class="pill ${x === "Order Placed" ? "good" : "source-status"}">${esc(text)}</span>`;
        if (v === "shipping" && k === "state" && x)
          return `<span class="pill ${x === "In transit" ? "warn" : "neutral"}">${esc(text)}</span>`;
        if (v === "sales" && k === "verification")
          return x ? x.split(", ").map(badge).join(" ") : num(null);
        if (k === "achievement" && x != null)
          return `<div class="target">${esc(
            text
          )}<meter value="${Math.min(100, x)}" max="100"></meter></div>`;
        if (
          x &&
          [
            "state",
            "outcome",
            "availability_status",
            "verification",
          ].includes(k)
        )
          return badge(x);
        return esc(text);
      }));
      const foot = `<div id="register-footer" class="tablefoot">${entrySummary(
        this.offset,
        data.length,
        this.totalEntries
      )}${
        !this.offset && !d.more
          ? ""
          : '<div class="row">' +
            btn("Previous", "prev", "", "", !this.offset) +
            (compact || headerRegister
              ? `<span role="status">Page ${num(
                  1 + this.offset / this.registerSize
                )} of ${num(
                  Math.ceil(this.totalEntries / this.registerSize)
                )}</span>`
              : "") +
            btn("Next", "next", "", "", !d.more) +
            "</div>"
      }</div>`;
      const title =
        {
          encounters: "Encounter Register",
          sales: "Order and appointment sales",
          leads: "CRM lead follow-ups",
          patients: "Patient follow-ups",
          shipping: "Shipment register",
          agents: "Vobiz User Mapping",
          targets: "Agent analytics",
          activity: "Call logs",
        }[v] || titles[v];
      return panel(
        title,
        v === "sales"
          ? "Status filters the rows below. Totals above cover all matching statuses."
          : v === "shipping" && this.groups.shipment_sales
          ? "Sales filters show completed encounters only. Counts above include all matching shipment records."
          : "Select a record to see its details.",
        (headerRegister ? "" : this.registerTools()) +
          (data.length
            ? tenRowRegisters.includes(v)
              ? `<div class="encounter-register${
                  compact ? " compact-register" : " header-register"
                }" data-register="${v}">${table(
                  headings,
                  data,
                  null,
                  compact || headerRegister ? cols : null
                )}</div>`
              : table(headings, data)
            : '<div class="empty"><b>No matching records</b>Try another period or clear the filters.</div>') +
          foot,
        headerRegister ? this.registerTools() : ""
      );
    }
    modal(t, body) {
      this.el("title").textContent = t;
      this.el("body").innerHTML = body;

      this.el("modal").showModal();
      this.el("modal").scrollTop = 0;
    }
    detail(i) {
      const r = this.registerRows[i];
      if (!r) return;
      const keys = this.view === "overview" ? this.columns() : Object.keys(r);
      if (
        this.view === "overview" &&
        this.f.motion === "All" &&
        keys.includes("calls")
      )
        keys.splice(
          keys.indexOf("calls") + 1,
          0,
          "lead_calls",
          "patient_calls"
        );
      const actions = [];
      if (this.view === "activity" && r.can_play_recording && !this.o.demo) {
        actions.push(
          '<audio controls preload="none" src="/api/method/vobiz_analytics.api.play_recording?call_log=' +
            esc(encodeURIComponent(r.name)) +
            '"></audio>'
        );
      }
      if (!this.o.demo && !["activity", "targets"].includes(this.view) && docs[this.view] && r.name)
        actions.push(btn("Open " + docs[this.view], "open", i, "primary"));
      if (r.user && this.o.mappings.some((m) => m.user === r.user)) {
        actions.push(btn("Agent performance", "focus", i));
        if (this.view !== "targets" && this.o.views.includes("targets"))
          actions.push(btn("Monthly targets", "goals", i));
      }
      if (
        this.view === "sales" &&
        (r.entered > r.order_amount || r.verification?.includes("Unverified"))
      )
        actions.unshift(
          note(
            "Check the payment against the order before treating it as collected.",
            true
          )
        );
      this.modal(
        r.name || this.agent(r.user),
        facts(
          keys
            .filter(k => k !== "can_play_recording" &&
              !(this.view === "targets" && !this.stats.orders_configured && k.includes("order")))
            .map((k) => [
              this.label(k),
              this.val(k, kinds.includes(k) ? r.counts?.[k] || 0 : r[k]),
            ])
        ) +
          '<div class="row">' +
          actions.join("") +
          "</div>"
      );
    }
    async exportCSV() {
      const seq = this.seq;
      const csvView = this.view;
      const d = await query("vobiz_analytics.api.report", {
        view: csvView,
        dataset: this.dataset,
        filters: JSON.stringify(this.payload()),
        offset: this.offset,
        export: 1,
      });
      if (seq !== this.seq || !d.exportable) return;
      const safe = (x) => {
        let text = String(x ?? "");
        if (typeof x === "string" && /^\s*[=+@-]/.test(text)) text = "'" + text;
        return '"' + text.replaceAll('"', '""') + '"';
      };
      const cols = this.columns(),
        values = [
          cols.map((k) => (k === "name" ? docs[csvView] : this.label(k))),
          ...d.rows.map((r) => cols.map((k) => r[k])),
        ];
      const csv =
        "\ufeff" + values.map((row) => row.map(safe).join(",")).join("\r\n");
      const url = URL.createObjectURL(
          new Blob([csv], { type: "text/csv;charset=utf-8" })
        ),
        a = document.createElement("a");
      a.href = url;
      a.download =
        "Vobiz_" +
        csvView +
        "_" +
        (this.offset + 1) +
        "-" +
        (this.offset + d.rows.length) +
        ".csv";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 3000);
      if (d.more)
        frappe.show_alert(
          {
            indicator: "blue",
            message: __(
              "Exported 500 rows from the current page. Narrow your filters for a smaller selection."
            ),
          },
          6
        );
    }
    async earnings(ticket) {
      const cardsByApp = [];
      for (const app of this.o.earnings) {
        const personal = app === "agent_incentives",
          endpoint = personal ? "my_incentive_cards" : "my_commission_cards";
        const d = await query(app + ".agent_dashboard." + endpoint);
        if (ticket !== this.seq) return;
        if (!d?.visible) continue;
        const amounts = Object.entries(d.metrics || {}).map(([k, v]) => [
          pretty(k),
          v == null
            ? "—"
            : new Intl.NumberFormat("en-IN", {
                style: "currency",
                currency: d.currency || "INR",
              }).format(v),
        ]);
        cardsByApp.push(
          panel(
            personal ? "My incentives" : "My WFH commission",
            [d.company, d.month, d.status, d.calculated_through]
              .filter(Boolean)
              .join("  ·  "),
            facts(amounts) +
              (d.mock_count ||
              d.legacy_count ||
              d.needs_review ||
              d.complete === false
                ? note(
                    "Some entries need review or include provisional or test amounts.",
                    true
                  )
                : "")
          )
        );
      }
      this.el("result").innerHTML =
        cardsByApp.join("") ||
        panel(
          "My earnings",
          "Personal incentives and commission",
          '<div class="empty">There are no incentive or commission records for your account.</div>'
        );
    }
    go(v, extra = {}, options = {}) {
      if (!this.o.views.includes(v)) return;
      const keys = [
        "company",
        "agent",
        "team",
        "from_date",
        "to_date",
        "period",
        "month",
        "target_period",
        "comparison",
        "department",
        "source",
        "followup",
        "channel",
        "pipeline",
        "motion",
        "sales_type",
      ];
      const carry = Object.fromEntries(keys.map((k) => [k, this.f[k] || ""]));
      if (this.view === "sales" && v !== "sales") {
        // Navigation restores the shared period. Drill-downs keep the sales dates.
        if (options.tab && this.beforeSales) Object.assign(carry, this.beforeSales);
        else carry.target_period = "Daily";
        this.beforeSales = null;
      }
      if (v === "sales" && this.view !== "sales") {
        const { period, month, from_date, to_date, target_period } = carry;
        this.beforeSales = { period, month, from_date, to_date, target_period };
        this.salesCutoff = null;
        carry.target_period = "Daily";
        if (options.tab && period === "Available") this.startSalesMonth(carry);
      }
      this.view = v;
      this.f = { ...carry, ...extra };
      if (v === "targets" && !this.f.target_period)
        this.f.target_period = "Daily";
      this.el("modal").close();
      this.allowReportLoad = true;
      // Changing tabs must use the scheduled/S3 report cache only. Live
      // DocType reads are reserved for Apply filters and Fetch latest data.
      const previousCacheOnly = this.cacheOnly;
      this.cacheOnly = true;
      this.load(0, false, options).finally(() => {
        this.cacheOnly = previousCacheOnly;
      });
    }
    switchMotion(motion) {
      let v = this.view;
      if (["patients", "leads"].includes(v)) {
        const dest = motion === "Repeat" ? "patients" : "leads";
        if (this.o.views.includes(dest)) v = dest;
        else if (motion !== "All") {
          frappe.show_alert({
            message: __("This cohort is outside your access."),
            indicator: "orange",
          });
          return;
        }
      }
      if (this.el("selection")) Object.assign(this.f, this.values());
      const { queue, direction } = this.f;
      this.go(
        v,
        {
          motion,
          kind: this.f.kind || "",
          ...(v === "encounters" ? { status: this.f.status } : {}),
          sales_type: "",
          source: "",
          followup: "",
          pipeline: "",
          ...(v === "activity" ? { queue, direction } : {}),
        },
        { keepTeams: true }
      );
    }
    click(a, v) {
      if (a === "choose-period") return this.choosePeriod();
      if (this.o?.demo && ["open", "csv"].includes(a))
        return;
      const r = this.registerRows?.[Number(v)];
      if (a === "encounter-count") {
        const filters = JSON.parse(v);
        if (this.view !== "encounters") return this.go("encounters", filters);
        this.f = {
          ...this.f,
          ...filters,
          status: filters.status || this.f.status || "",
          kind: filters.kind || this.f.kind || "",
        };
        this.allowReportLoad = true;
        return this.load(0, false, { focusRegister: true });
      }
      if (a === "followup-page" || a === "activity-agent-page") {
        const agents = a === "activity-agent-page";
        const card = this.el(agents ? "activity-agents" : "followup-status");
        const offset = Number(v);
        if (agents) this.activityAgentOffset = offset;
        else this.followupOffset = offset;
        card.innerHTML = agents
          ? this.activityAgentRows(offset)
          : this.followupStatusRows(offset);
        card
          .querySelector("nav button:enabled")
          ?.focus({ preventScroll: true });
        card
          .closest(".panel")
          .querySelector(".panel-head")
          .scrollIntoView({ block: "nearest" });
        return;
      }
      if (a === "activity-mode") return this.switchSummaryMode("activity", v);
      if (a === "targets-mode") return this.switchSummaryMode("targets", v);
      if (a === "sales-mode") return this.switchSalesMode(v);
      if (a === "sales-target-mode") return this.switchSalesTargets(v === "Agents");
      if (a === "sales-target-page") {
        this.salesTargetPage = Math.max(0, Number(v));
        return this.updateSalesTargets(".score-pager button:enabled");
      }
      if (a === "target-page") {
        this.targetSummaryOffset = Math.max(0, Number(v));
        const panel = this.el("agent-targets");
        const { teams, totals } = this.comparedTeams();
        panel.innerHTML = this.targetComparison(teams, totals);
        panel.querySelector("nav button:enabled")?.focus({ preventScroll: true });
        panel.querySelector(".panel-head").scrollIntoView({ block: "nearest" });
        return;
      }
      if (a === "pick-teams") return this.pickTeams();
      if (a === "score-reset") return this.setScoreTeams([]);
      if (a === "score-view") {
        const returning = this.scoreDrill !== null && v === "0";
        this.scoreDrill = null;
        this.scoreAgents = v === "1";
        return this.updateScorecard(returning ? this.scoreReturnOffset : 0);
      }
      if (a === "score-team") {
        const team = v.slice(5);
        if (!this.scoreOptions.includes(team)) return;
        this.scoreReturnOffset = this.scoreOffset;
        this.scoreDrill = team;
        this.scoreAgents = true;
        return this.updateScorecard();
      }
      if (a === "score-expand") {
        this.scoreExpanded = !this.scoreExpanded;
        const toggle =
          this.el("scorecard-results").querySelector(".score-more");
        toggle.setAttribute("aria-expanded", String(this.scoreExpanded));
        toggle.textContent = this.scoreExpanded
          ? "Compact view"
          : "Show all metrics";
        this.el("scorecard-table").classList.toggle(
          "score-compact",
          !this.scoreExpanded
        );
        return;
      }
      if (a === "score-page") return this.updateScorecard(Number(v), true);
      if (a === "score-activity")
        return this.go("activity", { team: v || this.f.team || "" });
      if (a === "motion") return this.switchMotion(v);
      if (a === "filters") {
        this.filtersExpanded = !this.filtersExpanded;
        this.el("selection")
          .querySelector(".filter-toggle")
          .setAttribute("aria-expanded", String(this.filtersExpanded));
        return;
      }
      if (a === "more") {
        const hidden = this.el("advanced").classList.toggle("hide");
        this.el("selection")
          .querySelector('[data-action="more"]')
          .setAttribute("aria-expanded", String(!hidden));
        return;
      }
      if (a === "source" && this.o?.demo_available) {
        this.dataset = this.o.demo ? "live" : "eternity";
        return this.show();
      }
      if (a === "home") {
        this.dataset = "live";
        return this.show();
      }
      if (a === "activity-agent") return this.go("agents", { agent: v });
      if (a === "score") return this.go("targets", { agent: v });

      if (a === "view" && (v === "lead-calls" || v === "patient-calls"))
        return this.go("activity", {
          queue: v === "lead-calls" ? "CRM Lead" : "Patient",
        });
      if (a === "view" && v.startsWith("shipment-sales-")) {
        const state = shipmentStates[Number(v.slice("shipment-sales-".length))];
        if (state)
          return this.go(
            "shipping",
            {
              status: state + " sales",
              kind: this.f.kind || "",
              record: this.f.record || "",
            },
            { focusRegister: true }
          );
        return;
      }
      if (a === "view" && v === "completed-sales") {
        if (this.view !== "sales")
          return this.go("sales", { status: "Completed" });
        this.f.status = "Completed";
        return this.load();
      }
      if (a === "view") return this.go(v);
      if (a === "reset") {
        const repeat = this.view === "patients" && this.f.motion === "Repeat";
        this.f = this.defaults();
        if (this.view === "sales") {
          this.salesCutoff = null;
          this.beforeSales = null;
          this.startSalesMonth(this.f);
        }
        if (repeat) this.f.motion = "Repeat";
        this.allowReportLoad = true;
        this.load();
      }

      if (a === "refresh" && this.o?.can_fetch) return this.refreshLatest();
      if (a === "prev" || a === "next")
        this.allowReportLoad = true;
      if (a === "prev" || a === "next")
        this.load(
          Math.max(
            0,
            this.offset + (a === "prev" ? -1 : 1) * this.registerSize
          ),
          false,
          { paging: true }
        );
      if (a === "detail") this.detail(v);
      if (a === "status") {
        if (this.view === "overview")
          this.go(v === "Draft" ? "encounters" : "sales", { status: v });
        else {
          this.f.status = this.f.status === v ? "" : v;
          this.allowReportLoad = true;
          this.load();
        }
      }
      if (a === "close") this.el("modal").close();
      if (a === "open" && r) {
        this.el("modal").close();
        frappe.set_route("Form", docs[this.view], r.name);
      }
      if (["focus", "goals"].includes(a) && r) {
        this.el("modal").close();
        this.go(a === "goals" ? "targets" : "overview", { agent: r.user });
      }
      if (a === "agent-register-page") return this.filterAgentRegister(Number(v));
      if (a === "csv")
        this.exportCSV().catch(() =>
          frappe.show_alert({
            message: __("Export unavailable"),
            indicator: "red",
          })
        );
    }
  }
  const custom_app_enabled = async () => {
    try {
      const response = await frappe.call({ method: "vobiz_analytics.snapshot.get_status" });
      return response.message?.analytics_enabled !== false;
    } catch (error) {
      return true;
    }
  };
  const activate_legacy = (wrapper) => {
    if (typeof legacy_page_load !== "function") return false;
    $(wrapper).empty();
    wrapper.__vobiz_legacy_analytics = true;
    legacy_page_load(wrapper);
    return true;
  };
  const initialize = (wrapper, force = false) => {
    if (!force && wrapper.__vobiz_init_promise) return wrapper.__vobiz_init_promise;
    wrapper.__vobiz_init_promise = (async () => {
      if (!(await custom_app_enabled()) && activate_legacy(wrapper)) return null;
      wrapper.vaController = new Analytics(wrapper);
      await wrapper.vaController.show();
      return wrapper.vaController;
    })();
    return wrapper.__vobiz_init_promise;
  };
  page.on_page_load = (wrapper) => {
    // Keep the promise on the wrapper because Frappe may invoke on_page_show
    // before this asynchronous initialization has completed.
    initialize(wrapper);
  };
  page.on_page_show = async (wrapper) => {
    const enabled = await custom_app_enabled();
    if (!enabled) {
      if (wrapper.__vobiz_init_promise) await wrapper.__vobiz_init_promise;
      if (!wrapper.__vobiz_legacy_analytics) {
        $(wrapper).empty();
        wrapper.__vobiz_init_promise = null;
        activate_legacy(wrapper);
      }
      if (typeof legacy_page_show === "function") legacy_page_show(wrapper);
      return;
    }
    if (wrapper.__vobiz_legacy_analytics) {
      $(wrapper).empty();
      wrapper.__vobiz_legacy_analytics = false;
      wrapper.__vobiz_init_promise = null;
      initialize(wrapper, true);
      return;
    }
    const controller = await initialize(wrapper);
    // initialize() already performs the first load. Later route shows refresh
    // the controller as usual.
    if (controller && wrapper.__vobiz_initialized_once) controller.show();
    wrapper.__vobiz_initialized_once = true;
  };
})();



