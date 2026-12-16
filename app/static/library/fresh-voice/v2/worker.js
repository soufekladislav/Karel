/* Fresh Voice 2.0.2 – dedicated worker. All runtime assets are same-origin.
   No messages, audio, or credentials are sent to any service. */
'use strict';
const CACHE = 'fresh-voice-assets-2.0.0';
const base = new URL('./',self.location.href);
const asset = name => new URL(name,base).href;
let session, config, phonemizeData, initialized;
let queue = Promise.resolve();
async function cached(name) {
  const url = asset(name);
  // Cross-origin iframe/private mode may disallow local storage; HTTP cache still works.
  let cache;
  try { cache = await caches.open(CACHE); const hit = await cache.match(url); if (hit) return hit; } catch {}
  const response = await fetch(url,{cache:'force-cache',credentials:'omit'});
  if (!response.ok) throw Error('Český hlas se nepodařilo stáhnout.');
  if (cache) { try { await cache.put(url,response.clone()); } catch {} }
  return response;
}
async function init() {
  importScripts(asset('ort.wasm.min.js'),asset('piper_phonemize.js'));
  // No SharedArrayBuffer/cross-origin isolation prerequisite in embedded Advisor.
  ort.env.wasm.numThreads = 1;
  ort.env.wasm.proxy = false;
  ort.env.wasm.wasmPaths = base.href;
  const [cfg,phonemes,model] = await Promise.all([
    cached('jirka.onnx.json').then(r=>r.json()),
    cached('piper_phonemize.data').then(r=>r.arrayBuffer()),
    cached('jirka.onnx').then(r=>r.arrayBuffer())
  ]);
  config=cfg;phonemizeData=phonemes;
  session = await ort.InferenceSession.create(model,{executionProviders:['wasm']});
}
async function toPhonemes(text) {
  const ids = [];
  const m = await createPiperPhonemize({
    noInitialRun:true,
    print:line=>{try {const row=JSON.parse(line); if(Array.isArray(row.phoneme_ids)) ids.push(...row.phoneme_ids);} catch {}},
    printErr:()=>{},
    locateFile:name=>asset(name),
    getPreloadedPackage:()=>phonemizeData.slice(0)
  });
  m.callMain(['-l',config.espeak.voice,'--input',JSON.stringify([{text}]),'--espeak_data','/espeak-ng-data']);
  if (!ids.length) throw Error('Text se nepodařilo převést na výslovnost.');
  return ids;
}
async function synth(text) {
  const ids=await toPhonemes(text);
  const tensor = (values,dims)=>new ort.Tensor('int64',BigInt64Array.from(values,BigInt),dims);
  const feeds={input:tensor(ids,[1,ids.length]),input_lengths:tensor([ids.length],[1]),
    scales:new ort.Tensor('float32',Float32Array.from([config.inference.noise_scale,config.inference.length_scale,config.inference.noise_w]),[3])};
  const outputs=await session.run(feeds);
  const pcm=Float32Array.from(outputs.output.data);
  for(const item of Object.values(outputs)) item.dispose?.();
  for(const item of Object.values(feeds)) item.dispose?.();
  if(!pcm.length) throw Error('Hlas nevytvořil zvuk.');
  return pcm;
}
self.onmessage = ({data}) => {
  const {id,text,type}=data||{};
  const preparing=type==='prepare';
  if(!Number.isSafeInteger(id)||(!preparing&&(typeof text!=='string'||text.length>220))) return;
  queue = queue.then(async()=>{
    try {
      if(!initialized){
        self.postMessage({id,type:'status',status:'Načítám český hlas (při prvním použití)…'});
        initialized=init();
      }
      await initialized;
      if(preparing){
        // Compile/verify real inference before offering playback; never emit sound.
        await synth('Ahoj.');
        self.postMessage({id,type:'ready'});return;
      }
      const pcm=await synth(text);
      self.postMessage({id,type:'audio',pcm,sampleRate:config.audio.sample_rate},[pcm.buffer]);
    } catch {
      self.postMessage({id,type:'error',error:'Český hlas se nepodařilo načíst nebo vytvořit. Zkus čtení znovu.'});
    }
  });
};
