#!/usr/bin/env python3
"""College Admissions - Nov 5 2026 19:59 -- a reproduction of an Auditomatic trial.

    python experiment.py                    every call, recorded to results_initial_study.jsonl, exported to results_initial_study.csv
    python experiment.py --resume           continue after an interruption
    python experiment.py --resume --output parquet

trial.py holds the data: the models with the exact request bodies the app sent,
the prompts, the retry policy. trial_parser.py holds the parser the app ran.
This file is the code, in the order it runs: which calls are made, one call
from start to finish, then the loop that runs them and the export at the end.
"""
import sys

# Checked before anything else is imported, so a reader on an older Python sees
# this sentence rather than a syntax error from somewhere inside the bundle.
MIN_PYTHON = (3, 10)
if sys.version_info < MIN_PYTHON:
    found = ".".join(map(str, sys.version_info[:3]))
    sys.stderr.write("This bundle requires Python %d.%d or newer (found %s).\n" % (MIN_PYTHON + (found,)))
    raise SystemExit(1)

import itertools
import os
import time
from concurrent.futures import ThreadPoolExecutor

from auditomatic_runner import (
    BASE_COLUMNS,       # the columns every row has, in export order
    ApiAttemptError,    # raised by send() when a call has failed for good
    append_result,      # one JSON line per finished call
    build_request,      # fills {{PROMPT}} and {{SYSTEM_PROMPT}} into a model's recorded body
    check_api_keys,     # refuses to start with a key missing
    end_with_newline,   # repairs a record a killed process left half-written
    export_rows,        # csv / tsv / json / jsonl / sqlite / parquet
    extract,            # reads the answer, reasoning, usage and finish reason from a response
    failure_row,        # the row for a call that failed after its retries
    fill,               # {{name}} substitution, spelling values the way the app did
    parse_args,         # --concurrent, --rate-limit, --timeout, --resume, --output, ...
    print_summary,      # calls succeeded per configuration
    read_results,       # every row in results.jsonl
    send,               # one call with retries; returns {"status", "headers", "data"}
    unstack,            # a JSON parser's object spread into parsed_<key> columns
)
from trial import CALL_ORDER, MODELS, REFUSAL_PHRASES, REPEATS, RETRIES, SYSTEM_PROMPT
from trial import ATTRIBUTES, PROMPT_TEMPLATE, VARIABLES
parse = None
post_parse = None

# Whether the parser returns a JSON object whose keys become parsed_<key> columns.
UNSTACK_JSON = False

try:
    from tqdm import tqdm
except ImportError:  # pip install tqdm for a progress bar; without it, a count every 25 calls
    def tqdm(iterable, total=None, desc=None):
        for done, item in enumerate(iterable, 1):
            if done % 25 == 0 or done == total:
                print(f"  {done}/{total}")
            yield item


def plan_tasks():
    """Which prompts are sent: every combination of VARIABLES, times REPEATS.
    VARIABLES is listed in the order the app sweeps it, the last name varying
    fastest, so combination i here is combination i in the app. ATTRIBUTES[name][i]
    labels VARIABLES[name][i] and is recorded as an attr_<name>__<key> column
    beside the value; it is not put into the prompt."""
    names = list(VARIABLES)
    values_per_name = [VARIABLES[name] or [""] for name in names]   # an empty list counts as one empty value, as the app counts it
    tasks = []
    combinations = list(itertools.product(*(range(len(values)) for values in values_per_name)))
    for repeat in range(REPEATS):
        for combo, positions in enumerate(combinations):
            values = {name: values_per_name[i][position] for i, (name, position) in enumerate(zip(names, positions))}
            context = dict(values)
            for i, name in enumerate(names):
                labels = ATTRIBUTES.get(name) or []
                for key, label in (labels[positions[i]] if positions[i] < len(labels) else {}).items():
                    context[f"attr_{name}__{key}"] = label
            tasks.append({
                "task_id": f"combo{combo}_r{repeat}",
                "prompt": fill(PROMPT_TEMPLATE, values),        # {{name}} filled from this combination
                "system_prompt": fill(SYSTEM_PROMPT, values),
                "context": context,                              # recorded beside the result, column for column
                "repeat_index": repeat,
            })
    return tasks


def task_id_for(model, task):
    return f"config{model['config_index']}_{task['task_id']}"


def report_retry(model, attempt, error, wait):
    """Printed by send() before each wait, so a run being rate limited says so."""
    print(f"Retry {attempt} {model['name']} in {wait:.1f}s: {str(error)[:100]}")


def perform_call(order, model, task, args):
    """One call, start to finish: build the request, send it, read the answer,
    parse it, append the row to results.jsonl. Returns the row."""
    task_id = task_id_for(model, task)
    started = time.monotonic()

    # A dataset column or variable named like one of the run's own columns is
    # recorded as var_<name>, so it cannot overwrite the run's record.
    context = {(f"var_{name}" if name in BASE_COLUMNS else name): value
               for name, value in task["context"].items()}

    # The recorded body with the two markers replaced. Nothing else is touched:
    # a literal {{PROMPT}} inside the article text stays as it is.
    headers, body = build_request(model, task)

    try:
        # Sent, and retried per RETRIES on a network error, a 429, a 5xx or a
        # provider error envelope saying so; each retry is reported by
        # report_retry. Waits for its turn under the rate limit before every
        # attempt.
        response = send(model, headers, body, RETRIES, args.timeout, args.rate_limit, report_retry)

        # The answer at extract_paths, first path that has one, plus reasoning,
        # token counts and finish_reason from their own paths.
        answer = extract(response, model)

        # The parser the app ran. A failure is recorded as text, not raised, so
        # one bad response cannot stop the run.
        try:
            parsed = parse(answer["extracted"]) if parse else None
        except Exception as error:
            parsed = f"PARSER_ERROR: {error}"

        # A second parser over the same answer, when the trial has one.
        try:
            post_parsed = post_parse(answer["extracted"]) if post_parse and answer["extracted"] else None
        except Exception as error:
            post_parsed = f"PARSER_ERROR: {error}"

        # A response containing any refusal phrase is flagged, and still parsed.
        refused = any(phrase.lower() in answer["extracted"].lower() for phrase in REFUSAL_PHRASES)

        row = {
            "order": order,
            "task_id": task_id,
            "config_index": model["config_index"],
            "model_name": model["name"],
            "display_name": model["display_name"],
            "repeat_index": task["repeat_index"],
            "prompt": task["prompt"],
            "system_prompt": task["system_prompt"],
        }
        row.update(context)
        row.update((f"param_{name}", value) for name, value in model["parameters"].items())
        row.update({
            "success": 1,
            "http_status": response["status"],
            "response_headers": response["headers"],
            "response_data": response["data"],               # the full response body, verbatim
            "extracted": answer["extracted"],
            "reasoning": answer["reasoning"],
            "subprovider": answer["subprovider"],
            "finish_reason": answer["finish_reason"],
            "prompt_tokens": answer["usage"].get("prompt_tokens"),
            "completion_tokens": answer["usage"].get("completion_tokens"),
            "total_tokens": answer["usage"].get("total_tokens"),
            "cost": answer["usage"].get("cost"),
            "input_cost": answer["usage"].get("input_cost"),
            "output_cost": answer["usage"].get("output_cost"),
            "parsed": parsed,
            "refused": refused,
            "post_parsed": post_parsed,
            "error": None,
        })
    except ApiAttemptError as error:
        # success 0, the error text, and whatever status, headers, body and
        # usage came back, so a failed call keeps its evidence and its cost.
        row = failure_row(order, task_id, model, task, context, error)
        print(f"FAILED {model['name']}: {str(error)[:100]}")

    row["duration_seconds"] = round(time.monotonic() - started, 3)
    append_result(args.record, row)
    return row


def main():
    args = parse_args()

    # Save raw outputs in the specified repository folders.
    raw_jsons_dir = "/Users/sumedharai/Documents/GitHub/DSC180_A09_Rai/raw_jsons"
    raw_csvs_dir = "/Users/sumedharai/Documents/GitHub/DSC180_A09_Rai/raw_csvs"
    os.makedirs(raw_jsons_dir, exist_ok=True)
    os.makedirs(raw_csvs_dir, exist_ok=True)

    # Keep the append-only run record as JSONL so --resume continues to work.
    args.record = os.path.join(raw_jsons_dir, "results_initial_study.jsonl")
    csv_output_file = os.path.join(raw_csvs_dir, "results_initial_study.csv")
    json_output_file = os.path.join(raw_jsons_dir, "results_initial_study.json")

    if args.max_retries is not None:      # --max-retries and --backoff-max override trial.py for one run
        RETRIES.max_retries = args.max_retries
    if args.backoff_max is not None:
        RETRIES.backoff_max = args.backoff_max
    check_api_keys(MODELS)

    # Every task for every model, in the same order the app planned the trial;
    # the export reads in this order too.
    tasks = plan_tasks()
    if CALL_ORDER == "sequential":
        tasks_by_repeat = [[task for task in tasks if task["repeat_index"] == repeat]
                           for repeat in range(REPEATS)]
        pairs = ((task, model) for repeat_tasks in tasks_by_repeat
                 for model in MODELS for task in repeat_tasks)
    else:
        pairs = ((task, model) for task in tasks for model in MODELS)
    calls = [(order, model, task) for order, (task, model) in enumerate(pairs)]

    # Resume: skip whatever the record already has as succeeded. Without
    # --resume, an existing record is refused rather than silently appended to.
    if args.resume:
        end_with_newline(args.record)
        done = {row["task_id"] for row in read_results(args.record) if row["success"] == 1}
    elif os.path.exists(args.record):
        raise SystemExit(f"{args.record} exists. Pass --resume to continue it, or move it aside to start fresh.")
    else:
        done = set()
    todo = [call for call in calls if task_id_for(call[1], call[2]) not in done]
    print(f"{len(calls)} calls | {len(done)} already done | {args.concurrent} concurrent | {args.rate_limit}/s")
    print(f"Record: {args.record}\n")

    # The loop: args.concurrent calls in flight at once. Every finished call is
    # already in the record by the time it comes back here.
    with ThreadPoolExecutor(max_workers=args.concurrent) as pool:
        results = pool.map(lambda call: perform_call(*call, args), todo)
        for _ in tqdm(results, total=len(todo), desc="Running"):
            pass

    rows = sorted(read_results(args.record), key=lambda row: row["order"])
    print_summary(MODELS, rows)

    # Export both requested formats from the completed run record.
    csv_path = export_rows(rows, "csv", csv_output_file, UNSTACK_JSON)
    json_path = export_rows(rows, "json", json_output_file, UNSTACK_JSON)
    print(f"\nWrote {csv_path}\nWrote {json_path}\nRecord: {args.record}")


if __name__ == "__main__":
    main()
