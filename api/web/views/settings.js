// Settings (G187): an in-app panel, centred over the window (DR-33), opened by the gear or Ctrl/⌘ comma and closed by
// Esc. What a person settles here through the backend's own routes: the devices that hold a key to this Cicada, and,
// in a browser, this browser's own connection.
import { ApiError, forget, get, inShell, request } from "../api.js";
import { h, shortDate } from "../dom.js";

let open = null;

function deviceRow(d, redraw) {
  const when = d.lastUsedAt ? `Last used ${shortDate(d.lastUsedAt)}` : "Not used yet";
  const meta = [d.current ? "This browser" : null, when].filter(Boolean).join(" · ");
  const row = h("div", { class: "settings-row" },
    h("div", {}, h("span", { class: "row-title" }, d.name || d.id), h("span", { class: "row-meta" }, meta)));
  if (!d.current) {
    // Revoking ends that device's key at once; a second click confirms it.
    const revoke = h("button", { class: "text-button", type: "button" }, "Revoke");
    revoke.addEventListener("click", () => {
      if (revoke.dataset.armed !== "1") { revoke.dataset.armed = "1"; revoke.textContent = "Revoke?"; return; }
      request("DELETE", `/devices/${encodeURIComponent(d.id)}`).then(redraw).catch((err) => {
        if (!(err instanceof ApiError)) throw err;
        revoke.textContent = err.message;
      });
    });
    row.append(revoke);
  }
  return row;
}

function devices() {
  const box = h("div", { class: "settings-group" }, h("p", { class: "tertiary" }, "Opening…"));
  const draw = () => get("/devices").then((data) => {
    const live = ((data && data.devices) || []).filter((d) => !d.revokedAt && d.state !== "revoked");
    box.replaceChildren(...(live.length ? live.map((d) => deviceRow(d, draw))
      : [h("p", { class: "secondary" }, "No other device holds a key to this Cicada.")]));
  }).catch((err) => {
    if (!(err instanceof ApiError)) throw err;
    box.replaceChildren(h("p", { class: "secondary" }, err.message));
  });
  draw();
  return box;
}

export function closeSettings() {
  if (!open) return false;
  open.close();
  return true;
}

export function openSettings(onDisconnect) {
  if (open) return;
  const close = h("button", { class: "text-button", type: "button", autofocus: true }, "Done");
  const panel = h("dialog", { class: "settings", "aria-label": "Settings" },
    h("div", { class: "settings-head" }, h("h1", {}, "Settings"), close),
    h("section", {}, h("h2", { class: "label" }, "Devices"), devices()),
    inShell() ? null : h("section", {}, h("h2", { class: "label" }, "This browser"),
      h("div", { class: "settings-row" },
        h("span", { class: "row-meta" }, "Disconnecting asks for a new code here; your memory stays as it is."),
        h("button", { class: "button", type: "button", onclick: () => { panel.close(); forget(); onDisconnect(); } },
          "Disconnect"))));
  close.addEventListener("click", () => panel.close());
  panel.addEventListener("close", () => { panel.remove(); open = null; });
  panel.addEventListener("click", (event) => { if (event.target === panel) panel.close(); }); // the backdrop
  document.body.append(panel);
  open = panel;
  panel.showModal();
}
