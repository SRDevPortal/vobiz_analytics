// Copyright (c) 2026, SRIAAS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Vobiz Analytics Settings", {
  refresh(frm) {
    render_settings_dashboard(frm);
  },
});

function render_settings_dashboard(frm) {
  const field = frm.fields_dict.s3_upload_history;
  if (!field || !field.$wrapper) return;
  if (frm.page && frm.page.wrapper) frm.page.wrapper.find(".page-head").hide();

  const names = ["enabled", "analytics_enabled", "fetch_time", "from_date", "retention_months", "s3_prefix", "last_started", "last_completed", "last_status", "last_error"];
  names.forEach((name) => {
    const control = frm.fields_dict[name];
    if (control && control.$wrapper) control.$wrapper.hide();
  });
  field.$wrapper.find(".control-label, .help-box").hide();

  const esc = (value) => frappe.utils.escape_html(String(value ?? ""));
  const value = (name, fallback = "") => frm.doc[name] ?? fallback;
  const analytics_timezone = "Asia/Kolkata";
  const parse_timestamp = (input) => {
    if (!input) return null;
    let text = String(input).trim().replace(" ", "T");
    // Frappe stores local datetimes without an offset. Interpret those values
    // in the site timezone instead of the browser timezone.
    if (!/[zZ]|[+-]\d\d:?\d\d$/.test(text)) text += "+05:30";
    text = text.replace(/\.(\d{3})\d+/, ".$1");
    const parsed = new Date(text);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  };
  const timestamp = (input) => {
    if (!input) return "—";
    try {
      return frappe.datetime.str_to_user(input);
    } catch (error) {
      return String(input).replace("T", " ").slice(0, 19);
    }
  };
  const card_timestamp = (input) => {
    if (!input) return '<div>—</div><div>◉ IST (Asia/Kolkata)</div>';
    const text = String(input).replace("T", " ");
    const [datePart, timePart = "00:00:00"] = text.split(" ");
    const [year, month, day] = datePart.split("-").map(Number);
    const [hour, minute, second] = timePart.split(":").map(Number);
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const h12 = hour % 12 || 12;
    return `<div>${esc(`${months[month - 1] || ""} ${day || ""}, ${year || ""}`)}</div><div style="font-size:12px;font-weight:400;color:#64748b;margin-top:2px"><span style="font-family:ui-monospace,SFMono-Regular,Menlo,monospace">${esc(`${h12}:${String(minute || 0).padStart(2, "0")}:${String(second || 0).padStart(2, "0")} ${hour >= 12 ? "PM" : "AM"}`)}</span> <span style="color:#cbd5e1">•</span> ◉ IST (Asia/Kolkata)</div>`;
  };
  const sync_parts = (input) => {
    const parsed = parse_timestamp(input);
    if (!parsed) return { date: "—", time: "—" };
    const date = new Intl.DateTimeFormat("en-US", { timeZone: analytics_timezone, year: "numeric", month: "short", day: "numeric" }).format(parsed);
    const time = new Intl.DateTimeFormat("en-US", { timeZone: analytics_timezone, hour: "numeric", minute: "2-digit", second: "2-digit", hour12: true }).format(parsed);
    return {
      date,
      time,
    };
  };
  const duration = () => {
    if (!value("last_started") || !value("last_completed")) return "—";
    const start = parse_timestamp(value("last_started"));
    const end = parse_timestamp(value("last_completed"));
    const seconds = (end - start) / 1000;
    return Number.isFinite(seconds) && seconds >= 0 ? `~${seconds.toFixed(1)}s duration` : "—";
  };
  const input = (name, type, extra = "") => `<input data-setting="${name}" type="${type}" value="${esc(value(name))}" ${extra} />`;
  const checked = value("enabled") ? " checked" : "";
  const prefix = esc(value("s3_prefix") || "");
  const status = String(value("last_status", "Never"));
  const statusClass = status === "Ready" ? "ready" : status === "Failed" ? "failed" : "running";

  field.$wrapper.html(`
    <style>
      .vobiz-settings { background:#fff; color:#0f172a; font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; margin:-16px 0 -24px; max-width:100%; min-height:calc(100vh - 100px); overflow-x:hidden; padding:0 20px 20px; width:100%; }
      .vobiz-settings * { box-sizing:border-box; }
      .vobiz-settings .workspace { margin:0; max-width:100%; min-width:0; padding-top:12px; width:100%; }
      .vobiz-settings .topbar { align-items:center; background:rgba(255,255,255,.94); border-bottom:1px solid #e2e8f0; display:flex; gap:16px; height:64px; justify-content:space-between; margin:0 -20px; padding:0 20px; }
      .vobiz-settings .brand { align-items:center; display:flex; gap:10px; min-width:0; }
      .vobiz-settings .brand-icon { align-items:center; background:#ecfdf5; border:1px solid #d1fae5; border-radius:8px; color:#059669; display:flex; font-size:16px; height:32px; justify-content:center; width:32px; }
      .vobiz-settings .brand-title { color:#0f172a; font-size:18px; font-weight:600; letter-spacing:-.01em; }
      .vobiz-settings .header-actions { align-items:center; display:flex; gap:10px; }
      .vobiz-settings .app-switch { align-items:center; color:#475569; display:inline-flex; font-size:12px; font-weight:500; gap:7px; white-space:nowrap; }
      .vobiz-settings .app-switch input { display:none; }
      .vobiz-settings .app-switch-track { background:#dfe1e6; border-radius:14px; cursor:pointer; display:inline-block; flex:0 0 38px; height:21px; position:relative; width:38px; }
      .vobiz-settings .app-switch-track:after { background:#fff; border-radius:50%; content:""; height:15px; left:3px; position:absolute; top:3px; transition:.15s; width:15px; }
      .vobiz-settings .app-switch input:checked + .app-switch-track { background:#059669; }
      .vobiz-settings .app-switch input:checked + .app-switch-track:after { left:20px; }
      .vobiz-settings .badge { align-items:center; background:#ecfdf5; border:1px solid #bbf7d0; border-radius:999px; color:#047857; display:inline-flex; font-size:12px; font-weight:500; gap:6px; padding:4px 10px; }
      .vobiz-settings .badge.off { background:#f1f5f9; border-color:#e2e8f0; color:#64748b; }
      .vobiz-settings .dot { background:#10b981; border-radius:999px; height:6px; width:6px; }
      .vobiz-settings .badge.off .dot { background:#94a3b8; }
      .vobiz-settings .unsaved { background:#fffbeb; border:1px solid #fde68a; border-radius:999px; color:#b45309; display:none; font-size:12px; font-weight:500; padding:5px 10px; }
      .vobiz-settings .unsaved.visible { display:inline-flex; }
      .vobiz-settings .top-action { align-items:center; display:inline-flex; height:34px; justify-content:center; width:34px; }
      .vobiz-settings .save-action { background:#059669; border-color:#059669; color:#fff; font-weight:500; height:36px; }
      .vobiz-settings .save-action:hover { background:#047857; }
      .vobiz-settings .cards { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:16px; margin-bottom:24px; }
      .vobiz-settings .sync-overview { background:#fff; border:1px solid #dfe5ed; border-radius:12px; box-shadow:0 1px 2px rgba(9,30,66,.08); margin-bottom:24px; overflow:hidden; }
      .vobiz-settings .sync-head { align-items:center; border-bottom:1px solid #edf0f2; display:flex; justify-content:space-between; padding:12px 16px; }
      .vobiz-settings .sync-title { align-items:center; color:#0f172a; display:flex; font-size:14px; font-weight:600; gap:9px; }
      .vobiz-settings .sync-title-icon { color:#059669; font-size:17px; }
      .vobiz-settings .sync-badge { align-items:center; background:#ecfdf5; border:1px solid #bbf7d0; border-radius:999px; color:#047857; display:inline-flex; font-size:12px; font-weight:500; gap:6px; padding:4px 11px; }
      .vobiz-settings .sync-badge.failed { background:#fff1f2; border-color:#fecdd3; color:#be123c; }
      .vobiz-settings .sync-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); }
      .vobiz-settings .sync-cell { align-items:flex-start; display:flex; gap:12px; min-width:0; padding:14px 16px; }
      .vobiz-settings .sync-cell + .sync-cell { border-left:1px solid #edf0f2; }
      .vobiz-settings .sync-icon { align-items:center; background:#f8fafc; border:1px solid #dbe3ec; border-radius:9px; color:#64748b; display:flex; flex:0 0 36px; font-size:16px; height:36px; justify-content:center; width:36px; }
      .vobiz-settings .sync-icon.success { background:#ecfdf5; border-color:#d1fae5; color:#059669; }
      .vobiz-settings .sync-icon.status { background:#eff6ff; border-color:#dbeafe; color:#2563eb; }
      .vobiz-settings .sync-label { color:#64748b; font-size:12px; margin-bottom:4px; }
      .vobiz-settings .sync-date { color:#0f172a; font-size:14px; font-weight:600; }
      .vobiz-settings .sync-time { color:#64748b; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; margin-top:3px; }
      .vobiz-settings .sync-meta { color:#64748b; font-size:12px; margin-top:4px; }
      .vobiz-settings .sync-result { align-items:center; background:#ecfdf5; border:1px solid #6ee7b7; border-radius:999px; box-shadow:0 1px 2px rgba(5,150,105,.12); color:#047857; display:inline-flex; font-size:12px; font-weight:600; gap:6px; padding:4px 10px; }
      .vobiz-settings .sync-result.failed { background:#fff1f2; border-color:#fda4af; box-shadow:0 1px 2px rgba(190,24,93,.12); color:#be123c; }
      .vobiz-settings .history-status { align-items:center; background:#ecfdf5; border:1px solid #6ee7b7; border-radius:999px; box-shadow:0 1px 2px rgba(5,150,105,.12); color:#047857; display:inline-flex; font-size:12px; font-weight:600; gap:6px; padding:4px 10px; }
      .vobiz-settings .history-status.failed { background:#fff1f2; border-color:#fda4af; box-shadow:0 1px 2px rgba(190,24,93,.12); color:#be123c; }
      .vobiz-settings .card, .vobiz-settings .section { background:#fff; border:1px solid #dfe5ed; border-radius:12px; box-shadow:0 1px 2px rgba(9,30,66,.08); }
      .vobiz-settings .card { min-height:112px; padding:17px 18px; position:relative; }
      .vobiz-settings .card-label { color:#42526e; font-size:13px; }
      .vobiz-settings .card-value { color:#0f172a; font-size:14px; font-weight:600; line-height:1.35; margin-top:9px; }
      .vobiz-settings .card-sub { color:#6b778c; font-size:12px; margin-top:4px; }
      .vobiz-settings .card-icon { position:absolute; top:17px; right:17px; color:#00875a; font-size:18px; }
      .vobiz-settings .card.failed .card-icon { color:#de350b; }
      .vobiz-settings .section { margin-bottom:14px; max-width:100%; min-width:0; overflow:hidden; }
      .vobiz-settings .section-head { background:#fff; display:flex; align-items:center; justify-content:space-between; gap:12px; padding:12px 16px; border-bottom:1px solid #edf0f2; }
      .vobiz-settings .section-title { color:#0f172a; font-size:14px; font-weight:600; }
      .vobiz-settings .section-desc { color:#6b778c; font-size:12px; margin-top:4px; }
      .vobiz-settings .section-body { background:#fff; display:block !important; padding:14px 16px; width:100%; }
      .vobiz-settings .schedule-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:20px; max-width:100%; min-width:0; width:100%; }
      .vobiz-settings .field-label { color:#334155; display:block; font-size:12px; font-weight:500; margin-bottom:7px; }
      .vobiz-settings .field-help { color:#64748b; font-size:11px; margin-top:6px; }
      .vobiz-settings .input-wrap { position:relative; }
      .vobiz-settings .input-icon { color:#94a3b8; font-family:Inter,ui-sans-serif,system-ui,sans-serif; left:12px; line-height:16px; pointer-events:none; position:absolute; top:11px; width:16px; z-index:2; }
      .vobiz-settings .input-wrap input[data-setting] { padding-left:36px !important; }
      .vobiz-settings input[data-setting] { background:#f8fafc; border:1px solid #dbe3ec; border-radius:8px; color:#0f172a; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:13px; height:38px; padding:8px 11px; width:100%; }
      .vobiz-settings input[data-setting]:focus { background:#fff; border-color:#2684ff; box-shadow:0 0 0 2px rgba(38,132,255,.15); outline:0; }
      .vobiz-settings input[type=date]::-webkit-calendar-picker-indicator,.vobiz-settings input[type=time]::-webkit-calendar-picker-indicator { opacity:0; width:24px; }
      .vobiz-settings input[type=number] { padding-right:45px; }
      .vobiz-settings .input-unit { position:relative; }
      .vobiz-settings .input-unit span { color:#7a869a; position:absolute; right:12px; top:10px; font-size:12px; }
      .vobiz-settings .switch { align-items:center; display:flex; flex-shrink:0; gap:9px; min-width:94px; white-space:nowrap; }
      .vobiz-settings .switch input { display:none; }
      .vobiz-settings .switch span { background:#dfe1e6; border-radius:14px; cursor:pointer; display:inline-block; flex:0 0 44px; height:24px; position:relative; width:44px; }
      .vobiz-settings .switch span:after { background:#fff; border-radius:50%; content:""; height:18px; left:3px; position:absolute; top:3px; transition:.15s; width:18px; }
      .vobiz-settings .switch input:checked + span { background:#00875a; }
      .vobiz-settings .switch input:checked + span:after { left:23px; }
      .vobiz-settings .switch-label { color:#172b4d; font-size:13px; }
      .vobiz-settings .prefix-row { align-items:center; display:flex; gap:8px; }
      .vobiz-settings .prefix-row input { flex:1; }
      .vobiz-settings .storage-body { display:block !important; }
      .vobiz-settings .storage-body .prefix-row { align-items:center; display:flex !important; width:100%; }
      .vobiz-settings .storage-body .prefix-row .input-wrap { flex:1 1 auto !important; min-width:0; width:auto !important; }
      .vobiz-settings .storage-body .prefix-row button { display:inline-flex !important; flex:0 0 auto; }
      .vobiz-settings button { background:#fff; border:1px solid #d7dee8; border-radius:8px; color:#172b4d; cursor:pointer; font-size:13px; height:38px; padding:0 14px; white-space:nowrap; }
      .vobiz-settings button:hover { background:#f4f5f7; }
      .vobiz-settings .storage-body .prefix-row button[data-copy-prefix] { align-items:center; background:#172b4d; border-color:#172b4d; color:#fff; display:inline-flex !important; gap:6px; justify-content:center; min-width:132px; }
      .vobiz-settings .storage-body .prefix-row button[data-copy-prefix]:hover { background:#0f1f38; border-color:#0f1f38; }
      .vobiz-settings .storage-body .prefix-row button[data-copy-prefix] .copy-svg { stroke:#fff; }
      .vobiz-settings .copy-svg { fill:none; height:14px; stroke:currentColor; stroke-linecap:round; stroke-linejoin:round; stroke-width:1.8; vertical-align:-2px; width:14px; }
      .vobiz-settings .history-meta { align-items:center; color:#64748b; display:flex; font-size:12px; gap:8px; }
      .vobiz-settings .history-filter { color:#475569; display:flex; flex-direction:column; font-size:11px; gap:4px; min-width:140px; }
      .vobiz-settings .history-filter input,.vobiz-settings .history-filter select { background:#fff; border:1px solid #dbe3ec; border-radius:7px; color:#0f172a; height:34px; padding:6px 9px; }
      .vobiz-settings .history-head-actions { align-items:center; display:flex; gap:8px; justify-content:flex-end; }
      .vobiz-settings .history-filters { align-items:flex-end; background:#f8fafc; border-bottom:1px solid #edf0f2; display:flex; flex-wrap:wrap; gap:12px; padding:10px 16px; }
      .vobiz-settings .history-filters .history-filter { min-width:140px; }
      .vobiz-settings .history-pagination { align-items:center; display:flex; gap:8px; justify-content:flex-end; padding:10px 16px; }
      .vobiz-settings .history-pagination button { height:32px; padding:0 10px; }
      .vobiz-settings .history-pagination span { color:#64748b; font-size:12px; }
      .vobiz-settings code { background:#eef2ff; border:1px solid #e0e7ff; border-radius:4px; color:#4f46e5; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; padding:3px 7px; }
      .vobiz-settings .history-wrap { overflow-x:auto; width:100%; }
      .vobiz-settings table { border-collapse:collapse; min-width:0; table-layout:auto; width:100%; }
      .vobiz-settings th { background:rgba(248,250,252,.7); color:#64748b; font-size:11px; font-weight:600; letter-spacing:.04em; padding:12px 20px; text-align:left; text-transform:uppercase; }
      .vobiz-settings td { border-top:1px solid #edf0f2; color:#172b4d; font-size:12px; padding:13px 20px; vertical-align:top; }
      .vobiz-settings .object { max-width:340px; overflow-wrap:anywhere; }
      .vobiz-settings .history-wrap summary { cursor:pointer; color:#165b94; font-weight:600; }
      .vobiz-settings .history-caches > summary { padding:14px 20px; background:#f8fafc; border-top:1px solid #edf0f2; }
      .vobiz-settings .upload-key { margin:8px 0; display:flex; align-items:center; gap:6px; }
      .vobiz-settings .upload-key code { white-space:normal; overflow-wrap:anywhere; }
      .vobiz-settings .upload-key button { padding:2px 6px; height:auto; font-size:11px; }
      .vobiz-settings .size { text-align:right; white-space:nowrap; }
      .vobiz-settings .pill { border-radius:12px; display:inline-block; font-size:11px; font-weight:600; padding:4px 9px; }
      .vobiz-settings .pill.ready { background:#e3fcef; color:#006644; }
      .vobiz-settings .pill.failed { background:#ffebe6; color:#bf2600; }
      .vobiz-settings .pill.running { background:#deebff; color:#0747a6; }
      .vobiz-settings .empty { color:#6b778c; padding:18px 20px; }
      @media (max-width:800px) { .vobiz-settings .cards,.vobiz-settings .schedule-grid { grid-template-columns:1fr; } .vobiz-settings .prefix-row { align-items:stretch; flex-direction:column; } }
    </style>
    <div class="vobiz-settings">
      <div class="topbar">
        <div class="brand"><span class="brand-icon">▥</span><div class="brand-title">Vobiz Analytics Settings</div><span class="badge ${value("analytics_enabled") ? "" : "off"}" data-header-status><span class="dot"></span>${value("analytics_enabled") ? "Enabled" : "Disabled"}</span></div>
        <div class="header-actions"><label class="app-switch"><span>Analytics app</span><input data-setting="analytics_enabled" type="checkbox"${value("analytics_enabled") ? " checked" : ""}><span class="app-switch-track"></span></label><span class="unsaved" data-unsaved>Unsaved changes</span><button type="button" class="save-action" data-save-settings>✓&nbsp; Save</button></div>
      </div>
      <div class="workspace">
      <div class="sync-overview">
        <div class="sync-head"><div class="sync-title"><span class="sync-title-icon">⌁</span>Last Sync Overview</div><span class="sync-badge ${status === "Failed" ? "failed" : ""}"><span class="dot"></span>${esc(status === "Failed" ? "Failed" : status === "Ready" ? "Ready" : status)}</span></div>
        <div class="sync-grid">
          <div class="sync-cell"><span class="sync-icon">▷</span><div><div class="sync-label">Last Started</div><div class="sync-date">${esc(sync_parts(value("last_started")).date)}</div><div class="sync-time">${esc(sync_parts(value("last_started")).time)} <span style="font-family:inherit;color:#cbd5e1">•</span> IST</div></div></div>
          <div class="sync-cell"><span class="sync-icon success">✓</span><div><div class="sync-label">Last Completed</div><div class="sync-date">${esc(sync_parts(value("last_completed")).date)}</div><div class="sync-time">${esc(sync_parts(value("last_completed")).time)} <span style="font-family:inherit;color:#cbd5e1">•</span> IST</div></div></div>
          <div class="sync-cell"><span class="sync-icon status">♧</span><div><div class="sync-label">Last Status</div><div class="sync-date"><span class="sync-result ${status === "Failed" ? "failed" : ""}"><span class="dot"></span>${esc(status === "Ready" ? "Success" : status)}</span></div><div class="sync-meta">Duration: ${esc(duration())} <span style="color:#cbd5e1">•</span> Asia/Kolkata</div></div></div>
        </div>
      </div>
      <div class="section">
        <div class="section-head"><div><div class="section-title">Schedule &amp; Retention</div><div class="section-desc">Configure automated analytics snapshot generation and retention policy.</div></div><label class="switch"><b class="switch-label" data-toggle-label>${value("enabled") ? "Enabled" : "Disabled"}</b><input data-setting="enabled" type="checkbox"${checked}><span data-enabled-toggle></span></label></div>
        <div class="section-body"><div class="schedule-grid">
          <div><label class="field-label">Fetch time</label><div class="input-wrap"><span class="input-icon">◷</span>${input("fetch_time", "time")}</div><div class="field-help" data-fetch-hint>Runs daily at 12:00 AM IST</div></div>
          <div><label class="field-label">Snapshot start date <b style="color:#e11d48">*</b></label><div class="input-wrap"><span class="input-icon">▣</span>${input("from_date", "date")}</div><div class="field-help" data-date-hint>Earliest date to include</div></div>
          <div><label class="field-label">Retention months</label><div class="input-unit">${input("retention_months", "number", 'min="1"')}<span>months</span></div><div class="field-help">Auto-expire older snapshots</div></div>
        </div></div>
      </div>
      <div class="section">
        <div class="section-head"><div><div class="section-title">Storage Destination</div><div class="section-desc">Define where snapshot archives are stored inside your configured S3 bucket.</div></div></div>
        <div class="section-body storage-body"><label class="field-label">S3 folder prefix</label><div class="prefix-row"><div class="input-wrap" style="flex:1"><span class="input-icon">▱</span>${input("s3_prefix", "text")}</div><button type="button" data-copy-prefix><svg class="copy-svg" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg> Copy Prefix</button></div><div class="field-help">ⓘ Folder used for this Frappe site inside the configured S3 bucket. Leave blank to use <code>vobiz-analytics/&lt;site&gt;</code>.</div></div>
      </div>
      <div class="section">
        <div class="section-head"><div><div class="section-title">S3 Upload History</div><div class="history-meta">Snapshots and report caches · Prefix: <code data-history-prefix>${prefix}</code> · <span>▤ S3</span></div></div><div class="history-head-actions"><button type="button" data-refresh-history>⟳&nbsp; Refresh history</button></div></div>
        <div class="history-filters"><label class="history-filter">Status<select data-history-filter="status"><option value="">All statuses</option><option value="Success">Success</option><option value="Failed">Failed</option><option value="Incomplete">Incomplete</option></select></label><label class="history-filter">From date<input data-history-filter="from" type="date"></label><label class="history-filter">To date<input data-history-filter="to" type="date"></label></div>
        <div class="history-wrap" data-history-version="2" data-history-table><div class="empty">Loading S3 upload history...</div></div>
      </div>
      </div>
    </div>`);

  field.$wrapper.find("[data-setting]").on("change input", function () {
    const name = this.dataset.setting;
    const next = this.type === "checkbox" ? (this.checked ? 1 : 0) : this.value;
    frm.set_value(name, next);
    field.$wrapper.find("[data-unsaved]").addClass("visible");
    if (name === "enabled") {
      field.$wrapper.find("[data-toggle-label]").text(this.checked ? "Enabled" : "Disabled");
    }
    if (name === "analytics_enabled") field.$wrapper.find("[data-header-status]").toggleClass("off", !this.checked).html(`<span class="dot"></span>${this.checked ? "Enabled" : "Disabled"}`);
    if (name === "fetch_time" && this.value) {
      const parts = this.value.split(":");
      const hour = Number(parts[0]);
      const h12 = hour % 12 || 12;
      field.$wrapper.find("[data-fetch-hint]").html(`Runs daily at ${h12}:${parts[1]} ${hour >= 12 ? "PM" : "AM"} IST`);
    }
    if (name === "from_date" && this.value) {
      field.$wrapper.find("[data-date-hint]").text(`Starting from ${new Date(`${this.value}T00:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}`);
    }
    if (name === "s3_prefix") field.$wrapper.find("[data-history-prefix]").text(this.value.trim() || "vobiz-analytics/<site>");
  });
  field.$wrapper.find("[data-enabled-toggle]").on("click", function (event) {
    event.preventDefault();
    const checkbox = field.$wrapper.find('[data-setting="enabled"]')[0];
    if (!checkbox) return;
    checkbox.checked = !checkbox.checked;
    checkbox.dispatchEvent(new Event("change", { bubbles: true }));
  });
  field.$wrapper.find("[data-save-settings]").on("click", () => frm.save().then(() => {
    if (!frm.doc.analytics_enabled) frappe.set_route("vobiz-agent-analytics");
  }));
  if (frm.doc.fetch_time) {
    const parts = String(frm.doc.fetch_time).split(":");
    const hour = Number(parts[0]);
    field.$wrapper.find("[data-fetch-hint]").text(`Runs daily at ${hour % 12 || 12}:${parts[1]} ${hour >= 12 ? "PM" : "AM"} IST`);
  }
  if (frm.doc.from_date) {
    field.$wrapper.find("[data-date-hint]").text(`Starting from ${new Date(`${frm.doc.from_date}T00:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })}`);
  }
  field.$wrapper.find("[data-copy-prefix]").on("click", function () {
    const text = frm.doc.s3_prefix || `vobiz-analytics/${frappe.boot.sitename || "site"}`;
    navigator.clipboard?.writeText(text);
    const button = this;
    const old = button.innerHTML;
    button.textContent = "✓ Copied";
    setTimeout(() => { button.innerHTML = old; }, 1200);
  });
  let historyData = { entries: [], caches: [] };
  const pages = { entries: 0, caches: 0 };
  const history = field.$wrapper.find("[data-history-table]");
  const formatSize = (n) => {
    if (!n) return "\u2013";
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
    return (n / 1048576).toFixed(2) + " MB";
  };
  const day = new Intl.DateTimeFormat("en-CA", {
    timeZone: analytics_timezone, year: "numeric", month: "2-digit", day: "2-digit",
  });
  const displayTime = new Intl.DateTimeFormat("en-IN", {
    timeZone: analytics_timezone, day: "numeric", month: "short", year: "numeric",
    hour: "numeric", minute: "2-digit", second: "2-digit", hour12: true,
  });
  const fileList = (names) => {
    if (!names.length) return "0 files";
    const lines = names.map((name) =>
      `<div class="upload-key"><code>${esc(name)}</code><button type="button" data-copy-object="${esc(name)}">Copy</button></div>`
    ).join("");
    return `<details><summary>${names.length} ${names.length === 1 ? "file" : "files"}</summary>${lines}</details>`;
  };
  function render_history() {
    const filter = (name) => field.$wrapper.find(`[data-history-filter="${name}"]`).val() || "";
    const status = filter("status"), from = filter("from"), to = filter("to");
    const section = (key) => {
      const entries = historyData[key].filter((entry) => {
        const parsed = parse_timestamp(entry.timestamp);
        const date = parsed ? day.format(parsed) : "";
        return (!status || status === entry.status) && (!from || date >= from) && (!to || date <= to);
      });
      if (!entries.length) return "";
      const total = Math.ceil(entries.length / 10);
      const page = pages[key] = Math.min(pages[key], total - 1);
      const rows = entries.slice(page * 10, page * 10 + 10).map((entry) => {
        const time = parse_timestamp(entry.timestamp);
        const names = entry.objects || (entry.object ? [entry.object] : []);
        const detail = entry.error || entry.details || "";
        const failed = entry.status !== "Success";
        return `<tr><td>${time ? esc(displayTime.format(time)) + " IST" : "\u2013"}</td>
          <td><span class="history-status ${failed ? "failed" : ""}"><span class="dot"></span>${esc(entry.status)}</span></td>
          <td class="object">${fileList(names)}</td><td class="size">${esc(formatSize(entry.size_bytes))}</td>
          <td class="object">${esc(detail)}${failed && entry.object && !names.length ? "<br>" + esc(entry.object) : ""}</td></tr>`;
      }).join("");
      const nav = total > 1 ? `<div class="history-pagination">
        <button type="button" data-group="${key}" data-step="-1" ${page === 0 ? "disabled" : ""}>Previous</button>
        <span>Page ${page+1} of ${total}</span>
        <button type="button" data-group="${key}" data-step="1" ${page+1 === total ? "disabled" : ""}>Next</button></div>` : "";
      const table = `<table><thead><tr><th>Time</th><th>Status</th><th>Files</th><th class="size">Size</th><th>Details</th></tr></thead><tbody>${rows}</tbody></table>${nav}`;
      return key === "entries" ? table : `<details class="history-caches" ${history.find(".history-caches").prop("open") ? "open" : ""}>
        <summary>Individual report caches (${entries.length})</summary>${table}</details>`;
    };
    history.html(section("entries") + section("caches") || '<div class="empty">No uploads match these filters.</div>');
  }
  history.on("click", "[data-step]", function () {
    pages[this.dataset.group] += Number(this.dataset.step);
    render_history();
  });
  history.on("click", "[data-copy-object]", function () {
    frappe.utils.copy_to_clipboard(this.dataset.copyObject);
  });
  // The Desk script may update before all workers return structured history.
  function historyGroups(message) {
    const caches = [...(message.caches || [])];
    const entries = (message.entries || []).map((entry) => {
      if (entry.objects || entry.status !== "Success") return entry;
      const [snapshot, ...items] = String(entry.object || "").split(" + ");
      const bundle = snapshot.replace("/analytics_snapshot_", "/reports/analytics_reports_");
      if (bundle === snapshot || !items.length) return entry;
      const extras = items.filter((name) => name !== bundle);
      for (const object of extras) {
        caches.push({ object, objects: [object], status: "Success", details: "Separate report upload" });
      }
      const objects = items.includes(bundle) ? [snapshot, bundle] : [snapshot];
      return { ...entry, objects, size_bytes: extras.length ? null : entry.size_bytes,
        details: objects.length === 2 ? "Snapshot and combined report" : "Snapshot only" };
    });
    return { entries, caches };
  }
  let requestId = 0;
  const load_history = async () => {
    const id = ++requestId;
    history.html('<div class="empty">Loading S3 upload history...</div>');
    try {
      const { message } = await frappe.call({ method: "vobiz_analytics.snapshot.get_upload_history", args: { limit: 50 } });
      if (id !== requestId) return;
      field.$wrapper.find("[data-history-prefix]").text(message.prefix || prefix);
      historyData = historyGroups(message);
      pages.entries = pages.caches = 0;
      render_history();
    } catch (e) {
      if (id === requestId) history.html('<div class="empty" style="color:#bf2600">Unable to load S3 upload history.</div>');
    }
  };
  field.$wrapper.find("[data-refresh-history]").on("click", load_history);
  field.$wrapper.find("[data-history-filter]").on("change", () => {
    pages.entries = pages.caches = 0;
    render_history();
  });
  load_history();
}
