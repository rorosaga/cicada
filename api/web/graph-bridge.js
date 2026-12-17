// The graph's frame (G187). graph.js speaks to its host through WebKit's message handler, as it does inside the Mac
// app's WKWebView. Here that handler hands each message to the web UI around the frame, on this origin only; the web UI
// drives graph.js back through the same functions the Mac app calls (updateGraph, applyFilters, setTheme, ...).
(function () {
  "use strict";
  var host = window.parent && window.parent !== window ? window.parent : null;
  var handler = {
    postMessage: function (message) {
      if (host) host.postMessage({ cicadaGraph: String(message) }, window.location.origin);
    },
  };
  window.webkit = { messageHandlers: { cicada: handler } };
})();
