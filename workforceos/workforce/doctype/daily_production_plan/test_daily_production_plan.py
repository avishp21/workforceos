# Copyright (c) 2026, WorkforceOS and contributors

import frappe
from frappe.tests.utils import FrappeTestCase

from workforceos.services.daily_production_plan_service import DailyProductionPlanService
from workforceos.workforce.doctype.daily_production_plan.daily_production_plan import (
	customer_production_line_query,
	customer_workstation_query,
)


class TestDailyProductionPlan(FrappeTestCase):
	def setUp(self):
		self.line_a = "TEST-LINE-A"
		self.line_b = "TEST-LINE-B"
		self.line_c = "TEST-LINE-C"
		self.shift = "TEST-SHIFT-1"
		self._ensure_master_data()

	def _ensure_master_data(self):
		if not frappe.db.exists("Shift", self.shift):
			frappe.get_doc(
				{
					"doctype": "Shift",
					"shift_name": self.shift,
					"start_time": "06:00:00",
					"end_time": "14:00:00",
				}
			).insert(ignore_permissions=True)

		for code, line_name in (
			(self.line_a, "Test Line A"),
			(self.line_b, "Test Line B"),
			(self.line_c, "Test Line C"),
		):
			if not frappe.db.exists("Production Line", code):
				frappe.get_doc(
					{
						"doctype": "Production Line",
						"line_code": code,
						"line_name": line_name,
						"is_active": 1,
					}
				).insert(ignore_permissions=True)

		for skill_name in ("TEST-Semi-Skilled", "TEST-Skilled"):
			if not frappe.db.exists("Skill", skill_name):
				frappe.get_doc(
					{
						"doctype": "Skill",
						"skill_name": skill_name,
						"skill_level": "Semi Skilled"
						if "Semi" in skill_name
						else "Skilled",
					}
				).insert(ignore_permissions=True)

		for designation_name in ("TEST-Helper", "TEST-Welder"):
			if not frappe.db.exists("Workforce Designation", designation_name):
				frappe.get_doc(
					{
						"doctype": "Workforce Designation",
						"designation_name": designation_name,
					}
				).insert(ignore_permissions=True)

	def _make_production_plan(self):
		plan = frappe.get_doc(
			{
				"doctype": "Daily Production Plan",
				"production_date": "2026-07-30",
				"shift": self.shift,
				"status": "Draft",
				"production_requirements": [
					{
						"production_line": self.line_a,
						"designation": "TEST-Helper",
						"skill": "TEST-Semi-Skilled",
						"required_manpower": 2,
					},
					{
						"production_line": self.line_a,
						"designation": "TEST-Welder",
						"skill": "TEST-Skilled",
						"required_manpower": 3,
					},
					{
						"production_line": self.line_b,
						"designation": "TEST-Helper",
						"skill": "TEST-Semi-Skilled",
						"required_manpower": 4,
					},
				],
			}
		)
		plan.insert(ignore_permissions=True)
		return plan

	def test_generate_creates_line_plans_per_production_line(self):
		plan = self._make_production_plan()
		service = DailyProductionPlanService()

		result = service.generate_daily_line_plans(plan.name)
		self.assertEqual(result["status"], "success")
		self.assertEqual(len(result["created"]), 2)

		line_plans = frappe.get_all(
			"Daily Line Plan",
			filters={"daily_production_plan": plan.name},
			fields=["name", "line"],
		)
		self.assertEqual(len(line_plans), 2)
		self.assertEqual({row.line for row in line_plans}, {self.line_a, self.line_b})

		line_a_plan = frappe.db.get_value(
			"Daily Line Plan",
			{"daily_production_plan": plan.name, "line": self.line_a},
			"name",
		)
		line_a_doc = frappe.get_doc("Daily Line Plan", line_a_plan)
		self.assertEqual(len(line_a_doc.requirements), 2)

		plan.reload()
		self.assertEqual(plan.status, "Generated")

	def test_generate_prompts_on_existing_line_plan(self):
		plan = self._make_production_plan()
		service = DailyProductionPlanService()

		first = service.generate_daily_line_plans(plan.name)
		self.assertEqual(first["status"], "success")

		plan.reload()
		plan.append(
			"production_requirements",
			{
				"production_line": self.line_c,
				"designation": "TEST-Helper",
				"skill": "TEST-Semi-Skilled",
				"required_manpower": 1,
			},
		)
		plan.save(ignore_permissions=True)

		conflict = service.generate_daily_line_plans(plan.name)
		self.assertEqual(conflict["status"], "needs_confirmation")
		self.assertEqual(len(conflict["conflicts"]), 2)

		overwrite_lines = [row["production_line"] for row in conflict["conflicts"]]
		second = service.generate_daily_line_plans(plan.name, overwrite_lines)
		self.assertEqual(second["status"], "success")
		self.assertEqual(len(second["updated"]), 2)
		self.assertEqual(len(second["created"]), 1)

	def test_customer_limits_line_and_workstation_to_the_mapping(self):
		line_seven = self._ensure_line("DPP-L7", "Line 7 DPP")
		line_twelve = self._ensure_line("DPP-L12", "Line 12 DPP")
		renault_ws2 = self._ensure_workstation(line_seven, "WS2", "Workstation 2", 2)
		renault_ws3 = self._ensure_workstation(line_seven, "WS3", "Workstation 3", 3)
		bajaj_ws4 = self._ensure_workstation(line_seven, "WS4", "Workstation 4", 4)
		shared_ws = self._ensure_workstation(line_seven, "WS1", "Workstation 1", 1)
		other_ws = self._ensure_workstation(line_twelve, "WS1", "Workstation 1", 1)

		renault = self._ensure_customer(
			"DPP Renault",
			[
				(line_seven, renault_ws2),
				(line_seven, renault_ws3),
				(line_seven, shared_ws),
			],
		)
		bajaj = self._ensure_customer(
			"DPP Bajaj",
			[
				(line_seven, bajaj_ws4),
				(line_seven, shared_ws),
				(line_twelve, other_ws),
			],
		)

		renault_lines = [
			row[0]
			for row in customer_production_line_query(
				"Production Line", "", "name", 0, 20, {"customer": renault}
			)
		]
		bajaj_lines = [
			row[0]
			for row in customer_production_line_query(
				"Production Line", "", "name", 0, 20, {"customer": bajaj}
			)
		]
		self.assertEqual(renault_lines, [line_seven])
		self.assertEqual(bajaj_lines, [line_seven, line_twelve])

		renault_stations = [
			row[0]
			for row in customer_workstation_query(
				"Workstation",
				"",
				"workstation_name",
				0,
				20,
				{"customer": renault, "production_line": line_seven},
			)
		]
		bajaj_stations = [
			row[0]
			for row in customer_workstation_query(
				"Workstation",
				"",
				"workstation_name",
				0,
				20,
				{"customer": bajaj, "production_line": line_seven},
			)
		]
		self.assertEqual(renault_stations, [shared_ws, renault_ws2, renault_ws3])
		self.assertEqual(bajaj_stations, [shared_ws, bajaj_ws4])

		self._make_customer_plan(renault, line_seven, renault_ws2)
		self._make_customer_plan(bajaj, line_seven, shared_ws)

		with self.assertRaises(frappe.ValidationError):
			self._make_customer_plan(renault, line_seven, bajaj_ws4)

		with self.assertRaises(frappe.ValidationError):
			self._make_customer_plan(renault, line_twelve, other_ws)

	def test_generate_copies_customer_onto_the_line_plan(self):
		line = self._ensure_line("DPP-L7", "Line 7 DPP")
		workstation = self._ensure_workstation(line, "WS2", "Workstation 2", 2)
		customer = self._ensure_customer("DPP Copy Renault", [(line, workstation)])
		plan = frappe.get_doc(
			{
				"doctype": "Daily Production Plan",
				"production_date": "2026-08-20",
				"status": "Draft",
				"production_requirements": [
					{
						"customer": customer,
						"production_line": line,
						"workstation": workstation,
						"required_manpower": 2,
					}
				],
			}
		)
		plan.insert(ignore_permissions=True)

		result = DailyProductionPlanService().generate_daily_line_plans(plan.name)
		self.assertEqual(result["status"], "success")

		line_plan_name = frappe.db.get_value(
			"Daily Line Plan",
			{"daily_production_plan": plan.name, "line": line},
			"name",
		)
		line_plan = frappe.get_doc("Daily Line Plan", line_plan_name)
		self.assertEqual(len(line_plan.requirements), 1)
		self.assertEqual(line_plan.requirements[0].customer, customer)
		self.assertEqual(line_plan.requirements[0].workstation, workstation)
		self.assertEqual(line_plan.requirements[0].required_manpower, 2)

	def _make_customer_plan(self, customer: str, production_line: str, workstation: str):
		plan = frappe.get_doc(
			{
				"doctype": "Daily Production Plan",
				"production_date": "2026-08-01",
				"status": "Draft",
				"production_requirements": [
					{
						"customer": customer,
						"production_line": production_line,
						"workstation": workstation,
						"required_manpower": 1,
					}
				],
			}
		)
		plan.insert(ignore_permissions=True)
		return plan

	def _ensure_line(self, line_code: str, line_name: str) -> str:
		if not frappe.db.exists("Production Line", line_code):
			frappe.get_doc(
				{
					"doctype": "Production Line",
					"line_code": line_code,
					"line_name": line_name,
					"is_active": 1,
				}
			).insert(ignore_permissions=True)
		return line_code

	def _ensure_workstation(
		self,
		production_line: str,
		workstation_code: str,
		workstation_name: str,
		sequence: int,
	) -> str:
		existing = frappe.db.get_value(
			"Workstation",
			{"production_line": production_line, "workstation_code": workstation_code},
			"name",
		)
		if existing:
			frappe.db.set_value("Workstation", existing, "sequence", sequence)
			return existing

		doc = frappe.get_doc(
			{
				"doctype": "Workstation",
				"production_line": production_line,
				"workstation_code": workstation_code,
				"workstation_name": workstation_name,
				"sequence": sequence,
				"is_active": 1,
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def _ensure_customer(self, customer_name: str, mappings: list[tuple[str, str]]) -> str:
		if frappe.db.exists("Customer", customer_name):
			customer = frappe.get_doc("Customer", customer_name)
		else:
			customer = frappe.get_doc(
				{"doctype": "Customer", "customer_name": customer_name, "is_active": 1}
			)
		customer.set("line_workstations", [])
		for production_line, workstation in mappings:
			customer.append(
				"line_workstations",
				{"production_line": production_line, "workstation": workstation},
			)
		customer.save(ignore_permissions=True)
		return customer.name
