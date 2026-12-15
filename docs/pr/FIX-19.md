## Task
FIX-19 — La notifica dopo una spunta copre la riga "Nel carrello" (origine: T41 · Lista della spesa, T04 · Design system; collaudo finale, giro 1; PIANO.md §1, §4.6, §5)

## Cosa
- **`Toast` (`frontend/src/components/ui/Toast.tsx`)**: il viewport delle notifiche (`<ol>` di Radix, largo fino a `max-w-md` con `p-4` e spazi tra i toast) è `pointer-events-none`; solo i toast sono `pointer-events-auto`. Lo spazio vuoto dell'area delle notifiche non ruba più tocchi alla pagina su nessuna schermata. Posizione, durata, swipe, "Annulla" e accessibilità invariati.
- **Spesa (`features/shopping/ShoppingPage.tsx`)**: niente toast dopo la spunta ("Nel carrello: X" con "Annulla"). Era un doppione della riga "Nel carrello", che ha già il suo "Annulla" fino a fine giornata (§4.6), e la copriva per 8 s.
- **Spesa (`features/shopping/PurchaseSheet.tsx`)**: niente toast dopo il cambio di quantità dal carrello ("X: quantità aggiornata"): la quantità nuova si vede subito nella riga, e il toast copriva la stessa riga e il suo "Annulla". Gli errori mostrano ancora il toast (`tone: 'danger'`).
- Tolte le chiavi non più usate `shopping:tick.done` e `shopping:purchase.done` (it, en).
- `docs/design.md` (riga di `useToast`): solo il toast prende i tocchi; niente toast di conferma quando il risultato si vede già dove si è toccato.
- `docs/DECISIONI.md`: una riga (FIX-19).
- Nessun cambio di API, schema o backend.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **La notifica era un doppione.** §4.6: "un tocco → la voce va 'Nel carrello' (barrata in fondo, con annulla fino a fine giornata)". La riga del carrello è la conferma e ha già "Annulla"; il toast con un secondo "Annulla" restava 8 s (durata dei toast con un'azione) proprio sopra quella riga: a 390×844, con una lista più lunga dello schermo, in fondo alla pagina la riga "Nel carrello" finisce subito sopra la barra di navigazione, cioè dove compaiono le notifiche. Spuntando più voci di fila i toast si impilavano, uno per voce, coprendo sempre più lista. Toglierlo costa zero tocchi e non toglie nessuna funzione.
- **Stesso ragionamento per "quantità aggiornata"**: il foglio si chiude e la riga mostra già la quantità nuova.
- **Viewport che lascia passare i tocchi**: Radix rende il contenitore cliccabile appena c'è un toast; i suoi margini (16 px attorno, 8 px tra due toast) intercettavano i tocchi anche dove non c'era nulla da vedere. Correzione generale nel componente, utile a tutte le schermate.
- **Posizione invariata** (sopra la barra su telefono, in basso a destra su computer): in alto coprirebbe "Ho fatto la spesa", "Reparti" e "Aggiungi" della spesa e le intestazioni delle altre pagine; gli altri toast (errori, conferme di azioni il cui effetto non si vede sul posto, "Annulla" dopo un'eliminazione) restano dove l'utente li conosce.
- **Altre schermate**: nessuna peggiora. Il cambio del componente toglie solo una zona morta. Gli altri toast di successo (dispensa, piano, home, card) confermano azioni che spostano o nascondono ciò che si è toccato; non li ho toccati (fuori scope).
- **Test esistente adattato**: `e2e/shopping.spec.ts` ("spunta con quantità precompilata…") controllava il toast "Nel carrello: Orzo" che ora, per scelta, non c'è più; il controllo che segue (la riga "Nel carrello" con 500 g) resta e il nuovo test controlla che dopo la spunta **non** compaia nessun toast.

## Come testare (comandi ed esito)
- E2E nuovo, `frontend/e2e/shopping-cart.spec.ts` (mobile 390×844, `@flow`, backend vero, settimana `2028-08-07` e nomi registrati in `e2e/support/data-registry.ts`, navigazione lato client dalla barra): una cena con 2 carciofi, 2 cetrioli e 12 righe non riconosciute (lista più lunga dello schermo, verificato nel test); spunta "Carciofo" → appena arriva la riga nel carrello, pagina in fondo, tocco su "Annulla: Carciofo" → la voce torna tra quelle da comprare; spunta "Cetriolo" → tocco subito sulla quantità → il foglio si apre con 2; 3 e Salva → la riga mostra 3 → tocco subito su "Annulla: Cetriolo" → la voce torna da comprare. Ogni tocco ha un timeout di 2 s (meno dei 5–8 s di una notifica): un controllo coperto fa fallire il test invece di passare in ritardo. Nessuna attesa artificiale; dopo la spunta e dopo il salvataggio nessun toast.
- `e2e/shell.spec.ts` (pagina `/design`, mobile e desktop): con un toast aperto, il punto 8 px sopra il toast (margine del viewport) non appartiene più alla regione "Notifiche (F8)".
- Vitest `src/components/ui/Toast.test.tsx`: il toast ha `pointer-events-auto`, il viewport `pointer-events-none`.
- **Controprova**:
  - con tutto il codice di `main` (solo il test nuovo): `npx playwright test shopping-cart --project=mobile` → **fallisce** sul tocco "Annulla: Carciofo": `<path d="M18 6 6 18"> from <div role="region" aria-label="Notifiche (F8)">… subtree intercepts pointer events` (lo stesso errore del collaudo);
  - con il solo `Toast.tsx` corretto e la spunta che mostra ancora il toast: **fallisce** (un toast sopra la riga del carrello);
  - con il solo `Toast.tsx` di `main`: `shell.spec.ts` "la pagina /design…" **fallisce** (`Expected: not "Notifiche (F8)"`) e il Vitest nuovo **fallisce**.
- `git merge main` → già aggiornato (`main` = `eb9d7cd`).
- `make lint` / `make test` / `make e2e`: esiti in fondo (sezione "Esiti").

## Cosa NON ho verificato
- Su un telefono vero (solo Chromium di Playwright con il profilo Pixel 7 a 390×844).
- Lo swipe per chiudere un toast dopo il cambio dei `pointer-events` (il toast stesso resta `pointer-events-auto`, quindi lo swipe di Radix sul toast non cambia; non c'è un test di swipe).
- Gli altri toast di successo dell'app (dispensa, piano, home, card): non ho valutato se anche loro coprano controlli che servono subito dopo.

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
- Mobile: `frontend/screenshots/mobile/shopping-cart-after-tick.png` (generato da `make e2e`, non committato): subito dopo la spunta di "Cetriolo", pagina in fondo, la riga "Nel carrello" con "2 ✎" e "Annulla" sopra la barra, senza notifiche.
- Desktop: nessun cambio visibile (stessa posizione dei toast; `frontend/screenshots/desktop/design*.png` di `shell.spec.ts`).

## Rischi / debiti tecnici
- Chi spunta una voce non riceve più un messaggio: la conferma è la voce che sparisce dal reparto e compare in "Nel carrello" in fondo (fuori schermo se la lista è lunga). È ciò che descrive §4.6; se il proprietario volesse un segnale in più, va scelto qualcosa che non copra la riga (per esempio un contatore sul titolo "Nel carrello").

## Esiti
- `git merge main` → già aggiornato (`main` = `eb9d7cd`).
- `make lint` → verde (ruff, mypy, mypy --strict su `app/domain`, eslint, tsc).
- `make test` → pytest **1601 passed**, Vitest **280 passed** (279 + 1 nuovo).
- `MESTOLO_E2E_PORT=18300 MESTOLO_E2E_FIXTURE_PORT=18301 make e2e` → **60 passed, 2 skipped** (59 + 1 nuovo; i due saltati sono i soliti "trascinamento solo computer" sul progetto mobile).
