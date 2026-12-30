import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

MAPPING = "Vobiz User Mapping"
FIELDS = [
    dict(
        fieldname="custom_analytics_section",
        fieldtype="Section Break",
        label="Monthly targets",
        insert_after="notes",
    ),
    dict(
        fieldname="custom_target_company",
        fieldtype="Link",
        options="Company",
        label="Target Company",
        hidden=1,
        print_hide=1,
        insert_after="custom_analytics_section",
    ),
    dict(
        fieldname="custom_target_month",
        fieldtype="Date",
        label="Target Month",
        hidden=1,
        print_hide=1,
        insert_after="custom_target_company",
    ),
    dict(
        fieldname="custom_monthly_target",
        fieldtype="Currency",
        label="Amount Target",
        precision="2",
        insert_after="custom_target_month",
        non_negative=1,
        depends_on="eval:doc.__islocal",
        description="Sales target for the current month and default company.",
    ),
    dict(
        fieldname="custom_order_target",
        fieldtype="Int",
        label="Order Target",
        insert_after="custom_monthly_target",
        non_negative=1,
        depends_on="eval:doc.custom_order_target_enabled",
        description="Each completed order or appointment counts once toward the monthly target.",
    ),
    dict(
        fieldname="custom_order_target_enabled",
        fieldtype="Check",
        label="Enable Order Target",
        insert_after="custom_order_target",
        description="Include order-count achievement in this agent's target calculation.",
    ),
    dict(
        fieldname="custom_target_editor",
        fieldtype="HTML",
        label="Agent target editor",
        insert_after="custom_order_target",
        depends_on="eval:!doc.__islocal",
        print_hide=1,
    ),
    dict(
        fieldname="custom_target_history",
        fieldtype="Long Text",
        label="Previous monthly targets",
        insert_after="custom_target_editor",
        hidden=1,
        read_only=1,
        print_hide=1,
        report_hide=1,
    ),
]


def preflight():
    missing = {
        "vobiz_click_to_call",
        "vobiz_ai",
        "sriaas_clinic",
        "shipment_tracking",
        "sriaas_role_permissions",
        "privacy_shield",
    } - set(frappe.get_installed_apps())
    if missing:
        frappe.throw("Missing local apps: " + ", ".join(sorted(missing)))
    if frappe.db.db_type != "mariadb" or not frappe.db.exists("Page", "vobiz-agent-analytics"):
        frappe.throw("Vobiz Analytics requires MariaDB and the Vobiz Agent Analytics Desk page.")
    meta = frappe.get_meta(MAPPING, cached=False)
    for field in FIELDS:
        current = meta.get_field(field["fieldname"])
        if current and (
            current.fieldtype != field["fieldtype"] or current.get("module") != "Vobiz Analytics"
        ):
            frappe.throw(
                "A conflicting field already exists on Vobiz User Mapping: " + field["fieldname"]
            )


def ensure_fields():
    preflight()
    ensure_access_fields()
    ensure_workspace_shortcut()
    from .snapshot import sync_schedule

    sync_schedule()
    create_custom_fields(
        {
            MAPPING: [
                dict(f, module="Vobiz Analytics", search_index=0, unique=0, no_copy=1) for f in FIELDS
            ]
        },
        update=True,
    )


def ensure_workspace_shortcut():
    """Keep the original Settings tile and add a separate analytics tile."""
    if not frappe.db.exists("Workspace", "Vobiz Click To Call"):
        return
    if not frappe.db.exists("DocType", "Vobiz Analytics Settings"):
        return
    original = frappe.db.get_value(
        "Workspace Shortcut",
        {"parent": "Vobiz Click To Call", "label": "Settings"},
        ["name", "link_to"],
        as_dict=True,
    )
    if original and original.link_to == "Vobiz Analytics Settings":
        frappe.db.set_value(
            "Workspace Shortcut", original.name, "link_to", "Vobiz Settings", update_modified=False
        )
    analytics = frappe.db.get_value(
        "Workspace Shortcut",
        {"parent": "Vobiz Click To Call", "label": "Analytics Settings"},
        "name",
    )
    if not analytics:
        last_idx = frappe.db.get_value(
            "Workspace Shortcut", {"parent": "Vobiz Click To Call"}, "max(idx)"
        ) or 0
        frappe.get_doc(
            {
                "doctype": "Workspace Shortcut",
                "parent": "Vobiz Click To Call",
                "parenttype": "Workspace",
                "parentfield": "shortcuts",
                "idx": int(last_idx) + 1,
                "type": "DocType",
                "label": "Analytics Settings",
                "link_to": "Vobiz Analytics Settings",
                "doc_view": "",
            }
        ).insert(ignore_permissions=True)
    workspace = frappe.get_doc("Workspace", "Vobiz Click To Call")
    try:
        content = frappe.parse_json(workspace.content or "[]")
    except (TypeError, ValueError):
        content = []
    if not any(
        row.get("type") == "shortcut"
        and row.get("data", {}).get("shortcut_name") == "Analytics Settings"
        for row in content
    ):
        content.append(
            {
                "id": "vctc_analytics_settings",
                "type": "shortcut",
                "data": {"shortcut_name": "Analytics Settings", "col": 3},
            }
        )
        frappe.db.set_value(
            "Workspace", "Vobiz Click To Call", "content", frappe.as_json(content), update_modified=False
        )


def ensure_access_fields():
    from .roles import SETTINGS, FIELD, TM, REPEAT_TL, REPEAT, AGENT, TL, ANALYTICS_MANAGER, TEAM_HISTORY

    if not frappe.db.exists("DocType", SETTINGS):
        frappe.throw("Install SRIAAS Role Permissions before Vobiz Analytics.")
    fields = [
        dict(
            fieldname="custom_vobiz_analytics_tab",
            fieldtype="Tab Break",
            label="Vobiz Analytics",
            insert_after="privacy_display_example",
        ),
        dict(
            fieldname="custom_vobiz_analytics_controls",
            fieldtype="HTML",
            label="Analytics permissions",
            insert_after="custom_vobiz_analytics_tab",
        ),
        dict(
            fieldname=FIELD,
            fieldtype="Long Text",
            label="Vobiz Analytics access policy",
            hidden=1,
            print_hide=1,
            report_hide=1,
            insert_after="custom_vobiz_analytics_controls",
        ),
    ]
    for field in fields:
        existing = frappe.get_meta(SETTINGS).get_field(field["fieldname"])
        if existing and (
            existing.get("module") != "Vobiz Analytics" or existing.fieldtype != field["fieldtype"]
        ):
            frappe.throw("Conflicting analytics permission field.")
    create_custom_fields(
        {
            SETTINGS: [
                dict(row, module="Vobiz Analytics", search_index=0, unique=0, no_copy=1) for row in fields
            ]
        },
        update=False,
    )
    # Create missing role definitions only. Never assign them to an account.
    for name in (TM, TL, REPEAT_TL, AGENT, REPEAT, ANALYTICS_MANAGER, TEAM_HISTORY):
        if not frappe.db.exists("Role", name):
            frappe.get_doc(dict(doctype="Role", role_name=name, desk_access=1)).insert()
