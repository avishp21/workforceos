"""Install the WorkforceOS home dashboard onto the WorkforceOS workspace."""

from __future__ import annotations

import json
from pathlib import Path

import frappe

BLOCK_NAME = "Workforce Staffing"
DASHBOARD_DIR = Path(__file__).resolve().parents[1] / "dashboard"


def ensure_home_dashboard() -> None:
	"""Create or refresh the staffing block and show it on the home workspace."""
	_ensure_custom_block()
	_apply_home_workspace()


def _ensure_custom_block() -> None:
	html = (DASHBOARD_DIR / "staffing_dashboard.html").read_text()
	style = (DASHBOARD_DIR / "staffing_dashboard.css").read_text()
	script = (DASHBOARD_DIR / "staffing_dashboard.js").read_text()
	if frappe.db.exists("Custom HTML Block", BLOCK_NAME):
		doc = frappe.get_doc("Custom HTML Block", BLOCK_NAME)
		doc.html = html
		doc.style = style
		doc.script = script
		doc.save(ignore_permissions=True)
		return

	doc = frappe.get_doc(
		{
			"doctype": "Custom HTML Block",
			"html": html,
			"style": style,
			"script": script,
		}
	)
	doc.name = BLOCK_NAME
	doc.insert(ignore_permissions=True)


def _apply_home_workspace() -> None:
	workspace = frappe.get_doc("Workspace", "WorkforceOS")
	workspace.content = json.dumps(
		[
			{
				"id": "wos_staffing",
				"type": "custom_block",
				"data": {"custom_block_name": BLOCK_NAME, "col": 12},
			}
		]
	)
	workspace.links = []
	workspace.shortcuts = []
	workspace.charts = []
	workspace.number_cards = []
	workspace.quick_lists = []
	workspace.custom_blocks = []
	workspace.append(
		"custom_blocks",
		{"custom_block_name": BLOCK_NAME, "label": BLOCK_NAME},
	)
	workspace.save(ignore_permissions=True)
