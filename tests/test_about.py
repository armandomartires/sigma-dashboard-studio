"""About reports this install. It does not copy the mockup's version numbers."""

import re

from ax206_dashboard.about import about_facts, licence_lines, package_version


def test_about_follows_the_install_and_the_update_channel() -> None:
    stable = about_facts("stable")
    beta = about_facts("beta")
    assert stable["version"] == f"{package_version()} · STABLE"
    assert beta["version"] == f"{package_version()} · BETA"
    assert stable["host_agent"] == "NOT RUNNING"
    assert stable["sensor_provider"] == "NOT CONNECTED"
    assert stable["usb_driver"].startswith("LIBUSB ")
    assert stable["platform"].startswith("WINDOWS ")
    assert stable["platform"].endswith("X64")
    assert stable["build"] in {"UNKNOWN", "NO COMMITS"} or re.fullmatch(
        r"\d{4}-\d{2}-\d{2} · [0-9A-F]+", stable["build"]
    )
    lines = licence_lines()
    assert lines[0] == "ax206-dashboard — no licence file in this project"
    assert any(line.startswith("pyusb ") for line in lines)
    assert any(line.startswith("libusb-package ") for line in lines)
