# Selected Run Transcripts

These are public transcripts copied from local `runs/` directories. Private tool traces are not included in the Markdown transcript; they live in the dashboard during a run and are not persisted. Model output is not independently audited.

## `rsa-2048-exploratory.md`

- Command shape: 6 debate / 6 consensus caps, `--thinking-b disabled`, `--no-dashboard`.
- Actual: stopped early at T04/6, agreed at C04/6.
- 64.9s; 12 searches; 61,793 prompt / 3,785 completion tokens.
- Notable: Red Team T02 leaked raw `<tool_search>` markup in its public message; the opponent treated it as a research probe and the debate recovered. The run's conclusion focused on definitional splits, implementation/ecosystem compromise, and HNDL.

## `rsa-2048-100-20-early-stop.md`

- Command shape: 100 debate / 20 consensus caps, server-side web tools, Red Team thinking enabled.
- Actual: stopped early at T03/100, agreed at C03/20.
- 336,572 prompt / 19,622 completion / 15,250 reasoning tokens; 39 searches.
- Notable: the 100 was a cap, not a minimum. Both agents emitted `[READY_FOR_CONSENSUS]`. The final conclusion was verbose and included proposal rationale.
- This run motivated `--no-early-stop`.

## Not included

- The full 100/20 **execution-mode** run with `--no-early-stop` was prepared but not launched before this snapshot.
- The live 4/4 dashboard run was stopped to start the 100/20 run; its partial artifacts are local only.
- The short 2/2 execution-mode harness test used a temporary artifact directory; its metrics are in [EXPERIMENTS.md](../EXPERIMENTS.md).

## Metrics

| Run | Actual turns | Tools | Prompt tokens | Completion tokens | Outcome |
|---|---:|---|---:|---:|---|
| exploratory 6/6 | 4 / 4 | 12 searches | 61,793 | 3,785 | agreed |
| 100/20 server | 3 / 3 | 39 searches | 336,572 | 19,622 | agreed |
| 2/2 execution test | 2 / 2 | 4 search, 4 fetch, 6 code | 54,896 | 3,591 | no agreement at 2-turn cap |

The dashboard screenshot in `../images/dashboard-live.png` was captured from a seeded demo state during a phase transition, not from one of the result runs. It shows the three-column layout and live state handling.
