// Keep all rules and team assignments in the versioned Settings document.
frappe.ui.form.on("SRIAAS Role Permission Settings", {
  setup(frm) {
    // This bench supplies a DOM wrapper. The existing settings form calls its jQuery addClass method.
    if (frm.wrapper && !frm.wrapper.addClass && frm.$wrapper)
      frm.wrapper.addClass = (...args) => frm.$wrapper.addClass(...args);
  },
  async refresh(frm) {
    const allowed =
      frappe.session.user === "Administrator" ||
      frappe.user.has_role(["Admin", "Administrator"]);
    frm.toggle_display("custom_vobiz_analytics_tab", allowed);
    const host = frm.fields_dict.custom_vobiz_analytics_controls?.$wrapper;
    if (!host || !allowed) return;
    host.empty();
    const shell = $('<div class="mt-3 mb-4"></div>').appendTo(host);
    const { message: data } = await frappe.call({
      method: "vobiz_analytics.roles.editor",
    });
    if (!host[0].contains(shell[0])) return;
    const policy = data.policy;
    const write = () =>
      frm.set_value("custom_vobiz_analytics_policy", JSON.stringify(policy));
    if (!document.getElementById("va-permissions-style")) {
      $("<link>", {
        id: "va-permissions-style",
        rel: "stylesheet",
        href: "/assets/vobiz_analytics/role_permissions.css?v=3",
      }).appendTo(document.head);
    }
    const table = (labels, container, matrix = false) => {
      const el = $("<table>")
        .attr("aria-label", container.find("h4").text())
        .appendTo(container);
      const head = $("<tr>").appendTo($("<thead>").appendTo(el));
      for (const label of labels) {
        const th = $("<th>", { scope: "col" }).appendTo(head);
        if (matrix && !["Role", "Data scope"].includes(label)) {
          const [first, last] = label.split(" ");
          th.append(first, $("<br>"), last);
        } else th.text(label);
      }
      return $("<tbody>").appendTo(el);
    };
    const descriptions = {
      Administrator: "Full policy control",
      "System Manager": "System-wide access",
      "Team Manager": "Multi-team oversight",
      "Team Leader": "Direct team lead",
      "Repeat TL": "Repeat queue lead",
      "Vobiz Agent": "Individual contributor",
      "Repeat Agent": "Repeat queue agent",
    };
    const icon = (name) =>
      $("<span>", {
        class: "va-symbol va-" + name,
        "aria-hidden": "true",
      });
    const matrix = $(
      '<section class="va-policy-card va-role-matrix">'
    ).appendTo(shell);
    const header = $("<header>").appendTo(matrix);
    const title = $('<div class="va-title">').appendTo(header);
    $("<h4>").text("Role Permissions Matrix").appendTo(title);
    $('<span class="va-privacy">')
      .attr(
        "title",
        "Analytics enforces role and number visibility rules. The site-wide Customer Number Privacy switch is separate."
      )
      .append(icon("lock"), "Privacy rules active")
      .appendTo(title);
    $("<p>")
      .text(
        "Administrator includes Admin. Only this level can manage the policy. Vobiz Analytics System Manager uses the System Manager row. Pipeline, department and number privacy rules still apply."
      )
      .appendTo(header);

    const labels = [
      "Role",
      "View analytics",
      "Data scope",
      "Call details",
      "Play recordings",
      "Unmasked numbers",
      "Export analytics",
      "Manage permissions",
    ];
    const rows = table(labels, matrix, true);
    for (const role of data.roles) {
      const tr = $("<tr>").appendTo(rows),
        rule = policy.rules[role],
        admin = role === "Administrator",
        inputs = {};
      const roleCell = $('<div class="va-role">').appendTo(
        $("<th>", { scope: "row" }).appendTo(tr)
      );
      if (admin) tr.addClass("va-admin");
      $('<span class="va-avatar">')
        .append(icon(admin ? "shield" : "user-check"))
        .appendTo(roleCell);
      const caption = $("<div>").appendTo(roleCell);
      const name = $('<span class="va-name">').text(role).appendTo(caption);
      if (admin) name.append(icon("lock"));
      $("<small>")
        .text(descriptions[role] || "")
        .appendTo(caption);
      let column = 1;
      const cell = () =>
        $("<td>", { "data-label": labels[column++] }).appendTo(tr);
      const box = (k, locked = false) => {
        const field = cell();
        inputs[k] = $('<input type="checkbox" role="switch">')
          .attr("aria-label", role + " " + field.attr("data-label"))
          .prop("checked", rule[k])
          .prop("disabled", locked)
          .appendTo(field)
          .on("change", function () {
            rule[k] = this.checked;
            if (!rule.view) rule.details = rule.export = false;
            if (!rule.details) rule.recordings = rule.numbers = false;
            sync();
            write();
          });
      };
      const sync = () => {
        for (const k of ["details", "recordings", "numbers", "export"]) {
          inputs[k]
            .prop("checked", rule[k])
            .prop(
              "disabled",
              !rule.view ||
                (admin && k === "details") ||
                (!rule.details && ["numbers", "recordings"].includes(k))
            );
        }
      };
      box("view", admin);
      const scope = $("<select>")
        .attr("aria-label", role + " scope")
        .appendTo(cell());
      for (const opt of data.scopes[role]) scope[0].add(new Option(opt, opt));
      scope
        .val(rule.scope)
        .prop("disabled", data.scopes[role].length === 1)
        .on("change", function () {
          rule.scope = this.value;
          write();
        });
      box("details");
      box("recordings");
      box("numbers");
      box("export");
      sync();
      $('<span class="va-manage">')
        .text(admin ? "Yes" : "No")
        .appendTo(cell());
    }
    const teams = $(
      '<section class="va-policy-card va-managed-teams">'
    ).appendTo(shell);
    const teamHeader = $("<header>").appendTo(teams);
    const intro = $("<div>").appendTo(teamHeader);
    $("<h4>").text("Managed Teams").appendTo(intro);
    $("<p>")
      .text(
        "Choose a manager and leader for each team. Team default follows the lead on the Team record. Unassigned clears the leader for analytics only."
      )
      .appendTo(intro);
    const filters = $('<div class="va-team-filters">').appendTo(teamHeader);
    const search = $(
      '<input type="search" placeholder="Search team or lead email..." aria-label="Search team or lead email">'
    ).appendTo(
      $('<div class="va-team-search">').append(icon("search")).appendTo(filters)
    );
    const status = $('<select aria-label="Team leader status">').appendTo(
      filters
    );
    for (const label of [
      "All Statuses",
      "Available",
      "Unavailable",
      "Unassigned",
    ])
      status[0].add(new Option(label, label === "All Statuses" ? "" : label));

    policy.leaders ??= {};
    const teamRows = table(["Team", "Team Manager", "Team Leader"], teams);
    const empty = $('<div class="va-team-empty" role="status" hidden>')
      .text("No teams match your search and status filter.")
      .appendTo(teams);
    const applyFilters = () => {
      const query = search.val().trim().toLowerCase();
      const selected = status.val();
      let visible = 0;
      for (const row of teamRows[0].rows) {
        row.hidden =
          !row.dataset.search.includes(query) ||
          (selected !== "" && row.dataset.status !== selected);
        if (!row.hidden) visible++;
      }
      empty.prop("hidden", visible !== 0);
    };
    search.on("input", applyFilters);
    status.on("change", applyFilters);

    const eligibleLeads = new Set(data.leaders.map((person) => person.user));
    const showLeader = (tr, team, field) => {
      const useDefault = policy.leaders[team] === undefined;
      const uid = useDefault ? data.team_leads[team] : policy.leaders[team];
      const state = !uid
        ? "Unassigned"
        : eligibleLeads.has(uid)
        ? "Available"
        : "Unavailable";
      tr[0].dataset.search = [team, uid].join(" ").toLowerCase();
      tr[0].dataset.status = state;
      field.attr(
        "title",
        [uid, state, "Choose team leader"].filter(Boolean).join(" - ")
      );
      const display = field.find(".va-leader-display").empty();
      if (useDefault) $("<span>").text("Team default").appendTo(display);
      if (uid) $('<span class="va-lead-email">').text(uid).appendTo(display);
      $('<span class="va-lead-status">').text(state).appendTo(display);
    };
    const addAssignment = (tr, team, isLeader) => {
      const people = isLeader ? data.leaders : data.managers;
      const roleLabel = (person) =>
        isLeader ? " [" + person.roles.join(" / ") + "]" : "";
      const assignments = isLeader ? policy.leaders : policy.managers;
      const cell = $("<td>")
        .attr("data-label", isLeader ? "Team Leader" : "Team Manager")
        .appendTo(tr);
      const field = isLeader
        ? $('<div class="va-leader-field">').appendTo(cell)
        : cell;
      if (isLeader)
        $('<div class="va-leader-display" aria-hidden="true">').appendTo(field);
      const select = $("<select>")
        .attr("aria-label", team + (isLeader ? " leader" : " manager"))
        .appendTo(field)[0];
      select.add(new Option("Unassigned", ""));
      if (isLeader) {
        const uid = data.team_leads[team];
        const person = people.find((p) => p.user === uid);
        const label = person
          ? (person.full_name || uid) + roleLabel(person)
          : uid
          ? uid + " (unavailable)"
          : "no lead";
        select.add(new Option("Team default - " + label, "__default__"), 0);
      }
      for (const person of people) {
        const name =
          person.full_name && person.full_name !== person.user
            ? person.full_name + " (" + person.user + ")"
            : person.user;
        select.add(new Option(name + roleLabel(person), person.user));
      }
      const current = assignments[team];
      if (current && !people.some((person) => person.user === current))
        select.add(new Option("Unavailable (" + current + ")", current));
      select.value =
        isLeader && current === undefined ? "__default__" : current || "";
      if (isLeader) showLeader(tr, team, field);
      select.onchange = () => {
        if (isLeader && select.value === "__default__")
          delete assignments[team];
        else if (select.value) assignments[team] = select.value;
        else if (isLeader) assignments[team] = null;
        else delete assignments[team];
        if (isLeader) {
          showLeader(tr, team, field);
          applyFilters();
        }
        write();
      };
    };
    for (const team of new Set([
      ...data.teams,
      ...Object.keys(policy.managers),
      ...Object.keys(policy.leaders),
    ])) {
      const tr = $("<tr>").appendTo(teamRows);
      const teamName = $('<div class="va-team-name">').appendTo(
        $('<th scope="row">').appendTo(tr)
      );
      $('<span aria-hidden="true">')
        .text(
          team
            .replace(/^Team +/i, "")
            .charAt(0)
            .toUpperCase()
        )
        .appendTo(teamName);
      $("<span>")
        .text(team + (data.teams.includes(team) ? "" : " (inactive)"))
        .appendTo(teamName);
      addAssignment(tr, team, false);
      addAssignment(tr, team, true);
    }
  },
});
