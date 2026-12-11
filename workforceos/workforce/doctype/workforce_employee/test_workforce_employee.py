# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from workforceos.services.rule_engine import _employee_active
from workforceos.workforce.doctype.workforce_employee.workforce_employee import WorkforceEmployee


class TestWorkforceEmployee(FrappeTestCase):
	def setUp(self):
		self.department = self._ensure_department("Test Department")
		self.designation = self._ensure_designation("Test Operator")

	def test_employee_code_is_generated_and_employee_id_is_unique(self):
		first = self._insert_employee("MX-1001", "Asha", "Rao")
		self.assertTrue(first.employee_code.startswith("EMP-"))
		self.assertEqual(first.name, first.employee_code)
		self.assertEqual(first.employee_name, "Asha Rao")

		with self.assertRaises(frappe.ValidationError):
			self._insert_employee("MX-1001", "Other", "Person")

	def test_matrix_sync_updates_existing_employee_and_preserves_workforceos_fields(self):
		created_name = WorkforceEmployee.sync_from_matrix_hr(
			{
				"employee_id": "MX-2002",
				"first_name": "Ravi",
				"last_name": "Iyer",
				"department": self.department,
				"designation": self.designation,
				"status": "Active",
				"email": "ravi@example.com",
				"default_line": "Should Not Stick",
				"employee_code": "HR-CODE",
			}
		)
		doc = frappe.get_doc("Workforce Employee", created_name)
		doc.default_line = None
		doc.remarks = "Allocated locally"
		doc.save()
		original_code = doc.employee_code

		updated_name = WorkforceEmployee.sync_from_matrix_hr(
			{
				"employee_id": "mx-2002",
				"first_name": "Ravi",
				"last_name": "Menon",
				"status": "Suspended",
				"department": self.department,
				"designation": self.designation,
				"default_line": "Line From HR",
				"remarks": "Overwrite me",
				"employee_code": "DIFFERENT",
			}
		)

		self.assertEqual(updated_name, created_name)
		updated = frappe.get_doc("Workforce Employee", updated_name)
		self.assertEqual(updated.employee_code, original_code)
		self.assertEqual(updated.last_name, "Menon")
		self.assertEqual(updated.status, "Suspended")
		self.assertEqual(updated.remarks, "Allocated locally")
		self.assertFalse(updated.default_line)
		self.assertEqual(frappe.db.count("Workforce Employee", {"employee_id": "MX-2002"}), 1)

	def test_line_workstation_priority_accepts_the_same_order_on_different_lines(self):
		line_one = self._ensure_line("LWS Line 1", "LWS-LINE-1")
		line_seven = self._ensure_line("LWS Line 7", "LWS-LINE-7")
		line_one_ws_1 = self._ensure_workstation(line_one, "WS-1", "Workstation 1")
		line_one_ws_2 = self._ensure_workstation(line_one, "WS-2", "Workstation 2")
		line_seven_ws_1 = self._ensure_workstation(line_seven, "WS-1", "Workstation 1")

		employee = self._insert_employee(
			"MX-LWS-1",
			"Avish",
			"Puri",
			dedicated_line=line_one,
			dedicated_workstation=line_one_ws_1,
			line_workstation_priority=[
				{"production_line": line_seven, "workstation": line_seven_ws_1, "preference_order": 1},
				{"production_line": line_one, "workstation": line_one_ws_2, "preference_order": 2},
				{"production_line": line_one, "workstation": line_one_ws_1, "preference_order": 1},
			],
		)

		self.assertEqual(employee.dedicated_line, line_one)
		self.assertEqual(employee.dedicated_workstation, line_one_ws_1)
		self.assertEqual(
			[(row.production_line, row.workstation, row.preference_order) for row in employee.line_workstation_priority],
			[
				(line_one, line_one_ws_1, 1),
				(line_one, line_one_ws_2, 2),
				(line_seven, line_seven_ws_1, 1),
			],
		)

	def test_workstation_must_belong_to_the_selected_line(self):
		line_one = self._ensure_line("LWS Belong 1", "LWS-BELONG-1")
		line_seven = self._ensure_line("LWS Belong 7", "LWS-BELONG-7")
		other_workstation = self._ensure_workstation(line_seven, "WS-8", "Workstation 8")

		with self.assertRaises(frappe.ValidationError):
			self._insert_employee(
				"MX-LWS-2",
				"Line",
				"Mismatch",
				line_workstation_priority=[
					{"production_line": line_one, "workstation": other_workstation, "preference_order": 1},
				],
			)

		with self.assertRaises(frappe.ValidationError):
			self._insert_employee(
				"MX-LWS-3",
				"Dedicated",
				"Mismatch",
				dedicated_line=line_one,
				dedicated_workstation=other_workstation,
			)

	def test_line_workstation_rows_reject_duplicates(self):
		line_one = self._ensure_line("LWS Dup 1", "LWS-DUP-1")
		workstation = self._ensure_workstation(line_one, "WS-1", "Workstation 1")
		second_workstation = self._ensure_workstation(line_one, "WS-2", "Workstation 2")

		with self.assertRaises(frappe.ValidationError):
			self._insert_employee(
				"MX-LWS-4",
				"Duplicate",
				"Pair",
				line_workstation_priority=[
					{"production_line": line_one, "workstation": workstation, "preference_order": 1},
					{"production_line": line_one, "workstation": workstation, "preference_order": 2},
				],
			)

		with self.assertRaises(frappe.ValidationError):
			self._insert_employee(
				"MX-LWS-5",
				"Duplicate",
				"Order",
				line_workstation_priority=[
					{"production_line": line_one, "workstation": workstation, "preference_order": 1},
					{"production_line": line_one, "workstation": second_workstation, "preference_order": 1},
				],
			)

	def test_matrix_sync_preserves_line_workstation_priority(self):
		line_one = self._ensure_line("LWS Sync 1", "LWS-SYNC-1")
		workstation = self._ensure_workstation(line_one, "WS-1", "Workstation 1")
		created_name = WorkforceEmployee.sync_from_matrix_hr(
			{
				"employee_id": "MX-LWS-6",
				"first_name": "Sync",
				"last_name": "Employee",
				"department": self.department,
				"designation": self.designation,
				"dedicated_line": "Should Not Stick",
				"dedicated_workstation": "Should Not Stick",
			}
		)
		doc = frappe.get_doc("Workforce Employee", created_name)
		doc.dedicated_line = line_one
		doc.dedicated_workstation = workstation
		doc.append(
			"line_workstation_priority",
			{"production_line": line_one, "workstation": workstation, "preference_order": 1},
		)
		doc.save()

		WorkforceEmployee.sync_from_matrix_hr(
			{
				"employee_id": "MX-LWS-6",
				"first_name": "Sync",
				"last_name": "Updated",
				"department": self.department,
				"designation": self.designation,
				"dedicated_line": "Line From HR",
				"dedicated_workstation": "Station From HR",
			}
		)

		updated = frappe.get_doc("Workforce Employee", created_name)
		self.assertEqual(updated.last_name, "Updated")
		self.assertEqual(updated.dedicated_line, line_one)
		self.assertEqual(updated.dedicated_workstation, workstation)
		self.assertEqual(len(updated.line_workstation_priority), 1)
		self.assertEqual(updated.line_workstation_priority[0].workstation, workstation)

	def test_inactive_and_suspended_employees_are_not_allocation_eligible(self):
		inactive = self._insert_employee("MX-3003", "Neha", "Das", status="Inactive")
		suspended = self._insert_employee("MX-3004", "Amit", "Shah", status="Suspended")
		self.assertFalse(inactive.is_allocation_eligible())
		self.assertFalse(suspended.is_allocation_eligible())

		inactive_passed, _, inactive_message = _employee_active({"employee": {"status": "Inactive"}}, {})
		suspended_passed, _, suspended_message = _employee_active({"employee": {"status": "Suspended"}}, {})
		self.assertFalse(inactive_passed)
		self.assertFalse(suspended_passed)
		self.assertIn("Inactive", inactive_message)
		self.assertIn("Suspended", suspended_message)

	def _insert_employee(self, employee_id: str, first_name: str, last_name: str, status: str = "Active", **kwargs):
		doc = frappe.get_doc(
			{
				"doctype": "Workforce Employee",
				"employee_id": employee_id,
				"first_name": first_name,
				"last_name": last_name,
				"department": self.department,
				"designation": self.designation,
				"status": status,
				**kwargs,
			}
		)
		doc.insert()
		return doc

	def _ensure_line(self, line_name: str, line_code: str) -> str:
		if not frappe.db.exists("Production Line", line_code):
			frappe.get_doc(
				{
					"doctype": "Production Line",
					"line_name": line_name,
					"line_code": line_code,
					"is_active": 1,
				}
			).insert()
		return line_code

	def _ensure_workstation(self, production_line: str, workstation_code: str, workstation_name: str) -> str:
		existing = frappe.db.get_value(
			"Workstation",
			{"production_line": production_line, "workstation_code": workstation_code},
			"name",
		)
		if existing:
			return existing

		doc = frappe.get_doc(
			{
				"doctype": "Workstation",
				"production_line": production_line,
				"workstation_code": workstation_code,
				"workstation_name": workstation_name,
			}
		)
		doc.insert()
		return doc.name

	def _ensure_department(self, department_name: str) -> str:
		if not frappe.db.exists("Workforce Department", department_name):
			frappe.get_doc(
				{"doctype": "Workforce Department", "department_name": department_name}
			).insert()
		return department_name

	def _ensure_designation(self, designation_name: str) -> str:
		if not frappe.db.exists("Workforce Designation", designation_name):
			frappe.get_doc(
				{"doctype": "Workforce Designation", "designation_name": designation_name}
			).insert()
		return designation_name
