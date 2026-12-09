// Wait for the backend on this computer, then open the web UI. The shell names the backend in `window.__CICADA__`.
(function () {
  var base = (window.__CICADA__ && window.__CICADA__.base) || "http://127.0.0.1:8000";
  var status = document.getElementById("status");
  var tries = 0;
  function check() {
    tries += 1;
    // An opaque answer is enough: something answers on the backend's port, and the page itself checks the rest.
    fetch(base + "/healthz", { mode: "no-cors", cache: "no-store" })
      .then(function () { window.location.replace(base + "/ui/"); })
      .catch(function () {
        if (tries === 4) {
          status.textContent = "Cicada isn't running on this computer yet. It starts when you sign in to Windows; " +
            "this window opens as soon as it answers.";
        }
        setTimeout(check, tries < 10 ? 500 : 2000);
      });
  }
  check();
})();
