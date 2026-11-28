import { logout, request } from "../api.js";
import { h } from "../dom.js";
import { ROLE, errorBox, field } from "../ui.js";

export async function render(view, ctx) {
  const current = h("input", { type: "password", required: true, maxlength: 128, autocomplete: "current-password" });
  const next = h("input", { type: "password", required: true, minlength: 12, maxlength: 128, autocomplete: "new-password" });
  const confirm = h("input", { type: "password", required: true, minlength: 12, maxlength: 128, autocomplete: "new-password" });
  const message = h("div", { "aria-live": "polite" });
  const button = h("button", { type: "submit", class: "btn btn-primary" }, "Alterar senha");

  const form = h(
    "form",
    {
      class: "card form-narrow",
      onSubmit: async (event) => {
        event.preventDefault();
        message.replaceChildren();
        if (next.value.length < 12) return message.replaceChildren(h("p", { class: "alert", role: "alert" }, "A nova senha deve ter ao menos 12 caracteres."));
        if (next.value !== confirm.value) return message.replaceChildren(h("p", { class: "alert", role: "alert" }, "A confirmação não confere com a nova senha."));
        button.disabled = true;
        try {
          await request("/users/me/password", { method: "POST", json: { current_password: current.value, new_password: next.value } });
          // The server revoked every session, so sign in again with the new password.
          await logout();
          ctx.setUser(null);
          ctx.flash = "Senha alterada. Entre novamente com a nova senha.";
          ctx.navigate("#/login");
        } catch (err) {
          message.replaceChildren(errorBox(err));
          button.disabled = false;
        }
      },
    },
    h("h1", {}, "Minha conta"),
    h("p", { class: "muted" }, `${ctx.user.email} · ${ROLE[ctx.user.role]}`),
    h("h2", {}, "Alterar senha"),
    field("Senha atual", current),
    field("Nova senha (12 a 128 caracteres)", next),
    field("Confirmar nova senha", confirm),
    message,
    button,
  );
  view.append(form);
}
