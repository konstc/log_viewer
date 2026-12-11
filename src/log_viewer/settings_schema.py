""" Application settings JSON schema """

# Names of computed channels: plotter.computed.NAME_PATTERN. The plotter is not
# imported here, it delays the application start
COMPUTED_NAME_PATTERN = r"[A-Za-z_][A-Za-z0-9_.]*"

# Computed channels of a mode: the names of the signals differ between modes
COMPUTED_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "name": {"type": "string",
                     "pattern": "^" + COMPUTED_NAME_PATTERN + "$"},
            "expression": {"type": "string", "minLength": 1},
            "unit": {"type": "string"},
            "description": {"type": "string"}
        },
        "required": ["name", "expression"]
    }
}

APP_SETTINGS_SCHEMA = {
    "type": "object",
    "properties": {
        "mode": {"enum": ["simple_csv", "j1939_dump"]},
        "plot": {
            "type": "object",
            "properties": {
                "style": {"type": "string"},
                "linestyle": {"enum": ["solid", "dashed", "dashdot", "dotted"]},
                "linewidth": {"enum": [0.5, 1.0, 1.5, 2.0]},
                "marker": {"type": "boolean"},
                "drawstyle": {"enum": ["auto", "steps", "lines"]},
                "cursor": {
                    "type": "object",
                    "properties": {
                        "style": {"enum": ["solid", "dashed", "dashdot", 
                                           "dotted"]},
                        "width": {"enum": [0.25, 0.5, 0.75, 1.0]},
                        "color": {"enum": ["red", "green", "blue", "cyan", 
                                           "magenta", "yellow", "black"]}
                    },
                    "required": ["style", "width", "color"]
                },
                "panel": {
                    "type": "object",
                    "properties": {
                        "visible": {"type": "boolean"},
                        # Ids of the metrics of the statistics, unknown ones
                        # are ignored
                        "metrics": {"type": "array",
                                    "items": {"type": "string"}}
                    },
                    "required": ["visible", "metrics"]
                },
                "spectrum": {
                    "type": "object",
                    "properties": {
                        "window": {"enum": ["rect", "hann", "hamming",
                                            "blackman", "flattop"]},
                        "scale": {"enum": ["linear", "db"]},
                        # The mean is removed before the FFT
                        "detrend": {"type": "boolean"}
                    },
                    "required": ["window", "scale", "detrend"]
                }
            },
            "required": ["style", "linestyle", "linewidth", "marker",
                         "drawstyle", "cursor", "panel", "spectrum"]
        },
        "simple_csv": {
            "type": "object",
            "properties": {
                "delimiter": {"type": "string"},
                "timestamp": {"type": "string"},
                # Unit of the timestamp column, "none" if it is unknown
                "timestamp_unit": {"enum": ["none", "s", "ms", "us", "ns"]},
                "scales": {
                    "type": "object",
                    "patternProperties": {
                        ".": {"type": "number"}
                    }
                },
                "computed": COMPUTED_SCHEMA
            },
            "required": ["delimiter", "timestamp", "timestamp_unit", "scales",
                         "computed"]
        },
        "j1939_dump": {
            "type": "object",
            "properties": {
                "asc_base": {"enum": ["hex", "dec"]},
                "asc_rel_timestamp": {"type": "boolean"},
                "db": {"type": "array", "items": {"type": "string"}
                },
                "computed": COMPUTED_SCHEMA
            },
            "required": ["asc_base", "asc_rel_timestamp", "db", "computed"]
        }
    },
    "required": ["mode", "plot"]
}
