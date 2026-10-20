"""results.jsonl: one JSON line per finished call, appended as it completes.

The record is the run. Every export is a rendering of it. A row carries the
full response body, so nothing has to be requested again to re-parse or
re-export. An interrupted run continues from the record: rows that say success
are skipped, everything else runs, and a task recorded twice keeps its last row.
"""
import json
import os
import threading

from .prompts import js_json

# The columns every row has, in this order; the export lists them first. A
# dataset column or variable with one of these names is recorded as var_<name>.
BASE_COLUMNS = [
    "order", "task_id", "config_index", "model_name", "display_name", "repeat_index",
    "prompt", "system_prompt", "success", "http_status", "response_headers", "response_data",
    "extracted", "reasoning", "subprovider", "finish_reason",
    "prompt_tokens", "completion_tokens", "total_tokens", "cost", "input_cost", "output_cost",
    "parsed", "refused", "post_parsed", "error", "duration_seconds",
]

_append_lock = threading.Lock()


def append_result(path, row):
    """Append one finished call as one JSON line. Safe to call from many threads."""
    with _append_lock, open(path, "a", encoding="utf-8") as handle:
        # ASCII escaping keeps even a malformed lone Unicode surrogate valid
        # JSON and UTF-8. read_results decodes the escapes back to their values;
        # user-facing exports then render them with their own format policy.
        handle.write(js_json(row, ascii_only=True) + "\n")


def read_results(path):
    """Every row in the record. A task recorded twice keeps its last row.

    A half-written line, which a process killed mid-write leaves behind, is
    skipped with a note; its call is not recorded, so it runs again.
    """
    if not os.path.exists(path):
        return []
    rows = {}
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                print(f"  ignoring unreadable line {number} of {path}")
                continue
            rows[row["task_id"]] = row
    return list(rows.values())


def end_with_newline(path):
    """Called before resuming: a killed process can leave the record without its final newline."""
    if not os.path.exists(path):
        return
    with open(path, "rb") as handle:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            return
        handle.seek(-1, os.SEEK_END)
        torn = handle.read(1) != b"\n"
    if torn:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("\n")


def failure_row(order, task_id, model, task, context, error):
    """The row for a call that failed after its retries.

    success is 0, error says why, and whatever status, headers, body and usage
    came back are kept: a failed call can still have been billed, and the app
    counts that spend.
    """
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
    row.update((f"param_{name}", value) for name, value in model.get("parameters", {}).items())
    row.update({
        "success": 0,
        "http_status": error.status,
        "response_headers": error.headers,
        "response_data": error.data,
        "error": str(error),
    })
    row.update(error.usage)
    return row
