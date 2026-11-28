import { login } from "../api.js";
import { h } from "../dom.js";
import { errorBox } from "../ui.js";

export async function render(view, ctx) {
  const flash = ctx.flash;
  ctx.flash = null;
  const email = h("input", { type: "email", required: true, autocomplete: "username", maxlength: 320 });
  const password = h("input", {
    type: "password",
    required: true,
    autocomplete: "current-password",
    maxlength: 128,
  });
  const message = h("div", { "aria-live": "polite" });
  const button = h("button", { type: "submit", class: "btn btn-primary" }, "Entrar");

  const form = h(
    "form",
    {
      class: "card form-narrow",
      onSubmit: async (event) => {
        event.preventDefault();
        message.replaceChildren();
        button.disabled = true;
        try {
          ctx.setUser(await login(email.value.trim(), password.value));
          password.value = "";
          ctx.navigate("#/tickets");
        } catch (err) {
          message.replaceChildren(errorBox(err));
          button.disabled = false;
        }
      },
    },
    h("h1", {}, "Entrar"),
    flash && h("p", { class: "success", role: "status" }, flash),
    h("label", { class: "field" }, h("span", {}, "E-mail"), email),
    h("label", { class: "field" }, h("span", {}, "Senha"), password),
    message,
    button,
  );
  view.append(form);
}
