import { finishEnrollment, login, loginWithMfa, startEnrollment } from "../api.js";
import { h } from "../dom.js";
import { qrCode } from "../qr.js";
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
  const button = h("button", { type: "submit", class: "btn btn-primary" }, "Sign in");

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
          if (result.enrollmentToken) return showEnrollmentStep(result.enrollmentToken);
          ctx.setUser(result.user);
          ctx.navigate("#/tickets");
        } catch (err) {
          message.replaceChildren(errorBox(err));
          button.disabled = false;
        }
      },
    },
    h("h1", {}, "Sign in"),
    flash && h("p", { class: "success", role: "status" }, flash),
    h("label", { class: "field" }, h("span", {}, "E-mail"), email),
    h("label", { class: "field" }, h("span", {}, "Password"), password),
    message,
    button,
  );
  view.append(form);

  // Policy: staff must enrol an authenticator before any session exists.
  async function showEnrollmentStep(enrollmentToken) {
    const note = h("div", { "aria-live": "polite" });
    const box = h("section", { class: "card form-narrow" }, h("h1", {}, "Set up two-step verification"), note, h("p", { class: "muted" }, "Loading…"));
    form.replaceWith(box);
    let setup;
    try {
      setup = await startEnrollment(enrollmentToken);
    } catch (err) {
      box.replaceChildren(h("h1", {}, "Set up two-step verification"), errorBox(err), h("button", { type: "button", class: "btn btn-small", onClick: () => ctx.navigate("#/login") }, "Back"));
      return;
    }
    const code = h("input", { type: "text", required: true, autocomplete: "one-time-code", inputmode: "numeric", minlength: 6, maxlength: 32, spellcheck: "false" });
    const submit = h("button", { type: "submit", class: "btn btn-primary" }, "Confirm and enable");
    const enrol = h(
      "form",
      {
        onSubmit: async (event) => {
          event.preventDefault();
          note.replaceChildren();
          submit.disabled = true;
          try {
            const { user, recoveryCodes } = await finishEnrollment(enrollmentToken, code.value.trim());
            showRecoveryCodes(user, recoveryCodes);
          } catch (err) {
            note.replaceChildren(errorBox(err));
            submit.disabled = false;
          }
        },
      },
      h("p", {}, "Your role requires MFA. Scan this QR code with your authenticator app, or add an account by entering this key manually (type: time-based):"),
      qrCode(setup.qr_rows, "QR code for your authenticator app"),
      h("p", { class: "secret" }, setup.secret),
      h("label", { class: "field" }, h("span", {}, "6-digit code"), code),
      submit,
    );
    box.append(enrol);
    box.querySelector("p.muted")?.remove();
    code.focus();

    function showRecoveryCodes(user, codes) {
      box.replaceChildren(
        h("h1", {}, "MFA enabled"),
        h("p", { class: "alert", role: "alert" }, "Save these recovery codes now. They will not be shown again and each one works only once."),
        h("ul", { class: "recovery-codes" }, codes.map((c) => h("li", {}, c))),
        h("button", { type: "button", class: "btn btn-primary", onClick: () => { ctx.setUser(user); ctx.navigate("#/tickets"); } }, "I saved the codes, continue"),
      );
    }
  }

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
    const submit = h("button", { type: "submit", class: "btn btn-primary" }, "Verify");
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
      h("h1", {}, "Two-step verification"),
      h("p", { class: "muted" }, "Enter the 6-digit code from your authenticator app or a recovery code."),
      h("label", { class: "field" }, h("span", {}, "Code"), code),
      note,
      submit,
      h("button", { type: "button", class: "btn btn-small", onClick: () => ctx.navigate("#/login") }, "Back"),
    );
    form.replaceWith(step);
    code.focus();
  }
}
