""" Expressions of computed channels: parsing and computation

An expression has the syntax of a Python expression restricted to numbers, the
constants pi and e, the time t, references to signals in braces (e.g.
"hypot({Id}, {Iq})"), arithmetic, comparisons, logical operators and calls of
FUNCTIONS. It is parsed by the ast module and checked node by node: Python
never executes it.

A signal is a pair of float64 arrays of the same size: sample times 't' in
ascending order and sample values 'y'. Each node of the expression is a
signal, a number or a function of time. An operation over several signals is
computed at the union of their sample times over the range where all of them
are defined. The values between the samples are taken from the curves drawn
on the plot: held until the next sample or linearly interpolated. A function
of time is computed at the sample times of the signal it is combined with.
The functions over time (der, integ, mavg, mrms, lpf, shift) work on the
samples of their argument
"""

import ast
from dataclasses import dataclass, field
import functools
import math
from typing import Any, Callable, Sequence

import numpy as np

# Limits of an expression: its length, the depth of its tree of operations and
# the number of references to signals
MAX_LENGTH = 2000
MAX_DEPTH = 50
MAX_REFS = 50

# Named constants of expressions
CONSTANTS = {"pi": math.pi, "e": math.e}

# Name of the time in expressions
TIME = "t"

# Placeholders of references in the parsed text start with these letters: the
# placeholder of the i-th reference starts with the i-th letter
_REF_LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
assert len(_REF_LETTERS) >= MAX_REFS

class ExpressionError(ValueError):
    """
    Indicates an invalid expression or the expression which cannot be
    computed with the given signals

    :param message: Text of the error
    :param offset: Position of the error in the text of the expression, None
        if it does not apply to a part of the text
    """

    def __init__(self, message: str, offset: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.offset = offset

    def describe(self, prefix: str = "error") -> str:
        """
        Gets the message after 'prefix' and the position of the error counted
        from 1, e.g. "error at 5: unknown function 'foo'"
        """
        if self.offset is None:
            return f"{prefix}: {self.message}"
        return f"{prefix} at {self.offset + 1}: {self.message}"

# Kinds of nodes: numbers, functions of time without signals and signals
_CONST, _TIME, _SERIES = range(3)

@dataclass(frozen=True, eq=False)
class _Node:
    """
    A node of a parsed expression at 'offset' of its text
    """
    offset: int
    kind: int

@dataclass(frozen=True, eq=False)
class _Const(_Node):
    """
    A number
    """
    value: float

@dataclass(frozen=True, eq=False)
class _Time(_Node):
    """
    The time t
    """

@dataclass(frozen=True, eq=False)
class _Ref(_Node):
    """
    The signal of the reference 'index' of the expression
    """
    index: int

@dataclass(frozen=True, eq=False)
class _Apply(_Node):
    """
    An element-wise function of the values of its arguments
    """
    func: Callable[..., Any]
    args: tuple[_Node, ...]

@dataclass(frozen=True, eq=False)
class _OverTime(_Node):
    """
    A function over time of the signal 'arg' with constant 'params':
    func(t, y, hold, *params) -> (t, y)
    """
    func: Callable[..., tuple[np.ndarray, np.ndarray]]
    arg: _Node
    params: tuple[float, ...]

@dataclass(frozen=True)
class Reference:
    """
    A reference to a signal in an expression: the text in braces and the
    position of the opening brace
    """
    name: str
    offset: int

@dataclass(frozen=True)
class Expression:
    """
    A parsed expression: its text and its references to signals in the order
    they appear in the text
    """
    text: str
    refs: tuple[Reference, ...]
    root: _Node = field(repr=False)

def _logical(flags, values: Sequence) -> np.ndarray:
    """
    Gets 1.0 where 'flags' are true and 0.0 elsewhere, NaN where any of
    'values' is NaN
    """
    result = np.where(flags, 1.0, 0.0)
    for value in values:
        result = np.where(np.isnan(value), np.nan, result)
    return result

def _compare(ops: Sequence[Callable]) -> Callable:
    """
    Gets the function of a chain of comparisons 'ops' of its arguments, e.g.
    a < b <= c for (less, less_equal)
    """
    def compare(*values):
        flags = np.bool_(True)
        for oper, left, right in zip(ops, values, values[1:]):
            flags = flags & oper(left, right)
        return _logical(flags, values)
    return compare

def _and(*values):
    return _logical(functools.reduce(np.logical_and,
                                     (np.not_equal(v, 0) for v in values)),
                    values)

def _or(*values):
    return _logical(functools.reduce(np.logical_or,
                                     (np.not_equal(v, 0) for v in values)),
                    values)

def _not(value):
    return _logical(np.equal(value, 0), (value,))

def _where(cond, then, other):
    return np.where(np.isnan(cond), np.nan,
                    np.where(np.not_equal(cond, 0), then, other))

def _clip(value, low, high):
    return np.minimum(np.maximum(value, low), high)

def _min(*values):
    return functools.reduce(np.minimum, values)

def _max(*values):
    return functools.reduce(np.maximum, values)

def _bit(value, index):
    """
    Gets the bit 'index' of the integer part of 'value' (two's complement for
    negative values), NaN for NaN and for values out of 64 bits
    """
    value = np.atleast_1d(np.trunc(np.asarray(value, dtype=np.float64)))
    valid = (value >= -2.0 ** 63) & (value < 2.0 ** 64)
    negative = valid & (value < 0)
    positive = valid & ~negative
    words = np.zeros(value.shape, dtype=np.uint64)
    words[positive] = value[positive].astype(np.uint64)
    words[negative] = value[negative].astype(np.int64).view(np.uint64)
    bits = (words >> np.uint64(int(index))) & np.uint64(1)
    return np.where(valid, bits.astype(np.float64), np.nan)

def _cumulative(t: np.ndarray,
                y: np.ndarray,
                hold: bool,
                square: bool) -> np.ndarray:
    """
    Gets the integrals of the curve of the signal ('t', 'y') (or of its square)
    from t[0] to each sample: held values with 'hold', otherwise trapezoids
    between the samples. The squares are integrated by trapezoids of the
    squares of the samples as in the statistics, not as the square of a line
    """
    dt = np.diff(t)
    values = y * y if square else y
    v0, v1 = values[:-1], values[1:]
    pieces = v0 * dt if hold else (v0 + v1) / 2 * dt
    return np.concatenate(([0.0], np.cumsum(pieces)))

# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def _integral_at(t: np.ndarray,
                 y: np.ndarray,
                 cumulative: np.ndarray,
                 x: np.ndarray,
                 hold: bool,
                 square: bool) -> np.ndarray:
    """
    Gets the integrals of the curve of the signal ('t', 'y') (or of its square)
    from t[0] to each point 'x' in [t[0], t[-1]] by the integrals at the
    samples 'cumulative'. With lines the square is integrated so that the
    rest of the piece from 'x' to the next sample is the trapezoid of the
    squares of the line at 'x' and of the sample: the integral over a window
    starting at 'x' is the one of the statistics
    """
    idx = np.clip(np.searchsorted(t, x, side="right") - 1, 0, t.size - 1)
    d = x - t[idx]
    y0 = y[idx]
    if hold:
        return cumulative[idx] + (y0 * y0 if square else y0) * d
    nxt = np.minimum(idx + 1, t.size - 1)
    span = t[nxt] - t[idx]
    slope = np.where(span > 0, (y[nxt] - y0) / np.where(span > 0, span, 1.0),
                     0.0)
    if square:
        start = y0 + slope * d
        y1 = y[nxt]
        return cumulative[nxt] - (t[nxt] - x) * (start * start + y1 * y1) / 2
    return cumulative[idx] + y0 * d + slope * d * d / 2

def _window_mean(t: np.ndarray,
                 y: np.ndarray,
                 hold: bool,
                 width: float,
                 square: bool) -> np.ndarray:
    """
    Gets the means of the curve of the signal ('t', 'y') (or of its square)
    over the windows [tᵢ − width, tᵢ] ∩ [t[0], tᵢ]: y[0] (or its square) at
    t[0]
    """
    cumulative = _cumulative(t, y, hold, square)
    start = np.maximum(t - width, t[0])
    span = t - start
    integral = cumulative - _integral_at(t, y, cumulative, start, hold,
                                         square)
    first = y * y if square else y
    return np.where(span > 0, integral / np.where(span > 0, span, 1.0), first)

def _der(t: np.ndarray, y: np.ndarray, _hold: bool) -> tuple:
    return t[1:], np.diff(y) / np.diff(t)

def _integ(t: np.ndarray, y: np.ndarray, hold: bool) -> tuple:
    return t, _cumulative(t, y, hold, False)

def _mavg(t: np.ndarray, y: np.ndarray, hold: bool, width: float) -> tuple:
    return t, _window_mean(t, y, hold, width, False)

def _mrms(t: np.ndarray, y: np.ndarray, hold: bool, width: float) -> tuple:
    return t, np.sqrt(np.maximum(_window_mean(t, y, hold, width, True), 0.0))

def _lpf(t: np.ndarray, y: np.ndarray, _hold: bool, cutoff: float) -> tuple:
    # 1 - exp(-x) without the loss of precision for small x
    alpha = -np.expm1(-2 * np.pi * cutoff * np.diff(t))
    acc = float(y[0])
    values = [acc]
    append = values.append
    for coef, value in zip(alpha.tolist(), y[1:].tolist()):
        acc += coef * (value - acc)
        append(acc)
    return t, np.array(values)

def _shift(t: np.ndarray, y: np.ndarray, _hold: bool, dt: float) -> tuple:
    return t + dt, y

@dataclass(frozen=True)
class Function:
    """
    A function of expressions

    :param name: Name in expressions
    :param params: Names of the parameters
    :param description: Definition shown to the user
    :param elementwise: Element-wise function of the values of the arguments
    :param over_time: Function over time of the signal of the first argument
        and the constant values of the others: f(t, y, hold, *params) ->
        (t, y). The argument must depend on a signal
    :param constants: Kinds of the arguments which must be constant numbers by
        their indexes: "positive", "finite" or "bit" (an integer 0…63)
    :param variadic: The last parameter may be repeated
    """
    name: str
    params: tuple[str, ...]
    description: str
    elementwise: Callable[..., Any] | None = None
    over_time: Callable[..., tuple] | None = None
    constants: dict[int, str] = field(default_factory=dict)
    variadic: bool = False

    @property
    def signature(self) -> str:
        """
        Gets the signature of the function, e.g. "hypot(x, y)"
        """
        params = ", ".join(self.params) + (", …" if self.variadic else "")
        return f"{self.name}({params})"

def _unary(name: str, func: Callable, description: str) -> Function:
    return Function(name, ("x",), description, elementwise=func)

# Functions of expressions by their names in the order they are listed
FUNCTIONS: dict[str, Function] = {func.name: func for func in (
    _unary("abs", np.abs, "Absolute value |x|"),
    _unary("sign", np.sign, "Sign of x: −1, 0 or 1"),
    _unary("sqrt", np.sqrt, "Square root √x"),
    _unary("exp", np.exp, "Exponent eˣ"),
    _unary("log", np.log, "Natural logarithm ln x"),
    _unary("log10", np.log10, "Decimal logarithm lg x"),
    _unary("sin", np.sin, "Sine of x in radians"),
    _unary("cos", np.cos, "Cosine of x in radians"),
    _unary("tan", np.tan, "Tangent of x in radians"),
    _unary("asin", np.arcsin, "Arcsine of x in radians"),
    _unary("acos", np.arccos, "Arccosine of x in radians"),
    _unary("atan", np.arctan, "Arctangent of x in radians"),
    Function("atan2", ("y", "x"), "Angle of the point (x, y) in radians, "
             "−π…π", elementwise=np.arctan2),
    Function("hypot", ("x", "y"), "Length of the vector (x, y): √(x² + y²)",
             elementwise=np.hypot),
    _unary("floor", np.floor, "Largest integer not greater than x"),
    _unary("ceil", np.ceil, "Smallest integer not less than x"),
    _unary("round", np.round, "Nearest integer, halves to the even one"),
    _unary("deg", np.degrees, "Radians x in degrees"),
    _unary("rad", np.radians, "Degrees x in radians"),
    Function("clip", ("x", "lo", "hi"), "x limited to [lo, hi]",
             elementwise=_clip),
    Function("min", ("a", "b"), "Smallest of the arguments",
             elementwise=_min, variadic=True),
    Function("max", ("a", "b"), "Largest of the arguments",
             elementwise=_max, variadic=True),
    Function("where", ("c", "a", "b"), "a where c is not zero, b otherwise",
             elementwise=_where),
    Function("bit", ("x", "n"), "Bit n of the integer part of x, n is "
             "a constant 0…63", elementwise=_bit, constants={1: "bit"}),
    Function("der", ("x",), "Derivative: (yᵢ − yᵢ₋₁) / (tᵢ − tᵢ₋₁) at tᵢ",
             over_time=_der),
    Function("integ", ("x",), "Integral of the curve of x from its start",
             over_time=_integ),
    Function("mavg", ("x", "T"), "Moving average of the curve of x over the "
             "last T", over_time=_mavg, constants={1: "positive"}),
    Function("mrms", ("x", "T"), "Moving RMS of the curve of x over the "
             "last T", over_time=_mrms, constants={1: "positive"}),
    Function("lpf", ("x", "fc"), "First-order low-pass filter of x with the "
             "cutoff frequency fc", over_time=_lpf,
             constants={1: "positive"}),
    Function("shift", ("x", "dt"), "x shifted in time by dt",
             over_time=_shift, constants={1: "finite"}),
)}

# Element-wise arithmetic operators
_BINARY_OPS: dict[type, Callable] = {
    ast.Add: np.add,
    ast.Sub: np.subtract,
    ast.Mult: np.multiply,
    ast.Div: np.divide,
    ast.Pow: np.power,
    ast.Mod: np.mod,
}

_COMPARE_OPS: dict[type, Callable] = {
    ast.Lt: np.less,
    ast.LtE: np.less_equal,
    ast.Gt: np.greater,
    ast.GtE: np.greater_equal,
    ast.Eq: np.equal,
    ast.NotEq: np.not_equal,
}

# Symbols of the operators which are not allowed
_OPERATOR_SYMBOLS = {
    ast.FloorDiv: "//", ast.MatMult: "@", ast.LShift: "<<", ast.RShift: ">>",
    ast.BitOr: "|", ast.BitXor: "^", ast.BitAnd: "&", ast.Invert: "~",
    ast.Is: "is", ast.IsNot: "is not", ast.In: "in", ast.NotIn: "not in",
}

# Errors of the constructions which are not allowed by their node types
_NOT_ALLOWED = {
    ast.Attribute: "attributes are not allowed",
    ast.Subscript: "indexing is not allowed",
    ast.Slice: "slices are not allowed",
    ast.Lambda: "lambda functions are not allowed",
    ast.GeneratorExp: "generators are not allowed",
    ast.ListComp: "comprehensions are not allowed",
    ast.SetComp: "comprehensions are not allowed",
    ast.DictComp: "comprehensions are not allowed",
    ast.List: "lists are not allowed",
    ast.Tuple: "tuples are not allowed",
    ast.Dict: "dictionaries are not allowed",
    ast.Set: "sets are not allowed",
    ast.IfExp: "conditional expressions are not allowed, use where()",
    ast.NamedExpr: "assignments are not allowed",
    ast.Starred: "unpacking is not allowed",
    ast.JoinedStr: "strings are not allowed",
}

def _number(value: Any) -> float:
    """
    Converts the int or float literal 'value' to float: inf if it is too big
    """
    try:
        return float(value)
    except OverflowError:
        return math.inf

def _substitute(text: str) -> tuple[str, tuple[Reference, ...]]:
    """
    Replaces the references {…} in 'text' with placeholder names of the same
    length surrounded by spaces, line breaks with spaces. Returns the text to
    parse, in which every character keeps its position, and the references
    """
    parts = []
    refs = []
    pos = 0
    while pos < len(text):
        start = text.find("{", pos)
        chunk = text[pos:] if start < 0 else text[pos:start]
        bad = [idx for idx in (chunk.find("}"), chunk.find("#")) if idx >= 0]
        if bad:
            where = min(bad)
            raise ExpressionError("unmatched '}'" if chunk[where] == "}" else
                                  "comments are not allowed", pos + where)
        parts.append(chunk.replace("\r", " ").replace("\n", " "))
        if start < 0:
            break
        end = text.find("}", start + 1)
        if end < 0:
            raise ExpressionError("unclosed '{'", start)
        name = text[start + 1:end]
        if not name:
            raise ExpressionError("empty braces: no signal name", start)
        if len(refs) == MAX_REFS:
            raise ExpressionError(f"more than {MAX_REFS} references", start)
        parts.append(" " + _REF_LETTERS[len(refs)] + "_" * (len(name) - 1) +
                     " ")
        refs.append(Reference(name, start))
        pos = end + 1
    return "".join(parts), tuple(refs)

class _Builder:
    """
    Builds the nodes of an expression from the Python syntax tree of its text
    with the references replaced by _substitute()
    """

    def __init__(self,
                 source: str,
                 start: int,
                 refs: tuple[Reference, ...]) -> None:
        """
        :param source: Text with the references replaced
        :param start: Position of the parsed text in 'source': the leading
            spaces are not parsed
        """
        self._source = source
        self._start = start
        self._encoded = source[start:].encode("utf-8")
        # Indexes of the references by the positions of their braces: the
        # placeholder name of a reference follows its brace
        self._refs = {ref.offset: idx for idx, ref in enumerate(refs)}
        self._handlers: dict[type, Callable[[Any, int], _Node]] = {
            ast.Constant: self.constant,
            ast.Name: self.name,
            ast.BinOp: self.binop,
            ast.UnaryOp: self.unaryop,
            ast.Compare: self.compare,
            ast.BoolOp: self.boolop,
            ast.Call: self.call,
        }

    def offset(self, node: ast.AST, end: bool = False) -> int:
        """
        Gets the position of the start (or of the 'end') of 'node' in the
        text: the syntax tree counts bytes of UTF-8. A node starting with a
        reference starts at its brace
        """
        col = node.end_col_offset if end else node.col_offset
        pos = self._start + len(self._encoded[:col].decode("utf-8",
                                                           errors="ignore"))
        if not end and pos - 1 in self._refs:
            return pos - 1
        return pos

    def operator_offset(self, left: ast.AST) -> int:
        """
        Gets the position of the operator after the operand 'left': the first
        character after it except spaces and closing parentheses
        """
        pos = self.offset(left, end=True)
        while pos < len(self._source) and self._source[pos] in " \t)":
            pos += 1
        return pos

    def build(self, node: ast.AST, depth: int) -> _Node:
        """
        Builds the node of the syntax tree 'node' at 'depth' of the tree
        """
        offset = self.offset(node)
        if depth > MAX_DEPTH:
            raise ExpressionError(
                f"the expression is nested deeper than {MAX_DEPTH} levels",
                offset
            )
        handler = self._handlers.get(type(node))
        if handler is None:
            raise ExpressionError(
                _NOT_ALLOWED.get(type(node),
                                 f"{type(node).__name__} is not allowed"),
                offset
            )
        return handler(node, depth)

    def apply(self, func: Callable, args: list[_Node], offset: int) -> _Node:
        """
        Gets the node of the element-wise function 'func' of 'args': a number
        if all of them are numbers
        """
        kind = max(arg.kind for arg in args)
        if kind == _CONST:
            with np.errstate(all="ignore"):
                value = func(*(arg.value for arg in args)) # type: ignore
            return _Const(offset, _CONST, float(np.asarray(value).item()))
        return _Apply(offset, kind, func, tuple(args))

    def constant(self, node: ast.Constant, _depth: int) -> _Node:
        """
        Builds a number
        """
        value = node.value
        offset = self.offset(node)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            if isinstance(value, (str, bytes)):
                raise ExpressionError("strings are not allowed", offset)
            if isinstance(value, complex):
                raise ExpressionError("complex numbers are not allowed",
                                      offset)
            raise ExpressionError(f"{value!r} is not allowed", offset)
        return _Const(offset, _CONST, _number(value))

    def name(self, node: ast.Name, _depth: int) -> _Node:
        """
        Builds a reference, a named constant or the time
        """
        offset = self.offset(node)
        if offset in self._refs:
            return _Ref(offset, _SERIES, self._refs[offset])
        if node.id in CONSTANTS:
            return _Const(offset, _CONST, CONSTANTS[node.id])
        if node.id == TIME:
            return _Time(offset, _TIME)
        if node.id in FUNCTIONS:
            raise ExpressionError(f"function {node.id} must be called: "
                                  f"{FUNCTIONS[node.id].signature}", offset)
        raise ExpressionError(f"unknown name '{node.id}', signals are "
                              f"referenced in braces: {{{node.id}}}", offset)

    def binop(self, node: ast.BinOp, depth: int) -> _Node:
        """
        Builds an arithmetic operation
        """
        offset = self.operator_offset(node.left)
        if type(node.op) not in _BINARY_OPS:
            symbol = _OPERATOR_SYMBOLS.get(type(node.op), "")
            raise ExpressionError(f"operator '{symbol}' is not allowed", offset)
        args = [self.build(node.left, depth + 1),
                self.build(node.right, depth + 1)]
        return self.apply(_BINARY_OPS[type(node.op)], args, offset)

    def unaryop(self, node: ast.UnaryOp, depth: int) -> _Node:
        """
        Builds an unary minus, plus or a logical "not"
        """
        offset = self.offset(node)
        funcs = {ast.USub: np.negative, ast.UAdd: np.positive, ast.Not: _not}
        if type(node.op) not in funcs:
            symbol = _OPERATOR_SYMBOLS.get(type(node.op), "")
            raise ExpressionError(f"operator '{symbol}' is not allowed", offset)
        return self.apply(funcs[type(node.op)],
                          [self.build(node.operand, depth + 1)], offset)

    def compare(self, node: ast.Compare, depth: int) -> _Node:
        """
        Builds a chain of comparisons
        """
        operands = [node.left] + node.comparators
        for left, oper in zip(operands, node.ops):
            if type(oper) not in _COMPARE_OPS:
                raise ExpressionError(
                    f"operator '{_OPERATOR_SYMBOLS.get(type(oper), '')}' "
                    "is not allowed", self.operator_offset(left)
                )
        args = [self.build(operand, depth + 1) for operand in operands]
        return self.apply(
            _compare([_COMPARE_OPS[type(oper)] for oper in node.ops]), args,
            self.operator_offset(node.left)
        )

    def boolop(self, node: ast.BoolOp, depth: int) -> _Node:
        """
        Builds a logical "and" or "or"
        """
        args = [self.build(value, depth + 1) for value in node.values]
        return self.apply(_and if isinstance(node.op, ast.And) else _or, args,
                          self.operator_offset(node.values[0]))

    def call(self, node: ast.Call, depth: int) -> _Node:
        """
        Builds a call of a function
        """
        offset = self.offset(node)
        if not isinstance(node.func, ast.Name) or \
           self.offset(node.func) in self._refs:
            raise ExpressionError("only functions can be called", offset)
        func = FUNCTIONS.get(node.func.id)
        if func is None:
            raise ExpressionError(f"unknown function '{node.func.id}'",
                                  offset)
        if node.keywords:
            raise ExpressionError("keyword arguments are not allowed",
                                  self.offset(node.keywords[0]))
        count = len(node.args)
        if count != len(func.params) and \
           not (func.variadic and count > len(func.params)):
            expected = f"{len(func.params)} argument" + \
                       ("" if len(func.params) == 1 else "s")
            if func.variadic:
                expected = "at least " + expected
            raise ExpressionError(f"{func.signature} takes {expected}, "
                                  f"got {count}", offset)
        args = [self.build(arg, depth + 1) for arg in node.args]
        for idx, param in enumerate(func.params):
            _check_argument(func, idx, args[idx], param,
                            self.offset(node.args[idx]))
        if func.over_time is not None:
            params = tuple(arg.value for arg in args[1:]) # type: ignore
            return _OverTime(offset, _SERIES, func.over_time, args[0], params)
        return self.apply(func.elementwise, args, offset) # type: ignore

# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def _check_argument(func: Function,
                    idx: int,
                    arg: _Node,
                    param: str,
                    offset: int) -> None:
    """
    Checks the argument 'arg' at 'offset' of the parameter 'param' with
    index 'idx' of 'func'
    """
    if func.over_time is not None and idx == 0 and arg.kind != _SERIES:
        raise ExpressionError(f"{param} of {func.name}() must depend on "
                              "a signal", offset)
    kind = func.constants.get(idx)
    if kind is None:
        return
    if not isinstance(arg, _Const):
        raise ExpressionError(f"{param} of {func.name}() must be a constant "
                              "number", offset)
    value = arg.value
    if kind == "bit":
        if not (math.isfinite(value) and value.is_integer() and
                0 <= value <= 63):
            raise ExpressionError(f"{param} of {func.name}() must be "
                                  "an integer from 0 to 63", offset)
    elif not math.isfinite(value) or (kind == "positive" and value <= 0):
        raise ExpressionError(f"{param} of {func.name}() must be "
                              f"{kind}", offset)

def parse(text: str) -> Expression:
    """
    Parses the expression 'text'. Raises ExpressionError with the position of
    the error in 'text' if it is invalid
    """
    if len(text) > MAX_LENGTH:
        raise ExpressionError(f"the expression is longer than {MAX_LENGTH} "
                              "characters", MAX_LENGTH)
    if not text.strip():
        raise ExpressionError("empty expression", 0)
    source, refs = _substitute(text)
    # Leading spaces are an indent for the parser
    start = len(source) - len(source.lstrip())
    try:
        tree = ast.parse(source[start:], mode="eval")
    except SyntaxError as err:
        offset = start + (err.offset or 1) - 1
        # An error in a placeholder name is at the brace of its reference
        for ref in refs:
            if ref.offset < offset < ref.offset + len(ref.name) + 2:
                offset = ref.offset
        raise ExpressionError(err.msg, min(max(offset, 0), len(text))) \
            from None
    except (ValueError, RecursionError, MemoryError):
        raise ExpressionError("invalid expression", 0) from None
    root = _Builder(source, start, refs).build(tree.body, 1)
    if root.kind != _SERIES:
        raise ExpressionError("the expression does not refer to any signal",
                              0)
    return Expression(text, refs, root)

Signal = tuple[np.ndarray, np.ndarray]

def _prepare(t: np.ndarray, y: np.ndarray) -> Signal:
    """
    Gets the samples of the signal ('t', 'y') as float64 arrays sorted by
    time with unique times: the last sample of the repeated ones is kept
    """
    t = np.asarray(t, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    if t.size > 1:
        if np.any(t[1:] < t[:-1]):
            order = np.argsort(t, kind="stable")
            t, y = t[order], y[order]
        last = np.append(t[1:] != t[:-1], True)
        if not last.all():
            t, y = t[last], y[last]
    return t, y

def _finite(t: np.ndarray, y: np.ndarray) -> Signal:
    """
    Drops the samples of the signal ('t', 'y') which are not finite numbers
    """
    finite = np.isfinite(t) & np.isfinite(y)
    if finite.all():
        return t, y
    return t[finite], y[finite]

def _values_at(t: np.ndarray,
               y: np.ndarray,
               x: np.ndarray,
               hold: bool) -> np.ndarray:
    """
    Gets the values of the curve of the signal ('t', 'y') at the points 'x'
    in [t[0], t[-1]]: the last sample at or before x with 'hold', otherwise
    linearly interpolated
    """
    if hold:
        return y[np.searchsorted(t, x, side="right") - 1]
    return np.interp(x, t, y)

def _align(signals: list[Signal],
           hold: bool,
           offset: int) -> tuple[np.ndarray, list[np.ndarray]]:
    """
    Gets the union of the sample times of 'signals' over the range where all
    of them are defined and their values at these times. Raises
    ExpressionError at 'offset' if there is no such range
    """
    first = signals[0][0]
    if all(t is first or (t.size == first.size and np.array_equal(t, first))
           for t, _ in signals[1:]):
        return first, [y for _, y in signals]
    if any(t.size == 0 for t, _ in signals):
        raise ExpressionError("no common time range", offset)
    start = max(float(t[0]) for t, _ in signals)
    stop = min(float(t[-1]) for t, _ in signals)
    if start > stop:
        raise ExpressionError("no common time range", offset)
    grid = np.unique(np.concatenate([
        t[np.searchsorted(t, start, side="left"):
          np.searchsorted(t, stop, side="right")]
        for t, _ in signals
    ]))
    return grid, [_values_at(t, y, grid, hold) for t, y in signals]

def _on_grid(node: _Node, grid: np.ndarray) -> Any:
    """
    Gets the values of the node 'node' without signals at the times 'grid'
    """
    if isinstance(node, _Const):
        return node.value
    if isinstance(node, _Time):
        return grid
    assert isinstance(node, _Apply)
    return node.func(*(_on_grid(arg, grid) for arg in node.args))

def _signal(node: _Node, leaves: list[Signal], hold: bool) -> Signal:
    """
    Gets the signal of the node 'node' depending on signals: the signals of
    the references are 'leaves'
    """
    if isinstance(node, _Ref):
        return leaves[node.index]
    if isinstance(node, _OverTime):
        t, y = _finite(*_signal(node.arg, leaves, hold))
        if t.size == 0:
            return t, y
        return node.func(t, y, hold, *node.params)
    assert isinstance(node, _Apply)
    signals = [_signal(arg, leaves, hold) for arg in node.args
               if arg.kind == _SERIES]
    grid, values = _align(signals, hold, node.offset)
    series = iter(values)
    args = [next(series) if arg.kind == _SERIES else _on_grid(arg, grid)
            for arg in node.args]
    y = np.asarray(node.func(*args), dtype=np.float64)
    if y.shape != grid.shape:
        y = np.broadcast_to(y, grid.shape)
    return grid, y

def evaluate(expression: Expression,
             signals: Sequence[Signal],
             hold: bool) -> Signal:
    """
    Computes 'expression' with the 'signals' of its references (in the order
    of expression.refs). The values between the samples are held with 'hold',
    otherwise they are linearly interpolated. Samples with repeated times
    keep the last one. Values which are not finite numbers are dropped.
    Raises ExpressionError if the expression cannot be computed
    """
    if len(signals) != len(expression.refs):
        raise ValueError("Each reference needs a signal")
    leaves = [_prepare(t, y) for t, y in signals]
    with np.errstate(all="ignore"):
        t, y = _finite(*_signal(expression.root, leaves, hold))
    if t.size == 0:
        raise ExpressionError("no finite values")
    return t, y
