# Linee guida UI (design system)

Riferimento per chi costruisce le schermate di Mestolo. Le regole di prodotto sono in `PIANO.md` §5; qui c'è **come** applicarle con il codice che esiste. Tutti i componenti si vedono e si provano nella pagina interna **`/design`** (non è nella navigazione: si apre dall'indirizzo).

## Principi

- **Mobile-first**: si progetta per 390 px di larghezza e poi si allarga. Breakpoint unico per la struttura: `md` (768 px) — sotto c'è la barra in basso, sopra la barra laterale.
- **Aree tattili ≥ 44 px** (`min-h-touch`, `size-11`): ogni pulsante, link di navigazione, scheda, chip selezionabile e campo di testo. L'E2E `e2e/shell.spec.ts` lo controlla sulla shell e su `/design`; i componenti lo garantiscono da soli (non esiste una taglia "piccola").
- **Bottom sheet al posto dei modali su telefono**: `Sheet` per scelte e moduli brevi, `Dialog` per una decisione (su telefono anche il `Dialog` è ancorato in basso).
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
| Pagine segnaposto | `frontend/src/app/PlaceholderPage.tsx`, usata da `features/<sezione>/routes.tsx` |
| Pagina di riferimento | `frontend/src/features/design/` → `/design` |
| Helper di test | `frontend/src/test/render.tsx` (`renderUi`, `renderApp`) |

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
| `Input` | campi di testo | `label` obbligatoria (il placeholder non è un'etichetta), `hint`, `error` (→ `aria-invalid` e descrizione letta dagli screen reader), `hideLabel` per una barra di ricerca. |
| `Switch` | un'opzione sì/no che vale subito (impostazioni) | `checked`, `onCheckedChange`, `label` (obbligatoria), `description`; `role="switch"` con `aria-checked`, tutto il controllo è un'area tattile di 44 px. Niente pulsante "Salva": la modifica si salva al tocco (T08). |
| `Tabs`, `TabsList`, `TabsTrigger`, `TabsContent` | viste alternative della stessa cosa (Ingredienti / Procedimento) | Frecce della tastiera tra le schede. Su `TabsList` metti `aria-label` se non c'è un titolo vicino. |
| `useToast()` → `toast({...})` | conferma di un'azione fatta | `title`, `description`, `tone` (`neutral`, `success`, `danger`), `action: { label, onClick }` per "Annulla" dopo un'eliminazione (resta 8 s invece di 5), `duration`. Il provider è montato in `App.tsx`; su telefono i toast compaiono sopra la barra in basso. |
| `EmptyState` | lista vuota | Dice perché è vuota e propone il passo successivo (`actions`); `titleAs="h1"` se è tutta la pagina. |
| `Skeleton` | caricamento | Blocco `aria-hidden` da dimensionare con `className`; la regione che carica ha `aria-busy="true"` e un testo `sr-only` (`common:loading`). |
| `ServingsStepper` | "− N porzioni +" (scheda, cottura) | `value`, `onChange`, `min` (1), `max` (99; la scheda passa 100, il limite dell'API); sceglie solo il numero: le quantità scalate arrivano dal server (`?servings=N`, T16) e si mostrano con `formatQuantity` di `src/lib/quantity.ts` ("340 g", "1,25 kg", "2½ cucchiai", "2 (1,5)"), mai ricalcolate nel client. Esempio d'uso completo: `ServingsPanel` in `features/recipes/RecipeDetailPage.tsx`. |
| `PageHeader` | in cima a ogni pagina | L'unico `<h1>` della pagina, con `description` e `actions` opzionali. |

### Funzioni AI (per T41, T42, T43, T52…)

Le funzioni AI si **nascondono** quando l'AI non è disponibile (PIANO §4.10, D11): avvolgi il pulsante in `<AIOnly capability="text">` (o `"vision"` per foto e scontrini) di `features/ai/AIOnly.tsx`, oppure usa `useAIAvailable(capacità)` (`features/ai/api.ts`). Durante il caricamento e se lo stato non si legge non si vede nulla. Gli errori AI degli endpoint (`{"detail": {"code": "ai_…"}}`) si leggono con `aiErrorOf(error)` e si traducono con `aiErrorMessage(t, errore)` (`features/ai/messages.ts`, namespace `ai`). Il risultato dell'AI è sempre una **proposta** da far confermare all'utente.

### Compatibilità (per T13, T21, T32…)

Il componente `CompatibilityChip` lo crea chi mostra per primo la compatibilità, sopra `Chip`:

- OK → `tone="success"` + icona `CircleCheck`; **bloccata** → `tone="danger"` + `CircleAlert`; **da verificare** e avvisi su ricette OK → `tone="warning"` + `CircleHelp` (o `TriangleAlert` per gli avvisi). I testi vengono dai codici del server tradotti nel namespace della feature.
- PIANO §5: sulle card del **piano** il chip compare solo se lo stato **non** è OK; in lista ricette e scheda sempre. Gli avvisi (ambra) si vedono **sempre** dove si decide o si cucina (PIANO §1).
- Errori 422 (assegnazione bloccata): `Dialog` (o messaggio in linea) con il messaggio tradotto **e l'elenco dei motivi**, mai solo "Errore".
- **Esiste da T13**, in `features/compatibility/Compatibility.tsx` (namespace `compatibility`): `CompatibilityChip` (solo lo stato, `data-status`), `CompatibilityChips` (stato + un chip per motivo e avviso, `limit` per le card con "+N altri"), `ReasonList` ("Perché è bloccata" / "Cosa va verificato" / "Avvisi", per scheda, anteprima e dialoghi 422). Il testo di un motivo si costruisce con `reasonText(t, motivo, nomi)` di `features/compatibility/reasons.ts` ("Contiene frutta a guscio (pinoli), per precauzione — Luca"): non tradurre i codici del motore in altri namespace. I nomi delle persone li passa chi usa il componente (`useWhoEatsNames` nel ricettario).
- **Compatibilità vecchia mai mostrata come stato** (decisione in `docs/DECISIONI.md`): passa il risultato della query a `isCompatibilityPending(query)` di `features/compatibility/freshness.ts` e dai il valore ai componenti come `pending`. Mentre il server ricalcola (placeholder di altre persone, refetch dopo `invalidateCompatibility`) si vede il chip neutro «Ricalcolo…» e nessun motivo vecchio. Una lista filtrata per stato non si mostra finché il server non ha risposto.
- Cambiando le persone, una vista che contiene il selettore «Chi mangia?» **non** diventa uno scheletro: tiene i dati di prima come `placeholderData` (della stessa ricetta) e li mostra con `pending`, così il foglio resta aperto mentre si scelgono più persone (FIX-2, scheda ricetta). Caricare la **pagina successiva** di una lista («Mostra altre ricette») non è un ricalcolo: le card restano con il loro stato (`isFetchingNextPage` è escluso da `isCompatibilityPending`); durante un ricalcolo vero il pulsante è disabilitato e si chiama `fetchNextPage({ cancelRefetch: false })`, altrimenti TanStack Query annullerebbe il ricalcolo e terrebbe le pagine vecchie come nuove.
- In una griglia di card usa sempre `grid-cols-1` (o `minmax(0,1fr)`) anche su telefono: un chip lungo allarga altrimenti la colonna implicita oltre lo schermo.

### Piano (da T21, per T22, T23b, T30, T32, T60)

- Tutto in `features/plan/` (namespace `plan`; i nomi dei pasti sono in `common:meal.*` e `common:mealTitle.*`, l'elenco `MEALS` in `src/lib/types.ts`).
- `SlotCard`: card di un pasto (gruppo con `aria-label` "gio 10 dic, cena", `data-slot-id`, `data-kind`, `data-alert`, `data-pending`). Uno slot con `alert` è **sempre** rosso con il motivo (`alert.<codice>`); mentre il piano si ricalcola mostra solo «Ricalcolo…». Sulle card il chip di compatibilità compare solo se lo stato non è OK; gli avvisi ambra (`WarningChips`) sempre.
- Ogni modifica di uno slot passa da `useSlotUpdate` (`features/plan/useSlotUpdate.ts`) + `SlotUpdateDialogs`: gestisce la conferma delle "da verificare", il 422 con i motivi e la **risposta 200 con `alert`** (mai un successo). Un nuovo punto che assegna ricette (avanzi, generatore, "Cucina ora") lo deve riusare. Dopo ogni modifica `afterSlotChange` invalida piano, home e spesa.
- La settimana: `?week=<lunedì>` nell'URL, calcoli di data in `features/plan/dates.ts` (oggi del dispositivo, mai del server).
- Griglia 7×3 da 1024 px (`useMediaQuery`), sotto un elenco per giorno. Le card occupano tutta la larghezza della colonna (`min-w-0`): testi lunghi vanno a capo o sono troncati, mai scorrimento orizzontale.

## Shell e navigazione

- **Telefono**: intestazione con il nome dell'app e il pulsante menu (☰) che apre uno `Sheet` con *Persone* e *Impostazioni*; barra in basso con *Oggi · Piano · Ricette · Spesa · Dispensa*. **Desktop**: barra laterale con tutte e sette le sezioni (le due secondarie in fondo).
- Rotte delle sezioni: `/` (Oggi), `/plan`, `/recipes`, `/shopping`, `/pantry`, `/people`, `/settings`. Pagine tecniche fuori dalla navigazione: `/design`, `/status` (stato di `/api/health`).
- **Costruire una sezione**: sostituisci la pagina segnaposto in `features/<sezione>/routes.tsx` con la tua pagina (stesso percorso; puoi aggiungere sottorotte come `/recipes/:id`). Non serve toccare la shell. Un'icona o un'etichetta della barra si cambia in `navigation.ts` e in `common.json` (`nav.*`).
- **Pagina a schermo intero** (modalità cottura, T60): rotta con `handle: { fullscreen: true }` → montata fuori dalla shell, senza barre.
- La voce attiva ha `aria-current="page"`; c'è un link "Vai al contenuto" per la tastiera; il contenuto è in `<main id="main">`.
- Ogni pagina inizia con `PageHeader` (un solo `<h1>`), poi sezioni con `<h2>`.

## Testi (i18n)

- Ogni feature ha il suo namespace: `src/locales/it/<feature>.json` + `src/locales/en/<feature>.json`, caricati da soli. `src/lib/i18n.test.ts` fallisce se le chiavi di it ed en non coincidono o se un valore è vuoto.
- In `common.json` ci sono i testi condivisi: `nav.*` (sezioni), `actions.*` (`close`, `cancel`, `undo`), `servings.*`, `placeholder.*`, `loading`. Riusali invece di duplicarli.
- **Plurali**: chiavi `<chiave>_one` / `<chiave>_other` e `t('<chiave>', { count })` (esempio `servings.count`). Negli E2E l'helper `t()` non risolve i plurali: usa direttamente la chiave con il suffisso (`t('common:servings.count_other', { count: 5 })`).
- **Regola ESLint `mestolo/no-literal-ui-text`** (`frontend/eslint-rules/`, attiva su `src/**/*.tsx` esclusi i test): `make lint` fallisce con un testo con lettere scritto nel JSX (`<p>Ciao</p>`, `{'Ciao'}`) o in un attributo di testo (`aria-label`, `title`, `placeholder`, `alt`, `label`, `description`…). Numeri e simboli (`·`, `—`, `×`) sono ammessi. Non vede le stringhe passate a funzioni (es. `toast({ title: 'x' })`): lì la regola resta di CLAUDE.md. Un'eccezione vera va motivata con `// eslint-disable-next-line mestolo/no-literal-ui-text -- motivo`.
- La lingua iniziale è l'italiano; `/design` ha un selettore (non salvato) per controllare l'inglese. La lingua **salvata** è l'impostazione `ui.language` (T08, pagina `/settings`): `SavedLanguage` (`features/settings/`, montato in `App.tsx`) la applica all'avvio, e `applyLanguage(lingua)` di `src/lib/i18n.ts` la applica subito e ne tiene una copia in `localStorage` (`mestolo.language`) per partire già nella lingua giusta; `<html lang>` si aggiorna da solo.
- Il contenuto dell'utente (titoli e testi delle ricette) non si traduce: si mostra così com'è.

## Accessibilità (checklist per ogni schermata)

- Un `<h1>` (`PageHeader`), titoli in ordine, `aria-label` tradotto su ogni pulsante con sola icona, icone decorative `aria-hidden`.
- Campi con `label` (`Input`), errori legati al campo (`error`).
- Navigabile da tastiera su desktop (Radix gestisce focus e frecce in sheet, dialog e schede); il focus visibile è l'anello `ring`.
- Contrasto AA garantito dai token: non inventare colori.
- Nessuno scorrimento orizzontale a 390 px (lo controlla `e2e/shell.spec.ts` sulle sezioni e su `/design`).

## Test

- **Vitest**: `renderUi(<Componente />)` (provider di query, toast e router) e `renderApp('/percorso')` (shell + tutte le rotte) da `src/test/render.tsx`; `user` (user-event) è restituito da entrambi. Il setup aggiunge a jsdom le API mancanti usate da Radix.
- **E2E**: esempio completo in `e2e/shell.spec.ts` (navigazione dai link della shell, sheet, dialog, toast, tema scuro, lingua, target tattili). Su telefono *Persone* e *Impostazioni* si raggiungono aprendo prima il menu (`t('common:shell.openMenu')`).
- Screenshot di riferimento della shell e di `/design`: `docs/pr/screenshots/T04/`.
