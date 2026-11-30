"""Grouping: linking speakers to a session, and saved Play-Fi groups."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.loewe_klang import playfi
from custom_components.loewe_klang.const import DOMAIN
from custom_components.loewe_klang.playfi import PlayFiGroup, PlayFiState

from .conftest import CAST_UUID, ENTITY_ID, HOST, UDN, FakePlayFiListener, FakeSpeaker

HOST2 = "192.0.2.11"
UDN2 = "3d62cbc4-32f8-4fbc-8618-0a1b2c3d4e60"
ENTITY2 = "media_player.loewe_klang_mr3_2"
DEV1 = "0a1b2c3d4e5f"
DEV2 = "0a1b2c3d4e60"
SEND = "custom_components.loewe_klang.media_player.async_send_command"


@pytest.fixture
async def two_speakers(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, cast):
    FakeSpeaker(aioclient_mock)
    FakeSpeaker(aioclient_mock, HOST2, UDN2)
    for host, udn in ((HOST, UDN), (HOST2, UDN2)):
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id=udn,
            data={CONF_HOST: host, "udn": udn, "cast_uuid": CAST_UUID},
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _announce(host: str, device_id: str, **kwargs) -> None:
    FakePlayFiListener.by_host[host].push(
        PlayFiState(device_id=device_id, ip_address=host, volume=20, **kwargs)
    )


async def _call(hass: HomeAssistant, domain: str, service: str, entity_id: str, **data):
    await hass.services.async_call(
        domain, service, {"entity_id": entity_id, **data}, blocking=True
    )


async def test_grouping_supported_and_ungrouped(hass: HomeAssistant, two_speakers) -> None:
    state = hass.states.get(ENTITY_ID)
    assert state.attributes["supported_features"] & MediaPlayerEntityFeature.GROUPING
    assert state.attributes["group_members"] == [ENTITY_ID]


async def test_join_links_member_to_session(hass: HomeAssistant, two_speakers) -> None:
    _announce(HOST, DEV1, internal_volume=18)
    _announce(HOST2, DEV2)
    await hass.async_block_till_done()
    with patch(SEND, new=AsyncMock()) as send:
        await _call(hass, "media_player", "join", ENTITY_ID, group_members=[ENTITY2])
    send.assert_awaited_once_with(
        HOST, playfi.remote_link_command(True, DEV2, 20, 18)
    )


async def test_group_members_follow_linked_broadcast(
    hass: HomeAssistant, two_speakers
) -> None:
    _announce(HOST, DEV1, linked=(DEV2,))
    _announce(HOST2, DEV2)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).attributes["group_members"] == [ENTITY_ID, ENTITY2]
    assert hass.states.get(ENTITY2).attributes["group_members"] == [ENTITY_ID, ENTITY2]

    # A member leaves: the primary unlinks it.
    with patch(SEND, new=AsyncMock()) as send:
        await _call(hass, "media_player", "unjoin", ENTITY2)
    send.assert_awaited_once_with(HOST, playfi.remote_link_command(False, DEV2, 20, 20))

    # The primary leaves: the whole group ends.
    with patch(SEND, new=AsyncMock()) as send:
        await _call(hass, "media_player", "unjoin", ENTITY_ID)
    send.assert_awaited_once_with(HOST, playfi.remote_link_command(False, DEV2, 20, 20))

    _announce(HOST, DEV1)
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY2).attributes["group_members"] == [ENTITY2]


async def test_join_rejects_other_players(hass: HomeAssistant, two_speakers) -> None:
    _announce(HOST, DEV1)
    await hass.async_block_till_done()
    with patch(SEND, new=AsyncMock()) as send, pytest.raises(
        HomeAssistantError, match="not a loaded Loewe klang"
    ):
        await _call(
            hass, "media_player", "join", ENTITY_ID, group_members=["media_player.tv"]
        )
    send.assert_not_awaited()


async def test_join_needs_a_broadcast(hass: HomeAssistant, two_speakers) -> None:
    _announce(HOST, DEV1)
    await hass.async_block_till_done()
    with patch(SEND, new=AsyncMock()) as send, pytest.raises(HomeAssistantError):
        await _call(hass, "media_player", "join", ENTITY_ID, group_members=[ENTITY2])
    send.assert_not_awaited()


async def test_create_speaker_group(hass: HomeAssistant, two_speakers) -> None:
    _announce(HOST, DEV1)
    _announce(HOST2, DEV2)
    await hass.async_block_till_done()
    with patch(SEND, new=AsyncMock()) as send:
        await _call(hass, DOMAIN, "create_group", ENTITY_ID, name="Living", members=[ENTITY2])
    assert [c.args for c in send.await_args_list] == [
        (HOST, playfi.group_command(8, DEV1, "Living", leader=DEV1)),
        (HOST2, playfi.group_command(8, DEV2, "Living", leader="0")),
    ]


async def test_create_and_delete_spotify_group(hass: HomeAssistant, two_speakers) -> None:
    _announce(HOST, DEV1)
    _announce(HOST2, DEV2)
    await hass.async_block_till_done()
    with patch(SEND, new=AsyncMock()) as send:
        await _call(
            hass, DOMAIN, "create_group", ENTITY2, name="Spot", members=[ENTITY_ID], spotify=True
        )
    assert [c.args for c in send.await_args_list] == [
        (HOST2, playfi.service_group_command(18, DEV2, "Spot", DEV2, [DEV2, DEV1])),
        (HOST, playfi.service_group_command(18, DEV1, "Spot", DEV2, [DEV2, DEV1])),
    ]

    group = PlayFiGroup("Spot", DEV2)
    _announce(HOST, DEV1, spotify_groups=(group,))
    _announce(HOST2, DEV2, spotify_groups=(group,))
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).attributes["spotify_groups"] == ["Spot"]
    with patch(SEND, new=AsyncMock()) as send:
        await _call(hass, DOMAIN, "delete_group", ENTITY_ID, name="Spot", spotify=True)
    assert sorted(c.args for c in send.await_args_list) == sorted(
        [
            (HOST, playfi.service_group_command(19, DEV1, "Spot", DEV2, [DEV1, DEV2])),
            (HOST2, playfi.service_group_command(19, DEV2, "Spot", DEV2, [DEV1, DEV2])),
        ]
    )


async def test_delete_speaker_group(hass: HomeAssistant, two_speakers) -> None:
    _announce(HOST, DEV1, groups=(PlayFiGroup("test", DEV1),))
    _announce(HOST2, DEV2, groups=(PlayFiGroup("test", "0"),))
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).attributes["playfi_groups"] == ["test"]
    with patch(SEND, new=AsyncMock()) as send:
        await _call(hass, DOMAIN, "delete_group", ENTITY_ID, name="test")
    # Every speaker holding a copy gets the delete, not just one.
    assert sorted(c.args for c in send.await_args_list) == [
        (HOST, playfi.group_command(12, DEV1, "test")),
        (HOST2, playfi.group_command(12, DEV2, "test")),
    ]
    with patch(SEND, new=AsyncMock()) as send, pytest.raises(HomeAssistantError):
        await _call(hass, DOMAIN, "delete_group", ENTITY_ID, name="other")
    send.assert_not_awaited()

