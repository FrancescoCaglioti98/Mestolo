# Mestolo — Lezioni (prototipo e v2)

> Fonte unica di ciò che è stato imparato prima della v3. Sostituisce le lezioni del prototipo (file storico, non più nel repository).
> **Prototipo**: costruito il 2026-12-09 in circa 75 minuti da un orchestratore con 22 subagent, poi cancellato.
> **v2**: sviluppata in modalità autonoma dal 2026-12-09 23:28 al 2026-12-11 12:05 (circa 36 ore di orologio), poi fermata dal proprietario dopo averla usata.
> Il codice del prototipo non esiste più. Il codice della v2 verrà cancellato: restano solo i pezzi copiati in `riuso/` (vedi `riuso/INDICE.md`).
> Convenzione: **[verificato]** = visto succedere (test, errore, comportamento osservato, misura, parole del proprietario); **[ipotesi]** = deduzione non verificata.

---

## 1. In breve

**Storia.** Il prototipo ha dimostrato che il flusso ricette → piano settimanale → lista della spesa → valutazioni funziona dal telefono in un solo container Docker [verificato]. La v2 lo ha ricostruito "bene", con un motore di sicurezza alimentare (allergie, diete, ospiti), AI, dispensa e una verifica avversaria indipendente per ogni task. Dopo 36 ore erano su `main` 26 task del piano su 46 (più 4 task di decisioni e 6 correzioni), con 4454 test pytest, 377 Vitest e 134 E2E verdi [verificato]. Il proprietario l'ha usata e ha deciso di ripartire con una v3 più semplice [verificato: intervista del proprietario].

**Le 6 lezioni più importanti**
1. **La v2 risolveva problemi che il proprietario non ha.** L'AI non la userà mai; le allergie degli ospiti le conosce e si regola da solo. Quasi metà del lavoro e quasi tutti i FAIL della v2 sono andati lì (§2, §7) [verificato].
2. **La fatica d'uso decide se l'app sopravvive.** Flussi a più passaggi (genera la spesa, poi rigenera), schermate lunghe, troppe opzioni: la v2 è "troppo espansa". Le app di dispensa vengono abbandonate perché chiedono lavoro continuo [verificato: intervista, in `PIANO.md` §11].
3. **Le cose devono succedere da sole quando è ovvio che devono succedere**: la lista della spesa segue il piano, un pasto pianificato conta come cucinato quando la data passa [verificato: intervista, in `PIANO.md` §11].
4. **Dominio in funzioni pure + contratti scritti prima del lavoro parallelo** è stato il metodo più solido, sia nel prototipo sia nella v2 [verificato].
5. **E2E contro il backend vero, con navigazione lato client, fin dalla prima UI**: ha trovato bug che i test con fetch mockati nascondevano [verificato].
6. **Una verifica avversaria per ogni task costa molto più di quanto rende quando il dominio ha infiniti casi limite**: tre task si sono bloccati perché ogni verificatore trovava "un altro caso" (§7) [verificato].

---

## 2. Perché il proprietario ha cambiato direzione (errori di prodotto da non ripetere)

Fonte: l'intervista del proprietario dopo l'uso della v2, riportata per intero in `PIANO.md` §11 [verificato]. Chi lavora alla v3 deve leggere questa sezione prima di proporre qualunque funzione.

| Cosa c'era nella v2 | Perché non va | Cosa fa la v3 |
|---|---|---|
| **AI** in molte forme: layer con provider Ollama/Anthropic/OpenAI, import da testo e da foto, traduzione, scontrini, generatore AI, suggerimenti di mappatura | "Non la userò mai." Il layer AI (T40) è stato costruito e verificato; la traduzione (T43) ha avuto 3 verifiche FAIL; il resto è stato rimandato. Lavoro senza valore | **Nessuna AI**, in nessuna forma |
| **Allergie e diete**: 14 allergeni UE, diete, esclusioni per famiglia, tracce gravi, caglio animale, ospiti con restrizioni, ricette "compatibile / bloccata / da verificare", conferme esplicite, catalogo con allergeni e precauzioni | Regole troppo strette per gli ospiti: il proprietario conosce le loro allergie e si regola da solo. Ha generato 45 decisioni di prodotto (§0 della v2), stati intermedi ovunque e la maggior parte dei FAIL | **Nessun sistema di allergie e diete**. Gli ospiti sono solo un **numero** di persone (per porzioni e spesa) e dei **nomi** facoltativi |
| **Lista della spesa da generare a mano** dal piano, poi da **rigenerare** con un pulsante dopo ogni modifica; sezioni "da comprare / controlla di avere / facoltativi"; "svuota spuntati" | Troppi passaggi per una cosa ovvia | La lista **si aggiorna da sola** quando cambia il piano. Niente pulsanti "genera" o "rigenera" |
| **Schermate lunghe**: scheda ricetta con molti blocchi, scheda del pasto con persone, porzioni, lucchetto, nota, conferme, avanzi, "Perché?" | Bisogna scorrere molto | Schermate corte: nella scheda ricetta foto, tempi e azioni rapide stanno in alto, senza scorrere |
| **Troppe opzioni**: lucchetti sugli slot, note, selettori "Chi mangia?", campi non usati | Rumore | Solo le opzioni che servono |
| **"L'ho cucinata"**: un foglio con 👍/👎, stelle, difficoltà, tempo reale, note, "da rifare?" da compilare dopo ogni pasto | Un passaggio obbligatorio dopo ogni pasto | I pasti pianificati contano come cucinati **in silenzio**; la valutazione è una card in home "Com'erano? 👍 👎", con i dettagli facoltativi, che sparisce dopo 2 giorni |
| **Generatore**: "Riempi automaticamente", "Rigenera" sul singolo slot, chip "Perché?" | Funzionava, ma era un flusso in più per ogni slot | **"Proponimi"**: una proposta per ogni pasto libero, "Accetta tutto" in un tocco, "cambia" su una proposta |
| **Dispensa** con presenza "ho / finito" dei prodotti di base e quantità esatte previste | La presenza pura non dice quando qualcosa finisce; le quantità esatte sbagliano in silenzio (la ricetta dice 400 g di riso, il proprietario ne usa 450) | **Stima delle quantità** con margine di prudenza, taratura dalle risposte, un solo controllo fisso prima della spesa (`PIANO.md` v3) |

**Regola guida della v3** [verificato: intervista, in `PIANO.md` §11]: meno tocchi, schermate corte, solo le opzioni che servono. **Budget di fatica**: in una settimana tipo (14 pasti, una spesa) circa **10–15 tocchi**, quasi tutti al momento della spesa. Nessun passaggio obbligatorio dopo un pasto; ogni domanda si può ignorare senza conseguenze peggiori di un "controlla" in più prima della spesa.

**Come riconoscere che si sta rifacendo l'errore** [ipotesi fondata sulla storia della v2]:
- un nuovo stato intermedio che l'utente deve risolvere ("da confermare", "da verificare");
- un pulsante che serve solo a far ricalcolare qualcosa che l'app potrebbe ricalcolare da sola;
- una domanda posta a ogni pasto;
- una decisione di prodotto nata da un caso limite che il proprietario non vivrà mai;
- un campo che nessun flusso usa.

---

## 3. Allergie e diete: com'è andata (solo storia, non sono requisiti)

- **Prototipo**: motore delle restrizioni come funzione pura, 100% di copertura, nessun bug a valle; ma un ingrediente non riconosciuto rendeva la ricetta "da verificare" per tutti e il generatore non la proponeva mai (un curry con "latte di cocco" non compariva mai). Con un ospite vegetariano rigoroso 11 ricette su 18 risultavano bloccate [verificato].
- **v2**: catalogo di circa 400 voci con allergeni, diete, famiglie e precauzioni; motore con tracce, opzionali, caglio animale; parser che "nel dubbio non mappa"; conferme per le ricette "da verificare"; regola della cache (ogni modifica a una persona invalida ricette, piano, home e spesa). Ha prodotto 30 decisioni di prodotto chieste al proprietario una per una e circa 20 dei 25 FAIL di verifica [verificato].
- **Che cosa resta utile**: il parser delle quantità, il riconoscimento degli ingredienti (ora tollerante), il catalogo **senza** i campi su allergeni e diete. Tutto il resto non va ricostruito.

---

## 4. Cosa ha funzionato (da rifare uguale)

**Backend** [verificato nel prototipo e nella v2]
- Python 3.12 + FastAPI + SQLModel + SQLite WAL + **Alembic dal primo giorno**, gestito con `uv`. Le versioni che hanno funzionato insieme sono fissate nei file di configurazione in `riuso/` (vedi `riuso/INDICE.md`).
- **Logica di dominio in funzioni pure** (`app/domain/`), servizi e router sottili. Ogni modulo si testa senza DB; `mypy --strict` su `app/domain/` pulito.
- **Router scoperti automaticamente** (ogni modulo in `app/api/` con un `router` viene montato sotto `/api`) e **hook di avvio ordinati** per priorità: zero conflitti su `main.py` con 5 agenti paralleli.
- **Catalogo ingredienti in YAML caricato in memoria**, id = slug inglese (`pine_nuts`), validato all'avvio; l'app non parte se il YAML è sbagliato.
- **Fixture di test con DB temporaneo per test** (cartella dati su `tmp_path`, cache di impostazioni ed engine svuotate).
- **Hypothesis** per le proprietà: nella v2 una proprietà sul piano ha trovato da sola un bug che nessun test scritto a mano copriva (rimandare la stessa ricetta a uno slot segnalato passava senza controllo) [verificato]. Per la stima della dispensa della v3 è lo strumento giusto.
- **"Oggi" lo decide il client** (`?today=…`), mai `date.today()` del server; datetime sempre con timezone (SQLModel solleva un errore con un datetime naive).

**Modello dei dati** [verificato]
- Slot del piano **sempre presenti** (la lettura della settimana crea le righe mancanti): ogni slot ha un id.
- Distinzione `empty` (si può proporre) / `free` (libero, non si propone) / `out` (fuori casa).
- Liste in colonne JSON con mutazione tracciata (`MutableList`: senza, le mutazioni in place non si salvano).
- Campo `group` (sezione) su righe ingrediente e passaggi; round-trip testo ↔ struttura con intestazioni `## Nome`.

**Frontend** [verificato]
- React 18 + TS strict + Vite + Tailwind + TanStack Query + React Router + react-i18next; Vitest + Testing Library; Playwright solo Chromium, profili mobile (390×844) e desktop (1440×900).
- **Una cartella per feature** con route, tipi e namespace di traduzione propri, caricati in automatico (`import.meta.glob`): nessun conflitto tra agenti su route e testi.
- Componenti base riusati da tutte le feature (`Sheet` = bottom sheet su mobile e pannello su desktop, `Toast`, `Chip`, `Tabs`, `EmptyState`, `ServingsStepper`).
- Chiavi di TanStack Query gerarchiche con prefisso della feature, definite in un solo file.

**Deploy** [verificato]
- Dockerfile multi-stage (Node per la SPA → Python slim con `uv sync --frozen --no-dev`), FastAPI serve la SPA con fallback a `index.html` per i deep link, healthcheck in Python (la slim non ha curl), entrypoint che da root crea e assegna `/data` all'utente 1000 e poi scende di privilegi (senza, su un volume di proprietà root: "Permission denied").
- `.dockerignore` scritto come **lista di permessi**; l'immagine deve contenere anche `alembic.ini` e `alembic/`, altrimenti nel container il DB non si crea (trovato tra T01 e T03).
- Build multi-architettura (amd64 + arm64) eseguita davvero con buildx; amd64 provata solo in emulazione.

**Test end-to-end** [verificato]
- Playwright con server dedicato (build della SPA + uvicorn su porta da variabile, cartella dati temporanea ricreata a ogni esecuzione), un secondo server statico per le pagine fixture d'import, **blocco di ogni richiesta del browser verso host esterni**.
- `flow_check`: script in sola libreria standard che ripercorre il test di accettazione via API contro un'istanza viva, anche contro il container appena costruito (`make ci`).
- Helper `navigateByLink` (navigazione lato client) e `captureScreenshot` (mobile + desktop) usati da tutti gli E2E.

---

## 5. Cosa è andato male (tecnico)

| Problema | Cosa è successo | Come evitarlo |
|---|---|---|
| Worktree da un commit vecchio (prototipo) | I worktree degli agenti partivano dal primo commit del repository [verificato] | L'orchestratore crea il worktree da `main` aggiornato e l'agente controlla `git log -1` |
| Cache del frontend non invalidata | Dopo una modifica, lista e piano mostravano dati vecchi per 30 s; trovato solo dall'E2E reale [verificato] | Ogni mutazione invalida tutte le query che ne dipendono (un helper unico); E2E con navigazione lato client (`page.goto` ricarica e nasconde il bug) |
| Dati vecchi mostrati come attuali durante il ricaricamento (v2, T13 e T24) | Durante il refetch la pagina mostrava per un momento lo stato precedente come se fosse aggiornato [verificato] | Mostrare "Aggiornamento…" quando i dati sono in ricaricamento e lo stato visibile dipende dall'ultima modifica |
| Niente migrazioni (prototipo) | `ALTER TABLE` artigianale all'avvio [verificato] | Alembic dal primo task del DB |
| Trigger FTS5 contro le migrazioni (v2, T03) | I trigger che tengono aggiornata la ricerca impedivano alle migrazioni successive di modificare le tabelle delle ricette (Alembic in batch mode ricrea la tabella) [verificato] | Sospendere i trigger durante le migrazioni (helper dedicato) o ricrearli in ogni migrazione che tocca quelle tabelle |
| Due task scrivono la stessa cosa (v2, T01 e T07) | Entrambi hanno scritto il servizio della SPA: conflitti su 8 file e una seconda verifica [verificato] | Nel brief, dire chi possiede ogni modulo condiviso |
| Lista della spesa poco utile (prototipo e v2) | "q.b.", "rosmarino 2 pz", "basilico 15 g" non sono cose che si comprano [verificato]; la v2 ha risolto con unità d'acquisto e sezioni, ma con un flusso manuale (genera / rigenera) | Lista basata su cosa si compra, quantità solo indicative, aggiornata da sola |
| Settimana calcolata in UTC (prototipo) | La "settimana corrente" calcolata sul server in UTC [verificato] | Il client passa sempre la data; `TZ` configurabile nel container |
| Numeri delle foto nei passaggi importati | GialloZafferano: "...nell'olio caldo 5 ." e "cipolla 1 , sedano 2 e carota" [verificato] | Togliere `span.num-step` dall'HTML; altrove solo il caso sicuro a fine frase (§6.3) |
| Permessi dell'ambiente | Scrittura di `.env*` e di `.github/workflows/ci.yml` negata agli agenti; `curl` negato [verificato] | Non aggirare: il testo va nella descrizione della PR e il file lo crea il proprietario |
| Porte occupate | 8080 e 5173 usate da altri servizi sulla macchina [verificato] | Tutte le porte da variabile d'ambiente; un blocco di porte per ogni subagent (§7) |
| E2E che si pestano i dati | Gli E2E condividono un solo DB: due spec che usavano le stesse settimane del piano si rompevano a vicenda [verificato] | Ogni spec usa dati suoi (settimane, nomi) dichiarati in un registro; oppure un DB per spec |
| Suite lenta sotto carico | Con 5 agenti che lanciano le suite insieme, un giro di `make lint test e2e` passa da circa 10 a 20–30 minuti; Vitest dà "Timeout waiting for worker" [verificato] | Meno suite complete in parallelo; rilanciare solo la parte fallita; tenere la suite piccola (§7) |
| Cartella `.hypothesis` condivisa | Prima di ogni giro di test andava cancellata `backend/.hypothesis/` per avere esecuzioni ripetibili tra worktree [verificato come pratica; il motivo esatto è un'ipotesi] | Metterla in `.gitignore` e cancellarla nel target `make test` |
| File indesiderati nei commit (prototipo) | `__pycache__` e il gitlink di un worktree in staging con `git add -A` [verificato] | `.gitignore` fin dallo scaffold; niente `git add -A` dalla radice |
| Documento di stato troncato (prototipo) | Uno script ha troncato `docs/STATO.md` [verificato] | Sostituzioni mirate e controllo del diff prima del commit |

---

## 6. Lezioni di dominio (ancora valide per la v3)

### 6.1 Parser delle righe-ingrediente (it/en)
- **Formati gestiti** [verificato su centinaia di righe di fixture]: interi, decimali con virgola, frazioni (`1/2`, `1 1/2`, `½`, `1½`), intervalli (`2-3` → limite superiore, nota "2-3"), parole (`un`, `mezzo`, `un paio di`, `una dozzina`), unità prima del numero (`gr 200 farina`), quantità in coda (`Farina 00: 200 g`, `Zucchero 100 g`), peso tra parentesi che vince sui pezzi (`1 (400g) can tomatoes` → 400 g), `q.b./qb/quanto basta/to taste/a piacere` → nessuna quantità + nota "q.b.", opzionali (`facoltativo/a/i/e`, `opzionale`, `optional`, `if desired`), unità senza numero (`pizzico di sale`, `spicchio d'aglio` → 1), numero nudo → pezzi.
- **Unità**: g, kg, ml, cl (×10), dl (×100), l, cucchiaio/cucchiaino (raso/colmo ignorati), pizzico, spicchio, mazzetto/ciuffo, costa, pezzo/fetta/foglia/vasetto/lattina/barattolo/confezione/bustina → pezzi; tazza 240 ml, bicchiere 200 ml, cup 240 ml, oz 28,35 g, lb 453,6 g.
- **Casi reali che contano anche senza sicurezza alimentare** (servono a far coincidere ricette, spesa e dispensa) [verificato]:
  - `1 noce di burro` → burro, non noci (`noce` è un'unità solo in "noce di burro/margarina/strutto"); `noce moscata q.b.` → noce moscata;
  - `pesce` non va singolarizzato in `pesca`; `chili` = kg solo prima di "di/d'" (`1 chili pepper` = 1 peperoncino);
  - `200 g di farina 00`: "00" è un descrittore; `Parmigiano Reggiano DOP`: DOP/IGP/DOC/DOCG sono descrittori;
  - `350 g Brodo vegetale` mappato sul **dado** diventava "350 g di dado" in lista: il brodo liquido è una voce distinta dal dado;
  - `burro di arachidi` non è `burro`, `latte di mandorla` non è `latte`: per la dispensa sono prodotti diversi.
- **La v2 era prudente per sicurezza** (nel dubbio non mappare, nessun fuzzy se nella riga compare un termine del catalogo, una riga con due ingredienti resta non mappata). **La v3 può essere tollerante**: una riga mappata male sbaglia al massimo una voce della spesa, e una riga non riconosciuta va in lista con il testo originale. Restano utili il fuzzy matching sui refusi (`mozarella`, `spagetti`, `parmiggiano`) e la frase più lunga del catalogo.
- **Sezioni**: `## Nome` è sempre un'intestazione; negli ingredienti una riga che finisce con `:` è un'intestazione se inizia con `Per `/`For ` o è una parola di sezione nota (`Impasto`, `Ripieno`, `Condimento`, `Salsa`, `Crema`…); `Farina 00: 200 g` resta un ingrediente. Nei passaggi basta il `:` finale [verificato].

### 6.2 Unità, aggregazione e lista della spesa
- Scalatura: quantità × porzioni del pasto / porzioni della ricetta [verificato].
- Normalizzazione: kg→g, l→ml, cucchiaio→15 ml, cucchiaino→5 ml; ml↔g con la densità dell'ingrediente; pezzi convertiti in grammi solo se il peso al pezzo è noto; unità incompatibili → righe separate [verificato].
- Arrotondamento **per eccesso sui totali**, non per riga (< 10 → 1; < 100 → 5; < 1000 → 10; ≥ 1000 → 50 g/ml; pezzi all'intero superiore), con una tolleranza contro il rumore dei float [verificato].
- **Unità d'acquisto** (v2, T24): le erbe si comprano a mazzetti, l'aglio a teste, le uova a confezioni: "basilico 15 g + 10 g → 1 mazzetto", "rosmarino 2 rametti → 1 mazzetto" [verificato]. È la base delle "quantità indicative" della v3.
- **Righe "q.b."** e "un pizzico": nessuno le compra; vanno trattate come "da controllare se c'è", non come quantità da comprare [verificato].
- **Scalatura per tipo d'ingrediente** (approvata dal proprietario nella v2): lineare; a pezzi con arrotondamento per eccesso; q.b. invariato; meno che lineare per spezie e lievito (fattore^0,7); fissa (1 foglia d'alloro). Arrotondamenti leggibili (337 g → 340 g; 2,6 cucchiai → 2½) [verificato].
- **Dispensa di base** (v2, T28): prodotti "sempre in casa" esclusi dalla lista finché non vengono segnati finiti. Funziona, ma il modello "ho / finito" non dice **quando** qualcosa finisce: il proprietario l'ha scartato per la stima (§2) [verificato].

### 6.3 Import da link
- `recipe-scrapers` in "wild mode" (schema.org, anche siti non supportati) [verificato su GialloZafferano, BBC Good Food e fixture scritte a mano].
- **Problemi reali** [verificato]: numeri delle foto nel testo (GZ); sezioni assenti dai dati strutturati ma presenti come intestazioni HTML; `HowToSection` emesse come falsi passaggi; tag rumorosi ("ricette", "cucina", nome dell'autore); solo il tempo totale su alcuni siti; porzioni in testo libero ("4 porzioni", "Serves 6" → primo intero); duplicati da confrontare sull'URL normalizzato.
- **Sezioni**: prima i gruppi di ingredienti del sito (se ≥ 2 con nome); poi le intestazioni HTML, accettate solo se il numero di elementi coincide con quello estratto, ci sono ≥ 2 sezioni e nessuna riga resta senza sezione dopo una che ce l'ha; altrimenti la ricetta resta piatta [verificato].
- **Numeri delle foto**: su GZ si tolgono gli `span.num-step` dall'HTML; altrove solo il numero isolato prima di un punto a fine frase. Con la sola regex a metà frase non si distingue un numero di foto da una quantità [verificato].
- **La v2 ha aggiunto molti controlli contro il testo nascosto** (microdata diverso dal testo visibile, righe dentro `<template>`, `<dialog>` chiusi, commenti CSS): servivano solo a non far sparire un allergene. Senza sicurezza alimentare sono eccessivi [verificato: 4 cicli di verifica tra T14, FIX-4 e FIX-6].
- Errore d'import → codice `import_failed` → la UI propone "scrivi la ricetta a mano"; URL non http(s) → `invalid_url` [verificato].
- Fixture: pagine HTML **scritte a mano** che imitano la struttura dei siti; mai pagine scaricate [verificato che basta].

### 6.4 Piano, avanzi, proposte
- **Avanzi** [verificato]: solo da un pasto precedente con una ricetta, entro i giorni di conservazione (cena dello stesso giorno = 0 giorni), se le porzioni avanzate bastano (porzioni − persone − porzioni già usate da altri avanzi); niente avanzi di avanzi. Se il pasto d'origine cambia ricetta, gli avanzi collegati vanno segnalati, non svuotati in silenzio.
- **Porzioni di default = numero di persone** al pasto [verificato].
- **Generatore a regole**: pesi di partenza collaudati nel prototipo e nella v2 [verificato]:

| Segnale | Peso |
|---|---|
| Preferita | +2 |
| Valutazione media | +(media − 3) |
| Ogni 👍 / ogni 👎 | +0,5 / −2 |
| Ultima volta 👎 | −3 in più |
| "Troppo complicata" nei feriali | −2 per voto (−3 se l'ultima volta) |
| "Troppo complicata" nel weekend | −0,5 per voto |
| Cucinata negli ultimi 7 giorni | −3 |
| Non cucinata da ≥ 21 giorni | +1 |
| Mai cucinata | +0,5 |
| Già usata nella settimana | −5 per uso (penalità, non divieto) |
| Rumore deterministico | [0, 0,5) con seed per slot |

  Con questi pesi la ricetta 👍 5★ veniva scelta 10 volte su 5 generazioni e quella 👎 "troppo complicata" mai [verificato]. Vincolo morbido: nei feriali tempo totale ≤ 45 minuti, rilasciato se nessuna ricetta lo rispetta [verificato].
- **Errori corretti** [verificato]: riempire giorni passati (si propone solo da oggi in avanti); mostrare penalità come motivo; "rigenera" senza seed casuale che alterna le prime due scelte.
- **Domanda ancora aperta**: con un ricettario piccolo e senza storico tutti i motivi sono "mai provata". La v3 aggiunge voglie, ricette da provare e ingredienti da usare, che danno segnali anche senza storico [ipotesi].

### 6.5 Modalità cottura
- Costruita **solo nel prototipo**, in versione minima; nella v2 il task non è mai partito [verificato].
- Cosa funzionava [verificato in Chromium emulato]: schermo intero, un passaggio per schermata, avanzamento per sezione ("Besciamella · 2/2 — 12/19"), swipe/frecce, ingredienti citati nel passaggio, timer ricavati dal testo ("cuocete 10 minuti"; più timer insieme, suono WebAudio + vibrazione), Wake Lock.
- Mai provato: timer in background su iOS, Wake Lock su Safari, abbinamento "tuorli" ↔ uova [ipotesi da verificare].
- Nella v2 esiste un modulo frontend che riconosce durate e temperature nel testo dei passaggi (`riuso/`), base per i timer.

---

## 7. La modalità autonoma della v2: com'è andata

**Organizzazione** [verificato]: un orchestratore (sceglie i task, lancia agenti e verificatori, fa i merge, tiene `docs/STATO.md`), un agente per task in un worktree separato, un verificatore **nuovo e indipendente per ogni task** con test avversari obbligatori sui task di sicurezza alimentare, al massimo 3 verifiche per task, al massimo 5 subagent insieme.

**Numeri** [verificato da `docs/STATO.md` e dalla cronologia git]
- 36 ore di orologio, 519 commit, 37 merge su `main`, 1 revert (il merge di un task annullato perché una proprietà Hypothesis aveva trovato un bug in un altro).
- 26 task del piano su 46 mergiati, più 4 task per applicare decisioni del proprietario e 6 correzioni (FIX); 7 task rimandati dal proprietario.
- Circa 62 verifiche, di cui circa 25 FAIL. **Circa 20 FAIL su 25 riguardavano la sicurezza alimentare** (catalogo, parser, import, mappatura, lista della spesa, traduzione).
- **Tre task sono arrivati al terzo FAIL**: il catalogo (T05), l'import da link (T14) e la traduzione (T43). In tutti e tre ogni verificatore trovava "un altro caso" ("amaretto" che porta al liquore senza mandorle; "burro &lt;!-- di arachidi --&gt;" che diventa "burro"; "basil/peanuts"). Due sono ripartiti con un nuovo ciclo su decisione del proprietario, il terzo è stato rimandato.
- Tempo dal lancio dell'agente al merge: mediana circa 1,5 ore, media circa 4 ore; da 20 minuti (PASS alla prima verifica) a 14 ore (tre verifiche, notte, limite di utilizzo).
- Suite finale: 4454 pytest (circa 7 minuti), 377 Vitest, 134 E2E (circa 5 minuti); una quarantina di file di test avversari dei verificatori.

**Cosa ha funzionato** [verificato]
- **Verificatore indipendente**: ha trovato bug veri che l'agente non vedeva (un tipo non serializzabile nello scaffold, trigger FTS contro le migrazioni, dati vecchi mostrati durante il ricaricamento, un a capo nel testo di una riga). Vale la pena tenerlo, ma non per ogni task.
- **Contratti in `docs/API.md` prima del lavoro parallelo**: UI e backend dello stesso task o di task paralleli si sono integrati quasi senza attrito.
- **Fonte di verità sul disco** (`docs/STATO.md` + branch `task/*`): la ripresa dopo una compattazione del contesto o un'interruzione è sempre andata a buon fine.
- **Un blocco di porte per subagent** (`18s00–18s04`, s = 1…5) e worktree in una cartella ignorata da git: nessuna collisione tra agenti paralleli.
- **Controlli su `main` dopo ogni merge** (`make lint test` + `make e2e`): hanno trovato un'interazione tra due task e hanno permesso un revert pulito.
- **Conflitti solo sui documenti di stato** (`docs/STATO.md`, `docs/DECISIONI.md`), mai sul codice, grazie a router, route e traduzioni per feature.
- **Report degli agenti con "cosa NON ho verificato"**: i più utili.

**Cosa non ha funzionato** [verificato]
- **Verifica avversaria su domini con infiniti casi limite**: ogni giro costava 1–2 ore e trovava un altro caso raro. Serve un criterio di stop deciso prima ("i casi residui vanno in un elenco per il proprietario e non bloccano").
- **FAIL formali**: un task è stato bocciato solo perché mancavano gli screenshot nella PR. Un FAIL deve riguardare il comportamento, non la forma.
- **Decisioni di prodotto a cascata**: §0 della v2 è passata da 14 a 45 decisioni; molte nascevano da casi limite della sicurezza e il proprietario le ha dovute rivedere una per una.
- **Agenti fermati dal limite di utilizzo**: due agenti si sono interrotti per il limite di 5 ore; per uno l'orchestratore ha creduto per circa 14 ore che fosse ancora al lavoro. Prima di dire che un agente è attivo, controllare la data dell'ultima attività del suo transcript.
- **Suite di test cresciuta troppo**: migliaia di test, molti avversari, con tempi che rallentano ogni ciclo, soprattutto con 5 agenti in parallelo.
- **Documenti di PR per ogni task** (`docs/pr/<ID>.md` con screenshot): utili al verificatore, ma un costo fisso per ogni task piccolo [ipotesi].

**Cosa cambia per la v3** (scelta del proprietario): l'agente consegna con i test verdi, l'orchestratore fa il merge se i test passano sul branch e su `main`, e **un solo verificatore alla fine di ogni ondata** controlla insieme tutti i task dell'ondata. I problemi diventano task `FIX-<n>` da fare prima dell'ondata successiva.

---

## 8. Trappole

- Non aggiungere funzioni "perché potrebbero servire": ogni campo, pulsante o stato deve servire a un flusso dell'intervista (§2).
- Non chiedere qualcosa a ogni pasto e non rendere obbligatorio un passaggio: il proprietario se ne dimenticherà e l'app deve reggere lo stesso.
- Non far stimare alla dispensa più di quanto è sicuro: nel dubbio stimare meno; non decidere mai in silenzio che qualcosa è finito.
- Non aggiungere pulsanti "genera" o "aggiorna" per ricalcolare ciò che l'app può ricalcolare da sola.
- Non far invalidare a una mutazione solo le "sue" query: piano, spesa, dispensa e home dipendono l'una dall'altra.
- Non verificare le regressioni di cache con `page.goto` negli E2E: ricarica e azzera la cache.
- Non fidarsi del testo dei passaggi importati: può contenere numeri di foto.
- Non mappare "brodo vegetale" sul dado: in lista diventa "350 g di dado".
- Non mettere in lista le righe "q.b." come quantità da comprare.
- Non proporre ricette per giorni già passati; non mostrare penalità come motivo di una proposta.
- Non usare `create_all`: Alembic dal primo giorno.
- Non calcolare "oggi" o "la settimana corrente" sul server.
- Non cablare porte nei test o negli script.
- Non scaricare pagine di siti reali come fixture.
- Non fare `git add -A` dalla radice con i worktree dentro il repository.
- Non aggirare un permesso negato dall'ambiente: segnalarlo.
- Non lasciare che due E2E usino gli stessi dati (stesse settimane del piano, stessi nomi).
- Non dare per attivo un agente senza controllare la sua ultima attività.
- Non far ripartire all'infinito la verifica di un dominio con casi limite: decidere prima quando un caso è "residuo".

---

## 9. Domande aperte per la v3 (stato all'11 dicembre 2026)

Il proprietario ha risposto o deciso su tutte; quelle che restano si verificano solo con l'uso reale.

1. **La stima della dispensa regge l'uso reale?** Margine iniziale (1,15), velocità della taratura e calo di fiducia nel tempo sono scelte iniziali, mai provate con acquisti veri [ipotesi]. **Da misurare nelle prime settimane d'uso**, senza funzioni dedicate nell'app.
2. **Quanti tocchi servono davvero in una settimana?** L'obiettivo è 10–15; il test di accettazione lo conta su una settimana simulata, il proprietario lo valuta sull'uso reale.
3. **Siti di ricette** → **risolta (D8)**: GialloZafferano, Cookist, Fatto in casa da Benedetta, Budget Bytes. Fixture scritte a mano per ognuno.
4. **Modalità cottura su un telefono vero** → il telefono di riferimento è **Android con Chrome (D7)**, dove Wake Lock e notifiche dei timer sono supportati. Resta da provare in cucina; `docs/CONSEGNA.md` elenca le prove manuali da fare.
5. **Codici a barre** → su **Chrome Android (D7)**; iPhone non è un obiettivo. Resta da misurare la copertura di Open Food Facts sui prodotti italiani; il codice a barre è comunque facoltativo.
6. **Bring!** → invio con un **pulsante** (D2); un errore mostra un messaggio e non tocca la lista di Mestolo. Al supermercato il proprietario usa Bring! e chiude con "Ho fatto la spesa" (D1).
7. **Prestazioni** → test in T60 con 500 ricette e un anno di eventi di dispensa (lista e home < 500 ms lato server).
8. **Modalità offline** → **tolta (D6)**: al supermercato si usa Bring!. Senza rete la lista resta visibile in sola lettura.
