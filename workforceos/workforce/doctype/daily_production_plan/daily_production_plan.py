# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr

from workforceos.workforce.doctype.production_line.production_line import production_line_query

PLAN_STATUSES = ("Draft", "Planned", "Generated", "Completed")


class DailyProductionPlan(Document):
	"""Plant-level daily production plan that generates Daily Line Plans."""

	def validate(self) -> None:
		self.validate_status()
		self.validate_production_requirements()

	def validate_status(self) -> None:
		if self.status not in PLAN_STATUSES:
			frappe.throw(_("Status must be one of: {0}").format(", ".join(PLAN_STATUSES)))

	def validate_production_requirements(self) -> None:
		if not self.production_requirements:
			frappe.throw(_("At least one production requirement is required"))

		for row in self.production_requirements:
			if not row.production_line:
				frappe.throw(_("Production Line is required on all requirement rows"))
			if not row.required_manpower or row.required_manpower <= 0:
				frappe.throw(
					_("Required Manpower must be greater than zero for all requirement rows")
				)
			self.validate_customer_line_workstation(row)

	def validate_customer_line_workstation(self, row) -> None:
		"""Keep a selected customer on a line and workstation from that customer's mapping."""
		if not row.customer:
			self.validate_workstation_on_line(row.workstation, row.production_line)
			return

		mapped_lines = _mapped_lines_for_customer(row.customer)
		if row.production_line not in mapped_lines:
			frappe.throw(
				_("Production Line {0} is not mapped for Customer {1}").format(
					row.production_line, row.customer
				)
			)

		if not row.workstation:
			return

		if not _customer_has_workstation(row.customer, row.production_line, row.workstation):
			frappe.throw(
				_("Workstation {0} is not mapped for Customer {1} on Production Line {2}").format(
					row.workstation, row.customer, row.production_line
				)
			)

	def validate_workstation_on_line(self, workstation: str | None, production_line: str) -> None:
		"""Keep a requirement workstation on the selected production line."""
		if not workstation:
			return

		workstation_line = frappe.db.get_value("Workstation", workstation, "production_line")
		if workstation_line != production_line:
			frappe.throw(
				_("Workstation {0} does not belong to Production Line {1}").format(
					workstation, production_line
				)
			)


def _mapped_lines_for_customer(customer: str) -> set[str]:
	"""Return production lines stored on the customer mapping."""
	return {
		row.production_line
		for row in frappe.get_all(
			"Customer Line Workstation",
			filters={"parent": customer, "parenttype": "Customer", "parentfield": "line_workstations"},
			fields=["production_line"],
		)
		if row.production_line
	}


def _customer_has_workstation(customer: str, production_line: str, workstation: str) -> bool:
	"""Return whether this customer maps the workstation on the line."""
	return bool(
		frappe.db.exists(
			"Customer Line Workstation",
			{
				"parent": customer,
				"parenttype": "Customer",
				"parentfield": "line_workstations",
				"production_line": production_line,
				"workstation": workstation,
			},
		)
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def customer_production_line_query(
	doctype: str,
	txt: str,
	searchfield: str,
	start: int,
	page_len: int,
	filters: dict[str, Any] | None,
) -> list:
	"""Search lines mapped for the selected customer, in line-number order."""
	customer = cstr((filters or {}).get("customer")).strip()
	line_names = _mapped_lines_for_customer(customer) if customer else set()
	if not line_names:
		return []

	return production_line_query(
		doctype,
		txt,
		searchfield,
		start,
		page_len,
		{"name": ["in", list(line_names)], "is_active": 1},
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def customer_workstation_query(
	doctype: str,
	txt: str,
	searchfield: str,
	start: int,
	page_len: int,
	filters: dict[str, Any] | None,
) -> list:
	"""Search workstations for the selected line, limited to the customer mapping when set."""
	del doctype, searchfield
	filters = filters or {}
	customer = cstr(filters.get("customer")).strip()
	production_line = cstr(filters.get("production_line")).strip()
	if not production_line:
		return []

	workstation_filters: dict[str, Any] = {"production_line": production_line, "is_active": 1}
	if customer:
		workstation_names = [
			row.workstation
			for row in frappe.get_all(
				"Customer Line Workstation",
				filters={
					"parent": customer,
					"parenttype": "Customer",
					"parentfield": "line_workstations",
					"production_line": production_line,
				},
				fields=["workstation"],
			)
			if row.workstation
		]
		if not workstation_names:
			return []
		workstation_filters["name"] = ["in", workstation_names]

	or_filters = None
	if txt:
		or_filters = [
			["name", "like", f"%{txt}%"],
			["workstation_name", "like", f"%{txt}%"],
			["workstation_code", "like", f"%{txt}%"],
		]

	return frappe.get_list(
		"Workstation",
		filters=workstation_filters,
		or_filters=or_filters,
		fields=["name", "workstation_name"],
		limit_start=start,
		limit_page_length=page_len,
		order_by="sequence asc, workstation_code asc",
		as_list=True,
	)
