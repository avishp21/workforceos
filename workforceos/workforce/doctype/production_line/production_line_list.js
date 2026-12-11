frappe.listview_settings["Production Line"] = {
	onload(listview) {
		const text_fields = ["name", "line_name", "line_code"];
		if (text_fields.includes(listview.sort_by)) {
			listview.sort_by = "line_number";
			listview.sort_order = "asc";
		}

		const sort_numerically = listview.on_sort_change.bind(listview);
		listview.on_sort_change = (sort_by, sort_order) => {
			if (text_fields.includes(sort_by)) {
				sort_by = "line_number";
				sort_order = "asc";
			}
			return sort_numerically(sort_by, sort_order);
		};
	},
};
