""" Unit-tests for log_viewer.py module entities """

import pytest

from version import __version__

# module under test: log_viewer.py, since the tests run with
# PYTHONPATH=src/log_viewer. pylint may resolve the name to the package
# pylint: disable-next=no-name-in-module
from log_viewer import parse_args

def test_parse_args_no_file():
    """
    Unit-test for parse_args() without arguments: no file is opened
    """
    assert parse_args([]).file is None

def test_parse_args_file():
    """
    Unit-test for parse_args() with a file: the path is kept as given
    """
    assert parse_args(["logs/trace 1.blf"]).file == "logs/trace 1.blf"

def test_parse_args_version(capsys):
    """
    Unit-test for parse_args() with --version: the version is printed and the
    application exits successfully
    """
    with pytest.raises(SystemExit) as exc_info:
        parse_args(["--version"])
    assert exc_info.value.code == 0
    assert capsys.readouterr().out.strip() == __version__
