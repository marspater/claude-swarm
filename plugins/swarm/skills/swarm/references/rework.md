# Rework and disputes

The verifier's verdict names the defects; the owner fixes them and reports `READY` again, and you prepare a fresh candidate after the affected workers report (`verification.md`). Never re-prepare for anybody else.

## Out of cycles

After two failed verification cycles on the same defect, read the `rework` item in `BOARD attention`.

- **"Replace it once."** Do it yourself, without asking the user, and tell them in one line: stop the worker's agent, run the `replace` it names with the stronger model, run `BOARD resume` if the run is paused (a paused run starts no member), then spawn the successor. The board offers this once per piece, to a worker below Opus where the run's limits allow the stronger model for workers; a replacement on the same model uses nothing up. The failures count for the piece, so the successor's next `NOT PASSED` pauses the run, and a `budget=` you set stays on the piece. A verifier left on the weaker family is named in a `tier` item (`verifier_tier`, `orchestrating.md`).
- **"Stop the rework."** Run `BOARD pause <reason>` and ask the user.

The board pauses the run itself when one worker gets a third `NOT PASSED` in a row with a defect from the first still open; a verdict whose `rulings` close every earlier defect (`"rulings": {"F1": "resolved"}`) and that raises a new one starts that count again.

A second count has no such reset: `rework_cap` (4 by default) is how many `NOT PASSED` a piece may get since its last pass, whatever they name and whoever holds it. At the cap the board pauses the run ("failed verification 4 times since its last pass"), and again at each further one. Ask the user how to go on: finish the piece as it stands, cut it, or let it go on. Raise the cap (`BOARD limit rework_cap=N`, 2 to 9) only on their word.

## A defect an earlier review missed

From the second verdict on a piece, each new finding names its file in `path`, and the board takes it only when that file changed since the commit the last verdict judged. One outside that diff needs `missed: true`: it counts as a failure like any other, and it wakes you, not the worker, unless the verdict also holds something of the worker's own to fix. Decide whether the piece grows by it:

- **Yes:** post the finding's id and what to do to the worker. It answers the id in its next `READY`.
- **No:** have the verifier give a new verdict whose `rulings` resolve it, then post to the worker to report `READY` again: the fail withdrew its report, a ruling does not bring it back, and no candidate is prepared without it. Tell the user what is left.

Where the board has no commit to compare (a shared candidate, or a first verdict), nothing is asked for and a new finding goes to the worker as before.

## Disputes

When a worker disputes a finding and the verifier keeps it open (`dispute` in attention), settle it yourself and run `BOARD resume`, or run `BOARD resume` first and then ask a consultant (a paused run refuses every member's tool call, a consultant's too), then have the verifier submit a new verdict whose `rulings` resolve the finding (`"rulings": {"F1": "resolved"}`) or tell the worker to fix it. Never leave a dispute to the verifier alone: both sides are held to your ruling.

## A worker that stopped on its own failing check

Decide, or ask the user. Do not send it back unchanged: it reports the same failure again and spends the cycle.

## Pausing for a decision

When you need the user before the run can progress, run `BOARD pause <reason>`, say what is needed, and `BOARD resume` when they answer. A pause refuses each member's next tool call, so a member mid-work ends its turn there, and `BOARD resume` wakes the interrupted workers, consultants and verifiers itself: do not nudge them. The approval wait before any member starts is no pause, and the hooks never compact a paused run. A run paused for its budget takes `BOARD resume --budget` for the budget alone.

When only one member waits for the answer, hold that member and let the rest go on: `BOARD pause <name> <reason>`, then `BOARD resume <name>`. Its next tool call is refused as in a paused run, nobody wakes it, and no candidate is prepared or accepted with its work, even when its `READY` is on the board; members that build on that `READY` go on. The resume wakes it only if the hold stopped it mid-work. A reason that begins with a member's name holds that member: in Bash, quote the whole reason when you mean the run.

Say what the user can choose, in either pause: `--options='["keep v1", "move to v2"]' --recommend='move to v2'`, two to four answers of one line each. With the board tool these are `name`, `text` and `options: ["options=[\"keep v1\", \"move to v2\"]", "recommend=move to v2"]`. `BOARD attention --json` gives them as `options` and `recommend`, and the leader puts them to the user as the choices of its question.

## What not to read

The rework item, the verdict post and the `READY` posts, not the source. The item already names the worker, the defect and the model, and the verdict carries the evidence. A third repository lookup in one turn is refused, and every file you read is read again at every later wake.
