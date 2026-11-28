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
    h("p", { class: "muted" }, `No prazo: ${s.met} · Com atraso: ${s.met_late} · Estourados: ${s.breached}`),
  );
}

function dailyChart(days) {
  const max = Math.max(1, ...days.map((d) => d.count));
  return h(
    "section",
    { class: "card" },
    h("h2", {}, "Tickets criados por dia"),
    h(
      "div",
      { class: "chart", role: "img", "aria-label": `Tickets criados por dia, total ${days.reduce((a, d) => a + d.count, 0)}` },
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
    view.append(h("p", { class: "alert", role: "alert" }, "Acesso restrito à equipe de atendimento."));
    return;
  }
  const period = select([["7", "Últimos 7 dias"], ["30", "Últimos 30 dias"], ["90", "Últimos 90 dias"], ["365", "Último ano"]], "30");
  const out = h("div");

  async function load() {
    out.replaceChildren(h("p", { class: "muted" }, "Carregando…"));
    try {
      const d = await request("/analytics/summary", { query: { days: period.value } });
      out.replaceChildren(
        h(
          "div",
          { class: "kpis" },
          kpi("Criados no período", d.totals.created),
          kpi("Resolvidos no período", d.totals.resolved),
          kpi("Abertos agora", d.totals.open_now),
          kpi("Tempo médio da 1ª resposta", fmtDuration(d.avg_first_response_seconds)),
          kpi("Tempo médio de resolução", fmtDuration(d.avg_resolution_seconds)),
        ),
        h("div", { class: "grid2" }, slaCard("SLA de primeira resposta", d.sla.response), slaCard("SLA de resolução", d.sla.resolution)),
        h("div", { class: "grid2" }, bars("Fila atual por status", d.by_status, STATUS), bars("Criados no período por prioridade", d.by_priority, PRIORITY)),
        dailyChart(d.daily_created),
        h(
          "section",
          { class: "card" },
          h("h2", {}, "Carga de trabalho (tickets abertos)"),
          d.workload.length === 0
            ? h("p", { class: "muted" }, "Nenhum ticket aberto.")
            : h("ul", { class: "timeline" }, d.workload.map((w) => h("li", {}, `${w.assignee ? w.assignee.email : "Sem responsável"}: ${w.open_tickets}`))),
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
