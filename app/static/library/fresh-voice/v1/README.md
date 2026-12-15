# Fresh Voice 1.0.0

Kanonická bezserverová komponenta pro ruční předčítání již dostupného textu. První adopce: Fresh Chat, sdílený frontend včetně aplikací a Fresh Advisoru. Žádné diktování, automatické čtení, Fresh News ani načítání celých článků v této verzi.

## Kontrakt
Použij připnutou verzi `voice.mjs` (typy `voice.d.mts`). Jedna instance na okno / sdílený chat:

```js
import {createFreshVoice} from "./voice.mjs";
const voice = createFreshVoice(window.speechSynthesis, window.SpeechSynthesisUtterance, "cs-CZ");
button.onclick = () => voice.toggle("stable-id", content.innerText, "cs-CZ");
const unsubscribe = voice.subscribe(() => render(voice.getSnapshot()));
// on unmount: voice.stop("stable-id"); unsubscribe();
```

Host předá pouze zobrazený text (bez ovládacích prvků a metadat), stabilní ID a volitelný BCP 47 jazyk. Tlačítko reproduktoru přepíná start/stop, `aria-label`, `title`, `aria-pressed`; při chybě viditelné oznámení. Funkce bez podpory prohlížeče je neaktivní. Jedna aktivní zpráva na instanci; další kliknutí zastaví předchozí, při zániku pohledu zastavit vlastní ID. Při navigaci z okna zastavit. Dlouhé texty po krátkých úsecích; zastaralé události neobnovují zrušené čtení. Žádný mikrofon ani automatické přehrávání. Pouze místní hlasy deklarované browserem (`localService === true`) stejného jazyka; bez vhodného hlasu výslovná informace, ne cloudový fallback. Browser/OS rozhoduje o dostupnosti a kvalitě, fyzické audio je nutno přejmout na reálném zařízení. Fresh Voice samo neposílá text do sítě, neukládá audio, nevolá Engine ani neodečítá kredity. U citlivého textu počítej s okolím při hlasitém přehrávání.

## Distribuce a přejímka
Karel Fresh Library je zdroj; host používá připnuté neměněné soubory s ověřením integrity, ne dynamické načítání z Karla. Bez serverové migrace. Testy: `node --test tests/fresh-voice.test.mjs` (mock browser API). Skutečná přejímka v Chrome/Edge desktop, Android a iOS/PWA, uvnitř Advisor iframe; bez místního hlasu se zobrazí informace. Ověřit start/stop obou rolí, přepnutí zprávy, dlouhý text, změnu vlákna, chyba a nulový Engine provoz. Budoucí článek předat pouze pokud host oprávněně má jeho text.
