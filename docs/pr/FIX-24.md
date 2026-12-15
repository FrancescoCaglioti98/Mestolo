## Task
FIX-24 — Voglie su telefono: tag di "Altri" aperti che spingono il campo degli ingredienti e le azioni fuori dallo schermo; nome accessibile del "+" col campo vuoto (origine: T23/FIX-23, collaudo finale giro 2; PIANO.md §1, §4.4, §5.1)

## Cosa
- **Tag aperti in un'area che scorre** (`frontend/src/features/wishes/WishesRow.tsx`, `TagChips`): con "Altri" aperto la lista intera va a capo come prima, ma su telefono in un'area alta circa due righe e mezza (`max-h-[7.75rem]`, 124 px) con scorrimento interno (`overflow-y-auto overscroll-contain`). La mezza riga tagliata in basso dice che c'è altro. Da `md` in su resta a capo senza limite (`md:max-h-none md:overflow-visible`). Da chiusa nulla cambia (una riga che scorre di lato, FIX-23).
- **Nome accessibile del "+" degli ingredienti**: col campo vuoto (pulsante disattivato) è «Aggiungi l'ingrediente» / "Add the ingredient" (chiave nuova `wishes:ingredients.addButton`, it/en); con un testo resta «Aggiungi «testo»».
- Nessun cambiamento di API, backend o schema. Nessuna libreria nuova. Decisione in `docs/DECISIONI.md` (2026-12-15, FIX-24).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- Delle tre strade suggerite ho scelto l'altezza massima con scorrimento interno. La riga che scorre di lato anche da aperta è stata scartata: toccare "Altri (10)" non avrebbe cambiato niente di visibile (i tag nuovi finiscono tutti a destra, fuori dallo schermo), e 20 o più tag in fila si scorrono male. A capo in un'area limitata si leggono in ordine e restano a un tocco.
- Altezza: con il ricettario della spec (20 tag + quelli delle altre spec, 2 parole, 5 ingredienti) il campo degli ingredienti resta circa 90 px sopra la barra in basso (screenshot). L'altezza dell'area è fissa, quindi il margine non dipende dal numero di tag.
- `overscroll-contain`: arrivati in fondo alla lista dei tag, lo scorrimento non passa alla pagina.
- Non è una decisione di prodotto nuova (si vede la stessa cosa, cambia la disposizione): nessuna riga in §0.

## Come testare (comandi ed esito)
- `git merge main` → "Already up to date" (base `869f3e5`).
- `make lint` → exit 0.
- `make test` → exit 0: pytest **1685 passed**, Vitest **286 passed** (45 file).
- `MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 make e2e` → exit 0: **65 passed, 2 skipped** (i due "computer: … trascinat…" sul progetto mobile, come sempre; i due ✘ di `network-isolation.spec.ts` sono i test che devono fallire, `test.fail`). Il numero non cresce: il caso nuovo estende il test esistente di `wishes-compact.spec.ts` (stessa settimana, stesse ricette).
- **E2E esteso** `frontend/e2e/wishes-compact.spec.ts` (`@flow`, mobile 390×844, backend vero, stessa settimana `2028-11-13` e stesse ricette di FIX-23, nessun dato nuovo nel registro). Dopo i controlli di FIX-23: (1) col campo vuoto il pulsante «Aggiungi l'ingrediente» (nome esatto) è disattivato; (2) apre "Altri", controlla "Meno" con `aria-expanded=true` e almeno 20 tag nella lista, poi tocca di nuovo il campo degli ingredienti: `window.scrollY` = 0 e, per bounding box tra il fondo dell'intestazione dell'app e l'inizio della barra in basso, ci stanno il campo, **Proponimi** e **"Ripeti una settimana"**; (3) tocca un tag in fondo alla lista aperta (il penultimo del ricettario): diventa selezionato, `scrollY` resta 0, il tag e il campo sono nella fascia visibile; `expectNoReload`.
- **Controprova** (stessa spec, `npx playwright test wishes-compact.spec.ts --project=mobile`):
  - senza la correzione del nome (chiave già aggiunta, `aria-label` com'era su `main`): fallisce `toBeDisabled` alla riga 150, perché il pulsante «Aggiungi l'ingrediente» non c'è (il nome è «Aggiungi «»»);
  - con il nome corretto ma la lista aperta a capo com'era su `main`: fallisce `the page scrolled` — `Expected: 0, Received: 523` (riga 161, subito dopo il tocco sul campo con "Altri" aperto);
  - con la correzione completa: passa.

## Cosa NON ho verificato
- **La tastiera virtuale**: Playwright non la simula (come FIX-23). Su un telefono vero il browser può spostare la pagina per mostrare il campo sopra la tastiera.
- Lo scorrimento a dito dentro l'area dei tag su un telefono vero (il test raggiunge il tag in fondo con il clic di Playwright, che fa scorrere l'area).
- Desktop: la regola `md:` lascia la lista a capo senza limite come prima; la spec è `@flow` (solo mobile), lo screenshot desktop di `wishes.spec.ts` resta quello della riga aperta senza "Altri".
- Il caso di molte parole scelte (5–10) sopra gli ingredienti, già annotato da FIX-23, non è toccato.

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Ricreati da `make e2e` (non versionati):
- `frontend/screenshots/mobile/plan-wishes-rich-all-tags.png`: "Altri" aperto, area dei tag di due righe e mezza, campo degli ingredienti attivo sopra la barra, Proponimi e "Ripeti" in alto.
- `frontend/screenshots/mobile/plan-wishes-rich.png`, `plan-wishes-tags-open.png`: i casi di FIX-23 e FIX-21.

## Rischi / debiti tecnici
- Un'area che scorre dentro la riga delle voglie: chi non si accorge della mezza riga tagliata vede solo i primi 5–6 tag della lista intera. Ma l'area è comunque più alta della riga chiusa, e la mezza riga è lo stesso segnale del chip tagliato a destra della riga chiusa.
- L'altezza (`max-h-[7.75rem]`) dipende dall'altezza dei chip (`min-h-touch` 44 px + `gap-2`): se cambiano i chip, va ricalcolata (è in un solo punto, con il commento).
