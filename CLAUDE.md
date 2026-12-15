# CLAUDE.md — Regole per gli agenti che sviluppano Mestolo (v3)

Leggi **sempre**, prima di tutto:
1. `PIANO.md` — cosa costruire (v3): §1 (principi di interfaccia e budget di fatica), §0 (decisioni aperte) e §8 (task e ondate);
2. `LEZIONI.md` — cosa hanno insegnato il prototipo e la v2. **§2 (perché il proprietario ha cambiato direzione) è obbligatoria per tutti**; §6 (dominio) e §8 (trappole) per chi lavora su parser, import, piano, spesa o dispensa;
3. `riuso/INDICE.md` — i pezzi di codice salvati dalla v2, se il tuo task ne riprende uno;
4. `docs/STATO.md` — a che punto siamo.

Se `docs/` non esiste ancora, la crea **T01** (`STATO.md`, `DECISIONI.md`, `API.md`; `design.md` con T04). Il codice della v2 non esiste più fuori da `riuso/`: non cercarlo.

## Come scegliere e svolgere un task

1. Prendi **un solo** task di `PIANO.md` §8 ancora aperto in `docs/STATO.md`, non assegnato a un altro agente (i branch dei task sono solo locali: nessun branch `task/<ID>-*` già esistente) e con le dipendenze **già mergiate** su `main`. Il branch è la tua prenotazione: crealo subito.
2. Crea il branch da `main` aggiornato: `git checkout -B task/<ID>-<slug> main`, e controlla con `git log -1` che la base sia l'ultimo `main`.
3. Lavora solo nello scope del task. Lavoro necessario fuori scope: **non farlo**, annotalo in `docs/STATO.md` alla voce "Da fare scoperti".
4. **Pezzi di `riuso/`**: se il task ne riprende uno, **copialo** nella posizione giusta e adattalo seguendo `riuso/INDICE.md` (cosa togliere, cosa cambiare). Non importare mai da `riuso/` e non modificarlo: è un archivio di sola lettura.
5. Se il task cambia o aggiunge un contratto API (anche un campo), aggiorna `docs/API.md` **nello stesso commit**. Se backend e frontend della stessa area procedono in parallelo, il contratto deve esistere **prima** che partano: se manca, scrivilo come primo commit del branch e segnalalo.
6. Prima di consegnare: `git merge main`, poi `make lint test` (e `make e2e` per i task UI), verdi.
7. Consegna: lascia il lavoro committato sul branch, scrivi la descrizione in `docs/pr/<ID>.md` con il template sotto e aggiorna la **sola riga del tuo task** in `docs/STATO.md` ("consegnato", con il branch). **Non fare merge**: lo fa l'orchestratore.
8. Se sei bloccato (ambiguità reale, dipendenza rotta, test impossibile, permesso negato): **fermati senza aggirare il problema**, committa quello che hai, scrivi in `docs/pr/<ID>.md` la sezione "Bloccato" (cosa hai tentato, cosa serve) e restituisci il motivo all'orchestratore. Non inventare requisiti.

## Modalità autonoma (leggera)

Il progetto si sviluppa **senza il proprietario**. I ruoli, sempre svolti da agenti distinti:

- **Agente del task**: sviluppa un solo task con le regole sopra e consegna con i test verdi. Non fa merge.
- **Orchestratore**: sceglie i task, lancia gli agenti, fa i merge, lancia il verificatore di fine ondata, tiene `docs/STATO.md`. Non scrive codice di funzionalità.
- **Verificatore di ondata**: un subagent **nuovo** alla fine di ogni ondata. Non ha scritto il codice e non riceve il ragionamento degli agenti: riceve solo l'elenco dei task dell'ondata, i loro branch (ormai mergiati) e l'indicazione di leggere `CLAUDE.md`, `PIANO.md`, `LEZIONI.md`. Non modifica il codice di produzione; può aggiungere test in un commit `test(verify): …`.

### Merge (orchestratore, task per task)

1. Sul branch del task: `git merge main` e `make lint test` (+ `make e2e` se il task tocca la UI). Se falliscono, il task torna all'agente con l'output.
2. `git checkout main && git merge --no-ff task/<ID>-<slug>`, poi di nuovo `make lint test` (+ `make e2e`). Se qualcosa fallisce: `git revert -m 1 <merge>` e il task torna all'agente con l'output.
3. `docs/STATO.md`: task → "mergiato", con gli esiti dei test.

Mai fare merge con test falliti, saltati senza un motivo scritto, rimossi o indeboliti per farli passare.

### Verifica di fine ondata

Quando tutti i task di un'ondata sono mergiati (o bloccati), l'orchestratore lancia il verificatore su `main` pulito. Il verificatore:
1. **Test**: esegue `make lint test` e `make e2e` (e `make ci` se T02 è mergiato) e riporta i comandi con l'esito reale.
2. **Criteri di accettazione**: per ogni task dell'ondata rilegge la voce di `PIANO.md` §8 e le sezioni che cita, e controlla i criteri **uno per uno**, con la prova (file e nome del test, oppure comando e output). Un criterio senza prova è **non soddisfatto**.
3. **Definition of Done** (`PIANO.md` §9) e regole tecniche di questo file (migrazioni, traduzioni, `docs/API.md`, `invalidateKitchen`, nessuna rete reale nei test, passo del test di accettazione).
4. **Test che non verificano nulla**: asserzioni vuote o banali, mock che sostituiscono proprio la cosa da testare, test saltati.
5. **Regressioni** rispetto alle ondate precedenti: test rimossi o allentati (`git diff <inizio ondata> -- backend/tests frontend/src frontend/e2e`), passi del test di accettazione tornati saltati, comportamenti dei task precedenti rotti.
6. **Principi di interfaccia** (`PIANO.md` §1, §5): passaggi obbligatori dopo un pasto, schermate che richiedono di scorrere per le azioni principali, pulsanti o campi senza un flusso, domande non ignorabili.
7. Per le ondate che toccano la **dispensa** (T30, T31, T40, T41, T50, T51): scrive almeno 3 test nuovi che provano a far stimare alla dispensa **più** di quanto è sicuro o a far diventare "finito" un prodotto senza una risposta esplicita (`PIANO.md` §4.8).
8. **Verdetto**: elenco dei problemi, ognuno con file, riga, come riprodurlo e il task a cui appartiene, più cosa non ha potuto verificare. Un problema è tale solo se riguarda il comportamento, i test o le regole: la forma della descrizione di un task non lo è.

### FIX e task bloccati

- Ogni problema del verificatore diventa un task **`FIX-<n>`** (in `docs/STATO.md`, con il task d'origine), da fare **prima dell'ondata successiva**, con lo stesso ciclo di merge. I FIX di un'ondata sono controllati dal verificatore dell'ondata dopo (o da un verificatore dedicato se è l'ultima).
- Un FIX "fallisce" se il verificatore successivo trova che il problema non è risolto. **Un task che accumula 3 FIX falliti diventa bloccato.**
- Un task è bloccato **subito** se la causa richiede il proprietario (decisione di prodotto che §0 non copre, permesso negato, credenziali o hardware mancanti, requisito contraddittorio). Se la causa è tecnica, l'orchestratore fa **un solo** nuovo tentativo con un agente nuovo che riceve il resoconto del primo; se fallisce anche quello, il task è bloccato.
- **Con un task bloccato** l'orchestratore: lo segna "bloccato" in `docs/STATO.md` con il motivo; segna "fermo per dipendenza (<ID>)" ogni task che dipende da lui, anche indirettamente; conserva il branch; **continua con tutti gli altri task**, anche fuori ordine se le dipendenze sono mergiate. Non si implementa una versione finta del task bloccato, non si fanno partire i task fermi, non si scelgono decisioni di prodotto fuori da §0 per farlo passare.

### Fine del ciclo e prodotto finito

Il prodotto è finito quando **ogni task di `PIANO.md` §8** è mergiato, bloccato o fermo per dipendenza **e** il collaudo finale è passato. I punti di `PIANO.md` §10 ("Dopo") non sono task.

**Collaudo finale** (quando non resta nessun task avviabile):
1. Su `main` pulito: `make lint test`, `make e2e` e `make ci`, tutti verdi.
2. `docker compose up --build` con `MESTOLO_HOST_PORT` libero, poi `scripts/flow_check` contro il container: tutti i passi del test di accettazione abilitati dai task mergiati.
3. Un **verificatore finale**, nuovo, ripercorre da solo il test di accettazione nella UI (Playwright, viewport mobile), **conta i tocchi della settimana tipo** (`PIANO.md` §5.3) e fa un passaggio avversario sulla stima della dispensa (nessuna stima più ottimista del sicuro, nessun "finito" in silenzio, dimenticanze di §4.8). I problemi diventano `FIX-<n>` e il collaudo si ripete, al massimo 2 volte; ciò che resta aperto va in `docs/BLOCCATI.md`.
4. L'orchestratore scrive `docs/CONSEGNA.md` (come avviarlo, come fare il backup della cartella `data/`, cosa funziona, cosa è verificato **solo con dati finti** — Open Food Facts, Bring! —, le decisioni provvisorie di §0 applicate e dove si cambiano, numeri finali: task, test, durata) e `docs/BLOCCATI.md` (anche vuoto, con il riepilogo in testa: quanti task mergiati, bloccati, fermi per dipendenza; per ogni bloccato: ID, titolo, branch, cosa è stato tentato, **cosa serve dal proprietario** come domande precise, task che si sbloccherebbero). Poi si ferma.

### Ripresa e parallelismo

- **La fonte di verità è sul disco**: `docs/STATO.md` + i branch `task/*`. L'orchestratore committa `docs/STATO.md` su `main` a ogni cambio di stato (task avviato, consegnato, mergiato, FIX aperto, bloccato, ondata verificata).
- A ogni inizio di sessione (e dopo una compattazione) l'orchestratore rilegge `CLAUDE.md`, `docs/STATO.md` e `git branch --list 'task/*'`. Un task "in corso" senza agente attivo riparte dal suo branch con un agente nuovo che riceve lo stato del branch e le note.
- **Prima di dire che un agente è attivo**, controlla la data della sua ultima attività: un limite di utilizzo può fermarlo senza avviso (Lezioni §7).
- **Al massimo 5 subagent contemporaneamente** (agenti dei task e verificatori insieme). Quando uno finisce: prima la verifica di fine ondata se l'ondata è chiusa, poi i FIX aperti, poi i task avviabili nell'ordine delle ondate.
- Ogni agente lavora in un **worktree separato** (`.worktrees/<ID>`, ignorata da git), creato da `main` aggiornato, con un **blocco di porte** suo (`18s00–18s04`, s = 1…5) e dati di test suoi negli E2E.

### Lavoro sul Mac del proprietario

Gli agenti girano sul computer personale del proprietario. Quindi:
- si lavora **solo dentro la cartella del repository** (più le cache di `uv`, `npm` e Playwright); niente installazioni globali, niente modifiche a file di configurazione fuori dal repository;
- Docker: si toccano solo container, immagini e volumi di Mestolo. **Mai** `docker system prune`, mai fermare o rimuovere altri container (sulla macchina girano altri progetti, sulle porte 8080 e 5173);
- si fermano solo i processi avviati da sé, per PID;
- il remoto `origin` (GitHub, `git@github.com:FrancescoCaglioti98/Mestolo.git`) contiene **solo `main`**: lo aggiorna con un `git push` normale solo l'orchestratore, dopo un merge con i test verdi; i branch `task/*` restano locali e non si pushano mai, e `docs/pr/` è ignorata da git (le consegne restano solo sul disco). Niente operazioni distruttive su `main` (`reset --hard`, `push --force`, riscrittura della cronologia): per annullare si usa `git revert`.

## Decisioni

- **Decisioni di prodotto** (cosa vede o fa l'utente, cosa entra in lista, come stima la dispensa): **non le prendi tu**. Quelle in `PIANO.md` §0 sono già prese dal proprietario: implementale così come sono, in un solo punto facile da cambiare. Se ne scopri una nuova, prima chiediti se nasce da un caso che il proprietario vivrà davvero (`LEZIONI.md` §2); se sì, **aggiungi una riga in fondo** a §0 (nuovo ID) con opzioni e raccomandazione, implementa la raccomandazione in un solo punto, senza toccare le righe esistenti, e segnalala nella consegna.
- **Decisioni tecniche** non ovvie: prendile e registrale in una riga in `docs/DECISIONI.md` (data · decisione · motivo).

## Regole tecniche

- Backend: Python 3.12, FastAPI, SQLModel, Alembic, `uv`. Type hints ovunque; `mypy --strict` su `app/domain/`.
- La logica di business va in `app/domain/` come **funzioni pure, senza I/O**. Router e servizi sono sottili. In particolare la stima della dispensa, la lista della spesa e Proponimi.
- **Ogni modifica allo schema ha la sua migrazione Alembic.** Niente `create_all` né `ALTER` scritti a mano all'avvio.
- Nuove aree API: un modulo in `app/api/` che espone `router` (montato da solo). Operazioni all'avvio: hook ordinati, non codice in `main.py`.
- Frontend: React + TS strict, Tailwind, componenti in `src/components/ui/`. Ogni feature nella sua cartella `src/features/<feature>/` con route, tipi e namespace di traduzione propri. Niente nuove librerie UI senza una voce in `docs/DECISIONI.md`.
- **Nessun testo della UI hardcoded**: tutto da `src/locales/{it,en}/<feature>.json`. Il server restituisce codici + parametri, non frasi.
- **Cache del frontend**: ogni mutazione che cambia piano, ricette, dispensa, lista della spesa o card chiama `invalidateKitchen` di `src/lib/queryKeys.ts` (invalida piano, spesa, dispensa, home e ricette), non solo le proprie query. Usa sempre i prefissi di chiave definiti lì.
- **Date**: "oggi" e "settimana corrente" li passa il client; mai `date.today()` del server per decidere cosa mostrare, cosa contare come cucinato o cosa mettere in lista. Datetime sempre con timezone.
- **Interfaccia** (`PIANO.md` §1, §5): nessun passaggio obbligatorio dopo un pasto; ogni domanda ignorabile; le azioni principali visibili senza scorrere a 390×844; nessun pulsante per ricalcolare ciò che l'app può ricalcolare da sola.
- **Dispensa**: nel dubbio stimare meno, mai di più; mai "finito" senza una risposta esplicita dell'utente; ogni costante della stima definita una sola volta in `app/domain/pantry.py`.
- Codice, nomi di tabelle e commenti in **inglese**; documentazione e testi UI in italiano (+ inglese).
- **Porte e indirizzi** sempre da variabili d'ambiente, mai cablati in test e script.
- Nessuna chiamata di rete reale nei test: Open Food Facts e Bring! con client finti o fixture; le pagine dei siti di ricette si **scrivono a mano** imitandone la struttura.
- I segreti stanno solo nelle variabili d'ambiente: mai nel DB, nei log o nelle risposte API.
- Dipendenze nuove: solo se necessarie, con versione fissata, motivate nella consegna.
- Se l'ambiente ti nega un'azione (scrivere un file `.env*` o `.github/workflows/*`, usare `curl`, ecc.), **non aggirare il divieto**: usa un'alternativa legittima o segnalalo nella consegna.
- Git: niente `git add -A` dalla radice; controlla `git status` prima di ogni commit (nessun `__pycache__`, nessun worktree, nessuna cartella `riuso/` modificata).

## Test

- `make lint test` sempre; per i task UI anche `make e2e`. Cancella `backend/.hypothesis/` prima di un giro completo (il target `make test` lo fa da solo).
- Negli E2E usa la **navigazione lato client** (clic sui link dell'app) almeno in un percorso per feature: `page.goto` ricarica la pagina, azzera la cache e nasconde i bug di invalidazione.
- Gli E2E girano su un server dedicato con cartella dati temporanea, bloccano ogni richiesta verso host esterni, usano `page.clock` per far passare i giorni e dati propri (settimane, nomi) registrati in `frontend/e2e/support/data-registry.ts`.
- Ogni task con un comportamento visibile aggiunge il proprio passo al test di accettazione di `PIANO.md` §6 (Playwright e `scripts/flow_check`).
- Una UI testata solo contro fetch mockati **non** è verificata: serve almeno un E2E contro il backend vero.
- Niente test duplicati o "di riserva": ogni test verifica un comportamento richiesto, così la suite resta veloce.

## Comandi

```
make dev        # backend + frontend in sviluppo
make lint       # ruff, mypy, eslint, tsc
make test       # pytest + vitest
make e2e        # playwright (mobile + desktop)
make ci         # lint, test, e2e, build, flow_check contro il container
make build      # immagine docker
make seed-demo  # dati di esempio (dopo T53)
```

## Template della consegna (`docs/pr/<ID>.md`)

```
## Task
T<ID> — <titolo> (PIANO.md §8)

## Cosa
## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
## Perché / scelte fatte
## Come testare (comandi ed esito)
## Cosa NON ho verificato
## Screenshot (mobile 390×844, desktop 1440×900) — se UI
## Rischi / debiti tecnici
## Bloccato (solo se bloccato)
```

## Alla fine di ogni task

Aggiorna `docs/STATO.md`: la **sola riga del tuo task** ("consegnato", branch, note utili al prossimo agente) e **aggiungi** righe in fondo a "Da fare scoperti" e "Note per gli agenti", senza riscrivere il resto. Modifica con sostituzioni mirate e controlla il diff prima del commit.
