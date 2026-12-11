"""Home dashboard API for WorkforceOS."""

from __future__ import annotations

import frappe

from workforceos.services.home_dashboard_service import get_staffing_dashboard


@frappe.whitelist()
def get_staffing(date: str | None = None) -> dict:
	"""Return today's Present staffing picture for the home page."""
	frappe.has_permission("Workforce Attendance", "read", throw=True)
	return get_staffing_dashboard(date)
