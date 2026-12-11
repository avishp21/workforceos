frappe.ui.form.on("Workforce Employee", {
	refresh(frm) {
		// Frappe hides the autoname field after the document is saved.
		// Employee Code must stay visible because it is the WorkforceOS identifier.
		frm.toggle_display("employee_code", true);
		const field = frm.get_field("employee_code");
		if (field && field.$input) {
			field.$input.prop("disabled", true);
		}

		frm.set_query("dedicated_workstation", () => {
			if (!frm.doc.dedicated_line) {
				return { filters: { name: ["=", ""] } };
			}
			return { filters: { production_line: frm.doc.dedicated_line } };
		});

		frm.set_query("workstation", "line_workstation_priority", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			if (!row.production_line) {
				return { filters: { name: ["=", ""] } };
			}
			return { filters: { production_line: row.production_line } };
		});
	},
	first_name(frm) {
		set_employee_name(frm);
	},
	last_name(frm) {
		set_employee_name(frm);
	},
	dedicated_line(frm) {
		if (frm.doc.dedicated_workstation) {
			frm.set_value("dedicated_workstation", "");
		}
	},
});

frappe.ui.form.on("Employee Line Workstation Priority", {
	production_line(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.workstation) {
			frappe.model.set_value(cdt, cdn, "workstation", "");
		}
	},
});

function set_employee_name(frm) {
	const employee_name = [frm.doc.first_name, frm.doc.last_name].filter(Boolean).join(" ").trim();
	frm.set_value("employee_name", employee_name);
}
