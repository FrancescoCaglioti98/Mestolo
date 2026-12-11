## Task
FIX-5 — Test deterministico per "una sessione per richiesta" (origine: T05 · Database e modello, PIANO.md §8)

## Cosa
- `backend/tests/test_db.py`, `test_session_dep_gives_one_session_per_request`: il router di prova salva in `SEEN` gli **oggetti** sessione (riferimenti forti) invece di `id(session)`, e l'asserzione è `seen[0] is not seen[1]`. Tenendo viva la prima sessione, CPython non può riusarne l'indirizzo per la seconda: il falso positivo visto al merge di FIX-4 non può più capitare.
- Codice di produzione invariato: `get_session` di `app/db.py` apre già una `Session` nuova per richiesta (`with Session(get_engine())`), nessun difetto.

## Pezzi di riuso/ ripresi e cosa è stato tolto o cambiato
Nessuno.

## Perché / scelte fatte
Il test non è indebolito: confronta l'identità degli oggetti, che è proprio il comportamento richiesto.

## Come testare (comandi ed esito)
- Prova del difetto (locale, non committata): con un `get_session` finto che restituisce sempre la stessa `Session` globale, il test **fallisce** (`assert (2 == 2 and <Session at 0x10936a540> is not <Session at 0x10936a540>)`); ripristinato `app/db.py`.
- 20 esecuzioni di fila del solo test: 20 passati, 0 falliti.
- `make lint test`: verde (pytest 621 passed, 2 xfailed; vitest 128 passed).

## Cosa NON ho verificato
`make e2e`: nessuna modifica alla UI.

## Rischi / debiti tecnici
Nessuno.
