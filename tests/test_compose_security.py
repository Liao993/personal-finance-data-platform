"""The app has no login: it is private only because it listens on this computer.

Reads the compose files (no Docker needed)."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BASE, DEV, PROD = "docker-compose.yml", "docker-compose.dev.yml", "docker-compose.prod.yml"


def _services(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text())["services"]


@pytest.mark.parametrize("name", [BASE, DEV, PROD])
def test_every_port_is_on_this_computer_only(name):
    open_ports = [f"{service}: {port}" for service, spec in _services(name).items()
                  for port in spec.get("ports", []) if not str(port).startswith("127.0.0.1:")]
    assert not open_ports, f"{name} opens ports to the network: {open_ports}"


def test_the_production_database_has_no_port():
    assert "ports" not in _services(BASE)["db"]
    assert "ports" not in _services(PROD)["db"]


def test_the_google_key_is_mounted_in_production_only_and_read_only():
    def mounts(name):
        return [v for spec in _services(name).values() for v in spec.get("volumes", [])
                if "service" in str(v)]

    assert mounts(BASE) == [] and mounts(DEV) == []
    assert mounts(PROD) == ["./service:/service:ro"]
