# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe
from frappe.tests.utils import FrappeTestCase

from workforceos.services.home_dashboard_service import get_staffing_dashboard


class TestHomeDashboard(FrappeTestCase):
	def setUp(self):
		self.allocation_date = "2099-01-15"
		self.department = self._ensure("Workforce Department", "department_name", "DASH Department")
		self.designation = self._ensure("Workforce Designation", "designation_name", "DASH Operator")
		self.line = self._ensure_line()

	def tearDown(self):
		employee_names = frappe.get_all(
			"Workforce Employee",
			filters={"employee_id": ["like", "DASH-%"]},
			pluck="name",
		)
		if employee_names:
			for doctype in (
				"Employee Allocation Evaluation",
				"Employee Assignment",
				"Workforce Attendance",
			):
				for name in frappe.get_all(doctype, filters={"employee": ["in", employee_names]}, pluck="name"):
					frappe.delete_doc(doctype, name, force=1, ignore_permissions=True)
		for name in frappe.get_all("Allocation Run", filters={"allocation_date": self.allocation_date}, pluck="name"):
			frappe.delete_doc("Allocation Run", name, force=1, ignore_permissions=True)
		for name in frappe.get_all(
			"Daily Line Plan",
			filters={"date": self.allocation_date, "line": self.line},
			pluck="name",
		):
			frappe.delete_doc("Daily Line Plan", name, force=1, ignore_permissions=True)
		for name in employee_names:
			frappe.delete_doc("Workforce Employee", name, force=1, ignore_permissions=True)
		if frappe.db.exists("Production Line", self.line):
			frappe.delete_doc("Production Line", self.line, force=1, ignore_permissions=True)

	def test_dashboard_counts_present_only(self):
		present = self._employee("DASH-P1", "Present")
		waiting = self._employee("DASH-P2", "Waiting")
		late = self._employee("DASH-L1", "Late")
		self._attendance(present, "Present", "2099-01-15 06:00:00")
		self._attendance(waiting, "Present", "2099-01-15 06:05:00")
		self._attendance(late, "Late", "2099-01-15 06:10:00")
		self._plan(required=3)
		run = self._run()
		self._assignment(run, present)
		self._assignment(run, late)
		self._rejection(run, waiting, "Workstation capacity is full")

		dashboard = get_staffing_dashboard(self.allocation_date)

		self.assertEqual(dashboard["present"], 2)
		self.assertEqual(dashboard["assigned"], 1)
		self.assertEqual(dashboard["unallocated"], 1)
		self.assertEqual(dashboard["open_seats"], 2)
		self.assertEqual(dashboard["lines_short"], 1)
		self.assertEqual(dashboard["unallocated_employees"][0]["employee_id"], "DASH-P2")
		self.assertEqual(dashboard["unallocated_employees"][0]["reason"], "Workstation capacity is full")
		self.assertEqual(dashboard["lines"][0]["line"], self.line)
		self.assertEqual(dashboard["lines"][0]["required"], 3)
		self.assertEqual(dashboard["lines"][0]["assigned"], 1)

	def _employee(self, employee_id: str, first_name: str) -> str:
		doc = frappe.get_doc(
			{
				"doctype": "Workforce Employee",
				"employee_id": employee_id,
				"first_name": first_name,
				"last_name": "Dash",
				"department": self.department,
				"designation": self.designation,
				"status": "Active",
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def _attendance(self, employee: str, status: str, in_time: str) -> None:
		frappe.get_doc(
			{
				"doctype": "Workforce Attendance",
				"employee": employee,
				"attendance_date": self.allocation_date,
				"status": status,
				"in_time": in_time,
			}
		).insert(ignore_permissions=True)

	def _plan(self, required: int) -> None:
		frappe.get_doc(
			{
				"doctype": "Daily Line Plan",
				"date": self.allocation_date,
				"line": self.line,
				"status": "Planned",
				"requirements": [{"required_manpower": required}],
			}
		).insert(ignore_permissions=True)

	def _run(self) -> str:
		doc = frappe.get_doc(
			{
				"doctype": "Allocation Run",
				"allocation_date": self.allocation_date,
				"status": "Completed",
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def _assignment(self, run: str, employee: str) -> None:
		frappe.get_doc(
			{
				"doctype": "Employee Assignment",
				"allocation_run": run,
				"assignment_date": self.allocation_date,
				"employee": employee,
				"production_line": self.line,
				"assignment_status": "Assigned",
				"assignment_type": "Auto",
			}
		).insert(ignore_permissions=True)

	def _rejection(self, run: str, employee: str, reason: str) -> None:
		employee_name = frappe.db.get_value("Workforce Employee", employee, "employee_name")
		frappe.get_doc(
			{
				"doctype": "Employee Allocation Evaluation",
				"allocation_run": run,
				"employee": employee,
				"employee_name": employee_name,
				"final_decision": "Rejected",
				"evaluation_status": "Completed",
				"selection_reason": reason,
			}
		).insert(ignore_permissions=True)

	def _ensure(self, doctype: str, fieldname: str, value: str) -> str:
		if not frappe.db.exists(doctype, value):
			frappe.get_doc({"doctype": doctype, fieldname: value}).insert(ignore_permissions=True)
		return value

	def _ensure_line(self) -> str:
		line_code = "DASH-L1"
		if not frappe.db.exists("Production Line", line_code):
			frappe.get_doc(
				{
					"doctype": "Production Line",
					"line_name": "Dash Line 1",
					"line_code": line_code,
					"is_active": 1,
				}
			).insert(ignore_permissions=True)
		return line_code
