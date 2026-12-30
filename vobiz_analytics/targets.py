"""Only explicit mapping edits write data. Both targets are stored per company and month."""

import json
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

import frappe

from . import roles
from .install import MAPPING

COLUMNS = [
    "custom_target_company",
    "custom_target_month",
    "custom_monthly_target",
    "custom_order_target",
    "custom_order_target_enabled",
    "custom_target_history",
]


def can_edit():
    return (
        frappe.session.user == "Administrator" or "System Manager" in frappe.get_roles()
    ) and frappe.has_permission(MAPPING, "write")


def amount(value):
    try:
        number = Decimal(str(value))
        if (
            not number.is_finite()
            or number < 0
            or number > 999999999999
            or number != number.quantize(Decimal("0.01"))
        ):
            raise ValueError
    except (InvalidOperation, ValueError, TypeError):
        frappe.throw("Enter a non-negative monthly target with up to two decimal places.")
    return float(number)


def key(company, month):
    return str(month)[:7] + "|" + company


def history(row):
    raw = row.get("custom_target_history") if row else None
    return json.loads(raw) if raw else {}


def orders(value):
    try:
        number = Decimal(str(value))
        if (
            not number.is_finite()
            or not 0 <= number <= 2147483647
            or number != number.to_integral_value()
        ):
            raise ValueError
    except (InvalidOperation, ValueError, TypeError):
        frappe.throw("Enter a whole number of orders from 0 to 2,147,483,647.")
    return int(number)


def read_pair(row, company, month):
    if not row:
        return None, None
    saved = history(row)
    if (
        row.get("custom_target_company") == company
        and str(row.get("custom_target_month"))[:7] == str(month)[:7]
    ):
        # Numeric fields default to zero in Frappe. Keep explicit zero distinct from a blank.
        configured = saved.get("_set", ["amount"])
        enabled = row.get("custom_order_target_enabled")
        if (enabled is None and row.get("custom_order_target")) or enabled:
            configured = list(dict.fromkeys([*configured, "orders"]))
        return (
            float(row.get("custom_monthly_target") or 0) if "amount" in configured else None,
            int(row.get("custom_order_target") or 0) if "orders" in configured else None,
        )
    entry = saved.get(key(company, month))
    if isinstance(entry, dict):
        return entry.get("amount"), entry.get("orders") if entry.get("orders_enabled", entry.get("orders") is not None) else None
    return entry, None  # Legacy history stored only the amount.


def period_pair(row, company, start, end):
    """Sum each month's share of the inclusive range, keeping unset measures distinct from zero."""
    totals = [None, None]
    while start <= end:
        days = monthrange(start.year, start.month)[1]
        through = min(start.replace(day=days), end)
        selected = (through - start).days + 1
        for i, goal in enumerate(read_pair(row, company, start)):
            if goal is not None:
                totals[i] = (totals[i] or 0) + goal * selected / days
        start = through + timedelta(days=1)
    return tuple(totals)


def read(row, company, month):
    return read_pair(row, company, month)[0]


def changes(previous, company, month, value, clear=False, order_value=None, order_enabled=None):
    try:
        month = date.fromisoformat(str(month))
    except ValueError:
        frappe.throw("Choose a valid target month.")
    if not isinstance(company, str) or not company or month.day != 1:
        frappe.throw("Choose the first day of a month and a permitted company.")
    if not frappe.get_list("Company", filters={"name": company}, fields=["name"], limit_page_length=1):
        frappe.throw("Choose a permitted company.", frappe.PermissionError)
    frappe.has_permission("Company", "read", doc=company, throw=True)

    saved = history(previous)
    old_company = previous.get("custom_target_company") if previous else None
    old_month = previous.get("custom_target_month") if previous else None
    if old_company and old_month:
        money, count = read_pair(previous, old_company, old_month)
        saved[key(old_company, old_month)] = {
            "amount": money,
            "orders": previous.get("custom_order_target") if previous.get("custom_order_target_enabled") else count,
            "orders_enabled": bool(previous.get("custom_order_target_enabled")),
        }
    saved.pop("_set", None)
    saved.pop(key(company, month), None)

    if clear:
        if old_company and old_month and key(company, month) != key(old_company, old_month):
            company, month = old_company, old_month
            money, count = read_pair(previous, company, month)
            saved.pop(key(company, month), None)
        else:
            company = month = money = count = None
    else:
        money = None if value == "unset" else amount(value)
        # Old amount-only clients must preserve an existing order target.
        if order_value is None:
            previous_enabled = previous.get("custom_order_target_enabled") if previous else None
            order_enabled = bool(previous_enabled if previous_enabled is not None else previous and previous.get("custom_order_target"))
            count = previous.get("custom_order_target") if previous and order_enabled else None
        else:
            count = None if order_value == "unset" else orders(order_value)
        if order_enabled is None:
            order_enabled = count is not None
        if money is None and count is None:
            frappe.throw("Enter an amount or an order target.")

    if count is not None and (money is None or count == 0):
        saved["_set"] = ["orders"] if money is None else ["amount", "orders"]
    return dict(
        custom_target_company=company,
        custom_target_month=month,
        custom_monthly_target=money or 0,
        custom_order_target=count or 0,
        custom_order_target_enabled=int(bool(order_enabled and count is not None)),
        custom_target_history=json.dumps(saved, sort_keys=True) if saved else None,
    )


def validate_mapping(doc, method=None):
    old = doc.get_doc_before_save()
    doc.custom_target_history = old.get("custom_target_history") if old else None
    if not any(doc.has_value_changed(k) for k in COLUMNS[:-1]) and old:
        return
    company, month, value, count, enabled = [doc.get(k) for k in COLUMNS[:-1]]
    if not company and not month and not value and not count and not enabled:
        # Blank values can arrive as empty strings on an unrelated mapping edit.
        if old:
            doc.update({k: old.get(k) for k in COLUMNS})
        return
    if not can_edit():
        frappe.throw("Only a System Manager may change monthly targets.", frappe.PermissionError)
    default_company = frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default(
        "company"
    )
    if not default_company:
        frappe.throw("Set a default company or use Agent Analytics in Vobiz Analytics.")
    current_month = frappe.utils.today()[:7] + "-01"
    if (company and company != default_company) or (month and str(month) != current_month):
        frappe.throw("Refresh the form to edit this month’s target. Use Agent Analytics for other periods.")
    previous = read_pair(old, default_company, current_month)
    money = value or (0 if previous[0] is not None else "unset")
    qty = count or (0 if previous[1] is not None else "unset")
    doc.update(changes(old, default_company, current_month, money, order_value=qty, order_enabled=bool(enabled)))


@frappe.whitelist(methods=["POST"])
def save_target(
    mapping, company, month, value, expected, clear=0, order_value=None, expected_orders=None, order_enabled=None, expected_order_enabled=None
):
    if not can_edit() or not all(isinstance(x, str) and x for x in (mapping, company, month)):
        frappe.throw("Target editing is restricted to System Managers.", frappe.PermissionError)
    access = roles.resolve()
    if access.current not in (roles.ADMIN, roles.SYSTEM):
        roles.deny()
    frappe.has_permission(MAPPING, "write", doc=mapping, throw=True)
    frappe.has_permission(MAPPING, "read", doc=mapping, throw=True)
    row = frappe.db.get_value(
        MAPPING, mapping, COLUMNS + ["enabled", "user"], as_dict=True, for_update=True
    )
    if not row or not row.enabled:
        frappe.throw("Choose an enabled mapping.")
    if (access.dimensions and row.user not in access.mappings) or (access.users is not None and row.user not in access.users):
        roles.deny()
    before, prior_orders = read_pair(row, company, month)
    prior_enabled = bool(row.get("custom_order_target_enabled"))
    expected_value = None if expected in ("", "unset", None) else amount(expected)
    expected_count = None if expected_orders in ("", "unset", None) else orders(expected_orders)
    expected_enabled = None if expected_order_enabled in ("", "unset", None) else bool(int(expected_order_enabled))
    clearing = str(clear) == "1"
    if before != expected_value or (
        (order_value is not None or clearing) and prior_orders != expected_count
    ) or (
        order_enabled is not None and expected_enabled is not None and prior_enabled != expected_enabled
    ):
        frappe.throw("Targets changed while the editor was open. Refresh and try again.")
    fields = changes(row, company, month, value, clear=clearing, order_value=order_value, order_enabled=order_enabled in (True, "1", 1, "true"))
    # Only change target columns. The mapping controller can otherwise alter live call state.
    frappe.db.set_value(MAPPING, mapping, fields)
    frappe.clear_document_cache(MAPPING, mapping)
    money, count = read_pair(fields, company, month)
    return {"target": money, "order_target": count}
