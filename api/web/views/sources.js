// Sources (G187): the services Cicada reads through their own sign-in (`/sources/connectors`). Connecting is one click:
// the sign-in opens in the person's own browser and comes back to this computer's Cicada. Nothing here reads a folder
// on this machine: readers of private folders are the app's alone, and their rows say so.
import { ApiError, get, post, request } from "../api.js";
import { h, shortDate } from "../dom.js";

const WAIT_MS = 3000;
const WAIT_TRIES = 60; // about three minutes for a sign-in in the other window

function status(c) {
  if (c.lastError) return c.lastError;
  if (c.connected) return c.lastSync ? `Read ${shortDate(c.lastSync)}` : "Connected";
  return c.reads || c.detail || "";
}

function row(c, redraw) {
  const note = h("p", { class: "row-meta" });
  const actions = h("div", { class: "row-actions" });
  const say = (words) => { note.textContent = words || ""; };
  let form = null;
  const busy = (button, on) => { button.disabled = on; };

  const fail = (err) => {
    if (!(err instanceof ApiError)) throw err;
    say(err.message);
  };

  if (c.connected) {
    const read = h("button", { class: "button", type: "button" }, "Read now");
    read.addEventListener("click", () => {
      busy(read, true);
      say("Reading…");
      post(`/sources/connectors/${encodeURIComponent(c.id)}/sync`, {}).then((r) => {
        say(r.status === "error" ? (r.error || r.reason || "It could not be read.")
          : r.new ? `${r.new} new` : "Nothing new");
      }).catch(fail).finally(() => busy(read, false));
    });
    // Disconnecting forgets the sign-in, never what was read: a second click confirms it.
    const off = h("button", { class: "text-button", type: "button" }, "Disconnect");
    off.addEventListener("click", () => {
      if (off.dataset.armed !== "1") { off.dataset.armed = "1"; off.textContent = "Disconnect?"; return; }
      request("DELETE", `/sources/connectors/${encodeURIComponent(c.id)}/credentials`).then(redraw).catch(fail);
    });
    actions.append(read, off);
  } else if (c.appSignIn || c.clientNeeded) {
    actions.append(h("span", { class: "row-meta" }, "Connects from the Mac app for now"));
  } else if (c.loginMode === "credentials" && (c.fields || []).length) {
    // One click opens the fields under the row; their own Connect sends them.
    const open = h("button", { class: "button primary", type: "button" }, "Connect");
    form = h("form", { class: "source-form", hidden: true },
      c.fields.map((f) => h("input", { class: "field", name: f.name, type: f.secret ? "password" : "text",
        placeholder: f.label, "aria-label": f.label, autocomplete: "off" })),
      h("button", { class: "button", type: "submit" }, "Connect"),
      c.tokenHelp ? h("p", { class: "row-meta" }, c.tokenHelp) : null);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const fields = Object.fromEntries(new FormData(form));
      request("PUT", `/sources/connectors/${encodeURIComponent(c.id)}/credentials`, { body: { fields } })
        .then(redraw).catch(fail);
    });
    open.addEventListener("click", () => {
      form.hidden = false;
      open.hidden = true;
      form.querySelector("input").focus();
    });
    actions.append(open);
  } else if (c.loginMode === "credentials") {
    // No sign-in in this build and nothing to type (Reddit, ruling 128): its other ways in are the Mac app's.
    actions.append(h("span", { class: "row-meta" }, "Set up from the Mac app"));
  } else {
    const connect = h("button", { class: "button primary", type: "button" }, "Connect");
    connect.addEventListener("click", () => {
      busy(connect, true);
      post(`/sources/connectors/${encodeURIComponent(c.id)}/authorize`, {}).then((r) => {
        // The person's own browser, never this window. A browser that blocks a window opened after a wait gets a link.
        const win = window.open(r.authorizeUrl, "_blank");
        if (win) {
          win.opener = null;
          say("Finish signing in in your browser.");
        } else {
          actions.replaceChildren(h("a", { class: "button primary", href: r.authorizeUrl, target: "_blank",
            rel: "noopener noreferrer" }, "Sign in"));
          say("");
        }
        let tries = 0;
        const wait = () => get(`/sources/connectors/${encodeURIComponent(c.id)}`).then((s) => {
          if (s.connected) { redraw(); return; }
          if (++tries < WAIT_TRIES) setTimeout(wait, WAIT_MS);
          else { say("The sign-in didn't come back. Try again."); busy(connect, false); }
        }).catch(fail);
        setTimeout(wait, WAIT_MS);
      }).catch((err) => { busy(connect, false); fail(err); });
    });
    actions.append(connect);
  }
  say(status(c));
  return h("div", { class: "source" },
    h("div", { class: "source-text" }, h("span", { class: "row-title" }, c.label), note),
    actions, form);
}

export function sourcesView() {
  const list = h("div", { class: "sources-list" }, h("p", { class: "tertiary" }, "Opening…"));
  const head = h("p", { class: "eyebrow-row" }, "Sources");
  const view = h("main", { class: "list-page" }, h("div", { class: "list-column" }, head, list));
  const draw = () => get("/sources/connectors").then((data) => {
    const all = (data && data.connectors) || [];
    const on = all.filter((c) => c.connected);
    const off = all.filter((c) => !c.connected);
    list.replaceChildren(...[
      on.length ? h("section", {}, h("h2", { class: "label" }, "Connected"), on.map((c) => row(c, draw))) : null,
      off.length ? h("section", {}, h("h2", { class: "label" }, "More to connect"), off.map((c) => row(c, draw))) : null,
      all.length ? null : h("p", { class: "secondary" }, "No sources to connect here.")].filter(Boolean));
    // (replaceChildren would print a null as text: only the sections that exist are drawn, DR-81.)
  }).catch((err) => {
    if (!(err instanceof ApiError)) throw err;
    list.replaceChildren(h("p", { class: "secondary" }, err.message));
  });
  draw();
  return view;
}
