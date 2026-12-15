# Consegna di Mestolo v3

Ultimo aggiornamento: 2026-12-15

Mestolo v3 è un'app self-hosted per **ricette, piano settimanale, lista della spesa e dispensa**, pensata per una casa e per il telefono. Tutti i 27 task di `PIANO.md` §8 sono mergiati, nessuno è bloccato. Il collaudo finale è passato **con riserve minori** (dettagli sotto e in `docs/BLOCCATI.md`).

## 1. Come avviarlo

```
docker compose up -d --build
```

Poi apri `http://<indirizzo-del-computer>:8080/` dal telefono, sulla stessa rete. Per cambiare la porta: `MESTOLO_HOST_PORT=<porta>` (in `.env` o sulla riga di comando).

- **Nessuna autenticazione.** Esponilo solo in LAN o via VPN (Tailscale, WireGuard), mai direttamente su Internet. Per l'accesso da fuori metti davanti un reverse proxy con autenticazione.
- **Configurazione** (`.env`, tutto facoltativo, i default bastano):
  - `MESTOLO_HOST_PORT` (default 8080), `TZ` (default `Europe/Rome`);
  - Open Food Facts per il codice a barre: `MESTOLO_OFF_BASE_URL` (default `https://world.openfoodfacts.org`), `MESTOLO_OFF_TIMEOUT_SECONDS` (default 4). **Da aggiungere a mano al tuo `.env.example`**: l'ambiente degli agenti non può leggere né scrivere i file `.env*`;
  - Bring! (facoltativo, D2): `BRING_EMAIL` e `BRING_PASSWORD`. Senza, il pulsante "Invia a Bring!" non compare. Le credenziali restano solo nelle variabili d'ambiente: mai nel database, nei log o nelle risposte.
- **Primo avvio**: il database si crea da solo (migrazioni Alembic). Dal ricettario vuoto puoi importare da link, scrivere una ricetta o toccare "Carica dati di esempio" per provare l'app.
- **Aggiornare**: `git pull` (quando ci sarà un remoto) e di nuovo `docker compose up -d --build`. Le migrazioni partono all'avvio; le righe delle ricette lette dal parser si rileggono da sole se il parser è cambiato (quelle corrette a mano restano come sono).
- **Installare sul telefono**: Chrome su Android installa Mestolo come app solo da **HTTPS o `localhost`**; da `http://<ip>:<porta>` in LAN si può solo "Aggiungere alla schermata Home" una scorciatoia. Per l'app vera serve HTTPS (per esempio il reverse proxy o Tailscale). iPhone non è verificato.

## 2. Backup

Tutti i dati sono nella cartella `data/` accanto a `docker-compose.yml`: il database SQLite `mestolo.db` (con i file `-wal`/`-shm`) e la cartella `photos/` con le foto delle ricette.

```
docker compose stop
cp -a data/ ../mestolo-backup-$(date +%F)/
docker compose start
```

Copia la cartella **a container fermo** (così il database è coerente). Per ripristinare: ferma il container, rimetti la cartella `data/` e riavvia.

## 3. Cosa funziona

- **Ricettario**: ricette scritte a mano o **importate da link** (GialloZafferano, Cookist, Fatto in casa da Benedetta, Budget Bytes, D8), con anteprima del riconoscimento degli ingredienti e correzione in un tocco; ricerca e filtri; foto; scheda con porzioni che ricalcolano le quantità; statistiche (volte cucinata, ultima volta, 👍/👎).
- **Piano settimanale**: settimane sempre complete, pranzo e cena, ospiti e porzioni, "saltato", avanzi, "Aggiungi al piano", "Ripeti una settimana passata", **Proponimi** (bozza di settimana da accettare in un tocco, "Cambia" sulla singola proposta) con le **voglie** della settimana (tag, parole, ingredienti da usare, freschi vicini alla fine).
- **Lista della spesa**: calcolata da piano e dispensa, raggruppata per reparto nel tuo ordine, "Controlla prima di uscire" breve (D16, D17), "Ho fatto la spesa" in blocco (D1), spunta con annulla, "a cosa serve", voci a mano, "Invia a Bring!" (D2).
- **Dispensa**: stima delle quantità dagli acquisti e dai pasti, senza nulla da tenere allineato a mano; "nel dubbio meno, mai di più"; mai "finito" senza una tua risposta; domande in un tocco, sempre ignorabili; scorte con ritmo d'acquisto; scadenze; **codice a barre** con Open Food Facts.
- **Home "Oggi"**: i pasti del giorno, al massimo 2 card e 2 domande al giorno, scorte e prodotti in scadenza.
- **Modalità cottura**: passi grandi, timer, schermo acceso, porzioni (D13); "Cucina ora" anche fuori dal piano.
- **Dati di esempio** per provare l'app ("Carica dati di esempio" dal ricettario vuoto, o `make seed-demo`).

Interfaccia: le azioni principali di ogni schermata si vedono senza scorrere su un telefono 390×844, nessun passaggio è obbligatorio dopo un pasto, ogni domanda si può ignorare, l'app non ha pulsanti per ricalcolare. Testi in italiano e inglese.

## 4. Verificato solo con dati finti

- **Open Food Facts** (codice a barre): sempre con un server finto e fixture scritte a mano; mai chiamato davvero. Se non risponde, l'app passa all'inserimento a mano (verificato).
- **Bring!**: sempre con un client finto (voci inviate, errori, credenziali assenti); mai con un account vero.
- **Import da link** (D8): solo con pagine scritte a mano che imitano la struttura dei siti (JSON-LD, WPRM e i markup specifici). Se un sito cambia markup, l'import può peggiorare: si aggiunge una fixture e si corregge.
- **Funzioni del telefono**: fotocamera vera, Wake Lock della modalità cottura, suono e vibrazione dei timer, installazione su Android, tocco prolungato reale. Verificati solo in Chromium con il profilo Pixel 7; il codice a barre è stato letto da una foto.

## 5. Decisioni di prodotto (`PIANO.md` §0)

Tutte decise da te; ognuna si cambia in un solo punto.

| ID | Cosa | Scelta | Dove si cambia |
|---|---|---|---|
| D1 | Segnare la spesa in blocco | "Ho fatto la spesa": un foglio con le voci da comprare, si tolgono quelle non trovate, Conferma | — |
| D2 | Invio a Bring! | pulsante "Invia a Bring!", mai automatico | `BRING_EMAIL`/`BRING_PASSWORD` |
| D3 | Prodotto mai visto dalla dispensa | fresco → da comprare; lunga conservazione → Controlla | `UNSEEN_RULE` in `app/domain/shopping.py` |
| D4 | Giorni prima della scadenza | 5, fissi | `EXPIRY_SOON_DAYS` in `app/domain/pantry.py` |
| D5 | Categorie delle ricette | antipasto, primo, secondo, piatto unico, contorno, dolce, altro | `RECIPE_CATEGORIES` in `app/domain/recipes.py` + traduzioni |
| D6 | Modalità offline | tolta: senza rete l'ultima lista resta visibile in sola lettura | — |
| D7 | Telefono di riferimento | Android, Chrome | — |
| D8 | Siti d'import | GialloZafferano, Cookist, Fatto in casa da Benedetta, Budget Bytes | fixture in `backend/tests/fixtures/pages/` |
| D9 | Righe "q.b." e fiducia della dispensa | (b) un uso "q.b." conta ma non abbassa la fiducia | `TO_TASTE_USE_LOWERS_CONFIDENCE` in `app/domain/pantry.py` |
| D10 | Riga non riconosciuta già comprata | (c) "in casa" finché un pasto la usa, poi Controlla | `UNRECOGNIZED_RULE` in `app/domain/shopping.py` |
| D11 | Ricetta modificata dopo averla cucinata | (a) i pasti fatti contano con la ricetta com'era | `DONE_MEAL_DOSE_RULE` in `app/domain/pantry.py` |
| D12 | Freschi "vicini alla fine" tra gli ingredienti da usare | (a) ultimi 2 giorni della durata tipica | `FRESH_NEAR_END_DAYS` in `app/domain/pantry.py` |
| D13 | Porzioni cambiate in modalità cottura | (b) le porzioni cucinate diventano quelle del pasto | `COOKED_PORTIONS_RULE` in `app/domain/cooking.py` |
| D14 | Categorie che Proponimi propone | (a) solo primo, secondo, piatto unico, altro | `PROPOSABLE_CATEGORIES` in `app/domain/proposals.py` |
| D15 | "Abbastanza" su una scorta con il ritmo superato | (b) la domanda tace 7 giorni; la scorta resta in Controlla fino all'acquisto | `RHYTHM_QUESTION_PAUSE_DAYS` in `app/domain/pantry.py` |
| D16 | Prodotti consumati dal piano in "Controlla" | (a) consumati dai pasti contati → da comprare | `COUNTED_SHORTAGE_RULE` in `app/domain/pantry.py` |
| D17 | Consumati dai pasti con in più un dubbio che abbassa | (a) da comprare (tranne il ritmo superato di una scorta) | `SHORTAGE_WITH_LOWERING_DOUBT_RULE` in `app/domain/pantry.py` |

## 6. Limiti noti e cose da sapere

- **Prima settimana**: con la dispensa vuota "Controlla prima di uscire" ha molte voci (circa 15 con i dati di esempio), perché l'app non sa ancora cosa hai in casa (D3). Dalla seconda settimana scende a 4–7.
- **Riconoscimento degli ingredienti**: alcuni composti che il catalogo non conosce restano letti come l'ingrediente generico ("pasta choux", "pasta brioche", "pasta kataifi", "pasta di curry", "pasta di zucchero" → pasta secca); "brodo di pesce" è letto come brodo vegetale, "riso venere" come riso basmati, "bicchiere" di un solido senza densità resta in ml. Si corregge in un tocco nell'anteprima; per sistemarli serve aggiungere voci al catalogo (`backend/app/seed/ingredients.yaml`).
- **Codice a barre**: il riconoscimento per prefisso del nome può collegare un prodotto all'ingrediente sbagliato (es. "Riso soffiato" → riso). Controlla la scheda dopo la lettura.
- **Annullare**: una cottura fuori piano chiusa con "Fine" per sbaglio non si annulla; un prodotto aggiunto per errore in dispensa non si elimina (si può segnare "Finito").
- **Dubbi della dispensa** (FIX-25): se cambi tipo, scorta o scadenza di un prodotto su cui l'app ha un dubbio, il dubbio resta finché non rispondi o lo ricompri: a volte costa un tocco in più, di proposito.
- **Prestazioni**: la stima della dispensa rilegge tutta la storia a ogni richiesta. Con 500 ricette e un anno di dati la lista risponde in ~170 ms e la home in ~350 ms sul Mac; su un NAS lento e dopo anni d'uso andrà misurata. Il bundle JS supera 500 kB (solo un avviso).
- **Test**: `backend/tests/test_ci_container.py::test_port_is_free_detects_a_listener` può fallire raramente quando girano molti processi in parallelo (porta effimera riusata): rilanciato passa.
- **Voglie**: con 5–10 parole scelte il campo degli ingredienti può scendere sotto la barra in basso su un telefono piccolo (raro).
- **Aperto**: FIX-27, un caso raro in cui un dubbio della dispensa sparisce (spunta, cambio di tipo nella scheda, "Annulla" della spunta): dettagli in `docs/BLOCCATI.md`.
- Le altre voci minori sono in `docs/STATO.md`, "Da fare scoperti".

## 7. Collaudo finale

Il collaudo finale (`CLAUDE.md`, "Collaudo finale") ha fatto due giri completi più una verifica dedicata degli ultimi FIX. Tutti i report sono nella cartella `collaudo/`, ignorata da git. Ogni report è un unico file HTML con gli screenshot dentro; si apre con un doppio clic.

| Giro | Esito | Cosa è emerso | Report |
|---|---|---|---|
| 1 | OK con riserve | "Controlla prima di uscire" troppo lungo (28 voci, fino a 35 tocchi a settimana) e 5 problemi minori → FIX-17…FIX-23 | `collaudo/mestolo-collaudo-finale-giro1.html` |
| 2 | OK con riserve | settimana tipo a **14, 12 e 12 tocchi** rispondendo a tutto (limite 15), "Controlla" a 7, 4 e 5 voci, FIX-17…FIX-23 risolti; 4 problemi bassi → FIX-24…FIX-26 | `collaudo/mestolo-collaudo-finale.html` |
| Verifica FIX-24…26 | FIX-24 e FIX-26 risolti; FIX-25 risolto, con un caso residuo raro (FIX-27, in `docs/BLOCCATI.md`) | — | `collaudo/mestolo-collaudo-finale-fix24-26.html` |

In ogni giro il verificatore era un agente nuovo, che non aveva scritto il codice. Ha usato l'app in Chromium come una persona, su un telefono 390×844, partendo da un database vuoto. Ha contato i tocchi da solo e ha provato a far stimare alla dispensa più del sicuro: in tutti i giri nessun tentativo ci è riuscito, e nessun prodotto è diventato "finito" senza una risposta.

Il collaudo ha usato un'immagine e un container con nomi propri (`mestolo-collaudo`, overlay `docker/compose.ci.yml`). La tua immagine `mestolo:latest`, il container `mestolo-mestolo-1` e la cartella `data/` non sono stati toccati.

## 8. Numeri finali

- **Task**: 27 su 27 mergiati (`PIANO.md` §8), 0 bloccati, 0 fermi per dipendenza.
- **FIX**: 26 mergiati (FIX-1…FIX-26); FIX-27 aperto, in `docs/BLOCCATI.md`.
- **Decisioni di prodotto**: 17, tutte decise da te (D9–D17 aggiunte durante lo sviluppo).
- **Test su `main`**: pytest 1712 passati + 1 fallimento atteso (FIX-27); Vitest 287; Playwright E2E 65 + 2 saltati con motivo scritto (trascinamenti solo da computer sul profilo telefono). `make ci` completo verde in circa 5 minuti; `flow_check` contro il container: 14 passi del test di accettazione su 14.
- **Settimana tipo** (§5.3): 12–14 tocchi rispondendo a tutte le domande (limite 15), 7 senza rispondere a "Controlla".
- **Prestazioni** (T60, 500 ricette e un anno di dati): lista della spesa ~170 ms, home ~350 ms (lato server, sul Mac). Lighthouse: accessibilità 100 sulle 11 pagine, installabile.
- **Durata**: dall'11 dicembre 2026, ore 12:40 (primo commit), al 15 dicembre 2026, ore 12 circa: 4 giorni di calendario, con tre pause chieste da te. Commit su `main`: circa 350.

## 9. Per la versione successiva (`PIANO.md` §10)

Le idee che hai chiesto di segnare sono in §10 "Dopo", senza task aperti:
- **pasti delle occasioni con più ricette** (antipasto, primo, secondo, dolce, nessuno obbligatorio; un caso speciale, non lo standard);
- **contorno abbinato a un piatto, come standard** (es. salmone al cartoccio con il suo contorno), senza passaggi in più.
