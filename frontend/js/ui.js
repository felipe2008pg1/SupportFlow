import { ApiError } from "./api.js";
import { h } from "./dom.js";

export const STATUS = {
  open: "Aberto",
  in_progress: "Em andamento",
  waiting: "Aguardando solicitante",
  resolved: "Resolvido",
  closed: "Fechado",
};
export const PRIORITY = { low: "Baixa", medium: "Média", high: "Alta", critical: "Crítica" };
export const SLA = {
  ok: "No prazo",
  at_risk: "Em risco",
  breached: "Estourado",
  met: "Cumprido",
  met_late: "Cumprido com atraso",
  paused: "Pausado",
  not_applicable: "N/A",
};
export const ROLE = { requester: "Solicitante", technician: "Técnico", admin: "Administrador" };

export const isStaff = (user) => user.role === "technician" || user.role === "admin";

export function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString("pt-BR");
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
  return err instanceof ApiError ? err.message : "Erro inesperado. Tente novamente.";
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
