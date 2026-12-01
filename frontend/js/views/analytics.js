import { request } from "../api.js";
import { h } from "../dom.js";
import { PRIORITY, STATUS, errorBox, isStaff, select } from "../ui.js";

export function fmtDuration(seconds) {
  if (seconds == null) return "—";
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min`;
  const hrs = Math.floor(m / 60);
  if (hrs < 24) return `${hrs}h ${m % 60}min`;
  return `${Math.floor(hrs / 24)}d ${hrs % 24}h`;
}

const pct = (rate) => (rate == null ? "—" : `${Math.round(rate * 100)}%`);

const kpi = (label, value) => h("div", { class: "kpi" }, h("strong", {}, String(value)), h("span", { class: "muted" }, label));

// Widths/heights are set through CSSOM (allowed by our CSP); inline style attributes are not.
function bars(title, counts, labels) {
  const max = Math.max(1, ...Object.values(counts));
  return h(
    "section",
    { class: "card" },
    h("h2", {}, title),
    Object.entries(counts).map(([key, n]) => {
      const fill = h("div", { class: "bar-fill" });
      fill.style.width = `${(n / max) * 100}%`;
      return h("div", { class: "bar-row" }, h("span", {}, labels[key]), h("div", { class: "bar", "aria-hidden": "true" }, fill), h("strong", {}, String(n)));
    }),
  );
}

function slaCard(title, s) {
  return h(
    "section",
    { class: "card" },
    h("h2", {}, title),
    h("div", { class: "kpi" }, h("strong", {}, pct(s.compliance_rate)), h("span", { class: "muted" }, "cumprimento")),
    h("p", { class: "muted" }, `On time: ${s.met} · Late: ${s.met_late} · Breached: ${s.breached}`),
  );
}

function dailyChart(days) {
  const max = Math.max(1, ...days.map((d) => d.count));
  return h(
    "section",
    { class: "card" },
    h("h2", {}, "Tickets created per day"),
    h(
      "div",
      { class: "chart", role: "img", "aria-label": `Tickets created per day, total ${days.reduce((a, d) => a + d.count, 0)}` },
      days.map((d) => {
        const fill = h("div", { class: "col-fill" });
        fill.style.height = `${(d.count / max) * 100}%`;
        return h("div", { class: "col", title: `${d.date}: ${d.count}` }, fill);
      }),
    ),
  );
}

export async function render(view, ctx) {
  if (!isStaff(ctx.user)) {
    view.append(h("p", { class: "alert", role: "alert" }, "Restricted to support staff."));
    return;
  }
  const period = select([["7", "Last 7 days"], ["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last year"]], "30");
  const out = h("div");

  async function load() {
    out.replaceChildren(h("p", { class: "muted" }, "Loading…"));
    try {
      const d = await request("/analytics/summary", { query: { days: period.value } });
      out.replaceChildren(
        h(
          "div",
          { class: "kpis" },
          kpi("Created in period", d.totals.created),
          kpi("Resolved in period", d.totals.resolved),
          kpi("Open now", d.totals.open_now),
          kpi("Avg. first response time", fmtDuration(d.avg_first_response_seconds)),
          kpi("Avg. resolution time", fmtDuration(d.avg_resolution_seconds)),
        ),
        h("div", { class: "grid2" }, slaCard("First response SLA", d.sla.response), slaCard("Resolution SLA", d.sla.resolution)),
        h("div", { class: "grid2" }, bars("Current queue by status", d.by_status, STATUS), bars("Created in period by priority", d.by_priority, PRIORITY)),
        dailyChart(d.daily_created),
        h(
          "section",
          { class: "card" },
          h("h2", {}, "Workload (open tickets)"),
          d.workload.length === 0
            ? h("p", { class: "muted" }, "No open tickets.")
            : h("ul", { class: "timeline" }, d.workload.map((w) => h("li", {}, `${w.assignee ? w.assignee.email : "Unassigned"}: ${w.open_tickets}`))),
        ),
      );
    } catch (err) {
      out.replaceChildren(errorBox(err));
    }
  }

  period.addEventListener("change", load);
  view.append(h("div", { class: "page-head" }, h("h1", {}, "Analytics"), period), out);
  await load();
}
