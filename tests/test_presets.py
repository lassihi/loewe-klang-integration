"""Presets (read-only) and the Play-Fi read sensors."""

import pytest
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.loewe_klang.const import DOMAIN

from .conftest import CAST_UUID, ENTITY_ID, HOST, UDN
from .test_playfi import PRESET_DOCS


@pytest.fixture
async def setup(hass: HomeAssistant, speaker, cast, playfi_queries):
    playfi_queries.replies["<query>60</query>"] = PRESET_DOCS
    playfi_queries.replies["<query>1</query>"] = ["<api><status>paired</status></api>"]
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=UDN,
        data={CONF_HOST: HOST, "udn": UDN, "cast_uuid": CAST_UUID},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_presets_attribute_is_read_only(hass: HomeAssistant, setup) -> None:
    assert hass.states.get(ENTITY_ID).attributes["presets"] == [
        {"button": 1, "name": "Jazz", "source": "Spotify Connect"},
        {"button": 5, "name": "Rock 'n Mix", "source": "Spotify Connect"},
    ]
    # Playing and copying presets were removed: a klang mr3 ignores them.
    assert not hass.services.has_service(DOMAIN, "play_preset")
    assert not hass.services.has_service(DOMAIN, "copy_presets")


async def test_session_sensor(hass: HomeAssistant, setup) -> None:
    assert hass.states.get("sensor.loewe_klang_mr3_play_fi_session").state == "paired"
    line = er.async_get(hass).async_get("sensor.loewe_klang_mr3_line_input")
    assert line is not None and line.disabled_by is not None
