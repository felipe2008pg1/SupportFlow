import { request } from "../api.js";
import { h } from "../dom.js";
import {
  PRIORITY,
  STATUS,
  badge,
  errorBox,
  fmtDate,
  field,
  isStaff,
  select,
  slaBadge,
} from "../ui.js";

const PAGE = 20;

export async function renderList(view, ctx) {
  const staff = isStaff(ctx.user);
  const state = { offset: 0, status: "", priority: "", mine: false, overdue: false };
  const results = h("div");

  const status = select([["", "Todos os status"], ...Object.entries(STATUS)], "");
  const priority = select([["", "Todas as prioridades"], ...Object.entries(PRIORITY)], "");
  const mine = h("input", { type: "checkbox" });
  const overdue = h("input", { type: "checkbox" });

  async function load() {
    results.replaceChildren(h("p", { class: "muted" }, "Carregando…"));
    try {
      const data = await request("/tickets", {
        query: {
          status: state.status,
          priority: state.priority,
          assigned_to_me: state.mine,
          overdue: state.overdue,
          limit: PAGE,
          offset: state.offset,
        },
      });
      results.replaceChildren(table(data), pager(data));
    } catch (err) {
      results.replaceChildren(errorBox(err));
    }
  }

  function table(data) {
    if (!data.items.length) return h("p", { class: "muted" }, "Nenhum ticket encontrado.");
    return h(
      "div",
      { class: "table-wrap" },
      h(
        "table",
        {},
        h(
          "thead",
          {},
          h(
            "tr",
            {},
            ["Título", "Status", "Prioridade", "SLA", "Solicitante", "Responsável", "Criado em"].map(
              (t) => h("th", { scope: "col" }, t),
            ),
          ),
        ),
        h(
          "tbody",
          {},
          data.items.map((t) =>
            h(
              "tr",
              {},
              h("td", {}, h("a", { href: `#/tickets/${encodeURIComponent(t.id)}` }, t.title)),
              h("td", {}, badge(STATUS[t.status], `s-${t.status}`)),
              h("td", {}, badge(PRIORITY[t.priority], `p-${t.priority}`)),
              h("td", {}, slaBadge(t.sla)),
              h("td", {}, t.requester.email),
              h("td", {}, t.assignee ? t.assignee.email : "—"),
              h("td", {}, fmtDate(t.created_at)),
            ),
          ),
        ),
      ),
    );
  }

  function pager(data) {
    const from = data.total ? data.offset + 1 : 0;
    const to = Math.min(data.offset + data.limit, data.total);
    return h(
      "div",
      { class: "pager" },
      h("span", { class: "muted" }, `${from}–${to} de ${data.total}`),
      h(
        "button",
        {
          class: "btn btn-small",
          type: "button",
          disabled: data.offset === 0,
          onClick: () => {
            state.offset = Math.max(0, state.offset - PAGE);
            load();
          },
        },
        "Anterior",
      ),
      h(
        "button",
        {
          class: "btn btn-small",
          type: "button",
          disabled: data.offset + data.limit >= data.total,
          onClick: () => {
            state.offset += PAGE;
            load();
          },
        },
        "Próxima",
      ),
    );
  }

  const apply = () => {
    state.status = status.value;
    state.priority = priority.value;
    state.mine = mine.checked;
    state.overdue = overdue.checked;
    state.offset = 0;
    load();
  };
  for (const el of [status, priority, mine, overdue]) el.addEventListener("change", apply);

  view.append(
    h(
      "div",
      { class: "page-head" },
      h("h1", {}, "Tickets"),
      h("a", { class: "btn btn-primary", href: "#/tickets/new" }, "Novo ticket"),
    ),
    h(
      "div",
      { class: "filters" },
      status,
      priority,
      staff && h("label", { class: "check" }, mine, " Atribuídos a mim"),
      h("label", { class: "check" }, overdue, " Somente vencidos"),
    ),
    results,
  );
  await load();
}

export async function render(view, ctx) {
  const staff = isStaff(ctx.user);
  const title = h("input", { required: true, minlength: 3, maxlength: 200 });
  const description = h("textarea", { required: true, maxlength: 10000, rows: 8 });
  const levels = Object.entries(PRIORITY).filter(([k]) => staff || k !== "critical");
  const priority = select(levels, "medium");
  const message = h("div", { "aria-live": "polite" });
  const button = h("button", { type: "submit", class: "btn btn-primary" }, "Criar ticket");

  view.append(
    h(
      "form",
      {
        class: "card form-narrow",
        onSubmit: async (event) => {
          event.preventDefault();
          message.replaceChildren();
          button.disabled = true;
          try {
            const ticket = await request("/tickets", {
              method: "POST",
              json: {
                title: title.value.trim(),
                description: description.value.trim(),
                priority: priority.value,
              },
            });
            ctx.navigate(`#/tickets/${encodeURIComponent(ticket.id)}`);
          } catch (err) {
            message.replaceChildren(errorBox(err));
            button.disabled = false;
          }
        },
      },
      h("h1", {}, "Novo ticket"),
      field("Título", title),
      field("Descrição", description),
      field("Prioridade", priority),
      message,
      h(
        "div",
        { class: "actions" },
        button,
        h("a", { class: "btn", href: "#/tickets" }, "Cancelar"),
      ),
    ),
  );
}
