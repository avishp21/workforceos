# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase


class TestCustomer(FrappeTestCase):
	def test_line_can_map_multiple_customers_and_customer_can_map_multiple_lines(self):
		renault = self._ensure_customer("Renault ETB")
		bajaj = self._ensure_customer("Bajaj ETB")
		mahindra = self._ensure_customer("Mahindra")
		line_seven = self._ensure_line("Line 7 ETB", "LINE-7")
		line_eight = self._ensure_line("Line 8 ETB", "LINE-8")

		seven = frappe.get_doc("Production Line", line_seven)
		seven.append("customers", {"customer": renault})
		seven.save()

		eight = frappe.get_doc("Production Line", line_eight)
		eight.append("customers", {"customer": bajaj})
		eight.append("customers", {"customer": mahindra})
		eight.save()

		self.assertEqual([row.customer for row in seven.customers], [renault])
		self.assertEqual([row.customer for row in eight.customers], [bajaj, mahindra])

	def test_customer_maps_workstations_and_can_share_one_with_another_customer(self):
		renault = self._ensure_customer("Renault CWS")
		bajaj = self._ensure_customer("Bajaj CWS")
		line_seven = self._ensure_line("Line 7 CWS", "CWS-L7")
		line_sixteen = self._ensure_line("Line 16 CWS", "CWS-L16")
		ws2 = self._ensure_workstation(line_seven, "WS2", "Workstation 2", 2)
		ws7 = self._ensure_workstation(line_seven, "WS7", "Workstation 7", 7)
		ws3 = self._ensure_workstation(line_seven, "WS3", "Workstation 3", 3)
		line_sixteen_ws1 = self._ensure_workstation(line_sixteen, "WS1", "Workstation 1", 1)

		renault_doc = frappe.get_doc("Customer", renault)
		renault_doc.set("line_workstations", [])
		renault_doc.append("line_workstations", {"production_line": line_sixteen, "workstation": line_sixteen_ws1})
		renault_doc.append("line_workstations", {"production_line": line_seven, "workstation": ws7})
		renault_doc.append("line_workstations", {"production_line": line_seven, "workstation": ws2})
		renault_doc.append("line_workstations", {"production_line": line_seven, "workstation": ws3})
		renault_doc.save()

		bajaj_doc = frappe.get_doc("Customer", bajaj)
		bajaj_doc.set("line_workstations", [])
		bajaj_doc.append("line_workstations", {"production_line": line_seven, "workstation": ws2})
		bajaj_doc.save()

		self.assertEqual(
			[(row.production_line, row.workstation) for row in renault_doc.line_workstations],
			[
				(line_seven, ws2),
				(line_seven, ws3),
				(line_seven, ws7),
				(line_sixteen, line_sixteen_ws1),
			],
		)
		self.assertEqual(
			[(row.production_line, row.workstation) for row in bajaj_doc.line_workstations],
			[(line_seven, ws2)],
		)

	def test_same_workstation_can_map_two_items(self):
		customer_name = self._ensure_customer("Volvo Items CWS")
		line = self._ensure_line("Line 7 CWS", "CWS-L7")
		workstation = self._ensure_workstation(line, "WS2", "Workstation 2", 2)
		first_item = self._ensure_item("CWS-ITEM-1", "CP-1")
		second_item = self._ensure_item("CWS-ITEM-2", "CP-2")

		customer = frappe.get_doc("Customer", customer_name)
		customer.set("line_workstations", [])
		customer.append(
			"line_workstations",
			{
				"production_line": line,
				"workstation": workstation,
				"item_code": first_item,
				"manpower_required": 2,
			},
		)
		customer.append(
			"line_workstations",
			{
				"production_line": line,
				"workstation": workstation,
				"item_code": second_item,
				"manpower_required": 3,
			},
		)
		customer.save()

		rows = {row.item_code: row for row in customer.line_workstations}
		self.assertEqual(rows[first_item].customer_part_number, "CP-1")
		self.assertEqual(rows[first_item].manpower_required, 2)
		self.assertEqual(rows[second_item].customer_part_number, "CP-2")
		self.assertEqual(rows[second_item].manpower_required, 3)

		customer.append(
			"line_workstations",
			{"production_line": line, "workstation": workstation, "item_code": first_item},
		)
		with self.assertRaises(frappe.ValidationError):
			customer.save()

	def test_duplicate_line_workstation_is_rejected(self):
		customer_name = self._ensure_customer("Volvo CWS")
		line = self._ensure_line("Line 7 CWS", "CWS-L7")
		workstation = self._ensure_workstation(line, "WS2", "Workstation 2", 2)

		customer = frappe.get_doc("Customer", customer_name)
		customer.set("line_workstations", [])
		customer.append("line_workstations", {"production_line": line, "workstation": workstation})
		customer.append("line_workstations", {"production_line": line, "workstation": workstation})

		with self.assertRaises(frappe.ValidationError):
			customer.save()

	def test_workstation_must_belong_to_the_selected_line(self):
		customer_name = self._ensure_customer("Mahindra CWS")
		line_seven = self._ensure_line("Line 7 CWS", "CWS-L7")
		line_sixteen = self._ensure_line("Line 16 CWS", "CWS-L16")
		other_workstation = self._ensure_workstation(line_sixteen, "WS1", "Workstation 1", 1)

		customer = frappe.get_doc("Customer", customer_name)
		customer.set("line_workstations", [])
		customer.append(
			"line_workstations",
			{"production_line": line_seven, "workstation": other_workstation},
		)

		with self.assertRaises(frappe.ValidationError):
			customer.save()

	def _ensure_customer(self, customer_name: str) -> str:
		if not frappe.db.exists("Customer", customer_name):
			frappe.get_doc({"doctype": "Customer", "customer_name": customer_name, "is_active": 1}).insert()
		return customer_name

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

	def _ensure_item(self, item_code: str, customer_part_number: str) -> str:
		existing = frappe.db.get_value("Item Master", {"item_code": item_code}, "name")
		if existing:
			return existing

		doc = frappe.get_doc(
			{
				"doctype": "Item Master",
				"item_code": item_code,
				"item_name": item_code,
				"customer_part_number": customer_part_number,
			}
		)
		doc.insert()
		return doc.name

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
		doc.insert()
		return doc.name
