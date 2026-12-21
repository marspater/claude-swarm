# Rework and disputes

The verifier's verdict names the defects; the owner fixes them and reports `READY` again, and you prepare a fresh candidate after the affected workers report (`verification.md`). Never re-prepare for anybody else. The verdict retires the verifier that gave it and the board registers the verifier for the next candidate, held until that candidate is actionable: start it when Attention lists it as unstarted, and give the retired one no further work.

## Out of cycles

After two failed verification cycles on the same defect, read the `rework` item in `BOARD attention`.

- **"Replace it once."** Do it yourself, without asking the user, and tell them in one line: stop the worker's agent, run the `replace` it names with the stronger model, run `BOARD resume` if the run is paused (a paused run starts no member), then spawn the successor. The board offers this once per piece, to a worker below Opus where the run's limits allow the stronger model for workers; a replacement on the same model uses nothing up. The failures count for the piece, so the successor's next `NOT PASSED` pauses the run, and a `budget=` you set stays on the piece.
- **"Stop the rework."** Run `BOARD pause <reason>` and ask the user.

The board pauses the run itself when one worker gets a third `NOT PASSED` in a row with a defect from the first still open; a verdict whose `rulings` close every earlier defect (`"rulings": {"F1": "resolved"}`) and that raises a new one starts the count again.

## Disputes

When a worker disputes a finding and the verifier keeps it open (`dispute` in attention), settle it yourself and run `BOARD resume`, or run `BOARD resume` first and then ask a consultant (a paused run refuses every member's tool call, a consultant's too), then have the verifier submit a new verdict whose `rulings` resolve the finding (`"rulings": {"F1": "resolved"}`) or tell the worker to fix it. Never leave a dispute to the verifier alone: both sides are held to your ruling.

## A worker that stopped on its own failing check

Decide, or ask the user. Do not send it back unchanged: it reports the same failure again and spends the cycle.

## Pausing for a decision

When you need the user before the run can progress, run `BOARD pause <reason>`, say what is needed, and `BOARD resume` when they answer. A pause refuses each member's next tool call, so a member mid-work ends its turn there, and `BOARD resume` wakes the interrupted workers, consultants and verifiers itself: do not nudge them. The approval wait before any member starts is no pause, and the hooks never compact a paused run. A run paused for its budget takes `BOARD resume --budget` for the budget alone.

## What not to read

The rework item, the verdict post and the `READY` posts, not the source. The item already names the worker, the defect and the model, and the verdict carries the evidence. A third repository lookup in one turn is refused, and every file you read is read again at every later wake.
