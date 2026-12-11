"""Progressive workforce allocation for WorkforceOS.

Existing assignments for the date stay locked. A later run only places
employees who are not already assigned, using dedicated workstations first
and then line workstation preferences. Designation, skill, certification,
competency priority, and shift are not eligibility inputs.
"""

from __future__ import annotations

import hashlib
import traceback
from datetime import date, datetime
from time import perf_counter
from typing import Any

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_datetime, getdate, now

from workforceos.services.allocation_run_dashboard_service import (
	apply_dashboard_metrics,
	enrich_execution_stats,
)
from workforceos.utils.exceptions import AllocationError
from workforceos.workforce.doctype.production_line.production_line import line_sort_number

ACTIVE_ASSIGNMENT_STATUSES = ("Assigned", "Reassigned")
ELIGIBLE_ATTENDANCE_STATUSES = ("Present", "Late", "Half Day")
LOCK_WAIT_SECONDS = 60
MISSING_CHECKIN = datetime(9999, 12, 31, 23, 59, 59)


class AllocationService:
	"""Orchestrates progressive workforce allocation."""

	def allocate(self, allocation_date: str | date, shift: str | None = None) -> Document:
		"""Run workforce allocation for a date.

		Args:
			allocation_date: Business date for allocation.
			shift: Unused. Kept so older callers do not break.

		Returns:
			The Allocation Run document.
		"""
		del shift
		allocation_date = getdate(allocation_date)

		run = self._create_allocation_run(allocation_date)
		started_at = perf_counter()
		lock_name = None

		try:
			lock_name = self._acquire_scope_lock(allocation_date)
			result = self._execute_allocation(run, allocation_date)
			summary = self._build_summary(run, allocation_date, result)
			run._allocation_summary = summary
			self._finalize_success(run, result, started_at)
		except Exception:
			self._finalize_failure(run, started_at)
		finally:
			frappe.db.commit()
			if lock_name:
				self._release_scope_lock(lock_name)

		return run

	def allocate_on_attendance(self, attendance_name: str) -> Document | None:
		"""Place one employee when their attendance record is created.

		Uses the same workstation rules as a manual run, and only this employee.
		Returns no run when the employee is not eligible or the date has no
		workstation plan. Attendance creation is left intact either way.
		"""
		attendance = frappe.db.get_value(
			"Workforce Attendance",
			attendance_name,
			["name", "employee", "attendance_date", "status", "in_time", "is_allocated"],
			as_dict=True,
		)
		if not attendance or not attendance.employee or not attendance.attendance_date:
			return None

		allocation_date = getdate(attendance.attendance_date)
		employee = self._get_employee_map({attendance.employee}).get(attendance.employee)
		if self._skip_reason(employee, attendance, self._get_assigned_employees(allocation_date)):
			return None

		try:
			plans, demands = self._get_workstation_demand(allocation_date)
		except AllocationError:
			return None

		run = self._create_allocation_run(allocation_date)
		run.remarks = _("Created when attendance {0} was saved.").format(attendance_name)
		started_at = perf_counter()
		lock_name = None

		try:
			lock_name = self._acquire_scope_lock(allocation_date)
			result = self._execute_attendance_allocation(
				run=run,
				allocation_date=allocation_date,
				employee=employee,
				attendance=attendance,
				plans=plans,
				demands=demands,
			)
			run._allocation_summary = self._build_summary(run, allocation_date, result)
			self._finalize_success(run, result, started_at)
		except Exception:
			self._finalize_failure(run, started_at)
		finally:
			if not frappe.flags.in_test:
				frappe.db.commit()
			if lock_name:
				self._release_scope_lock(lock_name)

		return run

	def allocate_workforce(
		self,
		target_date: date,
		plan_id: str | None = None,
		options: dict[str, Any] | None = None,
	) -> Document:
		"""Backward-compatible wrapper for allocation execution."""
		del plan_id, options
		return self.allocate(target_date)

	def get_allocation(self, target_date: date, allocation_id: str | None = None) -> Document | None:
		"""Retrieve an allocation run."""
		if allocation_id:
			if not frappe.db.exists("Allocation Run", allocation_id):
				return None
			return frappe.get_doc("Allocation Run", allocation_id)

		name = frappe.db.get_value(
			"Allocation Run",
			{"allocation_date": target_date},
			"name",
			order_by="creation desc",
		)
		return frappe.get_doc("Allocation Run", name) if name else None

	def reallocate(
		self,
		target_date: date,
		overrides: list[dict[str, Any]] | None = None,
		reason: str | None = None,
	) -> Document:
		"""Re-run allocation for a date. Existing assignments stay locked."""
		del overrides, reason
		return self.allocate(target_date)

	def get_allocation_status(self, allocation_id: str) -> dict[str, Any]:
		"""Return the current status of an allocation run."""
		run = frappe.get_doc("Allocation Run", allocation_id)
		return {
			"name": run.name,
			"status": run.status,
			"assignments_created": run.assignments_created,
			"total_shortage": run.total_shortage,
		}

	def cancel_allocation(self, allocation_id: str, reason: str | None = None) -> dict[str, Any]:
		"""Cancel an in-progress allocation run."""
		run = frappe.get_doc("Allocation Run", allocation_id)
		run.status = "Failed"
		if reason:
			run.remarks = reason
		run.completed_on = now()
		run.save(ignore_permissions=True)
		frappe.db.commit()
		return {"name": run.name, "status": run.status}

	def _create_allocation_run(self, allocation_date: date) -> Document:
		"""Create and persist a new allocation run."""
		run = frappe.get_doc(
			{
				"doctype": "Allocation Run",
				"allocation_date": allocation_date,
				"status": "Running",
				"started_on": now(),
			}
		)
		run.insert(ignore_permissions=True)
		if not frappe.flags.in_test:
			frappe.db.commit()
		return run

	def _execute_allocation(self, run: Document, allocation_date: date) -> dict[str, Any]:
		"""Place only newly available employees onto open workstation capacity."""
		plans, demands = self._get_workstation_demand(allocation_date)
		self._apply_locked_occupancy(demands, allocation_date)

		attendance_by_employee = self._get_attendance_by_employee(allocation_date)
		employee_map = self._get_employee_map(set(attendance_by_employee))
		assigned_employees = self._get_assigned_employees(allocation_date)
		preferences_by_employee = self._get_preferences_by_employee(set(employee_map))
		line_numbers = self._get_line_numbers(demands, preferences_by_employee, employee_map)

		candidates: list[dict[str, Any]] = []
		skipped = 0
		for employee_name, attendance in attendance_by_employee.items():
			employee = employee_map.get(employee_name)
			if self._skip_reason(employee, attendance, assigned_employees):
				skipped += 1
				continue
			candidates.append({"employee": employee, "attendance": attendance})

		candidates.sort(key=self._checkin_sort_key)
		assignments_created = 0
		unallocated: list[dict[str, str]] = []

		for candidate in candidates:
			employee = candidate["employee"]
			preferences = self._sorted_preferences(
				preferences_by_employee.get(employee["name"], []),
				line_numbers,
			)
			placement = self._place_employee(
				run=run,
				employee=employee,
				attendance=candidate["attendance"],
				preferences=preferences,
				demands=demands,
				allocation_date=allocation_date,
			)
			if placement == "assigned":
				assignments_created += 1
				assigned_employees.add(employee["name"])
				continue
			if placement == "already_assigned":
				skipped += 1
				assigned_employees.add(employee["name"])
				continue

			reason = self._unallocation_reason(employee, preferences, demands)
			self._log_decision(
				run=run,
				employee=employee,
				production_line=None,
				decision="Rejected",
				reason=reason,
			)
			unallocated.append(
				{
					"employee": employee.get("employee_name") or employee["name"],
					"reason": reason,
				}
			)

		stats = self._build_stats(
			plans=plans,
			demands=demands,
			assignments_created=assignments_created,
			candidates=candidates,
			unallocated=unallocated,
			skipped=skipped,
		)
		return stats

	def _execute_attendance_allocation(
		self,
		run: Document,
		allocation_date: date,
		employee: dict[str, Any],
		attendance: dict[str, Any],
		plans: list[Document],
		demands: dict[tuple[str, str], dict[str, Any]],
	) -> dict[str, Any]:
		"""Place the attendance employee without moving anyone already assigned."""
		self._apply_locked_occupancy(demands, allocation_date)
		assigned_employees = self._get_assigned_employees(allocation_date)
		if self._skip_reason(employee, attendance, assigned_employees):
			return self._build_stats(plans, demands, 0, [], [], skipped=1)

		preferences_by_employee = self._get_preferences_by_employee({employee["name"]})
		line_numbers = self._get_line_numbers(
			demands,
			preferences_by_employee,
			{employee["name"]: employee},
		)
		preferences = self._sorted_preferences(
			preferences_by_employee.get(employee["name"], []),
			line_numbers,
		)
		placement = self._place_employee(
			run=run,
			employee=employee,
			attendance=attendance,
			preferences=preferences,
			demands=demands,
			allocation_date=allocation_date,
		)
		if placement == "assigned":
			return self._build_stats(plans, demands, 1, [{"employee": employee}], [], skipped=0)
		if placement == "already_assigned":
			return self._build_stats(plans, demands, 0, [], [], skipped=1)

		reason = self._unallocation_reason(employee, preferences, demands)
		self._log_decision(
			run=run,
			employee=employee,
			production_line=None,
			decision="Rejected",
			reason=reason,
		)
		unallocated = [{"employee": employee.get("employee_name") or employee["name"], "reason": reason}]
		return self._build_stats(
			plans,
			demands,
			0,
			[{"employee": employee, "attendance": attendance}],
			unallocated,
			skipped=0,
		)

	def _get_workstation_demand(
		self, allocation_date: date
	) -> tuple[list[Document], dict[tuple[str, str], dict[str, Any]]]:
		"""Load workstation capacity from daily line plans for this date."""
		plans = self._get_daily_line_plans(allocation_date)
		if not plans:
			raise AllocationError(_("No Daily Line Plans found for {0}").format(allocation_date))

		demands: dict[tuple[str, str], dict[str, Any]] = {}
		for plan in plans:
			for requirement in plan.requirements:
				workstation = requirement.workstation
				required = cint(requirement.required_manpower)
				if not workstation or required <= 0:
					continue

				key = (plan.line, workstation)
				slot = demands.get(key)
				if slot:
					slot["required"] += required
					continue

				demands[key] = {
					"production_line": plan.line,
					"workstation": workstation,
					"required": required,
					"occupied": 0,
					"remaining": required,
					"plan_name": plan.name,
				}

		if not demands:
			raise AllocationError(
				_(
					"No workstation requirements found for {0}. Add a workstation and required manpower on the Daily Line Plan."
				).format(allocation_date)
			)

		return plans, demands

	def _get_daily_line_plans(self, allocation_date: date) -> list[Document]:
		"""Load daily line plans for the allocation date."""
		plan_names = frappe.get_all(
			"Daily Line Plan",
			filters={"date": allocation_date},
			pluck="name",
		)
		return [frappe.get_doc("Daily Line Plan", name) for name in plan_names]

	def _apply_locked_occupancy(
		self,
		demands: dict[tuple[str, str], dict[str, Any]],
		allocation_date: date,
	) -> None:
		"""Count existing active assignments as occupied capacity."""
		for row in self._get_active_assignments(allocation_date):
			if not row.workstation:
				continue
			slot = demands.get((row.production_line, row.workstation))
			if not slot:
				continue
			slot["occupied"] += 1

		for slot in demands.values():
			slot["remaining"] = max(slot["required"] - slot["occupied"], 0)

	def _get_active_assignments(self, allocation_date: date) -> list[dict[str, Any]]:
		"""Return locked assignments for this date."""
		return frappe.get_all(
			"Employee Assignment",
			filters={
				"assignment_date": allocation_date,
				"assignment_status": ["in", list(ACTIVE_ASSIGNMENT_STATUSES)],
			},
			fields=["name", "employee", "production_line", "workstation", "assignment_status"],
		)

	def _get_assigned_employees(self, allocation_date: date) -> set[str]:
		"""Return employees who already hold a locked assignment."""
		return {row.employee for row in self._get_active_assignments(allocation_date)}

	def _get_attendance_by_employee(self, allocation_date: date) -> dict[str, dict[str, Any]]:
		"""Pick one attendance row per employee, preferring a present status."""
		records = frappe.get_all(
			"Workforce Attendance",
			filters={"attendance_date": allocation_date},
			fields=["name", "employee", "status", "in_time", "is_allocated"],
		)
		chosen: dict[str, dict[str, Any]] = {}
		for record in records:
			current = chosen.get(record.employee)
			if current is None or self._attendance_rank(record) < self._attendance_rank(current):
				chosen[record.employee] = record
		return chosen

	def _attendance_rank(self, attendance: dict[str, Any]) -> tuple[Any, ...]:
		"""Rank attendance rows so a present status and earlier check-in win."""
		status_rank = 0 if attendance.get("status") in ELIGIBLE_ATTENDANCE_STATUSES else 1
		return (status_rank, self._checkin_value(attendance.get("in_time")))

	def _get_employee_map(self, employee_names: set[str]) -> dict[str, dict[str, Any]]:
		"""Load workforce employees keyed by name."""
		if not employee_names:
			return {}

		employees = frappe.get_all(
			"Workforce Employee",
			filters={"name": ["in", list(employee_names)]},
			fields=[
				"name",
				"employee_name",
				"employee_id",
				"status",
				"dedicated_line",
				"dedicated_workstation",
			],
		)
		return {employee.name: employee for employee in employees}

	def _get_preferences_by_employee(
		self, employee_names: set[str]
	) -> dict[str, list[dict[str, Any]]]:
		"""Load line workstation preferences grouped by employee."""
		if not employee_names:
			return {}

		rows = frappe.get_all(
			"Employee Line Workstation Priority",
			filters={
				"parent": ["in", list(employee_names)],
				"parenttype": "Workforce Employee",
			},
			fields=["parent", "production_line", "workstation", "preference_order"],
		)
		grouped: dict[str, list[dict[str, Any]]] = {}
		for row in rows:
			grouped.setdefault(row.parent, []).append(
				{
					"production_line": row.production_line,
					"workstation": row.workstation,
					"preference_order": cint(row.preference_order) or 9999,
				}
			)
		return grouped

	def _get_line_numbers(
		self,
		demands: dict[tuple[str, str], dict[str, Any]],
		preferences_by_employee: dict[str, list[dict[str, Any]]],
		employee_map: dict[str, dict[str, Any]],
	) -> dict[str, int]:
		"""Return production line numbers used to order preferences."""
		line_names = {slot["production_line"] for slot in demands.values()}
		for preferences in preferences_by_employee.values():
			line_names.update(row["production_line"] for row in preferences if row.get("production_line"))
		for employee in employee_map.values():
			if employee.get("dedicated_line"):
				line_names.add(employee.dedicated_line)

		if not line_names:
			return {}

		rows = frappe.get_all(
			"Production Line",
			filters={"name": ["in", list(line_names)]},
			fields=["name", "line_number", "line_name"],
		)
		return {
			row.name: row.line_number if row.line_number is not None else line_sort_number(row.line_name or row.name)
			for row in rows
		}

	def _sorted_preferences(
		self,
		preferences: list[dict[str, Any]],
		line_numbers: dict[str, int],
	) -> list[dict[str, Any]]:
		"""Walk lines in line-number order, and preference order inside each line.

		This matches the order stored on the employee. Preference order is only
		compared with other workstations on the same production line.
		"""
		return sorted(
			preferences,
			key=lambda row: (
				line_numbers.get(row["production_line"], line_sort_number(row["production_line"])),
				row["preference_order"],
				row["workstation"] or "",
			),
		)

	def _skip_reason(
		self,
		employee: dict[str, Any] | None,
		attendance: dict[str, Any],
		assigned_employees: set[str],
	) -> str | None:
		"""Return why this attendance row is outside the new-employee pool."""
		if not employee:
			return _("Employee Missing")
		if employee.get("name") in assigned_employees:
			return _("Already Assigned")
		if employee.get("status") != "Active":
			return _("Inactive Employee")
		if attendance.get("status") not in ELIGIBLE_ATTENDANCE_STATUSES:
			return _("Attendance Missing")
		return None

	def _checkin_sort_key(self, candidate: dict[str, Any]) -> tuple[Any, ...]:
		"""Order newly available employees by check-in time, then employee id."""
		employee = candidate["employee"]
		return (
			self._checkin_value(candidate["attendance"].get("in_time")),
			(employee.get("employee_id") or employee.get("name") or "").upper(),
			employee.get("employee_name") or "",
		)

	def _checkin_value(self, in_time: Any) -> datetime:
		"""Return a comparable check-in timestamp. Missing punches sort last."""
		if not in_time:
			return MISSING_CHECKIN
		return get_datetime(in_time)

	def _place_employee(
		self,
		run: Document,
		employee: dict[str, Any],
		attendance: dict[str, Any],
		preferences: list[dict[str, Any]],
		demands: dict[tuple[str, str], dict[str, Any]],
		allocation_date: date,
	) -> str:
		"""Assign the employee to the first open dedicated or preferred workstation."""
		for target in self._placement_targets(employee, preferences):
			slot = demands.get((target["production_line"], target["workstation"]))
			if not slot or slot["remaining"] <= 0:
				continue

			result = self._reserve_workstation(
				run=run,
				employee=employee,
				attendance=attendance,
				slot=slot,
				target=target,
				allocation_date=allocation_date,
			)
			if result in ("assigned", "already_assigned"):
				return result

		return "unallocated"

	def _placement_targets(
		self,
		employee: dict[str, Any],
		preferences: list[dict[str, Any]],
	) -> list[dict[str, Any]]:
		"""Dedicated workstation first, then configured preferences. Nothing else."""
		targets: list[dict[str, Any]] = []
		dedicated_line = employee.get("dedicated_line")
		dedicated_workstation = employee.get("dedicated_workstation")
		if dedicated_line and dedicated_workstation:
			targets.append(
				{
					"production_line": dedicated_line,
					"workstation": dedicated_workstation,
					"source": "dedicated",
					"preference_order": None,
				}
			)

		for preference in preferences:
			if (
				preference["production_line"] == dedicated_line
				and preference["workstation"] == dedicated_workstation
			):
				continue
			targets.append(
				{
					"production_line": preference["production_line"],
					"workstation": preference["workstation"],
					"source": "preference",
					"preference_order": preference["preference_order"],
				}
			)
		return targets

	def _reserve_workstation(
		self,
		run: Document,
		employee: dict[str, Any],
		attendance: dict[str, Any],
		slot: dict[str, Any],
		target: dict[str, Any],
		allocation_date: date,
	) -> str:
		"""Recheck capacity under row locks, then create the assignment."""
		self._lock_reservation_rows(slot["plan_name"], attendance["name"])
		if self._has_active_assignment(employee["name"], allocation_date):
			return "already_assigned"

		occupied = self._count_occupying(
			allocation_date,
			slot["production_line"],
			slot["workstation"],
		)
		slot["occupied"] = occupied
		slot["remaining"] = max(slot["required"] - occupied, 0)
		if slot["remaining"] <= 0:
			return "full"

		reason = self._selection_reason(target)
		try:
			self._create_assignment(
				run=run,
				allocation_date=allocation_date,
				employee=employee["name"],
				production_line=slot["production_line"],
				workstation=slot["workstation"],
				selection_reason=reason,
			)
		except frappe.ValidationError:
			if self._has_active_assignment(employee["name"], allocation_date):
				return "already_assigned"
			raise

		self._mark_attendance_allocated(attendance["name"], slot["production_line"])
		slot["occupied"] += 1
		slot["remaining"] -= 1
		self._log_decision(
			run=run,
			employee=employee,
			production_line=slot["production_line"],
			decision="Allocated",
			reason=reason,
		)
		return "assigned"

	def _lock_reservation_rows(self, plan_name: str, attendance_name: str) -> None:
		"""Lock the plan and attendance rows before reserving capacity."""
		frappe.db.sql(
			"SELECT `name` FROM `tabDaily Line Plan` WHERE `name` = %s FOR UPDATE",
			plan_name,
		)
		frappe.db.sql(
			"SELECT `name` FROM `tabWorkforce Attendance` WHERE `name` = %s FOR UPDATE",
			attendance_name,
		)

	def _has_active_assignment(self, employee: str, allocation_date: date) -> bool:
		"""Return whether the employee already has a locked assignment."""
		return bool(
			frappe.db.exists(
				"Employee Assignment",
				{
					"employee": employee,
					"assignment_date": allocation_date,
					"assignment_status": ["in", list(ACTIVE_ASSIGNMENT_STATUSES)],
				},
			)
		)

	def _count_occupying(
		self,
		allocation_date: date,
		production_line: str,
		workstation: str,
	) -> int:
		"""Count locked assignments currently using a workstation."""
		return cint(
			frappe.db.count(
				"Employee Assignment",
				{
					"assignment_date": allocation_date,
					"production_line": production_line,
					"workstation": workstation,
					"assignment_status": ["in", list(ACTIVE_ASSIGNMENT_STATUSES)],
				},
			)
		)

	def _selection_reason(self, target: dict[str, Any]) -> str:
		"""Explain why this workstation was chosen."""
		if target["source"] == "dedicated":
			return _("Assigned to dedicated workstation {0}.").format(target["workstation"])
		return _("Assigned using workstation preference order {0}.").format(target["preference_order"])

	def _unallocation_reason(
		self,
		employee: dict[str, Any],
		preferences: list[dict[str, Any]],
		demands: dict[tuple[str, str], dict[str, Any]],
	) -> str:
		"""Explain why a newly available employee was left unallocated."""
		dedicated_line = employee.get("dedicated_line")
		dedicated_workstation = employee.get("dedicated_workstation")
		has_dedicated = bool(dedicated_line and dedicated_workstation)
		dedicated_slot = demands.get((dedicated_line, dedicated_workstation)) if has_dedicated else None
		preference_slots = [
			demands[(row["production_line"], row["workstation"])]
			for row in preferences
			if (row["production_line"], row["workstation"]) in demands
			and (row["production_line"], row["workstation"]) != (dedicated_line, dedicated_workstation)
		]
		considered = ([dedicated_slot] if dedicated_slot else []) + preference_slots
		if considered and all(slot["remaining"] <= 0 for slot in considered):
			return _("Workstation capacity is full")

		if has_dedicated and not dedicated_slot and not preferences:
			return _("Dedicated workstation is outside the active production plan")

		if not has_dedicated and not preferences:
			return _("No workstation preference configured")

		return _("Workstation is outside the active production plan")

	def _create_assignment(
		self,
		run: Document,
		allocation_date: date,
		employee: str,
		production_line: str,
		workstation: str,
		selection_reason: str,
	) -> Document:
		"""Create an automatic employee assignment for one workstation."""
		assignment = frappe.get_doc(
			{
				"doctype": "Employee Assignment",
				"allocation_run": run.name,
				"assignment_date": allocation_date,
				"employee": employee,
				"production_line": production_line,
				"workstation": workstation,
				"assignment_status": "Assigned",
				"assignment_type": "Auto",
				"selection_reason": selection_reason,
			}
		)
		assignment.insert(ignore_permissions=True)
		return assignment

	def _mark_attendance_allocated(self, attendance_name: str, production_line: str) -> None:
		"""Mark attendance as allocated to a production line."""
		attendance = frappe.get_doc("Workforce Attendance", attendance_name)
		attendance.is_allocated = 1
		attendance.allocated_line = production_line
		attendance.save(ignore_permissions=True)

	def _log_decision(
		self,
		run: Document,
		employee: dict[str, Any],
		production_line: str | None,
		decision: str,
		reason: str,
	) -> None:
		"""Store the placement or rejection reason for this run."""
		frappe.get_doc(
			{
				"doctype": "Employee Allocation Evaluation",
				"allocation_run": run.name,
				"employee": employee["name"],
				"employee_name": employee.get("employee_name") or employee["name"],
				"production_line": production_line,
				"final_decision": decision,
				"evaluation_status": "Completed",
				"selection_reason": reason,
				"rules_evaluated": 0,
			}
		).insert(ignore_permissions=True)

	def _build_stats(
		self,
		plans: list[Document],
		demands: dict[tuple[str, str], dict[str, Any]],
		assignments_created: int,
		candidates: list[dict[str, Any]],
		unallocated: list[dict[str, str]],
		skipped: int,
	) -> dict[str, Any]:
		"""Summarize required, occupied, and still-open workstation capacity."""
		line_summaries: dict[str, dict[str, Any]] = {}
		total_required = 0
		total_allocated = 0
		for slot in demands.values():
			total_required += slot["required"]
			total_allocated += slot["occupied"]
			line_summary = line_summaries.setdefault(
				slot["production_line"],
				{
					"line": slot["production_line"],
					"line_label": self._get_line_label(slot["production_line"]),
					"required": 0,
					"allocated": 0,
				},
			)
			line_summary["required"] += slot["required"]
			line_summary["allocated"] += slot["occupied"]

		stats = {
			"total_required": total_required,
			"total_allocated": total_allocated,
			"total_shortage": max(total_required - total_allocated, 0),
			"assignments_created": assignments_created,
			"lines_processed": len(line_summaries),
			"line_summaries": sorted(
				line_summaries.values(),
				key=lambda item: (
					line_sort_number(item.get("line_label") or item.get("line")),
					item.get("line_label") or "",
				),
			),
			"unallocated_employees": sorted(unallocated, key=lambda item: item["employee"]),
			"evaluation_metrics": {
				"employees_evaluated": len(candidates),
				"employees_allocated": assignments_created,
				"employees_rejected": len(unallocated),
				"employees_skipped": skipped,
				"certified_allocations": 0,
				"non_certified_allocations": 0,
			},
		}
		enrich_execution_stats(stats, plans)
		stats["total_workstations"] = len(demands)
		stats["production_lines_processed"] = len(line_summaries)
		stats["lines_processed"] = len(line_summaries)
		return stats

	def _acquire_scope_lock(self, allocation_date: date) -> str:
		"""Serialize allocation runs for one date."""
		token = hashlib.sha1(f"{allocation_date}".encode()).hexdigest()[:24]
		lock_name = f"wos_alloc_{token}"
		acquired = frappe.db.sql("SELECT GET_LOCK(%s, %s)", (lock_name, LOCK_WAIT_SECONDS))
		if not acquired or cint(acquired[0][0]) != 1:
			raise AllocationError(
				_("Another allocation is already running for {0}. Try again when it finishes.").format(
					allocation_date
				)
			)
		return lock_name

	def _release_scope_lock(self, lock_name: str) -> None:
		"""Release the date allocation lock."""
		frappe.db.sql("SELECT RELEASE_LOCK(%s)", lock_name)

	def _finalize_success(self, run: Document, stats: dict[str, Any], started_at: float) -> None:
		"""Update allocation run after successful execution."""
		execution_time_seconds = round(perf_counter() - started_at, 2)
		apply_dashboard_metrics(run, stats, execution_time_seconds)
		run.status = "Completed"
		run.completed_on = now()
		run.save(ignore_permissions=True)

	def _finalize_failure(self, run: Document, started_at: float) -> None:
		"""Update allocation run after a failed execution."""
		run.status = "Failed"
		run.completed_on = now()
		run.execution_time_seconds = round(perf_counter() - started_at, 2)
		run.error_log = traceback.format_exc()
		run.save(ignore_permissions=True)

	def _build_summary(
		self,
		run: Document,
		allocation_date: date,
		result: dict[str, Any],
	) -> dict[str, Any]:
		"""Build a structured allocation summary for display."""
		return {
			"run": run.run_name or run.name,
			"date": str(allocation_date),
			"required": result.get("total_required", 0),
			"allocated": result.get("total_allocated", 0),
			"shortage": result.get("total_shortage", 0),
			"lines": result.get("line_summaries", []),
			"unallocated_employees": result.get("unallocated_employees", []),
		}

	def _get_line_label(self, production_line: str) -> str:
		"""Return a display label for a production line."""
		return frappe.db.get_value("Production Line", production_line, "line_name") or production_line
