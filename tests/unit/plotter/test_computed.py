""" Unit-tests for plotter/computed.py: computed channels and the resolution of
their references """

import re

import pytest

# modules under test
from plotter import NAME_PATTERN, ComputedChannel, NameIndex, \
                    computed_channels, computed_settings, is_valid_name, \
                    resolve
from settings_schema import COMPUTED_NAME_PATTERN

SOURCES = ["CAN0.SA0.PDU2.GE0.EEC1.EngineSpeed",
           "CAN0.SA3.PDU2.GE0.EEC1.EngineSpeed",
           "CAN0.SA0.PDU2.GE0.ET1.CoolantTemp",
           "CAN0.SA0.PDU2.GE0.CCVS1.WheelBasedVehicleSpeed",
           "Id", "Iq", "Motor.Id"]

def channel(name: str, expression: str) -> ComputedChannel:
    """
    Gets a computed channel 'name' with 'expression'
    """
    return ComputedChannel(name, expression)

def statuses(channels: list[ComputedChannel],
             sources: list[str] | None = None) -> dict[str, str | None]:
    """
    Resolves 'channels' against 'sources' (SOURCES by default): gets the
    errors of the channels by their names
    """
    resolved = resolve(channels, SOURCES if sources is None else sources)
    return {name: res.error for name, res in resolved.items()}

@pytest.mark.parametrize("name, valid", [
    ("Power", True), ("_x1", True), ("Motor.Power", True), ("a.b.c", True),
    ("x", True), ("1x", False), (".x", False), ("x y", False), ("", False),
    ("x-y", False), ("Мощность", False), ("x\n", False),
])
def test_name_pattern(name, valid):
    """
    Unit-test for the names of computed channels

    Check that a name is an identifier with dots after the first character,
    the settings schema has the same pattern
    """
    assert is_valid_name(name) == valid
    assert COMPUTED_NAME_PATTERN == NAME_PATTERN
    assert (re.fullmatch(NAME_PATTERN, name) is not None) == valid

def test_computed_channel_settings():
    """
    Unit-test for the settings of computed channels

    Check that channels are converted to the settings and back, the unit and
    the description are optional
    """
    channels = [ComputedChannel("P", "{U} * {I}", "W", "Power"),
                ComputedChannel("x", "{a}")]
    items = computed_settings(channels)
    assert items == [
        {"name": "P", "expression": "{U} * {I}", "unit": "W",
         "description": "Power"},
        {"name": "x", "expression": "{a}", "unit": "", "description": ""},
    ]
    assert computed_channels(items) == channels
    assert computed_channels([{"name": "y", "expression": "{b}"}]) == \
           [ComputedChannel("y", "{b}")]

def test_name_index():
    """
    Unit-test for NameIndex

    Check that a reference is a full name or a suffix of dot-separated
    components, the full name wins, ambiguous references show up to 5 sorted
    candidates
    """
    index = NameIndex(SOURCES + [f"N{idx}.Speed" for idx in range(7)])
    assert index.find("Id") == ("Id", None)
    assert index.find("Motor.Id") == ("Motor.Id", None)
    assert index.find("ET1.CoolantTemp") == (SOURCES[2], None)
    assert index.find("CoolantTemp") == (SOURCES[2], None)
    assert index.find("SA3.PDU2.GE0.EEC1.EngineSpeed") == (SOURCES[1], None)
    assert index.find("Temp") == (None, "{Temp} not found")
    assert index.find("PDU2") == (None, "{PDU2} not found")
    assert index.find("EEC1.EngineSpeed") == (
        None, "{EEC1.EngineSpeed} is ambiguous: "
              "CAN0.SA0.PDU2.GE0.EEC1.EngineSpeed, "
              "CAN0.SA3.PDU2.GE0.EEC1.EngineSpeed"
    )
    assert index.find("Speed") == (
        None, "{Speed} is ambiguous: N0.Speed, N1.Speed, N2.Speed, "
              "N3.Speed, N4.Speed and 2 more"
    )
    assert sorted(index.lookup("Speed")) == [f"N{idx}.Speed"
                                             for idx in range(7)]

def test_resolve_references():
    """
    Unit-test for resolve() of references to signals

    Step 0: Check that full names and unique suffixes are resolved to the
        names of the signals in the order of the references
    Step 1: Check that missing and ambiguous references are errors with the
        position of the first one, all of them are listed
    """
    resolved = resolve([
        channel("Current", "hypot({Id}, {Iq})"),
        channel("Accel", "der({CCVS1.WheelBasedVehicleSpeed}) / 3.6"),
        channel("Motor", "{Motor.Id} + {Id} + {Id}"),
    ], SOURCES)
    assert resolved["Current"].refs == ("Id", "Iq")
    assert resolved["Accel"].refs == (SOURCES[3],)
    assert resolved["Motor"].refs == ("Motor.Id", "Id", "Id")
    assert all(res.error is None and res.deps == ()
               for res in resolved.values())

    resolved = resolve([channel("Bad", "{Id} + {Nope} + {EngineSpeed} + "
                                       "{Nope}")], SOURCES)
    assert resolved["Bad"].error == (
        "{Nope} not found; {EngineSpeed} is ambiguous: "
        "CAN0.SA0.PDU2.GE0.EEC1.EngineSpeed, "
        "CAN0.SA3.PDU2.GE0.EEC1.EngineSpeed"
    )
    assert resolved["Bad"].offset == 7
    assert resolved["Bad"].refs == ()

def test_resolve_computed_references():
    """
    Unit-test for resolve() of references to other computed channels

    Check that channels may refer to computed channels defined later by full
    names and suffixes, the available ones come in the order of computation
    """
    resolved = resolve([
        channel("Motor.Energy", "integ({Power}) / 3600"),
        channel("Power", "{Current} * 48"),
        channel("Current", "hypot({Id}, {Iq})"),
        channel("Total", "{Energy} + {Motor.Energy} + {Power}"),
    ], SOURCES)
    assert list(resolved) == ["Current", "Power", "Motor.Energy", "Total"]
    assert all(res.error is None for res in resolved.values())
    assert resolved["Power"].refs == ("Current",)
    assert resolved["Power"].deps == ("Current",)
    assert resolved["Total"].refs == ("Motor.Energy", "Motor.Energy",
                                      "Power")
    assert resolved["Total"].deps == ("Motor.Energy", "Power")
    assert resolved["Current"].deps == ()

    # A computed channel makes a suffix of signals ambiguous
    assert statuses([channel("Iq", "{Id}"), channel("x", "{Id}")],
                    ["Motor.Id", "Iq"])["Iq"] is not None
    assert statuses([channel("Speed", "{CoolantTemp}"),
                     channel("x", "{Speed}")]) == {"Speed": None, "x": None}
    assert statuses([channel("A.EngineSpeed", "{Id}"),
                     channel("x", "{SA3.PDU2.GE0.EEC1.EngineSpeed}"),
                     channel("y", "{A.EngineSpeed}")]) == \
           {"A.EngineSpeed": None, "x": None, "y": None}

def test_resolve_cycles():
    """
    Unit-test for resolve() of cycles

    Check that a channel referring to itself and the channels of a cycle are
    errors with the chain of names from the channel, channels depending on a
    cycle are errors too, the others are available
    """
    result = statuses([
        channel("Self", "{Self} + 1"),
        channel("A", "{B} * 2"),
        channel("B", "{C} + {Id}"),
        channel("C", "{A} - 1"),
        channel("D", "{B} + {Ok}"),
        channel("Ok", "{Id} * 2"),
    ])
    assert result == {
        "Ok": None,
        "Self": "cycle: Self → Self",
        "A": "cycle: A → B → C → A",
        "B": "cycle: B → C → A → B",
        "C": "cycle: C → A → B → C",
        "D": "depends on unavailable channel 'B'",
    }

def test_resolve_name_errors():
    """
    Unit-test for resolve() of invalid names

    Step 0: Check that a channel named as a signal of the file is unavailable
        and references to the name are resolved to the signal
    Step 1: Check that invalid, duplicate and reserved names are errors,
        references to channels with duplicate names are errors too
    """
    resolved = resolve([channel("Id", "{Iq} * 2"),
                        channel("x", "{Id} + 1")], SOURCES)
    assert resolved["Id"].error == "the name is taken by a signal of the file"
    assert resolved["x"].error is None
    assert resolved["x"].refs == ("Id",)
    assert resolved["x"].deps == ()

    result = resolve([
        channel("1x", "{Id}"),
        channel("dup", "{Id}"),
        channel("dup", "{Iq}"),
        channel("uses_dup", "{dup}"),
        channel("timestamp", "{Id}"),
        channel("uses_bad", "{1x}"),
    ], SOURCES, reserved=["timestamp"])
    assert {name: res.error for name, res in result.items()} == {
        "1x": "invalid name",
        "dup": "duplicate name",
        "uses_dup": "depends on unavailable channel 'dup'",
        "timestamp": "the name is reserved",
        "uses_bad": "{1x} not found",
    }
    assert result["dup"].channel.expression == "{Id}"

def test_resolve_cascade():
    """
    Unit-test for resolve() of errors of channels depending on unavailable
    ones

    Check that an error of a channel does not affect independent channels,
    but makes all channels depending on it unavailable, the available ones
    come first
    """
    resolved = resolve([
        channel("Bad", "{Id} +"),
        channel("Good", "{Id} * 2"),
        channel("UsesBad", "{Bad} + {Good}"),
        channel("UsesUsesBad", "{UsesBad} * 2"),
        channel("UsesGood", "{Good} * 2"),
        channel("Missing", "{Nope}"),
        channel("UsesMissing", "{Missing}"),
    ], SOURCES)
    assert {name: res.error for name, res in resolved.items()} == {
        "Good": None,
        "UsesGood": None,
        "Bad": "syntax error at 1: invalid syntax",
        "UsesBad": "depends on unavailable channel 'Bad'",
        "UsesUsesBad": "depends on unavailable channel 'UsesBad'",
        "Missing": "{Nope} not found",
        "UsesMissing": "depends on unavailable channel 'Missing'",
    }
    assert resolved["Bad"].expression is None
    assert resolved["Bad"].offset == 0
    assert resolved["Missing"].expression is not None
    assert resolved["Missing"].offset == 0

def test_resolve_without_signals():
    """
    Unit-test for resolve() without a file

    Check that the references to signals are not found, while a syntax error
    is reported first
    """
    assert statuses([channel("a", "{Id}"), channel("b", "sin(")], []) == {
        "a": "{Id} not found",
        "b": "syntax error at 4: '(' was never closed",
    }
