## Task
FIX-15 — Proponimi propone solo primo, secondo, piatto unico e altro (origine: T25 · Proponimi; applica D14 (a), decisa dal proprietario il 2026-12-14; PIANO.md §0 D5/D14, §4.5)

## Cosa
- **Dominio** (`backend/app/domain/proposals.py`): `PROPOSABLE_CATEGORIES = {first_course, main_course, single_course, other}` (codici di `RECIPE_CATEGORIES`, D5), definito **una sola volta** in testa al modulo, e `is_proposable_recipe(candidate)`. Il filtro sta in `_best`, l'unica funzione che sceglie la ricetta di uno slot: vale quindi per tutti i percorsi che producono una proposta — settimana intera (`propose_week`), singolo slot / "cambia" (`change_proposal`), e qualunque sia il punteggio (voglie, ingredienti da usare, "da provare", preferita). Antipasto, contorno e dolce non diventano mai una bozza.
- Le ricette escluse **contano ancora per la varietà** (la mappa delle categorie e gli usi della settimana si costruiscono su tutto il ricettario): un dolce pianificato a mano resta "pasto precedente" e "uso nella settimana".
- Restano **assegnabili a mano** come oggi: nessuna rotta del piano cambia (scheda dello slot, "Aggiungi al piano", "Cucina ora" usano `PATCH /api/plan/slots/{id}` e simili, che non guardano la categoria).
- Ricettario senza ricette proponibili (vuoto, o solo antipasti/contorni/dolci): nessuna bozza inventata, `propose_week` → `()`, "cambia" → `no_other_proposal`, l'API risponde `no_recipes` come per un ricettario vuoto.
- Router e servizio **non cambiano**.
- **Testo UI** dell'esito `no_recipes` (`plan.json` it/en): era "Il ricettario è vuoto: aggiungi qualche ricetta.", falso con un ricettario di soli dolci; ora "Nessuna ricetta da proporre: aggiungi un primo, un secondo o un piatto unico." / "No recipe to propose: add a first course, a main course or a one-dish meal.". Nessun test lo cita.
- **`docs/API.md`**: "Proponimi (T25)" (quali categorie entrano; `no_recipes` = nessuna ricetta proponibile; `no_other_proposal`; nell'esempio `"category": "second_course"`, codice inesistente, → `main_course`) e "Proponimi: dominio" (paragrafo "Categorie proponibili", `Candidate` e funzioni). Nessun campo nuovo nelle risposte.
- `PIANO.md` §0 non toccato.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Insieme incluso, non escluso**: D14 (a) dice "propone solo primo, secondo, piatto unico e altro"; una categoria nuova aggiunta un giorno a D5 non diventa proponibile da sola. Un test (`test_proposable_categories_are_the_ones_of_d14`) controlla che sia un sottoinsieme di `RECIPE_CATEGORIES` e che il complemento sia esattamente antipasto, contorno, dolce.
- **Filtro in `_best`** invece che in `propose_week`/`change_proposal` separatamente: un solo punto per tutti i percorsi, e le ricette escluse restano nel contesto della varietà.
- **Test esistenti adattati (non indeboliti)**: `test_proposals.py` e `test_proposals_properties.py` usavano come categoria le stringhe italiane `"primo"`, `"secondo"`, `"piatto unico"`, che non sono codici di D5 e con il filtro sarebbero state tutte escluse. Ora usano i codici (`first_course`, `main_course`, `single_course`); le proprietà Hypothesis pescano la categoria da **tutto** `RECIPE_CATEGORIES` (prima solo da 3 valori) e controllano in più che ogni bozza sia di una categoria proponibile e che si propone qualcosa se e solo se c'è almeno una ricetta proponibile.

## Come testare (comandi ed esito)
- `git merge main` → già aggiornato (`main` = `b8d0673`).
- `make lint` → verde (ruff check + format, mypy --strict su `app/domain`, eslint, tsc).
- `make test` → pytest **1577 passed**, Vitest **279 passed** (include `test_flow_check.py`, che esegue `scripts/flow_check` contro un server vero: passo 4 con il dolce ok).
- `MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 make e2e` → **55 passed, 2 skipped** (i due test "computer: … trascinat…" saltati sul progetto mobile, come sempre; i due ✘ di `network-isolation.spec.ts` sono i fallimenti attesi di quel test).

- Test nuovi:
  - `backend/tests/test_proposals.py`: `test_proposable_categories_are_the_ones_of_d14`; `test_a_mixed_cookbook_drafts_only_primo_secondo_piatto_unico_and_altro` (una ricetta per ognuna delle 7 categorie, le 3 escluse preferite, da provare, amate, mai fatte, con la voglia e l'ingrediente da usare; 50 seed: 14 bozze, categorie = esattamente le 4 proponibili); `test_cambia_never_drafts_an_excluded_category_even_after_every_no` (dopo ogni "no" si passano tutte e sole le 4 proponibili, poi `no_other_proposal`); `test_a_dessert_to_try_and_wished_for_is_not_proposed` (opzione b scartata: il dolce ha il punteggio più alto, con `to_try` e `wish`, ma non è mai proposto né con "cambia"); `test_a_cookbook_of_only_excluded_categories_gives_no_drafts`.
  - `backend/tests/test_proposals_properties.py`: le due proprietà su settimane casuali con tutte le 7 categorie.
  - `backend/tests/test_proposals_api.py::test_proponimi_never_drafts_an_appetizer_a_side_dish_or_a_dessert` (backend vero: 7 categorie, le escluse preferite, da provare e citate da una voglia; 8 bozze tutte delle 4 categorie, "cambia" fino all'esaurimento, poi il dolce assegnato a mano con `PATCH` diventa un pasto).
  - Test di accettazione, passo 4: `scripts/flow_check/flow_steps/t25_proposals.py` crea anche un dolce con la stessa forza delle altre ricette dei controlli (e il controllo esistente "bozze solo delle ricette dei controlli" lo esclude); `frontend/e2e/proposals.spec.ts` aggiunge "E2E T25 Tiramisù della domenica" (registrato in `data-registry.ts`) e controlla che nessuna bozza lo mostri dopo Proponimi e due "cambia".
  - `backend/tests/test_demo.py` (dati di esempio danno bozze): invariato e verde.
- **Controprova**: togliendo il filtro da `_best` (solo `recipe_id in excluded`) falliscono **7** test: i 4 nuovi di `test_proposals.py`, le 2 proprietà di `test_proposals_properties.py` e il test API. Non committata.

## Cosa NON ho verificato
- Il controllo E2E del dolce non è una controprova forte: senza filtro il dolce ha lo stesso punteggio delle 6 ricette della spec e comparirebbe tra le 4 bozze solo per il rumore del seed; la garanzia sta nei test di dominio e API.
- Nessuno screenshot nuovo: la UI non cambia (solo il testo dell'esito `no_recipes`).

## Rischi / debiti tecnici
- Un utente con un ricettario di soli dolci/contorni vede ora "Nessuna ricetta da proporre: aggiungi un primo, un secondo o un piatto unico." invece di "ricettario vuoto".
