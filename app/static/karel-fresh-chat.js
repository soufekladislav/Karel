(() => {
  "use strict";
  const host = document.getElementById("karel-fresh-chat-host");
  if (!host) return;
  const launcher = document.getElementById("karel-fresh-chat-launcher");
  const drawer = document.getElementById("karel-fresh-chat-drawer");
  const close = document.getElementById("karel-fresh-chat-close");
  const select = document.getElementById("karel-fresh-chat-project");
  const container = document.getElementById("karel-fresh-chat-container");
  const known = new Set(["chat","development","tasks","docs","github","website","testing","releases",
    "outputs","history","files","components","manage","settings","library","portfolio","account","admin"]);
  let active = null;
  function unmount() {
    if (active) active.destroy();
    active = null;
    container.replaceChildren();
  }
  function mount() {
    unmount();
    if (!select.value) {
      container.textContent = "Vyber projekt, se kterým chceš pracovat.";
      return;
    }
    if (!window.FreshChatConnector) {
      container.textContent = "Fresh Chat se nepodařilo načíst.";
      return;
    }
    try {
      active = window.FreshChatConnector.mount({
        container, appCode: host.dataset.appCode, grantUrl: "/fresh-chat/bootstrap",
        context: { project_id: select.value, module: known.has(host.dataset.module) ? host.dataset.module : "portfolio" },
        mode: "drawer"
      });
    } catch {
      container.textContent = "Fresh Chat není dostupný.";
    }
  }
  function hide() {
    unmount();
    drawer.hidden = true;
    launcher.setAttribute("aria-expanded", "false");
    launcher.focus();
  }
  launcher.addEventListener("click", () => {
    drawer.hidden = false;
    launcher.setAttribute("aria-expanded", "true");
    mount();
    close.focus();
  });
  close.addEventListener("click", hide);
  select.addEventListener("change", () => { if (!drawer.hidden) mount(); });
  document.addEventListener("keydown", event => { if (!drawer.hidden && event.key === "Escape") hide(); });
})();
