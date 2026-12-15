# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase


class TestItemMaster(FrappeTestCase):
	def test_id_comes_from_naming_series_and_item_code_is_entered(self):
		item = frappe.get_doc(
			{
				"doctype": "Item Master",
				"item_code": "  ETB-100 ",
				"item_name": "  Throttle Body ",
				"customer_part_number": " CP-22 ",
			}
		).insert()

		self.assertTrue(item.name.startswith("ITEM-"))
		self.assertEqual(item.item_code, "ETB-100")
		self.assertEqual(item.item_name, "Throttle Body")
		self.assertEqual(item.customer_part_number, "CP-22")

		with self.assertRaises(frappe.UniqueValidationError):
			frappe.get_doc(
				{
					"doctype": "Item Master",
					"item_code": "ETB-100",
					"item_name": "Duplicate Code",
				}
			).insert()

	def test_item_code_is_optional(self):
		first = frappe.get_doc({"doctype": "Item Master", "item_name": "No Code"}).insert()
		second = frappe.get_doc({"doctype": "Item Master", "item_name": "Also No Code"}).insert()

		self.assertTrue(first.name.startswith("ITEM-"))
		self.assertTrue(second.name.startswith("ITEM-"))
		self.assertFalse(first.item_code)
		self.assertFalse(second.item_code)
