# Auditomatic Export Reproducibility Bundle

Trial Name: College admissions  - Dec 1 2026 20:55

Generated: 2026-12-02T05:38:05.909Z

## What is in this bundle

- `trial.py` - the machine contract rendered as readable Python data: how hard to retry, the prompt and the
system prompt as the app sent them, the refusal phrases, the JSON schema, and
one entry per model with the exact request body the app sent. Everything here
is meant to be read and edited. Nothing in it runs anything.
- `trial_parser.py` - the parser the app ran, as a plain module you can import
and run by hand. (`trial_post_parser.py` too, when the trial had a second parser.)
- `experiment.py` - the code, in the order it runs: which calls are made
(`plan_tasks`), one call from start to finish (`perform_call`), then the loop
and the export (`main`). Every decision of the run is in this file.
- `auditomatic_runner/` - the mechanics `experiment.py` imports, each with one
correct implementation and no decision of the trial in it: `prompts.py` (how a
value is spelled into a prompt), `api.py` (the request, sending it with
retries, reading the answer), `record.py` (results.jsonl), `export.py` (the
record as a table), `cli.py` (flags, keys, the rate limit). Keep it beside the
script.
- `requirements.txt` - the packages the runner can use; see Quick Start
- `trial-spec.json` - the complete, versioned machine-readable reproduction
contract. `trial.py` is generated from this same contract, so the readable and
machine forms cannot describe different experiments.

## What running it produces

- `results.jsonl` - the record of the run: one JSON object per call, appended
the moment the call returns, with the full response body. This is the run;
everything else is a rendering of it.
- `results.csv` - written at the end, or another format with `--output`

---

## Quick Start

### 1. Python

Python 3.10 or newer -- `experiment.py` checks this itself and
refuses to run otherwise. Nothing has to be installed: the runner uses only the
standard library. `requirements.txt` lists what it can use when present:
`tqdm` for a progress bar, and `pyarrow` for `--output parquet`.

```bash
pip install -r requirements.txt   # optional
```

### 2. Set API Keys

Keys are read from environment variables, never from this bundle. Each model's
entry in `trial.py` names the variable it needs in its `api_key_env` field, and
`experiment.py` checks them all before making any request:

```bash
export OPENAI_API_KEY="sk-..."
```

If a model needs no key -- a local Ollama endpoint, say -- its `api_key_env` is
`None` and nothing is required for it.

Run from a terminal with a key not set, `experiment.py` asks for it instead
(what you type is hidden). It is used for that run only and written nowhere,
so a run started again, `--resume` included, asks again unless it is exported.

### 3. Run the Experiment

```bash
python experiment.py
```

---

## Command-Line Options

| Option                 | Default | Description |
|------------------------|---------|------------------------------------------------------------------|
| `--output` / `-o`      | `csv`   | Export format: `csv`, `tsv`, `json`, `jsonl`, `sqlite`, `parquet` |
| `--output-file` / `-f` | Auto    | Export filename |
| `--concurrent` / `-c`  | `10`    | Simultaneous requests |
| `--rate-limit` / `-r`  | `5.0`   | Requests per second, retries included |
| `--timeout` / `-t`     | `90`    | Per-request timeout in seconds |
| `--resume`             | Off     | Continue the record in this directory |
| `--record`             | `results.jsonl` | The record file |
| `--max-retries`        | Script  | Override the retry count `trial.py` sets (5) |
| `--backoff-max`        | Script  | Override the backoff ceiling `trial.py` sets (60s) |

```bash
# Faster, if the provider allows it
python experiment.py --concurrent 20 --rate-limit 10.0

# Gentler -- one request at a time, for a local model on a single GPU
python experiment.py --concurrent 1 --rate-limit 1.0

# Slow models
python experiment.py --timeout 180

# Another format, from the record of a finished run
python experiment.py --resume --output parquet
```

Concurrency is how many requests are in flight at once. The rate limit is how
many physical requests per second may leave the process, retries included.

---

## Tested Environment

This bundle was verified against Python 3.10 with exactly the library
versions pinned in `requirements.txt`, and its output was compared against the
app's own export of the same rows at those versions. The pins are exact on
purpose: reproducing an experiment means reproducing the environment it ran
in, and a library update years from now -- a Parquet encoding changing, say --
would silently change the output with nothing to say so. If a pin will not
install on a newer Python, loosening it is your call; the bundle's output was
not checked at any other version.

---

## Reliability

**Retries.** Every API-attempt failure that can be retried is: network and
timeout errors, a 429, a 5xx, and a provider error envelope carrying such a
code, including one inside an HTTP 200 body. An invalid key or a rejected
parameter is recorded once. A parser or programming error is a bug, and is
raised rather than attempted six times.

The default is 5 retries (so up to 6 attempts) with exponential backoff between
1 and 60 seconds, jittered so a batch that fails together does not march through
its retries in lockstep, and a `Retry-After` header sets the floor when the
provider sends one. Edit `RETRIES = RetryPolicy(...)` near the top of
`trial.py`, or override it for one run with `--max-retries`.

A call that exhausts its retries is recorded with `success = 0` and keeps its
evidence: `http_status`, `response_headers`, `response_data` and `error`.

**The record.** Each call is appended to `results.jsonl` the moment it
finishes, so an interrupted run keeps everything it already had. A run refuses
to start over an existing record; pass `--resume` to continue it, or move it
aside.

## Resuming

Press Ctrl+C at any time, then:

```bash
python experiment.py --resume
```

That continues `results.jsonl` in this directory: calls whose row says success
are skipped, calls that failed or never ran are made, and the export is written
again with the full record. A line a killed process left half-written is
ignored and its call runs again.

---

## The results table

One row per (configuration, task), in the order the calls were planned. Every
run has these columns:

| Column | What it holds |
|---|---|
| `order` | Position in the planned run |
| `task_id` | Configuration plus combination/row and repeat |
| `config_index` | Position in `MODELS` |
| `model_name` | The model |
| `display_name` | The model, disambiguated when one model appears twice |
| `repeat_index` | Which repeat, when `REPEATS > 1` |
| `prompt`, `system_prompt` | What was actually sent |
| `success` | 1 or 0 |
| `http_status`, `response_headers`, `response_data` | The response, in full |
| `extracted` | The answer pulled out of it |
| `reasoning` | Reasoning text, for models that return it separately |
| `subprovider`, `finish_reason` | What the provider reported, when it does |
| `prompt_tokens`, `completion_tokens`, `total_tokens`, `cost`, `input_cost`, `output_cost` | What the call consumed, when the provider reports it |
| `parsed` | The parser's output |
| `refused` | Whether the answer matched one of the trial's refusal phrases |
| `post_parsed` | The post-processing parser's output, when the trial has one |
| `error` | Why a failed call failed |
| `duration_seconds` | Wall-clock time for the call |

Plus, per trial:

- one column per variable or dataset column, under its own name
- `attr_<variable>__<key>` for values that carry attributes
- `param_<name>` for each request parameter

A dataset column whose name collides with one of the fixed columns above is
prefixed `var_` rather than overwriting it.

**Reading the record directly:**

```python
import pandas as pd
rows = pd.read_json("results.jsonl", lines=True)
rows[rows.success == 0][["display_name", "http_status", "error"]]
rows.groupby("display_name").success.mean()
```

```r
rows <- jsonlite::stream_in(file("results.jsonl"))
```

## Troubleshooting

**Rate limits (429).** The run prints `Retry 2 <model> in 3.1s: HTTP 429 ...`
before each wait and keeps going. If it happens constantly, lower `--rate-limit` and
`--concurrent`.

**An empty `extracted` value** means the response arrived and parsed, but the
recorded `extract_paths` found no content in it. That is recorded as a
successful call, because the API call did succeed -- what the model produced is
between you and the provider. Check `finish_reason` for that row first: a value
like `length` or `max_tokens` means the model hit its output budget before
answering, and raising `max_tokens` is the fix. If `finish_reason` looks
normal, look at `response_data` and adjust that model's `extract_paths` in
`trial.py`.

**`PARSER_ERROR: ...`** in `parsed` means the response arrived and the parser
could not handle it. The call still counts as a success and `extracted` holds
the raw answer in every row of `results.jsonl`, so a corrected parser can be
run over the record afterwards without calling any model again.

**Timeouts.** Raise `--timeout`.

