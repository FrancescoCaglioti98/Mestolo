# Bloccati e aperti — Mestolo v3

Ultimo aggiornamento: 2026-12-15

## Riepilogo

| | Numero |
|---|---|
| Task di `PIANO.md` §8 mergiati | **27 su 27** |
| Task bloccati | **0** |
| Task fermi per dipendenza | **0** |
| FIX mergiati | 26 (FIX-1…FIX-26) |
| Problemi aperti dopo il collaudo finale | **1** (FIX-27, gravità bassa) |

Nessun task è bloccato e nessuno richiede una tua decisione: le decisioni di prodotto da D1 a D17 sono tutte prese da te (`PIANO.md` §0).

## Aperti dopo il collaudo finale

Il collaudo si ripete al massimo due volte (`CLAUDE.md`, "Collaudo finale"); ciò che resta aperto dopo l'ultimo giro è qui.

### FIX-27 — Un dubbio della dispensa può sparire con spunta, cambio di tipo e "Annulla"

- **Origine**: FIX-25 (T31), insieme all'"Annulla" della spunta (T41). Trovato dalla verifica dedicata di FIX-24…FIX-26.
- **Branch**: nessuno (non avviato).
- **Cosa succede**: un fresco su cui l'app ha un dubbio (es. la card del pasto ignorata, "Da controllare") viene spuntato in lista o confermato con "Ho fatto la spesa"; poi nella scheda della Dispensa si cambia il tipo in "Lunga conservazione"; poi si tocca "Annulla" sulla voce nel carrello. La Dispensa lo mostra "C'è" (fiducia media) senza che tu abbia risposto. In quel momento l'acquisto nascondeva il dubbio, quindi il cambio di tipo non l'ha conservato (`backend/app/services/pantry.py:666`, `update_product`; `services/shopping.py:319`, `undo_tick`).
- **Gravità**: bassa e raro (tre azioni in sequenza nello stesso giorno). La lista della spesa resta prudente: la voce rimane in "Controlla prima di uscire".
- **Prova**: `backend/tests/test_verify_fix25_adversarial.py::test_verify_kind_changed_between_a_tick_and_its_undo_keeps_the_doubt`, segnato `xfail(strict=True)`: quando il problema sarà corretto il test passerà e andrà tolto il segno.
- **Cosa è stato tentato**: niente oltre FIX-25, che ha corretto il caso trovato dal collaudo; questo caso è emerso dopo l'ultimo giro.
- **Cosa serve dal proprietario**: nessuna decisione. Serve solo dire se farlo: è un intervento tecnico (conservare il dubbio anche quando si annulla l'acquisto che lo nascondeva), da fare con un agente in una prossima sessione con lo stesso ciclo (FIX, merge, verifica).
- **Task che si sbloccherebbero**: nessuno.

## Altre cose da sapere (non bloccanti)

Le osservazioni minori emerse durante lo sviluppo sono in `docs/STATO.md`, "Da fare scoperti"; quelle che contano nell'uso quotidiano sono riassunte in `docs/CONSEGNA.md`, §6 "Limiti noti".
