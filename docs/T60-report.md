# T60 — Report: settimana tipo, Lighthouse, prestazioni, rifiniture

Allegato di `docs/pr/T60.md`. Data: 2026-12-14. Macchina: Mac del proprietario (Apple Silicon), Chromium di Playwright 1.65.2.

## 1. Conteggio dei tocchi della settimana tipo (PIANO.md §5.3, passo 12 di §6)

**Come si misura.** `frontend/e2e/typical-week.spec.ts` percorre la settimana nel browser (profilo "mobile", 390×844, user agent Android), **solo con la navigazione lato client** (`openApp` una volta, poi link dell'app), con l'orologio del browser che fa passare i giorni (`page.clock`). La fixture `taps` conta ogni tocco e ogni digitazione chiesti da Mestolo; aprire l'app e le voci di navigazione non contano (§5.3). Un controllo sugli eventi `pointerdown` della pagina fa fallire il test se un clic passa senza essere contato. Il test fallisce sopra 15 (`taps.expectWithinBudget()`) e, più stretto, se il totale non è quello atteso (12 / 13).

**Premessa** (scritta via API prima di aprire l'app, non contata, come in §5.3: "ricettario già popolato, dispensa già avviata"): 16 ricette preferite (primo, secondo, piatto unico), ognuna con un fresco e le stesse 6 righe "q.b." (olio, pepe, spezie, aceto); la dispensa ha due di quei prodotti comprati 45 e 40 giorni prima (fiducia bassa), uno 5 giorni prima (basta), tre mai visti (D3). Nessun ospite, una persona.

**Percorso**: domenica sera Piano → settimana dopo → Proponimi (14 bozze) → "cambia" su due bozze → Accetta tutto (14 pasti); lunedì Spesa → "Controlla prima di uscire" (5 voci, un tocco ciascuna) → [con Bring!: "Invia a Bring!"] → "Ho fatto la spesa" → tolta una voce non trovata → Conferma; mercoledì Oggi (card dei pasti di lunedì e martedì: ignorate), domenica Piano e Oggi (nessuna domanda obbligatoria).

| Momento | Senza Bring! | Con Bring! | Dettaglio |
|---|---|---|---|
| Domenica, pianificazione | 4 | 4 | Proponimi 1, "cambia" 2, Accetta tutto 1 |
| Prima della spesa | 5 | 5 | Controlla: 3 × "ce l'ho", 2 × "da comprare" |
| Al supermercato con Bring! | — | 1 | Invia a Bring! |
| Al supermercato / a casa dopo la spesa | 3 | 3 | Ho fatto la spesa 1, togli una voce non trovata 1, Conferma 1 |
| Durante la settimana | 0 | 0 | card in home e domande ignorate |
| **Totale** | **12** | **13** | budget 15 |

Uscita della fixture (allegato `tocchi` del report di Playwright):

```
Domenica, pianificazione: 4
  - tocco: Proponimi
  - tocco: cambia
  - tocco: cambia
  - tocco: Accetta tutto
Prima della spesa: 5
  - tocco: Controlla: olive_oil → have
  - tocco: Controlla: nutmeg → have
  - tocco: Controlla: black_pepper → have
  - tocco: Controlla: oregano → to_buy
  - tocco: Controlla: bay_leaf → to_buy
Al supermercato: 3
  - tocco: Ho fatto la spesa
  - tocco: togli una voce non trovata
  - tocco: Conferma
Durante la settimana: 0
Totale: 12 (budget 15)
```

(Variante con Bring!: gli stessi momenti con prodotti diversi — olio di semi, cumino, pepe bianco, paprika, curcuma — più "Al supermercato con Bring!: 1 · Invia a Bring!" e "A casa, dopo la spesa: 3"; totale 13.)

**Note**
- La freccia "Settimana successiva" del piano (domenica si pianifica la settimana dopo) è un link: conta come navigazione. Se la si contasse, i totali sarebbero 13 e 14, sempre entro 15.
- Le due varianti girano sul backend E2E con l'account Bring! finto (DB suo) e con prodotti diversi: sul DB condiviso le scorte e le voci a mano degli altri spec entrerebbero nella lista (`docs/DECISIONI.md`).
- `scripts/flow_check` ha ora il passo 12 (`flow_steps/t60_typical_week.py`): la stessa settimana via API in una settimana sua (2094), con le azioni contate come tocchi (≤ 15). Su un'istanza nuova sono 12; contro un'istanza già usata le risposte di una corsa precedente possono lasciare meno voci da controllare (mai di più). Con questo **nessun passo del test di accettazione è più "saltato"**.

## 2. Lighthouse (profilo mobile) e installabilità

`make lighthouse` (`scripts/lighthouse/run.mjs`, Lighthouse 13.8.0, configurazione di default = mobile: schermo di telefono, user agent Android Chrome, tocco) contro il **build di produzione** servito da FastAPI (`scripts/e2e_server.py`: `npm run build` + uvicorn, DB vuoto, porta 18100), Chromium di Playwright, nessuna rete esterna (Chrome risolve solo 127.0.0.1). Ogni pagina due volte: al primo avvio (stati vuoti) e con i dati di esempio (`POST /api/demo`).

| Fase | Pagina | Accessibilità | Best practices | SEO |
|---|---|---|---|---|
| primo avvio (vuoto) | `/` Oggi | **100** | 100 | 91 |
| primo avvio (vuoto) | `/plan` Piano | **100** | 100 | 91 |
| primo avvio (vuoto) | `/recipes` Ricette | **100** | 100 | 91 |
| primo avvio (vuoto) | `/shopping` Spesa | **100** | 100 | 91 |
| primo avvio (vuoto) | `/pantry` Dispensa | **100** (98 prima della correzione sotto) | 100 | 91 |
| con dati | `/` Oggi | **100** | 100 | 91 |
| con dati | `/plan` Piano | **100** | 100 | 91 |
| con dati | `/recipes` Ricette | **100** | 100 | 91 |
| con dati | `/shopping` Spesa | **100** | 100 | 91 |
| con dati | `/pantry` Dispensa | **100** | 100 | 91 |
| con dati | `/recipes/15` scheda ricetta | **100** | 100 | 91 |

Rapporti completi (HTML e JSON per pagina, `summary.json`) in `.cache/lighthouse/` dopo `make lighthouse` (ignorata da git). La categoria "Performance" non è richiesta da T60 e non è eseguita (il tempo lato server è misurato a parte, §3).

**Installabilità**: il controllo di Chrome dietro al prompt di installazione (`Page.getInstallabilityErrors`, profilo normale del Chromium completo) → **nessun errore**; manifest `/manifest.webmanifest` senza errori (`Page.getAppManifest`). Prova che il controllo non è vuoto: su una pagina senza manifest lo stesso controllo risponde `no-manifest`.

Lighthouse ≥ 12 non ha più la categoria PWA, quindi l'installabilità non è più un punteggio di Lighthouse: si usa direttamente il controllo di Chrome che quella categoria usava.

**Correzioni fatte per l'accessibilità**: la scheda "Le scorte tipiche" della Dispensa al primo avvio aveva un `<h3>` subito sotto l'`<h1>` (heading-order, 98 → 100): `CardTitle` ha ora `level={2}` dove la card sta direttamente sotto il titolo della pagina.

**SEO 91** (non richiesto): `robots.txt` non valido, perché la SPA risponde `index.html` anche a `/robots.txt`. Per un'app in LAN non conta; non cambiato.

## 3. Prestazioni (lista della spesa e home < 500 ms lato server)

**Come si misura.** `make perf` (`scripts/perf_check.py`): l'applicazione vera (hook di avvio e migrazioni) su una cartella dati temporanea, chiamata **in processo** con il `TestClient` di FastAPI (nessuna porta, nessuna rete): il tempo misurato è quello del server (routing, DB, dominio, JSON). I dati si scrivono **dalle rotte pubbliche**, come farebbe l'app, con un seme fisso; nessun file di dati nel repository. Dopo un giro a vuoto, 50 richieste per rotta: mediana e p95. Fallisce se una mediana o un p95 arriva a 500 ms. `tests/test_perf_check.py` (in `make test`, 5 s) lo esegue su una cucina piccola.

**Dati usati** (500 ricette, 52 settimane):
- 500 ricette di 6–12 righe prese dal catalogo (15% "q.b.", una riga non riconosciuta in una ricetta su cinque, sezioni in una su tre, 15% preferite), 6 categorie (tutte tranne l’antipasto);
- 52 settimane di piano prima della settimana misurata, più quella: pranzo e cena con una ricetta scelta a caso tra le 500 (il caso peggiore: quasi nessuna ricetta si ripete), 6% "fuori", 4% "libero" → **672 pasti** con ricetta;
- ogni lunedì "Controlla prima di uscire" risposto (un terzo "da comprare") e "Ho fatto la spesa" per tutta la lista; 👍 su una card su tre (mercoledì, venerdì, domenica); 12 scorte confermate al primo avvio, una "sta finendo" ogni due settimane → **6.529 eventi di dispensa su 413 prodotti**;
- "oggi" = mercoledì 5 marzo 2031, settimana tutta pianificata.

Macchina: Mac del proprietario (Apple Silicon), Python 3.12, SQLite. Generazione dei dati: 28 minuti (con il codice prima delle ottimizzazioni: 40).

| Rotta | Prima (mediana / p95) | Dopo (mediana / p95 / max) |
|---|---|---|
| `GET /api/shopping` | 335,5 / 342,1 ms | **173,2 / 200,1** / 266,5 ms |
| home = `GET /api/home` + `GET /api/cards` (le due richieste della pagina, sommate) | **607,7 / 638,4 ms** (oltre la soglia) | **345,0 / 360,9** / 406,3 ms |

("Prima" è il codice di `main` sugli stessi parametri e lo stesso seme, 30 richieste; i dati generati differiscono di 11 eventi su 6.540 perché l'ora degli eventi è quella reale.) Su una settimana con 13 settimane di storia: lista 133 → 92 ms, home 197 → 142 ms.

**Dove andava il tempo** (profilo con `cProfile`): non nelle query, ma nella rilettura della storia della dispensa (`app/services/pantry.py::_read`, chiamata dalla lista, dalla home e dalle card): per ogni pasto fatto dal primo evento in poi si calcolano gli usi dei prodotti (scalatura delle righe), e gli eventi venivano caricati come oggetti ORM.

**Ottimizzazioni** (nessun cambio di comportamento, nessuna migrazione; coperte dai test esistenti della dispensa, della lista, delle card e della home, 384 test, e da tutta la suite):
1. ricette e righe dei pasti lette con **2 query** in tutto invece di 2 per ricetta (`_recipes_with_lines`);
2. eventi della dispensa letti **come colonne** e non come oggetti ORM (6.529 eventi: 34 → 10 ms);
3. gli usi di una dose (righe + porzioni) calcolati **una volta per chiamata** e datati con il giorno di ogni pasto (`_UsesCache`): con un ricettario vero, dove le ricette si ripetono, conta più che in questi dati;
4. `split_amount` (pura, chiamata due volte per ogni riga di ogni pasto) con `lru_cache`.

Gli indici non servono: le query sono già veloci (il tempo è in Python). La rilettura di tutta la storia resta: il tempo cresce circa linearmente con gli anni d'uso (vedi rischi in `docs/pr/T60.md`).

## 4. Rifiniture

- **Installazione su Android**: `frontend/public/manifest.webmanifest` (nome, `standalone`, colori del tema, lingua), tre icone PNG (192, 512, 512 "maskable"; un mestolo bianco sul terracotta del tema, disegnate da `scripts/make_icons.py`), `<link rel="manifest">`, `theme-color`, `description` e favicon in `index.html`. **Nessun service worker**: Chrome non lo chiede più per installare, e §1/D6 escludono la modalità offline (nessun dato in cache).
- **Stati vuoti** ripassati su telefono, in italiano e in inglese, con il DB vuoto: Oggi ("Niente per oggi" + "Vai al piano"), Piano (14 pasti "Da decidere", Proponimi con ricettario vuoto spiega che serve un primo/secondo/piatto unico), Ricette ("Importa da link", "Scrivi una ricetta", "Carica dati di esempio"), Spesa ("Niente da comprare", la lista si scrive da sola), Dispensa (schede a 0, proposta delle scorte tipiche facoltativa). Accessibilità 98–100 su tutte.
- **Microcopy inglese**: la settimana del piano era "14–December 20"; ora "December 14–20" (e "14–20 dicembre" in italiano), con test.
- **Pulizia**: tolti `src/app/PlaceholderPage.tsx` e le chiavi `common:placeholder.*` (it/en), e le righe dei test che le cercavano; tolta la chiave inutilizzata `cooking:view.label` (it/en). Le chiavi it/en coincidono (test esistente `src/lib/i18n.test.ts`); nessun testo cablato (regola ESLint `no-literal-ui-text` esistente, verde).
- **Report dei tocchi**: un momento senza azioni compare con 0 ("Durante la settimana: 0").
