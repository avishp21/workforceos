# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

from __future__ import annotations

import frappe
from frappe.tests.utils import FrappeTestCase

from workforceos.services.allocation_service import AllocationService


class TestProgressiveAllocation(FrappeTestCase):
	def setUp(self):
		self.department = self._ensure_department("PROG Department")
		self.designation = self._ensure_designation("PROG Operator")
		self.skill = self._ensure_skill("PROG Skill")
		self.allocation_date = "2026-12-20"
		self.line_one = self._ensure_line("PROG Line 1", "PROG-L1")
		self.line_eight = self._ensure_line("PROG Line 8", "PROG-L8")

	def tearDown(self):
		employee_names = frappe.get_all(
			"Workforce Employee",
			filters={"employee_id": ["like", "PROG-%"]},
			pluck="name",
		)
		if employee_names:
			for doctype in (
				"Employee Allocation Evaluation",
				"Employee Assignment",
				"Workforce Attendance",
			):
				for name in frappe.get_all(
					doctype,
					filters={"employee": ["in", employee_names]},
					pluck="name",
				):
					frappe.delete_doc(doctype, name, force=1, ignore_permissions=True)

		for name in frappe.get_all(
			"Allocation Run",
			filters={"allocation_date": self.allocation_date},
			pluck="name",
		):
			frappe.delete_doc("Allocation Run", name, force=1, ignore_permissions=True)
		for name in frappe.get_all(
			"Daily Line Plan",
			filters={"date": self.allocation_date, "line": ["in", [self.line_one, self.line_eight]]},
			pluck="name",
		):
			frappe.delete_doc("Daily Line Plan", name, force=1, ignore_permissions=True)
		for name in employee_names:
			frappe.delete_doc("Workforce Employee", name, force=1, ignore_permissions=True)

		for line in (self.line_one, self.line_eight):
			for name in frappe.get_all(
				"Workstation",
				filters={"production_line": line},
				pluck="name",
			):
				frappe.delete_doc("Workstation", name, force=1, ignore_permissions=True)
			if frappe.db.exists("Production Line", line):
				frappe.delete_doc("Production Line", line, force=1, ignore_permissions=True)
		frappe.db.commit()

	def test_dedicated_workstation_is_chosen_before_preferences(self):
		dedicated = self._ensure_workstation(self.line_one, "WS1", "Dedicated")
		preferred = self._ensure_workstation(self.line_one, "WS2", "Preferred")
		self._make_plan(self.line_one, [(dedicated, 1), (preferred, 1)])
		employee = self._make_employee(
			"PROG-DED-1",
			"Asha",
			dedicated_line=self.line_one,
			dedicated_workstation=dedicated,
			preferences=[(self.line_one, preferred, 1)],
		)
		attendance = self._make_attendance(employee, "2026-12-20 06:01:00")
		self.assertEqual(attendance.is_allocated, 1)
		self.assertEqual(attendance.allocated_line, self.line_one)

		assignment = self._assignment_for(employee)
		self.assertEqual(assignment.workstation, dedicated)
		self.assertEqual(assignment.production_line, self.line_one)
		self.assertEqual(assignment.assignment_type, "Auto")
		self.assertTrue(assignment.allocation_run)
		self.assertEqual(frappe.db.get_value("Workforce Attendance", {"employee": employee}, "is_allocated"), 1)
		self.assertEqual(
			frappe.db.get_value("Workforce Attendance", {"employee": employee}, "allocated_line"),
			self.line_one,
		)

		run = AllocationService().allocate(self.allocation_date)
		assignment.reload()
		self.assertEqual(run.status, "Completed")
		self.assertEqual(run.assignments_created, 0)
		self.assertEqual(assignment.workstation, dedicated)

	def test_existing_assignment_stays_locked_when_its_workstation_is_full(self):
		dedicated = self._ensure_workstation(self.line_one, "WS1", "Dedicated")
		preferred = self._ensure_workstation(self.line_one, "WS2", "Preferred")
		self._make_plan(self.line_one, [(dedicated, 1), (preferred, 1)])
		locked_employee = self._make_employee("PROG-LOCK-1", "Locked")
		self._make_attendance(locked_employee, "2026-12-20 06:00:00")
		locked_assignment = self._make_assignment(locked_employee, self.line_one, dedicated)
		original = {
			"employee": locked_assignment.employee,
			"production_line": locked_assignment.production_line,
			"workstation": locked_assignment.workstation,
			"assignment_status": locked_assignment.assignment_status,
			"allocation_run": locked_assignment.allocation_run,
		}

		newcomer = self._make_employee(
			"PROG-LOCK-2",
			"Newcomer",
			dedicated_line=self.line_one,
			dedicated_workstation=dedicated,
			preferences=[(self.line_one, preferred, 1)],
		)
		self._make_attendance(newcomer, "2026-12-20 06:05:00")

		AllocationService().allocate(self.allocation_date)

		locked_assignment.reload()
		self.assertEqual(locked_assignment.employee, original["employee"])
		self.assertEqual(locked_assignment.production_line, original["production_line"])
		self.assertEqual(locked_assignment.workstation, original["workstation"])
		self.assertEqual(locked_assignment.assignment_status, original["assignment_status"])
		self.assertEqual(locked_assignment.allocation_run, original["allocation_run"])
		self.assertEqual(self._assignment_for(newcomer).workstation, preferred)
		self.assertEqual(
			frappe.db.count("Employee Assignment", {"employee": locked_employee, "assignment_date": self.allocation_date}),
			1,
		)

	def test_earlier_checkin_takes_the_only_open_seat(self):
		workstation = self._ensure_workstation(self.line_one, "WS1", "Only Seat")
		self._make_plan(self.line_one, [(workstation, 1)])
		early = self._make_employee(
			"PROG-EARLY",
			"Early",
			preferences=[(self.line_one, workstation, 2)],
		)
		late = self._make_employee(
			"PROG-LATE",
			"Late",
			preferences=[(self.line_one, workstation, 1)],
		)
		self._make_attendance(early, "2026-12-20 06:01:00")
		self._make_attendance(late, "2026-12-20 06:30:00")

		run = AllocationService().allocate(self.allocation_date)

		self.assertEqual(self._assignment_for(early).workstation, workstation)
		self.assertFalse(self._assignment_for(late))
		summary = run._allocation_summary
		reasons = {row["employee"]: row["reason"] for row in summary["unallocated_employees"]}
		self.assertEqual(reasons.get("Late Tester"), "Workstation capacity is full")

	def test_preferences_follow_line_order_and_ignore_workstations_outside_the_plan(self):
		line_one_outside = self._ensure_workstation(self.line_one, "WS9", "Outside")
		line_one_open = self._ensure_workstation(self.line_one, "WS2", "Second Choice")
		line_eight_first = self._ensure_workstation(self.line_eight, "WS1", "Other Line")
		self._make_plan(self.line_one, [(line_one_open, 1)])
		self._make_plan(self.line_eight, [(line_eight_first, 1)])
		employee = self._make_employee(
			"PROG-PREF",
			"Pref",
			preferences=[
				(self.line_eight, line_eight_first, 1),
				(self.line_one, line_one_outside, 1),
				(self.line_one, line_one_open, 2),
			],
		)
		self._make_attendance(employee, "2026-12-20 06:10:00")

		AllocationService().allocate(self.allocation_date)

		assignment = self._assignment_for(employee)
		self.assertEqual(assignment.production_line, self.line_one)
		self.assertEqual(assignment.workstation, line_one_open)
		self.assertIn("preference order 2", assignment.selection_reason)

	def test_competency_attendance_and_missing_preferences_do_not_force_assignment(self):
		open_station = self._ensure_workstation(self.line_one, "WS1", "Open")
		self._make_plan(self.line_one, [(open_station, 3)])
		unconfigured = self._make_employee("PROG-NONE", "Unconfigured", competencies=True)
		inactive = self._make_employee(
			"PROG-OFF",
			"Inactive",
			status="Inactive",
			preferences=[(self.line_one, open_station, 1)],
		)
		absent = self._make_employee(
			"PROG-ABS",
			"Absent",
			preferences=[(self.line_one, open_station, 1)],
		)
		self._make_attendance(unconfigured, "2026-12-20 06:01:00")
		self._make_attendance(inactive, "2026-12-20 06:02:00")
		self._make_attendance(absent, "2026-12-20 06:03:00", status="Absent")

		run = AllocationService().allocate(self.allocation_date)

		self.assertFalse(self._assignment_for(unconfigured))
		self.assertFalse(self._assignment_for(inactive))
		self.assertFalse(self._assignment_for(absent))
		reasons = {row["employee"]: row["reason"] for row in run._allocation_summary["unallocated_employees"]}
		self.assertEqual(reasons.get("Unconfigured Tester"), "No workstation preference configured")
		self.assertNotIn("Inactive Tester", reasons)
		self.assertNotIn("Absent Tester", reasons)

	def test_second_run_only_assigns_newly_available_employees(self):
		workstation = self._ensure_workstation(self.line_one, "WS1", "Seat")
		self._make_plan(self.line_one, [(workstation, 2)])
		first_employee = self._make_employee(
			"PROG-FIRST",
			"First",
			preferences=[(self.line_one, workstation, 1)],
		)
		self._make_attendance(first_employee, "2026-12-20 06:01:00")

		first_assignment = self._assignment_for(first_employee)
		self.assertEqual(first_assignment.workstation, workstation)
		first_run_name = first_assignment.allocation_run

		repeat = AllocationService().allocate(self.allocation_date)
		first_assignment.reload()
		self.assertEqual(repeat.assignments_created, 0)
		self.assertEqual(first_assignment.allocation_run, first_run_name)
		self.assertEqual(first_assignment.workstation, workstation)
		self.assertEqual(
			frappe.db.count(
				"Employee Assignment",
				{"employee": first_employee, "assignment_date": self.allocation_date},
			),
			1,
		)

		second_employee = self._make_employee(
			"PROG-SECOND",
			"Second",
			preferences=[(self.line_one, workstation, 1)],
		)
		self._make_attendance(second_employee, "2026-12-20 07:00:00")
		self.assertEqual(self._assignment_for(second_employee).workstation, workstation)

		third_run = AllocationService().allocate(self.allocation_date)
		self.assertEqual(third_run.assignments_created, 0)
		first_assignment.reload()
		self.assertEqual(first_assignment.allocation_run, first_run_name)
		self.assertEqual(first_assignment.workstation, workstation)

	def _make_plan(self, line: str, workstations: list[tuple[str, int]]) -> str:
		plan = frappe.get_doc(
			{
				"doctype": "Daily Line Plan",
				"date": self.allocation_date,
				"line": line,
				"status": "Planned",
				"requirements": [
					{
						"workstation": workstation,
						"required_manpower": required,
					}
					for workstation, required in workstations
				],
			}
		)
		plan.insert(ignore_permissions=True)
		return plan.name

	def _make_employee(
		self,
		employee_id: str,
		first_name: str,
		status: str = "Active",
		dedicated_line: str | None = None,
		dedicated_workstation: str | None = None,
		preferences: list[tuple[str, str, int]] | None = None,
		competencies: bool = False,
	) -> str:
		doc = frappe.get_doc(
			{
				"doctype": "Workforce Employee",
				"employee_id": employee_id,
				"first_name": first_name,
				"last_name": "Tester",
				"department": self.department,
				"designation": self.designation,
				"status": status,
				"dedicated_line": dedicated_line,
				"dedicated_workstation": dedicated_workstation,
				"line_workstation_priority": [
					{
						"production_line": production_line,
						"workstation": workstation,
						"preference_order": preference_order,
					}
					for production_line, workstation, preference_order in (preferences or [])
				],
				"competencies": (
					[
						{
							"designation": self.designation,
							"skill": self.skill,
							"priority": 1,
							"certified": 1,
						}
					]
					if competencies
					else []
				),
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def _make_attendance(self, employee: str, in_time: str, status: str = "Present"):
		doc = frappe.get_doc(
			{
				"doctype": "Workforce Attendance",
				"employee": employee,
				"attendance_date": self.allocation_date,
				"status": status,
				"in_time": in_time,
			}
		)
		doc.insert(ignore_permissions=True)
		return doc

	def _make_assignment(self, employee: str, production_line: str, workstation: str) -> frappe.Document:
		run = frappe.get_doc(
			{
				"doctype": "Allocation Run",
				"allocation_date": self.allocation_date,
				"status": "Completed",
			}
		)
		run.insert(ignore_permissions=True)
		assignment = frappe.get_doc(
			{
				"doctype": "Employee Assignment",
				"allocation_run": run.name,
				"assignment_date": self.allocation_date,
				"employee": employee,
				"production_line": production_line,
				"workstation": workstation,
				"assignment_status": "Assigned",
				"assignment_type": "Manual",
			}
		)
		assignment.insert(ignore_permissions=True)
		return assignment

	def _assignment_for(self, employee: str):
		name = frappe.db.get_value(
			"Employee Assignment",
			{
				"employee": employee,
				"assignment_date": self.allocation_date,
				"assignment_status": ["in", ["Assigned", "Reassigned"]],
			},
			"name",
		)
		return frappe.get_doc("Employee Assignment", name) if name else None

	def _ensure_department(self, department_name: str) -> str:
		if not frappe.db.exists("Workforce Department", department_name):
			frappe.get_doc(
				{"doctype": "Workforce Department", "department_name": department_name}
			).insert(ignore_permissions=True)
		return department_name

	def _ensure_designation(self, designation_name: str) -> str:
		if not frappe.db.exists("Workforce Designation", designation_name):
			frappe.get_doc(
				{"doctype": "Workforce Designation", "designation_name": designation_name}
			).insert(ignore_permissions=True)
		return designation_name

	def _ensure_skill(self, skill_name: str) -> str:
		if not frappe.db.exists("Skill", skill_name):
			frappe.get_doc(
				{"doctype": "Skill", "skill_name": skill_name, "skill_level": "Skilled"}
			).insert(ignore_permissions=True)
		return skill_name

	def _ensure_line(self, line_name: str, line_code: str) -> str:
		if not frappe.db.exists("Production Line", line_code):
			frappe.get_doc(
				{
					"doctype": "Production Line",
					"line_name": line_name,
					"line_code": line_code,
					"is_active": 1,
				}
			).insert(ignore_permissions=True)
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
		doc.insert(ignore_permissions=True)
		return doc.name
