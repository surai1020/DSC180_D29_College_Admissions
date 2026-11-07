"""Filling a prompt, and spelling a value the way the app spells it.

The app renders values with JavaScript's rules, and a reproduction has to write
the same characters. Python's own str() differs on exactly the values a run
produces most: True/true, 1.0/1, 1e+17/100000000000000000. Everything in this
module exists to close that gap. The TypeScript side of the contract is
normalize.ts for prompts and stringifyTabularCell for cells;
python-parity.test.ts runs both over the same fixtures.
"""
import datetime
import json
import math
import re
from decimal import Decimal


def format_double(value):
    """A finite float spelled the way ECMAScript's Number::toString spells it.

    Python and JavaScript both produce shortest round-trip digits but switch to
    exponent notation at different sizes: Python at 1e16 and 1e-5, JavaScript
    at 1e21 and 1e-7. This takes Python's digits and applies JavaScript's rule.
    """
    if value == 0:
        return "0"  # also collapses -0.0, as String(-0) does
    sign, digits, exponent = Decimal(repr(value)).normalize().as_tuple()
    digits = "".join(str(d) for d in digits)
    prefix = "-" if sign else ""
    point = exponent + len(digits)
    if len(digits) <= point <= 21:
        return prefix + digits + "0" * (point - len(digits))
    if 0 < point <= 21:
        return prefix + digits[:point] + "." + digits[point:]
    if -6 < point <= 0:
        return prefix + "0." + "0" * -point + digits
    mantissa = digits[0] + ("." + digits[1:] if len(digits) > 1 else "")
    return "%s%se%s%d" % (prefix, mantissa, "+" if point > 0 else "-", abs(point - 1))


class _JsEncoder(json.JSONEncoder):
    """json.dumps with JavaScript's float spelling; NaN and infinity become null, as JSON.stringify makes them."""

    def iterencode(self, o, _one_shot=False):
        def floatstr(x):
            return format_double(x) if math.isfinite(x) else "null"
        string_encoder = json.encoder.encode_basestring_ascii if self.ensure_ascii else json.encoder.encode_basestring
        return json.encoder._make_iterencode(
            {}, self.default, string_encoder, self.indent, floatstr,
            self.key_separator, self.item_separator, self.sort_keys, self.skipkeys, _one_shot)(o, 0)


def js_json(value, indent=None, ascii_only=False):
    """JSON.stringify(value), optionally ASCII-escaped for a durable JSON text file."""
    return json.dumps(value, cls=_JsEncoder, ensure_ascii=ascii_only, indent=indent,
                      separators=(",", ":") if indent is None else (",", ": "))


def spell(value):
    """One value as the app spells it into a prompt or a text cell.

    A blank is the empty string; a bool is true/false; a number is spelled by
    format_double; a dict or list is compact JSON; a datetime is its ISO form in
    UTC; anything else is its str().
    """
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return format_double(value) if math.isfinite(value) else ""
    if isinstance(value, datetime.datetime):
        if value.tzinfo is not None:
            value = value.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return "%s.%03dZ" % (value.strftime("%Y-%m-%dT%H:%M:%S"), value.microsecond // 1000)
    if isinstance(value, datetime.date):
        return value.strftime("%Y-%m-%dT00:00:00.000Z")
    if isinstance(value, (dict, list, tuple)):
        try:
            return js_json(value)
        except (TypeError, ValueError):
            return ""
    return str(value)


# The name may hold anything but a brace, and is trimmed, so `{{{a}}}` is the
# placeholder `{{a}}` with a literal brace either side.
_PLACEHOLDER = re.compile(r"\{\{([^{}]+)\}\}")


def fill(template, values):
    """Replace every {{name}} in template with that value's spelling.

    An unknown name contributes no text, matching the app's paste-from-cell
    behaviour: a missing cell and an empty cell both paste nothing. `{{}}` is
    literal text, since nothing can be keyed on nothing.
    """
    if template is None:
        return None

    def replace(match):
        key = match.group(1).strip()
        return spell(values.get(key)) if key else match.group(0)
    return _PLACEHOLDER.sub(replace, template)
