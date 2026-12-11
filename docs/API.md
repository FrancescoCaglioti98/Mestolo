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
