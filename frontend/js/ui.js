import { ApiError } from "./api.js";
import { h } from "./dom.js";

export const STATUS = {
  open: "Open",
  in_progress: "In progress",
  waiting: "Waiting on requester",
  resolved: "Resolved",
  closed: "Closed",
};
export const PRIORITY = { low: "Low", medium: "Medium", high: "High", critical: "Critical" };
export const SLA = {
  ok: "On time",
  at_risk: "At risk",
  breached: "Breached",
  met: "Met",
  met_late: "Met late",
  paused: "Paused",
  not_applicable: "N/A",
};
export const ROLE = { requester: "Requester", technician: "Technician", admin: "Administrator" };

export const isStaff = (user) => user.role === "technician" || user.role === "admin";

export function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString("en-US");
}

export const badge = (text, kind) => h("span", { class: `badge badge-${kind}` }, text);

export function slaBadge(sla) {
  const { response_status: r, resolution_status: s } = sla;
  const worst = [r, s].includes("breached")
    ? "breached"
    : [r, s].includes("at_risk")
      ? "at_risk"
      : sla.paused
        ? "paused"
        : s;
  return badge(SLA[worst], worst);
}

export function errorMessage(err) {
  return err instanceof ApiError ? err.message : "Unexpected error. Please try again.";
}

export const errorBox = (err) => h("p", { class: "alert", role: "alert" }, errorMessage(err));

export function field(label, control) {
  return h("label", { class: "field" }, h("span", {}, label), control);
}

export function select(options, value, props = {}) {
  const el = h(
    "select",
    props,
    options.map(([v, text]) => h("option", { value: v }, text)),
  );
  el.value = value;
  return el;
}
