"""Auditomatic reproduction runner.

The mechanics a generated bundle's experiment.py imports, each with one
correct implementation and no decisions of the trial in it. Read them in
this order:

    prompts.py   filling a prompt, and spelling a value the way the app spells it
    api.py       the request, sending it with retries, reading the answer
    record.py    results.jsonl, and the row a failed call gets
    export.py    the record rendered as csv / tsv / json / jsonl / sqlite / parquet
    cli.py       the flags, the key check, the rate limit, the summary

Only the standard library is needed to run. tqdm draws the progress bar when
it is installed; Parquet output needs pyarrow.
"""
from .api import ApiAttemptError, RetryPolicy, build_request, extract, send, value_at
from .cli import check_api_keys, parse_args, print_summary, wait_for_turn
from .export import export_rows, unstack
from .prompts import fill, spell
from .record import BASE_COLUMNS, append_result, end_with_newline, failure_row, read_results

__all__ = ["ApiAttemptError", "RetryPolicy", "build_request", "extract", "send", "value_at",
           "check_api_keys", "parse_args", "print_summary", "wait_for_turn",
           "export_rows", "unstack", "fill", "spell",
           "BASE_COLUMNS", "append_result", "end_with_newline", "failure_row", "read_results"]
