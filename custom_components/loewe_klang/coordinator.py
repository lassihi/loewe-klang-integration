"""Data coordinator combining UPnP polling with pushed Cast updates."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field, replace

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .cast import CastBridge, CastSnapshot
from .const import DOMAIN, SCAN_INTERVAL
from . import playfi
from .playfi import Preset, PlayFiState
from .playfi_client import PlayFiError, async_query
from .upnp import DeviceInfo, FirmwareInfo, LoeweError, LoeweSpeaker, UpnpStatus

_LOGGER = logging.getLogger(__name__)

# Firmware rarely changes; don't hammer the Cast/AirPlay endpoints every poll.
FIRMWARE_INTERVAL = 900.0
# The speaker now and then broadcasts a status frame without its <metadata>
# block, mostly around source changes. Keep the last full state through such a
# frame unless they persist this long (it broadcasts every ~2.5 s).
PLAYFI_METADATA_GRACE = 8.0
# Play-Fi reads over TCP: session state and line input change rarely; presets
# only when someone saves one.
PLAYFI_STATUS_INTERVAL = 30.0
PRESETS_INTERVAL = 900.0


@dataclass
class LoeweState:
    """Merged view of the speaker."""

    upnp: UpnpStatus
    upnp_updated: float
    cast: CastSnapshot = field(default_factory=CastSnapshot)
    firmware: FirmwareInfo = field(default_factory=FirmwareInfo)
    airplay_active: bool = False
    playfi: PlayFiState | None = None
    # Play-Fi query 1: available, paired, linked or updating.
    session: str | None = None
    # Play-Fi query 37: the headphone/line input, e.g. AUX.
    line_input: str | None = None
    presets: tuple[Preset, ...] = ()


@dataclass
class LoeweRuntimeData:
    """Objects stored on the config entry."""

    speaker: LoeweSpeaker
    device: DeviceInfo
    coordinator: LoeweCoordinator
    cast: CastBridge | None
    playfi_listener: object | None = None


type LoeweConfigEntry = ConfigEntry[LoeweRuntimeData]


class LoeweCoordinator(DataUpdateCoordinator[LoeweState]):
    """Polls the UPnP renderer and folds in Cast pushes."""

    config_entry: LoeweConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: LoeweConfigEntry, speaker: LoeweSpeaker
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
            always_update=False,
        )
        self.speaker = speaker
        self._cast = CastSnapshot()
        self._firmware = FirmwareInfo()
        self._firmware_updated = 0.0
        self._playfi: PlayFiState | None = None
        self._playfi_metadata_seen = 0.0
        self.playfi_track_changed = 0.0
        self._session: str | None = None
        self._line_input: str | None = None
        self._status_updated = 0.0
        self._presets: tuple[Preset, ...] = ()
        self._presets_updated = 0.0

    async def _async_update_data(self) -> LoeweState:
        try:
            status, airplay_active = await asyncio.gather(
                self.speaker.async_get_status(),
                self.speaker.async_get_airplay_active(),
            )
        except LoeweError as err:
            raise UpdateFailed(str(err)) from err
        now = time.time()
        if now - self._firmware_updated >= FIRMWARE_INTERVAL:
            try:
                self._firmware = await self.speaker.async_get_firmware()
            except LoeweError:  # firmware is optional, keep the last value
                _LOGGER.debug("Firmware refresh failed", exc_info=True)
            self._firmware_updated = now
        if now - self._status_updated >= PLAYFI_STATUS_INTERVAL:
            self._status_updated = now
            self._session = await self._async_read(playfi.QUERY_STATUS)
            self._line_input = await self._async_read(playfi.QUERY_LINE_INPUT)
        if now - self._presets_updated >= PRESETS_INTERVAL:
            await self.async_refresh_presets()
        return LoeweState(
            upnp=status,
            upnp_updated=now,
            cast=self._cast,
            firmware=self._firmware,
            airplay_active=airplay_active,
            playfi=self._playfi,
            session=self._session,
            line_input=self._line_input,
            presets=self._presets,
        )

    async def _async_read(self, query: int) -> str | None:
        """One Play-Fi read; None if the speaker doesn't answer."""
        try:
            docs = await async_query(self.speaker.host, playfi.query_command(query))
        except PlayFiError:
            _LOGGER.debug("Play-Fi query %s failed", query, exc_info=True)
            return None
        return playfi.reply_status(docs[0])

    async def async_refresh_presets(self) -> None:
        """Re-read the preset store; keeps the last list if it fails."""
        self._presets_updated = time.time()
        try:
            docs = await async_query(self.speaker.host, playfi.presets_command())
        except PlayFiError:
            _LOGGER.debug("Play-Fi preset read failed", exc_info=True)
            return
        self._presets = playfi.parse_presets(docs)

    @callback
    def async_cast_update(self, snapshot: CastSnapshot) -> None:
        """Handle a Cast status push from the pychromecast thread."""
        self._cast = snapshot
        if self.data is not None:
            self.async_set_updated_data(replace(self.data, cast=snapshot))
        # Volume and transport may have changed as well; refresh soon.
        self.config_entry.async_create_background_task(
            self.hass, self.async_request_refresh(), f"{DOMAIN}_cast_refresh"
        )

    @callback
    def async_playfi_update(self, state: PlayFiState) -> None:
        """Handle a decoded Play-Fi announce broadcast from the listener."""
        now = time.monotonic()
        if state.metadata_reported:
            self._playfi_metadata_seen = now
        elif (
            self._playfi is not None
            and self._playfi.metadata_reported
            and now - self._playfi_metadata_seen < PLAYFI_METADATA_GRACE
        ):
            return
        if self._playfi is None or state.track != self._playfi.track:
            self.playfi_track_changed = now
        self._playfi = state
        # The speaker repeats itself every few seconds; only a change needs a
        # state write, so a flood of identical frames can't grow the recorder.
        if self.data is not None and state != self.data.playfi:
            # Not async_set_updated_data: it restarts the poll timer, so announces
            # arriving faster than SCAN_INTERVAL would stop polling altogether. It
            # would also mark the speaker reachable on a frame anyone can forge.
            self.data = replace(self.data, playfi=state)
            self.async_update_listeners()
