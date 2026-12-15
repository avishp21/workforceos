frappe.listview_settings["Workforce Attendance"] = {
	hide_name_filter: true,
	onload(listview) {
		const today = frappe.datetime.get_today();
		const attendance_date = listview.page.fields_dict.attendance_date;
		if (!attendance_date || attendance_date.get_value() === today) {
			return;
		}
		attendance_date.set_value(today);
	},
};
