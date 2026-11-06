"""The flags, the key check, the rate limit, and the summary."""
import argparse
import getpass
import os
import sys
import threading
import time

OUTPUT_FORMATS = ["csv", "tsv", "json", "jsonl", "sqlite", "parquet"]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Auditomatic experiment runner")
    parser.add_argument("--output", "-o", choices=OUTPUT_FORMATS, default="csv", help="Export format (default: csv)")
    parser.add_argument("--output-file", "-f", help="Export filename (default: results.<format>)")
    parser.add_argument("--concurrent", "-c", type=int, default=10, help="Simultaneous requests (default: 10)")
    parser.add_argument("--rate-limit", "-r", type=float, default=5.0, help="Max requests/second, retries included (default: 5.0)")
    parser.add_argument("--timeout", "-t", type=int, default=90, help="Per-request timeout in seconds (default: 90)")
    parser.add_argument("--resume", action="store_true", help="Continue the record in this directory")
    parser.add_argument("--record", default="results.jsonl", help="The record file (default: results.jsonl)")
    parser.add_argument("--max-retries", type=int, help="Override the retry count trial.py sets")
    parser.add_argument("--backoff-max", type=float, help="Override the backoff ceiling trial.py sets, in seconds")
    return parser.parse_args(argv)


def check_api_keys(models):
    """Verify every key the models need is set, or exit saying which is missing.

    At a terminal, a key that is not set is asked for instead: typed hidden, put
    in this process's environment for this run only, and written nowhere.
    Without a terminal (a pipe, nohup, CI) nobody would answer, so the run
    stops as it always has.
    """
    print("Checking API keys...")
    needed = {}
    keyless = []
    for model in models:
        env_var = model.get("api_key_env")
        (needed.setdefault(env_var, []).append(model["name"]) if env_var else keyless.append(model["name"]))
    at_terminal = sys.stdin is not None and sys.stdin.isatty()
    for name in sorted(needed):
        if os.getenv(name):
            print(f"  {name}: OK ({len(needed[name])} models)")
        elif at_terminal and ask_for_key(name, len(needed[name])):
            print(f"  {name}: entered for this run ({len(needed[name])} models)")
        else:
            at_terminal = False  # Enter alone means stop: ask for nothing more
    if keyless:
        print(f"  No key required: {len(keyless)} models")
    missing = [name for name in sorted(needed) if not os.getenv(name)]
    if missing:
        print("\nMissing API keys:")
        for name in missing:
            print(f"  {name} (needed for {len(needed[name])} models)")
        print("\nSet them with:")
        for name in missing:
            print(f"  export {name}='your-key-here'")
        sys.exit(1)
    print(f"All {len(models)} models ready\n")


def ask_for_key(name, model_count):
    """Ask for one key at the terminal; True when one was given."""
    try:
        key = getpass.getpass(f"  {name} is not set ({model_count} models need it). Paste the key, or press Enter to stop: ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    if key:
        os.environ[name] = key
    return bool(key)


# The rate limit: one clock shared by every thread, so N threads together never
# start more than per_second calls in a second.
_turn_lock = threading.Lock()
_next_start = [0.0]


def wait_for_turn(per_second):
    """Sleep until this call may start, keeping starts 1/per_second apart across all threads."""
    if not per_second or per_second <= 0:
        return
    with _turn_lock:
        start = max(time.monotonic(), _next_start[0])
        _next_start[0] = start + 1.0 / per_second
    time.sleep(max(0.0, start - time.monotonic()))


def print_summary(models, rows):
    """Calls succeeded per configuration."""
    print("\nResults by configuration:")
    for model in models:
        mine = [r for r in rows if r["config_index"] == model["config_index"]]
        ok = sum(1 for r in mine if r["success"] == 1)
        print(f"  [{model['config_index']}] {model['display_name']}: {ok}/{len(mine)} ({round(100 * ok / len(mine)) if mine else 0}%)")
