# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

import json

import frappe

LIST_VIEW_FIELDS = [
	{"label": "Customer Part Number", "fieldname": "customer_part_number"},
	{"label": "Item Name", "fieldname": "item_name"},
]


def execute() -> None:
	"""Show item code, customer part number, item name, and the generated ID."""
	fields = json.dumps(LIST_VIEW_FIELDS)
	if frappe.db.exists("List View Settings", "Item Master"):
		frappe.db.set_value(
			"List View Settings",
			"Item Master",
			{"total_fields": "10", "fields": fields},
			update_modified=False,
		)
		return

	frappe.get_doc(
		{
			"doctype": "List View Settings",
			"name": "Item Master",
			"total_fields": "10",
			"fields": fields,
		}
	).insert(ignore_permissions=True)
