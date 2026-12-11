## Task
FIX-10 — La casella di ricerca del ricettario segue l'URL (origine: T11 · UI ricettario, PIANO.md §8; verifica dell'ondata 5)

## Cosa
- `frontend/src/features/recipes/RecipeListPage.tsx`: casella di ricerca e URL sempre coerenti.
  - Una navigazione **da fuori la pagina** (link "Ricette" della barra, anche verso lo stesso `/recipes`; indietro/avanti del browser) riallinea la casella al `q` dell'URL e scarta ciò che si stava scrivendo.
  - Le navigazioni **della pagina** (debounce della casella, chip dei filtri, "Togli i filtri") portano uno `state` che le riconosce: la casella resta com'è, perché può essere già più avanti dell'URL.
  - Il debounce scrive nell'URL solo quando il valore ritardato ha raggiunto la casella (`q === text`) e differisce dall'URL: un valore vecchio non sovrascrive mai una navigazione, e riscrivere la stessa parola dopo il ritorno a `/recipes` rifà la ricerca (prima il confronto era con l'ultimo valore spinto, non con l'URL).
- Test Vitest `src/features/recipes/RecipeListPage.test.tsx` (4 test, backend finto): link "Ricette" → casella vuota e lista completa → stessa parola filtra di nuovo; indietro/avanti (e nessuna riscrittura del vecchio valore dopo 400 ms); ricerca ancora in pausa scartata dal link "Ricette"; testo scritto dopo una pausa non perso mentre l'URL si aggiorna. Prima della correzione 3 su 4 fallivano.
- E2E `e2e/recipes.spec.ts`: nuovo `@flow la casella di ricerca segue l'URL: link "Ricette", indietro e avanti`, contro il backend vero, con navigazione lato client (`navigateByLink`, `expectNoReload`): ricerca "zucchine" → "Ricette" nella barra → casella vuota e tutte e due le ricette → "zucchine" di nuovo → risultati filtrati → "Ricette" → indietro (casella "zucchine", lista filtrata) → avanti (casella vuota, lista completa). Usa solo i nomi già registrati per `recipes.spec.ts` in `data-registry.ts`. Fallisce sul codice di prima (`Expected: "" Received: "zucchine"`).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- Distinguere "navigazione nostra" da "navigazione da fuori" con `location.key` + `useNavigationType()` + uno `state` marcatore: confrontare solo il valore di `q` non basta (toccando "Ricette" mentre l'URL è già `/recipes` e la ricerca è ancora nel debounce l'URL non cambia). `POP` (indietro/avanti) vale sempre come esterna, perché ripristina anche lo `state` delle voci create dalla pagina.
- Riallineamento durante il render ("adjusting state when a prop changes" di React), non in un effetto: nessun render intermedio con la casella vecchia e nessun `setState` in effetto (regole di `eslint-plugin-react-hooks` 7).
- Il confronto con l'URL usa `trim()`: `filtersToParams` non scrive un `q` fatto solo di spazi, e senza `trim` ogni spazio rifarebbe una navigazione inutile.
- Nessun testo nuovo, nessuna libreria nuova, nessun contratto API toccato.

## Come testare (comandi ed esito)
- `npx vitest run src/features/recipes/RecipeListPage.test.tsx` → prima della correzione 3 falliti / 1 passato; dopo 4 passati.
- `MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 npx playwright test e2e/recipes.spec.ts -g segue` con il `RecipeListPage.tsx` di `main` → fallito (`Expected: "" Received: "zucchine"`); con la correzione → passato.
- `make lint` → exit 0.
- `make test` → pytest 964 passati, 1 xfail (FIX-11, non mio); Vitest 169 passati (26 file).
- `MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 make e2e` → 27 passati (i due ✘ di `network-isolation.spec.ts` sono il test che deve fallire, contato come passato).
- `git merge main` → già aggiornato (base `4825a46`).

## Cosa NON ho verificato
- Il test E2E dei ricettari gira solo nel progetto `mobile` (come gli altri di `recipes.spec.ts`), non su `desktop`.
- Che il debounce non riscriva il vecchio valore dopo indietro/avanti è verificato nel Vitest (attesa di 400 ms), non nell'E2E (servirebbe un'attesa fissa).
- Il tasto indietro hardware di Android su un telefono vero (provato con `page.goBack()`/`goForward()` di Chromium).

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Nessun cambiamento visivo: la schermata è la stessa di T11.

## Rischi / debiti tecnici
- Una navigazione futura **della pagina** stessa che non passi lo `state` `OWN_NAVIGATION` verrebbe trattata come esterna e riallineerebbe la casella (perdendo al più l'ultima battuta nei 250 ms del debounce). Il commento nel codice lo dice.
