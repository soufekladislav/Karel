# Fresh Voice 2.0.2 – pilot

Jeden balený český hlas Jirka (Piper); žádný Engine, žádné kredity, žádné nastavení, žádný mikrofon. Text již dostupný hostu se zpracuje pouze v prohlížeči. Nepoužívá SpeechSynthesis ani hlasy OS. Uživatel klikne na čtení/stop; další zpráva zastaví předchozí. Pro článek předej funkci vracející Promise s textem: kliknutí odemkne Web Audio ihned a následně začne čtení bez druhého kliknutí. Host nesmí kvůli tomu znovu načíst chatový dokument. Získání a ověření článku zůstává na hostu; překlad není součástí.

```js
import {createFreshVoice} from './voice.mjs';
const voice=createFreshVoice({workerUrl:'/static/fresh-chat-ui/voice/2.0.0/worker.js?v=2.0.2', AudioContext:window.AudioContext||window.webkitAudioContext, Worker:window.Worker});
void voice.prepare(); // až v otevřeném, viditelném chatu; nezapíná zvuk
button.onclick=()=>voice.toggle('stable-id',displayedText);
// nebo voice.toggle('article-id',()=>hostLoadPublicArticleText());
const unsubscribe=voice.subscribe(()=>render(voice.getSnapshot()));
// host: stop(id) on unmount, stop() on navigation/close; unsubscribe
```

`activeId`, `errorId`, `error`, `status`, `readiness`; `prepare()` je deduplikované a vrací Promise<boolean>. Spustí tichou zkušební syntézu bez AudioContext, připravený worker zůstane v dokumentu. Ve veřejném Advisoru zobrazit ovládání až při `readiness === "ready"` (nebo pro právě běžící/selhanou akci). Host spouští přípravu jen po otevření viditelného chatu, nikoliv při návštěvě všech stránek. Při šetření dat může host přednačtení vynechat. Jedna instance na dokument. Worker generuje krátké PCM části, Web Audio se odemyká přímo v kliknutí. Bez SharedArrayBuffer, bez cross-origin isolation, bez cloud fallback. Při první přípravě ~95 MB přenos (model 63 MB, phonemizer a WASM), další čtení z cache (prohlížeč může storage vymazat nebo oddělit iframe podle webu). Pouze statická veřejná aktiva jsou cachována, nikdy zprávy ani audio. Zdroj modelu je připnutý v assets.json, soubory se ověřují při buildu. Žádné binární modely v Karlovi/jeho ZIPu; konzument Fresh Chat je jednou sestaví do statického adresáře s verzí. Nepřidávat do pluginu WordPress ani app hostů. Pro host npm: `onnxruntime-web@1.18.0`, `@diffusionstudio/piper-wasm@1.0.0`; lockfile a `node build-assets.mjs NODE_MODULES OUTPUT CACHE_DIR`. Během požadavků na serveru se nic negeneruje. V1 zůstává pro rollback. Viz třetí strany a podmínky pilotu v THIRD-PARTY.md.

Akceptace: skutečný PCM (nikoli mock) v Chromium, poté Android Chrome, iOS Safari, nainstalovaná PWA a Advisor iframe s chybějícím OS hlasem; první a druhé čtení, stop, přepnutí, dlouhý článek, chybějící model, nulové Engine požadavky. Reálný hardware potvrdí vlastník.
