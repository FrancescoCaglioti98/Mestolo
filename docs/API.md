# API di Mestolo

Contratti tra backend e frontend. Chi cambia o aggiunge un contratto (anche un campo) aggiorna questo file **nello stesso commit** (`CLAUDE.md`). Ogni area ha la sua sezione, scritta dal task che la possiede; se backend e frontend di un'area procedono in parallelo, la sezione esiste prima che partano.

## Convenzioni comuni

- **Prefisso**: tutte le rotte stanno sotto `/api`. Ogni modulo di `backend/app/api/` che espone `router` viene montato da solo sotto `/api` (le rotte del modulo si scrivono senza prefisso: `@router.get("/health")` → `GET /api/health`). Tutto ciò che non inizia con `/api` è della SPA.
- **Formato**: JSON in UTF-8 (`Content-Type: application/json`) in richiesta e risposta. Nomi dei campi in inglese, `snake_case`.
- **"Oggi" lo passa il client**: ogni rotta il cui risultato dipende dal giorno (piano, lista della spesa, dispensa, home, card, Proponimi) riceve `?today=YYYY-MM-DD` (data locale del client) e, dove serve, la settimana come lunedì `YYYY-MM-DD`. Il server non usa mai `date.today()` per decidere cosa mostrare, cosa contare come cucinato o cosa mettere in lista. Settimana = lunedì–domenica.
- **Date e orari**: date come `YYYY-MM-DD`; datetime in ISO 8601 **con fuso** (`2026-12-14T19:30:00+01:00` o `…Z`). Un datetime senza fuso in ingresso è un errore 422.
- **Errori: codici + parametri, mai frasi.** Il corpo di un errore applicativo è

  ```json
  { "detail": { "code": "recipe_not_found", "params": { "id": 42 } } }
  ```

  `code` è uno slug inglese stabile, `params` (facoltativo) contiene i valori da inserire nel testo. Il client traduce con `src/locales/{it,en}/<feature>.json`. Codici HTTP: 400 richiesta non valida per il dominio, 404 risorsa inesistente, 409 conflitto (es. duplicato), 422 validazione, 502 servizio esterno non raggiungibile (Open Food Facts, Bring!). Gli errori di validazione di FastAPI (422) restano nel loro formato standard (`detail` = lista di errori).
- **Segreti**: mai nelle risposte (né nei log). Le credenziali di Bring! esistono solo come variabili d'ambiente.
- **Client**: il frontend chiama sempre URL relativi `/api/...` (`src/lib/api.ts`: `apiGet`, `apiSend`; un errore diventa `ApiError` con `status` e `body`). In sviluppo Vite inoltra `/api` al backend; in produzione FastAPI serve sia la SPA sia l'API.

## Sistema

### `GET /api/health`

Stato del backend: usato dalla pagina iniziale, dal controllo del proxy di `make dev` e dall'healthcheck del container (T02).

Risposta `200`:

```json
{ "status": "ok" }
```

Nessun parametro; non tocca il database.

### Servizio della SPA compilata (T02)

FastAPI serve anche la SPA compilata (`frontend/dist`), dalla cartella `MESTOLO_STATIC_DIR` (`/app/static` nell'immagine, `frontend/dist` nel server E2E; default `static`, relativo a `backend/`). Regole (`backend/app/spa.py`, test in `backend/tests/test_spa.py`):

- `GET`/`HEAD` di un file esistente nella cartella → il file, con il suo `Content-Type`;
- `GET`/`HEAD` di qualunque altro percorso **fuori da `/api`** (deep link: `/recipes/1`, `/plan`) → `index.html` (`200`, `text/html`, `Cache-Control: no-cache`, così una nuova immagine si vede subito);
- un percorso sconosciuto sotto `/api` (`/api`, `/api/`, `/api/xyz`) → `404` JSON standard (`{"detail": "Not Found"}`), **mai** `index.html`; un metodo sbagliato su una rotta API esistente resta `405`;
- nessun file fuori dalla cartella (né con `..` né con link simbolici);
- se la cartella non esiste o non contiene `index.html` si serve solo `/api` (in sviluppo la SPA la serve Vite).

## Catalogo ingredienti (T06)

Sola lettura: il catalogo è `backend/app/seed/ingredients.yaml`, caricato e validato all'avvio (hook `catalog.load`, priorità 20). Non dipende da "oggi" e non tocca il database. Lo usano le caselle di ricerca: correzione del riconoscimento di una riga nell'editor (T11), "Aggiungi" della dispensa (T31), ingredienti da usare nelle voglie (T23).

### Oggetto `Ingredient`

```json
{
  "id": "rice",
  "name_it": "riso",
  "name_en": "rice",
  "synonyms_it": ["riso arborio", "riso carnaroli"],
  "synonyms_en": ["arborio rice"],
  "aisle": "pantry",
  "default_unit": "g",
  "scale_type": "linear",
  "kind": "long_life",
  "shelf_life_days": 730,
  "density_g_per_ml": null,
  "piece_weight_g": null,
  "purchase_unit": null,
  "purchase_unit_g": null,
  "package_size": null,
  "usual_package": { "amount": 1000.0, "unit": "g" },
  "stock_candidate": true
}
```

- `aisle`: `produce|bakery|meat|fish|dairy|deli|frozen|pantry|spices|drinks|household|other` (reparto predefinito).
- `default_unit`: `g|ml|piece` (unità del prodotto, anche in dispensa).
- `scale_type`: `linear|piece|to_taste|sublinear|fixed` (`PIANO.md` §4.3).
- `kind`: `fresh|long_life`, proposto dal catalogo (l'utente lo può cambiare per la sua dispensa, T31).
- `shelf_life_days`: durata tipica in casa, sempre presente.
- `purchase_unit`: `bunch|head|piece|pack` o `null`; `purchase_unit_g` solo se c'è `purchase_unit`; `package_size` = pezzi per confezione (uova 6).
- `usual_package`: `{amount, unit}` con `unit` = `default_unit`, oppure `null`. Sempre presente se `stock_candidate` è vero.
- `stock_candidate`: proposto come scorta al primo uso della dispensa.
- I nomi da mostrare sono `name_it` / `name_en` secondo la lingua della UI.

### `GET /api/ingredients?q=<testo>&limit=<n>`

Ricerca su nomi e sinonimi it/en, normalizzati (maiuscole, accenti, apostrofi tipografici ignorati). Ordine: termine esatto, poi termine che inizia con `q`, poi parola che inizia con `q`, poi sottostringa; a parità, per `name_it`. `q` vuoto o assente → tutte le voci per `name_it`.

- `q`: stringa, facoltativo (default `""`).
- `limit`: intero 1–500, default 20. Fuori intervallo → 422 (formato standard di FastAPI).

Risposta `200` (lista vuota se nessuna voce corrisponde):

```json
{ "items": [ { "id": "olive_oil", "name_it": "olio extravergine d'oliva", "...": "..." } ] }
```

### `GET /api/ingredients/{id}`

Risposta `200`: un `Ingredient`. Id sconosciuto → `404`:

```json
{ "detail": { "code": "ingredient_not_found", "params": { "id": "unicorn_meat" } } }
```

## Impostazioni (T04)

Le tre impostazioni di `PIANO.md` §3 ("Impostazioni"), lette e cambiate dal **menu impostazioni** della barra di navigazione (non è una voce, `PIANO.md` §5.1). Tipi e default stanno solo in `AppSettings` di `app/services/settings.py` (T05). Non dipendono da "oggi".

### Oggetto `Settings`

```json
{ "household_size": 2, "language": "it", "bring_list": null, "bring_available": false }
```

- `household_size`: persone di casa, intero da 1 a `MAX_SERVINGS` (99, `app/domain/limits.py`; lo stesso massimo dello stepper delle porzioni nel frontend, `src/lib/limits.ts`). Default 1. È il default di `meal_slot.people` (T20): cambiandolo, gli slot vuoti che avevano ancora il vecchio default lo seguono (sezione "Piano").
- `language`: `it|en`, lingua della UI. Default `it`. Il client la applica all'avvio (la copia in `localStorage` serve solo a disegnare la prima schermata già nella lingua giusta).
- `bring_list`: la lista di Bring! a cui inviare la spesa, oppure `null` (non scelta). Dal menu (T43) si salva l'**id** della lista scelta tra quelle dell'account (`GET /api/bring/lists`); un nome scritto prima di T43 vale ancora (confronto senza maiuscole e spazi doppi). Regole in "Bring! (T43)".
- `bring_available`: **sola lettura**, vero se sul server sono impostate entrambe le variabili d'ambiente `BRING_EMAIL` e `BRING_PASSWORD` (non vuote). Senza credenziali la riga della lista nel menu e il pulsante "Invia a Bring!" (T43) non si vedono. Le credenziali non compaiono mai nella risposta.

### `GET /api/settings`

Risposta `200`: un `Settings` (i default se nessuna impostazione è mai stata scritta).

### `PATCH /api/settings`

Cambia solo le chiavi presenti nel corpo (una o più tra `household_size`, `language`, `bring_list`); le altre restano come sono. Risposta `200`: il `Settings` aggiornato.

```json
{ "household_size": 3 }
```

- `bring_list`: il testo viene ripulito dagli spazi ai lati; `""` o `null` = nessuna lista.
- Corpo con una chiave sconosciuta (anche `bring_available`) o un valore del tipo sbagliato (es. `"household_size": "tre"`) → `422` nel formato standard di FastAPI.
- Valore fuori dal dominio (`household_size` < 1 o > 99, `language` diversa da `it`/`en`) → `400`, nulla viene salvato:

  ```json
  { "detail": { "code": "invalid_setting", "params": { "key": "household_size" } } }
  ```

- Il client, dopo la risposta, chiama `invalidateKitchen` (le persone di casa sono il default dei pasti; piano, spesa e home dipendono dal piano).

## Ricette (T10)

Ricettario (`PIANO.md` §4.1, §4.3): CRUD con sezioni, categoria (D5) e tag, foto, preferita, da provare, porzioni, ricerca per nome e per ingrediente, filtri rapidi, statistiche, correzione del riconoscimento di una riga, anteprima del parser. Router `app/api/recipes.py` (e `app/api/ingredients.py` per anteprima e alias), servizio `app/services/recipes.py`, logica pura in `app/domain/recipes.py`. Lo usano la UI del ricettario (T11), l'import da link (T12), il piano (T20), le voglie (T23).

**`today` obbligatorio.** Ogni rotta che restituisce una ricetta (`Recipe` o `RecipeSummary`) riceve `?today=YYYY-MM-DD` (data locale del client): servono le statistiche, il filtro "mai cucinate" e i pasti futuri. Senza `today` (o con una data non valida) → `422` standard di FastAPI. Il server non usa mai la sua data.

**Pasto "fatto"** (`PIANO.md` §3, derivato, mai salvato): uno slot `kind = recipe`, non `skipped`, con `date < today` **oppure** con `cooked_at`. Gli slot di avanzi non contano. La regola è `is_done` di `app/domain/recipes.py` (la riusano T20, T31, T50).

### Categorie e limiti

- Categorie (D5, solo in `RECIPE_CATEGORIES` di `app/domain/recipes.py`; i nomi li traduce il client, namespace `recipes`): `appetizer` (antipasto), `first_course` (primo), `main_course` (secondo), `single_course` (piatto unico), `side_dish` (contorno), `dessert` (dolce), `other` (altro).
- Veloce: tempo totale ≤ `QUICK_MINUTES` = 30 (`app/domain/recipes.py`). Tempo totale = `prep_min` + `cook_min` (un valore assente conta 0); `null` se mancano entrambi, e allora la ricetta **non** è veloce.
- Porzioni: 1…`MAX_SERVINGS` (99, `app/domain/limits.py`), sia `servings` della ricetta sia `?servings=N`.
- Tag: testo libero ripulito dal server (spazi ai lati e doppi tolti, minuscolo, doppioni tolti mantenendo l'ordine, vuoti scartati); al massimo 20 tag da 40 caratteri.

### `GET /api/recipes/categories`

Risposta `200`, nell'ordine di D5 (per la scelta nell'editor e i chip dei filtri):

```json
{ "items": ["appetizer", "first_course", "main_course", "single_course", "side_dish", "dessert", "other"] }
```

### `GET /api/recipes/tags`

Tag già usati, per i suggerimenti dell'editor e i chip delle voglie (T23). Ordine: i più usati prima, a parità alfabetico. Risposta `200`:

```json
{ "items": ["pesce", "veloce", "forno"] }
```

### Oggetto `RecipeSummary` (elementi della lista)

```json
{
  "id": 12,
  "title": "Pasta e zucchine",
  "category": "first_course",
  "tags": ["veloce"],
  "servings": 2,
  "prep_min": 10,
  "cook_min": 15,
  "total_min": 25,
  "difficulty": "easy",
  "photo_url": "/api/recipes/12/photo?v=3f9a0c1d2e4b5a69",
  "is_favorite": true,
  "to_try": false,
  "times_cooked": 3,
  "last_cooked_on": "2026-12-09"
}
```

- `difficulty`: `easy|medium|hard` o `null`. `photo_url`: `null` senza foto; l'URL cambia a ogni foto nuova (si può tenere in cache per sempre).
- `times_cooked` / `last_cooked_on`: pasti fatti con questa ricetta secondo `today`, più le cotture fuori piano della modalità cottura (T52) (`0` / `null` se mai).

### Oggetto `Recipe` (scheda ed editor)

`RecipeSummary` più:

```json
{
  "notes": "",
  "source_url": null,
  "to_try_since": null,
  "language": "it",
  "created_at": "2026-12-11T10:00:00Z",
  "updated_at": "2026-12-11T10:00:00Z",
  "shown_servings": 4,
  "ingredients": [
    {
      "id": 101,
      "position": 0,
      "group": "Per il condimento",
      "raw_text": "2 zucchine",
      "quantity": 2.0,
      "unit": "piece",
      "ingredient_id": "zucchini",
      "ingredient": { "id": "zucchini", "name_it": "zucchina", "name_en": "zucchini" },
      "note": "",
      "optional": false,
      "display": { "amount": 4, "unit": "piece", "whole": 4, "fraction": null, "exact": null },
      "scaled": true,
      "split": { "label": "zucchine", "amount_first": true, "keeps_unit": true }
    }
  ],
  "steps": [ { "id": 7, "position": 0, "group": "", "text": "Tagliate le zucchine." } ],
  "ingredients_text": "## Per il condimento\n2 zucchine",
  "steps_text": "Tagliate le zucchine.",
  "stats": {
    "times_cooked": 3,
    "last_cooked_on": "2026-12-09",
    "liked": 2,
    "disliked": 0,
    "stars_avg": 4.5,
    "stars_count": 2
  },
  "future_meals": 1
}
```

- `ingredients` e `steps` in ordine di `position`; `group` = nome della sezione (`""` = nessuna). `quantity`/`unit` sono quelli scritti nella ricetta (unità di `catalog.UNITS`; `null` per "q.b." o se assenti). `ingredient_id` `null` = **non riconosciuto** (`ingredient` allora è `null`); `ingredient` porta i nomi da mostrare (`name_it`/`name_en` secondo la lingua della UI).
- **Porzioni** (`?servings=N`, default = `servings` della ricetta): `shown_servings` = N; per ogni riga `display` (`DisplayQuantity`, sezione "Quantità", `null` senza quantità), `scaled` (vero se la quantità mostrata è diversa da quella scritta: allora il client mostra `display` + `split.label`, altrimenti `raw_text` così com'è) e `split` (testo senza la quantità, `null` se non separabile; campi come `AmountSplit` di `app/domain/scaling.py`). Scalatura per tipo d'ingrediente (`app/domain/scaling.py`, `PIANO.md` §4.3). I passaggi non si scalano: con `shown_servings ≠ servings` il client mostra la nota "le quantità nei passaggi sono per `servings` porzioni".
- `ingredients_text` / `steps_text`: il testo per l'editor, con le intestazioni `## Nome` (round-trip senza perdite, `sections_to_text`): rimandandolo con `PUT` la ricetta non cambia.
- `stats` (`PIANO.md` §4.1, §4.9): `times_cooked` e `last_cooked_on` dai pasti fatti; `liked`/`disliked` = numero di 👍/👎 nelle valutazioni (`rating`) valide (T50: non quelle di un pasto poi saltato o con un'altra ricetta, "Card dei pasti e valutazioni"), `stars_avg` = media delle stelle date (una cifra decimale, `null` se nessuna), `stars_count` = quante valutazioni hanno le stelle.
- `future_meals`: pasti del piano con questa ricetta da `today` in avanti, non saltati e non ancora cucinati: sono quelli che **tornano vuoti** se la ricetta si elimina (la conferma di eliminazione li mostra, §4.1).
- `to_try_since`: quando è stata segnata "da provare" (datetime con fuso), `null` se non lo è.

### `GET /api/recipes?today=…&q=…&favorite=…&to_try=…&quick=…&never_cooked=…&category=…`

Lista con ricerca e filtri rapidi (si combinano in **e**). Risposta `200`: `{ "items": [RecipeSummary, …] }` (lista vuota se nulla corrisponde; nessuna paginazione).

- `q` (facoltativo, ≤ 200 caratteri): ricerca **per nome e per ingrediente** nell'indice FTS5 `recipe_fts` (titolo, tag, testo delle righe, nomi e sinonimi del catalogo delle righe riconosciute). Ogni parola di `q` (minuscole e accenti non contano) deve comparire come inizio di parola; le parole di almeno 4 lettere perdono la `s` e la vocale finali, così "zucchine" cerca `zucchin…` e trova sia una riga "2 zucchine" riconosciuta (`zucchini`, anche tramite i sinonimi del catalogo come "courgette") sia una riga **non riconosciuta** "200 g di zucchinette"; "eggs" trova "egg". Un `q` senza lettere né cifre = nessuna ricerca.
- `favorite=true`: solo le preferite; `to_try=true`: solo le da provare; `quick=true`: solo le veloci (≤ `QUICK_MINUTES`); `never_cooked=true`: solo quelle mai fatte secondo `today`; `category=<codice>`: solo quella categoria (codice sconosciuto → `422`). Un filtro a `false` o assente non filtra.
- Ordine: con `q`, prima le più pertinenti (titolo e tag pesano più delle righe); senza `q`, per titolo (minuscole e accenti non contano).

### `GET /api/recipes/{id}?today=…&servings=N`

Risposta `200`: un `Recipe`. `servings` fuori da 1…99 → `422`. Ricetta inesistente → `404`:

```json
{ "detail": { "code": "recipe_not_found", "params": { "id": 42 } } }
```

### `POST /api/recipes?today=…` e `PUT /api/recipes/{id}?today=…`

Crea (`201`) o sostituisce (`200`) una ricetta; risposta: il `Recipe` salvato (porzioni della ricetta). Corpo `RecipeIn`:

```json
{
  "title": "Pasta e zucchine",
  "category": "first_course",
  "tags": ["Veloce", "verdure"],
  "servings": 2,
  "prep_min": 10,
  "cook_min": 15,
  "difficulty": "easy",
  "notes": "",
  "source_url": null,
  "language": "it",
  "ingredients_text": "## Per il condimento\n2 zucchine\n200 g di pasta\nsale q.b.",
  "steps_text": "Tagliate le zucchine.\nCuocete la pasta."
}
```

- Obbligatori: `title` (1–200 caratteri dopo aver tolto gli spazi), `category`, `servings` (1–99). Facoltativi: `tags` (default `[]`), `prep_min`/`cook_min` (0–1440 o `null`), `difficulty` (`easy|medium|hard|null`), `notes` (≤ 10 000), `source_url` (≤ 2000, `null`; lo scrive l'import di T12; il server salva anche la forma normalizzata per i doppioni, sezione "Import da link"), `language` (`it|en`, default = lingua delle impostazioni), `ingredients_text` (≤ 20 000) e `steps_text` (≤ 50 000), default `""`.
- Gli ingredienti e i passaggi si mandano **come testo** (quello incollato nell'editor, con le sezioni di `PIANO.md` §4.1: `## Nome` sempre; negli ingredienti `…:` se inizia con `Per `/`For ` o è una parola di sezione nota; nei passaggi basta `:`). Il server li divide in righe e sezioni e riconosce ogni riga con il parser (alias dell'utente compresi): lo stesso risultato dell'anteprima `POST /api/ingredients/parse`. Righe vuote ignorate.
- `PUT` sostituisce tutti i campi del corpo, righe e passaggi compresi (chi non manda `tags` li azzera). Non tocca foto, preferita e da provare.
- **Dosi dei pasti già fatti** (FIX-12, D11): se il `PUT` cambia la dose (le righe o `servings`), i pasti di questa ricetta già cucinati restano con la ricetta **com'era**: prima di salvare, il server conserva la versione vecchia (`meal_dose`) per i pasti con data **< `today`** o con `cooked_at` (sicuri) e per quelli **di `today`** non ancora cucinati (incerti: potrebbero essere stati cucinati prima o dopo la modifica). La modifica vale per i pasti dei giorni dopo `today`. Regola completa nella sezione "Dispensa (T31)", "Usi".
- Corpo non valido (campo mancante, tipo sbagliato, categoria sconosciuta, limiti, chiave sconosciuta) → `422` standard. `PUT` su una ricetta inesistente → `404` `recipe_not_found`.
- Il client, dopo ogni modifica di una ricetta (anche foto, preferita, da provare, eliminazione, alias), chiama `invalidateKitchen`.

### `PATCH /api/recipes/{id}?today=…`

Preferita e da provare, le azioni rapide della scheda. Corpo con una o due chiavi (le altre non cambiano):

```json
{ "is_favorite": true }
```

- `to_try: true` su una ricetta che non lo era imposta `to_try_since` all'ora del server; `to_try: false` lo azzera.
- Risposta `200`: il `Recipe` aggiornato. Chiave sconosciuta o valore non booleano → `422`; ricetta inesistente → `404`.

### `DELETE /api/recipes/{id}?today=…`

`today` obbligatorio (senza → `422`). Elimina la ricetta dal ricettario (FIX-8): da quel momento **non compare più** nella lista, nella ricerca, nei tag e ogni rotta su di lei (scheda, `PUT`, `PATCH`, foto, un secondo `DELETE`) risponde `404 recipe_not_found`; il file della foto si cancella. **Tornano vuoti solo i pasti annunciati dalla conferma**, cioè quelli contati da `future_meals` (slot `recipe` da `today` in avanti, non saltati e non cucinati): `kind = empty`, `recipe_id = null`, `cooked_at = null`, `skipped = false`; persone, porzioni e ospiti restano. I pasti passati, saltati o già cucinati (anche oggi) e gli slot di avanzi **conservano** la ricetta, con le sue righe e valutazioni: servono allo storico del piano e agli usi passati della dispensa (§4.8). Le bozze di Proponimi che la proponevano spariscono (`draft_recipe_id = null`, `draft_reasons = []`) e il suo id esce da `draft_rejected`. Risposta `204`. Prima di chiedere conferma il client legge `future_meals` della ricetta.

### Foto

- `PUT /api/recipes/{id}/photo`: il corpo è **il file dell'immagine** (byte grezzi, non multipart; il `Content-Type` non conta: il tipo si legge dal contenuto). Accettati JPEG, PNG, WebP, GIF (primo fotogramma). Il server la ruota secondo l'EXIF, la riduce a 1600 px sul lato lungo (mai ingrandita), la salva in WebP **senza metadati** in `$MESTOLO_DATA_DIR/photos/` e sostituisce la foto precedente. Risposta `200`: `{ "photo_url": "/api/recipes/12/photo?v=3f9a0c1d2e4b5a69" }`.
  - più di 10 MB o di 40 milioni di pixel → `413` `{"code": "photo_too_large", "params": {"max_bytes": 10485760, "max_pixels": 40000000}}`;
  - non è un'immagine o formato non ammesso → `415` `{"code": "unsupported_photo_type", "params": {"allowed": "jpeg,png,webp,gif"}}`;
  - immagine rovinata → `422` `{"code": "invalid_photo", "params": {}}`;
  - ricetta inesistente → `404` `recipe_not_found`.
- `GET /api/recipes/{id}/photo` (l'URL di `photo_url`): il file WebP (`image/webp`, `Cache-Control: public, max-age=31536000, immutable`). Senza foto → `404` `{"code": "photo_not_found", "params": {"id": 12}}`.
- `DELETE /api/recipes/{id}/photo`: toglie la foto (anche il file). `204`, anche se non c'era.

### `POST /api/ingredients/parse`

Anteprima live del riconoscimento nell'editor (nulla viene salvato). Corpo: `{ "text": "<ingredienti incollati>" }` (≤ 20 000 caratteri). Risposta `200`, una voce per riga non vuota che non è un'intestazione, nell'ordine:

```json
{
  "lines": [
    {
      "group": "Per il condimento",
      "raw_text": "2 zucchine",
      "quantity": 2.0,
      "unit": "piece",
      "ingredient_id": "zucchini",
      "ingredient": { "id": "zucchini", "name_it": "zucchina", "name_en": "zucchini" },
      "note": "",
      "optional": false,
      "display": { "amount": 2.0, "unit": "piece", "whole": 2, "fraction": null, "exact": null }
    }
  ]
}
```

Stessi campi e stesse regole delle righe salvate (alias dell'utente compresi; `ingredient_id: null` = "non riconosciuto"). `group` dà le sezioni.
- `display` (FIX-26): la quantità **da mostrare** (`DisplayQuantity`, sezione "Quantità"), arrotondata al passo più vicino con i passi della scheda ricetta (`preview_quantity` di `app/domain/scaling.py`): "1 lb" = `quantity` 453.6 g → `display` 450 g; 15 oz = 425.25 → 430 g; "1/2 tsp" → ½ (`fraction: "1/2"`). Un numero senza unità vale pezzi. `null` se la riga non ha quantità (q.b.: il client mostra `note`). Solo ciò che si mostra è arrotondato: `quantity` resta il valore esatto che si salva (conversioni, lista, dispensa). `display` c'è solo nell'anteprima: nella ricetta salvata è quello delle porzioni mostrate.

### `PUT /api/ingredients/aliases?today=…`

Correzione del riconoscimento di una riga (`PIANO.md` §4.3): l'utente sceglie un'altra voce del catalogo o "nessuno". La scelta diventa un **alias** sul nome della riga (senza quantità, unità e note: "2 zucchine tonde" e "300 g di zucchine tonde" hanno lo stesso nome "zucchine tonde") e vale per **tutte** le ricette: il server rianalizza subito tutte le righe salvate (`reanalyze_lines`), e l'anteprima la applica dalla chiamata successiva. Serve sia nell'editor di una ricetta nuova sia in quello di una salvata.

```json
{ "line": "2 zucchine tonde", "ingredient_id": "zucchini" }
```

- `today` **obbligatorio** (data locale del client; senza → `422`, FIX-12): i pasti già cucinati delle ricette le cui righe cambiano restano con la dose di prima, come per il `PUT` di una ricetta (D11).
- `line`: il testo della riga (`raw_text`, 1–500 caratteri); `ingredient_id`: id del catalogo, oppure `null` = "nessuno" (la riga resta non riconosciuta, in lista con il testo originale).
- Risposta `200`: `{ "name": "zucchine tonde", "ingredient_id": "zucchini", "lines_updated": 3 }` (`lines_updated` = righe salvate cambiate dalla rianalisi).
- Id sconosciuto → `400` `{"code": "ingredient_not_found", "params": {"id": "unicorn"}}`; riga senza nome (es. solo "q.b.") → `400` `{"code": "line_without_name", "params": {}}`; corpo non valido → `422`.

## Import da link (T12)

Import di una ricetta da un link (`PIANO.md` §4.2, D8): il server legge la pagina e restituisce una **bozza**, che il client mostra nell'editor (`RecipeForm`) già compilata; **nulla viene salvato** finché l'utente non salva con `POST /api/recipes` (righe e passaggi passano dal parser come ogni ricetta). Router `app/api/recipe_import.py`, servizio `app/services/recipe_import.py` (lettura con `recipe-scrapers` + BeautifulSoup), regole pure in `app/domain/recipe_import.py`, scaricamento sicuro in `app/services/url_fetch.py`.

### `POST /api/recipes/import`

Corpo: `{ "url": "https://ricette.giallozafferano.it/Lasagne-alla-Bolognese.html" }` (stringa ≤ 10 000 caratteri, nessun'altra chiave). Risposta `200`, la bozza:

```json
{
  "source_url": "https://ricette.giallozafferano.it/Lasagne-alla-Bolognese.html",
  "title": "Lasagne alla bolognese",
  "language": "it",
  "servings": 8,
  "prep_min": 60,
  "cook_min": 180,
  "tags": ["primi piatti", "forno"],
  "image_token": "3f9a0c1d2e4b5a6978c0d1e2f3a4b5c6",
  "image_preview_url": "/api/recipes/import/images/3f9a0c1d2e4b5a6978c0d1e2f3a4b5c6",
  "ingredients_text": "## Per il ragù\n300 g di carne macinata di manzo\n…",
  "steps_text": "## Ragù\nPer preparare il ragù tritate finemente la cipolla, il sedano e la carota.\n…",
  "duplicates": [ { "id": 12, "title": "Lasagne alla bolognese" } ]
}
```

- `source_url`: l'indirizzo come l'ha scritto l'utente (spazi ai lati tolti); il client lo rimanda in `POST /api/recipes`, che salva anche la forma normalizzata (`recipe.source_url_normalized`) per i doppioni.
- `ingredients_text` / `steps_text`: il testo per l'editor, **a sezioni** (`## Nome`, come `Recipe.ingredients_text`). Le sezioni vengono dalle `HowToSection` dei passaggi o dalle intestazioni HTML della pagina, accettate solo se coerenti (stesso numero di righe, almeno 2 sezioni, nessuna riga senza sezione dopo una che ce l'ha; altrimenti la ricetta resta piatta). Dai passaggi sono tolti i **numeri delle foto** (`span.num-step` di GialloZafferano; altrove solo un numero isolato prima del punto finale); dalle righe degli ingredienti i **prezzi** tra parentesi (`($0.32)` di Budget Bytes). Nessuna riga viene mai persa né trasformata in un'intestazione.
- `servings`: il primo intero di `recipeYield` in 1…99, altrimenti **2**. `prep_min`/`cook_min`: minuti in 1…1440 o `null`; con il solo tempo totale va tutto in `cook_min`.
- `tags`: parole chiave, categoria e cucina della pagina, senza parole generiche ("ricette", "cucina"…), autore, nome del sito e titolo; ripuliti come ogni tag (minuscolo), al massimo 12. La **categoria** (D5) non si deduce: la sceglie l'utente nell'editor.
- `language`: `en` se la pagina è in inglese (`inLanguage` o `<html lang>`), altrimenti `it`.
- `image_token` / `image_preview_url`: l'immagine della ricetta scaricata e convertita in WebP (stesse regole e limiti delle foto), tenuta in `$MESTOLO_DATA_DIR/imports/` finché non si salva (si cancella da sola dopo 24 h); `null` se la pagina non ne ha o non si è potuta scaricare (l'import riesce lo stesso).
- `duplicates`: le ricette **attive** (non eliminate) con lo stesso indirizzo normalizzato (schema `http`/`https`, `www.`, maiuscole dell'host, porta predefinita, `/` finale, frammento, parametri di tracciamento come `utm_*`/`fbclid` e ordine dei parametri non contano), dalla più vecchia. Il doppione è **solo segnalato**: salvare resta possibile.

Errori (codici + parametri, il testo lo traduce il client; dopo un `import_failed` il client apre l'**editor vuoto**):

| HTTP | Corpo | Quando |
|---|---|---|
| 400 | `{"code": "invalid_url", "params": {"problem": "empty\|too_long\|scheme\|no_host\|credentials\|malformed"}}` | l'indirizzo non è un link `http(s)` valido (niente viene scaricato) |
| 400 | `{"code": "import_failed", "params": {"reason": "blocked_address"}}` | l'host è un indirizzo della rete locale (o privato) e non è tra `MESTOLO_IMPORT_ALLOWED_HOSTS` |
| 422 | `{"code": "import_failed", "params": {"reason": "no_recipe"}}` | la pagina non contiene una ricetta leggibile (titolo e ingredienti o passaggi) |
| 422 | `{"code": "import_failed", "params": {"reason": "not_html"}}` | non è una pagina HTML |
| 502 | `{"code": "import_failed", "params": {"reason": "dns\|connection\|timeout\|too_large\|too_many_redirects"}}` | sito irraggiungibile, lento (10 s per operazione, 20 s in tutto), pagina oltre 5 MB, più di 5 redirect |
| 502 | `{"code": "import_failed", "params": {"reason": "http_status", "status": 404}}` | il sito risponde con un errore |
| 422 | errore standard di FastAPI | corpo non valido |

Sicurezza: solo `http`/`https` senza credenziali; l'host è risolto dal server e **ogni** suo indirizzo deve essere pubblico (niente LAN, loopback, link-local…), la connessione va proprio a quell'indirizzo e ogni redirect è ricontrollato. `MESTOLO_IMPORT_ALLOWED_HOSTS` (`host` o `host:porta`, separati da virgole; vuota in produzione) ammette gli host delle pagine di prova (server delle fixture degli E2E, `flow_check`, container della CI). Con `MESTOLO_IMPORT_ONLY_ALLOWED_HOSTS=true` (server degli E2E e container della CI; falsa in produzione) ogni altro host è rifiutato con `blocked_address` prima di risolverlo (FIX-26: niente rete reale nei test, anche per l'immagine di una pagina di prova che punta al sito vero).

### `GET /api/recipes/import/images/{token}`

L'immagine scaricata con una bozza (`image/webp`, `Cache-Control: no-store`), per l'anteprima nell'editor. Token sconosciuto, scaduto o già usato → `404` `{"code": "import_image_not_found", "params": {"token": "…"}}`.

### `PUT /api/recipes/{id}/photo/import`

Dopo il salvataggio della ricetta, l'immagine della bozza diventa la sua foto. Corpo: `{ "token": "<image_token>" }`. Risposta `200`: `{ "photo_url": "/api/recipes/12/photo?v=…" }` (come `PUT /api/recipes/{id}/photo`). Il token vale **una sola volta** (il file temporaneo diventa la foto). Ricetta inesistente o eliminata → `404` `recipe_not_found`; token non valido, scaduto o già usato → `404` `import_image_not_found` (la ricetta resta salvata senza foto). Il client poi chiama `invalidateKitchen`.

## Piano (T20)

Piano settimanale (`PIANO.md` §3 "Piano", §4.5): slot sempre presenti, tipi, persone e nomi degli ospiti, porzioni, "saltato", pasto "fatto" derivato, avanzi, "Aggiungi al piano", "Ripeti una settimana passata". Router `app/api/plan.py`, servizio `app/services/plan.py`, logica pura in `app/domain/plan.py` (settimane, "saltato", copia di una settimana, nomi degli ospiti) e `app/domain/leftovers.py` (avanzi). Lo usano la UI del piano (T21), Proponimi (T25), la dispensa (T31), la lista (T41), le card (T50).

**`today` obbligatorio** su ogni rotta (`?today=YYYY-MM-DD`, data locale del client; senza o non valida → `422` standard): decide il pasto "fatto", dove si può segnare "saltato", i prossimi 14 pasti, le settimane passate e gli slot che si possono riempire. Il server non usa mai la sua data. Settimana = lunedì–domenica; pasti = `lunch` (pranzo) e `dinner` (cena), in quest'ordine.

**Slot sempre presenti.** Ogni lettura (settimana, prossimi pasti) crea le righe `meal_slot` mancanti, vuote, con `people` = `servings` = `household_size` delle impostazioni: ogni pasto ha sempre un `id`. Quando cambia `household_size` (`PATCH /api/settings`), gli slot **vuoti** che avevano ancora il default precedente (`people` = `servings` = vecchio valore, nessun nome di ospite) passano al nuovo.

**Pasto "fatto"** (derivato, mai salvato; regola `is_done` di `app/domain/recipes.py`): slot `recipe`, non `skipped`, con `date < today` **oppure** con `cooked_at`. Un pasto saltato, di avanzi, libero, fuori o vuoto non è mai fatto. Il server non salva nessuno stato "cucinato" tranne `cooked_at`, che scrive solo la modalità cottura (T52).

### Oggetto `Slot`

```json
{
  "id": 31,
  "date": "2026-12-15",
  "meal": "dinner",
  "kind": "recipe",
  "recipe": {
    "id": 12,
    "title": "Pasta e zucchine",
    "category": "first_course",
    "photo_url": null,
    "total_min": 25,
    "deleted": false
  },
  "people": 4,
  "guest_names": ["Anna", "Marco"],
  "servings": 6,
  "skipped": false,
  "cooked_at": null,
  "done": false,
  "can_skip": false,
  "leftovers": {
    "spare_servings": 2,
    "until": "2026-12-17",
    "target": { "date": "2026-12-16", "meal": "lunch" },
    "slot_ids": []
  },
  "leftover_of": null,
  "leftover_issue": null,
  "draft_recipe_id": null,
  "draft_reasons": [],
  "draft": null
}
```

- `kind`: `empty` (vuoto: Proponimi può riempirlo) · `recipe` · `leftover` (avanzi di un altro pasto) · `free` (libero: nessun pasto da pianificare, Proponimi non lo tocca) · `out` (fuori casa).
- `recipe`: la ricetta del pasto (`recipe`) o del pasto d'origine (`leftover`, la ricetta al momento di "Metti negli avanzi"); `null` per gli altri tipi. `deleted: true` = ricetta eliminata dal ricettario (FIX-8): il pasto passato la mostra ancora (titolo), ma senza link alla scheda (che risponde `404`) e non si può assegnare di nuovo; `photo_url` allora è `null`.
- `people`: persone a tavola, 1…`MAX_SERVINGS` (99). `guest_names`: nomi facoltativi di chi c'era (solo un promemoria: nessuna regola li lega a `people`). `servings`: porzioni da cucinare, 1…99 (default = `people`).
- `skipped`: il pasto è saltato (escluso da statistiche, dispensa, card). `cooked_at`: datetime con fuso se cucinato con la modalità cottura (T52), altrimenti `null`.
- `done`: il pasto conta come **fatto** secondo `today` (regola sopra).
- `can_skip`: vero se ora si può segnare "saltato": slot `recipe` con data tra `today − 7` e `today` compresi (`SKIP_WINDOW_DAYS` = 7, `app/domain/plan.py`). Togliere "saltato" (annulla) è sempre possibile: la UI mostra "annulla" quando `skipped` è vero.
- `leftovers` (solo slot `recipe` non saltati, altrimenti `null`) — per la card "Avanzano N porzioni → Metti negli avanzi":
  - `spare_servings`: porzioni avanzate = `servings − people −` le persone degli slot di avanzi già collegati (mai sotto 0);
  - `until`: ultimo giorno in cui si possono mangiare gli avanzi (`date + leftover_days` della ricetta; la cena dello stesso giorno è a 0 giorni);
  - `target`: dove andrebbero con un tocco su "Metti negli avanzi" — il primo slot **vuoto** dopo questo pasto, non prima di `today`, entro `until`, con `people` ≤ `spare_servings`; `null` se non ce n'è (la UI non mostra il tocco). Può stare nella settimana dopo;
  - `slot_ids`: gli slot di avanzi già collegati a questo pasto.
- `leftover_of` (solo slot `leftover`): `{ "slot_id": 30, "date": "2026-12-14", "meal": "dinner" }`, il pasto d'origine; `null` se lo slot d'origine non esiste più.
- `leftover_issue` (solo slot `leftover`, altrimenti `null`): gli avanzi **non vengono mai svuotati in silenzio**; se il pasto d'origine cambia, lo slot resta di avanzi e porta un codice da mostrare (la UI lo traduce, namespace `plan`):
  - `origin_changed`: il pasto d'origine non c'è più, è tornato vuoto, è diventato libero/fuori o ha un'altra ricetta (anche quando la ricetta è stata eliminata e il pasto futuro è tornato vuoto, FIX-8);
  - `origin_skipped`: il pasto d'origine è segnato "saltato";
  - `not_enough_servings`: le porzioni avanzate del pasto d'origine non bastano più per questo slot (contati in ordine di data e pasto).
  Per risolvere l'utente cambia lo slot (es. `kind: empty` o un'altra ricetta) o il pasto d'origine.
- `draft_recipe_id`, `draft_reasons`: la bozza di Proponimi così com'è nel DB (`null` / `[]` senza bozza). Le scrive T25 (forma dei motivi in "Proponimi: dominio"); T20 le espone soltanto e le cancella quando lo slot viene riempito (`kind` diverso da `empty`).
- `draft` (T25): la bozza di Proponimi **da mostrare**, oppure `null`. C'è solo su uno slot `empty` con data ≥ `today` la cui bozza propone una ricetta ancora nel ricettario (una bozza rimasta su un giorno passato non si mostra e "Accetta tutto" non la accetta). Forma e motivi in "Proponimi (T25)". La UI legge solo `draft`; `draft_recipe_id`/`draft_reasons` restano il dato grezzo.

### `GET /api/plan?today=…&week=…`

La settimana mostrata. `week` = lunedì `YYYY-MM-DD` (facoltativo: default la settimana di `today`). Risposta `200`:

```json
{ "week_start": "2026-12-14", "slots": [ "Slot × 14: lunedì pranzo, lunedì cena, …, domenica cena" ] }
```

`week` che non è un lunedì → `400` `{"code": "week_not_monday", "params": {"week": "2026-12-15"}}`.

### `GET /api/plan/upcoming?today=…`

"Aggiungi al piano" (foglio dalla scheda ricetta): i **prossimi 14 pasti** da `today` compreso (pranzo e cena di `today` e dei 6 giorni dopo), in ordine, ciascuno con il suo stato. Risposta `200`: `{ "items": [Slot × 14] }`. Un tocco sceglie lo slot: `PATCH /api/plan/slots/{id}` con `{ "recipe_id": … }`.

### `PATCH /api/plan/slots/{id}?today=…`

La scheda dello slot (`PIANO.md` §4.5): ricetta, persone, nomi degli ospiti, porzioni, "libero", "fuori", "saltato". Corpo con una o più chiavi (le altre non cambiano):

```json
{ "recipe_id": 12 }
{ "kind": "out" }
{ "people": 4, "guest_names": ["Anna", "Marco"] }
{ "skipped": true }
```

- `recipe_id` (intero): assegna la ricetta, lo slot diventa `recipe` (in un tocco, anche da `empty`, `free`, `out`, `leftover` o da un'altra ricetta). `kind` si può omettere o deve essere `recipe`. Ricetta inesistente o eliminata → `404` `recipe_not_found` `{"id": …}`.
- `kind`: `empty|free|out` (anche `recipe` insieme a `recipe_id`, o su uno slot che ha già la sua ricetta). Con `empty`, `free`, `out` lo slot perde ricetta e collegamento agli avanzi, e `skipped` torna falso. `leftover` qui non è ammesso (`422`): gli avanzi si mettono con la rotta dedicata.
- Cambiando ricetta (o tipo) `skipped` torna falso e `cooked_at` si azzera, salvo `skipped` nello stesso corpo. Riempiendo uno slot (`kind` ≠ `empty`) la bozza di Proponimi sparisce (`draft_recipe_id`, `draft_reasons`, `draft_rejected`); anche `kind: empty` la toglie (T25: un pasto proposto trascinato altrove lascia lo slot d'origine vuoto, senza bozza).
- `people` (1…99): se `servings` non è nel corpo e le porzioni erano uguali alle persone, le porzioni seguono le persone (default = persone).
- `servings` (1…99). `guest_names`: lista che **sostituisce** quella salvata; ogni nome ripulito (spazi ai lati e doppi tolti), vuoti e doppioni (maiuscole e accenti non contano) tolti mantenendo l'ordine; al massimo 20 nomi da 40 caratteri (oltre → `422`).
- `skipped: true`: solo su uno slot `recipe` (dopo le altre modifiche del corpo), altrimenti `400` `{"code": "slot_not_skippable", "params": {"kind": "free"}}`; solo per i pasti di `today` e dei 7 giorni prima, altrimenti `400` `{"code": "skip_out_of_range", "params": {"date": "2026-12-20", "from": "2026-12-07", "to": "2026-12-14"}}`. `skipped: false` (annulla) è sempre ammesso.
- Corpo vuoto, chiave sconosciuta, tipo o limite sbagliato → `422`. `kind` diverso da `recipe` insieme a un `recipe_id` → `400` `{"code": "recipe_needs_recipe_kind", "params": {}}`; `kind: recipe` senza `recipe_id` su uno slot senza ricetta → `400` `{"code": "recipe_required", "params": {}}`. Slot inesistente → `404` `{"code": "slot_not_found", "params": {"id": 31}}`.
- Risposta `200`:

  ```json
  { "slot": { "…": "Slot aggiornato" }, "flagged_leftovers": [ { "…": "Slot di avanzi" } ] }
  ```

  `flagged_leftovers`: gli slot di avanzi collegati a questo pasto che dopo la modifica hanno un `leftover_issue` (es. il pasto d'origine ha cambiato ricetta o è tornato vuoto): la UI li segnala (toast); **non vengono svuotati**.
- Il client chiama `invalidateKitchen` dopo ogni modifica del piano.

### `POST /api/plan/slots/{id}/leftovers?today=…`

"Metti negli avanzi" sul pasto `{id}` (l'origine). Corpo facoltativo: `{}` (o nessun corpo) = il primo slot vuoto adatto (`leftovers.target` dello `Slot`); `{ "target_slot_id": 45 }` = uno scelto (tocco prolungato). Lo slot di destinazione diventa `leftover`, con la ricetta del pasto d'origine e `leftover_of` verso di lui; le sue persone non cambiano. Risposta `200`:

```json
{ "slot": { "…": "Slot di avanzi" }, "origin": { "…": "Slot d'origine, con leftovers aggiornato" } }
```

Regole (Lezioni §6.4, `app/domain/leftovers.py`); errori `400` con `{"code": …, "params": …}`:

- l'origine dev'essere un pasto con ricetta: altrimenti `leftovers_need_recipe` `{"kind": "free"}`; **niente avanzi di avanzi**: origine `leftover` → `no_leftovers_of_leftovers`; origine saltata → `origin_skipped`;
- la destinazione dev'essere **vuota** (`target_not_empty`), **dopo** l'origine ed entro `until` (`target_out_of_range` `{"until": "2026-12-17"}`);
- le porzioni avanzate devono bastare per le persone della destinazione: `not_enough_servings` `{"spare": 1, "people": 2}`;
- senza `target_slot_id` e nessuno slot adatto: `no_slot_for_leftovers` `{"until": "2026-12-17"}`.
- Slot d'origine o di destinazione inesistente → `404` `slot_not_found`.

Per togliere gli avanzi: `PATCH` dello slot di avanzi con `{ "kind": "empty" }` (o un'altra ricetta).

### `GET /api/plan/guest-names`

Suggerimenti per i nomi degli ospiti (chip della scheda dello slot): i nomi già usati in qualunque pasto, i più usati prima, a parità in ordine alfabetico (maiuscole e accenti non contano). Non dipende da `today`. Risposta `200`: `{ "items": ["Anna", "Marco"] }`.

### `GET /api/plan/past-weeks?today=…`

"Ripeti una settimana passata": le **ultime 8 settimane** prima di quella di `today` (`PAST_WEEKS` = 8), dalla più recente, **solo quelle con almeno un pasto da copiare** (slot `recipe` con una ricetta non eliminata). Risposta `200`:

```json
{ "items": [ { "week_start": "2026-12-07", "meals": 9, "titles": ["Pasta e zucchine", "Risotto"] } ] }
```

`meals` = pasti con ricetta copiabili; `titles` = i loro titoli senza doppioni, in ordine di giorno e pasto (l'anteprima).

### `POST /api/plan/repeat?today=…`

Copia una settimana passata nella settimana mostrata. Corpo:

```json
{ "source_week": "2026-12-07", "target_week": "2026-12-14" }
```

- Si copiano i **pasti con ricetta** della settimana d'origine (con `people` e `servings`; senza nomi degli ospiti, senza "saltato" né `cooked_at`) **negli slot vuoti** della settimana di destinazione, **stesso giorno e stesso pasto**. Gli slot non vuoti non si toccano; quelli prima di `today` neanche (copiarli li farebbe contare come fatti). Le ricette eliminate non si copiano.
- Gli **avanzi** si copiano solo se si copia anche il loro pasto d'origine (nella stessa settimana) e lo slot di destinazione è vuoto: il nuovo slot di avanzi è collegato al pasto copiato.
- Risposta `200`: `{ "copied": 5, "leftovers_copied": 1, "week": { "week_start": "…", "slots": [Slot × 14] } }` (`week` come `GET /api/plan`). `copied: 0` non è un errore.
- `source_week` o `target_week` non lunedì → `400` `week_not_monday` `{"week": …}`; le due settimane uguali → `400` `{"code": "same_week", "params": {}}`.
- Il client chiama `invalidateKitchen`.

### Per chi legge il piano (T25, T31, T41, T50)

- **Pasti fatti** (dispensa T31, card T50): slot `kind = recipe`, `skipped` falso, e `date < today` oppure `cooked_at` → `app.domain.recipes.is_done(MealRecord(...), today)`. Gli slot di avanzi non generano usi né card.
- **Ricetta di un pasto passato**: `recipe_id` può puntare a una ricetta eliminata (FIX-8): leggerla con `session.get(Recipe, id)` (titolo e righe ci sono). Per assegnare o proporre usare solo `services.recipes.load_recipe`/`active_recipes`.
- **Avanzi**: `kind = leftover`, `recipe_id` = ricetta del pasto d'origine al momento del collegamento, `leftover_of_slot_id` = slot d'origine. Proponimi (T25) li considera pieni (non `empty`).
- Le righe di una settimana si creano con `services.plan.ensure_slots(session, start, end)` (idempotente, sicura con richieste concorrenti).

## Voglie (T23)

Voglie della settimana (`PIANO.md` §3 `week_wishes`, §4.4): **tag**, **parole libere** e **ingredienti da usare** scelti a mano per una settimana, più gli ingredienti da usare **automatici** derivati dalla dispensa. Orientano Proponimi (T25), non sono mai obbligatorie. Router `app/api/wishes.py`, servizio `app/services/wishes.py`, regole pure in `app/domain/wishes.py`. Lo usano la riga "Voglie della settimana" della pagina Piano (T23) e Proponimi (T25).

**`today` obbligatorio** su ogni rotta (`?today=YYYY-MM-DD`, data locale del client; senza o non valida → `422` standard): decide gli ingredienti automatici. `week` = lunedì `YYYY-MM-DD` della settimana (facoltativo: default la settimana di `today`); non un lunedì → `400` `{"code": "week_not_monday", "params": {"week": "2027-09-07"}}`.

### Oggetto `WeekWishes`

```json
{
  "week_start": "2027-09-06",
  "tags": ["pesce"],
  "words": ["al forno"],
  "ingredients": [
    { "key": "zucchini", "ingredient_id": "zucchini", "text": "", "name_it": "zucchina", "name_en": "zucchini" },
    { "key": "erbette di campo", "ingredient_id": null, "text": "Erbette di campo", "name_it": "Erbette di campo", "name_en": "Erbette di campo" }
  ],
  "from_pantry": [
    { "key": "mozzarella", "ingredient_id": "mozzarella", "text": "", "name_it": "mozzarella", "name_en": "mozzarella", "reason": "expiring_soon", "until": "2027-09-08" },
    { "key": "spinach", "ingredient_id": "spinach", "text": "", "name_it": "spinaci", "name_en": "spinach", "reason": "fresh_near_end", "until": "2027-09-07" }
  ]
}
```

- `tags`: chip scelti tra i tag del ricettario (`GET /api/recipes/tags`), ripuliti come i tag delle ricette (`recipes.clean_tags`: minuscolo, spazi singoli, doppioni tolti). Il server non controlla che il tag esista ancora su una ricetta (un tag sparito non trova nulla).
- `words`: parole libere ("pesce", "al forno"), nell'ordine scritto; Proponimi le cerca in titoli, tag e ingredienti con la ricerca di §4.1 ("Proponimi: dominio", `search_prefixes`).
- `ingredients`: gli ingredienti da usare **scelti a mano**, nell'ordine scritto: una voce del catalogo (`ingredient_id`, `text` = `""`) o un testo (`ingredient_id` = `null`, `text` come scritto). `key` = l'identità del prodotto (`shopping.item_key`: id del catalogo o testo normalizzato), la stessa di dispensa e lista. `name_it` / `name_en`: i nomi del catalogo; per un testo entrambi = `text`.
- `from_pantry`: gli ingredienti da usare **automatici**, ricalcolati a ogni lettura dalla dispensa con il `today` del client e **mai salvati** (non si tolgono a mano: si tolgono dalla dispensa, es. "Finito", o passano da soli). Stessi campi di `ingredients` (per un prodotto a testo della dispensa `text` = `key`, il testo normalizzato) più:
  - `reason`: `expiring_soon` = prodotto con scadenza scritta a mano **entro** `EXPIRY_SOON_DAYS` (D4, 5 giorni: da `today` a `today + 5` compresi; un prodotto già scaduto non c'è); `fresh_near_end` = fresco "in casa" negli ultimi `FRESH_NEAR_END_DAYS` (D12, 2) giorni della durata tipica (`shelf_life_days` dall'ultimo allineamento: acquisto, "ce l'ho"…). Se valgono entrambe, `expiring_soon`.
  - `until`: la scadenza (`expiring_soon`) o il giorno in cui il fresco diventa "incerto" (`fresh_near_end`, = allineamento + `shelf_life_days`).
  - Contano solo i prodotti che la pagina Dispensa mostra (almeno un evento fino a `today`), **non** finiti, senza risposta "da comprare" e con una stima non arrivata a zero.
  - Un prodotto già tra gli `ingredients` scelti a mano non si ripete qui.
  - Ordine: per `until`, poi per `name_it`.
  - Valgono solo per le settimane che toccano i giorni da `today` a `today + EXPIRY_SOON_DAYS` (la settimana di `today` e, dal mercoledì in poi, anche la successiva); per le altre settimane `from_pantry` è vuota.

### `GET /api/wishes?today=…&week=…`

Risposta `200`: il `WeekWishes` della settimana. Una settimana mai toccata ha `tags`, `words`, `ingredients` vuoti (nessuna riga creata).

### `PUT /api/wishes?today=…&week=…`

Sostituisce le voglie della settimana (il client manda sempre lo stato intero). Corpo, con **tutte e tre** le chiavi:

```json
{
  "tags": ["pesce"],
  "words": ["al forno"],
  "ingredients": [ { "ingredient_id": "zucchini" }, { "text": "Erbette di campo" } ]
}
```

- `tags`: al massimo `MAX_TAGS` (20) da `MAX_TAG_LENGTH` (40) caratteri dopo la pulizia (oltre → `422`).
- `words`: ogni voce ripulita (spazi ai lati e doppi tolti); una voce con virgole diventa più parole ("pesce, al forno" → `["pesce", "al forno"]`); vuote e doppioni (maiuscole e accenti non contano) tolti mantenendo l'ordine; al massimo `MAX_WORDS` (10) da `MAX_WORD_LENGTH` (40) caratteri (oltre → `422`).
- `ingredients`: ogni voce con **uno solo** tra `ingredient_id` e `text` (entrambi o nessuno → `422`). `ingredient_id` sconosciuto → `404` `{"code": "ingredient_not_found", "params": {"id": "…"}}`. `text`: 1–80 caratteri dopo aver tolto gli spazi; un testo uguale a un nome o sinonimo del catalogo (dopo la normalizzazione) diventa quella voce. Doppioni (stessa `key`) tolti mantenendo il primo; al massimo `MAX_INGREDIENTS` (20) voci (oltre → `422`).
- Chiave mancante o sconosciuta, tipo sbagliato → `422`. Liste tutte vuote = nessuna voglia (ammesso).
- Risposta `200`: il `WeekWishes` aggiornato (con `from_pantry`).
- Il client chiama `invalidateKitchen` (Proponimi e la home dipendono dalle voglie); la query delle voglie sta sotto il prefisso `plan` (`[...queryKeys.plan, 'wishes', today, monday]`), così la ricalcolano anche le mutazioni della dispensa.

### Per Proponimi (T25)

`services.wishes.proposal_wishes(session, today, week_start) -> proposals.Wishes`: `tags`, `words` e `ingredients_to_use` = gli ingredienti scelti a mano **più** quelli di `from_pantry` (`IngredientToUse(ingredient_id=…)` per una voce del catalogo, `IngredientToUse(text=…)` per un testo), senza doppioni. È l'argomento `wishes` di `propose_week` / `change_proposal` ("Proponimi: dominio"). Nessuna regola delle voglie nel servizio di T25.

## Proponimi (T25)

"Proponimi" nella pagina Piano (`PIANO.md` §4.5): **una bozza per ogni slot vuoto** della settimana mostrata, da oggi in avanti; "cambia" su una bozza; "Accetta tutto"; "Scarta le proposte". **Solo ricette di categoria primo, secondo, piatto unico e altro** (D14 a, FIX-15): antipasto, contorno e dolce non diventano mai una bozza (né nel giro, né con "cambia", anche se preferiti, da provare o citati da una voglia), ma restano assegnabili a mano (`PATCH /api/plan/slots/{id}`, "Aggiungi al piano", "Cucina ora"). Router `app/api/proposals.py`, servizio `app/services/proposals.py`. **Nessuna regola di scelta nel servizio**: candidati, punteggio, varietà, motivi e "cambia" sono le funzioni pure di `app/domain/proposals.py` ("Proponimi: dominio"); il servizio costruisce gli ingressi dal DB (ricettario con `active_recipes`, valutazioni con `card_state.valid_ratings`, ultimo pasto fatto con il `today` del client, voglie e ingredienti da usare con `services.wishes.proposal_wishes`) e salva i risultati in `meal_slot` (`draft_recipe_id`, `draft_reasons`, `draft_rejected`).

**`today` obbligatorio** su ogni rotta (`?today=YYYY-MM-DD`, senza o non valida → `422` standard). `week` = lunedì `YYYY-MM-DD` della settimana (facoltativo: default la settimana di `today`); non un lunedì → `400` `{"code": "week_not_monday", "params": {"week": …}}`. Ogni mutazione: il client scrive gli slot della risposta nella cache e chiama `invalidateKitchen` (la lista della spesa segue da sola i pasti accettati; una bozza **non** è un pasto e non entra in lista).

**Bozza** (`Slot.draft`, solo su slot `empty` con data ≥ `today` e ricetta nel ricettario):

```json
{
  "recipe": { "id": 12, "title": "Orata al forno", "category": "main_course", "photo_url": null, "total_min": 35, "deleted": false },
  "reasons": [
    { "code": "wish", "params": { "wish": "pesce" } },
    { "code": "uses_ingredient", "params": { "ingredient_id": "zucchini", "name_it": "zucchina", "name_en": "zucchini" } }
  ]
}
```

- `recipe`: come `Slot.recipe`. `reasons`: al massimo 2, **solo positivi**, nell'ordine del dominio; codici e parametri della tabella "Motivi" di "Proponimi: dominio" (`to_try`, `wish` `{wish}`, `uses_ingredient` `{ingredient_id}` oppure `{text}`, `favorite`, `liked`, `not_cooked_lately` `{days}`, `never_cooked`). Per `uses_ingredient` con `ingredient_id` la risposta aggiunge `name_it` e `name_en` del catalogo (dati, non frasi: la UI scrive il testo); con `text` il testo è quello da mostrare. La frase la scrive la UI (namespace `plan`, `proposals.reason.<code>`).
- Toccare una bozza la accetta: `PATCH /api/plan/slots/{id}` con `{ "recipe_id": draft.recipe.id }` (rotta del piano). Trascinarla (computer) la accetta sullo slot di destinazione e lascia vuoto quello d'origine (`kind: empty`, che toglie la bozza).

### `POST /api/plan/proposals?today=…&week=…` — "Proponimi"

Un **nuovo giro** sulla settimana: per ogni slot `empty` con data ≥ `today` una proposta (`propose_week`, seed nuovo a ogni pressione: una nuova pressione può dare una settimana diversa); su tutti gli altri slot della settimana (passati, `free`, `out`, `leftover`, `recipe`) le bozze rimaste spariscono; `draft_rejected` si azzera ovunque. Gli slot `free`, `out`, `leftover`, `recipe` e quelli passati **non cambiano** in nessun altro campo. Nessun corpo. Risposta `200`:

```json
{ "outcome": "proposed", "proposed": 4, "week": { "week_start": "2028-01-03", "slots": [ "Slot × 14" ] } }
```

- `outcome`: `proposed` (almeno una bozza) · `no_empty_slots` (nessuno slot vuoto da oggi in avanti in quella settimana, anche per una settimana passata) · `no_recipes` (nessuna ricetta proponibile: ricettario vuoto o solo antipasti, contorni e dolci, D14). `proposed` = numero di bozze scritte.

### `POST /api/plan/proposals/slots/{id}/change?today=…` — "cambia"

"cambia" su una bozza (`change_proposal`): la bozza attuale conta come un no (entra in `draft_rejected`), si propone la migliore ricetta successiva per lo stesso slot, escluse quelle scartate **in questo giro**; le bozze degli altri slot contano per la varietà. Le voglie sono quelle della settimana dello slot. Il no non ha effetti permanenti (un nuovo "Proponimi" azzera le scartate). Nessun corpo. Risposta `200`:

```json
{ "outcome": "proposed", "slot": { "…": "Slot con la nuova draft" } }
```

- `outcome`: `proposed` · `no_other_proposal` (nessun'altra ricetta proponibile: lo slot resta vuoto senza bozza, la UI dice "Nessun'altra proposta").
- Slot inesistente → `404` `slot_not_found` `{"id"}`; slot non vuoto o prima di `today` → `400` `{"code": "slot_not_proposable", "params": {"id": 31}}`.

### `POST /api/plan/proposals/accept?today=…&week=…` — "Accetta tutto"

Ogni bozza mostrata della settimana (`Slot.draft` non `null`) diventa un pasto: `kind = recipe`, `recipe_id` = la ricetta della bozza; persone, porzioni e ospiti restano quelli dello slot; la bozza sparisce. Le bozze rimaste su giorni passati o con una ricetta eliminata si tolgono senza diventare pasti. Nessun corpo. Risposta `200`: `{ "accepted": 4, "week": Week }` (`accepted: 0` non è un errore).

### `DELETE /api/plan/proposals?today=…&week=…` — "Scarta le proposte"

Toglie tutte le bozze della settimana (e le scartate del giro); nessun altro campo cambia. Risposta `200`: `{ "discarded": 4, "week": Week }` (`discarded` = slot che avevano una bozza).

## Dispensa (T31)

Pagina Dispensa e stato della dispensa (`PIANO.md` §3 "Dispensa", §4.8). Router `app/api/pantry.py`, servizio `app/services/pantry.py`; tutta la stima sta nel dominio puro: `app/domain/pantry.py` (T30, regole e costanti) e `app/domain/pantry_uses.py` (T31: usi dei pasti fatti e fabbisogno fino a domenica). Il servizio legge prodotti, eventi, piano e catalogo, costruisce gli ingressi e chiama il dominio: **nessuna regola di stima nel servizio**, nessuna quantità salvata. Lo usano la pagina Dispensa (T31), il codice a barre (T32), la lista della spesa (T41), le card (T50), la home (T51), la modalità cottura (T52).

**`today` obbligatorio** su ogni rotta (`?today=YYYY-MM-DD`, data locale del client; senza o non valida → `422` standard).

**Identità di un prodotto**: `item_key` = id del catalogo (`mozzarella`) oppure testo normalizzato (`erbette di campo`: minuscole, senza accenti, spazi singoli; `app.domain.shopping.item_key`), la stessa chiave della lista della spesa (`ListItem.key`). Le rotte di un solo prodotto lo ricevono nel parametro `key` della query (URL-encoded): `?key=erbette%20di%20campo`.

**Regole di lettura** (valgono per la pagina e per `services.pantry.pantry_states`, che usano T41, T50, T51):
- **Eventi**: tutti i `pantry_event` del prodotto con giorno locale (`at` nel fuso del server, `TZ`) **≤ `today`**, in ordine di `at` (poi `id`). Gli eventi dopo `today` non contano (lo stato è quello di `today`).
- **Giorno di un evento nuovo**: lo decide il client. Ogni evento scritto da queste rotte ha `at` = `today` del client con l'ora corrente del server (nel fuso del server): in uso normale è "adesso"; con un orologio finto (E2E) l'evento cade nel giorno del client e l'ordine nella giornata resta quello reale.
- **Usi**: un `Use` per ogni **pasto fatto** (`is_done`: slot `recipe`, non saltato, data < `today` oppure con `cooked_at`) e per ogni prodotto delle sue righe, con la dose della ricetta scalata alle porzioni del pasto (`servings`, T08) nell'unità del prodotto. **Non** generano usi: i pasti saltati (segnare "saltato" **ripristina** la stima, togliere "saltato" la riabbassa: nessun evento da annullare), gli avanzi (la dose è già quella del pasto d'origine, che usa tutte le sue porzioni), i pasti futuri o di oggi non cucinati, le righe facoltative, le righe non riconosciute (in dispensa non si tracciano, §4.3), l'acqua (`NEVER_SHOPPED`). Le ricette **eliminate** contano ancora nei pasti passati (FIX-8: righe lette senza filtrare `deleted_at`). Una riga che non si converte nell'unità del prodotto dà un uso **senza quantità** (abbassa la fiducia, regola 2); una riga "q.b." o "un pizzico" un uso senza quantità con `to_taste` (D9).
- **Ricetta cambiata dopo il pasto** (D11, FIX-12): un pasto fatto conta con la ricetta **com'era quando è stato cucinato**, scalata alle porzioni del pasto (cambiare le porzioni di un pasto passato resta valido). Prima di ogni cambio della dose di una ricetta — `PUT /api/recipes/{id}` (righe o porzioni), `PUT /api/ingredients/aliases`, rianalisi delle righe all'avvio (`PARSER_VERSION` o catalogo nuovi) — il server conserva la versione vecchia (tabella `meal_dose`) per i pasti della ricetta che possono averla usata (`pantry_uses.past_dose_certainty`): **sicura** per un pasto con data < `today` della modifica o già cucinato (`cooked_at`); **incerta** per un pasto del giorno stesso non cucinato e, nella rianalisi all'avvio (il giorno non si conosce), per ogni pasto della ricetta. Un pasto con una versione sicura usa le versioni conservate; altrimenti anche la ricetta attuale. Se le versioni possibili sono più d'una, per ogni prodotto conta quella che ne usa **di più** (`pantry_uses.join_uses`: la quantità nota più grande, più l'uso senza quantità o "q.b." se una versione lo ha): nel dubbio la stima resta la più bassa. Una versione conservata vale solo finché il pasto ha la stessa ricetta. Il fabbisogno fino a domenica usa sempre la ricetta attuale. La regola è la costante `DONE_MEAL_DOSE_RULE` di `app/domain/pantry.py` (`as_cooked` = D11 a; `lowest_estimate` = b; `current` = c).
- **Prodotto a testo** (senza voce del catalogo): tipo `fresh` e durata tipica `TEXT_PRODUCT_SHELF_LIFE_DAYS` (7 giorni), costanti di `app/domain/pantry.py`; unità `piece` salvo quella della prima quantità indicata (`g`, `ml`). Nessuna confezione abituale.
- **Prodotto del catalogo**: unità = `default_unit`, `shelf_life_days` e `usual_package` del catalogo; `kind` e `is_stock` sono quelli salvati (l'utente li cambia). Un prodotto nuovo ha `margin` = `INITIAL_MARGIN`.

### Oggetto `PantryItem`

```json
{
  "item_key": "mozzarella",
  "ingredient_id": "mozzarella",
  "name_it": "mozzarella",
  "name_en": "mozzarella",
  "tab": "fresh",
  "kind": "fresh",
  "is_stock": false,
  "unit": "g",
  "amount": 250.0,
  "shown": { "amount": 250.0, "unit": "g", "whole": 250, "fraction": null, "exact": null, "below": false },
  "level": 1.0,
  "confidence": "high",
  "status": "in_casa",
  "stock_state": "ok",
  "answer": null,
  "reasons": ["purchased"],
  "expires_on": "2027-02-12",
  "expiring_soon": true,
  "last_purchase_on": "2027-02-08",
  "usual_package": null
}
```

- `ingredient_id`: la voce del catalogo, `null` per un prodotto a testo. `name_it` / `name_en`: i nomi del catalogo; per un prodotto a testo entrambi = `item_key` (la UI mette la maiuscola).
- `tab`: la scheda della pagina — `stock` se `is_stock`, altrimenti `fresh` o `long_life` secondo `kind`.
- `kind`: `fresh|long_life`; `is_stock`: scorta; `unit`: `g|ml|piece` (unità di `amount`).
- `amount`: la stima (`PantryState.amount`), `null` = quantità sconosciuta. `shown`: la stessa arrotondata **per difetto** ai passi leggibili per mostrarla, mai più della stima (FIX-20, `app.domain.pantry.shown_estimate`: 136 g → "circa 130 g", 425 ml → "circa 420 ml"; la lista della spesa arrotonda invece per eccesso), `DisplayQuantity` di "Quantità" più `below`; `null` se `amount` è `null`. `below`: vero quando la stima è positiva ma sotto il primo passo dell'unità (0,1 g/ml, ¼ di cucchiaio, ½ pezzo): `shown` è allora quel primo passo e il client scrive "meno di ½" invece di "circa", mai 0 (sembrerebbe finito senza una risposta). `level`: riempimento della barretta, `amount` / quantità dell'ultimo allineamento (o la confezione abituale se quella manca o è 0), tra 0 e 1; `null` se non si può calcolare. **Sono sempre indicazioni.**
- `confidence` (`high|medium|low`), `status` (freschi `in_casa|incerto|finito|sconosciuto`; lunga conservazione `ok|basso|finito|sconosciuto`), `stock_state` (`ok|running_low|finished`), `answer` (`to_buy|finished|null`), `reasons` (codici, "Stima della dispensa"): come `PantryState` del dominio. `finito` nasce solo da una risposta esplicita (regola 10). Una stima portata a zero dai soli usi contati resta `basso` con fiducia `high`/`medium` (non più `low`, D16, FIX-17).
- `expires_on`: scadenza scritta a mano (o `null`); `expiring_soon`: scade entro `EXPIRY_SOON_DAYS` (D4, 5 giorni) o è già scaduto (`pantry.is_expiring_soon`).
- `last_purchase_on`: giorno dell'ultimo acquisto (o `null`). `usual_package`: confezione abituale del catalogo `{amount, unit}` o `null` (la UI offre "confezioni" nel campo quantità solo se c'è).

### `GET /api/pantry?today=…`

La pagina Dispensa. Risposta `200`:

```json
{
  "fresh": [ "PantryItem" ],
  "stock": [ "PantryItem" ],
  "long_life": [ "PantryItem" ],
  "stock_proposal": {
    "open": true,
    "items": [ { "ingredient_id": "coffee", "name_it": "caffè", "name_en": "coffee" } ]
  }
}
```

- Le tre schede di §4.8: **Freschi**, **Scorte**, **Altro a lunga conservazione** (`tab` di ogni prodotto). Ci sono solo i prodotti con almeno un evento fino a `today` compreso. In ogni scheda prima i prodotti non finiti, poi quelli finiti; a parità per `name_it` (maiuscole e accenti non contano).
- `stock_proposal`: la proposta delle scorte tipiche "al primo uso" (§4.8): `items` = le voci del catalogo con `stock_candidate` che non sono già scorte in dispensa, per `name_it`; `open` = la proposta non è stata chiusa e `items` non è vuota. Facoltativa: ignorarla non cambia nulla.

### `GET /api/pantry/product?today=…&key=…`

Un prodotto: `200` con un `PantryItem`. Prodotto che la dispensa non conosce (nessuna riga `pantry_product`) → `404` `{"code": "pantry_product_not_found", "params": {"key": "…"}}`.

### `POST /api/pantry/products?today=…`

"Aggiungi" (§4.8): un prodotto comprato o trovato in casa, dal catalogo o a testo, con quantità e scadenza facoltative. Corpo:

```json
{ "ingredient_id": "mozzarella", "quantity": { "amount": 2, "unit": "piece" }, "expires_on": "2027-02-12" }
{ "label": "Erbette di campo" }
```

- **Uno solo** tra `ingredient_id` (voce del catalogo) e `label` (testo, 1–80 caratteri dopo aver tolto gli spazi): entrambi o nessuno → `422`. Un `label` uguale a un nome o sinonimo del catalogo (dopo la normalizzazione) diventa quella voce. `ingredient_id` sconosciuto → `404` `ingredient_not_found` `{"id": …}`.
- `quantity` (facoltativa): `amount` > 0 (al massimo 100000) e `unit` `g|ml|piece|pack` (pezzi, peso, confezioni). Si converte nell'unità del prodotto con i dati del catalogo (peso al pezzo, densità); `pack` = confezioni abituali (`usual_package`). Non convertibile → `400` `{"code": "quantity_not_convertible", "params": {"unit": "pack", "product_unit": "g"}}`.
- `expires_on` (facoltativa): la scadenza del prodotto (sostituisce quella salvata). Nessuna scorciatoia: una data scritta dall'utente.
- `source` (facoltativo): `manual` (default) o `barcode` (T32).
- Crea il prodotto se non c'è (`margin` = `INITIAL_MARGIN`, non scorta) e scrive un evento **`purchase`** con la quantità (o senza: freschi → "in casa"; lunga conservazione → confezione abituale, regola 1). Risposta `201`: il `PantryItem` aggiornato.

### `POST /api/pantry/product/events?today=…&key=…`

Una risposta o un fatto sul prodotto, in un tocco. Corpo:

```json
{ "type": "finished" }
{ "type": "manual_set", "quantity": { "amount": 500, "unit": "g" } }
{ "type": "running_low", "source": "question" }
```

- `type`: `purchase|have|enough|to_buy|finished|fresh_finished|running_low|manual_set|fresh_uncertain` (§3). La pagina usa `finished` ("Finito"), `have` ("Ce l'ho"), `running_low` ("Sta finendo", scorte) e `manual_set` ("ne ho circa…").
- `quantity` (stessa forma e conversione di "Aggiungi"): **obbligatoria** con `manual_set`, facoltativa con `purchase`, vietata con gli altri tipi (`422`). Con `have`/`enough` la quantità la mette il server: il **fabbisogno fino a domenica** dei pasti pianificati (orizzonte della lista, `null` se nessun pasto lo quantifica), regola 5.
- `source`: `manual` (default) `|list|bulk|barcode|card|check|question`. Le domande urgenti della home (T51) usano `question` (serve per "una volta al giorno"), "Controlla prima di uscire" (T41) `check`, le card (T50) `card`.
- **Taratura** (regola 4): con `have`, `enough`, `to_buy`, `finished`, `fresh_finished` il server calcola prima la stima, poi salva `margin = calibrate(margin, stima, tipo, fabbisogno)` e l'evento.
- `finished`/`fresh_finished` tolgono anche la scadenza salvata (il prodotto non c'è più).
- L'evento conserva i campi del prodotto che cambia (`pantry_event.margin_before`, `expires_on_before`, migrazione 0004; mai nelle risposte): un "Annulla" (card, spunta della spesa) rimette il prodotto com'era (`services.pantry.undo_event`, FIX-14).
- `finito` arriva **solo** da questa rotta con `finished`/`fresh_finished` (risposta esplicita): nessun'altra rotta lo produce.
- `key` sconosciuta: se è un id del catalogo il prodotto si crea (es. "ce l'ho" su una voce mai vista, D3); altrimenti `404` `pantry_product_not_found`. Risposta `201`: il `PantryItem` aggiornato.

### `PATCH /api/pantry/product?today=…&key=…`

Le impostazioni del prodotto dalla sua scheda. Corpo con una o più chiavi (le altre non cambiano):

```json
{ "is_stock": true }
{ "kind": "long_life" }
{ "expires_on": "2027-02-12" }
{ "expires_on": null }
```

- `is_stock` ("Scorta sì/no"), `kind` (`fresh|long_life`, "Fresco / lunga conservazione"), `expires_on` (data, o `null` per toglierla). Corpo vuoto, chiave sconosciuta o `null` su `is_stock`/`kind` → `422`. Prodotto sconosciuto → `404` `pantry_product_not_found`. La stima si ricalcola. Risposta `200`: il `PantryItem`.
- **Non è una risposta** (FIX-25, §4.8 "mai di più"): se con i campi nuovi la stima di `today` direbbe di più che con i vecchi (fiducia più alta, quantità più alta o diventata sconosciuta, non più `incerto`/`basso`/`low`, fuori dalla spesa) — per esempio un fresco "incerto" per una card ignorata o la durata tipica passata che diventa di lunga conservazione, una lunga conservazione comprata senza quantità che diventa fresca, la scadenza tolta a un prodotto scaduto, "Scorta: no" su una scorta con il ritmo superato — il server salva con la modifica un evento `fresh_uncertain` (`source = "manual"`, motivo `doubt_kept`): fiducia `low` ("Da controllare", `incerto` se fresco) e "Controlla prima di uscire" fino al prossimo allineamento (acquisto, "ce l'ho", "Abbastanza", "finito", …). Una modifica che non alza nulla non scrive eventi. Regola: `attribute_change_doubt` in `app/domain/pantry.py`.

### `POST /api/pantry/stock-proposal/confirm?today=…`

Conferma in un tocco una scorta tipica della proposta. Corpo `{ "ingredient_id": "coffee" }`. Il prodotto diventa scorta (creato se manca) e riceve un evento **`have`** (FIX-6: senza, una scorta mai allineata resterebbe "sconosciuta" e finirebbe in "Controlla" a ogni spesa). Voce sconosciuta → `404` `ingredient_not_found`; voce senza `stock_candidate` → `400` `{"code": "not_a_stock_candidate", "params": {"id": "rice"}}`. Risposta `201`: il `PantryItem`.

### `POST /api/pantry/stock-proposal/close?today=…`

Chiude la proposta per sempre ("Fatto"): da lì `stock_proposal.open` è falso. Idempotente. Risposta `204`.

Il client chiama `invalidateKitchen` dopo **ogni** mutazione della dispensa (la lista, la home e le card dipendono dalla stima).

### Per chi legge o scrive la dispensa (T32, T41, T50, T51, T52)

Servizio `app.services.pantry` (stessa logica delle rotte, nessuna regola di stima):
- `pantry_states(session, today) -> dict[item_key, PantryState]`: la stima di **ogni** prodotto della dispensa (anche quelli senza eventi fino a `today`, che risultano `sconosciuto`: per la lista è "mai visto", D3). È l'ingresso `pantry_states` di `shopping.build_list` (T41) e degli stati per card (T50) e domande urgenti (T51).
- `record_event(session, today, item_key, type, *, amount=None, source="manual") -> PantryProduct`: scrive un evento con le regole di `POST /api/pantry/product/events` (giorno del client, fabbisogno fino a domenica per `have`/`enough`, taratura, scadenza tolta con "finito", prodotto del catalogo creato se manca); `amount` già nell'unità del prodotto. `LookupError` se la chiave non è né in dispensa né nel catalogo.
- `ensure_product(session, catalog, item_key, *, unit=None) -> PantryProduct`: la riga del prodotto, creata se manca (catalogo, oppure prodotto a testo con `TEXT_PRODUCT_KIND`). **T41**: la spunta di una riga non riconosciuta crea così il prodotto a testo con `item_key` = `ListItem.key`, poi `record_event(..., "purchase", amount=prefill.amount, source="list")`.
- `needs_until_sunday(session, today) -> dict[item_key, float | None]`: il fabbisogno dell'orizzonte (oggi → domenica) nell'unità del prodotto (`None` = senza quantità).
- **T52 (modalità cottura)**: un pasto del piano cucinato riceve `cooked_at` e conta subito come fatto (nessun lavoro in dispensa). Un "Cucina ora" **fuori piano** è una riga `cooking_session` (migrazione 0005) con le porzioni cucinate e la dose di quel momento: `services.pantry._cooking_meals` la passa a `pantry_uses.join_meal_uses(..., cooking=…)` (`PlannedMeal` con `kind = "recipe"`, `cooked = True`), che la conta come uso con `source = "cooking"`; la sua card finale ignorata rende incerti i freschi come le card dei pasti ("Modalità cottura (T52)").
- **T32 (codice a barre)**: la conferma passa da `POST /api/barcodes/{code}/pantry` (sezione "Codice a barre"), che chiama `add_product(..., source="barcode")` e conserva il codice.

## Codice a barre (T32)

Prodotti comprati fuori lista (`PIANO.md` §4.11), dalla pagina Dispensa ("Aggiungi" → "Codice a barre"). Router `app/api/barcode.py`, servizio `app/services/barcode.py`, regole pure in `app/domain/barcode.py`. Il telefono legge il codice (fotocamera o foto); **è il server a chiedere a Open Food Facts** (mai il browser): `GET <MESTOLO_OFF_BASE_URL>/api/v2/product/<code>.json?fields=…` con `User-Agent: Mestolo/<versione>` (nessun dato personale) e timeout breve (`MESTOLO_OFF_TIMEOUT_SECONDS`, default 4 s). Cache locale nella tabella `product` (§3): un codice già visto non si chiede più a OFF. Nessuna chiamata mentre si digita: solo dopo una lettura.

**Codice valido**: solo cifre (spazi tolti), lunghezza 8, 12, 13 o 14 (EAN-8, UPC-A, EAN-13, GTIN-14). Altrimenti `400` `{"code": "invalid_barcode", "params": {"barcode": "…"}}` su entrambe le rotte, senza chiedere nulla a OFF.

### `GET /api/barcodes/{code}`

Cosa è il prodotto. Nessun `today` (non dipende dal giorno). Risposta `200`:

```json
{ "barcode": "2000320000016", "status": "found", "name": "Penne rigate",
  "ingredient": { "id": "penne", "name_it": "penne", "...": "oggetto Ingredient del catalogo" },
  "quantity": { "amount": 500, "unit": "g" } }
{ "barcode": "2000320000023", "status": "unknown", "name": null, "ingredient": null, "quantity": null }
```

- `status`: `found` (dalla cache o da OFF) o `unknown` (OFF non lo conosce: `404`, `status: 0` o senza nome). Un prodotto `unknown` **non** si mette in cache (OFF potrebbe impararlo); uno `found` sì.
- `name`: il nome OFF (italiano se c'è: `product_name_it`, poi `product_name`, `generic_name_it`, …; al massimo 80 caratteri), oppure quello scritto dall'utente per un codice sconosciuto.
- `ingredient`: la voce del catalogo riconosciuta col parser (`Ingredient` di "Catalogo"), **solo se il suo nome è all'inizio del nome del prodotto** ("Tonno all'olio d'oliva" → tonno, non olio; "Sugo al basilico" → nessuna voce), oppure quella scelta dall'utente l'ultima volta per questo codice. `null` = non riconosciuto: il client propone il nome come testo, con "Cambia".
- `quantity`: il formato della confezione in `g`, `ml` o `piece` (da `product_quantity`/`product_quantity_unit` o dal testo `quantity`: "1 kg", "6 x 125 g", "75 cl", "6 uova"), **solo se** si converte nell'unità della voce riconosciuta (per un prodotto a testo sempre). Il client lo precompila, modificabile; la dispensa lo converte quando salva.
- OFF non raggiungibile (rete, timeout, errore, risposta non JSON) → `502` `{"code": "off_unavailable", "params": {}}`: niente cambia; il client propone l'aggiunta a mano, che conserva comunque il codice.

### `POST /api/barcodes/{code}/pantry?today=…`

"Aggiungi" del prodotto letto. Corpo come `POST /api/pantry/products` ("Dispensa"), senza `source` (è sempre `barcode`):

```json
{ "ingredient_id": "penne", "quantity": { "amount": 500, "unit": "g" }, "expires_on": "2028-03-01" }
{ "label": "Biscotti della nonna", "quantity": { "amount": 400, "unit": "g" } }
```

- Stesse regole e stessi errori di "Aggiungi" (`422`, `404` `ingredient_not_found`, `400` `quantity_not_convertible`): crea il prodotto se manca e scrive un evento **`purchase`** con la quantità e `source: "barcode"`.
- Poi il codice **resta associato** alla scelta dell'utente nella cache `product`: la voce del catalogo (`ingredient_id`, il nome OFF resta) o il nome scritto (codice sconosciuto o prodotto a testo); per un codice mai visto anche la quantità (`g|ml|piece`) come formato. Alla lettura successiva `GET` propone lo stesso prodotto senza chiedere a OFF. Se l'aggiunta fallisce, nulla viene salvato.
- Risposta `201`: il `PantryItem` aggiornato. Il client chiama `invalidateKitchen`.

## Card dei pasti e valutazioni (T50)

Card dei pasti appena fatti e valutazioni (`PIANO.md` §3 `meal_card` e `rating`, §4.8 regola 8, §4.9). Router `app/api/cards.py`, servizio `app/services/cards.py`, regole pure in `app/domain/cards.py` (quali pasti hanno una card, scadenza, chip dei freschi, card ignorate, valutazioni che contano nelle statistiche). Le usano la pagina Oggi (oggi solo la sezione delle card, `src/features/cards/`; la home completa è di T51) e la modalità cottura (T52, card finale). **Nessuna card è obbligatoria**: ignorarla o chiuderla non chiede nulla e non fa mai stimare alla dispensa più di prima.

**`today` obbligatorio** su ogni rotta (`?today=YYYY-MM-DD`, data locale del client; senza o non valida → `422` standard). Una card si identifica con l'**id dello slot** del pasto (`meal_card` è unica per slot).

**Quali pasti hanno una card**: ogni pasto **fatto** secondo `today` (`is_done`: slot `recipe`, non saltato, data < `today` oppure con `cooked_at`). Avanzi, pasti liberi, fuori, vuoti, **saltati** e futuri non ne hanno (segnare "saltato" dopo la fa sparire, con i suoi effetti).

**Card aperta** (`open`): pasto fatto, `today < expires_on` (= data del pasto + `CARD_DAYS` = 2, costante di `app/domain/cards.py`) e non chiusa con la ✕ (`dismissed_at` con giorno ≤ `today`). In pratica: i pasti di **ieri** e quelli di **oggi** cucinati con la modalità cottura. Dopo il verdetto la card resta aperta (dettagli e freschi si possono ancora toccare) finché non scade o non si chiude.

**Risposta** = il verdetto 👍/👎: una sola valutazione `rating` per slot (`recipe_id` = la ricetta del pasto, `date` = la data del pasto), riscritta se il verdetto cambia. La card ha una risposta se lo slot ha una valutazione **per la sua ricetta attuale** (se la ricetta di un pasto passato viene cambiata, la card torna senza risposta). `meal_card.answered_at` registra il primo verdetto; `meal_card.dismissed_at` la chiusura.

**Freschi della card** (chip, `fresh`): i prodotti della dispensa di tipo `fresh` che il pasto usa (gli stessi usi della dispensa: righe riconosciute non facoltative, con la ricetta com'era quando è stato cucinato, D11), con stato diverso da `sconosciuto` e `pantry.shows_on_card` vero (senza quantità, oppure con la stima ≤ `NEAR_ZERO_FRACTION` dell'ultima quantità allineata, regola 9), **più** quelli già segnati finiti da una card a partire dal giorno del pasto (`finished: true`, per poterlo annullare). In ordine di nome italiano.

**Card ignorata** (§4.8 regola 8): una card **senza verdetto** che è scaduta (`today ≥ expires_on`) o è stata chiusa. Non scrive nulla nel DB. Dal giorno `ignored_on` = `expires_on`, oppure, se chiusa prima, il giorno della chiusura ma non prima del giorno dopo il pasto, la stima riceve per ogni fresco che la card mostrava alla fine del giorno precedente un evento **sintetico** `fresh_uncertain` (`source = "card"`, mai salvato) messo **prima** degli altri eventi di quel giorno: il fresco diventa `incerto` (fiducia `low`, motivo `card_ignored`) fino al prossimo allineamento (acquisto, "ce l'ho", "finito", …) e finisce in "Controlla prima di uscire". **Mai `finito`, mai una stima più alta** (P2). Vale per ogni lettura della dispensa (pagina, `pantry_states` della lista e della home, taratura delle risposte): lo fa `services.pantry` da sé, nessun altro task deve aggiungerlo. Una card con verdetto non rende incerto nulla: i chip non toccati restano com'erano ("si tocca quello che è finito", §4.9).

### Oggetto `MealCard`

```json
{
  "slot_id": 31,
  "date": "2027-11-01",
  "meal": "dinner",
  "recipe": { "id": 12, "title": "Lasagne", "photo_url": null, "deleted": false },
  "open": true,
  "expires_on": "2027-11-03",
  "verdict": "liked",
  "details": { "stars": 4, "effort": "right", "notes": null, "make_again": true },
  "fresh": [
    { "item_key": "basil", "name_it": "basilico", "name_en": "basil", "finished": true },
    { "item_key": "mozzarella", "name_it": "mozzarella", "name_en": "mozzarella", "finished": false }
  ]
}
```

- `recipe`: la ricetta del pasto (anche eliminata, FIX-8: `deleted: true`, `photo_url` `null`, nessun link alla scheda).
- `open`: la card si mostra e accetta risposte (regola sopra). `expires_on`: il primo giorno in cui la card non c'è più.
- `verdict`: `liked` (👍) · `disliked` (👎) · `null` (nessuna risposta). `details`: i dettagli facoltativi della valutazione (tutti `null` senza verdetto): `stars` 1–5, `effort` `easy|right|too_complex` (facile / giusta / troppo complicata), `notes` (testo), `make_again` (da rifare).
- `fresh`: i chip dei freschi (sopra). `finished: true` = segnato finito da una card (la UI lo mostra selezionato; un tocco lo annulla).

### `GET /api/cards?today=…`

Le card **aperte**, dalla più recente (giorno decrescente, cena prima del pranzo). Risposta `200`: `{ "cards": [MealCard, …] }` (lista vuota se non ce ne sono: la sezione si nasconde).

### `GET /api/cards/{slot_id}?today=…`

Una card, anche chiusa (`open: false`): la card finale della modalità cottura (T52) dopo aver scritto `cooked_at`. `200` con un `MealCard`. Slot inesistente o pasto senza card (non fatto, saltato, avanzi, …) → `404` `{"code": "card_not_found", "params": {"slot_id": 31}}`.

### `PUT /api/cards/{slot_id}/verdict?today=…`

👍 / 👎 in un tocco. Corpo `{ "verdict": "liked" }` (o `"disliked"`). Scrive (o riscrive) la valutazione dello slot; **nessun evento di dispensa**. `200` con il `MealCard`. Errori: `404` `card_not_found`; card non aperta (scaduta o chiusa) → `409` `{"code": "card_closed", "params": {"slot_id": 31}}`.

### `PATCH /api/cards/{slot_id}/details?today=…`

"Dettagli" (facoltativi, dopo il verdetto). Corpo con una o più chiavi (le altre non cambiano; `null` toglie il valore):

```json
{ "stars": 4, "effort": "right", "notes": "Più besciamella", "make_again": true }
```

- `stars` 1–5; `effort` `easy|right|too_complex`; `notes` fino a 1000 caratteri (spazi in testa e in coda tolti; vuota = `null`); `make_again` booleano. Corpo vuoto o chiave sconosciuta → `422`.
- Senza verdetto → `409` `{"code": "card_not_answered", "params": {"slot_id": 31}}`; card non aperta → `409` `card_closed`; `404` `card_not_found`. `200` con il `MealCard`.

### `POST /api/cards/{slot_id}/fresh/finished?today=…&key=…`

Un tocco su un chip: "è finito". Scrive un evento **`fresh_finished`** con `source = "card"` con le regole di `POST /api/pantry/product/events` (taratura del margine, scadenza tolta): il prodotto diventa `finito` (risposta esplicita, regola 10). `key` = `item_key` di un chip **non** finito della card, altrimenti `400` `{"code": "card_fresh_not_on_card", "params": {"key": "…"}}`. Card non aperta → `409` `card_closed`; `404` `card_not_found`. `200` con il `MealCard`.

### `DELETE /api/cards/{slot_id}/fresh/finished?today=…&key=…`

Annulla il tocco: cancella l'evento "finito" scritto da una card per quel prodotto (il più recente, dal giorno del pasto a `today`) se è ancora la risposta in vigore, e rimette il prodotto **esattamente** com'era prima del tocco (FIX-14): la scadenza tolta dal tocco torna (salvo una scadenza scritta dopo il tocco, che resta) e il margine torna quello di prima (se nessun evento del prodotto è venuto dopo il tocco). `key` non segnato finito da una card → `400` `{"code": "card_fresh_not_finished", "params": {"key": "…"}}`. Card non aperta → `409` `card_closed`; `404` `card_not_found`. `200` con il `MealCard`.

### `POST /api/cards/{slot_id}/dismiss?today=…`

La ✕ della card: la chiude (`dismissed_at`, giorno = `today`). Idempotente; nessuna domanda. Senza verdetto la card conta da lì come **ignorata** (sopra). `404` `card_not_found`; altrimenti `204`.

Il client chiama `invalidateKitchen` dopo **ogni** mutazione di una card (il verdetto cambia le statistiche della scheda e Proponimi, i freschi la dispensa e la lista).

### Statistiche della scheda ricetta

`Recipe.stats` (`liked`, `disliked`, `stars_avg`, `stars_count`) conta le valutazioni della ricetta **valide** (`cards.rating_counts`): senza slot (cottura fuori piano, T52) oppure con lo slot ancora un pasto `recipe` di **quella** ricetta e non saltato. Segnare "saltato" un pasto valutato toglie la sua valutazione dalle statistiche (e la rimette con "annulla"). `times_cooked` e `last_cooked_on` non cambiano (pasti fatti, T10).

### Per chi usa le card e le valutazioni (T25, T51, T52, T53)

- **T51 (home)**: la sezione "Card dei pasti appena fatti" è `MealCardsSection` di `src/features/cards/` (si nasconde da sola senza card); oggi la monta la pagina Oggi provvisoria in `src/features/today/TodayPage.tsx`, che T51 sostituisce.
- **T52 (card finale)**: dopo aver scritto `cooked_at`, `GET /api/cards/{slot_id}` e il componente `MealCardView` (stesse rotte). Una cottura **fuori piano** non ha slot: T52 scrive la sua valutazione con `slot_id = null` (una rotta sua, stessa forma del verdetto), che le statistiche contano già.
- **T25 (Proponimi)** e **T53**: leggere le valutazioni con `services.card_state.valid_ratings(session)` (stesso filtro delle statistiche), scriverle con le rotte sopra.

## Modalità cottura (T52)

Fine di una cottura (`PIANO.md` §4.10). Router `app/api/cooking.py`, servizio `app/services/cooking.py` (lettura delle cotture fuori piano in `app/services/cooking_state.py`), regole pure in `app/domain/cooking.py`. La modalità cottura (`/cook/:id`, `src/features/cooking/`) legge la ricetta con `GET /api/recipes/{id}?servings=N` e **non scrive nulla fino a "Fine"**: uscire prima non cambia niente.

**`today` obbligatorio** su ogni rotta (`?today=YYYY-MM-DD`, data locale del client; senza o non valida → `422` standard).

**A quale pasto appartiene una cottura.** Entrando da un pasto il client manda il suo `slot_id`. Entrando dalla scheda ricetta ("Cucina ora") il client chiede `GET /api/cooking/plan-meal`: se la ricetta è nel piano di **oggi** in un pasto non saltato e non ancora cucinato (pranzo prima della cena), la cottura è di quel pasto; altrimenti è **fuori piano** ("se la ricetta non era nel piano si registra un uso fuori piano", §4.10).

**Fine della cottura** (`POST /api/cooking/finish`):
- **pasto del piano**: lo slot riceve `cooked_at` (giorno = `today` del client, ora del server; una seconda fine non lo sposta) e diventa "fatto" anche oggi (dispensa, statistiche, card); `skipped` torna falso; le **porzioni cucinate** diventano le porzioni del pasto (D13, `COOKED_PORTIONS_RULE` in `app/domain/cooking.py`; gli avanzi collegati si ricalcolano e, se non bastano più, vengono segnalati, mai svuotati);
- **fuori piano**: una riga `cooking_session` (`recipe_id`, `date` = `today`, `cooked_at`, `servings` cucinate, `recipe_servings` e `lines` = la dose della ricetta **in quel momento**, D11). Conta come **uso** in dispensa (`source = "cooking"`, la dose scalata alle porzioni cucinate, `services.pantry._cooking_meals`: la stima scende almeno della dose, mai di più del margine), come **pasto fatto** nelle statistiche della ricetta (`times_cooked`, `last_cooked_on`, filtro "mai cucinate", `services.recipes.meals_by_recipe`) e ha la sua **card finale**. Una modifica successiva della ricetta non cambia la dose contata.

### `GET /api/cooking/plan-meal?today=…&recipe_id=…`

Risposta `200`: `{ "slot": { "id": 31, "date": "2028-04-03", "meal": "dinner", "servings": 2 } }` oppure `{ "slot": null }` (fuori piano). La UI usa `servings` come porzioni iniziali e mostra "Cena di oggi".

### `POST /api/cooking/finish?today=…`

Corpo:

```json
{ "recipe_id": 12, "servings": 4, "slot_id": 31 }
```

- `servings` 1…`MAX_SERVINGS` (99): le porzioni cucinate (il selettore della modalità cottura). `slot_id` facoltativo (`null` o assente = fuori piano). Chiave sconosciuta o limiti → `422`.
- Ricetta inesistente o eliminata → `404` `recipe_not_found` `{"id": 12}`; slot inesistente → `404` `slot_not_found` `{"id": 31}`; lo slot non ha più quella ricetta (cambiata nel frattempo) → `409` `cooking_slot_changed` `{"slot_id": 31}`; slot di un giorno dopo `today` → `400` `cooking_slot_in_future` `{"slot_id": 31}`. Con un errore non si scrive nulla.
- Risposta `200`: la **card finale** (`CookingCard`, sotto). Il client chiama `invalidateKitchen`.

### Oggetto `CookingCard`

Il `MealCard` di "Card dei pasti e valutazioni" con l'id della card: `slot_id` (pasto del piano, `session_id: null`) **oppure** `session_id` (cottura fuori piano, `slot_id: null`, `meal: null`). Stesse regole: aperta fino a `date + CARD_DAYS` esclusa, chip dei freschi usati (con la dose della cottura), una card senza verdetto scaduta o chiusa con la ✕ è **ignorata** e rende incerti i suoi freschi (§4.8 regola 8, anche per le cotture fuori piano: `services.pantry._ignored_cooking_cards`), mai `finito`, mai una stima più alta.

```json
{ "slot_id": null, "session_id": 5, "date": "2028-04-10", "meal": null, "recipe": { "id": 12, "title": "Tabbouleh", "photo_url": null, "deleted": false }, "open": true, "expires_on": "2028-04-12", "verdict": null, "details": { "stars": null, "effort": null, "notes": null, "make_again": null }, "fresh": [ { "item_key": "sage", "name_it": "salvia", "name_en": "sage", "finished": false } ] }
```

La card di un **pasto del piano** si legge e si risponde con le rotte di T50 (`/api/cards/{slot_id}…`). Quella di una **cottura fuori piano** con le rotte sotto, stessa forma e stessi errori di T50 (`card_not_found` e `card_closed` hanno `{"session_id": 5}` nei parametri):

- `GET /api/cooking/sessions/{id}/card?today=…` → `200` `CookingCard` (anche chiusa; `404` `card_not_found` se la sessione non c'è o è di un giorno dopo `today`);
- `PUT /api/cooking/sessions/{id}/card/verdict?today=…` `{ "verdict": "liked" }` → una valutazione `rating` **senza slot** (riscritta se il verdetto cambia), contata sempre nelle statistiche; nessun evento di dispensa;
- `PATCH /api/cooking/sessions/{id}/card/details?today=…` (come T50; senza verdetto `409` `card_not_answered`);
- `POST` / `DELETE /api/cooking/sessions/{id}/card/fresh/finished?today=…&key=…` (fresco finito dalla card, `source = "card"`, e il suo annulla, FIX-14);
- `POST /api/cooking/sessions/{id}/card/dismiss?today=…` → `204`.

Il client chiama `invalidateKitchen` dopo ogni mutazione. Le card delle cotture fuori piano **non** compaiono in `GET /api/cards` (la home): si vedono solo alla fine della cottura.

## Home "Oggi" (T51)

La home (`PIANO.md` §4.9): cinque sezioni nell'ordine, **le vuote nascoste**, nessuna domanda obbligatoria. Router `app/api/home.py`, servizio `app/services/home.py` (solo letture), regole pure in `app/domain/home.py`. La sezione 2 (card dei pasti appena fatti) **non** è qui: è `GET /api/cards` (T50). Le risposte della home passano dalle rotte che esistono già (dispensa, card): nessuna rotta di scrittura nuova.

**`today` obbligatorio** (`?today=YYYY-MM-DD`, data locale del client; senza o non valida → `422` standard). La lettura **non scrive nulla** (nemmeno gli slot del piano mancanti).

### `GET /api/home?today=…`

Risposta `200`:

```json
{
  "meals": [
    { "slot_id": 31, "meal": "lunch", "kind": "recipe", "recipe": { "id": 12, "title": "Pasta e zucchine", "photo_url": null, "deleted": false }, "can_cook": true },
    { "slot_id": 32, "meal": "dinner", "kind": "leftover", "recipe": { "id": 9, "title": "Lasagne", "photo_url": null, "deleted": false }, "can_cook": false }
  ],
  "questions": [
    { "item_key": "rice", "name_it": "riso", "name_en": "rice", "reason": "needed_soon" }
  ],
  "expiring": [
    { "item_key": "mozzarella", "name_it": "mozzarella", "name_en": "mozzarella", "expires_on": "2028-06-08" }
  ],
  "proposal_week": "2028-06-05",
  "stock": [
    { "item_key": "salt", "name_it": "sale", "name_en": "salt", "last_purchase_on": null, "in_list": false }
  ]
}
```

Liste vuote = sezione nascosta (al primo avvio sono tutte vuote).

- `meals` (**1. Cosa si cucina oggi**, `home.today_meals`): pranzo poi cena di `today`, solo slot `recipe` o `leftover` con una ricetta, **non saltati e non ancora cucinati** (un pasto cucinato ha la sua card, sezione 2); vuoti, liberi e fuori non compaiono. `can_cook`: "Cucina ora" pertinente = pasto `recipe` con la ricetta ancora nel ricettario; il link è `/cook/<recipe.id>?slot=<slot_id>` (T52). `recipe.deleted` come in `Slot` (niente link alla scheda).
- `questions` (**3. Domande urgenti**, `home.home_questions` → `pantry.urgent_questions`, regola 12): al massimo `MAX_URGENT` (2) **al giorno**: ogni prodotto già risposto oggi da una domanda (evento con `source = "question"`) occupa uno dei due posti, quindi rispondere non ne fa comparire una terza. Solo i prodotti che la dispensa conosce (almeno un evento fino a `today`). Prima i prodotti che servono ai pasti di **oggi e domani** (anche se domani è nella settimana dopo; pasti `recipe` non saltati e non cucinati) che `needs_check` manderebbe in "Controlla" (`reason = needed_soon`), poi le scorte con ritmo d'acquisto superato (`rhythm_due`) o stima `basso` (`estimate_zero`). Risposte in un tocco con `POST /api/pantry/product/events?key=<item_key>` e `"source": "question"`: **Abbastanza** = `{"type": "enough"}`, **Sta finendo** = `{"type": "running_low"}`, **Finito** = `{"type": "finished"}`. Ignorarle non cambia nulla (il giorno dopo possono tornare). **Pausa D15 (b)** (FIX-16, `pantry.rhythm_question_paused`): dopo un "Abbastanza" o un "ce l'ho" (`enough`/`have`, da qualunque `source`: home, "Controlla prima di uscire", dispensa) la domanda `rhythm_due` su quella scorta non torna per `RHYTHM_QUESTION_PAUSE_DAYS` (7) giorni, contando il giorno della risposta (torna il 7° giorno dopo, se il ritmo è ancora superato). La pausa finisce con qualunque evento successivo del prodotto (un acquisto fa anche ripartire il ritmo; "Sta finendo", "Finito", "da comprare" mandano la scorta tra quelle da comprare). Riguarda solo la domanda: `rhythm_due`, stima e fiducia non cambiano, quindi la scorta resta in "Controlla prima di uscire" fino al prossimo acquisto; le domande `needed_soon` ed `estimate_zero` non sono in pausa.
- `expiring` (**4. In scadenza**, `home.expiring`): i prodotti con scadenza **da `today` a `today + EXPIRY_SOON_DAYS`** (D4, 5 giorni), non finiti, senza "da comprare" e con stima non a zero: **gli stessi** `from_pantry` con `reason = expiring_soon` delle voglie (`wishes.to_use`); un prodotto già scaduto non c'è. Dal più vicino. **"Proponimi qualcosa che li usa"** è solo un link dell'app a `/plan` (o `/plan?week=<proposal_week>` se non è la settimana di `today`): gli ingredienti da usare sono già impostati da soli, non si scrive nulla.
- `proposal_week` (`home.proposal_week`): il lunedì della settimana che quel link apre: quella di `today` se ha ancora un pasto vuoto da `today` in poi (uno slot mai letto è vuoto) o se la settimana dopo è fuori dalla finestra delle scadenze (`wishes.week_in_reach`); altrimenti la settimana dopo. C'è sempre (anche senza scadenze).
- `stock` (**5. Scorte**, `home.stock_row`): tutte le scorte della dispensa (`is_stock`, almeno un evento), prima quelle **mai comprate**, poi quelle comprate da più tempo (`last_purchase_on`), a parità per chiave. `in_list`: la lista le compra già (`needs_check(stato, fabbisogno fino a domenica) == "buy"`: sta finendo, finita, "da comprare", o portata a zero dai soli usi contati, D16). **"Aggiungi alla spesa"** = `POST /api/pantry/product/events?key=<item_key>` con `{"type": "running_low"}`: la scorta resta in dispensa ("sta finendo") ed entra da sola tra quelle da comprare.

Il client chiama `invalidateKitchen` dopo ogni risposta (la home sta sotto il prefisso `today`: `[...queryKeys.today, 'home', today]`).

## Tipi di dominio condivisi (contratto interno, orchestratore, prima dell'ondata 3)

Non è un'API HTTP: è il contratto tra i moduli puri di `backend/app/domain/` che partono in parallelo (T07 parser, T08 porzioni e quantità, poi T10, T40). Definito in `backend/app/domain/types.py`; i campi si aggiungono **solo in modo additivo**, con un default.

- `IngredientId = str` (slug del catalogo), `RecipeId = int`, `SlotId = int`.
- `ParsedLine(raw_text, quantity=None, unit=None, ingredient_id=None, note="", optional=False, group="")`, dataclass immutabile:
  - `quantity`/`unit`: ciò che il parser ha letto (unità del vocabolario `UNITS` del catalogo, es. `g`, `ml`, `tbsp`, `cup`, `clove`, `can`, `piece`; dal FIX-22 una tazza resta `cup` salvo per un ingrediente in `ml`, e un contenitore è `can` — lattina, scatola, barattolo — o `jar` — vasetto); `None` per "q.b." o se assenti (nota `"q.b."` in `note`);
  - `ingredient_id`: `None` = riga non riconosciuta (in lista con il testo originale, non tracciata in dispensa, `PIANO.md` §4.3);
  - `group`: nome della sezione (`""` = nessuna).
- Produttore: `app.domain.ingredient_parser` (T07). Consumatori: `app.domain.scaling` e la parte di aggregazione di `app.domain.shopping` (T08), che **non** importano il parser.

### Parser delle righe (T07, contratto interno per T10, T11, T12, T40)

Funzioni pure di `app.domain.ingredient_parser` (ricevono il `Catalog` e gli alias come argomenti, niente DB):

- `parse_line(text, catalog, *, aliases=None, group="") -> LineParse`: `LineParse(line: ParsedLine, name: str, match)`. `name` è la chiave dell'alias (`ingredient_alias.text`); `match` è `"alias" | "name" | "line" | "fuzzy" | None` (come è stato riconosciuto; `None` = non riconosciuto). Unità del vocabolario `UNITS`; `clove`/`stalk` diventano `piece` se la voce riconosciuta è a pezzi (aglio, sedano).
- `aliases`: `Mapping[str, IngredientId | None]`, testo normalizzato → id, `None` = "nessuno". Un alias verso un id assente dal catalogo è ignorato.
- `parse_ingredients(text, catalog, *, aliases=None) -> tuple[LineParse, ...]`: testo incollato con sezioni (`## Nome` sempre; `…:` se inizia con `Per `/`For ` o è una parola di sezione nota).
- `parse_steps(text) -> tuple[TextLine, ...]` (`TextLine(group, text)`): passaggi con sezioni (basta il `:` finale).
- `split_sections(text, kind)` / `sections_to_text(lines, kind)` con `kind = "ingredients" | "steps"`: round-trip testo ↔ struttura senza perdite (una riga che sembrerebbe un'intestazione si scrive con `\` davanti).
- `catalog_terms(catalog, ingredient_id) -> str`: valore di `recipe_ingredient.catalog_terms` (nomi e sinonimi it/en, separati da spazi, senza doppioni; `""` se `None` o sconosciuto).
- `name_key(text)`: forma normalizzata di un nome (la stessa di `LineParse.name`).
- `strip_to_taste(text)`: il testo senza i segni di "q.b." che il parser legge (`q.b.`, `qb`, `quanto basta`, `to taste`, `a piacere`, `as needed`, anche tra parentesi; parentesi vuote tolte); invariato se non ce ne sono. Lo usa l'etichetta delle righe non riconosciute della lista (FIX-11).
- `PARSER_VERSION`: da cambiare quando una modifica può cambiare il risultato di una riga già salvata.

Servizio `app.services.recipe_lines` (DB): `load_aliases(session)`, `reanalyze_lines(session, catalog, *, aliases=None, change_day=None)` (rianalizza le righe `parser`, aggiorna `catalog_terms` delle righe `user`; prima conserva la dose dei pasti già fatti delle ricette che cambiano, D11, con `change_day` = `today` del client o `None` se non si conosce; fa il commit), `reanalyze_if_needed(session, catalog)` (hook di avvio `recipes.reparse`, priorità 25, solo se catalogo o parser sono cambiati), `parsed_line(row)`, `recipe_dose(session, recipe_id)`, `keep_past_doses(session, before, change_day)` e `past_doses(session, slots)` (FIX-12: le versioni conservate dei pasti fatti, lette dalla dispensa).

## Quantità (forma JSON condivisa, T08)

Non è una rotta: è la forma in cui le API che mostrano quantità (scheda ricetta con `?servings=N`, T10; lista della spesa, T41; modalità cottura, T52) serializzano i tipi di `app/domain/scaling.py` e `app/domain/shopping.py`. Il client li formatta con `src/lib/quantity.ts` (namespace di traduzione `quantity`); il server non manda mai frasi.

- **`DisplayQuantity`** — quantità arrotondata, pronta da mostrare:
  ```json
  { "amount": 1.25, "unit": "kg", "whole": 1, "fraction": null, "exact": null }
  ```
  `unit`: un'unità di `catalog.UNITS` (`g`, `ml`, `piece`, `tbsp`, `tsp`, `cup`, `pinch`, `clove`, `bunch`, `stalk`, `head`, `pack`, `can`, `jar`) oppure `kg`/`l` da 1000 g/ml in su; `whole` + `fraction` (`"1/4"`, `"1/2"`, `"3/4"` o `null`) per cucchiai, tazze e unità contabili ("2½"); `exact`: il valore esatto quando un ingrediente a pezzi è stato arrotondato per eccesso ("2 (1,5)"), altrimenti `null`.
- **`IndicativeQuantity`** — quantità indicativa della lista e quantità precompilata della spunta (`PIANO.md` §4.6):
  ```json
  { "kind": "packages", "display": { "amount": 1, "unit": "pack", "whole": 1, "fraction": null, "exact": null }, "package_size": 6 }
  ```
  `kind`: `about` ("circa 20 g", "circa 1,25 kg"), `amount` ("1 kg": quantità esatta, es. una confezione abituale precompilata), `count` (unità intere: "4" pezzi, "1 mazzetto", "2 teste"), `packages` ("1 confezione da 6": `display.amount` confezioni da `package_size`). `package_size` è `null` tranne che per `packages`.
- **Quantità precompilata** (`Prefill`): `{ "shown": IndicativeQuantity, "amount": 600.0 | null, "unit": "g" }` — `amount` è la stessa quantità nell'unità del prodotto (`default_unit`: `g`, `ml`, `piece`), quella dell'evento `purchase` della dispensa; `null` se non si può sapere (una testa d'aglio): l'acquisto si registra senza quantità.

## Stima della dispensa (contratto interno, T30)

Non è un'API HTTP: è il contratto di `backend/app/domain/pantry.py` per T31 (servizio e pagina), T40 (lista), T50 (card), T51 (home). Tutte funzioni pure; "oggi" è sempre un argomento.

- Ingressi: `Product(item_key, kind, is_stock, unit, margin, shelf_life_days, usual_package=None, expires_on=None)`; `Event(type, on, amount=None, source="manual")` con `on` = giorno **locale**; `Use(on, amount, source="plan"|"cooking", to_taste=False)` con `amount` nell'unità del prodotto (`None` se non convertibile o "q.b."; per "q.b." `to_taste=True`).
- `estimate(product, events, uses, today) -> PantryState(item_key, kind, is_stock, amount, confidence, status, reasons, stock_state, answer, rhythm_due, reference_amount, aligned_on, last_purchase_on, last_question_on, confirmed_on, counted_confidence)` (`confirmed_on`: giorno dell'ultimo `have`/`enough` se è l'ultimo evento del prodotto, D15; `counted_confidence`: la fiducia della stima — giorni, usi, ritmo — quando la stima viene **solo da usi contati** con quantità dopo un allineamento con quantità, senza usi sconosciuti né risposte; `None` altrimenti, FIX-17).
  - `confidence`: `high|medium|low`; `status`: `in_casa|incerto|finito|sconosciuto` (freschi), `ok|basso|finito|sconosciuto` (lunga conservazione); `stock_state`: `ok|running_low|finished`; `answer`: `to_buy|finished|None`.
  - `reasons` (codici `Reason`, li traduce la UI): `never_seen`, `purchased`, `purchased_usual_package`, `purchased_unknown_amount`, `carried_over`, `answered_have`, `answered_enough`, `answered_to_buy`, `answered_finished`, `manual_set`, `running_low`, `card_ignored`, `doubt_kept` (un `fresh_uncertain` non da una card: dubbio conservato dopo una modifica dalla scheda, FIX-25), `unknown_use`, `estimate_zero`, `many_uses`, `not_recent`, `stale`, `rhythm_due`, `shelf_life_passed`, `expired` (+ `needed_soon` per le domande urgenti).
- `needs_check(state, need) -> "none"|"check"|"buy"`: `need` = fabbisogno fino a domenica (`None` = senza quantità, `0` = nessun pasto lo usa: `none` per un prodotto che non è una scorta; per una scorta `buy` con "sta finendo"/finito/da comprare, `check` con ritmo superato, stato `basso`/`incerto`/`sconosciuto` o fiducia `low`, FIX-6). È `prudent_check(state, need)` (la regola 11 alla lettera) con un'eccezione: un `check` diventa `buy` quando `is_counted_shortage(state, need)` (D16, D17, FIX-17). `counts_as_to_buy(decision)`: `check` senza risposta conta tra le voci da comprare.
- `is_counted_shortage(state, need) -> bool` (D16 `COUNTED_SHORTAGE_RULE`, D17 `SHORTAGE_WITH_LOWERING_DOUBT_RULE`): la stima è a zero o sotto `need` (per una scorta anche senza pasti) e viene solo da usi contati (`counted_confidence` `high`/`medium`); i dubbi che possono solo abbassarla (`shelf_life_passed`, `card_ignored`, `expired`, `doubt_kept`, ritmo superato) non la tolgono dalla spesa (D17), salvo il ritmo superato di una scorta (D15: resta `check`). Una stima arrivata a zero così resta `basso` (mai `finito`) e con la fiducia di `counted_confidence`, non `low`.
- `prudent_check(state, need)`: la decisione senza D16/D17; la usano le domande urgenti (regola 12), che quindi non cambiano.
- `calibrate(margin, estimate_before, answer, need=None) -> float`: nuovo margine da salvare in `pantry_product.margin` quando arriva una risposta.
- `purchase_rhythm(dates) -> float|None`, `is_rhythm_due(dates, today)`, `confidence(days, uses, unknown_uses, rhythm_due)`.
- `shows_on_card(state) -> bool` (chip dei freschi nella card), `is_expiring_soon(product, today)` (D4, `EXPIRY_SOON_DAYS`).
- `urgent_questions(states, needs_next_day, stock, today) -> tuple[UrgentQuestion(item_key, reason), ...]` (al massimo `MAX_URGENT`). `rhythm_question_paused(state, today)`: pausa D15 della domanda `rhythm_due` (`RHYTHM_QUESTION_PAUSE_DAYS`).
- Costanti: `INITIAL_MARGIN` (margine di un prodotto nuovo), `EXPIRY_SOON_DAYS` e le altre di §4.8, solo in questo modulo.

## Proponimi: dominio (contratto interno, T24)

Non è un'API HTTP: è il contratto di `backend/app/domain/proposals.py` per **T25** (endpoint e UI). Funzioni pure, deterministiche: "oggi" e il `seed` sono argomenti. T25 costruisce gli ingressi dal DB e salva i risultati; il dominio non salva nulla.

**Ingressi** (dataclass immutabili; i valori chiusi sono gli stessi stringhe di `app/models/enums.py`):
- `Candidate(recipe_id, title, category, tags=(), total_min=None, is_favorite=False, to_try=False, to_try_since=None, ingredient_ids=frozenset(), ingredient_texts=(), ratings=(), last_cooked=None)` — **ogni** ricetta del ricettario (nessun filtro nel servizio: anche quelle cucinate di recente, la penalità la decide il punteggio; le categorie non proponibili le esclude il dominio, vedi `PROPOSABLE_CATEGORIES`):
  - `total_min` = `prep_min + cook_min` (solo quello noto se l'altro manca; `None` se mancano entrambi: nessuna penalità);
  - `ingredient_ids` = `ingredient_id` delle righe riconosciute; `ingredient_texts` = `raw_text` di ogni riga **più** `catalog_terms` delle righe riconosciute (nomi e sinonimi it/en, `app.domain.ingredient_parser.catalog_terms`);
  - `ratings` = `RatingInfo(on, verdict, stars=None, effort=None)` per ogni riga di `rating` della ricetta (`on` = `rating.date`), in qualunque ordine;
  - `last_cooked` = data dell'ultimo **pasto fatto** con la ricetta (slot `recipe`, non `skipped`, data < oggi del client oppure con `cooked_at`; mai gli avanzi), `None` se mai;
  - `to_try_since` = `recipe.to_try_since` come giorno locale: il bonus "da provare" vale finché la ricetta non è cucinata in quel giorno o dopo.
- `WeekSlot(slot_id, on, meal, kind, recipe_id=None, skipped=False, draft_recipe_id=None, draft_rejected=())` — le 14 righe di `meal_slot` della settimana mostrata. `recipe_id`: la ricetta di uno slot `recipe` **e**, per uno slot `leftover`, la ricetta del pasto d'origine (contano entrambi per la varietà).
- `Wishes(tags=(), words=(), ingredients_to_use=())` — `week_wishes` della settimana mostrata; `ingredients_to_use` = `IngredientToUse(ingredient_id=None, text="")` per ogni ingrediente scritto a mano (id del catalogo o testo) **più** quelli automatici della dispensa (T23: in scadenza entro `EXPIRY_SOON_DAYS`, freschi a fine durata). I doppioni contano una volta.

**Categorie proponibili** (D14 a, FIX-15): `PROPOSABLE_CATEGORIES` = `first_course`, `main_course`, `single_course`, `other` (codici di `RECIPE_CATEGORIES`, D5), definito una sola volta in testa al modulo; `is_proposable_recipe(candidate)`. Una ricetta di un'altra categoria (`appetizer`, `side_dish`, `dessert`) non è mai una `Proposal`, né in `propose_week` né in `change_proposal`, qualunque sia il punteggio (da provare, voglie, ingredienti da usare); conta comunque per la varietà (categoria del pasto precedente, usi nella settimana) se è nel piano.

**Funzioni**:
- `propose_week(candidates, slots, *, today, seed, wishes=None) -> tuple[Proposal, ...]` — un nuovo giro: una `Proposal(slot_id, recipe_id, score, reasons)` per ogni slot `empty` con data ≥ `today`, in ordine di pasto (mai slot passati, `free`, `out`, `leftover`, `recipe`). Bozze e `draft_rejected` del giro precedente sono ignorati (il nuovo giro li sostituisce). Nessuna ricetta proponibile → tupla vuota.
- `change_proposal(slot_id, candidates, slots, *, today, seed, wishes=None) -> Change(slot_id, proposal, rejected)` — "cambia": la bozza attuale conta come scartata; `rejected` è il **nuovo** `draft_rejected` da salvare; `proposal` è `None` (`outcome == "no_other_proposal"`) se non resta nessuna ricetta proponibile. Le bozze degli altri slot contano per la varietà. Slot sconosciuto o non proponibile → `SlotNotProposableError(slot_id)` (T25: 400 o 409 secondo le convenzioni).
- `is_proposable(slot, today)`, `score_candidate(candidate, slot, *, wishes=None, context=None, seed=0) -> Score(recipe_id, total, parts, reasons)` (ogni termine del punteggio in `parts`, utile per i test).

**Motivi** (`Proposal.reasons`, al massimo 2, solo positivi, in quest'ordine di priorità) — da salvare in `meal_slot.draft_reasons` con `[r.as_dict() for r in reasons]`, forma `{"code": ..., "params": {...}}`; la frase la scrive la UI:

| Codice | Params | Quando | Esempio di testo |
|---|---|---|---|
| `to_try` | — | da provare e non ancora cucinata | "Da provare" |
| `wish` | `wish` (la voglia come scritta) | un tag della voglia tra i tag, o una parola trovata in titolo, tag o ingredienti | "Voglia: pesce" |
| `uses_ingredient` | `ingredient_id` **oppure** `text` | un ingrediente da usare presente | "Usa le zucchine" |
| `favorite` | — | preferita | "Preferita" |
| `liked` | — | valutazioni positive nel complesso e l'ultima 👍 | "Ti è piaciuta" |
| `not_cooked_lately` | `days` | non cucinata da ≥ 21 giorni | "Non la fai da 30 giorni" |
| `never_cooked` | — | mai cucinata (non mostrato insieme a `to_try`) | "Mai provata" |

**Seed**: per "Proponimi" il servizio usa un seed nuovo a ogni pressione (es. `secrets.randbits(32)`), così una nuova pressione può dare una settimana diversa; per "cambia" qualunque seed va bene (le scartate si accumulano, niente alternanza).

**Ricerca delle voglie**: la **stessa** della ricerca delle ricette di §4.1 (`search_prefixes`): testo normalizzato (minuscole, senza accenti), le parole di almeno 4 lettere perdono una `s` e poi una vocale finali, e ogni parola della voglia deve essere l'**inizio** di una parola del testo ("zucchine" → `zucchin` trova "zucchina"; "polpette" trova "Polpetta"; "al forno" vuole entrambe le parole). Come nel ricettario, "pesce" → `pesc` trova anche "pesche". Prima della ricerca le parole che non descrivono un piatto (`WISH_FILLER_WORDS`: "qualcosa", articoli, preposizioni, congiunzioni, it + en) si tolgono (T25): "qualcosa al forno" (l'esempio di §4.4) cerca "forno"; le altre parole restano tutte richieste ("pasta al forno" non trova "Orata al forno"). Le voglie salvate e il motivo `wish` restano come scritti.

Pesi e soglie: costanti in testa al modulo (`FAVORITE`, `TO_TRY`, `WISH`/`WISH_MAX`, `INGREDIENT_TO_USE`/`INGREDIENT_TO_USE_MAX`, `LONG_WEEKDAY`/`WEEKDAY_MAX_MINUTES`, `SAME_RECIPE_IN_WEEK`, `SAME_CATEGORY_AS_PREVIOUS`, `NOISE_MAX`, `MAX_REASONS`…), definite una sola volta.
## Lista della spesa: dominio (contratto interno, T40)
Non è un'API HTTP: è il contratto di `build_list` in `backend/app/domain/shopping.py` per **T41** (servizio, API e UI della lista), **T43** (Bring!) e **T51** (home). Funzione pura, chiamata **a ogni lettura** della lista (niente "genera/rigenera"): T41 costruisce gli ingressi dal DB e serializza l'uscita, senza toccare il dominio.
```python
build_list(plan_needs, pantry_states, manual_items, today, *,
           catalog, aisle_order, aisle_overrides=None, cart=frozenset()) -> ShoppingList
```
### Ingressi
- `plan_needs: Iterable[PlannedMeal]` — gli slot del piano di **`plan_window(today)`**: da `today − UNRECOGNIZED_LOOKBACK_DAYS` (35 giorni) a domenica della settimana di `today` (FIX-7). Solo quelli dell'orizzonte aggiungono un fabbisogno; quelli **fatti** (`recipes.is_done`: `recipe`, non saltati, prima di oggi o `cooked`) dicono quando una riga non riconosciuta è stata consumata (D10, `last_unrecognized_uses`). `PlannedMeal(slot_id, on, meal, kind, recipe_title="", recipe_servings=1, servings=1, lines=(), skipped=False, cooked=False)`:
  - `on` = `meal_slot.date`, `meal` = `lunch|dinner`, `kind` = `meal_slot.kind` (solo `recipe` aggiunge qualcosa);
  - `recipe_title`, `recipe_servings` (≥ 1) e `lines` (`ParsedLine` delle righe salvate, facoltative comprese: le esclude il dominio) della ricetta; `servings` = `meal_slot.servings` (≥ 1);
  - `cooked` = `meal_slot.cooked_at` non nullo (un pasto di oggi cucinato con la modalità cottura è "fatto").
  - **Orizzonte** (`meals_in_horizon(meals, today)`): slot `recipe`, non `skipped`, non `cooked`, con `today ≤ on ≤ domenica` della settimana di `today` (`horizon(today)`, `week_bounds(day)`). Il lunedì entra la nuova settimana. Gli slot di avanzi, liberi, fuori e vuoti non aggiungono nulla; una bozza di Proponimi non accettata non è un pasto (`kind` resta `empty`).
- `pantry_states: Mapping[item_key, PantryState]` — `pantry.estimate(...)` di **ogni** `pantry_product` (stessi ingressi di T31: "Stima della dispensa"), per `item_key`. Una chiave assente = mai visto dalla dispensa (D3). Le risposte di "Controlla" (`have`/`to_buy`, `source="check"`) arrivano qui come eventi: "ce l'ho" toglie la voce, "da comprare" la sposta tra quelle da comprare.
- `manual_items: Iterable[ManualItem]` — `ManualItem(id, label, ingredient_id=None, aisle="other")` dalle righe aperte di `shopping_manual_item` (più quelle spuntate oggi, che finiscono nel carrello). Chiave = `item_key(ingredient_id, label)`.
- `today: date` — dal client (`?today=`).
- `catalog` — `get_catalog()`.
- `aisle_order: Sequence[str]` — chiavi della tabella `aisle` ordinate per `position`.
- `aisle_overrides: Mapping[item_key, aisle]` — tabella `aisle_override`.
- `cart: Collection[item_key]` — `shopping_cart.item_key` con `date == today`.
### Regole (PIANO.md §4.6, §4.7)
Per ogni voce con un fabbisogno nell'orizzonte (`plan_need`: righe scalate e sommate con T08, facoltative escluse):
| Caso | Sezione |
|---|---|
| `water` (`NEVER_SHOPPED`) | mai, salvo voce a mano |
| riga non riconosciuta, senza stato di dispensa | `buy`, con il testo della riga senza quantità, unità e "q.b." (`label` = `line_label`: "erbette di campo q.b." e "200 g di erbette di campo" sono **una** voce, chiave `erbette di campo`; le note tra parentesi o dopo la virgola restano, FIX-11) |
| riga non riconosciuta con uno stato (spuntata o risposta) | **D10** `UNRECOGNIZED_RULE` (`until_used_check`): segue lo stato come sotto; se però un pasto fatto che la usa cade nel giorno dell'ultimo allineamento (`aligned_on`) o dopo, oppure l'allineamento è prima di `plan_window(today)`, un `none` diventa `check` (`is_used_up`). `always_buy` → sempre `buy`; `until_used_buy` → `buy` invece di `check` |
| mai vista (`pantry_states` senza la chiave o `status == "sconosciuto"`) | **D3** `UNSEEN_RULE` per `kind` (dello stato, se c'è, altrimenti del catalogo): `fresh` → `buy`, `long_life` → `check` |
| altrimenti | `pantry.needs_check(stato, fabbisogno nell'unità del prodotto)` (`None` per le sole righe "q.b."/pizzico): `none` → non in lista, `check`, `buy`; se una parte del fabbisogno non si converte e la dispensa ha una quantità, un `none` diventa `check`, salvo dopo "ce l'ho"/"Abbastanza" senza usi successivi (`answered_present`: la risposta copre tutto il fabbisogno e la voce esce da "Controlla", FIX-17) |
Poi: le **scorte** (`is_stock`) senza fabbisogno con `needs_check(stato, 0)` ≠ `none` ("sta finendo"/finito → `buy`, ritmo superato, stima bassa o a zero, stato incerto o mai allineato, fiducia `low` → `check`, FIX-6; una scorta portata a zero dai soli usi contati → `buy`, D16); le **voci a mano** sempre in `buy` (una voce a mano con la stessa chiave di una voce del piano si unisce a lei e la porta in `buy`); ogni chiave di `cart` va in `cart` (anche se il piano non la chiede più: una voce spuntata non sparisce in giornata).
### Uscita
- `ShoppingList(check, aisles, cart)`:
  - `check: tuple[ListItem]` — "Controlla prima di uscire", nell'ordine dei reparti;
  - `aisles: tuple[AisleGroup(aisle, items)]` — voci da comprare raggruppate per reparto nell'ordine di `aisle_order` (reparti sconosciuti in fondo, mai persi), voci per `label`; solo reparti non vuoti;
  - `cart: tuple[ListItem]` — "Nel carrello", per `label`;
  - `to_buy` (proprietà): le voci di `aisles` in fila;
  - **`items_to_buy`** (proprietà): `check + to_buy`, cioè le voci da comprare **più quelle di "Controlla" senza risposta** — è ciò che inviano "Invia a Bring!" (T43) e propone "Ho fatto la spesa" (D1).
- `ListItem(key, label, ingredient_id, aisle, section, quantity, needed, prefill, uses, manual_ids, need_amount)`:
  - `key`: `item_key` stabile (id del catalogo o testo normalizzato) per spunta, carrello e reparto spostato;
  - `label`: `name_it` del catalogo (il client può usare `name_en` da `ingredient_id`), il testo della riga per le non riconosciute, il testo della voce a mano, la chiave per una scorta scritta a testo;
  - `aisle`: override, altrimenti reparto del catalogo / della voce a mano, altrimenti `other`;
  - `section`: `buy|check|cart`;
  - `quantity: tuple[IndicativeQuantity]` — **da comprare**, indicativa e arrotondata per eccesso sul totale, nell'unità d'acquisto (forma JSON in "Quantità"); se la dispensa ne ha con certezza una parte (stato `in_casa`/`ok`, fiducia non `low`, nessuna risposta "finito/da comprare") la **differenza**; vuota per "q.b." e per le scorte senza fabbisogno;
  - `needed: tuple[IndicativeQuantity]` — il fabbisogno fino a domenica (da mostrare in "Controlla", §4.7);
  - `prefill: Prefill | None` — quantità precompilata della spunta (da `quantity`); `None` = acquisto senza quantità;
  - `uses: tuple[ItemUse(slot_id, on, meal, recipe_title, amounts, to_taste)]` — "a cosa serve", per data e pasto; `amounts` = `DisplayQuantity` del pasto arrotondate per eccesso (vuote se "q.b.");
  - `manual_ids`: id delle voci a mano dietro la voce (per toglierle).
  - `need_amount: float | None` — fabbisogno esatto fino a domenica nell'unità del prodotto (`None` se non quantificato): è l'`amount` dell'evento `have` di "ce l'ho" e il `need` di `pantry.calibrate`.
- Costanti: `UNSEEN_RULE` (D3), `UNRECOGNIZED_RULE` (D10), `UNRECOGNIZED_LOOKBACK_DAYS` e `NEVER_SHOPPED` solo in `app/domain/shopping.py`.

## Lista della spesa (T41)

Pagina Spesa (`PIANO.md` §4.6, §4.7, D1). Router `app/api/shopping.py`, servizio `app/services/shopping.py`. La lista **non è salvata**: ogni lettura chiama `shopping.build_list` (dominio T40, contratto sopra) con gli ingressi letti dal DB; si aggiorna da sola quando cambiano piano, ricette o dispensa. **Nessuna regola della lista nel servizio**, nessun "genera/rigenera". Si salvano solo: voci a mano (`shopping_manual_item`), carrello del giorno (`shopping_cart`), ordine dei reparti (`aisle.position`), voci spostate (`aisle_override`); spunte e risposte diventano **eventi di dispensa** (servizio di T31).

**`today` obbligatorio** su ogni rotta che dipende dal giorno (`?today=YYYY-MM-DD`, data locale del client; senza o non valida → `422` standard). Il client chiama `invalidateKitchen` dopo **ogni** mutazione (la dispensa, la home e le card dipendono dalla lista e viceversa).

**Ingressi di `build_list`** (servizio, `read_list`):
- `plan_needs`: gli slot `recipe` di `plan_window(today)` (da `today − UNRECOGNIZED_LOOKBACK_DAYS` a domenica, FIX-7) con le righe **attuali** della ricetta (`services.pantry.planned_meals`; il fabbisogno usa sempre la ricetta attuale, D11 riguarda solo la dispensa);
- `pantry_states`: `services.pantry.pantry_states(session, today)` (usi dei pasti fatti con le dosi conservate, FIX-12);
- `manual_items`: le voci a mano aperte (`done_at` nullo) e quelle chiuse **oggi** (giorno locale di `done_at` = `today`: sono nel carrello);
- `cart`: le `item_key` di `shopping_cart` con `date == today`, **tranne** quelle che hanno di nuovo una voce a mano aperta (aggiunta dopo la spunta: torna da comprare);
- `aisle_order` (`aisle` per `position`), `aisle_overrides` (`aisle_override`), `catalog`.

### Oggetto `ShoppingItem`

```json
{
  "key": "zucchini",
  "label": "zucchine",
  "name_en": "zucchini",
  "ingredient_id": "zucchini",
  "aisle": "produce",
  "section": "buy",
  "quantity": [ { "kind": "count", "display": { "amount": 4, "unit": "piece", "whole": 4, "fraction": null, "exact": null }, "package_size": null } ],
  "needed": [ "IndicativeQuantity" ],
  "prefill": { "shown": "IndicativeQuantity", "amount": 600.0, "unit": "g" },
  "uses": [
    { "slot_id": 12, "date": "2027-10-05", "meal": "dinner", "recipe_title": "Risotto", "amounts": [ "DisplayQuantity" ], "to_taste": false }
  ],
  "manual_ids": [],
  "need_amount": 600.0,
  "units": ["g", "piece"],
  "purchase": null
}
```

- `key`: `ListItem.key` (id del catalogo o testo normalizzato): identifica la voce in spunta, carrello, "Controlla" e reparto. `label`: `ListItem.label` (italiano: nome del catalogo, testo della riga non riconosciuta o della voce a mano); `name_en`: nome inglese del catalogo (`null` se la voce non è del catalogo). La UI usa `name_en` in inglese, altrimenti `label`, con la maiuscola.
- `section`: `check` ("Controlla prima di uscire"), `buy` (da comprare), `cart` ("Nel carrello", spuntata oggi).
- `quantity` (da comprare), `needed` (fabbisogno fino a domenica, mostrato in "Controlla"), `prefill` (quantità precompilata della spunta, `null` = acquisto senza quantità): forme di "Quantità" (T08). `need_amount`: fabbisogno esatto nell'unità del prodotto (`null` se non quantificato).
- `uses`: "a cosa serve" (pasti dell'orizzonte che la usano, per data e pasto; `amounts` vuote per "q.b."). Arriva con la lista: la UI la mostra solo quando si tocca la voce.
- `manual_ids`: id delle voci a mano dietro la voce (per toglierle con `DELETE /api/shopping/manual/{id}`).
- `units`: le unità offerte per cambiare la quantità comprata (`g|ml|piece|pack`): l'unità del prodotto, `piece` se il catalogo conosce il peso al pezzo, `pack` se c'è una confezione abituale o i pezzi per confezione; per una voce non del catalogo solo `piece`.
- `purchase` (solo nel carrello, altrimenti `null`): `{ "cart_id": 3, "amount": 600.0, "unit": "g", "shown": IndicativeQuantity | null, "tracked": true }` — la quantità registrata in dispensa dall'acquisto (`amount` nell'unità `unit` del prodotto, `null` = senza quantità) e come mostrarla ("4 zucchine", "1 kg"); `tracked` falso se la voce non è entrata in dispensa (voce a mano a testo senza pasti, acqua): la quantità non si cambia.

### `GET /api/shopping?today=…`

Risposta `200`:

```json
{
  "check": [ "ShoppingItem" ],
  "aisles": [ { "aisle": "produce", "items": [ "ShoppingItem" ] } ],
  "cart": [ "ShoppingItem" ],
  "bulk_purchase": true
}
```

- `check`: "Controlla prima di uscire" (in cima, nell'ordine dei reparti); `aisles`: le voci da comprare per reparto, nell'ordine scelto dall'utente, solo reparti non vuoti (il nome del reparto lo traduce la UI: `shopping:aisles.<chiave>`); `cart`: le voci spuntate oggi, per nome.
- Le voci da comprare **più** quelle di `check` (senza risposta) sono `ShoppingList.items_to_buy`: ciò che propone "Ho fatto la spesa" e che invierà "Invia a Bring!" (T43).
- `bulk_purchase`: `BULK_PURCHASE_ENABLED` (D1, `app/domain/shopping.py`): se falso la UI non mostra "Ho fatto la spesa" e la rotta risponde `404`.

Ogni mutazione qui sotto risponde con la **lista aggiornata** (stessa forma di `GET`), così il client può mostrarla subito; deve comunque chiamare `invalidateKitchen`.

### `POST /api/shopping/cart?today=…` — spunta

Corpo: `{ "key": "zucchini" }` oppure `{ "key": "zucchini", "quantity": { "amount": 5, "unit": "piece" } }`.

- La voce deve essere tra quelle da comprare o in "Controlla" (una voce di "Controlla" spuntata è comprata): altrimenti `409` `{"code": "item_not_in_list", "params": {"key": …}}`; già nel carrello oggi → `409` `item_already_in_cart`.
- **Entra in dispensa** con un evento `purchase` (`source = "list"`) e la quantità `quantity` (convertita nell'unità del prodotto) oppure, senza `quantity`, `prefill.amount` (`null` → acquisto senza quantità: freschi "in casa", lunga conservazione confezione abituale, regola 1). Una riga **non riconosciuta** crea il prodotto a testo con `item_key = key` (`services.pantry.ensure_product`), così da lì segue la dispensa (D10). **Non** entrano in dispensa: l'acqua (`NEVER_SHOPPED`) e una voce a mano a testo che nessun pasto usa (non è un prodotto della dispensa, §4.3).
- Le voci a mano dietro la voce si chiudono (`done_at` = giorno del client); una riga in `shopping_cart` (`date = today`, `pantry_event_id`) la mostra "Nel carrello" fino a fine giornata.
- `quantity`: `amount` > 0 (al massimo 100000), `unit` `g|ml|piece|pack`, `pack_size` facoltativo (pezzi per confezione, solo con `pack`). `pack` = `amount × pack_size` pezzi, oppure i pezzi per confezione del catalogo (`package_size`, es. uova 6), oppure la confezione abituale (`usual_package`). Non convertibile → `400` `{"code": "quantity_not_convertible", "params": {"unit": …, "product_unit": …}}`.
- Risposta `201`: la lista.

### `PATCH /api/shopping/cart/{cart_id}?today=…` — cambia la quantità comprata

Corpo: `{ "quantity": { "amount": 2, "unit": "pack" } }` oppure `{ "quantity": null }` (svuotata: acquisto senza quantità). Cambia l'`amount` dell'evento `purchase` della spunta (nessun evento nuovo: la stima si ricalcola). Voce del carrello sconosciuta o non di oggi → `404` `cart_item_not_found`; voce non entrata in dispensa → `409` `purchase_not_tracked`; quantità non convertibile → `400` `quantity_not_convertible`. Risposta `200`: la lista.

### `DELETE /api/shopping/cart/{cart_id}?today=…` — annulla

Solo per le spunte di oggi (fino a fine giornata): toglie l'evento `purchase` della spunta (la stima torna quella di prima; un prodotto che la dispensa non conosceva e che la spunta aveva creato torna sconosciuto, senza riga: FIX-14), riapre le voci a mano chiuse oggi con la stessa chiave e toglie la riga del carrello. Sconosciuta o non di oggi → `404` `cart_item_not_found`. Risposta `200`: la lista.

### `POST /api/shopping/bulk-purchase?today=…` — "Ho fatto la spesa" (D1)

Corpo: `{ "items": [ { "key": "zucchini" }, { "key": "rice", "quantity": { "amount": 1, "unit": "pack" } } ] }` — le voci **rimaste selezionate** del foglio (che propone `check` + da comprare, tutte selezionate). Ogni voce segue le **stesse regole della spunta** (`source = "bulk"`, quantità precompilata o quella indicata). Le voci tolte dal foglio non cambiano: restano in lista, **nessuna** diventa "finita". Prima di scrivere si controllano tutte (tutto o niente): lista vuota o chiavi ripetute → `422`; una chiave non da comprare né in "Controlla" → `409` `item_not_in_list`; quantità non convertibile → `400`. `BULK_PURCHASE_ENABLED` falso → `404` `bulk_purchase_disabled`. Risposta `201`: la lista.

### `POST /api/shopping/check?today=…` — "Controlla prima di uscire"

Corpo: `{ "key": "rice", "answer": "have" }` (ce l'ho) oppure `{ "key": "rice", "answer": "to_buy" }` (da comprare). Scrive l'evento di dispensa `have` / `to_buy` con `source = "check"` (`services.pantry.record_event`: "ce l'ho" porta il fabbisogno fino a domenica, taratura del margine, regola 4); la lista si ricalcola: "ce l'ho" toglie la voce, "da comprare" la sposta tra quelle da comprare. Una voce non in "Controlla" → `409` `item_not_in_check`. Senza risposta la voce resta in "Controlla" e conta tra quelle da comprare (§4.7). Risposta `201`: la lista.

### `POST /api/shopping/manual?today=…` — voce a mano

Corpo: `{ "label": "Detersivo piatti" }` (1–80 caratteri dopo aver tolto gli spazi, altrimenti `422`). Il testo passa dal parser (`parse_line` con gli alias dell'utente): se riconosce un ingrediente la voce ne prende l'id e il reparto (e si unisce alla voce del piano con la stessa chiave), altrimenti reparto `other`. Risposta `201`: la lista.

### `DELETE /api/shopping/manual/{id}?today=…`

Toglie una voce a mano aperta (`manual_ids` della voce). Sconosciuta o già chiusa → `404` `manual_item_not_found`. Risposta `200`: la lista.

### `PUT /api/shopping/aisle-overrides?today=…` — "Sposta in un altro reparto"

Corpo: `{ "key": "zucchini", "aisle": "frozen" }`. La scelta è ricordata per la chiave (`aisle_override`), anche nelle liste dei giorni dopo. Reparto sconosciuto → `404` `aisle_not_found`. Risposta `200`: la lista.

### `GET /api/shopping/aisles` e `PUT /api/shopping/aisles`

L'ordine dei reparti (pagina "Reparti" della lista). `GET` → `200` `{ "aisles": ["produce", "bakery", …] }` nell'ordine scelto. `PUT` con `{ "order": ["bakery", "produce", …] }`: **tutte** le chiavi esistenti, ognuna una volta, altrimenti `400` `{"code": "aisle_order_invalid"}`; risposta `200` `{ "aisles": [...] }`.

### Per chi usa la lista (T43, T51, T53)

Servizio `app.services.shopping` (nessuna regola della lista: solo ingressi e scritture):
- `read_list(session, today) -> ListReading`: `.shopping` è la `ShoppingList` del dominio (`items_to_buy` = da comprare + "Controlla" senza risposta, con `ListItem.quantity` come specifica: è ciò che invia **T43**), `.cart_rows` le righe del carrello di oggi per chiave.
- `tick(session, today, key, quantity=None, *, source="list")`, `bulk_purchase(session, today, items)`, `answer_check(session, today, key, answer)`, `add_manual(session, label)`: le stesse operazioni delle rotte (sollevano `ShoppingError` con `status`, `code`, `params`).
- **T51**: "aggiungi alla spesa" di una scorta = evento `running_low` della dispensa (`POST /api/pantry/product/events`), niente voce a mano (nota di T40): la scorta entra da sola tra quelle da comprare.

## Bring! (T43)

"Invia a Bring!" (`PIANO.md` §4.12, D2): **a senso unico** e **best effort**. Router `app/api/bring.py`, servizio `app/services/bring.py` (client `BringApiClient` sulla libreria non ufficiale `bring-api`), scelta della lista in `app/domain/bring.py` (`choose_list`). Mestolo **aggiunge** le voci a una lista dell'account; ciò che si spunta in Bring! non torna indietro (la dispensa si aggiorna con "Ho fatto la spesa", D1). Nessuna scrittura in Mestolo, qualunque cosa risponda Bring!.

- **Credenziali solo dall'ambiente**: `BRING_EMAIL`, `BRING_PASSWORD` (mai nel DB, nei log o nelle risposte). Senza una delle due, `GET /api/settings` dice `bring_available: false` (la pagina non mostra il pulsante né la riga del menu) e ogni rotta qui sotto risponde `404` `{"code": "bring_not_configured"}`.
- **Client finto**: con `MESTOLO_BRING_CLIENT=fake` (default `bring-api`) il server usa `app/services/bring_fake.py` invece di Bring!: un account con le liste `Casa` (`fake-home`, riceve le voci in memoria) e `Non risponde` (`fake-broken`, fallisce come una rete assente). Solo per E2E, `flow_check` e sviluppo; servono comunque le due variabili (un valore qualunque).
- **Errori di Bring!** → `502` `{"code": "bring_failed", "params": {"reason": "network" | "auth" | "response"}}`: `network` = Bring! non raggiungibile (rete, DNS, timeout di 15 s), `auth` = credenziali rifiutate, `response` = risposta con un errore o illeggibile. La lista di Mestolo resta com'è e continua a funzionare.

### `GET /api/bring/lists`

Le liste dell'account (il menu impostazioni sceglie dove va la spesa). Risposta `200`:

```json
{ "lists": [ { "id": "9b3ba561-…", "name": "Casa" } ] }
```

`id` è il `listUuid` di Bring!: è il valore da salvare in `bring_list` con `PATCH /api/settings`.

### `POST /api/bring/send?today=…` — "Invia a Bring!"

Corpo: le voci **da comprare più quelle di "Controlla" senza risposta** (`ShoppingList.items_to_buy`: `check` + le voci di `aisles` di `GET /api/shopping`), con i testi scritti dal client nella lingua della UI (gli stessi della pagina):

```json
{ "items": [ { "key": "zucchini", "name": "Zucchine", "spec": "circa 600 g" }, { "key": "salt", "name": "Sale", "spec": "" } ] }
```

- `key`: `ShoppingItem.key`; `name`: il nome mostrato (1–200 caratteri dopo aver tolto gli spazi); `spec`: la quantità indicativa (`quantity`) formattata, `""` se non c'è (q.b., scorte). Lista vuota, chiavi ripetute o nome vuoto → `422`.
- Il server decide **cosa** si invia: le chiavi devono essere **esattamente** quelle di `items_to_buy` di `today`; altrimenti (la lista è cambiata da quando la pagina l'ha letta) `409` `{"code": "shopping_list_changed"}` e non si invia nulla.
- **Lista di destinazione** (`choose_list`): quella di `bring_list` (per id o, per un valore scritto prima di T43, per nome); se non è scelta e l'account ha **una sola** lista, quella. Altrimenti `400` con `bring_list_not_chosen` (più liste, nessuna scelta), `bring_list_not_found` (la lista scelta non c'è più) o `bring_no_lists` (account senza liste); non si invia nulla. Mai un'altra lista in silenzio.
- Le voci si **aggiungono** alla lista ("da comprare"); una voce già presente in Bring! dovrebbe essere aggiornata con la nuova specifica (comportamento di Bring!, verificato solo con dati finti). Le voci tolte da Mestolo dopo un invio restano in Bring!.
- Risposta `200`: `{ "sent": 5, "list": { "id": "9b3ba561-…", "name": "Casa" } }`. Non cambia piano, lista, dispensa né card: il client **non** chiama `invalidateKitchen`.

## Dati di esempio (T53)

"Carica dati di esempio" nello stato vuoto del ricettario (`PIANO.md` §5.1, §8 T53) e `make seed-demo`. Router `app/api/demo.py`, caricatore `app/services/demo.py`, regole pure sulle date in `app/domain/demo.py`, contenuto in `backend/app/seed/demo.yaml`: ~18 ricette a sezioni con categorie (D5) e tag, due settimane di piano (la precedente e quella di `today`), una dispensa avviata, qualche valutazione. **Il caricatore passa dalle rotte pubbliche di questo file** (le stesse del frontend: ricette, piano, avanzi, card, dispensa), mai dal database: la rotta lo esegue sulla stessa applicazione in processo (`httpx2.ASGITransport`), `make seed-demo` via HTTP contro un'istanza (`scripts/seed_demo.py`).

### `POST /api/demo?today=…`

`today` obbligatorio (data locale del client; senza → `422`). Nessun corpo. Carica i dati relativi a `today`:

- **ricette**: quelle di `demo.yaml` che mancano (riconosciute dal **titolo esatto**), con preferite e "da provare";
- **piano**: la settimana prima di quella di `today` come scritta (anche un pasto con ospiti, uno di avanzi, uno fuori, uno libero); la settimana di `today` per i giorni prima di `today`; da `today` in poi **solo le cene** (`FUTURE_MEALS` di `app/domain/demo.py`): i pranzi restano vuoti per Proponimi e la lista ha le cene fino a domenica. Si riempiono **solo gli slot vuoti**; gli avanzi solo se il pasto d'origine ha ancora la sua ricetta;
- **valutazioni**: il 👍/👎 (e i dettagli) di alcuni pasti passati, con le rotte delle card (`today` = il giorno dopo il pasto, quando la card è aperta), solo su card **senza verdetto**;
- **dispensa**: scorte tipiche confermate dalla proposta (`stock-proposal/confirm`), due spese con `POST /api/pantry/products` nei giorni passati (alcune con quantità, una mozzarella con scadenza a `today + 3`), olio come scorta, proposta delle scorte chiusa. Un acquisto si scrive solo se l'ultimo acquisto del prodotto è prima del suo giorno; una scorta solo se il prodotto non lo è già.

**Idempotente**: una seconda chiamata non scrive nulla (tutti i conteggi a 0) e non cambia nulla; dopo una chiamata interrotta aggiunge solo ciò che manca. Le chiamate concorrenti si eseguono una alla volta.

Risposta `200`, quanto è stato scritto:

```json
{ "recipes": 18, "meals": 23, "ratings": 5, "pantry": 30 }
```

- Il ricettario contiene ricette che **non** sono di esempio → `409` `{"code": "recipe_book_not_empty", "params": {"recipes": 3}}` e nulla viene scritto (un ricettario vero non riceve mai dati di esempio). Il pulsante si mostra solo con il ricettario vuoto.
- Una rotta interna risponde con un errore (bug) → `500` `{"code": "demo_failed", "params": {"step": "POST /pantry/products", "status": 400}}`; ciò che era già scritto resta e una nuova chiamata completa il resto.
- Il client chiama `invalidateKitchen` dopo la risposta (ricette, piano, dispensa, lista e home cambiano insieme).

### `make seed-demo`

Stesso caricatore, via HTTP. Istanza: `MESTOLO_SEED_URL` (indirizzo esplicito), altrimenti il backend di `make dev` (`http://127.0.0.1:$MESTOLO_DEV_API_PORT`, default 8000). Se quella porta è `MESTOLO_HOST_PORT` (il container, default 8080) lo script si rifiuta: il container solo con `MESTOLO_SEED_URL`. "Oggi" = la data locale della macchina che lo esegue (il client), oppure `MESTOLO_SEED_TODAY=YYYY-MM-DD`. Esce con `0` (anche se non c'era nulla da scrivere), `1` (ricettario con altre ricette, istanza irraggiungibile o errore), `2` (indirizzo o data non validi).
