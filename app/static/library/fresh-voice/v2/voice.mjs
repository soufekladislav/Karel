// Fresh Voice 2.0.1 — packaged Czech voice, no Engine or network text/audio.
export function splitSpeech(text, limit = 180) {
  const clean = String(text ?? '').replace(/\s+/gu, ' ').trim();
  const chunks = [];
  let rest = clean;
  while (rest.length > limit) {
    const head = rest.slice(0, limit + 1);
    let at = Math.max(head.lastIndexOf('. '), head.lastIndexOf('! '), head.lastIndexOf('? '));
    at = at >= limit / 2 ? at + 1 : head.lastIndexOf(' ');
    if (at <= 0) at = limit;
    if (/[\uD800-\uDBFF]$/u.test(rest.slice(0, at))) at--;
    chunks.push(rest.slice(0, at).trim());
    rest = rest.slice(at).trimStart();
  }
  if (rest) chunks.push(rest);
  return chunks.filter(Boolean);
}

// Only the host chooses a same-origin, immutable static worker URL.
// The audio context is created/resumed inside the actual click (iOS/PWA).
export function createFreshVoice({workerUrl, AudioContext, Worker}) {
  const supported = typeof AudioContext === 'function' && typeof Worker === 'function' && typeof WebAssembly === 'object';
  const listeners = new Set(), pending = new Map();
  const empty = () => ({activeId:null,errorId:null,error:'',status:''});
  let snapshot = empty(), generation = 0, request = 0, worker = null, context = null, source = null;
  let finishPlayback = null;
  const publish = next => { snapshot = next; listeners.forEach(fn => fn()); };
  const stop = id => {
    if (id !== undefined && snapshot.activeId !== id && snapshot.errorId !== id) return;
    generation++;
    if (source) { try { source.onended = null; source.stop(); source.disconnect(); } catch {} source = null; }
    if (finishPlayback) { finishPlayback(); finishPlayback = null; }
    for (const resolve of pending.values()) resolve({cancelled:true});
    pending.clear();
    publish(empty());
  };
  function resetWorker(message) {
    worker?.terminate(); worker = null;
    for (const resolve of pending.values()) resolve({error:message});
    pending.clear();
  }
  function ensureWorker() {
    if (worker) return worker;
    const created = new Worker(workerUrl);
    worker = created;
    created.onmessage = ({data}) => {
      if (worker !== created) return;
      if (data.type === 'status') {
        if (pending.has(data.id) && snapshot.activeId) publish({...snapshot,status:data.status});
        return;
      }
      const resolve = pending.get(data.id);
      if (!resolve) return;
      pending.delete(data.id); resolve(data);
    };
    created.onerror = () => { if (worker === created) resetWorker('Hlas se nepodařilo načíst. Zkus čtení znovu.'); };
    return created;
  }
  function synth(text) {
    return new Promise(resolve => {
      const id = ++request;
      try { const w = ensureWorker(); pending.set(id,resolve); w.postMessage({id,text}); }
      catch { pending.delete(id); resolve({error:'Hlas se nepodařilo načíst.'}); }
    });
  }
  function play(result, token) {
    if (token !== generation) return Promise.resolve();
    if (context.state !== 'running') throw Error('Zvuk je pozastaven. Stiskni znovu Přečíst nahlas.');
    const pcm = result.pcm;
    if (!(pcm instanceof Float32Array) || !pcm.length || !Number.isFinite(result.sampleRate)) throw Error('Hlas nevytvořil zvuk.');
    const buffer = context.createBuffer(1,pcm.length,result.sampleRate);
    buffer.copyToChannel(pcm,0);
    return new Promise((resolve,reject) => {
      const node = context.createBufferSource(); source = node; finishPlayback = resolve;
      node.buffer = buffer; node.connect(context.destination);
      node.onended = () => { node.disconnect(); if (source === node) { source = null; finishPlayback = null; } resolve(); };
      try { node.start(); } catch (e) { node.disconnect(); source = null; finishPlayback = null; reject(e); }
    });
  }
  const toggle = (id,text) => {
    if (snapshot.activeId === id) { stop(id); return; }
    stop();
    if (!supported) { publish({...empty(),errorId:id,error:'Tento prohlížeč nepodporuje místní předčítání.'}); return; }
    const deferred = typeof text === 'function';
    if (!deferred && !splitSpeech(text).length) return;
    const token = generation;
    let unlocked;
    try {
      if (!context || context.state === 'closed') context = new AudioContext();
      // Do not defer resume until after model download or RPC.
      unlocked = context.resume();
    } catch { publish({...empty(),errorId:id,error:'Zvuk nelze spustit. Zkus čtení znovu.'}); return; }
    publish({...empty(),activeId:id,status:deferred?'Načítám článek…':'Připravuji český hlas…'});
    void (async () => {
      try {
        // Keep the original user gesture even if article text arrives asynchronously.
        const [,loaded] = await Promise.all([unlocked,deferred?text():text]);
        if (token !== generation) return;
        const chunks = splitSpeech(loaded);
        if (!chunks.length) throw Error('Text článku není dostupný.');
        publish({...empty(),activeId:id,status:'Připravuji český hlas…'});
        let next = synth(chunks[0]);
        for (let i=0;i<chunks.length;i++) {
          const result = await next;
          if (token !== generation || result.cancelled) return;
          if (result.error) throw Error(result.error);
          publish({...empty(),activeId:id,status:''});
          // Prepare at most one short next chunk while the current one plays.
          next = i+1<chunks.length ? synth(chunks[i+1]) : null;
          await play(result,token);
        }
        if (token === generation) stop(id);
      } catch (e) {
        if (token !== generation) return;
        stop(); resetWorker('Čtení bylo přerušeno.');
        publish({...empty(),errorId:id,error:e instanceof Error?e.message:'Předčítání se nepodařilo.'});
      }
    })();
  };
  return {supported,toggle,stop,getSnapshot:()=>snapshot,subscribe:fn=>{listeners.add(fn);return()=>listeners.delete(fn);}};
}
