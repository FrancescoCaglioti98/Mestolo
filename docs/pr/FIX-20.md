## Task
FIX-20 — La Dispensa mostra la stima arrotondata per difetto, mai sopra la stima (origine: T31, collaudo finale giro 1; PIANO.md §4.8 "nel dubbio stimare meno, mai di più", §4.6 per la lista)

## Cosa
- **Dominio, arrotondamento** (`backend/app/domain/scaling.py`): nuovo `Rounding.DOWN` accanto a `NEAREST` (ricette, cottura) e `UP` (lista). Gli stessi passi leggibili (g/ml: 0,1 · 0,5 · 1 · 5 · 10 · 50; cucchiai ¼ · ½ · 1; unità contabili ½ · 1), verso il basso. `DisplayQuantity` ha un campo nuovo `below` (default `False`, solo `DOWN` lo mette a vero): la stima è positiva ma sotto il primo passo dell'unità.
- **Dominio, dispensa** (`backend/app/domain/pantry.py`): `shown_estimate(amount, unit)`, l'**unico punto** in cui si decide come mostrare la stima (`round_quantity(..., Rounding.DOWN)`). Nessuna costante nuova.
- **API** (`backend/app/api/pantry.py`): `PantryItemOut.of` usa `shown_estimate`; `shown` ha il campo nuovo `below`. `docs/API.md` ("Dispensa") aggiornato.
- **Frontend** (`frontend/src/features/pantry/`): tipo `ShownEstimate` (`DisplayQuantity` + `below`), helper `shownEstimate(t, shown, language)` in `format.ts` usato dalla riga della pagina (`PantryPage.tsx`) e dalla scheda del prodotto (`ProductSheet.tsx`): "circa 130 g", oppure "meno di ½" / "meno di 0,1 g" quando `below`. Testi nuovi `pantry:below` (it "meno di {{quantity}}", en "less than {{quantity}}"). Il client non arrotonda di nuovo (formatta con al più 2 decimali valori che sono già su un passo).
- **Lista della spesa**: invariata (per eccesso, `Rounding.UP`).
- **Test di accettazione**: `scripts/flow_check` passo 8 (T31) controlla anche che `shown` non superi la stima; E2E nuovo `frontend/e2e/pantry-rounding.spec.ts` (registrato in `data-registry.ts`: settimana `2028-10-09`, spostata da `2028-08-07` già usata da FIX-19, prodotti `vegetable_broth`, `star_anise`).
- `docs/DECISIONI.md`: una riga (per difetto; caso sotto il primo passo; tolleranza dei float).

### Tutti i punti in cui l'app mostra una quantità "in casa" stimata
Cercati tutti gli usi di `round_quantity`, `DisplayQuantity`, `state.amount`, `formatQuantity` e simili. L'unico punto che espone la stima all'utente è `PantryItemOut.shown`, restituito da:
- `GET /api/pantry` (pagina Dispensa, riga con "circa …");
- `GET /api/pantry/product`, `POST /api/pantry/products`, `POST /api/pantry/product/events`, `PATCH /api/pantry/product`, `POST /api/pantry/stock-proposal/confirm` (scheda del prodotto, risposte, scorte proposte);
- `POST /api/barcodes/{code}/pantry` (aggiunta da codice a barre, `app/api/barcode.py` → `PantryItemOut.of`).

La home (domande urgenti, scorte, in scadenza), le card dei pasti e "Controlla prima di uscire" **non mostrano quantità** della dispensa (solo nomi, stati, giorni); la barretta di livello usa il rapporto `level`, non un numero. Le quantità della spesa (lista, precompilata della spunta, "a cosa serve", carrello, Bring!) e la confezione letta dal codice a barre sono quantità da comprare o comprate, non stime: restano come sono (per eccesso, §4.6).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Un solo parametro**, non una seconda tabella di passi: `Rounding.DOWN` riusa i passi di `scaling.py`; la scelta "la dispensa arrotonda per difetto" vive solo in `pantry.shown_estimate`.
- **Sotto il primo passo** (es. 0,3 uova, 0,05 g di sale): "0" sembrerebbe "finito" senza una risposta (regola 10, §4.8), "circa ½" direbbe più di quanto c'è. Scelto il comportamento più prudente e onesto: `shown` = primo passo con `below: true`, la UI scrive "**meno di ½**". Lo stato (chip) resta quello del dominio, mai "Finito" senza risposta. Una stima ≤ 1e-6 (rumore dei float) è 0, come già per gli altri arrotondamenti.
- **Rumore dei float**: tolleranza assoluta di `EPSILON` (1e-6) verso l'alto, quindi 539,9999999 g → 540 g e non 530 g; l'eccesso possibile è al massimo 1e-6 nell'unità del prodotto, invisibile.
- **`below` solo nella risposta della dispensa**: le altre API (`recipes`, `shopping`) serializzano campi espliciti e non cambiano contratto.

## Come testare (comandi ed esito)
- `git merge main` → `main` = `05cde30` (merge `01393db`; settimana E2E spostata a `2028-10-09` dopo il conflitto con FIX-19 nel registro).
- `make lint` → verde (ruff check + format, mypy, mypy --strict su `app/domain`, eslint, tsc).
- `make test` → pytest **1622 passed**, Vitest **285 passed** (45 file).
- `MESTOLO_E2E_PORT=18400 MESTOLO_E2E_FIXTURE_PORT=18401 make e2e` → **62 passed, 2 skipped** (i due "computer: … trascinat…" sul progetto mobile, come sempre; il ✘ di `network-isolation.spec.ts` "una richiesta esterna fa fallire il test" è il test che deve fallire, contato tra i passati). Lo spec nuovo gira sul progetto mobile come gli altri `@flow`.
- Test nuovi:
  - `backend/tests/test_scaling.py::test_round_down_for_the_pantry_estimate` (16 casi: 136 g → 130 g, 425 ml → 420 ml, 1049 g → 1 kg, 2,7 pezzi → 2½, rumore dei float, sotto il primo passo → `below`, 0 → 0) e `test_rounding_properties` esteso (Hypothesis: per difetto mai sopra il valore, oppure `below` con valore < primo passo; mai 0 per un valore positivo; `NEAREST`/`UP` mai `below`);
  - `backend/tests/test_pantry_properties.py` **P9** (Hypothesis): `test_p9_the_shown_estimate_is_never_more_than_the_estimate` (storie casuali di acquisti, usi, risposte, giorni) e `test_p9_any_estimate_in_any_pantry_unit_is_shown_rounded_down` (g, ml, piece);
  - `backend/tests/test_shopping_quantities.py::test_list_totals_are_never_less_than_the_need` (Hypothesis: `display_total` e `round_up_total` della lista sempre ≥ fabbisogno);
  - `backend/tests/test_pantry_api.py::test_the_page_never_shows_more_than_the_estimate` (i due esempi del collaudo: riso 596 g − cena di lunedì 400 g × 1,15 = 136 g → pagina "130 g"; brodo vegetale 425 ml → 420 ml su pagina, scheda e aggiunta) e `test_a_small_estimate_is_shown_as_less_than_the_first_step_not_as_zero` (0,3 uova → ½ con `below`, stato `in_casa`);
  - Vitest `frontend/src/features/pantry/format.test.ts` "shownEstimate" (130 g, 420 ml, 1,05 kg/1.05 kg senza nuovo arrotondamento; "meno di ½", "less than ½", "meno di 0,1 g");
  - E2E `frontend/e2e/pantry-rounding.spec.ts` (`@flow`, navigazione lato client): "circa 420 ml" e niente "430"; anice stellato 0,3 → "meno di ½" nella riga e nella scheda.
- **Controprova**: con `shown_estimate` riportato a `Rounding.NEAREST` falliscono 4 test nuovi (`test_p9_…` ×2, `test_the_page_never_shows_more_than_the_estimate`, `test_a_small_estimate_…`); il resto della suite passa. Senza `Rounding.DOWN` i test di `test_scaling.py` non si importano nemmeno.

## Cosa NON ho verificato
- `make ci` e `scripts/flow_check` contro il container (non toccati Docker né `data/`): il controllo aggiunto al passo 8 è eseguito solo dentro `make test` (`tests/test_flow_check.py`, in processo).
- Screenshot non prodotti: la UI cambia solo il testo della quantità ("circa 420 ml" invece di "circa 430 ml", "meno di ½").

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Non prodotti (vedi sopra).

## Rischi / debiti tecnici
- Gli E2E e i test che si aspettano un valore esatto della dispensa (es. "540 g") restano uguali perché quei valori sono già su un passo; un test futuro con una stima non allineata deve aspettarsi il valore **per difetto**.
- `DisplayQuantity.below` esiste per tutti, ma solo la dispensa lo espone: se un'altra area volesse arrotondare per difetto, deve aggiungere il campo al suo schema.
