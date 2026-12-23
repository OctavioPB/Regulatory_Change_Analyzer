// Radar regulatorio: the only script on the site (CSP: script-src 'self').
// 1. Age warning, by the reader's clock: shown when the last run is older than the threshold,
//    even if no job has run to update this page (ADR-009).
// 2. Filters on the index (the list works without JavaScript; filters just hide cards).
(function () {
  "use strict";

  function staleCheck() {
    var body = document.body;
    var last = Date.parse(body.getAttribute("data-last-run") || "");
    var hours = parseFloat(body.getAttribute("data-stale-hours") || "36");
    var banner = document.getElementById("stale");
    if (!banner) return;
    if (isNaN(last) || (Date.now() - last) / 3600000 > hours) banner.hidden = false;
  }

  function filters() {
    var form = document.getElementById("filters");
    var list = document.getElementById("entries");
    if (!form || !list) return;
    form.hidden = false;
    var selects = form.querySelectorAll("select[data-filter]");
    function apply() {
      var wanted = {};
      selects.forEach(function (s) { wanted[s.getAttribute("data-filter")] = s.value; });
      list.querySelectorAll("li.entry").forEach(function (li) {
        var show = Object.keys(wanted).every(function (k) {
          return !wanted[k] || li.getAttribute("data-" + k) === wanted[k];
        });
        li.hidden = !show;
      });
    }
    selects.forEach(function (s) { s.addEventListener("change", apply); });
  }

  staleCheck();
  filters();
})();
