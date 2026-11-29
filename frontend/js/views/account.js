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
  view.append(mfaCard(ctx));
}

// ---- Two-factor authentication (TOTP) ----
function mfaCard(ctx) {
  const card = h("section", { class: "card form-narrow" });
  const message = h("div", { "aria-live": "polite" });
  const say = (text) => message.replaceChildren(h("p", { class: "success", role: "status" }, text));
  const fail = (err) => message.replaceChildren(errorBox(err));
  const pwInput = () => h("input", { type: "password", required: true, maxlength: 128, autocomplete: "current-password" });
  const codeInput = () => h("input", { type: "text", required: true, minlength: 6, maxlength: 32, autocomplete: "one-time-code", spellcheck: "false" });

  const showRecoveryCodes = (codes) =>
    h(
      "div",
      {},
      h("p", { class: "alert", role: "alert" }, "Guarde estes códigos de recuperação agora. Eles não serão exibidos novamente e cada um funciona uma única vez."),
      h("ul", { class: "recovery-codes" }, codes.map((c) => h("li", {}, c))),
    );

  async function refresh() {
    message.replaceChildren();
    try {
      const status = await request("/users/me/mfa");
      card.replaceChildren(h("h2", {}, "Verificação em duas etapas (MFA)"), message, status.enabled ? enabledView(status) : disabledView());
    } catch (err) {
      card.replaceChildren(h("h2", {}, "Verificação em duas etapas (MFA)"), errorBox(err));
    }
  }

  function disabledView() {
    const pw = pwInput();
    const start = h(
      "form",
      {
        onSubmit: async (event) => {
          event.preventDefault();
          try {
            const setup = await request("/users/me/mfa/setup", { method: "POST", json: { password: pw.value } });
            pw.value = "";
            card.replaceChildren(h("h2", {}, "Verificação em duas etapas (MFA)"), message, confirmView(setup));
          } catch (err) {
            fail(err);
          }
        },
      },
      h("p", { class: "muted" }, "Protege sua conta com um código temporário de um aplicativo autenticador. Recomendado para técnicos e administradores."),
      field("Senha atual", pw),
      h("button", { type: "submit", class: "btn btn-primary" }, "Ativar MFA"),
    );
    return start;
  }

  function confirmView(setup) {
    const code = codeInput();
    return h(
      "form",
      {
        onSubmit: async (event) => {
          event.preventDefault();
          try {
            const res = await request("/users/me/mfa/enable", { method: "POST", json: { code: code.value.trim() } });
            ctx.setUser(await request("/users/me"));
            card.replaceChildren(h("h2", {}, "Verificação em duas etapas (MFA)"), h("p", { class: "success", role: "status" }, "MFA ativado."), showRecoveryCodes(res.recovery_codes));
          } catch (err) {
            fail(err);
          }
        },
      },
      h("p", {}, "No aplicativo autenticador, adicione uma conta digitando esta chave manualmente (tipo: baseado em tempo):"),
      h("p", { class: "secret" }, setup.secret),
      h("p", { class: "muted" }, "Depois digite o código de 6 dígitos gerado para confirmar."),
      field("Código de 6 dígitos", code),
      h("button", { type: "submit", class: "btn btn-primary" }, "Confirmar e ativar"),
    );
  }

  function enabledView(status) {
    const pw = pwInput();
    const code = codeInput();
    const proof = () => ({ password: pw.value, code: code.value.trim() });
    const disableButton = h(
      "button",
      {
        type: "button",
        class: "btn",
        onClick: async () => {
          if (!window.confirm("Desativar o MFA? Todas as suas sessões serão encerradas.")) return;
          try {
            await request("/users/me/mfa/disable", { method: "POST", json: proof() });
            // The server revoked every session.
            await logout();
            ctx.setUser(null);
            ctx.flash = "MFA desativado. Entre novamente.";
            ctx.navigate("#/login");
          } catch (err) {
            fail(err);
          }
        },
      },
      "Desativar MFA",
    );
    return h(
      "div",
      {},
      h("p", { class: "success", role: "status" }, `MFA ativo. Códigos de recuperação restantes: ${status.recovery_codes_left}.`),
      h("p", { class: "muted" }, "Para gerar novos códigos ou desativar o MFA, confirme sua senha e um código do aplicativo (ou de recuperação)."),
      field("Senha atual", pw),
      field("Código", code),
      h(
        "div",
        { class: "stack" },
        h(
          "button",
          {
            type: "button",
            class: "btn",
            onClick: async () => {
              try {
                const res = await request("/users/me/mfa/recovery-codes", { method: "POST", json: proof() });
                card.replaceChildren(h("h2", {}, "Verificação em duas etapas (MFA)"), showRecoveryCodes(res.recovery_codes));
              } catch (err) {
                fail(err);
              }
            },
          },
          "Gerar novos códigos de recuperação",
        ),
        status.required ? h("p", { class: "muted" }, "Sua função exige MFA: ele não pode ser desativado. Em caso de perda do dispositivo, peça a um administrador para removê-lo.") : disableButton,
      ),
    );
  }

  refresh();
  return card;
}
