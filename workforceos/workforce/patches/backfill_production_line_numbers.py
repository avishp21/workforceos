# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

import frappe

from workforceos.workforce.doctype.production_line.production_line import line_sort_number


def execute() -> None:
	"""Fill line numbers so existing lines sort as Line 8, then Line 16."""
	if not frappe.db.exists("DocType", "Production Line"):
		return
	if not frappe.db.has_column("Production Line", "line_number"):
		return

	for line in frappe.get_all("Production Line", fields=["name", "line_name", "line_code"]):
		frappe.db.set_value(
			"Production Line",
			line.name,
			"line_number",
			line_sort_number(line.line_name or line.line_code or line.name),
			update_modified=False,
		)

	frappe.db.commit()
