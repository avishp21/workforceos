// Copyright (c) 2026, Avish and contributors
// For license information, please see license.txt

frappe.ui.form.on("Daily Line Plan", {
	refresh(frm) {
		frm.set_query("workstation", "requirements", () => {
			return {
				filters: {
					production_line: frm.doc.line || "",
				},
			};
		});
	},
	line(frm) {
		(frm.doc.requirements || []).forEach((row) => {
			frappe.model.set_value(row.doctype, row.name, "workstation", "");
		});
	},
});
