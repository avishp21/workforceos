# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

from frappe.model.document import Document
from frappe.utils import cstr


class ItemMaster(Document):
	"""Item master identified by a generated ID, with a code entered by the user."""

	def validate(self) -> None:
		"""Trim the codes and names stored on the item."""
		self.item_code = cstr(self.item_code).strip()
		self.item_name = cstr(self.item_name).strip()
		if self.customer_part_number:
			self.customer_part_number = cstr(self.customer_part_number).strip()

		# A blank code is stored as null so several items can omit it.
		# MariaDB treats an empty string as a real unique value.
		if not self.item_code:
			self.item_code = None
