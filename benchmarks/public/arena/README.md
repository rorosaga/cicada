# Memory arena: other memory systems on the same questions

The `arena-*` paths of `benchmarks.public.run` put another memory system behind the same `claude -p` loop as Cicada's
`loop-*` paths: the same model, the same cap of tool calls, the same instruction and the same judge. Only the memory
differs. See `../arena.py` for what each arm is and what it is offered.

Each system is installed outside this repo, in a folder of its own, and is never imported by Cicada.

## bettermemory (`arena-openclaw`, `arena-hermes`)

MIT, TypeScript; pinned at commit `619d702` (2026-12-03). Node 22 or later.

```sh
git clone https://github.com/better-memory/bettermemory.git <arena>/bettermemory
git -C <arena>/bettermemory checkout 619d702
cd <arena>/bettermemory && pnpm install --frozen-lockfile --ignore-scripts --filter "@bettermemory/core..."
cd packages/bettermemory && pnpm build
```

Pass `--arena-bettermemory <arena>/bettermemory/packages/bettermemory`.

## mem0 (`arena-mem0`)

Apache-2.0, Python; pinned at `mem0ai` 2.2.1 with its BM25 and spaCy extras.

```sh
uv venv -p 3.12 <arena>/mem0-venv
VIRTUAL_ENV=<arena>/mem0-venv uv pip install "mem0ai[extras,nlp]==2.2.1" sentence-transformers pip
<arena>/mem0-venv/bin/python -m spacy download en_core_web_sm
HF_HOME=<arena>/hf <arena>/mem0-venv/bin/python -c "from sentence_transformers import SentenceTransformer as S; S('BAAI/bge-base-en-v1.5')"
<arena>/mem0-venv/bin/python -c "from fastembed import SparseTextEmbedding as S; S(model_name='Qdrant/bm25', cache_dir='<arena>/fastembed')"
```

Pass `--arena-mem0-python <arena>/mem0-venv/bin/python --arena-hf-home <arena>/hf` (the BM25 model is read from
`<arena>/fastembed`, beside it). The run itself is offline: every fetch happens above.

## OptMem (`arena-optmem`)

No licence file upstream, so nothing of it is copied here: the backend runs the pinned file where it was cloned.
Pinned at commit `1fb164c` (2026-07-30). One stdlib Python file, `memo`; no install step, no network.

```sh
git clone https://github.com/VictorTaelin/OptMem.git <arena>/optmem
git -C <arena>/optmem checkout 1fb164cf39028047781f72ac3bb1e5a691c1dcb0
```

Pass `--arena-optmem <arena>/optmem/memo`. OptMem's memory is written by the agent itself, so its intake is a model
(`--arena-ingest-model`, default the run's `--sleep-model`): after each session it is given OptMem's own prompt, what
`memo wake` printed and the session, and replies with the lines it would `memo note`; then it answers the
compressions `memo` asks for. `--arena-optmem-parallel N` notes N sessions at once from one wake (OptMem allows
parallel sessions); 1 is strict order. Every call is in `<unit>/arena/optmem/llm_calls.jsonl`.

## A run

```sh
api/.venv/bin/python -m benchmarks.public.run run --cache <cache> --dataset locomo --units 5 --limit 40 \
  --banks-from <an earlier run> --sleep-model haiku --answer-model haiku --judge-model haiku --loop-model sonnet \
  --paths ask-loop,loop-both,arena-openclaw,arena-hermes,arena-mem0,arena-optmem \
  --arena-bettermemory ... --arena-mem0-python ... --arena-hf-home ... --arena-optmem ...
```

`--arena-from <run>` copies an earlier run's intake of the same units, so a new slice of questions costs no intake.
mem0's intake model defaults to the run's `--sleep-model` (`--arena-ingest-model` changes it); its calls are counted in
`<unit>/arena/mem0/llm_calls.jsonl` and summed in `ingest.json`.

## Every system is ready before its first question

Each system's intake and start-up finish before a unit's first answer. Since 11 December 2026 that includes Cicada's
search model: the running app keeps it loaded, and a unit, which is a fresh process, now loads it first. Before that, a
busy machine could leave Cicada's first answers without meaning search.

This changed the conditions of the test, so no system's scores from before the change are compared with scores from
after it. Say both things wherever a result is published.

## What is not here

- Zep and Graphiti: Zep is a hosted service; Graphiti needs a graph database and about ten model calls per episode at
  intake, several times Cicada's Sleep. Not run (see the arena report).
- bettermemory's memory files (`MEMORY.md`, `USER.md`, daily notes) stay empty: v0 writes them only when the agent
  itself calls a write tool during a live conversation, and has no background summaries. The arms measure what a
  drop-in gives over past sessions.
