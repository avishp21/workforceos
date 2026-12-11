frappe.call({
	method: "workforceos.api.home_dashboard.get_staffing",
	callback: function (response) {
		render_staffing(response.message || {});
	},
	error: function () {
		root_element.querySelector(".wos-date").textContent = "Could not load staffing";
	},
});

function render_staffing(data) {
	root_element.querySelector(".wos-date").textContent = data.date_label || "Today";
	render_metrics(data);
	render_lines(data.lines || []);
	render_unallocated(data);
	render_short_lines(data.short_lines || []);
}

function render_metrics(data) {
	var metrics = [
		{ label: "Present", value: data.present || 0 },
		{ label: "Assigned", value: data.assigned || 0 },
		{ label: "Unallocated", value: data.unallocated || 0, alert: (data.unallocated || 0) > 0 },
		{ label: "Open seats", value: data.open_seats || 0, alert: (data.open_seats || 0) > 0 },
		{ label: "Lines short", value: data.lines_short || 0, alert: (data.lines_short || 0) > 0 },
	];
	var html = metrics
		.map(function (metric) {
			return (
				'<div class="wos-metric' +
				(metric.alert ? " wos-metric-alert" : "") +
				'"><div class="wos-metric-value">' +
				escape_html(metric.value) +
				'</div><div class="wos-metric-label">' +
				escape_html(metric.label) +
				"</div></div>"
			);
		})
		.join("");
	root_element.querySelector(".wos-metrics").innerHTML = html;
}

function render_lines(lines) {
	var target = root_element.querySelector(".wos-lines");
	if (!lines.length) {
		target.innerHTML = '<div class="wos-empty">No line plan for today.</div>';
		return;
	}
	target.innerHTML = lines
		.map(function (line) {
			var required = line.required || 0;
			var assigned = line.assigned || 0;
			var open = line.open || 0;
			var width = required ? Math.round((assigned / required) * 100) : assigned ? 100 : 0;
			var state = open > 0 ? "short" : "covered";
			return (
				'<button type="button" class="wos-tile wos-tile-' +
				state +
				'"><span class="wos-tile-name">' +
				escape_html(line.line) +
				'</span><span class="wos-tile-count">' +
				escape_html(assigned) +
				"/" +
				escape_html(required) +
				'</span><span class="wos-track"><span class="wos-fill wos-fill-' +
				state +
				'" style="width:' +
				width +
				'%"></span></span></button>'
			);
		})
		.join("");
	target.querySelectorAll(".wos-tile").forEach(function (tile) {
		tile.addEventListener("click", function () {
			frappe.set_route("query-report", "Line Manpower Summary");
		});
	});
}

function render_unallocated(data) {
	var rows = data.unallocated_employees || [];
	var total = data.unallocated || 0;
	var target = root_element.querySelector(".wos-unallocated");
	var more = root_element.querySelector(".wos-more");
	if (!total) {
		target.innerHTML = '<div class="wos-empty">Everyone marked Present is assigned.</div>';
		more.hidden = true;
		return;
	}
	target.innerHTML = rows
		.map(function (row) {
			return (
				'<div class="wos-row" data-attendance="' +
				escape_html(row.attendance) +
				'"><div><div class="wos-row-id">' +
				escape_html(row.employee_id) +
				'</div><div class="wos-row-name">' +
				escape_html(row.employee_name) +
				'</div></div><div class="wos-row-reason">' +
				escape_html(row.reason) +
				"</div></div>"
			);
		})
		.join("");
	target.querySelectorAll(".wos-row").forEach(function (row) {
		row.addEventListener("click", function () {
			frappe.set_route("Form", "Workforce Attendance", row.getAttribute("data-attendance"));
		});
	});
	more.hidden = false;
	more.textContent = total > rows.length ? "View all " + total : "View all";
	more.onclick = function () {
		frappe.route_options = { date: data.date };
		frappe.set_route("query-report", "Unallocated Employees");
	};
}

function render_short_lines(rows) {
	var target = root_element.querySelector(".wos-short");
	if (!rows.length) {
		target.innerHTML = '<div class="wos-empty">Every line is covered.</div>';
		return;
	}
	target.innerHTML = rows
		.map(function (row) {
			return (
				'<div class="wos-row wos-short-row"><div class="wos-row-id">' +
				escape_html(row.line) +
				'</div><div class="wos-short-meta">' +
				escape_html(row.assigned) +
				" assigned · " +
				escape_html(row.open) +
				" open · " +
				escape_html(row.required) +
				" required</div></div>"
			);
		})
		.join("");
	target.querySelectorAll(".wos-row").forEach(function (row) {
		row.addEventListener("click", function () {
			frappe.set_route("query-report", "Line Manpower Summary");
		});
	});
}

function escape_html(value) {
	return String(value == null ? "" : value)
		.replace(/&/g, "&amp;")
		.replace(/</g, "&lt;")
		.replace(/>/g, "&gt;")
		.replace(/"/g, "&quot;");
}
