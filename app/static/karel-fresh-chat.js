(() => {
  "use strict";
  const host = document.getElementById("karel-fresh-chat-host");
  if (!host) return;
  const launcher = document.getElementById("karel-fresh-chat-launcher");
  const drawer = document.getElementById("karel-fresh-chat-drawer");
  const close = document.getElementById("karel-fresh-chat-close");
  const select = document.getElementById("karel-fresh-chat-project");
  const container = document.getElementById("karel-fresh-chat-container");
  const known = new Set(["chat","development","tasks","docs","github","website","testing","staging","releases",
    "outputs","history","files","components","manage","settings","library","portfolio","account","admin"]);
  let active = null;
  const handle = drawer.querySelector(".karel-chat-resize");
  let width = 520;
  try { width = Number(localStorage.getItem("karel.chat.width")) || 520; } catch {}
  function fit() {
    const mobile = window.matchMedia("(max-width: 767px)").matches;
    drawer.style.width = mobile ? "100%" : Math.min(Math.max(360, width), 1000, innerWidth - 24) + "px";
    const vp=window.visualViewport;
    drawer.style.height=mobile&&vp?Math.floor(vp.height)+"px":"";
    drawer.style.top=mobile&&vp?Math.max(0,vp.offsetTop)+"px":"";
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
  window.addEventListener("resize", fit); window.visualViewport?.addEventListener("resize",fit); window.visualViewport?.addEventListener("scroll",fit); fit();
  function unmount() {
    if (active) active.destroy();
    active = null;
    container.replaceChildren();
  }
  const explanations={
    disabled:"Fresh Chat je vypnutý v serverové konfiguraci.",
    configuration:"Serverová konfigurace Fresh Chatu není úplná nebo platná.",
    user_not_enabled:"Tento účet nemá aktivovaný Fresh Chat.",
    host_auth:"Fresh Chat odmítl registraci aplikace nebo servisní klíč.",
    origin_mismatch:"Origin aplikace neodpovídá registraci ve Fresh Chatu.",
    callback_denied:"Fresh Chat nedostal potvrzení oprávnění z Karla.",
    callback_unavailable:"Pracovní kontext Karla není dostupný. Zkontroluj callback a serverové logy.",
    billing_changed:"Provozní klíč AI Engine se změnil. Obnov párování.",
    context_size:"Pracovní kontext překročil povolenou velikost.",
    context_invalid:"Vybraný projekt nebo pracovní kontext není dostupný.",
    session_schema_missing:"Chybí databázová tabulka nebo sloupce relací Fresh Chatu. Je nutná migrace po záloze.",
    session_database_unavailable:"Nelze ověřit databázové schéma relací Fresh Chatu.",
    engine_key_rejected:"AI Engine odmítl provozní klíč Karla.",
    engine_unavailable:"AI Engine není dostupný.",
    session_prepare:"Karel nedokázal vytvořit místní relaci.",
    identity_failed:"Fresh Chat nedokázal vytvořit pracovní identitu.",
    remote_rejected:"Centrální Fresh Chat požadavek odmítl.",
    remote_unavailable:"Centrální Fresh Chat není dostupný.",
    credits:"AI Engine odmítl požadavek kvůli kreditům.",
    connector:"Provozní API klíč Karla nebyl ověřený.",
    frame_timeout:"Centrální chat se nenačetl. Ověř registraci a origin.",
    host_timeout:"Ověření relace překročilo časový limit.",
    host_network:"Nepodařilo se spojit s Karlem.",
    host_response_invalid:"Karel vrátil neplatnou odpověď. Ověř přihlášení a server.",
    host_rejected:"Karel odmítl vytvoření relace.",
    network:"Nepodařilo se spojit s centrálním Fresh Chatem.",
    no_project:"Vyber projekt, se kterým chceš pracovat."
  };
  function notice(code,status=0) {
    const box=document.createElement("div");box.className="karel-chat-notice";
    const title=document.createElement("strong");title.textContent=code==="no_project"?"Vyber projekt":"Fresh Chat není připraven";
    const p=document.createElement("p");p.textContent=explanations[code]||explanations.host_rejected;
    box.append(title,p);
    if(host.dataset.admin==="1"&&code!=="no_project"){
      const detail=document.createElement("p");detail.textContent="Diagnostika: "+(Object.hasOwn(explanations,code)?code:"host_rejected")+(Number.isInteger(status)&&status>=400&&status<=599?" · HTTP "+status:"");box.append(detail);
      const link=document.createElement("a");link.className="btn small secondary";link.href="/admin?integration_checked=chat#integrations";link.textContent="Ověřit připojení";box.append(link);
    }
    if(code!=="no_project"){const retry=document.createElement("button");retry.type="button";retry.className="btn small secondary";retry.textContent="Zkusit znovu";retry.addEventListener("click",mount);box.append(retry);}
    container.replaceChildren(box);
  }
  function mount() {
    unmount();
    if (host.dataset.configured !== "1") { notice(host.dataset.activationError||"configuration"); return; }
    if (!select.value) {
      notice("no_project");
      return;
    }
    if (!window.FreshChatConnector) {
      notice("frame_timeout");
      return;
    }
    try {
      active = window.FreshChatConnector.mount({
        container, appCode: host.dataset.appCode, grantUrl: "/fresh-chat/bootstrap",
        context: { project_id: select.value, module: known.has(host.dataset.module) ? host.dataset.module : "portfolio" },
        mode: "drawer",onError: ({code,status}) => notice(code,status)
      });
    } catch {
      notice("host_rejected");
    }
  }
  function hide() {
    unmount();
    drawer.hidden = true;
    launcher.hidden=false;
    launcher.setAttribute("aria-expanded", "false");
    launcher.focus();
  }
  launcher.addEventListener("click", () => {
    drawer.hidden = false;
    launcher.hidden=true;
    fit();
    launcher.setAttribute("aria-expanded", "true");
    mount();
    close.focus();
  });
  close.addEventListener("click", hide);
  select.addEventListener("change", () => { if (!drawer.hidden) mount(); });
  document.addEventListener("keydown", event => { if (!drawer.hidden && event.key === "Escape") hide(); });
})();
