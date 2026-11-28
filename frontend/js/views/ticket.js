import { request } from "../api.js";
import { h } from "../dom.js";
import {
  PRIORITY,
  ROLE,
  SLA,
  STATUS,
  badge,
  errorBox,
  fmtDate,
  isStaff,
  select,
} from "../ui.js";

// UI hint only: the server enforces the real state machine and permissions.
const NEXT = {
  open: ["in_progress", "waiting", "closed"],
  in_progress: ["waiting", "resolved", "open"],
  waiting: ["in_progress", "resolved"],
  resolved: ["closed", "open"],
  closed: [],
};
const REQUESTER_OK = new Set(["open>closed", "resolved>closed", "resolved>open"]);
const ACTION_LABEL = {
  in_progress: "Iniciar atendimento",
  waiting: "Aguardar solicitante",
  resolved: "Marcar como resolvido",
  closed: "Fechar",
  open: "Reabrir",
};
const EVENT_LABEL = { created: "Ticket criado", assigned: "Responsável alterado" };

export async function render(view, ctx, rawId) {
  const id = encodeURIComponent(rawId);
  const staff = isStaff(ctx.user);
  const isAdmin = ctx.user.role === "admin";
  const notice = h("div", { "aria-live": "polite" });
  const root = h("div");
  view.append(h("a", { href: "#/tickets" }, "← Tickets"), notice, root);

  async function staffUsers() {
    const data = await request("/users", { query: { is_active: true, limit: 100 } });
    return data.items.filter((u) => u.role !== "requester");
  }

  async function load() {
    const [ticket, comments, events, people] = await Promise.all([
      request(`/tickets/${id}`),
      request(`/tickets/${id}/comments`),
      staff ? request(`/tickets/${id}/events`) : [],
      isAdmin ? staffUsers() : [],
    ]);
    root.replaceChildren(...draw(ticket, comments, events, people));
  }

  // Run a mutation, then always reload so the screen reflects server truth
  // (even after a 409 caused by someone else's concurrent change).
  async function act(fn) {
    notice.replaceChildren();
    try {
      await fn();
    } catch (err) {
      notice.replaceChildren(errorBox(err));
    }
    try {
      await load();
    } catch (err) {
      root.replaceChildren(errorBox(err));
    }
  }

  const post = (path, json) => request(`/tickets/${id}${path}`, { method: "POST", json });

  function draw(t, comments, events, people) {
    const closed = t.status === "closed";
    const allowed = NEXT[t.status].filter((n) => staff || REQUESTER_OK.has(`${t.status}>${n}`));
    const me = ctx.user.id;

    const statusButtons = allowed.map((n) =>
      h(
        "button",
        {
          class: "btn",
          type: "button",
          onClick: () => {
            if (n === "closed" && !window.confirm("Fechar este ticket? Essa ação é definitiva.")) return;
            act(() => post("/status", { status: n }));
          },
        },
        ACTION_LABEL[n],
      ),
    );

    const controls = [];
    if (staff && !closed) {
      const prio = select(Object.entries(PRIORITY), t.priority);
      prio.addEventListener("change", () =>
        act(() => request(`/tickets/${id}`, { method: "PATCH", json: { priority: prio.value } })),
      );
      controls.push(h("label", { class: "inline" }, "Prioridade ", prio));

      if (isAdmin) {
        const who = select(
          [["", "— sem responsável —"], ...people.map((u) => [u.id, `${u.email} (${ROLE[u.role]})`])],
          t.assignee ? t.assignee.id : "",
        );
        controls.push(
          h(
            "label",
            { class: "inline" },
            "Responsável ",
            who,
            h(
              "button",
              {
                class: "btn btn-small",
                type: "button",
                onClick: () => act(() => post("/assign", { assignee_id: who.value || null })),
              },
              "Aplicar",
            ),
          ),
        );
      } else if (!t.assignee) {
        controls.push(
          h(
            "button",
            { class: "btn", type: "button", onClick: () => act(() => post("/assign", { assignee_id: me })) },
            "Assumir ticket",
          ),
        );
      } else if (t.assignee.id === me) {
        controls.push(
          h(
            "button",
            { class: "btn", type: "button", onClick: () => act(() => post("/assign", { assignee_id: null })) },
            "Liberar ticket",
          ),
        );
      }
    }

    const sla = t.sla;
    const slaRow = (label, dueAt, status, doneAt) =>
      h(
        "div",
        { class: "sla-item" },
        h("strong", {}, label),
        badge(SLA[status], status),
        h("span", { class: "muted" }, `Prazo: ${fmtDate(dueAt)}`),
        doneAt && h("span", { class: "muted" }, `Em: ${fmtDate(doneAt)}`),
      );

    const body = h("textarea", { required: true, maxlength: 5000, rows: 4, disabled: closed });
    const internal = h("input", { type: "checkbox", disabled: closed });
    const commentForm = h(
      "form",
      {
        class: "comment-form",
        onSubmit: (event) => {
          event.preventDefault();
          const text = body.value.trim();
          if (!text) return;
          act(async () => {
            await post("/comments", { body: text, internal: staff && internal.checked });
            body.value = "";
            internal.checked = false;
          });
        },
      },
      h("label", { class: "field" }, h("span", {}, "Novo comentário"), body),
      staff && h("label", { class: "check" }, internal, " Nota interna (invisível ao solicitante)"),
      h("button", { class: "btn btn-primary", type: "submit", disabled: closed }, "Comentar"),
    );

    return [
      h(
        "div",
        { class: "page-head" },
        h("h1", {}, t.title),
        h("div", { class: "badges" }, badge(STATUS[t.status], `s-${t.status}`), badge(PRIORITY[t.priority], `p-${t.priority}`)),
      ),
      h("p", { class: "pre-wrap card" }, t.description),
      h(
        "dl",
        { class: "meta" },
        h("dt", {}, "Solicitante"), h("dd", {}, t.requester.email),
        h("dt", {}, "Responsável"), h("dd", {}, t.assignee ? t.assignee.email : "—"),
        h("dt", {}, "Criado em"), h("dd", {}, fmtDate(t.created_at)),
        h("dt", {}, "Atualizado em"), h("dd", {}, fmtDate(t.updated_at)),
        h("dt", {}, "Resolvido em"), h("dd", {}, fmtDate(t.resolved_at)),
      ),
      h(
        "section",
        { class: "card" },
        h("h2", {}, "SLA", sla.paused && badge("Relógio pausado", "paused")),
        slaRow("Primeira resposta", sla.response_due_at, sla.response_status, t.first_response_at),
        slaRow("Resolução", sla.resolution_due_at, sla.resolution_status, t.resolved_at),
      ),
      (statusButtons.length || controls.length) &&
        h("section", { class: "card actions" }, h("h2", {}, "Ações"), statusButtons, controls),
      h(
        "section",
        { class: "card" },
        h("h2", {}, `Comentários (${comments.length})`),
        comments.length === 0 && h("p", { class: "muted" }, "Sem comentários ainda."),
        comments.map((c) =>
          h(
            "article",
            { class: c.internal ? "comment internal" : "comment" },
            h("header", {}, h("strong", {}, c.author.email), " · ", fmtDate(c.created_at), c.internal && badge("Nota interna", "paused")),
            h("p", { class: "pre-wrap" }, c.body),
          ),
        ),
        commentForm,
      ),
      staff &&
        h(
          "section",
          { class: "card" },
          h("h2", {}, "Histórico"),
          h(
            "ul",
            { class: "timeline" },
            events.map((e) => {
              const text =
                e.event_type === "status_changed"
                  ? `Status: ${STATUS[e.old_value]} → ${STATUS[e.new_value]}`
                  : e.event_type === "priority_changed"
                    ? `Prioridade: ${PRIORITY[e.old_value]} → ${PRIORITY[e.new_value]}`
                    : EVENT_LABEL[e.event_type] || e.event_type;
              return h("li", {}, text, h("span", { class: "muted" }, ` · ${fmtDate(e.created_at)}`));
            }),
          ),
        ),
    ].filter(Boolean);
  }

  await load();
}
