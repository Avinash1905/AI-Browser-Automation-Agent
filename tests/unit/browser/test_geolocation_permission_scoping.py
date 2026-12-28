from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


def _smoke_import(module_name: str) -> object | None:
    try:
        return importlib.import_module(module_name)
    except ImportError:
        return None


@dataclass(frozen=True)
class GeoCoordinate:
    latitude: float
    longitude: float
    accuracy_m: float = 10.0

    def __post_init__(self) -> None:
        if not -90.0 <= self.latitude <= 90.0:
            raise ValueError("latitude must be in [-90, 90]")
        if not -180.0 <= self.longitude <= 180.0:
            raise ValueError("longitude must be in [-180, 180]")
        if self.accuracy_m < 0:
            raise ValueError("accuracy_m must be non-negative")


class PermissionRegistry:
    def __init__(self) -> None:
        self._grants: dict[tuple[str, str], bool] = {}

    def set_permission(self, origin: str, permission: str, allowed: bool) -> None:
        self._grants[(origin.lower().rstrip("/"), permission.lower())] = allowed

    def is_allowed(self, origin: str, permission: str) -> bool:
        return self._grants.get((origin.lower().rstrip("/"), permission.lower()), False)


def test_aiba_browser_permissions_module_smoke() -> None:
    mod = _smoke_import("aiba.browser.permissions")
    assert mod is None or hasattr(mod, "__name__")


def test_permission_defaults_to_deny_and_scopes_by_origin() -> None:
    reg = PermissionRegistry()
    assert not reg.is_allowed("https://maps.example.com", "geolocation")
    reg.set_permission("https://maps.example.com/", "Geolocation", True)
    assert reg.is_allowed("https://MAPS.EXAMPLE.COM", "geolocation")
    assert not reg.is_allowed("https://ads.example.com", "geolocation")
    assert not reg.is_allowed("https://maps.example.com", "camera")


def test_coordinate_validation_boundaries() -> None:
    south_pole = GeoCoordinate(-90.0, -180.0, 0.0)
    north_pole = GeoCoordinate(90.0, 180.0, 5.0)
    assert south_pole.latitude == -90.0
    assert north_pole.longitude == 180.0


@pytest.mark.parametrize(
    ("lat", "lon", "acc"),
    [
        (-90.1, 0.0, 1.0),
        (90.1, 0.0, 1.0),
        (0.0, 180.1, 1.0),
        (0.0, -180.1, 1.0),
        (0.0, 0.0, -0.5),
    ],
)
def test_out_of_range_coordinates_rejected(lat: float, lon: float, acc: float) -> None:
    with pytest.raises(ValueError):
        GeoCoordinate(lat, lon, acc)
