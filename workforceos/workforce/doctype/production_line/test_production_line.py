# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from workforceos.workforce.doctype.production_line.production_line import (
	line_sort_number,
	production_line_query,
)


class TestProductionLine(FrappeTestCase):
	def test_line_number_sorts_line_8_before_line_16(self):
		self.assertLess(line_sort_number("Line 8"), line_sort_number("Line 16"))
		self.assertEqual(line_sort_number("Line 8"), 8)
		self.assertEqual(line_sort_number("Line 16"), 16)

		line_8 = self._ensure_line("Sort Line 8", "SORT-LINE-8")
		line_16 = self._ensure_line("Sort Line 16", "SORT-LINE-16")
		self.assertEqual(frappe.db.get_value("Production Line", line_8, "line_number"), 8)
		self.assertEqual(frappe.db.get_value("Production Line", line_16, "line_number"), 16)

		results = production_line_query("Production Line", "Sort Line", "name", 0, 50, {})
		names = [row[0] for row in results if row[0] in {line_8, line_16}]
		self.assertEqual(names, [line_8, line_16])

	def _ensure_line(self, line_name: str, line_code: str) -> str:
		if frappe.db.exists("Production Line", line_code):
			doc = frappe.get_doc("Production Line", line_code)
			doc.line_name = line_name
			doc.save()
			return doc.name

		doc = frappe.get_doc(
			{
				"doctype": "Production Line",
				"line_name": line_name,
				"line_code": line_code,
				"is_active": 1,
			}
		)
		doc.insert()
		return doc.name
