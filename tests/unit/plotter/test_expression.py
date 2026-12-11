""" Unit-tests for plotter/expression.py: parsing and computation of the
expressions of computed channels """

import math

import numpy as np
import pytest

# modules under test
from plotter import FUNCTIONS, ExpressionError, evaluate, parse, range_stats
from plotter.expression import MAX_DEPTH, MAX_LENGTH, MAX_REFS

@pytest.mark.parametrize("text, refs", [
    ("{Id}", ["Id"]),
    ("hypot({Id}, {Iq})", ["Id", "Iq"]),
    ("der({CCVS1.WheelBasedVehicleSpeed}) / 3.6",
     ["CCVS1.WheelBasedVehicleSpeed"]),
    ("1.5 * ({Ud} * {Id} + {Uq} * {Iq})", ["Ud", "Id", "Uq", "Iq"]),
    ("{EngineSpeed} * {Torque} * 2 * pi / 60", ["EngineSpeed", "Torque"]),
    ("integ({P}) / 3600", ["P"]),
    ("bit({Status}, 3)", ["Status"]),
    ("mavg({x}, 0.5)", ["x"]),
    ("-{x} + +{y} ** 2 % 3 - e", ["x", "y"]),
    ("0 < {x} <= 10", ["x"]),
    ("{a} > 1 and {b} != 0 or not {c} == 2", ["a", "b", "c"]),
    ("{a} >= 1 or {a} < 0", ["a", "a"]),
    ("sin(2 * pi * t) * {x}", ["x"]),
    ("where({c}, {a}, t)", ["c", "a"]),
    ("min({a}, {b}, {c}, 1) + max({a}, 2)", ["a", "b", "c", "a"]),
    ("clip({x}, -1, 1) + atan2({y}, {x}) + abs(sign({x}))",
     ["x", "y", "x", "x"]),
    ("shift({x}, -0.1) + lpf({x}, 1 / (2 * pi)) + mrms({x}, 2 ** -1)",
     ["x", "x", "x"]),
    ("bit({x}, 63.0) + bit({x}, 0)", ["x", "x"]),
    ("{a}\n + {b}\r\n", ["a", "b"]),
    ("  {a}", ["a"]),
    ("{Engine speed, rpm} + {a.b.c}", ["Engine speed, rpm", "a.b.c"]),
    ("{x{y} * 2", ["x{y"]),
    ("{Температура} * 2", ["Температура"]),
    ("1e999 * {x}", ["x"]),
    ("10 ** 400 + 123456789" + "0" * 400 + " * {x}", ["x"]),
])
def test_parse_valid(text, refs):
    """
    Unit-test for parse() of valid expressions

    Check that the expression is parsed with the references in braces in the
    order they appear: any text except "}", line breaks are spaces
    """
    expression = parse(text)
    assert expression.text == text
    assert [ref.name for ref in expression.refs] == refs

def test_parse_reference_offsets():
    """
    Unit-test for the positions of the references of parse()

    Check that each reference keeps the position of its opening brace
    """
    text = "hypot({Id}, {Iq}) + {Температура}"
    expression = parse(text)
    assert [ref.offset for ref in expression.refs] == [
        text.index("{Id}"), text.index("{Iq}"), text.index("{Темп")
    ]

@pytest.mark.parametrize("text, message, offset", [
    ("{a}.real", "attributes are not allowed", 0),
    ("{a}[0]", "indexing is not allowed", 0),
    ("lambda: {a}", "lambda functions are not allowed", 0),
    ("sum(x for x in {a})", "unknown function 'sum'", 0),
    ("{a} + (x for x in {a})", "generators are not allowed", 6),
    ("[{a}]", "lists are not allowed", 0),
    ("({a}, 1)", "tuples are not allowed", 0),
    ("{a} if {b} else 1", "conditional expressions are not allowed", 0),
    ("'s' + {a}", "strings are not allowed", 0),
    ("{a} + \"s\"", "strings are not allowed", 6),
    ("True * {a}", "True is not allowed", 0),
    ("1j * {a}", "complex numbers are not allowed", 0),
    ("sin(x={a})", "keyword arguments are not allowed", 4),
    ("x + {a}", "unknown name 'x'", 0),
    ("{a} * pi2", "unknown name 'pi2'", 6),
    ("π * {a}", "unknown name 'π'", 0),
    ("foo({a})", "unknown function 'foo'", 0),
    ("{a} + sqrt", "function sqrt must be called", 6),
    ("{a}(1)", "only functions can be called", 0),
    ("sin({a}, 2)", "sin(x) takes 1 argument, got 2", 0),
    ("{a} + atan2({a})", "atan2(y, x) takes 2 arguments, got 1", 6),
    ("clip({a}, 1)", "clip(x, lo, hi) takes 3 arguments, got 2", 0),
    ("min({a})", "min(a, b, …) takes at least 2 arguments, got 1", 0),
    ("der({a}, 1)", "der(x) takes 1 argument, got 2", 0),
    ("mavg({a})", "mavg(x, T) takes 2 arguments, got 1", 0),
    ("mavg({a}, {b})", "T of mavg() must be a constant number", 10),
    ("mrms({a}, t)", "T of mrms() must be a constant number", 10),
    ("mavg({a}, 0)", "T of mavg() must be positive", 10),
    ("mrms({a}, -1)", "T of mrms() must be positive", 10),
    ("lpf({a}, {a} * 0)", "fc of lpf() must be a constant number", 9),
    ("lpf({a}, 1 - 1)", "fc of lpf() must be positive", 9),
    ("shift({a}, 1 / 0)", "dt of shift() must be finite", 11),
    ("bit({a}, {b})", "n of bit() must be a constant number", 9),
    ("bit({a}, 64)", "n of bit() must be an integer from 0 to 63", 9),
    ("bit({a}, -1)", "n of bit() must be an integer from 0 to 63", 9),
    ("bit({a}, 1.5)", "n of bit() must be an integer from 0 to 63", 9),
    ("der(t * 2)", "x of der() must depend on a signal", 4),
    ("integ(5) + {a}", "x of integ() must depend on a signal", 6),
    ("{a} // 2", "operator '//' is not allowed", 4),
    ("({a}) & 1", "operator '&' is not allowed", 6),
    ("~{a}", "operator '~' is not allowed", 0),
    ("{a} in {b}", "operator 'in' is not allowed", 4),
    ("{a} is not {b}", "operator 'is not' is not allowed", 4),
    ("{a", "unclosed '{'", 0),
    ("{a} + {b", "unclosed '{'", 6),
    ("{a} }", "unmatched '}'", 4),
    ("{} + {a}", "empty braces", 0),
    ("{a} # comment", "comments are not allowed", 4),
    ("{a} + (1", "'(' was never closed", 6),
    ("", "empty expression", 0),
    (" \n ", "empty expression", 0),
    ("1 + 2", "the expression does not refer to any signal", 0),
    ("sin(t)", "the expression does not refer to any signal", 0),
])
def test_parse_invalid(text, message, offset):
    """
    Unit-test for parse() of invalid expressions

    Check that ExpressionError has the message and the position of the error
    in the text
    """
    with pytest.raises(ExpressionError) as err:
        parse(text)
    assert message in err.value.message
    assert err.value.offset == offset
    assert str(err.value) == err.value.message

def test_parse_error_offsets():
    """
    Unit-test for the positions of the errors of parse()

    Step 0: Check that the position counts characters, not bytes of UTF-8,
        after references and names with non-ASCII characters
    Step 1: Check that the position is counted from the start of the text
        with leading spaces and line breaks
    Step 2: Check that describe() shows the position counted from 1
    """
    with pytest.raises(ExpressionError) as err:
        parse("{Температура} + (ü * 2) + foo")
    assert err.value.offset == 17
    with pytest.raises(ExpressionError) as err:
        parse("{Температура} + {x}.y")
    assert err.value.offset == 16

    with pytest.raises(ExpressionError) as err:
        parse("  {a} +\n  x")
    assert err.value.offset == 10
    with pytest.raises(ExpressionError) as err:
        parse("\n {a} // 2")
    assert err.value.offset == 6

    assert err.value.describe() == "error at 7: operator '//' is not allowed"
    assert err.value.describe("syntax error").startswith("syntax error at 7")
    assert ExpressionError("no finite values").describe() == \
           "error: no finite values"

def test_parse_limits():
    """
    Unit-test for the limits of parse()

    Step 0: Check that an expression of MAX_LENGTH characters is parsed, a
        longer one is not
    Step 1: Check that a tree of MAX_DEPTH levels is parsed, a deeper one is
        not
    Step 2: Check that MAX_REFS references are allowed, more are not
    """
    text = "{a}" + " " * (MAX_LENGTH - 3)
    assert len(parse(text).refs) == 1
    with pytest.raises(ExpressionError) as err:
        parse(text + " ")
    assert "longer than 2000" in err.value.message
    assert err.value.offset == MAX_LENGTH

    parse("-" * (MAX_DEPTH - 1) + "{a}")
    with pytest.raises(ExpressionError) as err:
        parse("-" * MAX_DEPTH + "{a}")
    assert "deeper than 50" in err.value.message
    assert err.value.offset == MAX_DEPTH
    parse("+".join(["{a}"] + ["1"] * (MAX_DEPTH - 1)))
    with pytest.raises(ExpressionError, match="deeper"):
        parse("+".join(["{a}"] + ["1"] * MAX_DEPTH))
    with pytest.raises(ExpressionError):
        parse("-" * (MAX_LENGTH - 3) + "{a}")
    with pytest.raises(ExpressionError, match="nested parentheses"):
        parse("(" * 300 + "{a}" + ")" * 300)

    assert len(parse("+".join(["{a}"] * MAX_REFS)).refs) == MAX_REFS
    with pytest.raises(ExpressionError) as err:
        parse("max(" + ", ".join(["{a}"] * (MAX_REFS + 1)) + ")")
    assert err.value.message == "more than 50 references"
    assert err.value.offset == 4 + MAX_REFS * 5

def test_functions():
    """
    Unit-test for the registry of FUNCTIONS

    Check that all functions of the expressions are registered with
    signatures and descriptions
    """
    assert list(FUNCTIONS) == [
        "abs", "sign", "sqrt", "exp", "log", "log10", "sin", "cos", "tan",
        "asin", "acos", "atan", "atan2", "hypot", "floor", "ceil", "round",
        "deg", "rad", "clip", "min", "max", "where", "bit", "der", "integ",
        "mavg", "mrms", "lpf", "shift",
    ]
    assert FUNCTIONS["hypot"].signature == "hypot(x, y)"
    assert FUNCTIONS["min"].signature == "min(a, b, …)"
    assert FUNCTIONS["mavg"].signature == "mavg(x, T)"
    assert all(func.description for func in FUNCTIONS.values())

def signal(t, y) -> tuple[np.ndarray, np.ndarray]:
    """
    Gets a signal with sample times 't' and values 'y' as float arrays
    """
    return np.asarray(t, dtype=np.float64), np.asarray(y, dtype=np.float64)

def compute(text: str, *signals, hold: bool = False):
    """
    Computes the expression 'text' with 'signals' of its distinct references
    in the order of their first appearance
    """
    expression = parse(text)
    names = list(dict.fromkeys(ref.name for ref in expression.refs))
    assert len(names) == len(signals)
    by_name = dict(zip(names, signals))
    return evaluate(expression, [by_name[ref.name] for ref in expression.refs],
                    hold)

def assert_signal(result, t, y) -> None:
    """
    Checks that the computed signal 'result' has times 't' and values 'y'
    """
    assert np.allclose(result[0], t)
    assert np.allclose(result[1], y)

A = signal([0, 1, 2, 3, 4], [0, 10, 20, 30, 40])
B = signal([0.5, 2.5, 5], [1, 2, 3])

@pytest.mark.parametrize("hold, expected", [
    (True, [1, 11, 21, 22, 32, 42]),
    (False, [6, 11.25, 21.75, 27, 32.2, 42.6]),
])
def test_evaluate_alignment(hold, expected):
    """
    Unit-test for the alignment of two signals with different sampling

    Check that the sum is computed at the union of the sample times over the
    range of both signals [0.5, 4], the values between the samples are held
    with 'hold', otherwise they are linearly interpolated
    """
    assert_signal(compute("{a} + {b}", A, B, hold=hold),
                  [0.5, 1, 2, 2.5, 3, 4], expected)
    assert_signal(compute("{b} + {a}", B, A, hold=hold),
                  [0.5, 1, 2, 2.5, 3, 4], expected)

def test_evaluate_alignment_same_times():
    """
    Unit-test for the alignment of signals sampled at the same times

    Check that a signal combined with itself and with another signal with the
    same times keeps the times
    """
    assert_signal(compute("{a} * {a}", A), A[0], A[1] ** 2)
    other = signal(A[0], [1, 2, 3, 4, 5])
    assert_signal(compute("{a} - {b}", A, other, hold=True), A[0],
                  A[1] - other[1])

def test_evaluate_no_common_range():
    """
    Unit-test for signals without a common time range

    Check that ExpressionError "no common time range" is raised at the
    operation, while signals touching at one point have one sample
    """
    with pytest.raises(ExpressionError) as err:
        compute("{a} + shift({a}, 10)", A)
    assert err.value.message == "no common time range"
    assert err.value.offset == 4
    with pytest.raises(ExpressionError, match="no common time range"):
        compute("max({a}, {b})", A, signal([5, 6], [1, 2]))
    with pytest.raises(ExpressionError, match="no common time range"):
        compute("{a} + {b}", A, signal([], []))
    assert_signal(compute("{a} + {b}", A, signal([4, 5], [1, 2])), [4], [41])

def test_evaluate_comparisons():
    """
    Unit-test for comparisons and logical operators

    Check that the results are 1.0 or 0.0, chains of comparisons are
    supported and a nonzero value is true
    """
    flags = signal(A[0], [0, 1, 0, 2, -1])
    t = A[0]
    assert_signal(compute("0 < {a} < 25", A), t, [0, 1, 1, 0, 0])
    assert_signal(compute("0 <= {a} <= 10 < 11", A), t, [1, 1, 0, 0, 0])
    assert_signal(compute("{a} >= 20", A), t, [0, 0, 1, 1, 1])
    assert_signal(compute("{a} > 20", A), t, [0, 0, 0, 1, 1])
    assert_signal(compute("{a} == 10", A), t, [0, 1, 0, 0, 0])
    assert_signal(compute("{a} != 10", A), t, [1, 0, 1, 1, 1])
    assert_signal(compute("{a} > 15 and {f}", A, flags), t, [0, 0, 0, 1, 1])
    assert_signal(compute("{a} < 15 or {f}", A, flags), t, [1, 1, 0, 1, 1])
    assert_signal(compute("not {f}", flags), t, [1, 0, 1, 0, 0])
    assert_signal(compute("{f} and 2", flags), t, [0, 1, 0, 1, 1])
    assert_signal(compute("{f} or 0", flags), t, [0, 1, 0, 1, 1])

def test_evaluate_functions():
    """
    Unit-test for element-wise functions

    Check where(), bit() of the integer part (two's complement for negative
    values), n-ary min() and max(), atan2(), hypot(), clip() and others
    """
    t = A[0]
    flags = signal(t, [0, 1, 0, 2, -1])
    assert_signal(compute("where({f}, {a}, -{a})", flags, A), t,
                  [0, 10, -20, 30, 40])
    assert_signal(compute("where({f} > 0, 1, 2)", flags), t, [2, 1, 2, 1, 2])

    words = signal(t, [5.7, 6, -1, 2.0 ** 40 + 8, -2.0 ** 63])
    assert_signal(compute("bit({w}, 0)", words), t, [1, 0, 1, 0, 0])
    assert_signal(compute("bit({w}, 2)", words), t, [1, 1, 1, 0, 0])
    assert_signal(compute("bit({w}, 3)", words), t, [0, 0, 1, 1, 0])
    assert_signal(compute("bit({w}, 40)", words), t, [0, 0, 1, 1, 0])
    assert_signal(compute("bit({w}, 63)", words), t, [0, 0, 1, 0, 1])
    big = signal([0, 1, 2], [2.0 ** 64, np.inf, 2.0 ** 63])
    assert_signal(compute("bit({w}, 63)", big), [2], [1])

    other = signal(t, [5, 5, 5, 5, 5])
    assert_signal(compute("min({a}, {o}, 15)", A, other), t, [0, 5, 5, 5, 5])
    assert_signal(compute("max({a}, {o}, 15)", A, other), t,
                  [15, 15, 20, 30, 40])
    assert_signal(compute("max({a}, 25)", A), t, [25, 25, 25, 30, 40])
    assert_signal(compute("clip({a}, 5, 25)", A), t, [5, 10, 20, 25, 25])

    xy = signal([0, 1], [3, -1])
    assert_signal(compute("hypot({x}, 4)", xy), [0, 1], [5, math.sqrt(17)])
    assert_signal(compute("atan2(1, {x})", xy), [0, 1],
                  [math.atan2(1, 3), 3 * math.pi / 4])
    assert_signal(compute("deg(atan2({x}, {x}))", xy), [0, 1], [45, -135])
    assert_signal(compute("round({x} / 2) + floor({x} / 2) * 10 + "
                          "ceil({x} / 2) * 100", xy),
                  [0, 1], [2 + 10 + 200, -0.0 - 10 - 0])
    assert_signal(compute("abs({x}) + sign({x}) * 10", xy), [0, 1], [13, -9])
    assert_signal(compute("log10({x} * 1e3) + log(exp({x}))", xy), [0],
                  [math.log10(3000) + 3])
    assert_signal(compute("sin(rad(90)) * cos(0) * {x} + tan(0) + "
                          "asin(1) - acos(0) + atan(0)", xy), [0, 1], [3, -1])

def test_evaluate_time():
    """
    Unit-test for the time t in expressions

    Check that t and the functions of t without signals are computed at the
    times of the signals they are combined with
    """
    assert_signal(compute("{a} * t", A), A[0], [0, 10, 40, 90, 160])
    assert_signal(compute("{a} + sin(pi * t / 2) * 100", A), A[0],
                  [0, 110, 20, -70, 40])
    assert_signal(compute("{a} + {b} + t", A, B, hold=True),
                  [0.5, 1, 2, 2.5, 3, 4], [1.5, 12, 23, 24.5, 35, 46])
    assert_signal(compute("where(t > 2, {a}, 0)", A), A[0], [0, 0, 0, 30, 40])

def test_evaluate_der_integ():
    """
    Unit-test for der() and integ()

    Step 0: Check that the derivative of a ramp with irregular samples is
        constant at the samples from the second one
    Step 1: Check that the integral of a constant grows linearly with held
        values and with lines
    Step 2: Check that the integral of a ramp counts held values or
        trapezoids
    """
    ramp = signal([0, 0.5, 2, 2.25, 4], [1, 2, 5, 5.5, 9])
    assert_signal(compute("der({x})", ramp), [0.5, 2, 2.25, 4], [2, 2, 2, 2])
    assert_signal(compute("der({x}) / 3.6", ramp), [0.5, 2, 2.25, 4],
                  [2 / 3.6] * 4)

    const = signal([0, 1, 3, 4], [2, 2, 2, 2])
    for hold in (True, False):
        assert_signal(compute("integ({x})", const, hold=hold), const[0],
                      [0, 2, 6, 8])

    linear = signal([0, 1, 2], [0, 1, 2])
    assert_signal(compute("integ({x})", linear, hold=True), linear[0],
                  [0, 0, 1])
    assert_signal(compute("integ({x})", linear, hold=False), linear[0],
                  [0, 0.5, 2])
    assert_signal(compute("integ({x}) / 3600", const), const[0],
                  np.array([0, 2, 6, 8]) / 3600)

@pytest.mark.parametrize("hold, start", [(True, 5.0), (False, 4.875)])
def test_evaluate_mavg_step(hold, start):
    """
    Unit-test for mavg() of a step

    Check that the moving average over T = 1 of a step from 0 to 1 at t = 5
    goes linearly from 0 to 1 within T: from the step with held values and
    from the middle of the line from the last zero sample with lines. The
    value at the first sample is the first sample
    """
    t = np.arange(0, 10, 0.25)
    step = signal(t, t >= 5)
    result = compute("mavg({x}, 1)", step, hold=hold)
    assert_signal(result, t, np.clip(t - start, 0, 1))

    ramp = signal([0, 1, 2, 3], [0, 2, 4, 6])
    assert_signal(compute("mavg({x}, 1.5)", ramp, hold=False), ramp[0],
                  [0, 1, 2.5, 4.5])
    assert_signal(compute("mavg({x}, 1.5)", ramp, hold=True), ramp[0],
                  [0, 0, 4 / 3, 10 / 3])

def test_evaluate_mrms():
    """
    Unit-test for mrms()

    Step 0: Check that the moving RMS of a sine of amplitude A over its
        period is A/√2 within 1 %
    Step 1: Check the RMS of two samples of lines by the trapezoid of their
        squares (not the square of the line) and the exact RMS of held values
    """
    t = np.arange(0, 5, 0.01)
    sine = signal(t, 3 * np.sin(2 * np.pi * t))
    for hold in (True, False):
        _, values = compute("mrms({x}, 1)", sine, hold=hold)
        assert np.allclose(values[t >= 1], 3 / math.sqrt(2), rtol=0.01)

    line = signal([0, 1], [0, 3])
    assert_signal(compute("mrms({x}, 1)", line), [0, 1], [0, math.sqrt(4.5)])
    held = signal([0, 1, 2], [-2, 1, 5])
    assert_signal(compute("mrms({x}, 2)", held, hold=True), [0, 1, 2],
                  [2, 2, math.sqrt(2.5)])

@pytest.mark.parametrize("hold", [True, False])
def test_evaluate_mrms_as_statistics(hold):
    """
    Unit-test for mrms() of a signal sampled irregularly

    Check that the moving RMS at each sample after the first one is RMS of
    the statistics over the same window [tᵢ − T, tᵢ] clipped to the signal,
    also when the window starts between the samples
    """
    rng = np.random.default_rng(5)
    t = np.cumsum(rng.uniform(0.01, 0.2, 300))
    noise = signal(t, rng.normal(1, 2, t.size))
    width = 0.7
    out_t, out_y = compute(f"mrms({{x}}, {width})", noise, hold=hold)
    expected = [range_stats(*noise, x - width, x, ["rms"], hold)["rms"]
                for x in out_t[1:]]
    assert np.allclose(out_y[1:], expected, rtol=1e-9)

def test_evaluate_lpf():
    """
    Unit-test for lpf()

    Check that the low-pass filter of a step reaches 1 − 1/e after the time
    constant 1/(2π·fc) within the error of the discretization, starts from
    the first sample and is a recursive filter with αᵢ = 1 − exp(−2π·fc·Δtᵢ)
    """
    t = np.arange(0, 2, 0.001)
    step = signal(t, t >= 1)
    cutoff = 2.0
    out_t, out_y = compute(f"lpf({{x}}, {cutoff})", step)
    tau = 1 / (2 * math.pi * cutoff)
    assert np.allclose(out_t, t)
    assert np.all(out_y[t < 0.999] == 0)
    assert np.interp(1 + tau, out_t, out_y) == \
           pytest.approx(1 - 1 / math.e, abs=0.01)

    irregular = signal([0, 1, 3], [2, 4, 0])
    alpha = [1 - math.exp(-2 * math.pi * 0.1 * dt) for dt in (1, 2)]
    z1 = 2 + alpha[0] * (4 - 2)
    assert_signal(compute("lpf({x}, 0.1)", irregular), [0, 1, 3],
                  [2, z1, z1 + alpha[1] * (0 - z1)])

def test_evaluate_shift():
    """
    Unit-test for shift()

    Check that the signal is moved in time by dt of any sign
    """
    assert_signal(compute("shift({a}, 0.5)", A), A[0] + 0.5, A[1])
    assert_signal(compute("shift({a}, -1) + {a}", A, hold=True),
                  [0, 1, 2, 3], [10, 30, 50, 70])

def test_evaluate_not_finite():
    """
    Unit-test for the values which are not finite numbers

    Step 0: Check that the square roots of negative values and the divisions
        by zero are dropped
    Step 1: Check that ExpressionError "no finite values" is raised if
        nothing is left
    Step 2: Check that NaN of an operand makes the comparisons undefined, the
        functions over time skip such samples
    """
    x = signal([0, 1, 2, 3], [-1, 0, 4, 9])
    assert_signal(compute("sqrt({x})", x), [1, 2, 3], [0, 2, 3])
    assert_signal(compute("1 / {x}", x), [0, 2, 3], [-1, 0.25, 1 / 9])
    assert_signal(compute("log({x})", x), [2, 3], [math.log(4), math.log(9)])

    with pytest.raises(ExpressionError) as err:
        compute("sqrt({x} - 10)", x)
    assert err.value.message == "no finite values"
    assert err.value.offset is None
    with pytest.raises(ExpressionError, match="no finite values"):
        compute("{x} * 0 + 1e308 * 10", x)

    assert_signal(compute("sqrt({x}) > 1", x), [1, 2, 3], [0, 1, 1])
    assert_signal(compute("integ(sqrt({x}))", x), [1, 2, 3], [0, 1, 3.5])
    with pytest.raises(ExpressionError, match="no finite values"):
        compute("der({x})", signal([0], [1]))

def test_evaluate_repeated_times():
    """
    Unit-test for samples with repeated times

    Check that the last sample of the repeated ones is kept and unsorted
    samples are sorted
    """
    dup = signal([0, 1, 1, 2], [1, 2, 3, 4])
    assert_signal(compute("{x}", dup), [0, 1, 2], [1, 3, 4])
    assert_signal(compute("der({x})", dup), [1, 2], [2, 1])
    assert_signal(compute("{x} + {y}", dup, signal([2, 0], [10, 20])),
                  [0, 1, 2], [21, 18, 14])

def test_evaluate_signals_count():
    """
    Unit-test for evaluate() with a wrong number of signals

    Check that each reference needs a signal
    """
    with pytest.raises(ValueError):
        evaluate(parse("{a} + {b}"), [A], False)
