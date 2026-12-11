""" Unit-tests for utils.py entities """

import json
import os
import sys

from jsonschema import ValidationError, validate
import pytest

from settings_schema import APP_SETTINGS_SCHEMA

# modules under test
from exceptions import LogViewerInvalidConfig
from utils import get_cache_path, get_default_settings_path, get_log_path, \
                  get_user_settings_path, load_settings, save_settings, \
                  setup_matplotlib_cache

DEFAULT_SETTINGS = {
    "mode": "simple_csv",
    "plot": {"style": "default", "linewidth": 1.0,
             "cursor": {"style": "dashed", "width": 0.75}},
    "simple_csv": {"delimiter": ";", "scales": {"default_scale": 2.0}},
    "j1939_dump": {"asc_base": "hex", "db": ["default.dbc"]}
}

@pytest.fixture
def default_settings(tmp_path, monkeypatch):
    """
    Setup a default settings file
    """
    path = tmp_path / "default_app.json"
    path.write_text(json.dumps(DEFAULT_SETTINGS), encoding="utf-8")
    monkeypatch.setattr("utils.get_default_settings_path", lambda: path)

def test_get_user_settings_path(tmp_path, monkeypatch):
    """
    Unit-test for get_user_settings_path function

    Step 0: Check that %APPDATA% is used on Windows
    Step 1: Check that $XDG_CONFIG_HOME is used on other platforms
    """
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert get_user_settings_path() == \
                                   tmp_path / "roaming" / "log_viewer" / "app.json"

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert get_user_settings_path() == \
                                    tmp_path / "config" / "log_viewer" / "app.json"

# pylint: disable-next=unused-argument,redefined-outer-name
def test_load_save_settings(default_settings):
    """
    Unit-tests for load_settings and save_settings functions

    Step 0: Check that the default settings are loaded if the user has no
        settings file
    Step 1: Save changed settings and check that they are written into the
        user settings file and loaded back
    Step 2: Check that settings missing in the user settings file get their
        default values, while lists and objects with arbitrary keys are taken
        from the user settings as a whole
    Step 3: Check that an invalid user settings file leads to a
        LogViewerInvalidConfig exception with its path in the message
    """
    assert load_settings() == DEFAULT_SETTINGS

    settings = load_settings()
    settings["plot"]["cursor"]["width"] = 0.5
    settings["simple_csv"]["scales"] = {"user_scale": 3.0}
    settings["j1939_dump"]["db"] = []
    save_settings(settings)
    assert get_user_settings_path().is_file()
    assert load_settings() == settings

    get_user_settings_path().write_text(json.dumps({
        "plot": {"cursor": {"width": 0.5}},
        "simple_csv": {"scales": {"user_scale": 3.0}}
    }), encoding="utf-8")
    loaded = load_settings()
    assert loaded["mode"] == "simple_csv"
    assert loaded["plot"] == {"style": "default", "linewidth": 1.0,
                              "cursor": {"style": "dashed", "width": 0.5}}
    assert loaded["simple_csv"] == {"delimiter": ";",
                                    "scales": {"user_scale": 3.0}}
    assert loaded["j1939_dump"] == DEFAULT_SETTINGS["j1939_dump"]

    get_user_settings_path().write_text("{ not json", encoding="utf-8")
    with pytest.raises(LogViewerInvalidConfig,
                       match=str(get_user_settings_path()).replace("\\", "\\\\")):
        load_settings()

def test_load_settings_without_drawstyle():
    """
    Unit-test for load_settings with the user settings saved by a version
    without the "drawstyle" setting

    Step 0: Save the shipped default settings without "plot"."drawstyle" and
        with a changed line width as the user settings
    Step 1: Check that such settings are rejected by the schema as is
    Step 2: Check that the loaded settings get the default "auto" draw style,
        keep the user's line width and pass the schema validation
    """
    with open(get_default_settings_path(), "r",
              encoding="utf-8") as settings_file:
        old_settings = json.load(settings_file)
    del old_settings["plot"]["drawstyle"]
    old_settings["plot"]["linewidth"] = 2.0
    save_settings(old_settings)

    with pytest.raises(ValidationError):
        validate(old_settings, APP_SETTINGS_SCHEMA)

    loaded = load_settings()
    assert loaded["plot"]["drawstyle"] == "auto"
    assert loaded["plot"]["linewidth"] == 2.0
    validate(loaded, APP_SETTINGS_SCHEMA)

def test_load_settings_without_spectrum():
    """
    Unit-test for load_settings with the user settings saved by a version
    without the spectrum settings

    Step 0: Save the shipped default settings without "plot"."spectrum" and
        with a changed line width as the user settings
    Step 1: Check that such settings are rejected by the schema as is
    Step 2: Check that the loaded settings get the default spectrum settings,
        keep the user's line width and pass the schema validation
    Step 3: Save the spectrum settings with the scale only and check that the
        other spectrum settings get their default values
    Step 4: Check that an unknown window is rejected by the schema
    """
    with open(get_default_settings_path(), "r",
              encoding="utf-8") as settings_file:
        old_settings = json.load(settings_file)
    del old_settings["plot"]["spectrum"]
    old_settings["plot"]["linewidth"] = 2.0
    save_settings(old_settings)

    with pytest.raises(ValidationError):
        validate(old_settings, APP_SETTINGS_SCHEMA)

    loaded = load_settings()
    assert loaded["plot"]["spectrum"] == {"window": "hann", "scale": "linear",
                                          "detrend": True}
    assert loaded["plot"]["linewidth"] == 2.0
    validate(loaded, APP_SETTINGS_SCHEMA)

    old_settings["plot"]["spectrum"] = {"scale": "db"}
    save_settings(old_settings)
    loaded = load_settings()
    assert loaded["plot"]["spectrum"] == {"window": "hann", "scale": "db",
                                          "detrend": True}
    validate(loaded, APP_SETTINGS_SCHEMA)

    loaded["plot"]["spectrum"]["window"] = "kaiser"
    with pytest.raises(ValidationError):
        validate(loaded, APP_SETTINGS_SCHEMA)

def test_load_settings_without_timestamp_unit():
    """
    Unit-test for load_settings with the user settings saved by a version
    without the unit of the CSV timestamp column

    Step 0: Check that the shipped default unit is "none" (unknown)
    Step 1: Save the shipped default settings without
        "simple_csv"."timestamp_unit" and with a changed timestamp column as
        the user settings and check that they are rejected by the schema
    Step 2: Check that the loaded settings get "none", keep the user's
        timestamp column and pass the schema validation
    Step 3: Check that the units of the schema are accepted and "µs" is not
    """
    with open(get_default_settings_path(), "r",
              encoding="utf-8") as settings_file:
        old_settings = json.load(settings_file)
    assert old_settings["simple_csv"]["timestamp_unit"] == "none"
    del old_settings["simple_csv"]["timestamp_unit"]
    old_settings["simple_csv"]["timestamp"] = "time"
    save_settings(old_settings)

    with pytest.raises(ValidationError):
        validate(old_settings, APP_SETTINGS_SCHEMA)

    loaded = load_settings()
    assert loaded["simple_csv"]["timestamp_unit"] == "none"
    assert loaded["simple_csv"]["timestamp"] == "time"
    validate(loaded, APP_SETTINGS_SCHEMA)

    for unit in ("s", "ms", "us", "ns"):
        loaded["simple_csv"]["timestamp_unit"] = unit
        validate(loaded, APP_SETTINGS_SCHEMA)
    loaded["simple_csv"]["timestamp_unit"] = "µs"
    with pytest.raises(ValidationError):
        validate(loaded, APP_SETTINGS_SCHEMA)

def shipped_settings() -> dict:
    """
    Gets the default settings shipped with the application
    """
    with open(get_default_settings_path(), "r",
              encoding="utf-8") as settings_file:
        return json.load(settings_file)

def test_load_settings_without_computed():
    """
    Unit-test for load_settings with the user settings saved by a version
    without computed channels

    Step 0: Check that both modes have no computed channels by default
    Step 1: Save the shipped default settings without "computed" of both
        modes and with a changed delimiter as the user settings and check
        that they are rejected by the schema
    Step 2: Check that the loaded settings get empty lists, keep the user's
        delimiter and pass the schema validation
    Step 3: Save computed channels of one mode and check that the other mode
        keeps its own empty list
    """
    old_settings = shipped_settings()
    assert old_settings["simple_csv"]["computed"] == []
    assert old_settings["j1939_dump"]["computed"] == []
    validate(old_settings, APP_SETTINGS_SCHEMA)

    del old_settings["simple_csv"]["computed"]
    del old_settings["j1939_dump"]["computed"]
    old_settings["simple_csv"]["delimiter"] = ","
    save_settings(old_settings)
    with pytest.raises(ValidationError):
        validate(old_settings, APP_SETTINGS_SCHEMA)

    loaded = load_settings()
    assert loaded["simple_csv"]["computed"] == []
    assert loaded["j1939_dump"]["computed"] == []
    assert loaded["simple_csv"]["delimiter"] == ","
    validate(loaded, APP_SETTINGS_SCHEMA)

    channels = [{"name": "Speed", "expression": "{EEC1.EngineSpeed} / 60",
                 "unit": "rps", "description": ""}]
    old_settings["j1939_dump"]["computed"] = channels
    save_settings(old_settings)
    loaded = load_settings()
    assert loaded["j1939_dump"]["computed"] == channels
    assert loaded["simple_csv"]["computed"] == []
    validate(loaded, APP_SETTINGS_SCHEMA)

@pytest.mark.parametrize("channel, valid", [
    ({"name": "Power", "expression": "{U} * {I}", "unit": "W",
      "description": "Electrical power"}, True),
    ({"name": "Motor.Power_2", "expression": "{x}"}, True),
    ({"name": "_x", "expression": " "}, True),
    ({"name": "1x", "expression": "{x}"}, False),
    ({"name": "x y", "expression": "{x}"}, False),
    ({"name": "", "expression": "{x}"}, False),
    ({"name": "x", "expression": ""}, False),
    ({"name": "x"}, False),
    ({"expression": "{x}"}, False),
    ({"name": "x", "expression": "{x}", "unit": 1}, False),
    ({"name": "x", "expression": "{x}", "description": None}, False),
])
def test_computed_settings_schema(channel, valid):
    """
    Unit-test for the schema of computed channels

    Check that a channel needs a name matching the pattern of the names and
    a nonempty expression, the unit and the description are optional strings.
    Both modes have the same schema
    """
    for mode in ("simple_csv", "j1939_dump"):
        settings = shipped_settings()
        settings[mode]["computed"] = [channel]
        if valid:
            validate(settings, APP_SETTINGS_SCHEMA)
        else:
            with pytest.raises(ValidationError):
                validate(settings, APP_SETTINGS_SCHEMA)

def test_get_cache_path(tmp_path, monkeypatch):
    """
    Unit-test for get_cache_path function

    Step 0: Check that %LOCALAPPDATA% is used on Windows
    Step 1: Check that $XDG_CACHE_HOME is used on other platforms
    """
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert get_cache_path() == tmp_path / "local" / "log_viewer"

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    assert get_cache_path() == tmp_path / "cache" / "log_viewer"

def test_setup_matplotlib_cache(tmp_path, monkeypatch):
    """
    Unit-test for setup_matplotlib_cache function

    Step 0: Check that matplotlib's config folder is not changed when the
        application is run from sources
    Step 1: Check that the persistent cache folder is created and used when
        the application is run from a PyInstaller bundle
    """
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("MPLCONFIGDIR", "unchanged")

    setup_matplotlib_cache()
    assert os.environ["MPLCONFIGDIR"] == "unchanged"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    setup_matplotlib_cache()
    config_path = tmp_path / "log_viewer" / "matplotlib"
    assert os.environ["MPLCONFIGDIR"] == str(config_path)
    assert config_path.is_dir()

def test_get_log_path(tmp_path, monkeypatch):
    """
    Unit-test for get_log_path function

    Step 0: Check that the log is placed in the current directory when the
        application is run from sources
    Step 1: Check that the log is placed next to the executable when the
        application is run from a PyInstaller bundle
    """
    monkeypatch.chdir(tmp_path)
    assert get_log_path() == tmp_path / "debug.log"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "app" / "app.exe"))
    assert get_log_path() == tmp_path / "app" / "debug.log"
