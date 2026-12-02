"""The request, sending it with retries, and reading the answer.

Every entry in MODELS carries the exact request body the app sent, with
{{PROMPT}} and {{SYSTEM_PROMPT}} where the text went, and the paths in the
response where the answer, the reasoning, the token counts and the finish
reason were read from. This module substitutes, sends and reads. It knows no
provider by name; everything provider-specific is in those paths.
"""
import json
import os
import random
import re
import time
import urllib.error
import urllib.request

from .cli import wait_for_turn
from .prompts import spell


class RetryPolicy:
    """How hard to try. Edited in trial.py.

    max_retries counts retries, so each call makes up to max_retries + 1
    attempts. The wait between attempts doubles from backoff_min up to
    backoff_max seconds, with random jitter so parallel calls do not retry in
    lockstep.
    """

    def __init__(self, max_retries=5, backoff_min=1, backoff_max=60):
        self.max_retries = max_retries
        self.backoff_min = backoff_min
        self.backoff_max = backoff_max


class ApiAttemptError(Exception):
    """A failed attempt, carrying its evidence. retryable says whether another attempt makes sense."""

    def __init__(self, message, status=None, headers=None, data=None, retryable=True, usage=None, retry_after=None):
        super().__init__(message)
        self.status, self.headers, self.data, self.retryable = status, headers, data, retryable
        self.usage, self.retry_after = usage or {}, retry_after


# --- The request --------------------------------------------------------------

_MARKER = re.compile(r"\{\{(PROMPT|SYSTEM_PROMPT)\}\}")


def build_request(model, task):
    """The recorded body with the two markers replaced, and nothing else touched.

    Only the marker strings in the recorded body are substituted, so a literal
    {{SYSTEM_PROMPT}} inside a user's prompt survives as ordinary text. The API
    key is read from the environment variable model["api_key_env"] names.
    """
    key = os.environ.get(model["api_key_env"], "") if model.get("api_key_env") else ""
    headers = {k: v.replace("{{API_KEY}}", key) for k, v in model["headers"].items()}

    def substitute(value):
        if isinstance(value, str):
            return _MARKER.sub(lambda m: str(task["prompt"]) if m.group(1) == "PROMPT" else (task.get("system_prompt") or ""), value)
        if isinstance(value, list):
            return [substitute(v) for v in value]
        if isinstance(value, dict):
            return {k: substitute(v) for k, v in value.items()}
        return value
    return headers, substitute(model["body"])


# --- Sending ------------------------------------------------------------------


def request_once(model, headers, body, timeout):
    """One physical POST. Returns (status, header pairs, body text); a transport failure is retryable."""
    request = urllib.request.Request(model["url"], data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, list(response.headers.items()), response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, list(error.headers.items()), error.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ApiAttemptError(f"Network error: {error}") from error


def send(model, headers, body, retries, timeout, per_second=None, on_retry=None, transport=request_once):
    """POST the body to model["url"] and return {"status", "headers", "data"}.

    Retried per `retries` when the failure is a network error, a 429, a 5xx, or
    a provider error envelope carrying such a code, including one inside an
    HTTP 200 body. An invalid key or a rejected parameter is not retried.
    Waits for its turn under the rate limit before every attempt, so the limit
    counts what actually leaves the process. A Retry-After header sets the
    floor of the next wait. `on_retry(model, attempt, error, wait)` is called
    before each wait, so the caller can report it. Raises ApiAttemptError with
    the last response attached. `transport` exists so a test can stand in for
    the network.

    The app's rule for what is retryable is classifyApiError in
    src/trials/engine/executor.ts; malformed-body-retry-classification.test.ts
    holds the two to the same answers.
    """
    attempt = 0
    while True:
        attempt += 1
        try:
            wait_for_turn(per_second)
            status, response_headers, text = transport(model, headers, body, timeout)
            data = parse_response(text, status, response_headers, model)
            return {"status": status, "headers": response_headers, "data": data}
        except ApiAttemptError as error:
            if not error.retryable or attempt > retries.max_retries:
                raise
            wait = min(retries.backoff_max, retries.backoff_min * 2 ** (attempt - 1)) * (0.5 + random.random())
            if error.retry_after:
                wait = max(wait, error.retry_after)
            if on_retry:
                on_retry(model, attempt, error, wait)
            time.sleep(wait)


def parse_response(text, status, headers, model):
    """The body as data for a good attempt; ApiAttemptError for a bad one.

    Bad means: not JSON; a status outside 2xx; or a 2xx whose body carries a
    provider error envelope, which several providers send inside a choice.
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ApiAttemptError(f"Invalid JSON response (HTTP {status}): {error}", status, headers, text, retryable=False) from error
    usage = extract_usage(data, model.get("usage_paths"))
    error = find_api_error(data, model)
    retry_after = _retry_after(headers)
    if not 200 <= status < 300:
        message = error_message(error) if error is not None else text[:200]
        raise ApiAttemptError(f"HTTP {status}: {message}", status, headers, data, is_retryable(status, error), usage, retry_after)
    if error is not None:
        raise ApiAttemptError(f"API error: {error_message(error)}", status, headers, data, is_retryable(status, error), usage, retry_after)
    return data


def _retry_after(headers):
    for name, value in headers or []:
        if name.lower() == "retry-after":
            try:
                return float(value)
            except ValueError:
                return None
    return None


def find_api_error(data, model):
    """The provider's own error, if the body carries one: declared paths first, then the common shapes."""
    if not isinstance(data, dict):
        return None
    for path in model.get("error_paths", []):
        configured = value_at(data, path)
        if configured not in (None, ""):
            return configured
    if data.get("error") is not None:
        return data["error"]
    if isinstance(data.get("errors"), list) and data["errors"]:
        return data["errors"][0]
    if data.get("type") == "error":
        return data
    for choice in data.get("choices") or []:
        if isinstance(choice, dict):
            if choice.get("error") is not None:
                return choice["error"]
            if isinstance(choice.get("message"), dict) and choice["message"].get("error") is not None:
                return choice["message"]["error"]
    return None


def error_message(payload):
    if isinstance(payload, str):
        return payload
    if isinstance(payload, dict):
        if isinstance(payload.get("message"), str):
            return payload["message"]
        if isinstance(payload.get("error"), str):
            return payload["error"]
    return json.dumps(payload, ensure_ascii=False)


def error_code(payload):
    if isinstance(payload, dict):
        for key in ("code", "status"):
            try:
                return int(payload[key])
            except (KeyError, TypeError, ValueError):
                continue
    return None


def is_retryable(status, payload):
    """429 and 5xx are retryable, by HTTP status or by the code inside the error envelope; nothing else is."""
    code = error_code(payload)
    return status == 429 or status >= 500 or code == 429 or (code is not None and code >= 500)


# --- Reading the answer -------------------------------------------------------

_FILTER = re.compile(r"^(.+?)\[\?\(@\.(.+?)==(?:'|\")(.+?)(?:'|\")\)\]\.(.+)$")


def value_at(obj, path):
    """Resolve `choices[0].message.content` or `content[?(@.type=='x')].text`.

    The same resolver the app uses (src/shared/utils/json-path.ts). Returns
    None rather than raising when the path does not fit the response.
    """
    if not isinstance(obj, (dict, list)) or not path:
        return None
    filtered = _FILTER.match(path)
    if filtered:
        array_path, field, wanted, rest = filtered.groups()
        array = value_at(obj, array_path)
        match = next((i for i in array if isinstance(i, dict) and i.get(field) == wanted), None) if isinstance(array, list) else None
        return value_at(match, rest) if match is not None else None
    current = obj
    for part in (p for p in re.split(r"[.\[\]]", path) if p):
        if current is None:
            return None
        if part.isdigit():
            if not isinstance(current, list) or int(part) >= len(current):
                return None
            current = current[int(part)]
        else:
            if not isinstance(current, dict):
                return None
            current = current.get(part)
    return current


def first_at(data, paths):
    """The first present value among `paths`. '', 0 and False are real values and are matched."""
    for path in paths or []:
        value = value_at(data, path)
        if value is not None:
            return value
    return None


def first_string_at(data, paths):
    for path in paths or []:
        value = value_at(data, path)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def number_at(data, path):
    """A number at one path, or None. Booleans are not numbers here: "cost": false is not a cost of 0."""
    value = value_at(data, path) if path else None
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def extract_usage(data, paths):
    """Token counts and cost from the declared paths.

    A comma-separated total path means "add these": Ollama reports the halves
    and no total. When no total is declared or found, one is calculated from
    the halves, but only if it comes to more than zero, so a response that
    reported nothing stays absent rather than becoming a confident 0.
    """
    if not paths:
        return {}
    prompt, completion = number_at(data, paths.get("prompt_tokens")), number_at(data, paths.get("completion_tokens"))
    total_path = paths.get("total_tokens")
    if total_path and "," in total_path:
        parts = [n for n in (number_at(data, p.strip()) for p in total_path.split(",")) if n is not None]
        total = sum(parts) if parts else None
    else:
        total = number_at(data, total_path) if total_path else None
    if total is None:
        calculated = (prompt or 0) + (completion or 0)
        total = calculated if calculated > 0 else None
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total,
            "cost": number_at(data, paths.get("cost")), "input_cost": number_at(data, paths.get("input_cost")),
            "output_cost": number_at(data, paths.get("output_cost"))}


_THINK = re.compile(r"<think\b[^>]*>(.*?)</think>", re.IGNORECASE | re.DOTALL)


def split_think_tags(content):
    """Pull <think>...</think> out of an answer, as the app does.

    A pair whose contents are empty contributes no reasoning, and then nothing
    is stripped. Several pairs join with a blank line, and the text around them
    is concatenated with no separator.
    """
    parts, reasoning, last = [], [], 0
    for match in _THINK.finditer(content):
        parts.append(content[last:match.start()])
        if match.group(1).strip():
            reasoning.append(match.group(1).strip())
        last = match.end()
    if not reasoning:
        return content, None
    parts.append(content[last:])
    return "".join(parts), "\n\n".join(reasoning)


def extract(response, model):
    """The answer and what is recorded beside it, from the paths in `model`.

    Returns {"extracted", "reasoning", "subprovider", "finish_reason", "usage"}.
    extracted is the first extract_paths entry that resolves; a 2xx whose
    paths resolve to nothing is a completed call with an empty answer, not a
    failure, and finish_reason says why it stopped. A value that is not text
    is spelled the way the app spells it, since the parser receives it.
    Inline <think> reasoning is split out only when the provider declared no
    reasoning path of its own. Mirrors parseProviderResponse in
    src/models/providers/response-parser.ts; app-vs-bundle-extraction-parity.test.ts
    feeds both the same bodies.
    """
    data = response["data"]
    answer = first_at(data, model["extract_paths"])
    extracted = "" if answer is None else (answer if isinstance(answer, str) else spell(answer))
    reasoning = first_at(data, model.get("reasoning_paths"))
    if not reasoning:
        extracted, inline = split_think_tags(extracted)
        reasoning = inline or reasoning
    return {"extracted": extracted, "reasoning": reasoning,
            "subprovider": first_string_at(data, model.get("subprovider_paths")),
            "finish_reason": first_string_at(data, model.get("finish_reason_paths")),
            "usage": extract_usage(data, model.get("usage_paths"))}
