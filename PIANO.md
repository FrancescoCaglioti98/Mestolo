# Mestolo — Piano di sviluppo (v3)

> Nome in codice: **Mestolo**. Questo documento dice **cosa** costruire. Le regole su **come** lavorare sono in `CLAUDE.md`.
> Ciò che è stato imparato dal prototipo e dalla v2 (casi reali, trappole, numeri) è in `LEZIONI.md`, citato come "Lezioni §N".
> I pezzi di codice salvati dalla v2 sono in `riuso/`, descritti in `riuso/INDICE.md`, citati come "riuso/NN".

## Registro delle modifiche rispetto alla v2

- **Tolti**: tutta l'AI (provider, import da testo e foto, traduzioni, scontrini, generatore AI); tutto il sistema di allergie e diete (motore delle restrizioni, compatibilità, "da verificare", conferme, persone con restrizioni, famiglie, tracce); Persone e Impostazioni come sezioni della navigazione; colazione; lucchetto e note sugli slot; pulsanti "genera" e "rigenera" della spesa; backup in-app; nutrizione.
- **Cambiati**: ospiti = solo **numero di persone** e **nomi** facoltativi; parser **tollerante**; "Riempi automaticamente" + "Rigenera" → **"Proponimi"** (bozza per tutti i pasti liberi, "Accetta tutto", "cambia"); "L'ho cucinata" → pasti **contati in silenzio** + card 👍 👎 in home; lista della spesa **automatica** con orizzonte oggi → domenica; dispensa basata su una **stima delle quantità** con margine di prudenza e taratura; un solo momento fisso, **"Controlla prima di uscire"**.
- **Nuovi**: categoria fissa + tag liberi; ricerca per ingrediente e filtri rapidi; **voglie** (ricette da provare, voglie della settimana, ingredienti da usare); "Ripeti una settimana passata"; pasto "saltato"; freschi e lunga conservazione; scorte; quantità comprate facoltative e precompilate; domande urgenti in home (al massimo 2); conteggio dei tocchi come test di accettazione.
- **Metodo**: verifica più leggera (un verificatore per ondata, non per task), niente verifica avversaria sulla sicurezza alimentare (`CLAUDE.md`).
- **Dimensione**: 27 task (contro i 46 della v2).
- **Dopo l'intervista dell'11 dicembre**: decisioni di §0 prese; modalità offline tolta (D6, niente più T42); telefono di riferimento Android (D7); siti d'import del proprietario (D8).

---

## 0. Decisioni del proprietario

Tutte le decisioni aperte sono state **prese dal proprietario l'11 dicembre 2026**. Valgono come requisiti. Ognuna sta in **un solo punto** facile da cambiare (la costante indicata).

Se durante lo sviluppo emerge una decisione di prodotto nuova, l'agente la aggiunge **in fondo** alla tabella (D9, D10…) con opzioni e raccomandazione, senza toccare le righe esistenti, e implementa la raccomandazione in un solo punto. Prima di aggiungerne una, si chiede se nasce da un caso che il proprietario vivrà davvero (Lezioni §2).

| ID | Decisione | Scelta del proprietario |
|---|---|---|
| D1 | **Segnare la spesa in blocco** | **Al supermercato il proprietario usa Bring!**. In Mestolo c'è **"Ho fatto la spesa"**: un foglio con le voci ancora da comprare, tutte selezionate; si tolgono con un tocco quelle non trovate; "Conferma" le segna comprate (stesse regole della spunta, quantità precompilate e modificabili). La spunta voce per voce resta possibile. Costante: `BULK_PURCHASE_ENABLED` (vero) |
| D2 | **Invio a Bring!** | Con un **pulsante** "Invia a Bring!" nella lista, mai automatico: l'API di Bring! non è ufficiale e un errore non deve ripetersi a ogni modifica del piano |
| D3 | **Prodotto mai visto dalla dispensa** e usato da una ricetta pianificata | Fresco → **da comprare**; lunga conservazione → **"Controlla prima di uscire"**. Punto da cambiare: `UNSEEN_RULE` in `app/domain/shopping.py` |
| D4 | **Giorni prima della scadenza** per "in scadenza" | **5 giorni, fissi** (nessuna impostazione). Costante: `EXPIRY_SOON_DAYS` |
| D5 | **Categorie delle ricette** | antipasto, primo, secondo, piatto unico, contorno, dolce, altro. Si cambiano in `RECIPE_CATEGORIES` in `app/domain/recipes.py` e nelle traduzioni |
| D6 | **Modalità offline** | **Tolta.** Al supermercato si usa Bring!, a casa c'è la rete. Mestolo è installabile sul telefono, ma non ha cache dei dati né coda di modifiche offline. Senza rete l'ultima lista caricata resta **visibile in sola lettura**, con un avviso; le modifiche si fanno solo online (§4.13) |
| D7 | **Telefono di riferimento** | **Android, Chrome.** Modalità cottura (schermo acceso, timer, notifiche), installazione e codici a barre si progettano e si provano lì; iPhone e Safari non sono obiettivi |
| D8 | **Siti d'import** | Quelli che il proprietario usa davvero: **GialloZafferano, Cookist, Fatto in casa da Benedetta, Budget Bytes**. I test d'import hanno una fixture scritta a mano per ognuno (§4.2, T12) |
| D9 | **Righe "q.b." e fiducia della dispensa** (aggiunta da T30: sale, olio e pepe compaiono "q.b." in quasi ogni ricetta) | **Decisa dal proprietario il 2026-12-11: (b), già applicata.** Opzioni: (a) come la regola 2 di §4.8 alla lettera: ogni uso senza quantità abbassa la fiducia a `low`, quindi sale, olio e pepe finiscono in "Controlla prima di uscire" quasi ogni settimana e, senza risposta, vengono comprati; (b) un uso "q.b." conta come uso (dopo 4 usi la fiducia è al massimo `medium`) ma non abbassa la fiducia a `low`: per questi prodotti valgono il tempo (regola 7), il ritmo d'acquisto e "sta finendo"; le righe con unità **non convertibile** restano come (a). (b) è coerente con §4.6 ("un olio in casa no") e con il budget di tocchi, e non alza mai la stima. Costante: `TO_TASTE_USE_LOWERS_CONFIDENCE` in `app/domain/pantry.py` (falso = b, vero = a) |
| D10 | **Riga non riconosciuta già comprata** (aggiunta da FIX-7: la dispensa non traccia le righe non riconosciute, §4.3, quindi nessun uso le abbassa; una voce spuntata una volta restava "in casa" per sempre) | **Decisa dal proprietario il 2026-12-11: (c), già applicata.** Opzioni: (a) alla lettera di §4.6: una riga non riconosciuta è **sempre da comprare** (tranne il giorno in cui è spuntata, nel carrello): semplice, ma una voce comprata lunedì per giovedì ricompare martedì e finisce in Bring! e in "Ho fatto la spesa"; (b) conta "in casa" dopo la spunta (o un "ce l'ho") **finché un pasto fatto che la usa non cade nello stesso giorno o dopo**; da lì torna **da comprare**; (c) come (b), ma da lì va in **"Controlla prima di uscire"**. (c) rispetta la regola 11 di §4.8 ("da comprare" solo con una risposta esplicita), non costa tocchi (senza risposta conta da comprare, §4.7) e permette "ce l'ho" se ne è avanzata; la voce non ricompare dopo l'acquisto e non sparisce dopo il consumo. Il pasto dello stesso giorno dell'acquisto conta come consumo (nel dubbio si controlla); una voce comprata prima della finestra di piano letta (`UNRECOGNIZED_LOOKBACK_DAYS` = 35 giorni) va in "Controlla". Costante: `UNRECOGNIZED_RULE` in `app/domain/shopping.py` (`always_buy` = a, `until_used_buy` = b, `until_used_check` = c) |
| D11 | **Ricetta modificata dopo averla cucinata** (aggiunta dall'orchestratore dopo la verifica dell'ondata 6, FIX-12: gli usi dei pasti fatti si ricalcolavano dalla ricetta attuale, quindi correggere dosi o porzioni di una ricetta già cucinata — o il riconoscimento di un ingrediente — alzava la stima della dispensa) | **Decisa dal proprietario il 2026-12-11: (a).** Opzioni: **(a)** i pasti già fatti contano con la ricetta com'era quando sono stati cucinati; le modifiche valgono solo per i pasti futuri (serve conservare le dosi dei pasti fatti al momento della modifica: una migrazione); (b) contano con la ricetta nuova solo se la stima scende, altrimenti resta la vecchia; (c) contano con la ricetta nuova (comportamento di T31, viola §4.8 "mai di più"). Da implementare in un solo punto. |
| D12 | **Freschi "vicini alla fine della durata tipica"** tra gli ingredienti da usare (aggiunta da T23: §4.4 non dice quanti giorni) | **Decisa dal proprietario il 2026-12-14: (a), già applicata.** Opzioni: **(a)** un fresco "in casa" negli ultimi **2 giorni** della durata tipica (`shelf_life_days` dall'ultimo acquisto o "ce l'ho"); passata la durata diventa "incerto" (§4.8) ed esce dagli ingredienti da usare (la dispensa lo farà controllare); (b) solo i freschi già oltre la durata tipica ("incerto"): forse non ci sono più, e resterebbero tra gli ingredienti da usare finché nessuno risponde; (c) gli ultimi `EXPIRY_SOON_DAYS` (5) giorni come per le scadenze: quasi tutta la frutta e la verdura (durata 1–5 giorni) sarebbe "da usare" dal giorno dell'acquisto, e il segnale non distinguerebbe più nulla. (a) è la lettura letterale di §4.4 ("in casa vicini alla fine") e non chiede tocchi. Costante: `FRESH_NEAR_END_DAYS` in `app/domain/pantry.py` |
| D13 | **Porzioni cambiate in modalità cottura cucinando un pasto del piano** (aggiunta da T52: §4.3 chiama il selettore della modalità cottura "solo visualizzazione", ma la dispensa scala le porzioni del pasto; con un ospite in più all'ultimo momento si cucina per 3 un pasto pianificato per 2) | **Decisa dal proprietario il 2026-12-14: (b), già applicata.** Opzioni: (a) solo visualizzazione: il pasto resta con le sue porzioni, e la dispensa scala la dose pianificata anche se se n'è cucinata di più (stima più alta del vero); **(b)** alla fine della cottura le porzioni cucinate diventano le porzioni del pasto: la dispensa conta ciò che si è cucinato, gli avanzi collegati si ricalcolano (se non bastano più vengono segnalati, mai svuotati); (c) come (b) ma solo se aumentano (la stima non sale mai rispetto al piano, ma una porzione in meno resta contata). (b) è la lettura di §4.10 ("ingredienti scalati alle porzioni") e di §4.8 (gli usi sono la dose scalata alle porzioni del pasto), non costa tocchi e vale come per un "Cucina ora" fuori piano, che registra le porzioni cucinate. Costante: `COOKED_PORTIONS_RULE` in `app/domain/cooking.py` (`keep` = a, `cooked` = b, `if_more` = c) |
| D14 | **Categorie che Proponimi propone come pasto** (aggiunta dall'orchestratore dopo T53: `app/domain/proposals.py` non guardava la categoria D5, quindi con i dati di esempio proponeva un tiramisù o un contorno come pranzo) | **Decisa dal proprietario il 2026-12-14: (a).** Opzioni: **(a)** Proponimi propone solo **primo, secondo, piatto unico e altro**; antipasto, contorno e dolce restano assegnabili a mano (scheda dello slot, "Aggiungi al piano"); (b) come (a), ma una ricetta di quelle categorie si propone se la chiede una voglia esplicita o se è "da provare"; (c) nessuna esclusione, si scarta con "Cambia" (costa tocchi). Si cambia in un solo punto: l'insieme delle categorie proponibili in `app/domain/proposals.py` (FIX-15) |
| D15 | **"Abbastanza" su una scorta con il ritmo d'acquisto superato** (aggiunta dall'orchestratore dopo la verifica dell'ondata 9: il ritmo si misura solo dall'ultimo acquisto, quindi la home riproponeva la stessa domanda ogni giorno fino all'acquisto successivo, anche dopo "Abbastanza") | **Decisa dal proprietario il 2026-12-14: (b).** Opzioni: (a) "Abbastanza" o "ce l'ho" fanno ripartire il ritmo dalla risposta: la domanda torna dopo un ritmo intero e la scorta esce da "Controlla"; **(b)** dopo "Abbastanza" (o "ce l'ho") la domanda su quella scorta **non torna per 7 giorni**; il ritmo continua a contare dall'ultimo acquisto, quindi la scorta resta in "Controlla prima di uscire" fino al prossimo acquisto; (c) nessun cambiamento: la domanda torna ogni giorno. Si cambia in un solo punto: la costante dei giorni di pausa in `app/domain/pantry.py` (FIX-16) |
| D16 | **"Controlla prima di uscire" con i prodotti consumati dal piano** (aggiunta dall'orchestratore dopo il collaudo finale: per §4.6 e le regole 10–11 di §4.8 ogni prodotto di lunga conservazione che i pasti contati portano a una stima insufficiente o a zero va in "Controlla", non tra le voci da comprare; con i dati di esempio la seconda settimana dava 28 voci in "Controlla" e 1 "da comprare", contro le ~5 di §5.3) | **Provvisoria (raccomandazione applicata), da confermare dal proprietario.** Opzioni: **(a)** una stima insufficiente con fiducia `high` o `medium`, ottenuta **solo da usi contati** dopo un allineamento (nessun uso sconosciuto, nessuna durata o ritmo superati), va **da comprare**: l'app sa di averlo consumato, e senza risposta sarebbe stato comprato comunque (§4.7); una stima arrivata a zero così resta `basso`, mai `finito`, e non scende a fiducia `low` per il solo fatto di essere a zero. "Controlla" resta per i dubbi veri: fiducia bassa, freschi incerti, ritmo superato, usi senza quantità, mai visti (D3). Si può sempre togliere la voce in "Ho fatto la spesa"; (b) "Controlla" tiene al massimo 5 voci (le più incerte) e le altre vanno da comprare; (c) come oggi, alla lettera di §4.6: tutto in "Controlla" (zero tocchi se non si risponde, ma la sezione non è breve e rispondere a tutto supera il budget di §5.3). (a) non alza mai la stima e non dichiara mai "finito": cambia solo la sezione in cui compare una voce che verrebbe comprata comunque. Costante: `COUNTED_SHORTAGE_RULE` in `app/domain/pantry.py` (`buy` = a, `check` = c) |
| D17 | **Prodotto consumato dai pasti contati, con in più un dubbio che può solo abbassare la stima** (aggiunta da FIX-17: D16 esclude "durata o ritmo superati"; ma con i dati di esempio, dei 28 prodotti in "Controlla" della seconda settimana 23 erano freschi comprati il lunedì con quantità, mangiati dai pasti e con la card ignorata o la durata tipica passata; e dalla terza settimana ogni prodotto comprato ogni settimana ha il ritmo d'acquisto superato proprio il giorno della spesa: con D16 alla lettera "Controlla" scendeva solo a 21–26 voci) | **Provvisoria (raccomandazione applicata), da confermare dal proprietario.** Opzioni: **(a)** una stima già insufficiente (o a zero) per i soli usi contati resta **da comprare** anche se in più è passata la durata tipica di un fresco, la card che lo usava è stata ignorata, è passata la scadenza o il ritmo d'acquisto è superato: sono dubbi che dicono solo "forse ce n'è ancora meno", e la stima dice già di comprarlo. Fa eccezione il ritmo superato di una **scorta**, che resta in "Controlla" fino al prossimo acquisto (D15). Gli usi senza quantità e i "q.b." restano in "Controlla" come dice D16. Con i dati di esempio: 6–7 voci in "Controlla" ogni settimana (contro 28–32); (b) D16 alla lettera: questi prodotti restano in "Controlla" (21–26 voci con i dati di esempio). (a) non alza mai la stima, non dichiara mai "finito" e non cambia le domande urgenti; cambia solo la sezione di una voce che senza risposta verrebbe comprata comunque. Costante: `SHORTAGE_WITH_LOWERING_DOUBT_RULE` in `app/domain/pantry.py` (`buy` = a, `check` = b; vale solo con D16 (a)) |


---

## 1. Visione

Un'app web self-hosted per l'home lab, **curata sia su telefono** (spesa e cucina) **sia su computer** (inserire ricette e pianificare), che serve a:

1. tenere un **ricettario personale** (scritto a mano o importato da link), leggibile anche quando la ricetta è complessa;
2. **pianificare pranzo e cena** della settimana, da solo o con **"Proponimi"**, che tiene conto di gusti, voglie e cose da consumare;
3. avere una **lista della spesa che si scrive da sola** a partire dal piano e da ciò che c'è in casa;
4. sapere **cosa c'è in dispensa** senza dover scrivere quantità, con una stima prudente che regge anche le dimenticanze.

**Utente**: uno solo (il proprietario). Nessun login, uso in LAN. Gli ospiti sono solo un **numero** di persone a un pasto (per porzioni e spesa) e dei **nomi** facoltativi per ricordare chi c'era: nessuna regola.

**Non sono obiettivi**: AI in qualunque forma; allergie, diete, compatibilità, filtri alimentari; autenticazione e più utenti; prezzi e budget; app native; nutrizione; scontrini.

### Principi di interfaccia (vincolanti per ogni task)

- **Meno tocchi, schermate corte, solo le opzioni che servono.** Ogni pulsante, campo o stato deve servire a un flusso di questo documento.
- **Le cose succedono da sole quando è ovvio che devono succedere**: la lista segue il piano; un pasto pianificato conta come cucinato quando la sua data passa; un prodotto spuntato entra in dispensa.
- **Nessun passaggio obbligatorio dopo un pasto.** Ogni domanda si può ignorare senza conseguenze peggiori di un "controlla" in più prima della spesa.
- **Budget di fatica**: in una settimana tipo (14 pasti, una spesa) circa **10–15 tocchi**, quasi tutti al momento della spesa (conteggio in §5.3, verificato da un test in §6).
- **Nel dubbio la dispensa stima meno, mai di più**, e non decide mai in silenzio che qualcosa è finito.

---

## 2. Scelte tecniche

| Area | Scelta | Motivo |
|---|---|---|
| Backend | Python 3.12 + FastAPI, SQLModel, **Alembic dal primo task del DB**, `uv` | Collaudati nel prototipo e nella v2 (Lezioni §4) |
| Database | SQLite (WAL) su volume `/data` | Un solo utente; backup = copiare un file |
| Catalogo ingredienti | YAML versionato nel repository, caricato e validato in memoria all'avvio; id = slug inglese | Parser, spesa e dispensa si testano senza DB (Lezioni §4) |
| Frontend | React 18 + TypeScript strict + Vite, Tailwind, Radix dove serve, TanStack Query, React Router, `react-i18next` | Collaudati (riuso/04) |
| Installazione | Manifest e service worker minimo (`vite-plugin-pwa`), solo per installare l'app su Android e mostrare le notifiche dei timer; nessuna cache dei dati, nessuna coda offline | D6: al supermercato si usa Bring! |
| i18n | UI it/en; il server restituisce codici + parametri, mai frasi | Lezioni §4 |
| Import ricette | `recipe-scrapers` (wild mode) + recupero delle sezioni e pulizia dall'HTML | riuso/05, Lezioni §6.3 |
| Codici a barre | `@zxing/browser` (o `BarcodeDetector`, nativo su Chrome Android, con `@zxing/browser` come ripiego) + Open Food Facts (nome e formato) | D7: telefono Android; OFF è gratuita |
| Telefono di riferimento | **Android, Chrome** (D7) | Profilo Playwright mobile con user agent Android; prove manuali indicate in `docs/CONSEGNA.md` |
| Bring! | Libreria non ufficiale `bring-api`, solo invio | Nessuna API pubblica: opzionale e tollerante ai guasti |
| Deploy | Un'unica immagine Docker (FastAPI serve anche la SPA), `docker-compose.yml`, amd64 + arm64 | riuso/01 |
| Test | pytest + **Hypothesis**, Vitest + Testing Library, **Playwright** (mobile 390×844 + desktop 1440×900) | I test sono la rete di sicurezza del lavoro autonomo |
| Qualità | ruff + mypy (`--strict` su `app/domain/`), eslint + tsc | |

**Versioni**: si parte da quelle fissate in `riuso/02` (`backend/pyproject.toml`, `uv.lock`) e `riuso/04` (`frontend/package.json`, `package-lock.json`), che hanno funzionato insieme: Python 3.12, fastapi 0.166.0, sqlmodel 0.0.50, alembic 1.20.1, pytest 9.2.0, hypothesis 6.170.36, ruff 0.17.6, mypy 2.4.1; React 18.3.1, Vite 8.4.2, TypeScript 6.0.3 (typescript-eslint 8.75 non supporta TS ≥ 6.1), TanStack Query 5.108.7, Vitest 5.1.2, jsdom 29.1.1, Playwright 1.65.2, Tailwind 3.4.19; Node 22. Le librerie nuove (vite-plugin-pwa, `@zxing/browser`, `bring-api`) all'ultima versione stabile compatibile, fissata.

### Architettura

- **Backend**: ogni modulo in `app/api/` che espone un `router` viene montato da solo sotto `/api`. Le operazioni di avvio sono **hook ordinati** (`@startup_hook(priority=…)`): migrazioni = 10, carica e valida il catalogo = 20, ri-analisi delle righe se cambiano catalogo o parser = 25.
- **Logica di dominio** in `app/domain/`, funzioni pure senza I/O, con tipi in dataclass immutabili. Servizi (`app/services/`) e router sottili. In particolare sono funzioni pure: parser, porzioni, spesa, **stima della dispensa**, Proponimi, avanzi, card dei pasti, domande urgenti.
- **Frontend**: una cartella per feature (`src/features/<feature>/`) con route, tipi e namespace di traduzione propri, caricati in automatico.
- **Chiavi di TanStack Query** gerarchiche con il prefisso della feature, definite in `src/lib/queryKeys.ts`, con un helper **`invalidateKitchen(queryClient)`** che invalida `plan`, `shopping`, `pantry`, `today` e `recipes`: lo chiama **ogni** mutazione che cambia piano, ricette, dispensa, lista o card (piano, spesa, dispensa e home dipendono l'una dall'altra).
- **Calcoli fatti una volta sola, sul server**: porzioni, lista della spesa, stima della dispensa, proposte. Il client mostra. Eccezione: le derivazioni di sola visualizzazione dal testo dei passaggi (durate, temperature) stanno in `src/lib/recipeText.ts` (riuso/07).
- **"Oggi" lo decide il client** e lo passa all'API (`?today=2026-12-14`); mai `date.today()` del server per decidere cosa mostrare, cosa contare come cucinato o cosa mettere in lista. Il container ha `TZ` configurabile (default `Europe/Rome`). Settimana = lunedì–domenica; feriali = lunedì–venerdì.
- Porte e indirizzi sempre da variabili d'ambiente (§7).

### Struttura del repository

```
mestolo/
├── CLAUDE.md  PIANO.md  LEZIONI.md
├── riuso/                    # pezzi salvati dalla v2 (INDICE.md); si legge, non si importa
├── docs/                     # STATO.md, DECISIONI.md, API.md, design.md, BLOCCATI.md, CONSEGNA.md
├── backend/
│   ├── pyproject.toml  uv.lock  alembic.ini  alembic/
│   ├── app/
│   │   ├── main.py  config.py  db.py  lifecycle.py  migrations.py  spa.py
│   │   ├── models/           # tabelle
│   │   ├── domain/           # logica pura: parser, porzioni, spesa, dispensa, proposte, avanzi, card
│   │   ├── services/         # import, OFF, Bring!, composizione dei dati per il dominio
│   │   ├── api/              # router (scoperti automaticamente)
│   │   ├── hooks/            # hook di avvio
│   │   └── seed/             # catalogo ingredienti (YAML), dati di esempio
│   └── tests/                # fixtures/ con pagine HTML d'import, righe del parser, risposte OFF
├── frontend/
│   ├── src/{app,components/ui,features,lib,locales/{it,en}}
│   └── e2e/
├── scripts/                  # flow_check, dev, e2e_server, ci_container
├── Dockerfile  docker-compose.yml  docker/  .env.example  Makefile
```

---

## 3. Modello dei dati

Nomi in inglese, testi della UI tradotti. Liste in colonne JSON con mutazione tracciata; datetime sempre con timezone; date come `date`.

**Catalogo (YAML, `app/seed/ingredients.yaml`)** — voce `ingredient`:
- `id` (slug), `name_it`, `name_en`, `synonyms_it[]`, `synonyms_en[]`;
- `aisle` (reparto predefinito), `default_unit` (`g`, `ml`, `piece`);
- `density_g_per_ml?`, `piece_weight_g?`;
- `scale_type` (`linear|piece|to_taste|sublinear|fixed`, §4.3);
- `purchase_unit?` (`bunch`, `head`, `piece`, `pack`), `purchase_unit_g?`, `package_size?` (pezzi per confezione, es. uova 6);
- **`kind`** (`fresh|long_life`): proposto dal catalogo, cambiabile dall'utente per la sua dispensa;
- **`shelf_life_days`**: durata tipica in casa (per i freschi: dopo questa durata un fresco diventa "incerto");
- **`usual_package?`**: formato abituale (`{amount, unit}`, es. riso 1000 g, pasta 500 g, latte 1000 ml), usato quando si spunta un prodotto a lunga conservazione senza indicare la quantità;
- **`stock_candidate`** (bool): proposto come scorta (sale, olio, pasta, riso, caffè…).
- Validazione all'avvio (l'app non parte se fallisce): campi e valori ammessi, sinonimi unici dopo la normalizzazione, `purchase_unit_g` solo con `purchase_unit`, `kind` e `shelf_life_days` presenti su ogni voce.
- Reparti di partenza: `produce`, `bakery`, `meat`, `fish`, `dairy`, `deli`, `frozen`, `pantry`, `spices`, `drinks`, `household`, `other`.

**Ricette**
- `recipe` — `title`, `category` (D5), `tags[]` (liberi), `servings`, `prep_min?`, `cook_min?`, `difficulty?` (`easy|medium|hard`), `notes`, `photo?`, `source_url?`, `source_url_normalized?`, `is_favorite`, `to_try` (+ `to_try_since?`), `leftover_days` (default 2), `language`, timestamp.
- `recipe_ingredient` — `recipe_id`, `position`, `group` (sezione), `raw_text`, `quantity?`, `unit?`, `ingredient_id?` (null = non riconosciuto), `mapping_source` (`parser|user`), `note`, `optional`.
- `recipe_step` — `recipe_id`, `position`, `group`, `text`.
- `rating` — `recipe_id`, `slot_id?`, `date`, `verdict` (`liked|disliked`), `stars?` (1–5), `effort?` (`easy|right|too_complex`), `notes?`, `make_again?`.
- `ingredient_alias` — testo normalizzato → `ingredient_id` (quando l'utente corregge il riconoscimento di una riga, §4.3).

**Piano**
- `meal_slot` — `date`, `meal` (`lunch|dinner`), `kind` (`empty|recipe|leftover|free|out`), `recipe_id?`, `leftover_of_slot_id?`, `people` (persone a tavola; default = impostazione `household_size`), `guest_names[]`, `servings` (porzioni da cucinare; default = `people`), `skipped` (bool), `cooked_at?` (solo se cucinato con la modalità cottura), `draft_recipe_id?` e `draft_reasons[]` (proposta di "Proponimi" non ancora accettata), `draft_rejected[]` (ricette scartate con "cambia" nel giro in corso). Le 14 righe di una settimana esistono sempre (create alla lettura).
- **Pasto "fatto"**: uno slot `recipe` non `skipped` la cui data è precedente a "oggi" del client, oppure con `cooked_at`. È un'informazione **derivata**, non salvata: segnare "saltato" dopo corregge tutto (statistiche, dispensa) senza eventi da annullare.
- `week_wishes` — `week_start`, `tags[]`, `words[]`, `ingredients_to_use[]` (id del catalogo o testo).
- `meal_card` — `slot_id`, `answered_at?`, `dismissed_at?`: stato della card in home (§4.9). Una card senza risposta scade 2 giorni dopo il pasto.

**Spesa**
- `shopping_manual_item` — `label`, `ingredient_id?`, `aisle`, `created_at`, `done_at?`.
- `shopping_cart` — `item_key`, `date`, `pantry_event_id?`: voci spuntate oggi, mostrate barrate in fondo ("Nel carrello") fino a fine giornata, con annulla.
- `aisle` — reparti con `position` (ordine scelto dall'utente).
- `aisle_override` — `item_key` → `aisle`: una voce spostata di reparto resta lì.

**Dispensa**
- `pantry_product` — `item_key` (`ingredient_id` o etichetta normalizzata), `kind` (`fresh|long_life`, dal catalogo, cambiabile), `is_stock` (scorta), `stock_state` (`ok|running_low|finished`), `margin` (default 1,15), `expires_on?`, `unit` (`g|ml|piece`).
- `pantry_event` — `item_key`, `type` (`purchase|have|to_buy|finished|running_low|enough|manual_set|fresh_finished|fresh_uncertain`), `amount?` (nell'unità del prodotto), `at` (datetime), `source` (`list|bulk|barcode|manual|card|check|question`). Lo **stato della dispensa si calcola dagli eventi** più gli usi derivati dal piano (§4.8): niente quantità salvate da tenere allineate a mano.
- `product` — cache di Open Food Facts: `barcode`, `name`, `package_amount?`, `package_unit?`, `ingredient_id?`, `fetched_at`.

**Impostazioni** (`setting` chiave/valore): `household_size` (default 1), `language`, `bring_list?`. Le credenziali di Bring! solo in variabili d'ambiente.

---

## 4. Funzioni in dettaglio

### 4.1 Ricettario
- **Lista** con ricerca **per nome** e **per ingrediente** ("zucchine" → ogni ricetta con una riga mappata su `zucchini` o con "zucchin" nel testo; SQLite FTS5 su titolo, tag, testo delle righe e nomi/sinonimi del catalogo delle righe mappate) e **filtri rapidi** a chip: preferite, da provare, veloci (tempo totale ≤ `QUICK_MINUTES` = 30), mai cucinate, categoria.
- **Scheda ricetta**, in alto e senza scorrere (390×844): foto, titolo, tempo totale, porzioni, difficoltà e le **azioni rapide** *Aggiungi al piano*, *Cucina ora*, *Preferita* (più *Da provare* nel menu). Sotto: ingredienti con selettore porzioni (§4.3), passaggi a sezioni (blocchi richiudibili, numerazione che riparte in ogni sezione, durate e temperature in evidenza), note, storico delle valutazioni (volte cucinata, ultima volta, 👍/👎, stelle).
- **Editor** (curato su computer, usabile su telefono): titolo, categoria, tag (chip con suggerimenti dai tag esistenti), porzioni, tempi, difficoltà, foto; ingredienti e passaggi si **incollano come testo** con anteprima live del riconoscimento (riga per riga: quantità, unità, ingrediente riconosciuto o "non riconosciuto"). Intestazioni di sezione: `## Nome` sempre; negli ingredienti una riga che finisce con `:` se inizia con `Per `/`For ` o è una parola di sezione nota; nei passaggi basta il `:` (Lezioni §6.1). Round-trip testo ↔ struttura senza perdite (riuso/06).
- **Ricette da provare**: un flag sulla ricetta (azione nella scheda, filtro nella lista); hanno priorità in Proponimi finché non vengono cucinate.
- Eliminare una ricetta: conferma prima; se è nel piano futuro, i pasti tornano vuoti (segnalato nella conferma).

### 4.2 Import da link
- Si incolla un URL → anteprima nell'editor (si salva solo dopo) con: ingredienti e passaggi **a sezioni**, pulizia dei numeri delle foto, tag ripuliti, porzioni e tempi, immagine scaricata, avviso di duplicato sull'URL normalizzato. Errore → "scrivi la ricetta a mano" con l'editor vuoto.
- Riprende **riuso/05** togliendo i controlli contro il testo nascosto, che servivano solo alla sicurezza alimentare (Lezioni §6.3).
- Fixture: pagine HTML scritte a mano (riuso/05 ne ha 7), mai pagine scaricate.

### 4.3 Riconoscimento degli ingredienti e porzioni
- **Parser tollerante** (`app/domain/ingredient_parser.py`): la parte di quantità, unità, frazioni, intervalli, q.b., facoltativi e sezioni si riprende da **riuso/06** (righe indicate nell'indice); la parte che **mappa** il nome si riscrive semplice: alias dell'utente → frase più lunga del catalogo nel nome → frase più lunga nella riga → fuzzy (difflib, soglia 0,85, nomi ≥ 5 caratteri) → non riconosciuto. Le parole in più sono descrittori. Restano i casi reali di Lezioni §6.1 che cambiano il prodotto (`noce di burro`, `brodo vegetale` ≠ dado, `burro di arachidi` ≠ burro, `latte di mandorla` ≠ latte, `pesce` ≠ `pesca`, `chili`).
- **Riga non riconosciuta**: si salva con `ingredient_id = null`; in lista va con il **testo originale** (senza quantità e unità se il parser le ha lette); in dispensa non si traccia.
- **Correzione**: nell'editor, toccando l'ingrediente riconosciuto di una riga si sceglie un'altra voce del catalogo (ricerca) o "nessuno"; la scelta diventa un alias usato da tutte le ricette con lo stesso testo.
- **Porzioni** (`app/domain/scaling.py`, da riuso/07): una sola funzione di scalatura per tipo d'ingrediente (lineare, a pezzi per eccesso, q.b. invariato, meno che lineare per spezie e lievito, fissa), arrotondamenti leggibili (337 g → 340 g; 2,6 cucchiai → 2½), esposta dall'API (`GET /api/recipes/{id}?servings=N`). Selettore "− N +" sulla scheda e in modalità cottura (solo visualizzazione). Nota "le quantità nei passaggi sono per N porzioni" quando il fattore ≠ 1.

### 4.4 Voglie
Orientano Proponimi; si impostano dalla pagina Piano (riga "Voglie della settimana", richiudibile) e non sono mai obbligatorie.
- **Ricette da provare**: §4.1.
- **Voglie della settimana**: chip tra i propri tag **oppure** parole libere ("pesce, qualcosa al forno"), cercate in titoli, tag e ingredienti (stessa ricerca di §4.1). Valgono per la settimana mostrata.
- **Ingredienti da usare**: inseriti a mano (ricerca nel catalogo o testo) **più automaticamente** i prodotti in dispensa che scadono entro `EXPIRY_SOON_DAYS` (D4) e i freschi in casa vicini alla fine della durata tipica.

### 4.5 Piano settimanale e "Proponimi"
- **Vista**: su telefono lista verticale lun–dom con le card pranzo/cena; su computer griglia 7×2 con trascinamento. Navigazione tra settimane; "oggi" evidenziato.
- **Uno slot** può essere: vuoto, ricetta, avanzi, libero, fuori casa. Nella scheda dello slot: ricetta (selettore con la stessa ricerca della lista), persone a tavola (stepper, default `household_size`) con **nomi degli ospiti** facoltativi (chip con suggerimenti dai nomi già usati), porzioni (default = persone), "libero", "fuori", "saltato" (solo per pasti passati o di oggi). Nient'altro.
- **"Aggiungi al piano"** dalla scheda ricetta: foglio con i prossimi 14 pasti, uno tocco sceglie lo slot.
- **Proponimi** (pulsante nella pagina Piano): propone **in una volta sola una ricetta per ogni slot vuoto** della settimana mostrata, da oggi in avanti (mai giorni passati; mai slot liberi, fuori, avanzi o già pianificati). Le proposte compaiono nel piano come **bozza** (card tratteggiata con un chip "perché" positivo: "Da provare", "Ti è piaciuta", "Usa le zucchine", "Voglia: pesce").
  - **"Accetta tutto"**: un tocco trasforma tutte le bozze in pasti pianificati.
  - **"cambia"** su una bozza: equivale a un no; propone la migliore ricetta successiva per lo stesso slot, escludendo quelle scartate **in questo giro**. Il no non ha effetti permanenti. Se non ci sono altre ricette: "Nessun'altra proposta".
  - Toccare una bozza la accetta da sola; trascinarla o modificarla la accetta e la modifica. Le bozze non accettate restano finché non si preme di nuovo Proponimi o "Scarta le proposte".
- **Punteggio** (`app/domain/proposals.py`, funzione pura, deterministica con seed): pesi di partenza di Lezioni §6.4 (preferita, valutazioni, cucinata di recente, non cucinata da tempo, varietà nella settimana, "troppo complicata" nei feriali, rumore con seed) **più**: da provare +3; voglia (tag o parola trovata) +2 per voglia, al massimo +4; ogni ingrediente da usare presente +1,5, al massimo +4,5; nei feriali tempo totale > 45 min −2 (penalità, non divieto). Varietà: stessa ricetta già nella settimana −5 per uso; stessa categoria del pasto precedente −0,5. Il chip "perché" mostra solo motivi positivi (al massimo 2).
- **"Ripeti una settimana passata"**: foglio con le ultime 8 settimane (anteprima dei titoli); un tocco copia i pasti con ricetta (con persone e porzioni) negli **slot vuoti** della settimana mostrata, stessi giorno e pasto; gli avanzi si copiano solo se si copia anche il loro pasto d'origine.
- **Avanzi**: se le porzioni di un pasto superano le persone, la card mostra "Avanzano N porzioni" con un tocco "Metti negli avanzi" che le assegna al primo slot vuoto successivo entro `leftover_days` (o, con un tocco prolungato, a uno scelto). Regole di Lezioni §6.4 (niente avanzi di avanzi; se il pasto d'origine cambia ricetta, gli avanzi collegati vengono segnalati, mai svuotati in silenzio). Proponimi considera pieni gli slot di avanzi.
- **Pasti contati in silenzio**: un pasto con ricetta conta come **fatto** quando la sua data passa (§3). Nessuna domanda "hai cucinato?". Se un pasto salta, un tocco **"saltato"** nella card del piano (visibile sui pasti di oggi e dei 7 giorni passati) lo esclude da statistiche, dispensa e card. "Saltato" si può annullare.

### 4.6 Lista della spesa (automatica)
Funzione pura `build_list(plan_needs, pantry_states, manual_items, today) -> ShoppingList` (`app/domain/shopping.py`, da riuso/07), chiamata a ogni lettura: la lista **è sempre derivata**, quindi si aggiorna da sola. **Niente pulsanti "genera" o "rigenera".**
- **Orizzonte**: i pasti con ricetta **da oggi a domenica** della settimana corrente, non saltati e non ancora fatti (gli avanzi non aggiungono nulla). Il lunedì entrano i pasti della nuova settimana.
- **Fabbisogno**: le righe delle ricette scalate alle porzioni del pasto (§4.3), sommate per ingrediente con unità normalizzate (Lezioni §6.2). Le righe facoltative non entrano.
- **Cosa entra in lista** (per ogni ingrediente con un fabbisogno, secondo lo stato di dispensa, §4.8):
  - freschi: "in casa" → no; "finito" → **da comprare**; "incerto" → **Controlla prima di uscire**; con quantità: come la lunga conservazione;
  - lunga conservazione: stima sufficiente con fiducia alta o media → no; stima insufficiente o fiducia bassa → **Controlla prima di uscire**; "finito" detto dall'utente → **da comprare**;
  - mai visti dalla dispensa: secondo D3;
  - righe non riconosciute → **da comprare** con il testo originale;
  - righe "q.b." (sale, olio, pepe…): non aggiungono quantità; entrano solo secondo lo stato di dispensa (un "olio" finito o incerto sì, uno "in casa" no).
- **Sempre in lista**, anche senza ricette: le **scorte** "sta finendo" o "finito"; le voci aggiunte a mano.
- **Quantità solo indicative**: "Burro · circa 20 g", espresse nell'unità d'acquisto quando c'è ("Basilico · 1 mazzetto", "Uova · 1 confezione da 6"), arrotondate per eccesso sui totali; se in dispensa ce n'è una parte, la quantità è la differenza (sempre indicativa).
- **A cosa serve**: toccando una voce si apre una riga con i pasti che la usano e quanto per ciascuno ("Zucchine · circa 600 g → risotto (mar) 400 g, torta salata (gio) 200 g"). Finché non si tocca, nella lista non si vede nulla in più.
- **Raggruppata per reparto**, nell'ordine scelto dall'utente (pagina "Reparti" dal menu della lista, trascinando). Tocco prolungato su una voce → "Sposta in un altro reparto": la scelta viene ricordata.
- **Voci a mano**: campo "Aggiungi" in cima, sempre disponibile; il testo passa dal parser (se riconosce l'ingrediente, ne prende il reparto).
- **Spunta** (comprato): un tocco → la voce va "Nel carrello" (barrata in fondo, con annulla fino a fine giornata) e **entra in dispensa** (§4.8) con la **quantità precompilata**: la quantità indicativa arrotondata a pezzi o confezioni ("4 zucchine", "1 kg"). Una freccia sulla voce spuntata apre il campo per cambiarla (pezzi, peso o confezioni, con i pezzi per confezione facoltativi) o svuotarla: zero tocchi in più se va bene così.
- **"Ho fatto la spesa"** (D1): è il modo normale di chiudere la spesa, perché al supermercato il proprietario usa Bring!.
- **Invio a Bring!** con un pulsante (D2). §4.12.
- **Senza rete**: §4.13 (nessuna modalità offline, D6).

### 4.7 "Controlla prima di uscire"
- Sezione breve **in cima** alla lista: le voci che **potrebbero** esserci già ma su cui l'app non è sicura (freschi incerti; lunga conservazione con stima bassa, vecchia o con fiducia bassa; scorte con ritmo d'acquisto superato; voci di D3). Per ciascuna, la quantità che serve ai pasti fino a domenica.
- Un tocco per voce: **"ce l'ho"** oppure **"da comprare"**. La risposta è un evento di dispensa (`have` / `to_buy`) che riallinea la stima e tara il margine (§4.8).
- Le voci senza risposta contano **tra quelle da comprare** (nel dubbio si compra): sono incluse nell'invio a Bring! e in "Ho fatto la spesa".
- È il **solo appuntamento fisso** con la dispensa: circa un minuto prima della spesa. La sezione si chiude da sola quando è vuota.

### 4.8 Dispensa: stima delle quantità e conferma in un tocco
La parte più delicata della v3. Tutto il calcolo sta in **funzioni pure** in `app/domain/pantry.py`, con test di scenario e proprietà Hypothesis (§6). Il servizio legge eventi, piano e catalogo e chiama il dominio; niente quantità salvate a mano.

**Ingressi del dominio**
- `Product`: `item_key`, `kind`, `is_stock`, `unit`, `margin`, `shelf_life_days`, `usual_package?`, `expires_on?`.
- `events`: eventi di dispensa in ordine di tempo (§3).
- `uses`: usi derivati dal piano e dalla modalità cottura: `(date, amount?, source)` con `amount` = dose della ricetta scalata alle porzioni, nell'unità del prodotto; `None` se la riga non si converte (unità incompatibile, q.b.). Un pasto fatto genera un uso; uno saltato, di avanzi o futuro no.
- `today` (dal client).

**Uscita**: `PantryState(amount?, confidence, status, reasons[])` con `confidence` ∈ `high|medium|low`, `status` ∈ `in_casa|incerto|finito|sconosciuto` (freschi) o `ok|basso|finito|sconosciuto` (lunga conservazione), e `reasons` come codici (per il "perché" nella UI).

**Regole** (costanti in testa al modulo, una per riga, con il nome indicato)
1. **Allineamento** — l'ultimo evento che fissa una quantità: `purchase` con quantità, `manual_set`, `have`, `to_buy`, `finished`, `enough`. Dopo un `purchase` con quantità `A`: `amount = A + carried`, dove `carried` = la stima precedente **solo se** la sua fiducia era `high`, altrimenti 0 (gli errori non sopravvivono a un ciclo di confezione). `purchase` senza quantità: freschi → `in_casa`; lunga conservazione → `usual_package` se c'è, altrimenti quantità sconosciuta con fiducia `medium`.
2. **Uscita** — ogni uso dopo l'allineamento scala `amount × margin`; un uso con `amount = None` non scala ma abbassa la fiducia a `low` (meglio chiedere che inventare). `amount` non scende mai sotto 0.
3. **Margine** — per prodotto, iniziale `INITIAL_MARGIN = 1.15`, sempre in `[MARGIN_MIN = 1.0, MARGIN_MAX = 2.0]` (quindi il consumo stimato non è mai inferiore alla dose della ricetta).
4. **Taratura** (`calibrate(margin, estimate_before, answer)`): "finito" o "da comprare" quando la stima diceva che ce n'era almeno quanto serviva → `margin × MARGIN_UP = 1.10`; "ce l'ho" o "abbastanza" quando la stima era a zero o insufficiente → `margin × MARGIN_DOWN = 0.95`; altrimenti invariato. Sale più in fretta di quanto scenda.
5. **Risposte**: `have`/`enough` → `amount = max(amount, fabbisogno fino a domenica)`, fiducia `medium`; `to_buy` → `amount = 0`, fiducia `high`; `finished` → `amount = 0`, stato `finito`; `running_low` (scorte) → `amount = min(amount, LOW_FRACTION × usual_package)` e `stock_state = running_low`.
6. **Ritmo d'acquisto** (`purchase_rhythm(purchases) -> days?`): mediana degli intervalli tra gli ultimi `RHYTHM_WINDOW = 5` acquisti; serve almeno 2 acquisti. `rhythm_due` quando i giorni dall'ultimo acquisto ≥ `RHYTHM_DUE_FACTOR = 0.9 × ritmo`. Copre i prodotti usati fuori dalle ricette (olio, caffè, uova a colazione).
7. **Fiducia nel tempo** (`confidence(days_since_alignment, uses_since, unknown_uses, rhythm_due)`): `high` se ≤ `HIGH_DAYS = 14` giorni e ≤ `HIGH_USES = 4` usi dall'allineamento, nessun uso sconosciuto e ritmo non superato; `medium` fino a `MEDIUM_DAYS = 35` giorni; altrimenti `low`. Senza eventi nuovi la fiducia può solo scendere.
8. **Freschi senza quantità**: `in_casa` dopo un acquisto o un "ce l'ho"; `finito` dopo un tocco "finito" (card, dispensa o domanda); `incerto` se la card del pasto che li usava è stata **ignorata** (scaduta senza risposta) oppure se è passata la durata tipica (`shelf_life_days`) dall'ultimo allineamento.
9. **Freschi con quantità**: si comportano come la lunga conservazione (regole 1–7) **e** diventano `incerto` dopo la durata tipica anche se la stima dice che ce n'è. Nella card compaiono solo se la stima scende sotto `NEAR_ZERO_FRACTION = 0.25` dell'ultima quantità comprata.
10. **Mai finito in silenzio**: lo stato `finito` nasce solo da una risposta esplicita. Una stima arrivata a zero rende il prodotto `basso` con fiducia `low` (→ "Controlla prima di uscire"), non `finito`.
11. **Quando chiedere** (`needs_check(state, need) -> CheckDecision`): `none` (basta), `check` (Controlla prima di uscire), `buy` (da comprare), secondo §4.6. **Nel dubbio si sceglie la voce più prudente**: tra "basta" e "check" vince "check"; tra "check" e "buy" vince "buy" solo con una risposta esplicita.
12. **Domande urgenti** (`urgent_questions(states, needs_next_day, stock, today) -> ≤ 2`): prima i prodotti che servono ai pasti di oggi o di domani con stima insufficiente o fiducia `low`; poi le scorte con `rhythm_due` o stima `basso`. Al massimo `MAX_URGENT = 2`, al massimo una volta al giorno per prodotto. Risposte in un tocco: **Abbastanza** / **Sta finendo** / **Finito**. Ignorarle non cambia nulla.

**Proprietà richieste** ("nel dubbio stima meno, mai di più") — test Hypothesis in §6:
- P1: la stima non supera mai `quantità d'allineamento − somma delle dosi esatte` successive (il margine è ≥ 1);
- P2: aggiungere incertezza (tempo che passa, un uso sconosciuto, una card ignorata, un uso fuori piano non registrato) non fa mai salire né la stima né la fiducia;
- P3: più pasti fatti → stima non maggiore;
- P4: nessuna sequenza di eventi senza una risposta "finito" porta allo stato `finito`;
- P5: dopo un acquisto di quantità `A`, la stima è in `[A, A + stima precedente]` ed è esattamente `A` se la fiducia precedente non era `high`;
- P6: il margine resta sempre in `[1.0, 2.0]`;
- P7: senza eventi la fiducia non sale mai col passare dei giorni;
- P8: segnare "saltato" un pasto fatto non abbassa mai la stima (la ripristina).

**Scenari di dimenticanza** (test di dominio con nomi espliciti, §6): pasto pianificato mai segnato (conta come fatto e scala); pasto saltato (segnato dopo: la stima torna su); card ignorata (i freschi usati diventano incerti e finiscono in "Controlla" alla volta successiva); cucina fuori piano (il prodotto finisce prima: la risposta "finito" alza il margine; il ritmo d'acquisto anticipa il controllo); settimane senza usare l'app (nessun uso registrato, ma la fiducia cala e i prodotti finiscono in "Controlla"); controllo prima di uscire saltato (le voci senza risposta sono tra quelle da comprare); acquisto che riallinea (dopo un acquisto l'errore precedente sparisce).

**Pagina Dispensa**
- Tre schede corte: **Freschi** (stato a chip: in casa / incerto / finito), **Scorte** (barretta della stima + stato: ok / sta finendo / finito), **Altro a lunga conservazione** (barretta "circa 1,1 kg"). Le quantità sono sempre indicazioni.
- Un tocco su un prodotto: "Finito", "Ce l'ho", "Sta finendo" (scorte), "Scorta sì/no", "Fresco / lunga conservazione", scadenza (data a mano, facoltativa, nessuna scorciatoia), quantità ("ne ho circa…", facoltativa).
- "Aggiungi": ricerca nel catalogo o testo, quantità facoltativa (pezzi, peso, confezioni), scadenza facoltativa; oppure **codice a barre** (§4.11).
- Al primo uso: proposta delle scorte tipiche (`stock_candidate`) da confermare con un tocco ciascuna (facoltativo).

### 4.9 Home "Oggi" e valutazioni
Corta, in quest'ordine, con le sezioni vuote nascoste:
1. **Cosa si cucina oggi** (pranzo e cena, con *Cucina ora*);
2. **Card dei pasti appena fatti** (i pasti fatti di ieri e di oggi con `cooked_at`, ricetta, non avanzi): "Com'erano le lasagne? 👍 👎" e sotto, come chip, i **freschi usati senza quantità** (e quelli con quantità vicini allo zero, regola 9): si tocca quello che è **finito**. Dopo 👍 o 👎 si può aprire "Dettagli" (stelle, facile / giusta / troppo complicata, note, da rifare): facoltativo. Una card senza risposta **sparisce dopo 2 giorni** e i suoi freschi diventano incerti;
3. al massimo **2 domande urgenti** sulla dispensa (§4.8, regola 12);
4. **prodotti in scadenza** entro `EXPIRY_SOON_DAYS` (D4), con *Proponimi qualcosa che li usa* (apre il piano con gli ingredienti da usare già impostati);
5. **scorte**, compresse in una riga espandibile ("Scorte · 12"), prima quelle comprate da più tempo, ognuna con il tocco "aggiungi alla spesa" (non le toglie dalla dispensa: diventano "sta finendo").

Le valutazioni alimentano Proponimi e lo storico della scheda. Un pasto di avanzi non ha card.

### 4.10 Modalità cottura
Come nella v2 e nel prototipo (Lezioni §6.5): schermo intero, un passaggio alla volta, testo grande, swipe o tasti, avanzamento per sezione, **timer** dai tempi nel testo (più timer insieme, suono e vibrazione, sopravvivono a un ricaricamento), **Wake Lock**, ingredienti del passaggio **scalati** alle porzioni (dal piano se si entra da un pasto, altrimenti dalla scheda). Alla fine la **stessa card della home** in un'unica schermata (👍 👎 + freschi finiti). Uscendo dalla fine: il pasto del piano riceve `cooked_at`; se la ricetta non era nel piano si registra un uso fuori piano (la dispensa scala da sola i prodotti a lunga conservazione).

### 4.11 Codice a barre
Facoltativo, pensato per i prodotti comprati fuori lista. Dalla pagina Dispensa: fotocamera con `@zxing/browser` → Open Food Facts → nome e formato ("1 kg") → riconoscimento sul catalogo con il parser → conferma in un tocco → evento `purchase` con quantità. Prodotto sconosciuto a OFF: nome a mano, il codice resta associato. Regole OFF: User-Agent `Mestolo/<versione>` senza dati personali, cache locale in `product`, nessuna chiamata mentre si digita, timeout breve, errore → inserimento a mano.

### 4.12 Bring! (a senso unico)
- Variabili d'ambiente `BRING_EMAIL`, `BRING_PASSWORD`; nelle impostazioni si sceglie la lista. Senza credenziali il pulsante non c'è.
- "Invia a Bring!" (D2) manda le voci da comprare e quelle di "Controlla" senza risposta, con la specifica ("circa 20 g").
- Sotto il pulsante una riga: *"Ciò che spunti in Bring! non torna in Mestolo: per aggiornare la dispensa usa «Ho fatto la spesa»."*
- **Best effort**: un errore mostra un messaggio chiaro e la lista in Mestolo continua a funzionare.

### 4.13 Senza rete (nessuna modalità offline, D6)
Mestolo si usa a casa, in LAN; al supermercato si usa Bring!. L'app è **installabile** su Android (manifest e service worker minimo, anche per le notifiche dei timer), ma **non** ha cache dei dati, IndexedDB o coda di sincronizzazione. Se la rete manca, l'ultima lista della spesa caricata resta visibile **in sola lettura** (dalla cache di TanStack Query in memoria) con un banner "Sei offline: le modifiche non sono disponibili"; ogni azione di modifica è disattivata finché la rete non torna.

---

## 5. UX e design

### 5.1 Navigazione e schermate
- **5 voci**: *Oggi · Piano · Ricette · Spesa · Dispensa*. Su telefono barra in basso; su computer barra laterale. Le impostazioni (persone di casa, lingua, lista Bring!) stanno in un menu della barra, non in una voce.
- **Schermate corte**: su 390×844 le azioni principali di ogni pagina sono visibili senza scorrere; liste lunghe compresse in righe espandibili; bottom sheet al posto dei modali su telefono.
- Stile moderno e pulito (card con foto, angoli morbidi, tema chiaro/scuro automatico, colore d'accento caldo), aree tattili ≥ 44 px, contrasto AA, navigazione da tastiera su computer.
- Stati vuoti utili (ricettario vuoto: "Importa da link", "Scrivi una ricetta", "Carica dati di esempio").
- Linee guida in `docs/design.md` (riuso/04) e pagina interna `/design`.

### 5.2 Cosa non c'è (di proposito)
Lucchetti, note sugli slot, colazione, selettori di persone con profili, stati "da verificare", pulsanti "rigenera", fogli obbligatori dopo un pasto, opzioni senza un flusso che le usa.

### 5.3 Conteggio dei tocchi di una settimana tipo
Settimana tipo: 14 pasti, una spesa, nessun ospite, ricettario già popolato, dispensa già avviata. Si contano i tocchi e le digitazioni chiesti da Mestolo; aprire l'app o una voce di navigazione non conta.

| Momento | Azione | Tocchi |
|---|---|---|
| Domenica, pianificazione | Proponimi | 1 |
| | "cambia" su due proposte | 2 |
| | Accetta tutto | 1 |
| Prima della spesa | Controlla prima di uscire: ~5 voci, un tocco ciascuna | 5 |
| Al supermercato | "Ho fatto la spesa" (D1) + Conferma, togliendo 1 voce non trovata | 3 |
| | (in alternativa con Bring!: "Invia a Bring!" = 1, poi "Ho fatto la spesa" a casa) | (+1) |
| Durante la settimana | card in home, domande urgenti, valutazioni | 0 obbligatori |
| **Totale** | | **12** (13 con Bring!) |

Senza D1 (b), spuntare voce per voce 15 prodotti porterebbe il totale a circa 24: per questo c'è "Ho fatto la spesa" (D1). Le card facoltative (un 👍 a pasto, un "finito") si aggiungono solo se l'utente vuole. Il test di accettazione verifica questo conteggio (§6, passo 12).

---

## 6. Strategia di test

- **Dominio puro**: copertura ≥ 90% (`pantry.py` ≥ 95%). Test obbligatori:
  - **dispensa**: le proprietà P1–P8 di §4.8 con Hypothesis (sequenze casuali di acquisti, usi, risposte e giorni); i 7 scenari di dimenticanza come test con nomi espliciti (`test_planned_meal_never_marked_counts_as_cooked`, `test_skipped_meal_restores_estimate`, `test_ignored_card_makes_fresh_uncertain`, `test_cooking_off_plan_raises_margin_after_finished`, `test_weeks_without_app_lower_confidence_to_check`, `test_skipped_check_items_are_bought`, `test_purchase_realigns_estimate`); taratura, ritmo d'acquisto, fiducia, domande urgenti (mai più di 2);
  - **lista**: orizzonte (oggi → domenica, lunedì nuova settimana), aggregazione e unità (Lezioni §6.2), unità d'acquisto, quantità indicative, "a cosa serve", regole di §4.6 per ogni stato di dispensa, D3, righe non riconosciute con il testo originale, q.b., scorte, voci a mano; una ricetta tolta dal piano toglie le sue voci (salvo spuntate, a mano o richieste da un'altra ricetta);
  - **parser**: le righe "pulite" della fixture di riuso/06 (quantità, unità, frazioni, q.b., inglese) più i casi di Lezioni §6.1 che cambiano il prodotto; ≥ 90% delle righe con l'ingrediente atteso; sezioni e round-trip;
  - **porzioni**: ogni `scale_type`, arrotondamenti, formattazione (riuso/07);
  - **Proponimi**: solo slot vuoti da oggi in avanti, mai liberi/fuori/avanzi/passati; determinismo con seed; "cambia" non ripropone le scartate del giro; da provare, voglie e ingredienti da usare alzano il punteggio; motivi solo positivi;
  - **avanzi** e **card** (scadenza dopo 2 giorni, freschi incerti).
- **API**: DB SQLite temporaneo per test; nessuna chiamata di rete reale (OFF, Bring!, siti di ricette con fixture scritte a mano o client finti).
- **Frontend**: Vitest per la logica (timer, formattazione delle quantità, conteggio dei tocchi) e i componenti chiave.
- **Regola della cache**: ogni mutazione chiama `invalidateKitchen`. Test E2E dedicato: aggiungi una ricetta al piano e, **navigando lato client** (link della barra, non `page.goto`), verifica che la lista della spesa e la home si aggiornino.
- **E2E Playwright** (riuso/03): server dedicato con cartella dati temporanea, server statico per le pagine d'import, ogni richiesta verso host esterni bloccata; **orologio controllato** con `page.clock` per far passare i giorni; ogni spec usa settimane e nomi suoi, dichiarati in `frontend/e2e/support/data-registry.ts` (Lezioni §5).
- **Test di accettazione** (Playwright, viewport mobile, e `scripts/flow_check` via API; ogni task con un comportamento visibile aggiunge il suo passo):
  1. una ricetta scritta a mano **con sezioni**, categoria e tag; una importata da link (fixture);
  2. ricerca per ingrediente ("zucchine") e filtri rapidi (preferite, da provare, veloci);
  3. voglie della settimana (un tag e una parola) e una ricetta da provare;
  4. Proponimi → "cambia" su una proposta → Accetta tutto; un pasto fuori, uno con 2 ospiti e i loro nomi, uno di avanzi; "Ripeti una settimana passata";
  5. lista della spesa aggiornata da sola: quantità indicative, tocco → a cosa serve, voce a mano, voce spostata di reparto e ricordata; togliendo una ricetta dal piano le sue voci spariscono;
  6. "Controlla prima di uscire": "ce l'ho" e "da comprare"; una voce senza risposta finisce tra quelle da comprare;
  7. spunta con quantità precompilata → la dispensa mostra la stima; "Ho fatto la spesa" (D1);
  8. passa un giorno (orologio) → i pasti contano come fatti e la dispensa scala; card in home: 👍 + un fresco "finito"; una card ignorata per 2 giorni → il fresco diventa incerto e compare in "Controlla";
  9. un pasto "saltato" non scala la dispensa;
  10. modalità cottura con porzioni cambiate → card finale;
  11. scadenza inserita a mano → avviso in home e ingrediente da usare in Proponimi; codice a barre (fixture OFF);
  12. **settimana tipo**: lo stesso percorso di §5.3 eseguito da un helper che conta i tocchi chiesti da Mestolo; il test fallisce se il totale supera 15;
  13. "Invia a Bring!" con client finto; senza rete la lista resta visibile in sola lettura.

---

## 7. Configurazione e deploy

`.env.example` (se l'ambiente vieta di scrivere file `.env*`, il testo va nella PR e il file lo crea il proprietario):
```
MESTOLO_DATA_DIR=/data
MESTOLO_HOST_PORT=8080
MESTOLO_DEV_API_PORT=8000
MESTOLO_DEV_WEB_PORT=5173
MESTOLO_E2E_PORT=8765
MESTOLO_E2E_FIXTURE_PORT=8766
TZ=Europe/Rome
BRING_EMAIL=
BRING_PASSWORD=
```

`docker-compose.yml`: un servizio `mestolo` (porta host `${MESTOLO_HOST_PORT:-8080}` → 8080, volume `./data:/data`, healthcheck in Python su `/api/health`, `restart: unless-stopped`). Immagine multi-stage come in riuso/01, con entrypoint che sistema i permessi di `/data` e scende all'utente 1000; l'immagine contiene `alembic.ini` e `alembic/`.

> ⚠️ **Senza autenticazione**: esporre solo in LAN o via VPN, mai direttamente su Internet. Backup: copiare la cartella `data/` a container fermo (scritto in `docs/CONSEGNA.md`).

---

## 8. Task

Ogni task = un branch `task/<ID>-<slug>`, dimensionato per una notte di lavoro di un agente. Formato: **ID · titolo** · dip · riuso · cosa fare · CA (criteri di accettazione). Dividere dominio puro e API+UI dove l'area è grande: il dominio parte prima. Prima di lanciare in parallelo backend e frontend della stessa area, i contratti vanno in `docs/API.md`.

### Fase 0 — Fondamenta

**T01 · Scaffold** · dip: — · riuso/02, riuso/04
Monorepo di §2; backend FastAPI con `/api/health`, router scoperti, hook ordinati, `config.py`; frontend Vite+React+TS+Tailwind con route e traduzioni per feature caricate in automatico, `src/lib/queryKeys.ts` con `invalidateKitchen`; `Makefile` (`dev`, `lint`, `test`, `e2e`, `build`, `ci`), `.gitignore` (inclusi `__pycache__`, `data/`, `.worktrees/`, `backend/.hypothesis/`), pre-commit; `docs/STATO.md` con una riga per ogni task di §8, `docs/DECISIONI.md`, `docs/API.md`.
CA: `make lint test` verde; `make dev` avvia backend e frontend e il proxy `/api` di Vite è verificato con una chiamata reale; porte da variabili d'ambiente.

**T02 · Docker e CI locale** · dip: T01, T03 · riuso/01
Dockerfile multi-stage, entrypoint per `/data`, compose, `.env.example` (§7), `make build`, `make build-multiarch`, `make ci` (lint, test, e2e, build, `flow_check` contro il container appena costruito).
CA: `docker compose up` → UI e `/api/health` rispondono; un deep link restituisce la SPA; i dati restano dopo il riavvio; `make ci` verde.

**T03 · Harness E2E e flow_check** · dip: T01 · riuso/03
Playwright (progetti mobile e desktop, server dedicato, server delle fixture, blocco delle richieste esterne, `navigateByLink`, `captureScreenshot`, `page.clock`, helper che conta i tocchi, registro dei dati per spec), `scripts/flow_check` con i passi di §6 tutti saltati con motivo.
CA: `make e2e` verde con uno smoke test e uno screenshot mobile + desktop; `flow_check` verde contro `make dev`.

**T04 · Design system e shell** · dip: T01, T03 · riuso/04
Componenti base (Button, Card, Sheet, Dialog, Chip, Input, Tabs, Toast, EmptyState, Skeleton, Stepper), tema chiaro/scuro, shell con le **5 voci** e il menu impostazioni, pagine segnaposto, i18n it/en, `/design`, `docs/design.md` senza le parti della v2 su compatibilità e AI.
CA: screenshot mobile e desktop; nessun testo fuori dai file di traduzione (regola eslint di riuso/04).

**T05 · Database e modello** · dip: T01 · riuso/02
SQLModel + Alembic (prima migrazione con tutte le tabelle di §3), SQLite WAL, sessione per richiesta, FTS5 su ricette (con sospensione dei trigger durante le migrazioni, Lezioni §5), reparti di partenza, impostazioni con default tipizzati, fixture di test con DB temporaneo.
CA: `alembic upgrade head` su DB vuoto; per ogni migrazione `upgrade → downgrade -1 → upgrade`; modelli = migrazioni; datetime naive rifiutati.

**T06 · Catalogo ingredienti v3** · dip: T01 · riuso/06
Dal YAML di riuso/06 (404 voci): togliere tutti i campi su allergeni, diete, famiglie e precauzioni; aggiungere `kind`, `usual_package`, `stock_candidate` (da `staple_candidate`); rivedere `shelf_life_days`; **reinserire i termini generici** tolti nella v2 per prudenza (olio, brodo, dado, prosciutto, pesce, panna da cucina, formaggio, lievito, vino…); caricatore e validazione (riuso/06 `catalog.py` senza le parti di sicurezza); API di sola lettura + ricerca.
CA: test sullo schema; ogni voce ha `kind` e `shelf_life_days`; nessun campo della v2 su allergeni o diete; i 20 prodotti più comuni delle scorte hanno `usual_package`.

**T07 · Parser tollerante e sezioni** · dip: T06 · riuso/06
§4.3: parte di quantità/unità/sezioni da riuso/06, mappatura riscritta semplice, alias dell'utente, hook di ri-analisi quando cambiano catalogo o parser. Fixture: le sezioni "pulite" di `parser_lines.yaml` più le righe "da non mappare" della v2 riscritte con il risultato tollerante atteso.
CA: ≥ 90% delle righe della fixture con l'ingrediente atteso; i casi di Lezioni §6.1 che cambiano il prodotto restano corretti; round-trip delle sezioni.

**T08 · Porzioni e quantità** · dip: T06 · riuso/07
`scaling.py` e la parte di aggregazione/unità d'acquisto di `shopping.py` da riuso/07 (senza le parti di sicurezza e di rigenerazione), funzione "quantità indicativa" ("circa 20 g", "4 zucchine", "1 confezione da 6") e arrotondamento a pezzi o confezioni per la quantità precompilata; `quantity.ts` nel frontend.
CA: test per ogni `scale_type`, arrotondamento e formattazione; "basilico 15 g + 10 g → 1 mazzetto"; "600 g di zucchine → 4 zucchine" con il peso al pezzo del catalogo.

### Fase 1 — Ricette

**T10 · API ricette** · dip: T05, T07, T08
CRUD con sezioni, categoria (D5) e tag, foto (WebP), preferita, da provare, `?servings=N`, ricerca per nome e per ingrediente (FTS5), filtri rapidi, statistiche (volte fatta, ultima volta, valutazioni) calcolate dai pasti fatti, correzione del riconoscimento di una riga (alias), anteprima del parser (`POST /api/ingredients/parse`).
CA: test API completi; "zucchine" trova le ricette con zucchine sia mappate sia nel testo.

**T11 · UI ricettario** · dip: T10, T04
Lista con ricerca e filtri rapidi, scheda (blocco in alto senza scorrere, §4.1), editor con incolla, anteprima, sezioni e correzione del riconoscimento; spazi per "Aggiungi al piano" (T21) e "Cucina ora" (T52).
CA: E2E "crea una ricetta con sezioni incollando gli ingredienti, cercala per ingrediente"; screenshot che mostra foto, tempi e azioni rapide senza scorrere a 390×844.

**T12 · Import da link** · dip: T10, T11 · riuso/05
§4.2 con l'editor di T11 come anteprima.
CA: test su fixture scritte a mano (mai pagine scaricate) per i siti del proprietario (D8): **GialloZafferano** (sezioni e numeri di foto), **Cookist**, **Fatto in casa da Benedetta**, **Budget Bytes** (inglese, quantità in unità americane), più una pagina senza ricetta; un errore porta all'editor vuoto; duplicato segnalato.

### Fase 2 — Piano

**T20 · API del piano e avanzi** · dip: T10, T05
Slot sempre presenti (pranzo e cena), tipi, persone, nomi degli ospiti, porzioni, saltato, "fatto" derivato da "oggi" del client, avanzi (§4.5) come funzioni pure, "Aggiungi al piano", "Ripeti una settimana passata".
CA: test di dominio sugli avanzi (porzioni, giorni, niente catene, origine cambiata → segnalati); un pasto passato conta come fatto, uno saltato no; la copia di una settimana riempie solo gli slot vuoti.

**T21 · UI del piano** · dip: T20, T11, T04
Vista mobile e desktop, scheda dello slot corta (§4.5), "Aggiungi al piano" dalla scheda ricetta, "saltato", avanzi ("Avanzano N porzioni → Metti negli avanzi"), "Ripeti una settimana passata".
CA: E2E "pianifica una cena con 2 ospiti e i loro nomi e un pasto di avanzi"; test della regola della cache (piano → home).

**T23 · Voglie** · dip: T20, T21, T10, T31
§4.4: `week_wishes`, riga "Voglie della settimana" nel piano (chip dei tag, parole libere, ingredienti da usare), prodotti in scadenza e freschi a fine durata aggiunti in automatico agli ingredienti da usare.
CA: E2E "imposta una voglia e un ingrediente da usare"; test API.

**T24 · Proponimi: dominio** · dip: T01
§4.5 "Punteggio" come funzione pura in `app/domain/proposals.py`: candidati, punteggio, varietà, motivi positivi, "cambia" con le scartate del giro, seed.
CA: test di §6 (Proponimi); copertura ≥ 90%; la ricetta da provare e quella con la voglia vincono a parità di storico.

**T25 · Proponimi: API e UI** · dip: T24, T21, T23
Endpoint "proponi la settimana", "cambia", "accetta tutto", "scarta le proposte"; bozze nel piano con chip "perché"; voglie e ingredienti da usare (anche quelli automatici della dispensa) presi da T23.
CA: E2E "Proponimi → cambia → Accetta tutto"; le bozze non toccano slot liberi, fuori, avanzi o passati.

### Fase 3 — Dispensa

**T30 · Stima della dispensa: dominio** · dip: T06
§4.8 per intero come funzioni pure in `app/domain/pantry.py`: allineamento, uscita, margine, taratura, risposte, ritmo d'acquisto, fiducia, freschi, "mai finito in silenzio", `needs_check`, domande urgenti.
CA: proprietà P1–P8 con Hypothesis; i 7 scenari di dimenticanza di §6 con i nomi indicati; copertura ≥ 95%; ogni costante di §4.8 definita una volta sola in testa al modulo.

**T31 · Dispensa: API e pagina** · dip: T30, T20, T05, T04
Tabelle `pantry_product` e `pantry_event`, servizio che deriva gli usi dal piano (pasti fatti, saltati esclusi, avanzi esclusi) e dalla modalità cottura, API, pagina Dispensa (§4.8: tre schede, tocco su un prodotto, aggiungi, scadenza a mano, proposta iniziale delle scorte).
CA: E2E "aggiungi mozzarella con scadenza, segna una scorta che sta finendo"; test API: un pasto segnato "saltato" ripristina la stima.

**T32 · Codice a barre** · dip: T31
§4.11.
CA: test su fixture OFF (prodotto noto, sconosciuto, errore di rete); E2E con un'immagine di codice a barre.

### Fase 4 — Spesa

**T40 · Lista della spesa: dominio** · dip: T30, T08, T07
`build_list` di §4.6 e §4.7 come funzione pura (fabbisogno dall'orizzonte, stato di dispensa, D3, voci non riconosciute, q.b., scorte, voci a mano, quantità indicative, "a cosa serve", raggruppamento per reparto).
CA: i test di §6 (lista); una ricetta tolta dal piano toglie le sue voci salvo spuntate, a mano o richieste da altre ricette; lunedì entrano i pasti della nuova settimana.

**T41 · Lista della spesa: API e UI** · dip: T40, T31, T21
Lista automatica, "Controlla prima di uscire", voci a mano, spunta → dispensa con quantità precompilata e modificabile, "Nel carrello" con annulla, "Ho fatto la spesa" (D1), tocco → a cosa serve, reparti ordinabili e voce spostata ricordata.
CA: E2E "aggiungi una ricetta al piano → la lista si aggiorna da sola; toglila → le sue voci spariscono"; E2E "ce l'ho / da comprare / senza risposta"; test della regola della cache (piano → spesa → dispensa).

**T43 · Bring!** · dip: T41
§4.12 con client finto nei test; impostazione della lista.
CA: un errore dell'API non rompe nulla; la riga di spiegazione è visibile; il pulsante non c'è senza credenziali.

### Fase 5 — Oggi, valutazioni, cottura

**T50 · Card dei pasti e valutazioni** · dip: T20, T31, T21
Tabelle `meal_card` e `rating`, API: card dei pasti fatti (scadenza dopo 2 giorni → freschi incerti), 👍 👎 in un tocco, dettagli facoltativi, freschi finiti → eventi di dispensa; statistiche nella scheda ricetta.
CA: test di dominio sulla scadenza della card e sui freschi incerti; E2E "👍 e un fresco finito dalla card".

**T51 · Home "Oggi"** · dip: T50, T41, T31
§4.9: cinque sezioni nell'ordine, sezioni vuote nascoste, domande urgenti (al massimo 2), scadenze con "Proponimi qualcosa che li usa", riga delle scorte con "aggiungi alla spesa".
CA: E2E sulla home con orologio controllato; screenshot; mai più di 2 domande urgenti.

**T52 · Modalità cottura** · dip: T11, T08, T50
§4.10.
CA: E2E su mobile (porzioni, passaggi, timer, card finale); test dei timer dopo un ricaricamento; un "Cucina ora" fuori piano registra un uso.

**T53 · Dati di esempio** · dip: T25, T41, T50
`make seed-demo` e pulsante "Carica dati di esempio" (solo con ricettario vuoto): ~18 ricette a sezioni con categorie e tag, due settimane di piano (una passata), una dispensa avviata, qualche valutazione. Passa dalle API pubbliche; idempotente.
CA: dopo il seed lista, dispensa e Proponimi funzionano; eseguirlo due volte non duplica nulla.

### Fase 6 — Rifinitura

**T60 · Settimana tipo e rifinitura** · dip: tutti gli altri task
Passo 12 del test di accettazione (conteggio dei tocchi di §5.3), Lighthouse su profilo mobile Android (installabilità, accessibilità ≥ 90), stati vuoti, microcopy it/en, prestazioni con 500 ricette e un anno di eventi di dispensa (lista e home < 500 ms lato server).
CA: report allegato; il conteggio dei tocchi è ≤ 15.

### Ondate

Al massimo 5 agenti insieme. Alla fine di ogni ondata un verificatore indipendente controlla tutti i task dell'ondata (`CLAUDE.md`); i suoi FIX si fanno prima dell'ondata successiva. Un task bloccato ferma solo sé stesso e chi ne dipende.

| Ondata | Task |
|---|---|
| 1 | T01 |
| 2 | T03, T05, T06 |
| 3 | T02, T04, T07, T08, T30 |
| 4 | T10, T24, T40 |
| 5 | T11, T20 |
| 6 | T12, T21, T31 |
| 7 | T23, T41, T50 |
| 8 | T25, T32, T43, T52 |
| 9 | T51, T53 |
| 10 | T60 |

Il ricettario è usabile dopo l'ondata 6; piano + spesa + dispensa dopo l'ondata 7.

---

## 9. Definition of Done (per ogni task)

1. Codice secondo la struttura e le convenzioni di `CLAUDE.md` e di §2.
2. Test nuovi per ogni comportamento nuovo; `make lint test` verde; per i task UI anche `make e2e`, con almeno un percorso a navigazione lato client.
3. Testi della UI in it/en; screenshot mobile + desktop per i task UI (nella descrizione del task; la mancanza non è da sola motivo di FIX).
4. Migrazione Alembic se cambia lo schema.
5. `docs/API.md` aggiornato se cambia un contratto.
6. Passo del test di accettazione (§6) aggiunto dove il task lo abilita, in Playwright e in `flow_check`.
7. `docs/STATO.md` aggiornato; scelte tecniche non ovvie in `docs/DECISIONI.md`.
8. Nessun nuovo pulsante, campo o stato che non serva a un flusso di questo documento.

---

## 10. Dopo (non sono task della v3)

Quando la base funziona bene, il proprietario valuterà:
- ricette da **TheMealDB** (API gratuita, in inglese);
- ricette da **Spoonacular** (API con chiave).

Non si aprono task per queste fonti finché il proprietario non lo chiede.

Idee del proprietario per la versione successiva (2026-12-14), da progettare più avanti:
- **Pasti delle occasioni, con più ricette** (serate particolari, festività): poter programmare un singolo pasto completo con **antipasto, primo, secondo e dolce**, nessuno obbligatorio. È un caso particolare, non lo standard: il pasto normale resta di una ricetta.
- **Contorno abbinato a un piatto**, come standard: per esempio il salmone al cartoccio con il suo contorno. Deve poter stare nella ricetta o nel pasto senza passaggi in più.

Come per le fonti sopra, non si aprono task per queste idee finché il proprietario non lo chiede.
