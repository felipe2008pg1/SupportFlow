import { download, request } from "../api.js";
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
const SEARCH_DELAY_MS = 300;
const SORTS = {
  newest: { sort: "created_at", order: "desc", label: "Newest first" },
  oldest: { sort: "created_at", order: "asc", label: "Oldest first" },
  updated: { sort: "updated_at", order: "desc", label: "Recently updated" },
  priority_high: { sort: "priority", order: "desc", label: "Priority: high to low" },
  priority_low: { sort: "priority", order: "asc", label: "Priority: low to high" },
};

export async function renderList(view, ctx) {
  const staff = isStaff(ctx.user);
  const state = {
    offset: 0,
    status: "",
    priority: "",
    mine: false,
    overdue: false,
    q: "",
    sort: "newest",
    unassigned: false,
    from: "",
    to: "",
  };
  const results = h("div");

  const status = select([["", "All statuses"], ...Object.entries(STATUS)], "");
  const priority = select([["", "All priorities"], ...Object.entries(PRIORITY)], "");
  const mine = h("input", { type: "checkbox" });
  const overdue = h("input", { type: "checkbox" });
  const search = h("input", { type: "search", placeholder: "Search title or description", maxlength: 100 });
  search.setAttribute("aria-label", "Search");
  const sort = select(Object.entries(SORTS).map(([key, s]) => [key, s.label]), "newest");
  sort.setAttribute("aria-label", "Sort by");
  const unassigned = h("input", { type: "checkbox" });
  const createdFrom = h("input", { type: "date" });
  createdFrom.setAttribute("aria-label", "Created from");
  const createdTo = h("input", { type: "date" });
  createdTo.setAttribute("aria-label", "Created to");
  const exportMessage = h("div", { "aria-live": "polite" });

  // Criteria shared by the list and the CSV export.
  function criteria() {
    const { sort: field, order } = SORTS[state.sort];
    return {
      q: state.q,
      status: state.status,
      priority: state.priority,
      assigned_to_me: state.mine,
      unassigned: state.unassigned,
      overdue: state.overdue,
      created_from: state.from,
      created_to: state.to,
      sort: field,
      order,
    };
  }

  async function load() {
    results.replaceChildren(h("p", { class: "muted" }, "Loading…"));
    try {
      const data = await request("/tickets", {
        query: { ...criteria(), limit: PAGE, offset: state.offset },
      });
      results.replaceChildren(table(data), pager(data));
    } catch (err) {
      results.replaceChildren(errorBox(err));
    }
  }

  function table(data) {
    if (!data.items.length) return h("p", { class: "muted" }, "No tickets found.");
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
            ["Title", "Status", "Priority", "SLA", "Requester", "Assignee", "Created at"].map(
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
      h("span", { class: "muted" }, `${from}–${to} of ${data.total}`),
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
        "Previous",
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
        "Next",
      ),
    );
  }

  const apply = (event) => {
    // "Assigned to me" and "Unassigned" contradict each other: the one just ticked wins.
    if (event?.target === mine && mine.checked) unassigned.checked = false;
    if (event?.target === unassigned && unassigned.checked) mine.checked = false;
    state.status = status.value;
    state.priority = priority.value;
    state.mine = mine.checked;
    state.unassigned = unassigned.checked;
    state.overdue = overdue.checked;
    state.q = search.value.trim();
    state.sort = sort.value;
    state.from = createdFrom.value;
    state.to = createdTo.value;
    state.offset = 0;
    load();
  };
  for (const el of [status, priority, mine, unassigned, overdue, sort, createdFrom, createdTo]) {
    el.addEventListener("change", apply);
  }
  let searchTimer;
  search.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(apply, SEARCH_DELAY_MS);
  });

  async function exportCsv(button) {
    exportMessage.replaceChildren();
    button.disabled = true;
    try {
      const { total, truncated } = await download("/tickets/export.csv", { query: criteria() });
      const text = truncated
        ? `Exported only the first rows of ${total} tickets: narrow the filters to export the rest.`
        : `Exported ${total} ticket${total === 1 ? "" : "s"}.`;
      exportMessage.replaceChildren(h("p", { class: truncated ? "alert" : "success", role: "status" }, text));
    } catch (err) {
      exportMessage.replaceChildren(errorBox(err));
    } finally {
      button.disabled = false;
    }
  }
  const exportButton = h("button", { class: "btn", type: "button", onClick: () => exportCsv(exportButton) }, "Export CSV");

  view.append(
    h(
      "div",
      { class: "page-head" },
      h("h1", {}, "Tickets"),
      h(
        "div",
        { class: "filters" },
        staff && exportButton,
        h("a", { class: "btn btn-primary", href: "#/tickets/new" }, "New ticket"),
      ),
    ),
    h(
      "div",
      { class: "filters" },
      search,
      status,
      priority,
      sort,
      staff && h("label", { class: "check" }, mine, " Assigned to me"),
      staff && h("label", { class: "check" }, unassigned, " Unassigned"),
      h("label", { class: "check" }, overdue, " Overdue only"),
    ),
    h(
      "div",
      { class: "filters" },
      h("label", { class: "check" }, " Created from ", createdFrom),
      h("label", { class: "check" }, " to ", createdTo),
    ),
    exportMessage,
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
  const button = h("button", { type: "submit", class: "btn btn-primary" }, "Create ticket");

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
      h("h1", {}, "New ticket"),
      field("Title", title),
      field("Description", description),
      field("Priority", priority),
      message,
      h(
        "div",
        { class: "actions" },
        button,
        h("a", { class: "btn", href: "#/tickets" }, "Cancel"),
      ),
    ),
  );
}
