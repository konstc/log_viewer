""" Unit-tests for settings_dialog.py module entities """

import pytest

from plotter import SimpleCsvPlotter
from plotter.spectrum import WINDOWS
from settings_schema import APP_SETTINGS_SCHEMA

# modules under test
from settings_dialog import SPECTRUM_SCALES, SPECTRUM_WINDOWS, \
                            TIMESTAMP_UNITS, SettingsDialog, \
                            SpectrumSettings

# pylint: disable-next=unused-argument
def test_settings_dialog_init(setup_settings_data, qtbot):
    """
    Unit-tests for SettingsDialog initialization

    Step 0: Instantiate a SettingsDialog object
    Step 1: Check that passed settings is the same as self._settings
    """
    settings = SettingsDialog(setup_settings_data)
    assert settings.get_settings() == setup_settings_data

# pylint: disable-next=unused-argument
def test_settings_dialog_mode_changed(setup_settings_data, qtbot):
    """
    Unit-tests for SettingsDialog.mode_changed()

    Step 0: Instantiate a SettingsDialog object
    Step 1: Call SettingsDialog.mode_changed(0)
    Step 2: Check corresponding tabs for enabled state
    Step 3: Call SettingsDialog.mode_changed(1)
    Step 4: Check corresponding tabs for enabled state
    Step 5: Call SettingsDialog.mode_changed(2)
    Step 6: Check corresponding tabs for enabled state
    """
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    settings.mode_changed(0)
    assert settings._ui.tabWidget.isTabEnabled(1)
    assert not settings._ui.tabWidget.isTabEnabled(2)
    settings.mode_changed(1)
    assert not settings._ui.tabWidget.isTabEnabled(1)
    assert settings._ui.tabWidget.isTabEnabled(2)
    settings.mode_changed(2)
    assert not settings._ui.tabWidget.isTabEnabled(1)
    assert not settings._ui.tabWidget.isTabEnabled(2)

# pylint: disable-next=unused-argument
def test_settings_dialog_cursor(setup_settings_data, qtbot):
    """
    Unit-tests for the cursor settings of SettingsDialog

    Step 0: Instantiate a SettingsDialog object
    Step 1: Check that the cursor settings are shown and enabled, and there
        is no option of the removed matplotlib toolbar
    Step 2: Select other cursor settings, call SettingsDialog.save_settings()
        and check that they are saved
    """
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    boxes = (settings._ui.cursorStyleSelectorBox,
             settings._ui.cursorWidthSelectorBox,
             settings._ui.cursorColorSelectorBox)
    assert [box.currentText() for box in boxes] == \
           ["dashed", "0.75", "magenta"]
    assert all(box.isEnabled() for box in boxes)
    assert not hasattr(settings._ui, "enableMplToolbarBox")
    assert not hasattr(settings.get_settings().appearance, "use_mpl_toolbar")

    for box, text in zip(boxes, ("dotted", "0.25", "blue")):
        box.setCurrentText(text)
    settings.save_settings()
    cursor = settings.get_settings().appearance.cursor
    assert (cursor.style, cursor.width, cursor.color) == ("dotted", 0.25,
                                                          "blue")

# pylint: disable-next=unused-argument
def test_settings_dialog_scale_funcs(setup_settings_data, qtbot):
    """
    Unit-tests for SettingsDialog.add_scale(), SettingsDialog.remove_scale(),
        SettingsDialog.clear_scales()
    
    Step 0: Instantiate a SettingsDialog object
    Step 1: Call SettingsDialog.add_scale() twice
    Step 2: Check that SettingsDialog._scale_name_edits and 
        SettingsDialog._scale_value_edits are 2
    Step 3: Call SettingsDialog.remove_scale()
    Step 4: Check that SettingsDialog._scale_name_edits and 
        SettingsDialog._scale_value_edits are 2
    Step 5: Select row #0
    Step 6: Call SettingsDialog.remove_scale()
    Step 7: Check that SettingsDialog._scale_name_edits and 
        SettingsDialog._scale_value_edits are 1
    Step 8: Call SettingsDialog.clear_scales()
    Step 9: Check that SettingsDialog._scale_name_edits and 
        SettingsDialog._scale_value_edits are 0
    """
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    settings.add_scale()
    settings.add_scale()
    assert len(settings._scale_name_edits) == 2
    assert len(settings._scale_value_edits) == 2
    settings.remove_scale()
    assert len(settings._scale_name_edits) == 2
    assert len(settings._scale_value_edits) == 2
    settings._ui.scaleTable.selectRow(0)
    settings.remove_scale()
    assert len(settings._scale_name_edits) == 1
    assert len(settings._scale_value_edits) == 1
    settings.clear_scales()
    assert len(settings._scale_name_edits) == 0
    assert len(settings._scale_value_edits) == 0

# pylint: disable-next=unused-argument
def test_settings_dialog_db_funcs(setup_settings_data, qtbot):
    """
    Unit-tests for SettingsDialog.clear_db()

    Step 0: Instantiate a SettingsDialog object
    Step 1: Call SettingsDialog._ui.databaseList.addItem()
    Step 2: Check that SettingsDialog._ui.databaseList.count() is 1
    Step 3: Call SettingsDialog.clear_db()
    Step 4: Check that SettingsDialog._ui.databaseList.count() is 0
    """
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    settings._ui.databaseList.addItem("db0")
    assert settings._ui.databaseList.count() == 1
    settings.clear_db()
    assert settings._ui.databaseList.count() == 0

# pylint: disable-next=unused-argument
def test_settings_dialog_save_settings(setup_settings_data, qtbot):
    """
    Unit-tests for SettingsDialog.save_settings()

    Step 0: Instantiate a SettingsDialog object
    Step 1: Call SettingsDialog.save_settings()
    Step 2: Check that saved settings is the same as setup_settings_data
    """
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    settings.save_settings()
    assert settings.get_settings() == setup_settings_data

@pytest.mark.parametrize("drawstyle", ["auto", "steps", "lines"])
# pylint: disable-next=unused-argument
def test_settings_dialog_drawstyle(setup_settings_data, drawstyle, qtbot):
    """
    Unit-tests for the draw style setting of SettingsDialog

    Step 0: Instantiate a SettingsDialog object with 'drawstyle'
    Step 1: Check that the draw style selector shows 'drawstyle'
    Step 2: Call SettingsDialog.save_settings() and check that 'drawstyle' is
        kept
    Step 3: Select each draw style, call SettingsDialog.save_settings() and
        check that the selected draw style is saved
    """
    setup_settings_data.appearance.drawstyle = drawstyle
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    assert settings._ui.drawStyleSelectorBox.currentText() == drawstyle

    settings.save_settings()
    assert settings.get_settings().appearance.drawstyle == drawstyle

    for selected in ("auto", "steps", "lines"):
        settings._ui.drawStyleSelectorBox.setCurrentText(selected)
        settings.save_settings()
        assert settings.get_settings().appearance.drawstyle == selected

# pylint: disable-next=unused-argument
def test_settings_dialog_spectrum_defaults(setup_settings_data, qtbot):
    """
    Unit-tests for the spectrum settings of SettingsDialog

    Step 0: Instantiate a SettingsDialog object with settings without the
        spectrum settings
    Step 1: Check that the "Spectrum" tab is the last one, it is enabled and
        shows the default settings: Hann, Linear, mean removed
    Step 2: Call SettingsDialog.save_settings() and check that the default
        settings are kept
    """
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    tabs = settings._ui.tabWidget
    assert tabs.tabText(tabs.count() - 1) == "Spectrum"
    assert tabs.isTabEnabled(tabs.count() - 1)
    assert settings._ui.spectrumWindowSelectorBox.currentText() == "Hann"
    assert settings._ui.spectrumScaleSelectorBox.currentText() == "Linear"
    assert settings._ui.spectrumDetrendBox.isChecked()

    settings.save_settings()
    assert settings.get_settings().spectrum == SpectrumSettings("hann",
                                                                "linear", True)

@pytest.mark.parametrize("window, window_text", [
    ("rect", "Rectangular"),
    ("hann", "Hann"),
    ("hamming", "Hamming"),
    ("blackman", "Blackman"),
    ("flattop", "Flat top"),
])
@pytest.mark.parametrize("scale, scale_text", [("linear", "Linear"),
                                               ("db", "dB")])
@pytest.mark.parametrize("detrend", [True, False])
# pylint: disable-next=too-many-arguments,too-many-positional-arguments,unused-argument
def test_settings_dialog_spectrum(setup_settings_data, qtbot, window,
                                  window_text, scale, scale_text, detrend):
    """
    Unit-tests for the spectrum settings of SettingsDialog

    Step 0: Instantiate a SettingsDialog object with the spectrum settings
    Step 1: Check that the tab shows them
    Step 2: Change them in the tab, call SettingsDialog.save_settings() and
        check that the changed settings are saved
    Step 3: Select the shown settings back and check that they are saved
    """
    setup_settings_data.spectrum = SpectrumSettings(window, scale, detrend)
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    ui = settings._ui
    assert ui.spectrumWindowSelectorBox.currentText() == window_text
    assert ui.spectrumScaleSelectorBox.currentText() == scale_text
    assert ui.spectrumDetrendBox.isChecked() == detrend

    ui.spectrumWindowSelectorBox.setCurrentText("Flat top")
    ui.spectrumScaleSelectorBox.setCurrentText("dB")
    ui.spectrumDetrendBox.setChecked(not detrend)
    settings.save_settings()
    assert settings.get_settings().spectrum == SpectrumSettings(
        "flattop", "db", not detrend
    )

    ui.spectrumWindowSelectorBox.setCurrentText(window_text)
    ui.spectrumScaleSelectorBox.setCurrentText(scale_text)
    ui.spectrumDetrendBox.setChecked(detrend)
    settings.save_settings()
    assert settings.get_settings().spectrum == SpectrumSettings(
        window, scale, detrend
    )

# pylint: disable-next=unused-argument
def test_settings_dialog_spectrum_items(setup_settings_data, qtbot):
    """
    Unit-tests for the items of the spectrum settings of SettingsDialog

    Check that the selectors offer all windows of the spectrum module and
    all scales and windows of the settings schema, in the order of the values
    of the settings
    """
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    spectrum_schema = APP_SETTINGS_SCHEMA["properties"]["plot"][
        "properties"]["spectrum"]["properties"]
    assert list(SPECTRUM_WINDOWS) == list(WINDOWS)
    assert list(SPECTRUM_WINDOWS) == spectrum_schema["window"]["enum"]
    assert list(SPECTRUM_SCALES) == spectrum_schema["scale"]["enum"]
    assert settings._ui.spectrumWindowSelectorBox.count() == \
           len(SPECTRUM_WINDOWS)
    assert settings._ui.spectrumScaleSelectorBox.count() == \
           len(SPECTRUM_SCALES)

@pytest.mark.parametrize("unit, text", [
    ("none", "unknown"),
    ("s", "s"),
    ("ms", "ms"),
    ("us", "µs"),
    ("ns", "ns"),
])
# pylint: disable-next=unused-argument
def test_settings_dialog_timestamp_unit(setup_settings_data, qtbot, unit,
                                        text):
    """
    Unit-tests for the timestamp unit setting of SettingsDialog

    Step 0: Instantiate a SettingsDialog object with the timestamp unit and
        check that the selector shows its name ("µs" for "us")
    Step 1: Call SettingsDialog.save_settings() and check that the unit is
        kept
    Step 2: Select each name, call SettingsDialog.save_settings() and check
        that the id of the unit is saved
    """
    setup_settings_data.simple_csv.timestamp_unit = unit
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    box = settings._ui.simpleCsvTimestampUnitBox
    assert box.currentText() == text
    assert box.currentData() == unit

    settings.save_settings()
    assert settings.get_settings().simple_csv.timestamp_unit == unit

    for selected, selected_text in zip(TIMESTAMP_UNITS,
                                       ("unknown", "s", "ms", "µs", "ns")):
        box.setCurrentText(selected_text)
        settings.save_settings()
        assert settings.get_settings().simple_csv.timestamp_unit == selected

# pylint: disable-next=unused-argument
def test_settings_dialog_timestamp_unit_items(setup_settings_data, qtbot):
    """
    Unit-tests for the items of the timestamp unit setting of SettingsDialog

    Step 0: Check that the settings without the unit select "unknown"
    Step 1: Check that the selector offers the units of the settings schema
        and of SimpleCsvPlotter as its item data in their order
    Step 2: Check that the selector is on the Simple CSV reader tab
    """
    settings = SettingsDialog(setup_settings_data)
    # pylint: disable=protected-access
    box = settings._ui.simpleCsvTimestampUnitBox
    assert box.currentText() == "unknown"
    assert box.currentData() == "none"
    schema = APP_SETTINGS_SCHEMA["properties"]["simple_csv"]["properties"]
    assert [box.itemData(index) for index in range(box.count())] == \
           list(TIMESTAMP_UNITS)
    assert list(TIMESTAMP_UNITS) == schema["timestamp_unit"]["enum"]
    assert list(TIMESTAMP_UNITS) == list(SimpleCsvPlotter.TIMESTAMP_UNITS)
    tabs = settings._ui.tabWidget
    assert tabs.indexOf(settings._ui.simple_csv) == 1
    assert settings._ui.simple_csv.isAncestorOf(box)
