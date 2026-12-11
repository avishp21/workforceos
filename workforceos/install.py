# Copyright (c) 2026, WorkforceOS and contributors
# For license information, please see license.txt

from workforceos.workforce.setup.default_allocation_rules import create_default_allocation_rules
from workforceos.workforce.setup.home_dashboard import ensure_home_dashboard


def after_install() -> None:
	"""Seed default allocation rules and the home dashboard."""
	create_default_allocation_rules()
	ensure_home_dashboard()


def after_migrate() -> None:
	"""Keep the home dashboard block in step with the app files."""
	ensure_home_dashboard()
