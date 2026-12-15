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
	line_workstation_priority_add(frm, cdt, cdn) {
		assign_preference_order(frm, cdt, cdn);
	},
	production_line(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.workstation) {
			frappe.model.set_value(cdt, cdn, "workstation", "");
		}
		ensure_unique_preference_order(frm, cdt, cdn);
	},
});

function assign_preference_order(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const next = next_preference_order(frm, row.production_line, row.name);
	if (cint(row.preference_order) !== next) {
		frappe.model.set_value(cdt, cdn, "preference_order", next);
	}
}

function ensure_unique_preference_order(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const order = cint(row.preference_order);
	if (order && !preference_order_taken(frm, row.production_line, order, row.name)) {
		return;
	}
	const next = next_preference_order(frm, row.production_line, row.name);
	if (order !== next) {
		frappe.model.set_value(cdt, cdn, "preference_order", next);
	}
}

function next_preference_order(frm, production_line, current_name) {
	let max_order = 0;
	for (const row of frm.doc.line_workstation_priority || []) {
		if (row.name === current_name) {
			continue;
		}
		// A blank new row takes the next number in the table.
		// Once a line is chosen, the number only has to be unique on that line.
		if (production_line && row.production_line !== production_line) {
			continue;
		}
		max_order = Math.max(max_order, cint(row.preference_order));
	}
	return max_order + 1;
}

function preference_order_taken(frm, production_line, order, current_name) {
	if (!production_line || !order) {
		return false;
	}
	return (frm.doc.line_workstation_priority || []).some(
		(row) =>
			row.name !== current_name &&
			row.production_line === production_line &&
			cint(row.preference_order) === order
	);
}

function set_employee_name(frm) {
	const employee_name = [frm.doc.first_name, frm.doc.last_name].filter(Boolean).join(" ").trim();
	frm.set_value("employee_name", employee_name);
}
