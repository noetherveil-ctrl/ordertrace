"""A deliberately leaky test module for the README walkthrough."""

import pytest

settings = {"student": False, "off_peak": False}


def fare():
    return 4 - int(settings["student"]) - int(settings["off_peak"])


@pytest.mark.parametrize("zone", range(4))
def test_central_zone(zone):
    assert zone < 4


def test_student_discount():
    settings["student"] = True
    assert fare() == 3


def test_route_name():
    assert "Riverside".startswith("River")


def test_off_peak_discount():
    settings["off_peak"] = True
    assert fare() <= 3


def test_receipt():
    assert f"{fare():.2f}".endswith(".00")


def test_minimum_fare():
    assert fare() >= 3
