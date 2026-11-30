"""Async socket I/O for the DTS Play-Fi local protocol.

A :class:`PlayFiListener` binds the shared UDP broadcast port and reports the
decoded now-playing state of one speaker; :func:`async_send_transport`,
:func:`async_send_volume` and :func:`async_send_command` push a single control
command. The wire format lives
in :mod:`.playfi`.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import time
from collections.abc import Callable, Collection

from . import playfi
from .const import (
    PLAYFI_BLOWFISH_KEY,
    PLAYFI_BROADCAST_PORT,
    PLAYFI_CONTROL_PORT,
)

_LOGGER = logging.getLogger(__name__)

# The speaker answers a command quickly; don't hang a service call on it.
_COMMAND_TIMEOUT = 4.0
# Real announces reach about 3.5 KB; anything larger is not from a speaker.
_MAX_DATAGRAM_SIZE = 4096
# Decryption is pure Python and runs on the event loop, and the source address
# can be spoofed, so cap the frames decoded per listener. A speaker broadcasts
# every ~2.5 s, sometimes a few variants at once, well inside this budget.
_MAX_FRAMES_PER_SECOND = 5.0
_FRAME_BURST = 10.0


class PlayFiListener(asyncio.DatagramProtocol):
    """Receives a speaker's announce broadcasts and decodes now-playing.

    The speaker broadcasts to the LAN, so every listener on the host sees every
    speaker, and anything on the LAN can send to this port. Each instance keeps
    only the announces sent from its own speaker's address, and checks that
    before decrypting so that junk traffic can't tie up the event loop.
    """

    def __init__(
        self,
        source_ips: Collection[str],
        on_state: Callable[[playfi.PlayFiState], None],
        *,
        device_id: str | None = None,
    ) -> None:
        self._source_ips = source_ips
        self._on_state = on_state
        self._device_id = device_id.lower() if device_id else None
        self._transport: asyncio.DatagramTransport | None = None
        self._tokens = _FRAME_BURST
        self._tokens_updated = time.monotonic()

    def _take_token(self) -> bool:
        """Spend one token from the decode budget, False if it is exhausted."""
        now = time.monotonic()
        elapsed = now - self._tokens_updated
        self._tokens = min(_FRAME_BURST, self._tokens + elapsed * _MAX_FRAMES_PER_SECOND)
        self._tokens_updated = now
        if self._tokens < 1:
            return False
        self._tokens -= 1
        return True

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self._transport = transport  # type: ignore[assignment]

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        if addr[0] not in self._source_ips or len(data) > _MAX_DATAGRAM_SIZE:
            return
        if not self._take_token():
            return
        xml = playfi.decode(data, PLAYFI_BLOWFISH_KEY)
        if xml is None:
            return
        state = playfi.parse_announce(xml)
        if state is None or not self._matches(state):
            return
        try:
            self._on_state(state)
        except Exception:
            _LOGGER.exception("Play-Fi state callback failed")

    def _matches(self, state: playfi.PlayFiState) -> bool:
        if self._device_id and state.device_id:
            return state.device_id.lower() == self._device_id
        return True

    def close(self) -> None:
        if self._transport is not None:
            self._transport.close()
            self._transport = None


async def async_create_listener(
    host: str,
    on_state: Callable[[playfi.PlayFiState], None],
    *,
    device_id: str | None = None,
) -> PlayFiListener:
    """Bind the broadcast port and start listening for one speaker."""
    loop = asyncio.get_running_loop()
    # The host may be a hostname, but datagrams are matched by source address.
    infos = await loop.getaddrinfo(
        host, PLAYFI_BROADCAST_PORT, family=socket.AF_INET, type=socket.SOCK_DGRAM
    )
    source_ips = {info[4][0] for info in infos}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    # Allow one listener per speaker (and co-existence with the app) on the host.
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:  # not all platforms honour it
            _LOGGER.debug("SO_REUSEPORT unavailable", exc_info=True)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.bind(("", PLAYFI_BROADCAST_PORT))
    listener = PlayFiListener(source_ips, on_state, device_id=device_id)
    await loop.create_datagram_endpoint(lambda: listener, sock=sock)
    return listener


async def _async_send(host: str, document: str) -> str | None:
    """Open a control connection, send one command, return the ack document."""
    frame = playfi.encode(document, PLAYFI_BLOWFISH_KEY)
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, PLAYFI_CONTROL_PORT), _COMMAND_TIMEOUT
        )
    except (TimeoutError, OSError) as err:
        raise PlayFiError(f"connect {host}:{PLAYFI_CONTROL_PORT}: {err}") from err
    try:
        writer.write(frame)
        await writer.drain()
        try:
            reply = await asyncio.wait_for(reader.read(512), _COMMAND_TIMEOUT)
        except TimeoutError:
            reply = b""
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
    return playfi.decode(reply, PLAYFI_BLOWFISH_KEY) if reply else None


async def async_send_transport(host: str, code: int) -> None:
    """Send a transport-control command to the speaker."""
    await _async_send(host, playfi.transport_command(code))


async def async_send_volume(host: str, device_id: str, volume: int, internal: int) -> None:
    """Send a remote-volumes command to the speaker."""
    await _async_send(host, playfi.volume_command(device_id, volume, internal))


# The speaker keeps the connection open after replying; a reply is complete
# once no more data arrives for this long.
_REPLY_IDLE = 0.4


async def async_query(host: str, document: str) -> list[str]:
    """Send a read and return every reply document.

    Some reads (the preset store) answer with several documents.
    """
    frame = playfi.encode(document, PLAYFI_BLOWFISH_KEY)
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, PLAYFI_CONTROL_PORT), _COMMAND_TIMEOUT
        )
    except (TimeoutError, OSError) as err:
        raise PlayFiError(f"connect {host}:{PLAYFI_CONTROL_PORT}: {err}") from err
    raw = b""
    try:
        writer.write(frame)
        await writer.drain()
        timeout = _COMMAND_TIMEOUT
        while len(raw) < 65536:
            try:
                chunk = await asyncio.wait_for(reader.read(4096), timeout)
            except TimeoutError:
                break
            if not chunk:
                break
            raw += chunk
            timeout = _REPLY_IDLE
    except OSError as err:
        raise PlayFiError(f"{host}: {err}") from err
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
    docs = playfi.decode_frames(raw, PLAYFI_BLOWFISH_KEY)
    if not docs:
        raise PlayFiError(f"{host} sent no reply")
    return docs


async def async_send_command(host: str, document: str) -> None:
    """Send a command and raise :class:`PlayFiError` unless it is granted."""
    status = playfi.reply_status(await _async_send(host, document))
    if status != "granted":
        raise PlayFiError(f"{host} answered {status or 'nothing'}")


class PlayFiError(Exception):
    """A Play-Fi command could not be delivered."""
