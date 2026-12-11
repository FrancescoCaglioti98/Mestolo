## Task
FIX-11 (origine T40 — Lista della spesa: dominio, effetto su D10) — "q.b." resta nel testo delle righe non riconosciute (verifica dell'ondata 5)

## Cosa
- `app/domain/ingredient_parser.py`: nuova funzione pura `strip_to_taste(text)`. Toglie dal testo i segni di "q.b." che il parser già riconosce (`_QB_RE`: `q.b.`, `qb`, `quanto basta`, `to taste`, `a piacere`, `as needed`), anche tra parentesi; se le parentesi restano vuote le toglie. Un testo senza segni torna identico.
- `app/domain/shopping.py`, `line_label`: lavora sul testo passato da `strip_to_taste`, poi toglie quantità e unità con `split_amount` come prima. Così "erbette di campo q.b." e "200 g di erbette di campo" diventano **una** voce (`item_key` = `erbette di campo`). Un pasto fatto con la riga q.b. ora conta come uso per D10 (`last_unrecognized_uses`), quindi la voce comprata torna in "Controlla". Se dopo aver tolto i segni non resta nulla (riga "q.b."), l'etichetta resta il testo intero.
- Non cambiano:
  - gli ingredienti riconosciuti (chiave = id del catalogo, etichetta = `name_it`);
  - le note tra parentesi o dopo la virgola ("erbette di campo (fresche), q.b." → "erbette di campo (fresche)"; "200 g di erbette di campo, lavate" → "erbette di campo, lavate");
  - "un pizzico di …", che era già tolto da `split_amount`.
- `docs/API.md`: `strip_to_taste` aggiunta al contratto del parser; nella tabella delle regole della lista, l'etichetta delle righe non riconosciute ora è "senza quantità, unità e q.b.".
- `docs/DECISIONI.md`: una riga per la scelta tecnica. `docs/STATO.md`: una voce in "Da fare scoperti" (misure vaghe) e una in "Note per gli agenti" (T41/T43).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- Riuso della regex del parser (`_QB_RE`) e del suo `_tidy`, senza una seconda lista di varianti: parser e lista riconoscono le stesse forme.
- La pulizia sta nell'etichetta (`line_label`), non in `item_key`: così le voci a mano restano esattamente come le scrive l'utente.
- `PARSER_VERSION` non cambia: il risultato di `parse_line` su una riga salvata è lo stesso.
- Non ci sono dati salvati da migrare: le chiavi delle righe non riconosciute entrano in dispensa solo con la spunta (T41, non ancora fatto).

## Come testare (comandi ed esito)
- `git merge main` → già aggiornato (base `4825a46`).
- `make lint` → exit 0 (ruff, `mypy` sul backend e `mypy --strict app/domain`, eslint, tsc).
- `make test` → **pytest 978 passed** (nessun xfail rimasto), **Vitest 165 passed**.
- Copertura (`coverage run` sui test della lista, del parser e dei verificatori 4–5): `shopping.py` **100%** (come in T40); le righe nuove di `strip_to_taste` sono tutte coperte.
- Controllo inverso: con il vecchio `line_label`, 17 test falliscono (i nuovi, le tre attese aggiornate e il test del verificatore).
- Test:
  - `tests/test_verify_ondata5.py::test_d10_a_used_unrecognized_q_b_line_also_counts_as_a_use`: tolto `xfail(strict=True)`, test invariato. Tolto anche `import pytest`, rimasto inutilizzato (ruff).
  - `tests/test_shopping_quantities.py`:
    - `test_line_label_drops_every_to_taste_marker_of_the_parser`: 10 varianti di "q.b.";
    - `test_line_label_keeps_the_notes_without_the_to_taste_marker`: note, pizzico, quantità con "q.b.";
    - `test_an_unrecognized_item_with_and_without_a_quantity_is_one_entry`: una sola voce con 200 g, "q.b." sul primo pasto, entrambi i pasti come origine; il sale riconosciuto (riga "q.b." + 5 g) non cambia.
  - `tests/test_shopping_list.py::test_d10_a_q_b_line_is_the_same_item_as_the_line_with_a_quantity`:
    - "cime di rapa (quanto basta)" e "500 g di cime di rapa" danno una voce in `buy`, con 500 g e due usi;
    - comprata lunedì e usata martedì con la riga q.b., va in "Controlla";
    - senza un pasto fatto non entra in lista.
- **Attese cambiate**: tre test documentavano il vecchio comportamento. Ora attendono il testo senza "q.b.", senza indebolire nulla:
  - `test_line_label`: `"olio  q.b."` → `"olio"`, più il caso `"q.b."` da solo;
  - `test_unrecognized_lines_never_disappear_and_keep_their_text`: etichetta `"farina di grillo"`;
  - `test_an_unrecognized_line_is_to_buy_with_its_original_text`: chiave ed etichetta `"erbette di campo"`.
- Le proprietà Hypothesis della lista e della dispensa sono invariate e verdi.

## Cosa NON ho verificato
- `make e2e`: il task non tocca la UI, e la lista non ha ancora API né UI (T41).
- Le **misure vaghe** ("una manciata di erbette di campo", "un filo di …") restano nell'etichetta: una riga così ha ancora una chiave diversa da quella con la quantità. Annotato in "Da fare scoperti" come residuo non bloccante.

## Screenshot
Non UI.

## Rischi / debiti tecnici
- `ShoppingLine.label` cambia anche per le righe riconosciute, ma il dominio non lo usa per loro (chiave ed etichetta vengono dal catalogo).
- Il residuo delle misure vaghe è descritto sopra.
