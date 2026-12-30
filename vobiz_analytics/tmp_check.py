import frappe
from .api import options

def run():
    frappe.set_user('Administrator')
    for role in ['', 'System Manager', 'Team Manager', 'Team Leader', 'Agent', 'Vobiz Agent', 'Repeat TL', 'Repeat Agent']:
        try:
            o=options(role=role)
            print(role or '(default)', 'OK', o.get('roles'), 'current=',o.get('current_role'),'selected=',o.get('selected_role'))
        except Exception as e:
            print(role or '(default)', 'ERR', type(e).__name__, str(e))
