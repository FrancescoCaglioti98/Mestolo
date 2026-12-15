## Task
FIX-17 — "Controlla prima di uscire" resta breve: quello che i pasti contati hanno consumato è da comprare (origine: T31/T41, collaudo finale giro 1; PIANO.md §0 D16, §4.6, §4.7, §4.8 regole 10–12, §5.3, §6 passo 12)

## Cosa
- **Dominio, dispensa** (`backend/app/domain/pantry.py`), D16 (a) in un solo punto:
  - costante `COUNTED_SHORTAGE_RULE` (`"buy"` = D16 a, applicata; `"check"` = D16 c, il comportamento di prima);
  - `PantryState.counted_confidence`: la fiducia della stima (giorni, usi, ritmo) quando la stima viene **solo** da usi contati con quantità dopo un allineamento con quantità, senza usi sconosciuti, risposte, "sta finendo" o "ce l'ho" senza quantità; `None` altrimenti;
  - `is_counted_shortage(state, need)`: la stima è a zero o sotto il fabbisogno (per una scorta anche senza pasti) e `counted_confidence` è `high`/`medium`;
  - `needs_check` = `prudent_check` (la regola 11 alla lettera, il corpo di prima) più un'eccezione sola: un `check` diventa `buy` quando `is_counted_shortage`. Nessun altro passaggio cambia: `none` resta `none` e `buy` resta `buy`;
  - stima arrivata a zero per i soli usi contati: stato `basso` (mai `finito`, che resta solo da una risposta), con fiducia `counted_confidence` invece di `low`. Se il ritmo della scorta è superato, la fiducia resta `low` come prima.
- **Nuova decisione D17** (riga aggiunta in fondo a `PIANO.md` §0, provvisoria, raccomandazione applicata, costante `SHORTAGE_WITH_LOWERING_DOUBT_RULE`). Una stima già insufficiente per i soli usi contati resta **da comprare** anche con un dubbio che può solo abbassarla: durata tipica passata, card ignorata, scadenza passata, ritmo d'acquisto superato. Fa eccezione il ritmo superato di una **scorta**, che resta in "Controlla" fino al prossimo acquisto (D15). Senza D17, D16 alla lettera lasciava 21–28 voci in "Controlla" (vedi sotto).
- **Domande urgenti** (regola 12): `urgent_questions` usa `prudent_check`, quindi le domande sono identiche a prima, verificato con una proprietà Hypothesis.
- **Lista, bug trovato dalla settimana tipo** (`backend/app/domain/shopping.py`, `answered_present`). "Ce l'ho" su una voce con una parte del fabbisogno non convertibile (es. "1 cucchiaio di concentrato" con la dispensa in grammi) la lasciava in "Controlla" anche dopo la risposta, e la sezione non si chiudeva mai (§4.7). Ora la risposta la toglie finché un pasto non la usa di nuovo.
- **Settimana tipo di T60, Playwright** (`frontend/e2e/typical-week.spec.ts`, `frontend/e2e/support/typical-week.ts`):
  - non ci sono più dati costruiti per avere 5 voci. Lo spec gira su un **quarto backend** suo (`MESTOLO_E2E_WEEK_PORT`, default porta E2E + 4, Bring! finto, database vuoto: `scripts/e2e_server.py`, `support/env.ts`, `playwright.config.ts`);
  - premessa via API, non contata: lunedì di una settimana di riscaldamento carica i **dati di esempio**, poi Proponimi → Accetta tutto → Ho fatto la spesa di tutto;
  - poi vive nel browser **due settimane vere una dopo l'altra** (senza e con Bring!): domenica Proponimi + 2 "cambia" + Accetta tutto, lunedì una risposta a **ogni** voce di "Controlla" (quante ce ne sono), poi Ho fatto la spesa (apri, togli una voce, Conferma), poi i giorni passano;
  - asserisce `tocchi == 7 (+1 con Bring!) + voci di Controlla` e ≤ 15, più "da comprare > Controlla";
  - il numero di voci di "Controlla" finisce nelle annotazioni del report;
  - `data-registry.ts` aggiornato (settimane 2029-01-08…2029-01-29, libere: agosto–dicembre 2028 sono di FIX-19…FIX-23; nessun nome: è su un server suo).
- **`scripts/flow_check` passo 12** (`flow_steps/t60_typical_week.py`):
  - settimana di riscaldamento (2093-12-28) pianificata e comprata;
  - poi la settimana contata (2094-01-04) che risponde a **ogni** voce di "Controlla" e asserisce ≤ 15 azioni e "da comprare > Controlla";
  - le ricette hanno anche un prodotto di lunga conservazione con quantità (bulgur, quinoa, farro, fagioli neri: vanno da comprare dopo la prima settimana);
  - la voglia della settimana ha una parola e gli ingredienti, così le ricette vincono le proposte anche dopo essere state cucinate (−3);
  - alla fine annulla gli acquisti dei due lunedì;
  - tolta l'asserzione `len(check) <= len(SHARED)`, che contava le voci costruite apposta.
- `docs/API.md` (`PantryState.counted_confidence`, `needs_check`/`prudent_check`/`is_counted_shortage`, `confidence` della Dispensa, scorte nella lista, `in_list` della home, `answered_present`), `docs/DECISIONI.md` (3 righe).

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
- **Quante voci ha ora "Controlla"** (scenario del collaudo via API: database nuovo, dati di esempio caricati lunedì 1 marzo 2027, Proponimi → Accetta tutto, risposta a ogni voce di Controlla, Ho fatto la spesa; poi ogni domenica la settimana dopo):

  | regole | sett. 1 | sett. 2 | sett. 3 | sett. 4 |
  |---|---|---|---|---|
  | prima (D16 c) | 15 / 20 | **28 / 1** | 30 / 1 | 30 / 1 |
  | D16 a alla lettera, D17 b | 15 / 20 | 22 / 7 | 21 / 9 | 28 / 3 |
  | **D16 a + D17 a (applicate)** | 15 / 20 | **6 / 23** | 6 / 24 | 6 / 25 |

  Ogni cella è "voci in Controlla / voci da comprare". Senza rispondere a Controlla (tutto comprato): 8, 7, 8 dalla seconda settimana in poi. Nella settimana tipo di Playwright: **7 voci** (senza Bring!) e **5** (con Bring!), quindi 14 e 13 tocchi.
- **Perché D17.** Dei 28 prodotti della seconda settimana, 23 erano freschi comprati il lunedì con la quantità, mangiati dai pasti e con la card ignorata o la durata tipica passata. Dalla terza settimana ogni prodotto comprato ogni settimana ha il ritmo d'acquisto superato proprio il lunedì della spesa. D16 esclude "durata o ritmo superati", quindi alla lettera "Controlla" restava a 21–28 voci e la settimana tipo non stava nel budget. Questi dubbi possono solo **abbassare** la stima, e la stima dice già di comprare: la voce senza risposta veniva comprata comunque. Resta in "Controlla" il ritmo di una scorta, per D15, scelta dal proprietario; il test D15 di `test_verify_ondata10` passa invariato.
- **Cosa resta in "Controlla"** (dubbi veri, test parametrizzati): usi di quantità sconosciuta o "q.b." (D9), stima vecchia (fiducia bassa), acquisto senza quantità, "ce l'ho" senza quantità, fresco senza quantità con card ignorata, fresco con abbastanza ma durata passata, scorta con il ritmo superato (D15), mai visti di lunga conservazione (D3), righe non riconosciute (D10).
- **Vincoli rispettati, con prova:**
  - la stima (`amount`), lo stato, i motivi e la risposta non cambiano mai tra le due regole; cambia solo la fiducia, e solo a zero (proprietà `test_property_d16_never_changes_the_estimate_and_never_says_finished`);
  - le decisioni passano solo da `check` a `buy`, e solo per una carenza contata (`test_property_d16_only_moves_check_to_buy_for_a_counted_shortage`);
  - nessun `finito` senza risposta (proprietà e regressione);
  - le domande urgenti sono identiche (`test_property_d16_leaves_the_urgent_questions_as_they_were`); D15 invariata.
- **Effetto su domande urgenti e card.** Le **domande urgenti** usano la regola di prima: per gli stessi stati sono le stesse. Nello scenario del collaudo, dal martedì alla domenica: 9–12 a settimana con D16 + D17 contro 8–11 prima (al massimo 2 al giorno). La differenza viene solo dagli acquisti diversi, perché ora si comprano le voci che prima restavano in "Controlla" senza risposta, non dalla regola. Le **card** dei pasti: 12 a settimana in tutti i casi, perché `shows_on_card` guarda lo stato, che non cambia. Gli altri effetti visibili:
  - **home "Scorte"**: `in_list` è vero anche per una scorta portata a zero dai pasti contati, che ora è davvero da comprare;
  - **Dispensa**: la fiducia di una stima a zero per i soli usi contati è `high`/`medium` invece di `low`, ma il chip mostra lo stato (`basso`) prima della fiducia, quindi la UI non cambia;
  - **voglie** "da usare": invariate (escludono già `estimate_zero`).
- **Test esistenti cambiati solo dove D16 lo chiede.** Asserivano alla lettera `check` o fiducia `low` per una stima portata a zero o sotto il fabbisogno dai soli usi contati:
  - `test_pantry.py`: `test_skipped_meal_restores_estimate`, `test_have_on_a_zero_estimate_without_quantity_means_present_until_a_use`, `test_zero_estimate_is_low_never_finished`. La fiducia passa a `high`/`medium`; lo stato resta `basso`/`incerto`, mai `finito`;
  - `test_pantry_api.py::test_meals_that_use_up_the_estimate_never_make_it_finished`: fiducia `high`;
  - `test_shopping_list.py`: due test rinominati, con sezione `buy` e la quantità che manca invariata;
  - `test_verify_ondata3_pantry.py`: la proprietà "mai `buy` senza risposta" vale ora per `prudent_check`, e `needs_check` può dare `buy` solo con `is_counted_shortage`;
  - `test_verify_ondata4.py`: le proprietà senza risposta accettano `buy` solo per una carenza contata. In `_RANK` `buy` vale come `check`: prima, in quelle storie, `buy` non c'era mai. Il test della scorta a zero è rinominato: è nella lista, ora da comprare;
  - `test_verify_ondata5.py`: stessa cosa per FIX-6;
  - `test_verify_ondata6.py`: fiducia di uno zero contato `high`;
  - `test_verify_ondata8.py`: la mozzarella è nella lista (Controlla **o** da comprare) invece di "in Controlla";
  - `test_verify_ondata9.py`: il riso di giovedì è `buy`.

  Nessuna asserzione su stima, stato, `finito` o domande è stata allentata.
- **`prudent_check` separato da `needs_check`.** Le domande urgenti (`needed_soon`) chiedono proprio dei prodotti che i pasti hanno consumato. Con una sola funzione D16 le avrebbe tolte, e il vincolo era "le domande urgenti non peggiorano".
- **Quarto backend E2E.** Sul backend Bring! condiviso, la dispensa e le ricette degli altri spec cambierebbero il conteggio di "Controlla", e il test dipenderebbe dall'ordine degli spec. L'esempio di `make ci` usa `MESTOLO_HOST_PORT=18104` = E2E + 4, ma il container parte dopo la fase e2e.

## Come testare (comandi ed esito)
- `make lint test` (dopo `git merge main`): **verde**. ruff, mypy (`--strict` su `app/domain`), eslint e tsc ok; pytest **1662 passed**; vitest **285 passed** (45 file).
- `MESTOLO_E2E_PORT=18100 MESTOLO_E2E_FIXTURE_PORT=18101 make e2e`: **verde**, 63 passed e 2 skipped (dopo il merge di main `f7c5b68`). I due skipped sono i trascinamenti solo-desktop su mobile, già esistenti; i due ✘ di `network-isolation` sono fallimenti attesi (`test.fail`). La settimana tipo (mobile) passa: senza Bring! 7 voci in Controlla e 14 tocchi; con Bring! 5 voci e 13 tocchi (settimane di gennaio 2029).
- Nuovi test:
  - `backend/tests/test_pantry_counted_shortage.py`, 22 test: scenari D16, casi che restano in Controlla, D15, D17, 3 proprietà Hypothesis e la regressione `test_collaudo_demo_weeks_keep_check_short_and_buy_what_the_meals_used`. La regressione usa i dati di esempio dal 1° marzo 2027 per tre settimane e asserisce: settimane 2 e 3 con "Controlla" ≤ 7 (budget 15 − 8 tocchi fissi); ≥ 10 prodotti svuotati dai pasti, tutti da comprare; da comprare > Controlla; nessun `finito`;
  - `backend/tests/test_shopping_list.py::test_have_on_an_unconvertible_need_removes_the_item_until_a_use`.
- **Controprova.** Con `COUNTED_SHORTAGE_RULE = "check"` nel sorgente, poi ripristinato:
  - `pytest tests/test_pantry_counted_shortage.py`: **10 failed, 12 passed**. Falliscono i 5 scenari D16, i 4 casi D17 e la regressione del collaudo; passano i casi che devono restare in Controlla e le proprietà, che valgono con entrambe le regole, compresa la regressione del collaudo (27 voci in Controlla la seconda settimana);
  - Playwright `typical-week` (mobile): **fallisce**. 26 voci in Controlla; `expect(count).toBeGreaterThan(checked)` riceve 13 da comprare contro 26;
  - `pytest tests/test_flow_check.py -k green_against`: **fallisce** al passo 12, con "da comprare 5, Controlla 11".

  Con `SHORTAGE_WITH_LOWERING_DOUBT_RULE = "check"` fallisce la regressione del collaudo.

## Cosa NON ho verificato
- `make ci` e `docker compose up` (container): non eseguiti. Le immagini e i container del proprietario non sono stati toccati.
- `scripts/flow_check` contro un'istanza reale e persistente: verificato solo con `tests/test_flow_check.py`, che lo lancia su un backend vero in un processo, due volte di fila.
- Il desktop della settimana tipo: lo spec è `@flow`, quindi gira solo su mobile come prima.
- **La prima settimana** con i dati di esempio ha ancora 15 voci in "Controlla". Sono prodotti di lunga conservazione mai visti (D3: `check`) e lo stato iniziale della demo, non consumi contati: fuori dallo scope di D16, annotato in "Da fare scoperti".

## Screenshot (mobile 390×844, desktop 1440×900) — se UI
Nessuna schermata cambia. Lo spec salva `typical-week-sunday` e `typical-week-bring-sunday` (mobile) tra gli allegati del report.

## Rischi / debiti tecnici
- **Margine dopo "ce l'ho"/"Abbastanza".** La risposta fissa la stima uguale al fabbisogno e il margine è ≥ 1,15. Se la risposta arriva dopo il primo pasto, l'ultimo pasto della settimana può lasciare la voce "insufficiente" e mandarla da comprare (D16 alla lettera: l'app sa di averla consumata). Se il proprietario lo trova eccessivo, basta escludere gli allineamenti `have`/`enough` in `_Fold.counted()` (una riga).
- D16 e D17 sono **provvisorie**: si cambiano dalle due costanti in `app/domain/pantry.py`.
- `answered_present` (lista) dipende dall'ordine dei `reasons`: il primo è l'allineamento, come già documentato da `PantryState`.
