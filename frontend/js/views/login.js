import { login, loginWithMfa } from "../api.js";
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
          const result = await login(email.value.trim(), password.value);
          password.value = "";
          if (result.mfaToken) return showMfaStep(result.mfaToken);
          ctx.setUser(result.user);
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

  // Second step: the server issued a short-lived challenge token, no session yet.
  function showMfaStep(mfaToken) {
    const code = h("input", {
      type: "text",
      required: true,
      autocomplete: "one-time-code",
      autocapitalize: "characters",
      spellcheck: "false",
      minlength: 6,
      maxlength: 32,
    });
    const note = h("div", { "aria-live": "polite" });
    const submit = h("button", { type: "submit", class: "btn btn-primary" }, "Verificar");
    const step = h(
      "form",
      {
        class: "card form-narrow",
        onSubmit: async (event) => {
          event.preventDefault();
          note.replaceChildren();
          submit.disabled = true;
          try {
            ctx.setUser(await loginWithMfa(mfaToken, code.value.trim()));
            ctx.navigate("#/tickets");
          } catch (err) {
            note.replaceChildren(errorBox(err));
            code.select();
            submit.disabled = false;
          }
        },
      },
      h("h1", {}, "Verificação em duas etapas"),
      h("p", { class: "muted" }, "Digite o código de 6 dígitos do aplicativo autenticador ou um código de recuperação."),
      h("label", { class: "field" }, h("span", {}, "Código"), code),
      note,
      submit,
      h("button", { type: "button", class: "btn btn-small", onClick: () => ctx.navigate("#/login") }, "Voltar"),
    );
    form.replaceWith(step);
    code.focus();
  }
}
