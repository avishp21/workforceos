# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr

PLAN_STATUSES = ("Draft", "Planned", "Completed")


class DailyLinePlan(Document):
	"""Daily production line plan with manpower requirements."""

	def validate(self) -> None:
		"""Validate plan fields before save."""
		self.validate_duplicate_plan()
		self.validate_status()
		self.validate_requirements()

	def validate_duplicate_plan(self) -> None:
		"""Prevent duplicate plans for the same date and line."""
		if not (self.date and self.line):
			return

		if frappe.db.exists(
			"Daily Line Plan",
			{
				"date": self.date,
				"line": self.line,
				"name": ["!=", self.name],
			},
		):
			frappe.throw(
				_("A Daily Line Plan already exists for Date {0} and Line {1}").format(self.date, self.line)
			)

	def validate_status(self) -> None:
		"""Ensure status is a supported value."""
		if self.status not in PLAN_STATUSES:
			frappe.throw(_("Status must be one of: {0}").format(", ".join(PLAN_STATUSES)))

	def validate_requirements(self) -> None:
		"""Validate child table requirement rows."""
		if not self.requirements:
			frappe.throw(_("At least one manpower requirement is required"))

		for row in self.requirements:
			if not row.required_manpower or row.required_manpower <= 0:
				frappe.throw(_("Required Manpower must be greater than zero for all requirement rows"))
			self.validate_requirement_customer(row)
			if not row.workstation:
				continue

			workstation_line = frappe.db.get_value("Workstation", row.workstation, "production_line")
			if workstation_line != self.line:
				frappe.throw(
					_("Workstation {0} does not belong to Production Line {1}").format(
						row.workstation, self.line
					)
				)

	def validate_requirement_customer(self, row) -> None:
		"""Keep a selected customer on a workstation mapped for this line."""
		if not row.customer:
			return

		if row.workstation and _customer_maps_workstation(row.customer, self.line, row.workstation):
			return

		if not row.workstation and _customer_maps_line(row.customer, self.line):
			return

		if row.workstation:
			frappe.throw(
				_("Workstation {0} is not mapped for Customer {1} on Production Line {2}").format(
					row.workstation, row.customer, self.line
				)
			)

		frappe.throw(
			_("Production Line {0} is not mapped for Customer {1}").format(self.line, row.customer)
		)


def _customer_maps_line(customer: str, production_line: str) -> bool:
	"""Return whether the customer has any workstation mapped on this line."""
	return bool(
		frappe.db.exists(
			"Customer Line Workstation",
			{
				"parent": customer,
				"parenttype": "Customer",
				"parentfield": "line_workstations",
				"production_line": production_line,
			},
		)
	)


def _customer_maps_workstation(customer: str, production_line: str, workstation: str) -> bool:
	"""Return whether the customer maps this workstation on the line."""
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
def line_customer_query(
	doctype: str,
	txt: str,
	searchfield: str,
	start: int,
	page_len: int,
	filters: dict[str, Any] | None,
) -> list:
	"""Search customers mapped to the plan line. An unmapped line keeps every active customer."""
	del doctype, searchfield
	production_line = cstr((filters or {}).get("production_line")).strip()
	customer_filters: dict[str, Any] = {"is_active": 1}
	if production_line:
		customer_names = list(
			{
				row.parent
				for row in frappe.get_all(
					"Customer Line Workstation",
					filters={
						"parenttype": "Customer",
						"parentfield": "line_workstations",
						"production_line": production_line,
					},
					fields=["parent"],
				)
				if row.parent
			}
		)
		if customer_names:
			customer_filters["name"] = ["in", customer_names]

	or_filters = None
	if txt:
		or_filters = [
			["name", "like", f"%{txt}%"],
			["customer_name", "like", f"%{txt}%"],
		]

	return frappe.get_list(
		"Customer",
		filters=customer_filters,
		or_filters=or_filters,
		fields=["name", "customer_name"],
		limit_start=start,
		limit_page_length=page_len,
		order_by="customer_name asc",
		as_list=True,
	)
