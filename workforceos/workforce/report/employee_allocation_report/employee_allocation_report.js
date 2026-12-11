frappe.query_reports["Employee Allocation Report"] = {
	filters: [
		{
			fieldname: "employee_id",
			label: __("Employee ID"),
			fieldtype: "Data",
		},
		{
			fieldname: "employee_name",
			label: __("Employee Name"),
			fieldtype: "Data",
		},
		{
			fieldname: "designation",
			label: __("Designation"),
			fieldtype: "Link",
			options: "Workforce Designation",
		},
		{
			fieldname: "production_line",
			label: __("Production Line"),
			fieldtype: "Link",
			options: "Production Line",
		},
		{
			fieldname: "workstation",
			label: __("Workstation"),
			fieldtype: "Link",
			options: "Workstation",
			get_query() {
				const production_line = frappe.query_report.get_filter_value("production_line");
				if (production_line) {
					return {
						filters: {
							production_line,
						},
					};
				}
				return {};
			},
		},
		{
			fieldname: "allocation_run",
			label: __("Allocation Run"),
			fieldtype: "Link",
			options: "Allocation Run",
		},
		{
			fieldname: "assigned_on",
			label: __("Assigned On"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.get_today(),
		},
	],
};
