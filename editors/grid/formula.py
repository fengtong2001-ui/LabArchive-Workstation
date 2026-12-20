"""Formula tokenizer, parser, evaluator and reference translator for the grid editor.

Supported subset: numbers, strings, cell refs with optional $ locks, A1:B2 ranges,
external refs written as [alias]Sheet!A1[:B2], arithmetic/comparison operators,
parentheses and a small set of functions (SUM, AVERAGE, MIN, MAX, COUNT, IF, ABS,
ROUND, AND, OR, NOT).  No eval(), no Python expressions, no macros.
"""
from __future__ import annotations

import math
import re

from .address import AddressError, expand_bounds_bounds, format_ref, parse_ref, translate_ref_text

FUNCTIONS = {"SUM", "AVERAGE", "MIN", "MAX", "COUNT", "IF", "ABS", "ROUND", "AND", "OR", "NOT"}
ALIAS_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
SHEET_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff .\-]*$")

TOKEN_RE = re.compile(r"""
    (?P<WS>\s+)
  | (?P<STRING>"(?:[^"]|"")*")
  | (?P<EXTERNAL>\[[A-Za-z0-9_.\-]+\][A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff .\-]*!\$?[A-Za-z]{1,3}\$?[1-9][0-9]*(?::\$?[A-Za-z]{1,3}\$?[1-9][0-9]*)?)
  | (?P<REF>\$?[A-Za-z]{1,3}\$?[1-9][0-9]*(?::\$?[A-Za-z]{1,3}\$?[1-9][0-9]*)?)
  | (?P<NUMBER>[0-9]+(?:\.[0-9]+)?)
  | (?P<IDENT>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<OP><=|>=|<>|[+\-*/^(),%<>=&])
""", re.VERBOSE | re.DOTALL)


class FormulaError(ValueError):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = dict(details or {})


class EvalError(Exception):
    def __init__(self, value):
        super().__init__(value)
        self.value = value


def tokenize(text: str):
    if not isinstance(text, str) or not text.startswith("="):
        raise FormulaError("invalid_request", "formula must start with '='")
    tokens = []
    pos = 1
    n = len(text)
    while pos < n:
        m = TOKEN_RE.match(text, pos)
        if not m or m.end() == pos:
            raise FormulaError("invalid_request", f"unexpected character at position {pos}",
                               {"formula": text, "position": pos})
        kind = m.lastgroup
        raw = m.group(0)
        start, end = m.start(), m.end()
        pos = end
        if kind == "WS":
            continue
        tokens.append({"kind": kind, "text": raw, "start": start, "end": end})
    if not tokens:
        raise FormulaError("invalid_request", "empty formula")
    return tokens


def _parse_ref_range(raw: str):
    parts = raw.split(":")
    if len(parts) == 1:
        info = parse_ref(parts[0])
        cell = format_ref(info["col"], info["row"])
        return cell, cell, (info["row"], info["col"], info["row"], info["col"])
    if len(parts) == 2:
        r0, c0, r1, c1 = expand_bounds_bounds(parts[0], parts[1])
        return format_ref(c0, r0), format_ref(c1, r1), (r0, c0, r1, c1)
    raise AddressError("invalid_ref", f"malformed reference range {raw!r}")


def _split_external(text: str):
    m = re.match(r"^\[([^\]]+)\]([^!]+)!(.+)$", text)
    if not m:
        raise FormulaError("invalid_ref", f"malformed external reference {text!r}")
    alias, sheet, ref = m.group(1), m.group(2), m.group(3)
    if not ALIAS_RE.match(alias) or not SHEET_RE.match(sheet):
        raise FormulaError("invalid_ref", f"invalid external reference {text!r}")
    return alias, sheet, ref


class _Parser:
    def __init__(self, tokens, text):
        self.tokens = tokens
        self.text = text
        self.i = 0

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self):
        tok = self.peek()
        if tok is None:
            raise FormulaError("invalid_request", "unexpected end of formula")
        self.i += 1
        return tok

    def expect_op(self, op):
        tok = self.take()
        if tok["kind"] != "OP" or tok["text"] != op:
            raise FormulaError("invalid_request", f"expected {op!r} at position {tok['start']}")

    def parse(self):
        node = self.parse_compare()
        if self.i != len(self.tokens):
            tok = self.tokens[self.i]
            raise FormulaError("invalid_request", f"unexpected token {tok['text']!r} at position {tok['start']}")
        return node

    def parse_compare(self):
        node = self.parse_add()
        while True:
            tok = self.peek()
            if tok and tok["kind"] == "OP" and tok["text"] in ("=", "<>", "<", ">", "<=", ">="):
                self.take()
                node = ("bin", tok["text"], node, self.parse_add())
            else:
                return node

    def parse_add(self):
        node = self.parse_mul()
        while True:
            tok = self.peek()
            if tok and tok["kind"] == "OP" and tok["text"] in ("+", "-", "&"):
                self.take()
                node = ("bin", tok["text"], node, self.parse_mul())
            else:
                return node

    def parse_mul(self):
        node = self.parse_unary()
        while True:
            tok = self.peek()
            if tok and tok["kind"] == "OP" and tok["text"] in ("*", "/"):
                self.take()
                node = ("bin", tok["text"], node, self.parse_unary())
            else:
                return node

    def parse_unary(self):
        tok = self.peek()
        if tok and tok["kind"] == "OP" and tok["text"] in ("+", "-"):
            self.take()
            operand = self.parse_unary()
            return ("neg", operand) if tok["text"] == "-" else operand
        return self.parse_power()

    def parse_power(self):
        node = self.parse_primary()
        tok = self.peek()
        if tok and tok["kind"] == "OP" and tok["text"] == "^":
            self.take()
            node = ("bin", "^", node, self.parse_unary())
        return node

    def parse_primary(self):
        tok = self.take()
        kind = tok["kind"]
        if kind == "NUMBER":
            return ("number", int(tok["text"]) if "." not in tok["text"] else float(tok["text"]))
        if kind == "STRING":
            return ("string", tok["text"][1:-1].replace('""', '"'))
        if kind == "REF":
            try:
                start, end, bounds = _parse_ref_range(tok["text"])
            except AddressError as exc:
                raise FormulaError("invalid_ref", exc.message)
            if ":" in tok["text"]:
                return ("local_range", bounds)
            return ("local_cell", start)
        if kind == "EXTERNAL":
            alias, sheet, ref = _split_external(tok["text"])
            try:
                start, end, bounds = _parse_ref_range(ref)
            except AddressError as exc:
                raise FormulaError("invalid_ref", exc.message)
            if ":" in ref:
                return ("ext_range", alias, sheet, bounds)
            return ("ext_cell", alias, sheet, start)
        if kind == "IDENT":
            name = tok["text"].upper()
            nxt = self.peek()
            if nxt and nxt["kind"] == "OP" and nxt["text"] == "(":
                if name not in FUNCTIONS:
                    raise FormulaError("unsupported_operation", f"unsupported formula function {name}")
                self.take()
                args = []
                nxt = self.peek()
                if nxt and nxt["kind"] == "OP" and nxt["text"] == ")":
                    self.take()
                    return ("func", name, args)
                while True:
                    args.append(self.parse_compare())
                    sep = self.take()
                    if sep["kind"] == "OP" and sep["text"] == ",":
                        continue
                    if sep["kind"] == "OP" and sep["text"] == ")":
                        break
                    raise FormulaError("invalid_request", f"expected ',' or ')' at position {sep['start']}")
                return ("func", name, args)
            if name == "TRUE":
                return ("bool", True)
            if name == "FALSE":
                return ("bool", False)
            raise FormulaError("invalid_request", f"unknown name {tok['text']!r}")
        if kind == "OP" and tok["text"] == "(":
            node = self.parse_compare()
            close = self.take()
            if close["kind"] != "OP" or close["text"] != ")":
                raise FormulaError("invalid_request", f"expected ')' at position {close['start']}")
            return node
        raise FormulaError("invalid_request", f"unexpected token {tok['text']!r} at position {tok['start']}")


def parse_formula(text: str):
    tokens = tokenize(text)
    return _Parser(tokens, text).parse()


def validate_formula(text: str):
    ast = parse_formula(text)
    local, external = collect_references(ast)
    return ast, local, external


def collect_references(ast):
    local = []
    external = []

    def walk(node):
        tag = node[0]
        if tag == "local_cell":
            info = parse_ref(node[1])
            local.append((info["row"], info["col"], info["row"], info["col"]))
        elif tag == "local_range":
            local.append(node[1])
        elif tag == "ext_cell":
            local_cell = parse_ref(node[3])
            external.append((node[1], node[2],
                             (local_cell["row"], local_cell["col"],
                              local_cell["row"], local_cell["col"])))
        elif tag == "ext_range":
            external.append((node[1], node[2], node[3]))
        elif tag == "bin":
            walk(node[2])
            walk(node[3])
        elif tag == "neg":
            walk(node[1])
        elif tag == "func":
            for arg in node[2]:
                walk(arg)

    walk(ast)
    return local, external


def translate_formula(text: str, row_delta: int, col_delta: int) -> str:
    if row_delta == 0 and col_delta == 0:
        return text
    tokens = tokenize(text)
    pieces = []
    last = 0
    try:
        for tok in tokens:
            if tok["kind"] not in ("REF", "EXTERNAL"):
                continue
            raw = tok["text"]
            if tok["kind"] == "REF":
                parts = [translate_ref_text(p, row_delta, col_delta) for p in raw.split(":")]
                new = ":".join(parts)
            else:
                prefix, ref = raw.rsplit("!", 1)
                parts = [translate_ref_text(p, row_delta, col_delta) for p in ref.split(":")]
                new = prefix + "!" + ":".join(parts)
            pieces.append(text[last:tok["start"]])
            pieces.append(new)
            last = tok["end"]
    except AddressError as exc:
        raise FormulaError("invalid_ref", exc.message)
    pieces.append(text[last:])
    return "".join(pieces)


def _flatten(value):
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            out.extend(_flatten(item))
        return out
    return [value]


def _norm_number(x):
    if isinstance(x, bool):
        return int(x)
    if isinstance(x, float):
        if math.isfinite(x) and x.is_integer() and abs(x) < 1e15:
            return int(x)
        return x
    return x


def _to_number(v):
    if v is None:
        return 0
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        if v == "":
            return 0
        # Text cells (including text identifiers like "0007") are never coerced.
        raise EvalError("#VALUE!")
    raise EvalError("#VALUE!")


def _to_text(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    return str(v)


def _truthy(v):
    if isinstance(v, (list, tuple)):
        raise EvalError("#VALUE!")
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    return v != ""


def _numbers(args):
    out = []
    for v in _flatten(args):
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out.append(v)
    return out


def evaluate_ast(ast, ctx):
    tag = ast[0]
    if tag in ("number", "string", "bool"):
        return ast[1]
    if tag == "local_cell":
        return ctx.local_cell(ast[1])
    if tag == "local_range":
        return ctx.local_range(ast[1])
    if tag == "ext_cell":
        return ctx.external_cell(ast[1], ast[2], ast[3])
    if tag == "ext_range":
        return ctx.external_range(ast[1], ast[2], ast[3])
    if tag == "neg":
        return _norm_number(-_to_number(evaluate_ast(ast[1], ctx)))
    if tag == "bin":
        op = ast[1]
        left = evaluate_ast(ast[2], ctx)
        right = evaluate_ast(ast[3], ctx)
        if isinstance(left, (list, tuple)) or isinstance(right, (list, tuple)):
            raise EvalError("#VALUE!")
        if op == "&":
            return _to_text(left) + _to_text(right)
        if op in ("=", "<>", "<", ">", "<=", ">="):
            if isinstance(left, str) and isinstance(right, str):
                a, b = left, right
            else:
                a, b = _to_number(left), _to_number(right)
            return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b,
                    "<=": a <= b, ">=": a >= b}[op]
        a, b = _to_number(left), _to_number(right)
        if op == "+":
            return _norm_number(a + b)
        if op == "-":
            return _norm_number(a - b)
        if op == "*":
            return _norm_number(a * b)
        if op == "/":
            if b == 0:
                raise EvalError("#DIV/0!")
            return _norm_number(a / b)
        if op == "^":
            return _norm_number(a ** b)
        raise FormulaError("unsupported_operation", f"unsupported operator {op!r}")
    if tag == "func":
        name, args = ast[1], ast[2]
        if name == "IF":
            if len(args) < 2 or len(args) > 3:
                raise FormulaError("invalid_request", "IF expects 2 or 3 arguments")
            cond = evaluate_ast(args[0], ctx)
            if _truthy(cond):
                return evaluate_ast(args[1], ctx)
            if len(args) == 3:
                return evaluate_ast(args[2], ctx)
            return False
        vals = [evaluate_ast(a, ctx) for a in args]
        if name == "SUM":
            return _norm_number(sum(_numbers(vals)))
        if name == "COUNT":
            return len(_numbers(vals))
        if name == "AVERAGE":
            nums = _numbers(vals)
            if not nums:
                raise EvalError("#DIV/0!")
            return _norm_number(sum(nums) / len(nums))
        if name == "MIN":
            nums = _numbers(vals)
            return _norm_number(min(nums)) if nums else 0
        if name == "MAX":
            nums = _numbers(vals)
            return _norm_number(max(nums)) if nums else 0
        if name == "ABS":
            if len(vals) != 1:
                raise FormulaError("invalid_request", "ABS expects 1 argument")
            return _norm_number(abs(_to_number(vals[0])))
        if name == "ROUND":
            if len(vals) not in (1, 2):
                raise FormulaError("invalid_request", "ROUND expects 1 or 2 arguments")
            num = _to_number(vals[0])
            digits = int(_to_number(vals[1])) if len(vals) == 2 else 0
            factor = 10 ** digits
            scaled = num * factor
            if scaled >= 0:
                rounded = math.floor(scaled + 0.5)
            else:
                rounded = math.ceil(scaled - 0.5)
            return _norm_number(rounded / factor)
        if name == "AND":
            return all(_truthy(evaluate_ast(a, ctx)) for a in args)
        if name == "OR":
            return any(_truthy(evaluate_ast(a, ctx)) for a in args)
        if name == "NOT":
            if len(args) != 1:
                raise FormulaError("invalid_request", "NOT expects 1 argument")
            return not _truthy(evaluate_ast(args[0], ctx))
        raise FormulaError("unsupported_operation", f"unsupported formula function {name}")
    raise FormulaError("invalid_request", f"unknown formula node {tag!r}")


def evaluate_formula_text(text: str, ctx):
    ast = parse_formula(text)
    if ast[0] in ("local_range", "ext_range"):
        raise EvalError("#VALUE!")
    result = evaluate_ast(ast, ctx)
    if isinstance(result, (list, tuple)):
        raise EvalError("#VALUE!")
    return _norm_number(result) if isinstance(result, (int, float)) and not isinstance(result, bool) else result
