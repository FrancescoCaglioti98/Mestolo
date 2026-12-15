# Linee guida UI (design system)

Riferimento per chi costruisce le schermate di Mestolo. Le regole di prodotto sono in `PIANO.md` §5; qui c'è **come** applicarle con il codice che esiste. Tutti i componenti si vedono e si provano nella pagina interna **`/design`** (non è nella navigazione: si apre dall'indirizzo).

## Principi

- **Mobile-first**: si progetta per 390 px di larghezza e poi si allarga. Breakpoint unico per la struttura: `md` (768 px) — sotto c'è la barra in basso, sopra la barra laterale.
- **Aree tattili ≥ 44 px** (`min-h-touch`, `size-11`): ogni pulsante, link di navigazione, scheda, chip selezionabile e campo di testo. L'E2E `e2e/shell.spec.ts` lo controlla sulla shell, nel menu impostazioni e su `/design`; i componenti lo garantiscono da soli (non esiste una taglia "piccola").
- **Bottom sheet al posto dei modali su telefono**: `Sheet` per scelte e moduli brevi, `Dialog` per una decisione (su telefono anche il `Dialog` è ancorato in basso).
- **Schermate corte, solo ciò che serve** (`PIANO.md` §1, §5): a 390×844 le azioni principali si vedono senza scorrere; ogni pulsante, campo o stato serve a un flusso; niente pulsanti per ricalcolare ciò che l'app ricalcola da sola; le impostazioni si salvano al tocco.
- **Mai dati vecchi mostrati come attuali** (Lezioni §5): dopo una modifica mostra subito il valore nuovo (aggiornamento ottimistico, come `useUpdateSettings`) oppure "Aggiornamento…" finché il server non risponde; ogni mutazione di cucina chiama `invalidateKitchen` (`src/lib/queryKeys.ts`).
- **Il colore non è mai l'unico segnale**: un chip di stato ha sempre un testo (e di solito un'icona).
- **Nessun testo nel codice**: tutto da `src/locales/{it,en}/<namespace>.json` (vedi "Testi").
- Animazioni brevi (150–200 ms), solo in entrata, disattivate con `prefers-reduced-motion`.

## Dove sta cosa

| Cosa | Dove |
|---|---|
| Token (colori, raggio, ombre) | `frontend/src/index.css` (variabili CSS) + `frontend/tailwind.config.ts` (nomi delle utility) |
| Componenti | `frontend/src/components/ui/` — si importano da `../../components/ui` (`index.ts`) |
| Unione di classi | `cn()` in `frontend/src/lib/cn.ts` (clsx + tailwind-merge: l'ultima classe vince) |
| Shell (navigazione, layout) | `frontend/src/app/AppShell.tsx`, sezioni in `frontend/src/app/navigation.ts` |
| Menu impostazioni | `frontend/src/features/settings/` (`SettingsMenu`, `SavedLanguage`, `api.ts`), namespace `settings` |
| Limiti condivisi con l'API | `frontend/src/lib/limits.ts` (`MAX_SERVINGS`, uguale a `backend/app/domain/limits.py`) |
| Ricettario (T11) | `frontend/src/features/recipes/` (lista, scheda, editor `RecipeForm`), namespace `recipes`; `src/lib/recipeText.ts` (durate e temperature nei passaggi), `src/lib/today.ts` (`localToday()` per `?today=`), `src/lib/useDebouncedValue.ts` |
| Piano (T21) | `frontend/src/features/plan/` (`PlanPage` con settimana e griglia, `SlotCard`, `SlotSheet`, `RecipePicker`, `RepeatWeekSheet`, `AddToPlanSheet` usato dalla scheda ricetta), namespace `plan`; dati e cache in `api.ts` (`planKeys`, `applySlots`, mutazioni con `planMutationKey`), messaggi d'errore dai codici dell'API in `format.ts` |
| Pagine segnaposto | `frontend/src/app/PlaceholderPage.tsx`, usata da `features/<sezione>/routes.tsx` |
| Pagina di riferimento | `frontend/src/features/design/` → `/design` |
| Helper di test | `frontend/src/test/render.tsx` (`renderUi`, `renderApp`); E2E: `e2e/support/toast.ts` |

## Token

Colori come triplette HSL in `index.css`, usati da Tailwind come `hsl(var(--nome) / <alpha>)`: funzionano anche le opacità (`bg-primary/90`, `border-border/60`). **Non usare i colori della palette Tailwind** (`bg-orange-600`, `text-neutral-500`…): solo i token, così il tema scuro funziona da solo.

| Token (utility) | Uso |
|---|---|
| `background` / `foreground` | sfondo della pagina / testo principale |
| `surface` | card, sheet, barre di navigazione |
| `muted` / `muted-foreground` | sfondi secondari (skeleton, schede) / testo secondario |
| `border`, `ring` | bordi / anello del focus |
| `primary` / `primary-foreground` | accento caldo (terracotta): azione principale, voce attiva |
| `accent` / `accent-foreground` | accento tenue: chip selezionati, voce attiva della barra, icone degli stati vuoti |
| `success`, `warning`, `danger`, `info` (+ `-soft`) | testo/icona di stato (+ sfondo tenue): chip, messaggi |
| `danger-solid` / `danger-solid-foreground` | pulsante "Elimina" |
| `overlay` | velo dietro sheet e dialog |

- **Contrasto**: ogni coppia testo/sfondo usata dai componenti è ≥ 4,5:1 (WCAG AA) in entrambi i temi; lo verifica `src/styles/tokens.test.ts`. Se cambi un colore o aggiungi una coppia, aggiorna `PAIRS` in quel test.
- **Raggio**: `--radius` = 1 rem → `rounded-xl` (pulsanti, campi), `rounded-2xl` (card), `rounded-3xl` (sheet, stati vuoti), `rounded-full` (chip).
- **Ombre**: `shadow-card` (card), `shadow-raised` (sheet, dialog, toast).
- **Tipografia**: font di sistema (Inter solo se installato sul dispositivo: nessun font scaricato, gli E2E bloccano le richieste esterne). Titolo di pagina `text-2xl md:text-3xl font-bold` (lo fa `PageHeader`), titolo di sezione `text-xl font-semibold`, testo `text-base`, secondario `text-sm text-muted-foreground`.
- **Spazi**: contenuto della pagina con `px-4` su telefono e `md:px-8`, larghezza massima `max-w-5xl` (lo fa la shell); tra blocchi `gap-4`/`gap-6`/`gap-8`.

## Tema chiaro/scuro

Automatico, segue il sistema (`prefers-color-scheme`, `darkMode: 'media'`): non esiste un interruttore. Le variabili del tema scuro sono nel blocco `@media (prefers-color-scheme: dark)` di `index.css`. Se in futuro servirà una preferenza manuale, la si aggiunge lì (per esempio un attributo `data-theme` su `<html>` che sovrascrive le variabili) senza toccare i componenti.

## Componenti

| Componente | Quando usarlo | Note |
|---|---|---|
| `Button` | ogni azione | `variant`: `primary` (una per schermata), `secondary`, `ghost`, `danger`; `size`: `md` (44 px), `lg`, `icon` (44×44, serve `aria-label`); `loading` mostra lo spinner e disabilita; `asChild` per dare lo stile a un `<Link>`. Di default `type="button"`. |
| `Card` (+ `CardMedia`, `CardBody`, `CardTitle`, `CardDescription`, `CardFooter`) | ricette, slot del piano, prodotti | `CardMedia` mostra la foto 16:9 o un segnaposto se manca; `asChild` con un `<Link>` rende cliccabile tutta la card. |
| `Sheet` (+ `SheetClose`) | scelte, moduli brevi, dettagli, menu | Bottom sheet su telefono, pannello a destra su desktop. Props: `title` (obbligatorio), `description`, `trigger`, `footer` (azioni sempre in vista), `open`/`onOpenChange`. Esc, ✕ e tocco sul velo chiudono; il focus torna al pulsante che l'ha aperto. |
| `Dialog` (+ `DialogClose`) | una decisione: conferme, errori con motivi | Centrato su desktop, ancorato in basso su telefono. Stesse props di `Sheet`. |
| `Chip` | stato o etichetta in sola lettura | `tone`: `neutral`, `accent`, `success`, `warning`, `danger`, `info`; `icon` decorativa con `aria-hidden`. |
| `ChipButton` | filtri e scelte rapide | `selected` → `aria-pressed`; 44 px di altezza. |
| `Textarea` | testo su più righe (ingredienti e passaggi incollati, note) | Come `Input`: `label` obbligatoria, `hint`, `error`, `rows` (default 6). |
| `Input` | campi di testo | `label` obbligatoria (il placeholder non è un'etichetta), `hint`, `error` (→ `aria-invalid` e descrizione letta dagli screen reader), `hideLabel` per una barra di ricerca. |
| `Tabs`, `TabsList`, `TabsTrigger`, `TabsContent` | viste alternative della stessa cosa (Ingredienti / Procedimento) | Frecce della tastiera tra le schede. Su `TabsList` metti `aria-label` se non c'è un titolo vicino. |
| `useToast()` → `toast({...})` | conferma di un'azione fatta, errore di un salvataggio | `title`, `description`, `tone` (`neutral`, `success`, `danger`), `action: { label, onClick }` per "Annulla" dopo un'eliminazione (resta 8 s invece di 5), `duration`. Il provider è montato in `App.tsx`; su telefono i toast compaiono sopra la barra in basso. Solo il toast prende i tocchi: il resto dell'area delle notifiche li lascia passare alla pagina (FIX-19). **Niente toast di conferma quando il risultato si vede già al posto dell'azione** (una voce che passa "Nel carrello" con il suo "Annulla", una quantità aggiornata nella riga): coprirebbe per secondi proprio la riga da toccare dopo; il toast resta per gli errori e per le azioni il cui effetto non si vede dove si è toccato. Negli E2E cercali con `toast(page, testo)` di `e2e/support/toast.ts`, mai con `getByText` (Radix duplica il testo in una regione nascosta per circa 1 s). |
| `EmptyState` | lista vuota | Dice perché è vuota e propone il passo successivo (`actions`); `titleAs="h1"` se è tutta la pagina. |
| `Skeleton` | caricamento | Blocco `aria-hidden` da dimensionare con `className`; la regione che carica ha `aria-busy="true"` e un testo `sr-only` (`common:loading`). |
| `Stepper` | "− N +" per un numero intero piccolo (persone di casa, persone a tavola) | `value`, `onChange`, `label` (nome del gruppo), `valueText` ("2 persone", tradotto e al plurale), `decreaseLabel`/`increaseLabel`, `min` (1), `max` (default `MAX_SERVINGS` = 99, lo stesso massimo dell'API: `backend/app/domain/limits.py`, allineamento controllato da `backend/tests/test_limits.py`). Esempio: persone di casa in `features/settings/SettingsMenu.tsx`. |
| `ServingsStepper` | "− N porzioni +" (scheda, cottura) | `Stepper` con i testi di `common:servings.*`; `value`, `onChange`, `min` (1), `max` (`MAX_SERVINGS`). Sceglie solo il numero: le quantità scalate arrivano dal server (`?servings=N`, T10) e si mostrano con `src/lib/quantity.ts` (T08), mai ricalcolate nel client. |
| `PageHeader` | in cima a ogni pagina | L'unico `<h1>` della pagina, con `description` e `actions` opzionali. |

## Shell e navigazione

- **Le 5 voci** (`PIANO.md` §5.1): *Oggi · Piano · Ricette · Spesa · Dispensa*. **Telefono**: barra in basso con le 5 voci e intestazione con il nome dell'app e l'icona ⚙ delle impostazioni. **Computer** (≥ `md`): barra laterale con le 5 voci e la riga *Impostazioni* in fondo.
- **Menu impostazioni** (non è una voce): `SettingsMenu` apre uno `Sheet` con persone di casa (`Stepper`), lingua (due `ChipButton`) e, **solo** se il server ha le credenziali di Bring! (`bring_available` di `GET /api/settings`), il nome della lista di Bring! (`Input`, salvato uscendo dal campo o con Invio). Ogni modifica si salva al tocco, senza pulsante "Salva": `useUpdateSettings` (`features/settings/api.ts`) mostra subito il valore nuovo, lo rimette com'era con un toast se il server rifiuta e alla fine chiama `invalidateKitchen`.
- Rotte delle sezioni: `/` (Oggi), `/plan`, `/recipes`, `/shopping`, `/pantry`. Pagina tecnica fuori dalla navigazione: `/design`.
- **Costruire una sezione**: sostituisci la pagina segnaposto in `features/<sezione>/routes.tsx` con la tua pagina (stesso percorso; puoi aggiungere sottorotte come `/recipes/:id`). Non serve toccare la shell. Un'icona o un'etichetta della barra si cambia in `navigation.ts` e in `common.json` (`nav.*`).
- **Pagina a schermo intero** (modalità cottura, T52): rotta con `handle: { fullscreen: true }` → montata fuori dalla shell, senza barre.
- La voce attiva ha `aria-current="page"`; c'è un link "Vai al contenuto" per la tastiera; il contenuto è in `<main id="main">`.
- Ogni pagina inizia con `PageHeader` (un solo `<h1>`), poi sezioni con `<h2>`.

## Testi (i18n)

- Ogni feature ha il suo namespace: `src/locales/it/<feature>.json` + `src/locales/en/<feature>.json`, caricati da soli. `src/lib/i18n.test.ts` fallisce se le chiavi di it ed en non coincidono o se un valore è vuoto.
- In `common.json` ci sono i testi condivisi: `nav.*` (sezioni), `shell.*`, `actions.*` (`close`, `cancel`, `undo`), `servings.*`, `placeholder.*`, `toast.*`, `loading`. Riusali invece di duplicarli.
- **Plurali**: chiavi `<chiave>_one` / `<chiave>_other` e `t('<chiave>', { count })` (esempio `servings.count`, `settings:household.count`). Negli E2E l'helper `t()` non risolve i plurali: usa direttamente la chiave con il suffisso (`t('common:servings.count_other', { count: 5 })`).
- **Regola ESLint `mestolo/no-literal-ui-text`** (`frontend/eslint-rules/`, attiva su `src/**/*.tsx` esclusi i test): `make lint` fallisce con un testo con lettere scritto nel JSX (`<p>Ciao</p>`, `{'Ciao'}`) o in un attributo di testo (`aria-label`, `title`, `placeholder`, `alt`, `label`, `description`…). Numeri e simboli (`·`, `—`, `×`) sono ammessi. Non vede le stringhe passate a funzioni (es. `toast({ title: 'x' })`): lì la regola resta di CLAUDE.md. Un'eccezione vera va motivata con `// eslint-disable-next-line mestolo/no-literal-ui-text -- motivo`.
- La lingua iniziale è l'italiano. La lingua **salvata** è l'impostazione `language` (`/api/settings`, menu impostazioni): `SavedLanguage` (`features/settings/`, montato in `App.tsx`) la applica all'avvio e a ogni cambio, e `applyLanguage(lingua)` di `src/lib/i18n.ts` ne tiene una copia in `localStorage` (`mestolo.language`) per disegnare la prima schermata già nella lingua giusta; `<html lang>` si aggiorna da solo.
- Il contenuto dell'utente (titoli e testi delle ricette) non si traduce: si mostra così com'è.

## Accessibilità (checklist per ogni schermata)

- Un `<h1>` (`PageHeader`), titoli in ordine, `aria-label` tradotto su ogni pulsante con sola icona, icone decorative `aria-hidden`.
- Campi con `label` (`Input`), errori legati al campo (`error`).
- Navigabile da tastiera su desktop (Radix gestisce focus e frecce in sheet, dialog e schede); il focus visibile è l'anello `ring`.
- Contrasto AA garantito dai token: non inventare colori.
- Nessuno scorrimento orizzontale a 390 px (lo controlla `e2e/shell.spec.ts` sulle sezioni e su `/design`).

## Test

- **Vitest**: `renderUi(<Componente />)` (provider di query, toast e router) e `renderApp('/percorso')` (shell + tutte le rotte) da `src/test/render.tsx`; `user` (user-event) è restituito da entrambi. Il setup aggiunge a jsdom le API mancanti usate da Radix.
- **E2E**: esempio completo in `e2e/shell.spec.ts` (navigazione dai link della shell con `navigateByLink`, menu impostazioni, sheet, dialog, toast, lingua, target tattili, nessuno scorrimento orizzontale). Il menu si apre con il pulsante `t('settings:menu.open')` (icona su telefono, riga della barra laterale su computer: nella pagina se ne vede uno solo). Le impostazioni sono uno stato globale del DB condiviso dagli E2E: un test che le cambia è `@flow` e le rimette ai default (`PATCH /api/settings`) in `afterEach`.
- Screenshot di riferimento della shell, del menu e di `/design`: `frontend/screenshots/{mobile,desktop}/` dopo `make e2e` (non committati).
