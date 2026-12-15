(() => {
  const tabs = Array.from(document.querySelectorAll(".tab-button"));
  const panels = Array.from(document.querySelectorAll(".panel[data-panel]"));
  if (!tabs.length || !panels.length) return;

  function activate(name, syncHash) {
    tabs.forEach((tab) => {
      const active = tab.dataset.tab === name;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-pressed", active ? "true" : "false");
    });
    panels.forEach((panel) => {
      panel.classList.toggle("is-active", panel.dataset.panel === name);
    });
    if (syncHash) {
      history.replaceState(null, "", name === "desk" ? location.pathname : `#${name}`);
    }
  }

  tabs.forEach((tab) => {
    tab.addEventListener("click", () => activate(tab.dataset.tab, true));
  });

  const initial = location.hash.replace("#", "");
  if (initial && panels.some((panel) => panel.dataset.panel === initial)) {
    activate(initial, false);
  }
})();
