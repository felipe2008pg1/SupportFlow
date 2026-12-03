import { logout, request } from "../api.js";
import { h } from "../dom.js";
import { qrCode } from "../qr.js";
import { ROLE, errorBox, field } from "../ui.js";

export async function render(view, ctx) {
  const current = h("input", { type: "password", required: true, maxlength: 128, autocomplete: "current-password" });
  const next = h("input", { type: "password", required: true, minlength: 12, maxlength: 128, autocomplete: "new-password" });
  const confirm = h("input", { type: "password", required: true, minlength: 12, maxlength: 128, autocomplete: "new-password" });
  const message = h("div", { "aria-live": "polite" });
  const button = h("button", { type: "submit", class: "btn btn-primary" }, "Change password");

  const form = h(
    "form",
    {
      class: "card form-narrow",
      onSubmit: async (event) => {
        event.preventDefault();
        message.replaceChildren();
        if (next.value.length < 12) return message.replaceChildren(h("p", { class: "alert", role: "alert" }, "The new password must be at least 12 characters long."));
        if (next.value !== confirm.value) return message.replaceChildren(h("p", { class: "alert", role: "alert" }, "The confirmation does not match the new password."));
        button.disabled = true;
        try {
          await request("/users/me/password", { method: "POST", json: { current_password: current.value, new_password: next.value } });
          // The server revoked every session, so sign in again with the new password.
          await logout();
          ctx.setUser(null);
          ctx.flash = "Password changed. Sign in again with your new password.";
          ctx.navigate("#/login");
        } catch (err) {
          message.replaceChildren(errorBox(err));
          button.disabled = false;
        }
      },
    },
    h("h1", {}, "My account"),
    h("p", { class: "muted" }, `${ctx.user.email} · ${ROLE[ctx.user.role]}`),
    h("h2", {}, "Change password"),
    field("Current password", current),
    field("New password (12 to 128 characters)", next),
    field("Confirm new password", confirm),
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
      h("p", { class: "alert", role: "alert" }, "Save these recovery codes now. They will not be shown again and each one works only once."),
      h("ul", { class: "recovery-codes" }, codes.map((c) => h("li", {}, c))),
    );

  async function refresh() {
    message.replaceChildren();
    try {
      const status = await request("/users/me/mfa");
      card.replaceChildren(h("h2", {}, "Two-step verification (MFA)"), message, status.enabled ? enabledView(status) : disabledView());
    } catch (err) {
      card.replaceChildren(h("h2", {}, "Two-step verification (MFA)"), errorBox(err));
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
            card.replaceChildren(h("h2", {}, "Two-step verification (MFA)"), message, confirmView(setup));
          } catch (err) {
            fail(err);
          }
        },
      },
      h("p", { class: "muted" }, "Protects your account with a temporary code from an authenticator app. Recommended for technicians and administrators."),
      field("Current password", pw),
      h("button", { type: "submit", class: "btn btn-primary" }, "Enable MFA"),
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
            card.replaceChildren(h("h2", {}, "Two-step verification (MFA)"), h("p", { class: "success", role: "status" }, "MFA enabled."), showRecoveryCodes(res.recovery_codes));
          } catch (err) {
            fail(err);
          }
        },
      },
      h("p", {}, "Scan this QR code with your authenticator app, or add an account by entering this key manually (type: time-based):"),
      qrCode(setup.qr_rows, "QR code for your authenticator app"),
      h("p", { class: "secret" }, setup.secret),
      h("p", { class: "muted" }, "Then enter the 6-digit code it generates to confirm."),
      field("6-digit code", code),
      h("button", { type: "submit", class: "btn btn-primary" }, "Confirm and enable"),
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
          if (!window.confirm("Disable MFA? All your sessions will be signed out.")) return;
          try {
            await request("/users/me/mfa/disable", { method: "POST", json: proof() });
            // The server revoked every session.
            await logout();
            ctx.setUser(null);
            ctx.flash = "MFA disabled. Sign in again.";
            ctx.navigate("#/login");
          } catch (err) {
            fail(err);
          }
        },
      },
      "Disable MFA",
    );
    return h(
      "div",
      {},
      h("p", { class: "success", role: "status" }, `MFA is active. Recovery codes left: ${status.recovery_codes_left}.`),
      h("p", { class: "muted" }, "To generate new codes or disable MFA, confirm your password and a code from the app (or a recovery code)."),
      field("Current password", pw),
      field("Code", code),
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
                card.replaceChildren(h("h2", {}, "Two-step verification (MFA)"), showRecoveryCodes(res.recovery_codes));
              } catch (err) {
                fail(err);
              }
            },
          },
          "Generate new recovery codes",
        ),
        status.required ? h("p", { class: "muted" }, "Your role requires MFA: it cannot be disabled. If you lose your device, ask an administrator to remove it.") : disableButton,
      ),
    );
  }

  refresh();
  return card;
}
