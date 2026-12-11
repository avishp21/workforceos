frappe.query_reports["Unallocated Employees"] = {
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
			fieldname: "date",
			label: __("Date"),
			fieldtype: "Date",
			reqd: 1,
			default: frappe.datetime.get_today(),
		},
	],
};
