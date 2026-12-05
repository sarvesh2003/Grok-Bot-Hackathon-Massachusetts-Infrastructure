from pathlib import Path

import pytest

from app.data import data_dir
from app.evidence.signals import attribute_system, building_specific_signals, template_of

needs_data = pytest.mark.skipif(
    not (Path(data_dir()) / "schools.sqlite").exists(),
    reason="organizers' Grokathon schools.sqlite is not present",
)


def test_template_of_normalizes_digit_runs() -> None:
    assert template_of("  Boiler #1 lockout, building cold at 7am  ") == "Boiler ## lockout, building cold at #am"


def test_attribute_system_ordered_rules() -> None:
    assert attribute_system("Uneven heat on floor 2; boiler running normally") == "Heating distribution (piping, radiators)"
    assert attribute_system("No heat building-wide - boiler down") == "Boiler / heating plant"
    assert attribute_system("Toilet clogged in the boiler room") == "Toilets & plumbing fixtures"
    assert attribute_system("Steam trap failed, rooms 3-5 cold") == "Heating distribution (piping, radiators)"
    assert attribute_system("A consultant noted roof leaks at X") == "Roof"


def test_attribute_system_returns_none_for_unattributed_text() -> None:
    assert attribute_system("paint the office wall") is None


@needs_data
def test_building_specific_signals_are_rare_repeated_templates() -> None:
    signals = building_specific_signals("BPS-124")
    assert [(item.template, item.count) for item in signals] == [
        ("No heat building-wide - boiler down", 46),
        ("Boiler down again; portable heaters requested", 42),
        ("Boiler flame failure, vendor called", 37),
        ("Boiler ## lockout, building cold at #am", 30),
    ]
    assert all(item.system == "Boiler / heating plant" for item in signals)
    assert all(item.district_buildings == 1 for item in signals)
    assert all(0 < len(item.example_ids) <= 5 for item in signals)


@needs_data
def test_quincy_uneven_heat_is_distribution_not_boiler() -> None:
    signals = building_specific_signals("BPS-123")
    uneven = next(item for item in signals if item.template == "Uneven heat on floor #; boiler running normally")
    assert uneven.system == "Heating distribution (piping, radiators)"
    assert uneven.count == 53
