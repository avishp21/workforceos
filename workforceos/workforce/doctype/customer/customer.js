frappe.ui.form.on("Customer", {
	refresh(frm) {
		frm.set_query("production_line", "line_workstations", () => ({
			filters: { is_active: 1 },
		}));

		frm.set_query("workstation", "line_workstations", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			if (!row.production_line) {
				return { filters: { name: ["=", ""] } };
			}
			return {
				filters: {
					production_line: row.production_line,
					is_active: 1,
				},
			};
		});
	},
});

frappe.ui.form.on("Customer Line Workstation", {
	production_line(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.workstation) {
			frappe.model.set_value(cdt, cdn, "workstation", "");
		}
	},
});
