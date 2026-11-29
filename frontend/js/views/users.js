import { request } from "../api.js";
import { h } from "../dom.js";
import { ROLE, badge, errorBox, field, fmtDate, select } from "../ui.js";

const PAGE = 20;
const ROLES = Object.entries(ROLE);

export async function render(view, ctx) {
  if (ctx.user.role !== "admin") {
    view.append(h("p", { class: "alert", role: "alert" }, "Acesso restrito a administradores."));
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
    results.replaceChildren(h("p", { class: "muted" }, "Carregando…"));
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
    if (!data.items.length) return h("p", { class: "muted" }, "Nenhum usuário encontrado.");
    return h(
      "div",
      { class: "table-wrap" },
      h(
        "table",
        {},
        h("thead", {}, h("tr", {}, ["E-mail", "Papel", "Status", "MFA", "Criado em", ""].map((t) => h("th", { scope: "col" }, t)))),
        h(
          "tbody",
          {},
          data.items.map((u) =>
            h(
              "tr",
              {},
              h("td", {}, u.email),
              h("td", {}, ROLE[u.role]),
              h("td", {}, badge(u.is_active ? "Ativo" : "Inativo", u.is_active ? "ok" : "breached")),
              h("td", {}, u.mfa_enabled ? "Ativo" : "—"),
              h("td", {}, fmtDate(u.created_at)),
              h("td", {}, h("button", { class: "btn btn-small", type: "button", onClick: () => manage(u) }, "Gerenciar")),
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
      h("span", { class: "muted" }, `${from}–${to} de ${data.total}`),
      h("button", { class: "btn btn-small", type: "button", disabled: data.offset === 0, onClick: go(-PAGE) }, "Anterior"),
      h("button", { class: "btn btn-small", type: "button", disabled: data.offset + data.limit >= data.total, onClick: go(PAGE) }, "Próxima"),
    );
  }

  function manage(u) {
    const self = u.id === ctx.user.id;
    const role = select(ROLES, u.role);
    const pw = h("input", { type: "password", minlength: 12, maxlength: 128, autocomplete: "new-password", placeholder: "Nova senha (mín. 12)" });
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
      ? h("p", { class: "muted" }, "Você não pode alterar o próprio papel ou status. Use “Minha conta” para trocar sua senha.")
      : h(
          "div",
          { class: "stack" },
          h("label", { class: "inline" }, "Papel ", role, h("button", { class: "btn btn-small", type: "button", onClick: () => patch({ role: role.value }, "Papel atualizado.") }, "Salvar")),
          h(
            "button",
            {
              class: "btn",
              type: "button",
              onClick: () => {
                const verb = u.is_active ? "Desativar" : "Reativar";
                if (window.confirm(`${verb} ${u.email}?`)) patch({ is_active: !u.is_active }, u.is_active ? "Usuário desativado e sessões encerradas." : "Usuário reativado.");
              },
            },
            u.is_active ? "Desativar usuário" : "Reativar usuário",
          ),
          u.mfa_enabled &&
            h(
              "button",
              {
                class: "btn",
                type: "button",
                onClick: async () => {
                  if (!window.confirm(`Remover o MFA de ${u.email}? As sessões dele serão encerradas.`)) return;
                  try {
                    await request(`/users/${uid(u)}/mfa/reset`, { method: "POST" });
                    say("MFA removido e sessões encerradas.");
                    await load();
                    manage({ ...u, mfa_enabled: false });
                  } catch (err) {
                    fail(err);
                  }
                },
              },
              "Remover MFA (perda do dispositivo)",
            ),
          h(
            "label",
            { class: "inline" },
            "Redefinir senha ",
            pw,
            h(
              "button",
              {
                class: "btn btn-small",
                type: "button",
                onClick: async () => {
                  if (pw.value.length < 12) return warn("A nova senha deve ter ao menos 12 caracteres.");
                  if (!window.confirm(`Redefinir a senha de ${u.email}? As sessões dele serão encerradas.`)) return;
                  try {
                    await request(`/users/${uid(u)}/reset-password`, { method: "POST", json: { new_password: pw.value } });
                    pw.value = "";
                    say("Senha redefinida e sessões encerradas.");
                  } catch (err) {
                    fail(err);
                  }
                },
              },
              "Redefinir",
            ),
          ),
        );
    panel.replaceChildren(h("section", { class: "card" }, h("h2", {}, `Gerenciar: ${u.email}`), controls));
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
          say(`Usuário ${user.email} criado.`);
          newEmail.value = "";
          newPw.value = "";
          await load();
        } catch (err) {
          fail(err);
        }
      },
    },
    field("E-mail", newEmail),
    field("Senha inicial (12 a 128 caracteres)", newPw),
    field("Papel", newRole),
    h("button", { class: "btn btn-primary", type: "submit" }, "Criar usuário"),
  );

  const q = h("input", { type: "search", maxlength: 100, placeholder: "Buscar por e-mail" });
  const roleFilter = select([["", "Todos os papéis"], ...ROLES], "");
  const activeFilter = select([["", "Ativos e inativos"], ["true", "Somente ativos"], ["false", "Somente inativos"]], "");
  const apply = () => {
    state.q = q.value.trim();
    state.role = roleFilter.value;
    state.active = activeFilter.value;
    state.offset = 0;
    load();
  };
  for (const el of [roleFilter, activeFilter]) el.addEventListener("change", apply);

  view.append(
    h("div", { class: "page-head" }, h("h1", {}, "Usuários")),
    notice,
    h("details", { class: "card" }, h("summary", {}, "Novo usuário"), createForm),
    h("form", { class: "filters", onSubmit: (e) => { e.preventDefault(); apply(); } }, q, roleFilter, activeFilter, h("button", { class: "btn", type: "submit" }, "Buscar")),
    results,
    panel,
  );
  await load();
}
