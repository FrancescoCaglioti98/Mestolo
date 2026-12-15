## Task
FIX-18 — "1 rotolo di pasta brisé" riconosciuta come "pasta" (origine: T06/T07, collaudo finale; PIANO.md §4.1–§4.3)

## Cosa
- **Causa**: "pasta brisé" si normalizza in `pasta brise` (gli accenti si tolgono, ma resta una sola `e`). Il catalogo aveva `pasta brisee` (da "pasta brisée") e il sinonimo isolato `brise`, ma non `pasta brise`. Il parser trovava quindi due frasi di **pari lunghezza** (una parola ciascuna): `pasta` (pasta secca) e `brise` (`brisee_pastry`), e lo spareggio "vince la prima nominata" sceglieva la pasta. La normalizzazione degli accenti è corretta (`Pâte brisée` → `pate brisee`, già testato).
- **Parser** (`backend/app/domain/ingredient_parser.py`, `_longest_phrase`): a parità di lunghezza vince ancora la prima frase, **tranne** se la frase che la segue subito è più specifica, cioè la sua voce ha un termine più lungo che inizia con le parole della prima (`_Index.heads`, calcolato una volta per versione del catalogo). "pasta brisé", "pasta brisè", "pasta brisé pronta" → `brisee_pastry`. Le alternative non adiacenti ("pasta o brisé", "burro o margarina", "sale e pepe") restano alla prima nominata. `PARSER_VERSION` 3.1 → 3.2: all'avvio l'hook `recipes.reparse` rianalizza le righe salvate dal parser (le righe corrette a mano no).
- **Catalogo** (`backend/app/seed/ingredients.yaml`, `brisee_pastry`): sinonimo `pasta brise` (riconoscimento esatto della grafia più comune).
- **Test**:
  - `tests/test_ingredient_parser.py::test_a_compound_that_starts_with_a_generic_name_is_not_the_generic` (catalogo vero, 15 casi): "1 rotolo di pasta brisé", "1 confezione di pasta brisè", "pasta brisée", "pasta brisee", "Pâte brisée", pasta sfoglia/frolla/fillo/per pizza, farina di mandorle/riso, latte di cocco/mandorla, panna da cucina/da montare;
  - `tests/test_ingredient_parser.py::test_on_a_tie_a_more_specific_phrase_right_after_wins` (catalogo finto **senza** "pasta brise": prova la regola da sola, e che alternative e secondi prodotti non cambiano);
  - `tests/test_shopping_api.py::test_a_brise_pastry_line_asks_for_the_pastry_not_for_dry_pasta` (API, catalogo vero): ricetta con "1 rotolo di pasta brisé" nel piano → in lista c'è `brisee_pastry` e non `pasta`; 1000 g di pasta in dispensa restano 1000 g con fiducia alta dopo il pasto;
  - `tests/fixtures/parser_lines.yaml`: riga "1 rotolo di pasta brisé".
- `docs/DECISIONI.md`: una riga sulla regola di spareggio. `docs/API.md` invariato (le firme del parser non cambiano).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Correzione in due punti, ognuno con il suo test**: il sinonimo nel catalogo copre la grafia reale; la regola dello spareggio copre la classe del difetto (il nome generico in testa che batte una frase specifica subito dopo), anche per grafie che il catalogo non ha.
- **Solo frasi adiacenti**: la regola "a parità vince la prima nominata" è voluta (T07: "sale e pepe", "burro / margarina", "pecorino (o parmigiano)") e resta per le alternative; senza l'adiacenza "burro o margarina" sarebbe diventata margarina.
- **Nessun cambiamento sui casi corretti**: confronto vecchio/nuovo parser su 3326 righe (fixture, dati di esempio, tutti i termini del catalogo, righe citate nei test, pagine di ricette finte): 0 differenze. Le coppie adiacenti che cambiano sono tutte nel verso della voce più specifica ("pasta miso" → miso, "pasta tahina" → tahini, "mozzarella bufala" → mozzarella di bufala, "farina semola" → semola, "vino chianti" → vino rosso, "funghi cep" → porcini).
- **Altri composti controllati** (catalogo vero, già corretti prima del FIX): pasta sfoglia, pasta frolla, pasta fillo/filo/phyllo, pasta per/da pizza, pasta per lasagne, pasta di mandorle, pasta di pistacchio, pasta di sesamo, pasta di acciughe, pasta madre, farina di mandorle/riso/mais/ceci/farro/avena/nocciole/grano saraceno/semola, latte di cocco/mandorla/soia/avena/riso, latte condensato, panna da cucina/da montare/acida/vegetale, burro di arachidi/di cacao/chiarificato, olio di semi/sesamo/girasole, zucchero a velo/di canna. Colpita dallo stesso difetto (spareggio) era solo "pasta brisé"/"pasta brisè".

## Come testare (comandi ed esito)
- `cd backend && uv run pytest -q tests/test_ingredient_parser.py tests/test_ingredient_parser_fixture.py tests/test_catalog_data.py tests/test_catalog_validation.py tests/test_recipe_lines_reparse.py` → 281 passed.
- `make lint test` dopo `git merge main` (`05cde30` e poi `980577b`, FIX-20): verde — ruff "All checks passed!", mypy senza problemi (173 + 21 file), eslint/tsc ok, pytest **1639 passed**, Vitest **285 passed** (45 file).
- **Controprova**: con `ingredient_parser.py` e `ingredients.yaml` di `main` falliscono i 2 casi "pasta brisé"/"pasta brisè" del test parametrico, il test dello spareggio e il test API (`'brisee_pastry' in {'pasta', 'ricotta', 'spinach'}`; togliendo le prime asserzioni, anche la dispensa: pasta `(1000.0, 'low')` invece di `(1000, 'high')`, perché "1 rotolo" di pasta abbassava la fiducia). Con il solo sinonimo nel catalogo fallisce ancora il test dello spareggio.

## Cosa NON ho verificato
- Nessun E2E (non tocco la UI); non ho rianalizzato il DB vero del proprietario (`data/`): lo farà l'hook `recipes.reparse` al prossimo avvio (righe `parser`; quelle corrette a mano restano).
- La fixture del parser non fallisce senza la correzione (una riga in più sbagliata resta sopra la soglia del 90%): la prova è nei test mirati.

## Rischi / debiti tecnici
- Composti "pasta X" che il catalogo non conosce restano pasta secca (prima nominata): "pasta choux", "pasta brioche", "pasta kataifi", "pasta di curry", "pasta di zucchero", "pasta di sale". Annotati in "Da fare scoperti" (sinonimi o voci del catalogo, fuori scope).
