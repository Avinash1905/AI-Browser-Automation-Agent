"""Viewport presets and device profile registry for browser emulation."""

from __future__ import annotations

import enum
from dataclasses import dataclass, replace
from typing import Any

from aiba.browser.base import BrowserConfig


class DeviceCategory(str, enum.Enum):
    """Broad viewport device classifications."""

    DESKTOP = "desktop"
    LAPTOP = "laptop"
    TABLET = "tablet"
    MOBILE = "mobile"


class Orientation(str, enum.Enum):
    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"


@dataclass(frozen=True, slots=True)
class DeviceProfile:
    """Immutable browser viewport and client-hint emulation profile."""

    name: str
    width: int
    height: int
    category: DeviceCategory
    device_scale_factor: float = 1.0
    is_mobile: bool = False
    has_touch: bool = False
    user_agent: str | None = None
    locale: str = "en-US"
    timezone_id: str = "UTC"

    @property
    def aspect_ratio(self) -> float:
        return round(self.width / self.height, 4)

    @property
    def orientation(self) -> Orientation:
        return Orientation.LANDSCAPE if self.width >= self.height else Orientation.PORTRAIT

    def rotated(self) -> DeviceProfile:
        """Return a copy of the profile with width and height swapped."""
        return replace(
            self,
            name=f"{self.name}-{'portrait' if self.orientation == Orientation.LANDSCAPE else 'landscape'}",
            width=self.height,
            height=self.width,
        )

    def apply_to_config(self, config: BrowserConfig) -> BrowserConfig:
        """Return a new :class:`BrowserConfig` updated with this profile."""
        return replace(
            config,
            viewport_width=self.width,
            viewport_height=self.height,
            user_agent=self.user_agent or config.user_agent,
            locale=self.locale,
            timezone_id=self.timezone_id,
        )

    def to_cdp_metrics(self) -> dict[str, Any]:
        """Return parameters suitable for CDP ``Emulation.setDeviceMetricsOverride``."""
        return {
            "width": self.width,
            "height": self.height,
            "deviceScaleFactor": self.device_scale_factor,
            "mobile": self.is_mobile,
            "screenWidth": self.width,
            "screenHeight": self.height,
        }


BUILTIN_PROFILES: tuple[DeviceProfile, ...] = (
    DeviceProfile(
        name="desktop_fhd",
        width=1920,
        height=1080,
        category=DeviceCategory.DESKTOP,
        device_scale_factor=1.0,
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
    ),
    DeviceProfile(
        name="desktop_hd",
        width=1280,
        height=720,
        category=DeviceCategory.DESKTOP,
        device_scale_factor=1.0,
    ),
    DeviceProfile(
        name="laptop_macbook_14",
        width=1512,
        height=982,
        category=DeviceCategory.LAPTOP,
        device_scale_factor=2.0,
        user_agent=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
    ),
    DeviceProfile(
        name="tablet_ipad_pro_11",
        width=834,
        height=1194,
        category=DeviceCategory.TABLET,
        device_scale_factor=2.0,
        is_mobile=True,
        has_touch=True,
        user_agent=(
            "Mozilla/5.0 (iPad; CPU OS 17_5 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
        ),
    ),
    DeviceProfile(
        name="tablet_android",
        width=800,
        height=1280,
        category=DeviceCategory.TABLET,
        device_scale_factor=1.5,
        is_mobile=True,
        has_touch=True,
    ),
    DeviceProfile(
        name="mobile_iphone_15",
        width=393,
        height=852,
        category=DeviceCategory.MOBILE,
        device_scale_factor=3.0,
        is_mobile=True,
        has_touch=True,
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"
        ),
    ),
    DeviceProfile(
        name="mobile_pixel_8",
        width=412,
        height=915,
        category=DeviceCategory.MOBILE,
        device_scale_factor=2.625,
        is_mobile=True,
        has_touch=True,
        user_agent=(
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36"
        ),
    ),
    DeviceProfile(
        name="mobile_compact",
        width=360,
        height=640,
        category=DeviceCategory.MOBILE,
        device_scale_factor=2.0,
        is_mobile=True,
        has_touch=True,
    ),
)


class DeviceProfileRegistry:
    """Registry storing built-in and custom device viewport profiles."""

    def __init__(self, *, load_builtins: bool = True) -> None:
        self._profiles: dict[str, DeviceProfile] = {}
        if load_builtins:
            for profile in BUILTIN_PROFILES:
                self.register(profile)

    def register(self, profile: DeviceProfile, *, overwrite: bool = False) -> None:
        if profile.width <= 0 or profile.height <= 0:
            raise ValueError("Profile viewport dimensions must be positive.")
        if profile.device_scale_factor <= 0:
            raise ValueError("device_scale_factor must be positive.")
        key = profile.name.strip().lower()
        if not key:
            raise ValueError("Device profile name must be non-empty.")
        if key in self._profiles and not overwrite:
            raise KeyError(f"Device profile '{profile.name}' is already registered.")
        self._profiles[key] = profile

    def get(self, name: str) -> DeviceProfile:
        key = name.strip().lower()
        if key not in self._profiles:
            raise KeyError(f"Unknown device profile: {name!r}")
        return self._profiles[key]

    def list_names(self, category: DeviceCategory | None = None) -> list[str]:
        items = self._profiles.values()
        if category is not None:
            items = [p for p in items if p.category == category]
        return sorted(p.name for p in items)

    def by_category(self, category: DeviceCategory) -> list[DeviceProfile]:
        return [p for p in self._profiles.values() if p.category == category]

    def responsive_matrix(self) -> list[DeviceProfile]:
        """Return a representative trio spanning desktop, tablet, and mobile."""
        chosen: list[DeviceProfile] = []
        for preferred in ("desktop_hd", "tablet_ipad_pro_11", "mobile_iphone_15"):
            if preferred in self._profiles:
                chosen.append(self._profiles[preferred])
        return chosen

    def find_closest(self, width: int, height: int) -> DeviceProfile:
        if not self._profiles:
            raise LookupError("No device profiles are registered.")
        return min(
            self._profiles.values(),
            key=lambda p: abs(p.width - width) + abs(p.height - height),
        )
