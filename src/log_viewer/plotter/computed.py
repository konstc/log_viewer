""" Computed channels: named formulas over the signals of a log

A computed channel is defined by an expression over the signals of the opened
file (see the expression module), e.g. "hypot({Id}, {Iq})" or
"der({CCVS1.WheelBasedVehicleSpeed}) / 3.6". Its references are resolved
against the signals of the file and the other computed channels
"""

from collections import Counter
from dataclasses import dataclass
import re
from typing import Iterable

from .expression import Expression, ExpressionError, parse

# Names of computed channels: a Python identifier, dots are allowed after the
# first character (e.g. "Motor.Power")
NAME_PATTERN = r"[A-Za-z_][A-Za-z0-9_.]*"

# Maximum number of candidates of an ambiguous reference in its error message
MAX_CANDIDATES = 5

_NAME_RE = re.compile(NAME_PATTERN)

def is_valid_name(name: str) -> bool:
    """
    Checks that 'name' matches NAME_PATTERN
    """
    return _NAME_RE.fullmatch(name) is not None

@dataclass(frozen=True)
class ComputedChannel:
    """
    A named channel computed by a formula over the signals of a log

    :param name: Name matching NAME_PATTERN, unique among the computed channels
    :param expression: Formula over the signals, e.g. "hypot({Id}, {Iq})"
    :param unit: Unit of the values, empty if there is none
    :param description: Text shown in the tooltip of the channel
    """
    name: str
    expression: str
    unit: str = ""
    description: str = ""

    @classmethod
    def from_dict(cls, item: dict) -> "ComputedChannel":
        """
        Gets the channel from its settings: an object with "name",
        "expression" and optional "unit" and "description"
        """
        return cls(item["name"], item["expression"], item.get("unit", ""),
                   item.get("description", ""))

    def to_dict(self) -> dict:
        """
        Gets the settings of the channel
        """
        return {"name": self.name, "expression": self.expression,
                "unit": self.unit, "description": self.description}

def computed_channels(items: Iterable[dict]) -> list[ComputedChannel]:
    """
    Gets the computed channels from their settings 'items'
    """
    return [ComputedChannel.from_dict(item) for item in items]

def computed_settings(channels: Iterable[ComputedChannel]) -> list[dict]:
    """
    Gets the settings of the computed 'channels'
    """
    return [channel.to_dict() for channel in channels]

class NameIndex:
    """
    Lookup of references among names of signals: a reference is a full name
    or a suffix of dot-separated components of names
    """

    def __init__(self, names: Iterable[str]) -> None:
        self._names = set()
        self._suffixes: dict[str, list[str]] = {}
        for name in dict.fromkeys(names):
            self._names.add(name)
            parts = name.split(".")
            for count in range(1, len(parts)):
                self._suffixes.setdefault(".".join(parts[-count:]),
                                          []).append(name)

    def lookup(self, ref: str) -> list[str]:
        """
        Gets the names matching the reference 'ref': the name equal to it or
        else all names ending with it after a dot
        """
        if ref in self._names:
            return [ref]
        return list(self._suffixes.get(ref, ()))

    def find(self, ref: str) -> tuple[str | None, str | None]:
        """
        Gets the name of the reference 'ref' and None if exactly one name
        matches it, otherwise None and the error: not found or ambiguous with
        up to MAX_CANDIDATES candidates
        """
        found = self.lookup(ref)
        if len(found) == 1:
            return found[0], None
        if not found:
            return None, f"{{{ref}}} not found"
        shown = ", ".join(sorted(found)[:MAX_CANDIDATES])
        more = len(found) - MAX_CANDIDATES
        return None, f"{{{ref}}} is ambiguous: {shown}" + \
                     (f" and {more} more" if more > 0 else "")

@dataclass(frozen=True)
class Resolution:
    """
    A computed channel resolved against the signals of a file

    :param channel: Definition of the channel
    :param expression: Parsed expression, None if it is invalid
    :param refs: Names of the signals and computed channels of the references
        of the expression in their order, empty if the channel has an error
    :param deps: Computed channels the channel refers to
    :param error: Why the channel is unavailable, None if it is available
    :param offset: Position of the error in the expression, None if the error
        does not apply to a part of the text
    """
    channel: ComputedChannel
    expression: Expression | None
    refs: tuple[str, ...] = ()
    deps: tuple[str, ...] = ()
    error: str | None = None
    offset: int | None = None

def _check_name(name: str,
                counts: Counter,
                sources: set[str],
                reserved: set[str]) -> str | None:
    """
    Checks the name of a computed channel: gets the error or None
    """
    if not is_valid_name(name):
        return "invalid name"
    if counts[name] > 1:
        return "duplicate name"
    if name in sources:
        return "the name is taken by a signal of the file"
    if name in reserved:
        return "the name is reserved"
    return None

def _resolve_refs(
        expression: Expression,
        index: NameIndex
) -> tuple[tuple[str, ...], str | None, int | None]:
    """
    Resolves the references of 'expression' by 'index': gets the names of
    the references, the errors of the unresolved ones joined by "; " and the
    position of the first one
    """
    names, errors, offset = [], {}, None
    for ref in expression.refs:
        name, error = index.find(ref.name)
        if name is not None:
            names.append(name)
        elif ref.name not in errors:
            errors[ref.name] = error
            offset = ref.offset if offset is None else offset
    return tuple(names), "; ".join(errors.values()) or None, offset

def _resolve_channels(
        parsed: dict[str, Expression],
        errors: dict[str, tuple[str, int | None]],
        index: NameIndex
) -> dict[str, tuple[str, ...]]:
    """
    Resolves the references of the 'parsed' expressions of the channels
    without 'errors' by 'index'. Gets the names of the references by the
    names of the channels, the errors of the unresolved ones are added to
    'errors'
    """
    refs = {}
    for name, expression in parsed.items():
        if name not in errors:
            names, error, offset = _resolve_refs(expression, index)
            if error is None:
                refs[name] = names
            else:
                errors[name] = (error, offset)
    return refs

def _sort(deps: dict[str, tuple[str, ...]],
          errors: dict[str, tuple[str, int | None]]) -> list[str]:
    """
    Sorts the channels 'deps' (by the computed channels they refer to) in
    the order of computation: each one after its dependencies. Channels
    depending on the channels with 'errors', in a cycle or depending on a
    cycle get errors in 'errors'
    """
    order: dict[str, None] = {}
    pending = dict(deps)
    while pending:
        progress = False
        for name, needed in list(pending.items()):
            failed = next((dep for dep in needed if dep in errors), None)
            if failed is not None:
                errors[name] = (f"depends on unavailable channel '{failed}'",
                                None)
            elif all(dep in order for dep in needed):
                order[name] = None
            else:
                continue
            del pending[name]
            progress = True
        if progress or not pending:
            continue
        # Each remaining channel depends on another one: follow the
        # dependencies until a channel repeats
        path: list[str] = []
        name = next(iter(pending))
        while name not in path:
            path.append(name)
            name = next(dep for dep in pending[name] if dep in pending)
        cycle = path[path.index(name):]
        for idx, member in enumerate(cycle):
            chain = cycle[idx:] + cycle[:idx + 1]
            errors[member] = ("cycle: " + " → ".join(chain), None)
            del pending[member]
    return list(order)

def _parse_channels(
        channels: list[ComputedChannel],
        sources: set[str],
        reserved: set[str]
) -> tuple[dict[str, ComputedChannel], dict[str, Expression],
           dict[str, tuple[str, int | None]]]:
    """
    Checks the names of 'channels' and parses their expressions. Gets the
    first channel of each name, the parsed expressions and the errors with
    their positions in the expressions by the names
    """
    counts = Counter(channel.name for channel in channels)
    defined: dict[str, ComputedChannel] = {}
    parsed: dict[str, Expression] = {}
    errors: dict[str, tuple[str, int | None]] = {}
    for channel in channels:
        name = channel.name
        if name in defined:
            continue
        defined[name] = channel
        error = _check_name(name, counts, sources, reserved)
        if error is not None:
            errors[name] = (error, None)
        try:
            parsed[name] = parse(channel.expression)
        except ExpressionError as err:
            errors.setdefault(name, (err.describe("syntax error"),
                                     err.offset))
    return defined, parsed, errors

def resolve(channels: Iterable[ComputedChannel],
            source_names: Iterable[str],
            reserved: Iterable[str] = ()) -> dict[str, Resolution]:
    """
    Resolves the computed 'channels' against the signals 'source_names' of a
    file. A reference is the full name of a signal or a computed channel or
    else a unique suffix of dot-separated components of these names. Channels
    may refer to other computed channels without cycles. A channel is
    unavailable if its name is invalid, not unique, equal to a signal or one
    of 'reserved' names, if its expression is invalid or has unresolved
    references, if it is in a cycle or depends on an unavailable channel.
    Gets the resolutions by the names of the channels: the available channels
    in the order of computation (each one after the channels it refers to),
    then the unavailable ones
    """
    sources = list(dict.fromkeys(source_names))
    source_set = set(sources)
    defined, parsed, errors = _parse_channels(list(channels), source_set,
                                              set(reserved))
    refs = _resolve_channels(parsed, errors, NameIndex(
        sources + [name for name in defined if is_valid_name(name)]
    ))
    deps ={name: tuple(dict.fromkeys(ref for ref in names
                                      if ref not in source_set))
            for name, names in refs.items()}

    result = {name: Resolution(defined[name], parsed[name], refs[name],
                               deps[name])
              for name in _sort(deps, errors)}
    for name, channel in defined.items():
        if name in errors:
            result[name] = Resolution(channel, parsed.get(name),
                                      error=errors[name][0],
                                      offset=errors[name][1])
    return result
