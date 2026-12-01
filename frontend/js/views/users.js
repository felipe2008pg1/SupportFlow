import { request } from "../api.js";
import { h } from "../dom.js";
import { ROLE, badge, errorBox, field, fmtDate, select } from "../ui.js";

const PAGE = 20;
const ROLES = Object.entries(ROLE);

export async function render(view, ctx) {
  if (ctx.user.role !== "admin") {
    view.append(h("p", { class: "alert", role: "alert" }, "Restricted to administrators."));
    return;
  }
  const state = { q: "", role: "", active: "", offset: 0 };
  const notice = h("div", { "aria-live": "polite" });
  const results = h("div");
  const panel = h("div");
  const say = (text) => notice.replaceChildren(h("p", { class: "success", role: "status" }, text));
  const fail = (err) => notice.replaceChildren(errorBox(err));
  const warn = (text) => notice.replaceChildren(h("p", { class: "alert", role: "alert" }, text));
  const uid = (u) => encodeURIComponent(u.id);

  async function load() {
    results.replaceChildren(h("p", { class: "muted" }, "Loading…"));
    try {
      const data = await request("/users", {
        query: { q: state.q, role: state.role, is_active: state.active, limit: PAGE, offset: state.offset },
      });
      results.replaceChildren(table(data), pager(data));
    } catch (err) {
      results.replaceChildren(errorBox(err));
    }
  }

  function table(data) {
    if (!data.items.length) return h("p", { class: "muted" }, "No users found.");
    return h(
      "div",
      { class: "table-wrap" },
      h(
        "table",
        {},
        h("thead", {}, h("tr", {}, ["E-mail", "Role", "Status", "MFA", "Created at", ""].map((t) => h("th", { scope: "col" }, t)))),
        h(
          "tbody",
          {},
          data.items.map((u) =>
            h(
              "tr",
              {},
              h("td", {}, u.email),
              h("td", {}, ROLE[u.role]),
              h("td", {}, badge(u.is_active ? "Active" : "Inactive", u.is_active ? "ok" : "breached")),
              h("td", {}, u.mfa_enabled ? "Active" : "—"),
              h("td", {}, fmtDate(u.created_at)),
              h("td", {}, h("button", { class: "btn btn-small", type: "button", onClick: () => manage(u) }, "Manage")),
            ),
          ),
        ),
      ),
    );
  }

  function pager(data) {
    const from = data.total ? data.offset + 1 : 0;
    const to = Math.min(data.offset + data.limit, data.total);
    const go = (delta) => () => {
      state.offset = Math.max(0, state.offset + delta);
      load();
    };
    return h(
      "div",
      { class: "pager" },
      h("span", { class: "muted" }, `${from}–${to} of ${data.total}`),
      h("button", { class: "btn btn-small", type: "button", disabled: data.offset === 0, onClick: go(-PAGE) }, "Previous"),
      h("button", { class: "btn btn-small", type: "button", disabled: data.offset + data.limit >= data.total, onClick: go(PAGE) }, "Next"),
    );
  }

  function manage(u) {
    const self = u.id === ctx.user.id;
    const role = select(ROLES, u.role);
    const pw = h("input", { type: "password", minlength: 12, maxlength: 128, autocomplete: "new-password", placeholder: "New password (min. 12)" });
    const patch = async (json, okText) => {
      try {
        const updated = await request(`/users/${uid(u)}`, { method: "PATCH", json });
        say(okText);
        await load();
        manage(updated);
      } catch (err) {
        fail(err);
      }
    };
    const controls = self
      ? h("p", { class: "muted" }, "You cannot change your own role or status. Use “My account” to change your password.")
      : h(
          "div",
          { class: "stack" },
          h("label", { class: "inline" }, "Role ", role, h("button", { class: "btn btn-small", type: "button", onClick: () => patch({ role: role.value }, "Role updated.") }, "Save")),
          h(
            "button",
            {
              class: "btn",
              type: "button",
              onClick: () => {
                const verb = u.is_active ? "Deactivate" : "Reactivate";
                if (window.confirm(`${verb} ${u.email}?`)) patch({ is_active: !u.is_active }, u.is_active ? "User deactivated and sessions revoked." : "User reactivated.");
              },
            },
            u.is_active ? "Deactivate user" : "Reactivate user",
          ),
          u.mfa_enabled &&
            h(
              "button",
              {
                class: "btn",
                type: "button",
                onClick: async () => {
                  if (!window.confirm(`Remove MFA for ${u.email}? Their sessions will be revoked.`)) return;
                  try {
                    await request(`/users/${uid(u)}/mfa/reset`, { method: "POST" });
                    say("MFA removed and sessions revoked.");
                    await load();
                    manage({ ...u, mfa_enabled: false });
                  } catch (err) {
                    fail(err);
                  }
                },
              },
              "Remove MFA (lost device)",
            ),
          h(
            "label",
            { class: "inline" },
            "Reset password ",
            pw,
            h(
              "button",
              {
                class: "btn btn-small",
                type: "button",
                onClick: async () => {
                  if (pw.value.length < 12) return warn("The new password must be at least 12 characters long.");
                  if (!window.confirm(`Reset the password for ${u.email}? Their sessions will be revoked.`)) return;
                  try {
                    await request(`/users/${uid(u)}/reset-password`, { method: "POST", json: { new_password: pw.value } });
                    pw.value = "";
                    say("Password reset and sessions revoked.");
                  } catch (err) {
                    fail(err);
                  }
                },
              },
              "Reset",
            ),
          ),
        );
    panel.replaceChildren(h("section", { class: "card" }, h("h2", {}, `Manage: ${u.email}`), controls));
  }

  const newEmail = h("input", { type: "email", required: true, maxlength: 320, autocomplete: "off" });
  const newPw = h("input", { type: "password", required: true, minlength: 12, maxlength: 128, autocomplete: "new-password" });
  const newRole = select(ROLES, "requester");
  const createForm = h(
    "form",
    {
      class: "stack",
      onSubmit: async (event) => {
        event.preventDefault();
        try {
          const user = await request("/users", { method: "POST", json: { email: newEmail.value.trim(), password: newPw.value, role: newRole.value } });
          say(`User ${user.email} created.`);
          newEmail.value = "";
          newPw.value = "";
          await load();
        } catch (err) {
          fail(err);
        }
      },
    },
    field("E-mail", newEmail),
    field("Initial password (12 to 128 characters)", newPw),
    field("Role", newRole),
    h("button", { class: "btn btn-primary", type: "submit" }, "Create user"),
  );

  const q = h("input", { type: "search", maxlength: 100, placeholder: "Search by e-mail" });
  const roleFilter = select([["", "All roles"], ...ROLES], "");
  const activeFilter = select([["", "Active and inactive"], ["true", "Active only"], ["false", "Inactive only"]], "");
  const apply = () => {
    state.q = q.value.trim();
    state.role = roleFilter.value;
    state.active = activeFilter.value;
    state.offset = 0;
    load();
  };
  for (const el of [roleFilter, activeFilter]) el.addEventListener("change", apply);

  view.append(
    h("div", { class: "page-head" }, h("h1", {}, "Users")),
    notice,
    h("details", { class: "card" }, h("summary", {}, "New user"), createForm),
    h("form", { class: "filters", onSubmit: (e) => { e.preventDefault(); apply(); } }, q, roleFilter, activeFilter, h("button", { class: "btn", type: "submit" }, "Search")),
    results,
    panel,
  );
  await load();
}
