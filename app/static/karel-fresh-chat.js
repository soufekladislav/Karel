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
  const handle = drawer.querySelector(".karel-chat-resize");
  let width = 520;
  try { width = Number(localStorage.getItem("karel.chat.width")) || 520; } catch {}
  function fit() {
    const mobile = window.matchMedia("(max-width: 767px)").matches;
    drawer.style.width = mobile ? "100vw" : Math.min(Math.max(360, width), 1000, innerWidth - 24) + "px";
  }
  function save() { try { localStorage.setItem("karel.chat.width", String(width)); } catch {} }
  handle.addEventListener("pointerdown", e => {
    if (e.button !== 0) return;
    handle.setPointerCapture(e.pointerId);
    const start = e.clientX, original = drawer.getBoundingClientRect().width;
    const move = ev => { width = Math.min(1000, Math.max(360, original + start - ev.clientX)); fit(); };
    const stop = () => { handle.removeEventListener("pointermove", move); handle.removeEventListener("pointerup", stop); handle.removeEventListener("pointercancel", stop); save(); };
    handle.addEventListener("pointermove", move); handle.addEventListener("pointerup", stop); handle.addEventListener("pointercancel", stop);
  });
  handle.addEventListener("keydown", e => { if (!["ArrowLeft","ArrowRight"].includes(e.key)) return; e.preventDefault(); width = Math.min(1000,Math.max(360,width+(e.key==="ArrowLeft"?40:-40))); fit(); save(); });
  handle.addEventListener("dblclick", () => { width=520; fit(); save(); });
  window.addEventListener("resize", fit); fit();
  function unmount() {
    if (active) active.destroy();
    active = null;
    container.replaceChildren();
  }
  function mount() {
    unmount();
    if (host.dataset.configured !== "1") { container.textContent = "Fresh Chat čeká na konfiguraci nebo není pro tento účet povolen."; return; }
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
