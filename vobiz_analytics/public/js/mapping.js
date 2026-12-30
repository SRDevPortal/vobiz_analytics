frappe.ui.form.on("Vobiz User Mapping", {
  refresh(frm) {
    const doc = frm.doc;
    const company =
      frappe.defaults.get_user_default("Company") ||
      frappe.defaults.get_default("company");
    const month = frappe.datetime.get_today().slice(0, 7) + "-01";
    const editor =
      frappe.session.user === "Administrator" ||
      frappe.user.has_role("System Manager");
    if (frm.is_new()) {
      frm.toggle_enable(
        ["custom_monthly_target", "custom_order_target", "custom_order_target_enabled"],
        Boolean(editor && company)
      );
      return;
    }

    // Save both targets together. Saving the entire mapping can also change live call state.
    const wrapper = frm.fields_dict.custom_target_editor.$wrapper.empty();
    const history = JSON.parse(doc.custom_target_history || "{}");
    const active =
      doc.custom_target_company === company &&
      doc.custom_target_month === month;
    const configured =
      history._set ||
      (doc.custom_order_target_enabled ? ["amount", "orders"] : ["amount"]);
    const saved = history[month.slice(0, 7) + "|" + company];
    const current = active
      ? configured.includes("amount")
        ? doc.custom_monthly_target
        : null
      : typeof saved === "number"
      ? saved
      : saved?.amount;
    const orders = active
      ? configured.includes("orders")
        ? doc.custom_order_target
        : null
      : saved?.orders;
    const editable =
      editor && company && doc.enabled && frm.perm.some((p) => p.write);
    const group = $('<div class="form-group"></div>').appendTo(wrapper);
    const line = $('<div class="d-flex align-items-end flex-wrap"></div>')
      .css("gap", "12px")
      .appendTo(group);
    const targetInput = (id, label, step, max, value) => {
      const container = $("<div>")
        .css({ flex: "1 1 170px", maxWidth: "300px" })
        .appendTo(line);
      $('<label class="control-label">')
        .attr("for", id)
        .text(label)
        .appendTo(container);
      return $(
        '<input type="number" min="0" class="form-control" aria-describedby="va-agent-period">'
      )
        .attr({ id, step, max, placeholder: __("Not set") })
        .val(value ?? "")
        .prop("disabled", !editable)
        .appendTo(container);
    };
    const input = targetInput(
      "va-agent-goal",
      __("Amount Target"),
      "0.01",
      500000,
      current
    );
    input.attr("min", 350000).attr("placeholder", __("3,50,000–5,00,000"));
    const orderInput = targetInput(
      "va-order-goal",
      __("Order Target"),
      "1",
      2147483647,
      orders
    );
    if (orders == null) orderInput.parent().hide();
    if (!doc.enabled) return;
    frm.add_custom_button(__("Agent Analytics"), () => {
      frappe.route_options = {
        agent: doc.user,
        view: "targets",
        company,
        month,
        target_period: "Daily",
      };
      frappe.set_route("vobiz-agent-analytics");
    });
    if (!editable) return;

    const save = $(
      '<button type="button" class="btn btn-primary btn-sm"></button>'
    )
      .text(__("Save targets"))
      .appendTo(line);
    input.add(orderInput).on("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        save.trigger("click");
      }
    });
    save.on("click", async () => {
      if (
        !input[0].reportValidity() ||
        !orderInput[0].reportValidity() ||
        save.prop("disabled")
      )
        return;
      if (!input.val() && !orderInput.val()) {
        frappe.msgprint(
          __(
            "Enter a target or use Agent Analytics to clear both for this month."
          )
        );
        return;
      }
      save.prop("disabled", true);
      try {
        await frappe.call({
          method: "vobiz_analytics.targets.save_target",
          args: {
            mapping: doc.name,
            company,
            month,
            value: input.val() || "unset",
            order_value: orderInput.val() || "unset",
            expected_orders: orders ?? "unset",
            order_enabled: orders != null ? 1 : 0,
            expected_order_enabled: orders != null ? 1 : 0,
            expected: current ?? "unset",
          },
          freeze: true,
        });
        frappe.show_alert({
          message: __("Monthly targets updated"),
          indicator: "green",
        });
        if (frm.doc === doc) await frm.reload_doc();
      } finally {
        save.prop("disabled", false);
      }
    });
  },
});
