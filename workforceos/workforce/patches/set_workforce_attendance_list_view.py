# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

import json

import frappe

LIST_VIEW_FIELDS = [
	{"label": "Employee Name", "fieldname": "employee_name"},
	{"label": "Attendance Date", "fieldname": "attendance_date"},
	{"label": "In Time", "fieldname": "in_time"},
	{"label": "Out Time", "fieldname": "out_time"},
]


def execute() -> None:
	"""Show employee, name, date, punch times, and the attendance ID in the list."""
	backfill_employee_names()
	set_list_view_settings()


def backfill_employee_names() -> None:
	if not frappe.db.has_column("Workforce Attendance", "employee_name"):
		return

	attendance_rows = frappe.get_all(
		"Workforce Attendance",
		filters={"employee": ["is", "set"]},
		fields=["name", "employee", "employee_name"],
	)
	employee_names = {
		row.name: row.employee_name
		for row in frappe.get_all("Workforce Employee", fields=["name", "employee_name"])
	}

	for row in attendance_rows:
		employee_name = employee_names.get(row.employee)
		if employee_name and row.employee_name != employee_name:
			frappe.db.set_value(
				"Workforce Attendance",
				row.name,
				"employee_name",
				employee_name,
				update_modified=False,
			)


def set_list_view_settings() -> None:
	fields = json.dumps(LIST_VIEW_FIELDS)
	if frappe.db.exists("List View Settings", "Workforce Attendance"):
		frappe.db.set_value(
			"List View Settings",
			"Workforce Attendance",
			{"total_fields": "10", "fields": fields},
			update_modified=False,
		)
		return

	frappe.get_doc(
		{
			"doctype": "List View Settings",
			"name": "Workforce Attendance",
			"total_fields": "10",
			"fields": fields,
		}
	).insert(ignore_permissions=True)
