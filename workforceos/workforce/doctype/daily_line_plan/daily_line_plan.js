// Copyright (c) 2026, Avish and contributors
// For license information, please see license.txt

frappe.ui.form.on("Daily Line Plan", {
	refresh(frm) {
		frm.set_query("customer", "requirements", () => ({
			query: "workforceos.workforce.doctype.daily_line_plan.daily_line_plan.line_customer_query",
			filters: { production_line: frm.doc.line || "" },
		}));

		frm.set_query("workstation", "requirements", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			return {
				query: "workforceos.workforce.doctype.daily_production_plan.daily_production_plan.customer_workstation_query",
				filters: {
					customer: row.customer || "",
					production_line: frm.doc.line || "",
				},
			};
		});
	},
	line(frm) {
		(frm.doc.requirements || []).forEach((row) => {
			frappe.model.set_value(row.doctype, row.name, "customer", "");
			frappe.model.set_value(row.doctype, row.name, "workstation", "");
		});
	},
});

frappe.ui.form.on("Daily Line Requirement", {
	customer(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "workstation", "");
	},
});
