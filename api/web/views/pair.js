// Connect this browser: the person types the code `cicada ui` showed (ruling 32: never a code in a link).
import { ApiError, pair } from "../api.js";
import { h } from "../dom.js";

function platformName() {
  const p = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || "";
  if (/win/i.test(p)) return "Windows";
  if (/mac/i.test(p)) return "Mac";
  if (/linux|x11/i.test(p)) return "Linux";
  return "";
}

// "abcd efgh" -> "ABCD-EFGH" as typed.
function shape(value) {
  const clean = value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 8);
  return clean.length > 4 ? `${clean.slice(0, 4)}-${clean.slice(4)}` : clean;
}

export function pairView(onPaired) {
  const field = h("input", {
    class: "code-field", id: "code", autocomplete: "one-time-code", inputmode: "text", spellcheck: "false",
    placeholder: "XXXX-XXXX", "aria-label": "Pairing code", maxlength: "9",
  });
  const status = h("p", { class: "pair-status", role: "status" });
  const button = h("button", { class: "button primary", type: "submit", disabled: true }, "Connect");

  field.addEventListener("input", () => {
    const at = field.selectionStart === field.value.length;
    field.value = shape(field.value);
    if (at) field.selectionStart = field.selectionEnd = field.value.length;
    button.disabled = field.value.replace("-", "").length !== 8;
    status.textContent = "";
  });

  const form = h("form", {
    class: "pair-form",
    onsubmit: async (event) => {
      event.preventDefault();
      button.disabled = true;
      status.textContent = "Connecting…";
      const where = platformName();
      try {
        await pair(field.value, where ? `Browser on ${where}` : "Browser");
        onPaired();
      } catch (err) {
        status.textContent = err instanceof ApiError ? err.message : "That didn't work. Try again.";
        button.disabled = false;
        field.focus();
        field.select();
      }
    },
  }, field, button);

  const view = h("main", { class: "pair" },
    h("div", { class: "pair-card" },
      h("div", { class: "mark", "aria-hidden": "true" }),
      h("h1", {}, "Connect this browser"),
      h("p", { class: "secondary" }, "In a terminal on the computer Cicada runs on, run ",
        h("code", {}, "cicada ui"), " and type the code it shows."),
      form,
      status));
  queueMicrotask(() => field.focus());
  return view;
}
