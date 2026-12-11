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

- `household_size`: persone di casa, intero da 1 a `MAX_SERVINGS` (99, `app/domain/limits.py`; lo stesso massimo dello stepper delle porzioni nel frontend, `src/lib/limits.ts`). Default 1. È il default di `meal_slot.people` (T20).
- `language`: `it|en`, lingua della UI. Default `it`. Il client la applica all'avvio (la copia in `localStorage` serve solo a disegnare la prima schermata già nella lingua giusta).
- `bring_list`: nome della lista di Bring! a cui inviare la spesa (T43), oppure `null` (non scelta).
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

## Tipi di dominio condivisi (contratto interno, orchestratore, prima dell'ondata 3)

Non è un'API HTTP: è il contratto tra i moduli puri di `backend/app/domain/` che partono in parallelo (T07 parser, T08 porzioni e quantità, poi T10, T40). Definito in `backend/app/domain/types.py`; i campi si aggiungono **solo in modo additivo**, con un default.

- `IngredientId = str` (slug del catalogo), `RecipeId = int`, `SlotId = int`.
- `ParsedLine(raw_text, quantity=None, unit=None, ingredient_id=None, note="", optional=False, group="")`, dataclass immutabile:
  - `quantity`/`unit`: ciò che il parser ha letto (unità del vocabolario `UNITS` del catalogo, es. `g`, `ml`, `tbsp`, `clove`, `piece`); `None` per "q.b." o se assenti (nota `"q.b."` in `note`);
  - `ingredient_id`: `None` = riga non riconosciuta (in lista con il testo originale, non tracciata in dispensa, `PIANO.md` §4.3);
  - `group`: nome della sezione (`""` = nessuna).
- Produttore: `app.domain.ingredient_parser` (T07). Consumatori: `app.domain.scaling` e la parte di aggregazione di `app.domain.shopping` (T08), che **non** importano il parser.
