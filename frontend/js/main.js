import { logout, restoreSession, setOnSessionExpired } from "./api.js";
import { h } from "./dom.js";
import { ROLE, errorBox, isStaff } from "./ui.js";
import { render as renderAccount } from "./views/account.js";
import { render as renderAnalytics } from "./views/analytics.js";
import { render as renderLogin } from "./views/login.js";
import { render as renderTicket } from "./views/ticket.js";
import { render as renderNewTicket, renderList } from "./views/tickets.js";
import { render as renderUsers } from "./views/users.js";

const shell = document.getElementById("shell");
const app = document.getElementById("app");

const state = { user: null };
let renderToken = 0;

const routes = [
  [/^#\/login$/, renderLogin, false],
  [/^#\/tickets\/new$/, renderNewTicket, true],
  [/^#\/tickets\/([0-9a-fA-F-]{36})$/, renderTicket, true],
  [/^#\/tickets$/, renderList, true],
  [/^#\/analytics$/, renderAnalytics, true],
  [/^#\/users$/, renderUsers, true],
  [/^#\/account$/, renderAccount, true],
];

const ctx = {
  flash: null, // one-shot message shown on the login screen
  get user() {
    return state.user;
  },
  setUser(user) {
    state.user = user;
    renderShell();
  },
  navigate(hash) {
    if (location.hash === hash) route();
    else location.hash = hash;
  },
};

function renderShell() {
  shell.replaceChildren();
  if (!state.user) return;
  shell.append(
    h(
      "header",
      { class: "topbar" },
      h("a", { class: "brand", href: "#/tickets" }, "SupportFlow"),
      h(
        "nav",
        {},
        h("a", { href: "#/tickets" }, "Tickets"),
        isStaff(state.user) && h("a", { href: "#/analytics" }, "Analytics"),
        state.user.role === "admin" && h("a", { href: "#/users" }, "Users"),
      ),
      h(
        "div",
        { class: "userbox" },
        h("a", { href: "#/account" }, `${state.user.email} · ${ROLE[state.user.role]}`),
        h(
          "button",
          {
            class: "btn btn-small",
            type: "button",
            onClick: async () => {
              await logout();
              ctx.setUser(null);
              ctx.navigate("#/login");
            },
          },
          "Sign out",
        ),
      ),
    ),
  );
}

async function route() {
  const token = ++renderToken;
  const hash = location.hash || "#/tickets";
  let match = null;
  for (const [re, fn, needsAuth] of routes) {
    const m = hash.match(re);
    if (m) {
      match = { fn, needsAuth, params: m.slice(1) };
      break;
    }
  }
  if (!match) return ctx.navigate("#/tickets");
  if (match.needsAuth && !state.user) return ctx.navigate("#/login");
  if (!match.needsAuth && state.user) return ctx.navigate("#/tickets");

  const view = h("section");
  try {
    await match.fn(view, ctx, ...match.params);
  } catch (err) {
    view.replaceChildren(errorBox(err));
  }
  if (token !== renderToken) return; // a newer navigation superseded this one
  app.replaceChildren(view);
  app.focus();
}

setOnSessionExpired(() => {
  state.user = null;
  renderShell();
  ctx.navigate("#/login");
});
window.addEventListener("hashchange", route);

(async () => {
  try {
    state.user = await restoreSession();
  } catch {
    state.user = null;
  }
  renderShell();
  route();
})();
