## Task
FIX-21 — Voglie: tutti i tag del ricettario raggiungibili (origine: T23 · Voglie, collaudo finale; PIANO.md §1, §4.4, §5)

## Cosa
- **Logica pura** (`frontend/src/features/wishes/format.ts`): `tagChips(inUse, selected, limit, expanded)` → `{ tags, others }`.
  - Chiuso: come prima (`visibleTags`): i `MAX_TAG_CHIPS` (12) tag più usati, poi i selezionati che non sono tra questi.
  - Aperto: **tutti** i tag del ricettario nell'ordine del server (più usati prima, a parità alfabetico), poi i selezionati che nessuna ricetta usa più. L'ordine non dipende dalla selezione: un chip non si sposta sotto il dito quando lo si tocca.
  - `others` = quanti tag si raggiungono solo con "Altri" (uguale aperto o chiuso); con 0 il chip "Altri" non c'è.
- **UI** (`WishesRow.tsx`, `TagChips`): in fondo alla lista dei tag, un pulsante a forma di chip **"Altri (N)"** (`aria-expanded`, `aria-controls` sulla lista) che mostra gli altri tag sul posto; aperto diventa **"Meno"** e li richiude. Lo stato parte sempre chiuso (si azzera quando si chiude la riga delle voglie). Nessun foglio, nessuna libreria nuova, nessun salvataggio in più: il tocco su un tag salva subito come prima.
- **Traduzioni**: `wishes:tags.more` ("Altri ({{count}})" / "More ({{count}})") e `wishes:tags.less` ("Meno" / "Fewer").
- Nessun cambiamento di API, backend o schema.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Espansione sul posto, non un foglio**: un tocco in meno (il tag si sceglie subito dopo "Altri"), stessa interazione dei chip già visibili, nessuna schermata nuova (PIANO.md §1). La schermata di default (riga delle voglie chiusa) non cambia; anche la riga aperta resta com'era con un ricettario fino a 12 tag (il chip "Altri" compare solo se servono).
- **Ordine stabile nella lista aperta**: se l'ordine seguisse la selezione (selezionati subito dopo i 12), toccare un tag oltre il dodicesimo lo sposterebbe. Così, richiudendo con "Meno", il tag scelto resta visibile (in coda ai 12, come già faceva T23).
- **Nome accessibile** = testo visibile ("Altri (2)", "Meno"), con `aria-expanded`; l'area tattile è 44 px (`min-h-touch`) come gli altri chip.
- `MAX_TAG_CHIPS` resta 12 (scelta di T23, non toccata).

## Come testare (comandi ed esito)
- `git merge main` → "Already up to date" (`main` = `eb9d7cd`).
- `make lint` → exit 0 (ruff, mypy, mypy --strict `app/domain`, eslint, tsc).
- `make test` → exit 0: pytest **1601 passed**, Vitest **282 passed** (45 file).
- `MESTOLO_E2E_PORT=18500 MESTOLO_E2E_FIXTURE_PORT=18501 MESTOLO_E2E_BRING_PORT=18502 MESTOLO_E2E_DEMO_PORT=18503 make e2e` → exit 0: **60 passed, 2 skipped** (i due "computer: … trascinat…" sul progetto mobile, come sempre; i due ✘ di `network-isolation.spec.ts` sono i test che devono fallire, `test.fail`).
- Test nuovi:
  - Vitest `src/features/wishes/format.test.ts`, blocco `tag chips and "Altri" (FIX-21)` (3 test): chiuso (più usati + selezionati, conteggio senza doppioni), aperto (tutti, ordine indipendente dalla selezione, tag selezionato non più usato in coda), nessun "Altri" quando tutto è già visibile.
  - E2E `frontend/e2e/wishes-tags.spec.ts` (`@flow`, solo mobile 390×844, backend vero): crea un contorno con 14 tag usati una volta (13 `zz-fix21-NN` + `zz-fix21-voglia`, quindi `zz-fix21-voglia` è oltre il dodicesimo chip qualunque cosa abbiano lasciato le altre spec), entra dal link "Piano", apre la riga: `zz-fix21-voglia` e `zz-fix21-13` non ci sono, "Altri (N)" sì (`aria-expanded=false`), Proponimi e "Ripeti una settimana" nel viewport; "Altri" → tutti i 14 tag visibili, un tocco su `zz-fix21-voglia` (`aria-pressed=true`) → `GET /api/wishes` ha `tags = ["zz-fix21-voglia"]`; "Meno" → il tag scelto resta visibile e selezionato, `zz-fix21-13` sparisce, Proponimi nel viewport; Ricette → Piano con i link dell'app: la riga chiusa riassume `zz-fix21-voglia`, nessun ricaricamento (`expectNoReload`). Dati registrati in `data-registry.ts` (settimana `2028-09-04`, ricetta e 14 tag). La ricetta si cancella dopo il test (`afterEach`).
- **Controprova**: ripristinato `WishesRow.tsx` di `main` (con `format.ts` nuovo), `npx playwright test wishes-tags.spec.ts --project=mobile` **fallisce**: `getByRole('button', { name: /^Altri \(\d+\)$/ })` → `element(s) not found` (riga 77). Con la correzione passa.

## Cosa NON ho verificato
- Che **Proponimi** usi la voglia scelta oltre il dodicesimo tag: non nell'E2E. Il database degli E2E è condiviso e la ricetta proposta dipende dal punteggio di tutte le ricette delle altre spec (preferite, da provare): renderla vincente avrebbe richiesto una ricetta preferita/da provare che disturba `proposals.spec.ts` e `typical-week.spec.ts`. La voglia salvata è un tag come gli altri (`PUT /api/wishes` verificato), e l'uso dei tag in Proponimi è coperto dai test di T25 (`backend/tests`).
- Desktop 1440×900: la spec è `@flow` (solo mobile); su computer il layout dei chip è lo stesso `flex-wrap` nella colonna "Tag".
- Con i dati di esempio (`make seed-demo`) non ho riaperto la UI a mano.

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Ricreati da `make e2e` (non versionati):
- `frontend/screenshots/mobile/plan-wishes-tags-closed.png`: riga aperta, 12 tag + "Altri (2)"; Proponimi e Ripeti in alto nel viewport.
- `frontend/screenshots/mobile/plan-wishes-tags-open.png`: dopo "Altri": 14 tag, `zz-fix21-voglia` selezionato, "Meno"; il riepilogo della riga chiusa mostra già la voglia.

## Rischi / debiti tecnici
- Con un ricettario ricco la riga delle voglie **aperta** è più alta di 844 px già con i 12 chip di T23 (prima di FIX-21): toccando il campo degli ingredienti la pagina scorre e "Ripeti una settimana" esce dal viewport. `wishes.spec.ts` asserisce il contrario e passa solo perché il database condiviso degli E2E ha pochi tag: per questo `wishes-tags.spec.ts` cancella la sua ricetta a fine test. Annotato in "Da fare scoperti" (eventuale riduzione di `MAX_TAG_CHIPS` sul telefono ora che "Altri" esiste).
- Se un giorno un'altra spec crea più di 12 tag usati almeno due volte, `wishes.spec.ts` (tag `e2e-t23-mare`, 3 ricette) potrebbe finire dietro "Altri": la spec cercherebbe il chip nella lista chiusa e fallirebbe.
