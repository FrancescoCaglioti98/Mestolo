# Decisioni tecniche

Una riga per decisione tecnica non ovvia: data · decisione · motivo. Le decisioni di prodotto stanno in `PIANO.md` §0.

- 2026-12-11 · (T01) `recipe-scrapers==15.14.0`, `beautifulsoup4==4.15.0` e `pillow==13.0.0` restano in `backend/pyproject.toml` fin dallo scaffold; tolto solo `extruct` come dipendenza diretta · `uv.lock` resta quello collaudato di riuso/02 e T12 non deve toccarlo; `extruct` resta installato solo come dipendenza transitiva di `recipe-scrapers` (nessun codice lo importa).
- 2026-12-11 · (T01) `frontend/package.json` e `package-lock.json` copiati interi da riuso/04 (anche Radix, lucide-react e `@playwright/test`, che userà T03/T04); tolti solo gli script `e2e`, `e2e:install` e il controllo di `tsconfig.e2e.json` · un lock rigenerato a mano non è collaudato; gli script tolti puntavano a file che arrivano con T03.
- 2026-12-11 · (T01) La route `/` mostra una pagina iniziale minima (`src/app/StartPage.tsx`) **solo finché nessuna feature dichiara `/`** · T04 e T51 possono aggiungere la home senza modificare il router dello scaffold.
- 2026-12-11 · (T01) Token di design (colori, raggi, tema) non copiati nello scaffold: `tailwind.config.ts` e `src/index.css` minimi · appartengono al design system di T04 con il loro test di contrasto.
- 2026-12-11 · (T01) I target `make e2e`, `flow-check`, `build`, `build-multiarch`, `ci`, `seed-demo` escono con codice 1 e un messaggio che nomina il task che li porta · nessun target deve fingere di passare.
- 2026-12-11 · (T01) Formato degli errori dell'API: `{"detail": {"code": "<codice>", "params": {…}}}` (con `HTTPException(status, detail={...})`); la validazione di FastAPI (422) resta nel suo formato standard · il server restituisce codici + parametri, mai frasi (CLAUDE.md); un solo formato da leggere in `lib/api.ts`.
