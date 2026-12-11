"""Today's staffing picture for the WorkforceOS home page.

Counts and lists include attendance marked Present. Late and Half Day
are left out of this page.
"""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import formatdate, getdate, today

from workforceos.workforce.doctype.production_line.production_line import line_sort_number

ACTIVE_ASSIGNMENT_STATUSES = ("Assigned", "Reassigned")
UNALLOCATED_PREVIEW = 5


def get_staffing_dashboard(target_date: str | None = None) -> dict[str, Any]:
	"""Build the home dashboard for one date. Defaults to today."""
	allocation_date = getdate(target_date or today())
	present_rows = _present_employees(allocation_date)
	assigned_by_employee = _assignments_for_present(allocation_date)
	required_by_line = _required_by_line(allocation_date)

	assigned_by_line: dict[str, int] = {}
	for production_line in assigned_by_employee.values():
		assigned_by_line[production_line] = assigned_by_line.get(production_line, 0) + 1

	line_names = set(required_by_line) | set(assigned_by_line)
	lines = []
	for production_line in sorted(line_names, key=line_sort_number):
		required = int(required_by_line.get(production_line) or 0)
		assigned = int(assigned_by_line.get(production_line) or 0)
		lines.append(
			{
				"line": production_line,
				"required": required,
				"assigned": assigned,
				"open": max(required - assigned, 0),
			}
		)

	reasons = _rejection_reasons(allocation_date, [row["employee"] for row in present_rows])
	unallocated = []
	for row in present_rows:
		if row["employee"] in assigned_by_employee:
			continue
		unallocated.append(
			{
				"attendance": row["attendance"],
				"employee": row["employee"],
				"employee_id": row["employee_id"],
				"employee_name": row["employee_name"],
				"reason": reasons.get(row["employee"]) or _("Not placed"),
			}
		)

	short_lines = [line for line in lines if line["open"] > 0]
	return {
		"date": str(allocation_date),
		"date_label": formatdate(allocation_date),
		"present": len(present_rows),
		"assigned": len(assigned_by_employee),
		"unallocated": len(unallocated),
		"open_seats": sum(line["open"] for line in lines),
		"lines_short": len(short_lines),
		"lines": lines,
		"unallocated_employees": unallocated[:UNALLOCATED_PREVIEW],
		"short_lines": short_lines,
	}


def _present_employees(allocation_date) -> list[dict[str, Any]]:
	"""One row per employee marked Present. The earliest check-in is kept."""
	rows = frappe.db.sql(
		"""
		SELECT
			wa.name AS attendance,
			wa.employee,
			wa.in_time,
			emp.employee_id,
			emp.employee_name
		FROM `tabWorkforce Attendance` wa
		INNER JOIN `tabWorkforce Employee` emp ON emp.name = wa.employee
		WHERE wa.attendance_date = %s
			AND wa.status = 'Present'
			AND wa.docstatus < 2
		ORDER BY wa.in_time ASC, emp.employee_id ASC
		""",
		allocation_date,
		as_dict=True,
	)
	seen: set[str] = set()
	present: list[dict[str, Any]] = []
	for row in rows:
		if row.employee in seen:
			continue
		seen.add(row.employee)
		present.append(
			{
				"attendance": row.attendance,
				"employee": row.employee,
				"employee_id": row.employee_id or row.employee,
				"employee_name": row.employee_name or row.employee_id or row.employee,
			}
		)
	return present


def _assignments_for_present(allocation_date) -> dict[str, str]:
	"""Map each Present employee to the line of their active assignment."""
	rows = frappe.db.sql(
		"""
		SELECT ea.employee, ea.production_line
		FROM `tabEmployee Assignment` ea
		INNER JOIN `tabWorkforce Attendance` wa
			ON wa.employee = ea.employee
			AND wa.attendance_date = ea.assignment_date
			AND wa.status = 'Present'
			AND wa.docstatus < 2
		WHERE ea.assignment_date = %s
			AND ea.assignment_status IN %s
			AND ea.docstatus < 2
		""",
		(allocation_date, ACTIVE_ASSIGNMENT_STATUSES),
		as_dict=True,
	)
	assigned: dict[str, str] = {}
	for row in rows:
		assigned.setdefault(row.employee, row.production_line)
	return assigned


def _required_by_line(allocation_date) -> dict[str, int]:
	"""Sum required manpower from daily line plans."""
	rows = frappe.db.sql(
		"""
		SELECT dlp.line AS production_line, COALESCE(SUM(dlr.required_manpower), 0) AS required_manpower
		FROM `tabDaily Line Plan` dlp
		INNER JOIN `tabDaily Line Requirement` dlr ON dlr.parent = dlp.name
		WHERE dlp.date = %s
			AND dlp.docstatus < 2
		GROUP BY dlp.line
		""",
		allocation_date,
		as_dict=True,
	)
	return {row.production_line: int(row.required_manpower or 0) for row in rows if row.production_line}


def _rejection_reasons(allocation_date, employees: list[str]) -> dict[str, str]:
	"""Latest rejection reason recorded for each employee on this date."""
	if not employees:
		return {}
	rows = frappe.db.sql(
		"""
		SELECT eae.employee, eae.selection_reason
		FROM `tabEmployee Allocation Evaluation` eae
		INNER JOIN `tabAllocation Run` ar ON ar.name = eae.allocation_run
		WHERE ar.allocation_date = %s
			AND eae.final_decision = 'Rejected'
			AND eae.employee IN %s
		ORDER BY eae.creation DESC
		""",
		(allocation_date, tuple(employees)),
		as_dict=True,
	)
	reasons: dict[str, str] = {}
	for row in rows:
		if row.employee not in reasons and row.selection_reason:
			reasons[row.employee] = row.selection_reason
	return reasons
