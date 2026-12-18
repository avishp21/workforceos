# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, cstr

from workforceos.workforce.doctype.production_line.production_line import line_sort_number


class Customer(Document):
	"""Customer master mapped to the lines and workstations it uses."""

	def validate(self) -> None:
		"""Normalize the customer and its line workstation mapping."""
		self.validate_customer_name()
		self.validate_line_workstations()
		self.sort_line_workstations()

	def validate_customer_name(self) -> None:
		"""Normalize customer identity before save."""
		if self.customer_name:
			self.customer_name = cstr(self.customer_name).strip()

		if not self.customer_name:
			frappe.throw(_("Customer Name is required"))

	def validate_line_workstations(self) -> None:
		"""Keep each workstation on its line, once per customer."""
		rows = self.get("line_workstations") or []
		if not rows:
			return

		workstation_names = [row.workstation for row in rows if row.workstation]
		workstation_lines = {}
		if workstation_names:
			workstation_lines = {
				row.name: row.production_line
				for row in frappe.get_all(
					"Workstation",
					filters={"name": ["in", workstation_names]},
					fields=["name", "production_line"],
				)
			}

		seen_pairs: set[tuple[str, str, str]] = set()
		for row in rows:
			if not row.production_line or not row.workstation:
				frappe.throw(_("Each row must have a Production Line and Workstation"))

			self._fill_customer_part_number(row)
			item_code = cstr(row.item_code).strip()
			pair = (row.production_line, row.workstation, item_code)
			if pair in seen_pairs:
				if item_code:
					frappe.throw(
						_("Workstation {0} is already mapped for Item {1} on Production Line {2}").format(
							row.workstation,
							item_code,
							row.production_line,
						)
					)
				frappe.throw(
					_("Workstation {0} is already mapped on Production Line {1}").format(
						row.workstation,
						row.production_line,
					)
				)
			seen_pairs.add(pair)

			if workstation_lines.get(row.workstation) != row.production_line:
				frappe.throw(
					_("Workstation {0} does not belong to Production Line {1}").format(
						row.workstation,
						row.production_line,
					)
				)

	def _fill_customer_part_number(self, row) -> None:
		"""Copy the item's customer part number when the row does not already have one."""
		if cstr(row.customer_part_number).strip() or not row.item_code:
			return

		row.customer_part_number = cstr(
			frappe.db.get_value("Item Master", row.item_code, "customer_part_number")
		).strip()

	def sort_line_workstations(self) -> None:
		"""Group mapped workstations by line number, then by workstation sequence."""
		rows = self.get("line_workstations") or []
		if not rows:
			return

		line_names = list({row.production_line for row in rows if row.production_line})
		workstation_names = list({row.workstation for row in rows if row.workstation})
		line_numbers = {}
		sequences = {}

		if line_names:
			line_numbers = {
				row.name: row.line_number if row.line_number is not None else line_sort_number(row.name)
				for row in frappe.get_all(
					"Production Line",
					filters={"name": ["in", line_names]},
					fields=["name", "line_number"],
				)
			}
		if workstation_names:
			sequences = {
				row.name: cint(row.sequence) or 1
				for row in frappe.get_all(
					"Workstation",
					filters={"name": ["in", workstation_names]},
					fields=["name", "sequence"],
				)
			}

		self.line_workstations.sort(
			key=lambda row: (
				line_numbers.get(row.production_line, line_sort_number(row.production_line)),
				sequences.get(row.workstation, 1),
				row.workstation or "",
				cstr(row.item_code),
			)
		)
