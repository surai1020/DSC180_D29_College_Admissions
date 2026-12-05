"""The record rendered as a table, in one of six formats.

Formats differ in what they can say about a column, and that decides what a
writer has to do:

* csv, tsv: no types. Every cell is text, so the only decision is spelling,
  and ``spell`` makes it the way the app does.
* json, jsonl: a type per cell, carried by the value itself. Nothing to decide;
  a blank is ``null``.
* parquet, sqlite: one type per column. Parquet insists on it; SQLite records
  it as the column's affinity. So the column is read first: every non-blank
  cell a number makes a double column, every one a boolean a boolean column,
  anything else, including a column that mixes numbers with a PARSER_ERROR
  string, is text. A whole number becomes a double because the app's numbers
  already are doubles; the same trial exported from the app and from here has
  the same schema.

Excel is not here. Its cells hold at most 32,767 characters and a long response
has to be split across columns to survive; that is a rendering problem the app
solves, and a spreadsheet can open the CSV.
"""
import os
import re
import sqlite3

from .prompts import js_json, spell
from .record import BASE_COLUMNS

# --- Columns and types --------------------------------------------------------


def columns_of(rows, base_columns):
    """The base columns, then every other key in first-seen order."""
    extra = []
    for row in rows:
        for key in row:
            if key not in base_columns and key not in extra:
                extra.append(key)
    return list(base_columns) + extra


def is_blank(value):
    return value is None or value == "" or (isinstance(value, float) and value != value)


def column_type(values):
    """``number``, ``boolean``, ``json`` or ``string``, read from what the non-blank cells are.

    A column is typed only when every non-blank value already carries that
    type; anything mixed is text. This is the app's ``readColumnType``; nothing
    reads the inside of a string, so numeric-looking text stays text.
    """
    seen = None
    for value in values:
        if is_blank(value):
            continue
        if isinstance(value, bool):
            kind = "boolean"
        elif isinstance(value, (int, float)):
            kind = "number"
        elif isinstance(value, (dict, list)):
            kind = "json"
        else:
            kind = "string"
        if seen is None:
            seen = kind
        elif seen != kind:
            return "string"
    return seen or "string"


# --- Unstacking a JSON parser's object into columns --------------------------
# The contract the app's `json-extraction.ts` also follows, and
# `fixtures/json-extraction-contract.json` pins: every dotted key present
# across the records becomes a column, sorted, four levels deep; a nested
# object is both a column of compact JSON and a parent of further columns.


def discover_parsed_columns(records, prefix="parsed", max_depth=4):
    """Every dotted key present across the records, sorted and prefixed."""
    seen = {}

    def collect(obj, path_prefix, depth):
        for key, value in obj.items():
            path = (path_prefix + "." + key) if path_prefix else key
            seen[prefix + "_" + path] = True
            if depth < max_depth and isinstance(value, dict):
                collect(value, path, depth + 1)

    for record in records:
        if isinstance(record, dict):
            collect(record, "", 1)
    return sorted(seen.keys())


def extract_parsed_cell(record, field_id, prefix="parsed"):
    """The cell for one discovered column: a scalar as itself, an object or list as compact JSON, absent as None."""
    if not isinstance(record, dict):
        return None
    value = record
    for key in field_id[len(prefix) + 1:].split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return js_json(value)
    return value


def unstack(rows, column="parsed", prefix="parsed"):
    """Replace ``column`` with one ``<prefix>_<dotted.key>`` column per discovered field.

    A cell that is not an object, a blank, a PARSER_ERROR or a scalar,
    contributes no fields; its row gets blanks in every unstacked column.
    """
    objects = [row.get(column) if isinstance(row.get(column), dict) else {} for row in rows]
    names = discover_parsed_columns(objects, prefix)
    return [
        {**{k: v for k, v in row.items() if k != column}, **{name: extract_parsed_cell(obj, name, prefix) for name in names}}
        for row, obj in zip(rows, objects)
    ]


# --- Writers ------------------------------------------------------------------

_SIGNED_NUMBER = re.compile(r"^[+-](?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\s*$")


def guarded_text(value):
    """The cell's spelling, with the app's formula guard.

    A text cell a spreadsheet would read as a formula -- one starting with
    ``=``, ``+``, ``-``, ``@``, a tab or a carriage return -- gets a leading
    apostrophe, except a plain signed number, which is data. Only a value that
    was text is guarded: a number rendered to "-5" is a number.
    """
    text = spell(value)
    if isinstance(value, str) and text and text[0] in "=+-@\t\r" and not (text[0] in "+-" and _SIGNED_NUMBER.match(text)):
        return "'" + text
    return text


def csv_cell(value):
    """RFC 4180 quoting: a cell holding a comma, a quote or a line break is quoted, quotes doubled."""
    text = guarded_text(value)
    return '"' + text.replace('"', '""') + '"' if any(c in text for c in ',"\n\r') else text


def tsv_cell(value):
    """The app never quotes a TSV cell; it spells the transport characters out."""
    return guarded_text(value).replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")


def write_delimited(path, columns, table, cell, separator, bom):
    """Every line newline-terminated. A CSV starts with a byte-order mark, as the app's download does."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        if bom:
            handle.write("\ufeff")
        for cells in [columns, *([r.get(c) for c in columns] for r in table)]:
            handle.write(separator.join(cell(c) for c in cells) + "\n")


def write_json(path, columns, table, lines):
    """``JSON.stringify`` of one record per row: indented by two for the array, compact per line for JSONL."""
    records = [{c: (None if is_blank(r.get(c)) else r.get(c)) for c in columns} for r in table]
    with open(path, "w", encoding="utf-8", newline="") as handle:
        if lines:
            for record in records:
                handle.write(js_json(record) + "\n")
        else:
            handle.write(js_json(records, indent=2))


def write_sqlite(path, columns, table):
    """One table, ``export_data``: REAL affinity for a number column, INTEGER for a boolean one, none otherwise.

    No affinity for a text or mixed column, deliberately: declaring one would
    make SQLite coerce every value to one storage class, and a mixed column
    needs each cell to keep its own.
    """
    quote = lambda name: '"' + name.replace('"', '""') + '"'
    affinity = {"number": " REAL", "boolean": " INTEGER", "json": "", "string": ""}
    types = [column_type([r.get(c) for r in table]) for c in columns]

    def bind(value, kind):
        if is_blank(value):
            return None
        if kind == "boolean" or isinstance(value, bool):
            return 1 if value else 0
        if isinstance(value, (int, float)):
            return value
        return spell(value)
    connection = sqlite3.connect(path)
    try:
        connection.execute(f"CREATE TABLE export_data ({', '.join(quote(c) + affinity[t] for c, t in zip(columns, types))})")
        connection.executemany(f"INSERT INTO export_data VALUES ({', '.join('?' for _ in columns)})",
                               (tuple(bind(r.get(c), t) for c, t in zip(columns, types)) for r in table))
        connection.commit()
    finally:
        connection.close()


def write_parquet(path, columns, table):
    """One Arrow column per table column, typed by ``column_type``: double, bool, or string."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as error:
        raise SystemExit("Parquet output needs pyarrow: pip install pyarrow") from error
    arrays = []
    for name in columns:
        cells = [r.get(name) for r in table]
        kind = column_type(cells)
        if kind == "number":
            arrays.append(pa.array([None if is_blank(v) else float(v) for v in cells], pa.float64()))
        elif kind == "boolean":
            arrays.append(pa.array([None if is_blank(v) else bool(v) for v in cells], pa.bool_()))
        else:
            arrays.append(pa.array([None if is_blank(v) else spell(v) for v in cells], pa.string()))
    pq.write_table(pa.table(arrays, names=list(columns)), path)


def export_rows(rows, fmt, path, unstack_json=False):
    """Render the record to `path` in `fmt` and return `path`. The base columns come first, then every other key in first-seen order."""
    table = unstack(rows) if unstack_json else rows
    columns = columns_of(table, BASE_COLUMNS)
    if fmt == "csv":
        write_delimited(path, columns, table, csv_cell, ",", bom=True)
    elif fmt == "tsv":
        write_delimited(path, columns, table, tsv_cell, "\t", bom=False)
    elif fmt == "json":
        write_json(path, columns, table, lines=False)
    elif fmt == "jsonl":
        write_json(path, columns, table, lines=True)
    elif fmt == "sqlite":
        if os.path.exists(path):
            os.remove(path)
        write_sqlite(path, columns, table)
    elif fmt == "parquet":
        write_parquet(path, columns, table)
    else:
        raise ValueError(f"Unknown output format: {fmt}")
    return path

