"""Paths, errors, JSON files, rupee formatting and exact tick math."""

import json
import math
import os
import re
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
STATE = os.path.join(DATA, "state")
CACHE = os.path.join(DATA, "cache")
SECRETS = os.path.join(ROOT, "secrets")
CONFIG = os.path.join(ROOT, "config.json")
CONFIG_EXAMPLE = os.path.join(ROOT, "config.example.json")


class NDTError(Exception):
    """A plain-words error for the person running the tool."""


def data_path(*parts):
    return os.path.join(DATA, *parts)


def state_path(*parts):
    return os.path.join(STATE, *parts)


def cache_path(*parts):
    return os.path.join(CACHE, *parts)


# ---------------------------------------------------------------- JSON files

def read_json(path, what="file", required=True, default=None):
    if not path or not os.path.exists(path):
        if required:
            raise NDTError("no %s at %s" % (what, rel(path)))
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except ValueError as e:
        raise NDTError("%s is not valid JSON: %s" % (rel(path), e))


def write_json(path, doc, indent=2):
    """Atomic write: a reader never sees half a file."""
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=indent, ensure_ascii=False, default=str)
        fh.write("\n")
    os.replace(tmp, path)


def rel(path):
    """A path relative to the project, for messages."""
    try:
        p = os.path.relpath(path, ROOT)
        return p if not p.startswith("..") else path
    except ValueError:
        return path


# ---------------------------------------------------------------- numbers

def f(x):
    """float or None."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def D(x, what="a number"):
    """Decimal from a float/str without binary noise (repr of a float)."""
    try:
        if isinstance(x, Decimal):
            return x
        if isinstance(x, float):
            return Decimal(repr(x))
        if isinstance(x, int):
            return Decimal(x)
        return Decimal(str(x).strip().replace(",", "").replace("₹", "").replace("Rs.", "").strip())
    except (InvalidOperation, ValueError):
        raise NDTError("%s is not a number: %r" % (what, x))


def to_tick(price, tick, mode="nearest"):
    """Round a price to a multiple of the tick size, exactly.

    mode: "down" (a long's stop: away from the entry), "up", or "nearest" (half up).
    NSE rejects an order whose price is not a multiple of the stock's tick size."""
    p, t = D(price), D(tick)
    if t <= 0:
        raise NDTError("tick size must be above 0, got %s" % tick)
    q = p / t
    rounding = {"down": ROUND_FLOOR, "up": ROUND_CEILING, "nearest": ROUND_HALF_UP}[mode]
    n = q.quantize(Decimal(1), rounding=rounding)
    return float((n * t).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def on_tick(price, tick):
    """Is the price an exact multiple of the tick?"""
    p, t = D(price), D(tick)
    return t > 0 and (p / t) == (p / t).to_integral_value()


def r2(x):
    return None if x is None else round(float(x) + 0.0, 2) + 0.0


def paise(x):
    """Rupees -> integer paise (exact for 2-decimal prices)."""
    return int(D(x).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) * 100)


# ---------------------------------------------------------------- rupees

def _group_indian(n):
    """1234567 -> '12,34,567' (Indian digit grouping: lakhs and crores)."""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def inr(x, decimals=2, sign=False):
    """Rupees with Indian grouping: inr(1234567.5) -> 'Rs 12,34,567.50'.

    ASCII 'Rs' so it prints cleanly in any terminal; the dashboard shows the
    rupee sign."""
    if x is None:
        return "n/a"
    v = float(x)
    neg = v < 0
    v = abs(v)
    q = Decimal(repr(v)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP) if decimals else \
        Decimal(repr(v)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    whole = int(q)
    frac = ""
    if decimals:
        frac = "." + ("%0*d" % (decimals, int((q - whole) * (10 ** decimals))))
    s = "Rs " + _group_indian(whole) + frac
    if neg:
        return "-" + s
    return ("+" + s) if sign and v > 0 else s


def crore(x):
    """Rupees -> 'Rs 1,234.5 cr' for big numbers."""
    if x is None:
        return "n/a"
    v = float(x) / 1e7
    return "Rs %s cr" % ("{:,.2f}".format(v) if abs(v) < 100 else "{:,.0f}".format(v))


def num(x):
    """1 -> '1', 1.5 -> '1.5', 2.25 -> '2.25'."""
    v = float(x)
    if v == int(v):
        return str(int(v))
    return ("%.4f" % v).rstrip("0").rstrip(".")


def pct(x, digits=2, sign=True):
    if x is None:
        return "n/a"
    return ("%+.*f%%" if sign else "%.*f%%") % (digits, float(x))


SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,19}$")


def clean_symbol(s):
    """An NSE trading symbol: upper case, letters, digits, & and - (M&M, BAJAJ-AUTO)."""
    t = str(s or "").strip().upper()
    if t.endswith(".NS"):
        t = t[:-3]
    if not SYMBOL_RE.match(t):
        raise NDTError("%r does not look like an NSE symbol (e.g. RELIANCE, M&M, BAJAJ-AUTO)" % s)
    return t


def load_config():
    """config.json merged over the defaults in config.example.json."""
    base = read_json(CONFIG_EXAMPLE, "example config", required=False, default={}) or {}
    user = read_json(CONFIG, "config", required=False, default={}) or {}
    cfg = dict(base)
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            merged = dict(cfg[k])
            merged.update(v)
            cfg[k] = merged
        else:
            cfg[k] = v
    cfg["_has_user_config"] = os.path.exists(CONFIG)
    return cfg


DISCLAIMER = "Education and tooling, not financial advice. Most people who day trade lose money."
