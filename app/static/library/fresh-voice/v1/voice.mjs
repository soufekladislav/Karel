// Fresh Voice v1.0.0 — local, user-initiated read aloud. No network or storage.
export function splitSpeech(text, limit = 220) {
  const clean = String(text ?? "").replace(/\s+/gu, " ").trim();
  const chunks = [];
  let rest = clean;
  while (rest.length > limit) {
    // Prefer a sentence boundary, then a word boundary. Never split a surrogate pair.
    const head = rest.slice(0, limit + 1);
    let at = Math.max(head.lastIndexOf(". "), head.lastIndexOf("! "), head.lastIndexOf("? "));
    at = at >= limit / 2 ? at + 1 : head.lastIndexOf(" ");
    if (at <= 0) at = Array.from(rest.slice(0, limit + 1)).join("").slice(0, limit).length;
    if (/[\uD800-\uDBFF]$/u.test(rest.slice(0, at))) at--;
    chunks.push(rest.slice(0, at).trim());
    rest = rest.slice(at).trimStart();
  }
  if (rest) chunks.push(rest);
  return chunks.filter(Boolean);
}

export function createFreshVoice(synthesis, Utterance, defaultLang = "cs-CZ") {
  const supported = Boolean(synthesis && typeof synthesis.speak === "function" &&
    typeof synthesis.cancel === "function" && typeof synthesis.getVoices === "function" &&
    typeof Utterance === "function");
  let snapshot = {activeId: null, errorId: null, error: ""};
  let generation = 0;
  let current = null;
  const listeners = new Set();
  const publish = (next) => {
    snapshot = next;
    listeners.forEach(fn => fn());
  };
  const reset = () => ({activeId: null, errorId: null, error: ""});
  const stop = (id) => {
    if (id !== undefined && snapshot.activeId !== id && snapshot.errorId !== id) return;
    generation++;
    const active = snapshot.activeId !== null;
    current = null;
    publish(reset());
    if (supported && active) {
      try { synthesis.cancel(); } catch { /* browser already stopped */ }
    }
  };
  const fail = (id, message, token) => {
    if (token !== generation) return;
    generation++;
    current = null;
    publish({activeId:null, errorId:id, error:message});
    try { synthesis.cancel(); } catch { /* no queued speech */ }
  };
  const toggle = (id, text, lang = defaultLang) => {
    if (snapshot.activeId === id) { stop(id); return; }
    stop();
    if (!supported) { publish({activeId:null,errorId:id,error:"Prohlížeč nepodporuje předčítání."}); return; }
    const chunks = splitSpeech(text);
    if (!chunks.length) return;
    let voices;
    try { voices = synthesis.getVoices().filter(v => v.localService === true); }
    catch { voices = []; }
    const requested = String(lang || defaultLang).toLowerCase();
    const base = requested.split("-")[0];
    const voice = voices.find(v => v.lang.toLowerCase() === requested) ||
      voices.find(v => v.lang.toLowerCase().split("-")[0] === base);
    if (!voice) {
      publish({activeId:null,errorId:id,error:voices.length ?
        "Pro tento jazyk není dostupný místní hlas. Zkontroluj nastavení zařízení." :
        "Místní hlas není dostupný. Zkontroluj nastavení hlasů zařízení a zkus znovu."});
      return;
    }
    const token = ++generation;
    let index = 0;
    publish({activeId:id,errorId:null,error:""});
    const next = () => {
      if (token !== generation) return;
      if (index >= chunks.length) {
        current = null;
        publish(reset());
        return;
      }
      try {
        const utterance = new Utterance(chunks[index++]);
        current = utterance;
        utterance.voice = voice;
        utterance.lang = voice.lang;
        utterance.onend = () => { if (current === utterance) next(); };
        utterance.onerror = () => {
          if (current === utterance) fail(id, "Předčítání se nepodařilo. Zkus znovu.", token);
        };
        synthesis.speak(utterance);
      } catch {
        fail(id, "Předčítání se nepodařilo. Zkus znovu.", token);
      }
    };
    next();
  };
  return {
    supported, toggle, stop,
    getSnapshot: () => snapshot,
    subscribe: fn => { listeners.add(fn); return () => { listeners.delete(fn); }; }
  };
}
