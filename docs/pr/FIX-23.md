## Task
FIX-23 — Voglie: riga aperta compatta a 390×844 con un ricettario ricco (origine: T23 · Voglie, scoperto da FIX-21; PIANO.md §1, §4.4, §5.1)

## Cosa
- **Meno chip** (`frontend/src/features/wishes/format.ts`): `MAX_TAG_CHIPS` da 12 a **6**, una sola costante per telefono e computer. La logica di `tagChips` / `visibleTags` non cambia: i più usati, poi i selezionati che non sono tra questi, il resto dietro "Altri (N)".
- **Una riga di tag che scorre di lato su telefono** (`WishesRow.tsx`, `TagChips`): stesso schema dei filtri del ricettario (`RecipeListPage`: `-mx-4 overflow-x-auto px-4`, a capo da `md`). Con "Altri" aperto i tag vanno a capo come prima (FIX-21). L'altezza dei tag chiusi è quindi **una riga**, qualunque sia la lunghezza dei tag o il numero di selezionati.
- **"Altri (N)" / "Meno" accanto al titolo "Tag"** (non più in fondo alla lista): si vede senza scorrere la riga di lato e, con la lista intera aperta, si richiude senza scendere fino in fondo. Stessi testi (`wishes:tags.more`, `wishes:tags.less`), stessi `aria-expanded` / `aria-controls`. Il gruppo dei tag è un `role="group"` con `aria-labelledby` sul titolo (un `<legend>` avrebbe messo il testo del pulsante nel nome del gruppo).
- **Campo prima dei chip** in "Parole" e "Ingredienti da usare": le voglie scelte e gli ingredienti della dispensa stanno sotto il campo, così non lo spingono in basso quando aumentano.
- Nessun cambiamento di API, backend, schema o traduzioni. Nessuna libreria nuova.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- Misura con il main di partenza (`05cde30`), 390×844, 20 tag realistici (alcuni di due parole), 2 parole e 4 ingredienti scelti: il campo degli ingredienti finiva sotto la barra in basso e **toccarlo faceva scorrere la pagina di circa 500 px** (Proponimi e "Ripeti una settimana" fuori dallo schermo). Con solo 12 tag corti e nessuna voglia scelta ci stava per 44 px: bastava una riga di chip in più.
- Solo meno chip a capo non bastava: con 6 tag lunghi + un selezionato + "Altri" si arriva a 4–5 righe, e un risultato della ricerca degli ingredienti finiva di nuovo sotto la barra (provato: `wishes.spec.ts` falliva con il suo tag dietro "Altri"). La riga che scorre di lato rende l'altezza fissa; 6 chip la tengono corta da scorrere (circa due schermate).
- Niente foglio per i tag: aggiungerebbe una schermata e un tocco per ogni tag; "Altri" sul posto (FIX-21) resta.
- Decisione registrata in `docs/DECISIONI.md` (2026-12-15, FIX-23). Non è una decisione di prodotto nuova (cosa si vede resta lo stesso, cambia la disposizione), quindi nessuna riga in §0.

## Come testare (comandi ed esito)
- `git merge main` → merge di `980577b` (FIX-20), nessun conflitto.
- `make lint` → exit 0 (ruff, ruff format, mypy, mypy --strict `app/domain`, eslint, tsc).
- `make test` → exit 0: pytest **1622 passed**, Vitest **285 passed** (45 file).
- `MESTOLO_E2E_PORT=18500 MESTOLO_E2E_FIXTURE_PORT=18501 MESTOLO_E2E_BRING_PORT=18502 MESTOLO_E2E_DEMO_PORT=18503 make e2e` → exit 0: **63 passed, 2 skipped** (i due "computer: … trascinat…" sul progetto mobile, come sempre; i due ✘ di `network-isolation.spec.ts` sono i test che devono fallire, `test.fail`). Un primo giro completo era fallito su `wishes.spec.ts`: `chooseTag` contava i chip prima che la query dei tag rispondesse e cercava "Altri" che non c'era; ora aspetta il chip o "Altri" (`chip.or(more)`) prima di decidere. Rilanciate le tre spec delle voglie (anche nel caso con il tag dietro "Altri") e poi di nuovo `make lint` e `make e2e` completi: verdi.
- **E2E nuovo** `frontend/e2e/wishes-compact.spec.ts` (`@flow`, mobile 390×844, backend vero): tre contorni (mai proposti da Proponimi) con gli stessi 20 tag (`MAX_TAGS`), i tag larghi di due parole primi in ordine alfabetico; la settimana `2028-11-13` ha già il tag `verdure` (oltre i primi chip), 2 parole e 4 ingredienti. Entra dal link "Piano", apre la riga: "Altri (N)" chiuso, `verdure` selezionato, il penultimo tag nascosto; **tocca il campo degli ingredienti** → `window.scrollY` = 0 e, per posizione (bounding box tra il fondo dell'intestazione dell'app e l'inizio della barra in basso), il campo, **Proponimi** e **"Ripeti una settimana"** sono visibili; cerca "zucch" → il risultato "Zucchina" è anch'esso nella fascia visibile, un tocco lo aggiunge, ancora `scrollY` = 0 e le due azioni nella fascia; `expectNoReload`. Le ricette si cancellano in `afterEach` (dati in `data-registry.ts`).
- **`wishes.spec.ts` robusto**: `chooseTag` tocca il tag direttamente se è tra i primi chip, altrimenti "Altri" → tag → "Meno". Provato anche nel caso difficile: lanciata `wishes-compact.spec.ts` **senza** la pulizia finale e poi `wishes.spec.ts` (il suo tag `e2e-t23-mare` finisce dietro "Altri"): passa, con "Ripeti una settimana" nel viewport dopo parola e ingrediente.
- `wishes-tags.spec.ts` (FIX-21): stesso percorso, "Altri"/"Meno" cercati nella riga invece che nella lista; commenti aggiornati (6 chip). Il matcher di "Altri (N)" è ora condiviso in `frontend/e2e/support/wishes.ts` (prima era copiato nelle spec).
- Vitest: la logica di `format.ts` non cambia (solo il valore della costante; i test di `tagChips` passano il limite come argomento), quindi nessun test unitario nuovo.
- **Controprova**: rimessi `WishesRow.tsx` e `format.ts` di `main` con la spec nuova, `npx playwright test wishes-compact.spec.ts --project=mobile` **fallisce**: `the page scrolled` — `Expected: 0, Received: 495` (riga 130, subito dopo il tocco sul campo). Con la correzione passa.

## Cosa NON ho verificato
- **La tastiera virtuale**: Playwright non la simula. Il test garantisce che il campo è sopra la barra in basso senza scorrere; su un telefono vero, aperta la tastiera, il browser può comunque spostare la pagina per mostrare il campo sopra la tastiera (è fuori dal controllo della pagina).
- Con **molte parole scelte** (fino a 10) i loro chip stanno sopra il gruppo degli ingredienti e possono di nuovo spingere giù il campo degli ingredienti: un caso raro (le voglie sono "facoltative", tipicamente 1–2 parole); non l'ho reso a prova di tutto.
- Con "Altri" aperto la lista intera può superare lo schermo: è voluto (l'utente ha chiesto tutti i tag), e "Meno" in alto la richiude.
- Desktop 1440×900: la spec nuova è `@flow` (solo mobile); su computer la disposizione è quella di prima (chip a capo nella colonna "Tag"), con 6 chip invece di 12. Lo screenshot desktop di `wishes.spec.ts` (`desktop/plan-wishes.png`) mostra la riga aperta.
- I dati di esempio (`make seed-demo`) non li ho riaperti a mano: la spec usa un ricettario più ricco (20 tag, alcuni di due parole) dei 12 tag della demo.

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Ricreati da `make e2e` (non versionati):
- `frontend/screenshots/mobile/plan-wishes-rich.png`: ricettario ricco, riga aperta, campo degli ingredienti attivo; Proponimi e "Ripeti" in alto, tag su una riga con "Altri (N)" accanto al titolo.
- `frontend/screenshots/mobile/plan-wishes.png`, `plan-wishes-tags-closed.png`, `plan-wishes-tags-open.png`: i casi di T23 e FIX-21 con la nuova disposizione.
- `frontend/screenshots/desktop/plan-wishes.png`: computer, riga aperta.

## Rischi / debiti tecnici
- Su telefono i tag oltre il terzo-quarto si raggiungono scorrendo la riga di lato: il chip tagliato a destra lo segnala, come nei filtri del ricettario. Chi non scorre ha comunque "Altri (N)".
- `MAX_TAG_CHIPS` vale anche su computer (6 invece di 12): un tocco su "Altri" in più per chi pianifica dal computer con molti tag. Se servisse, è l'unica costante da cambiare.
