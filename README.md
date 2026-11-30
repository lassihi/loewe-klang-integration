# Loewe klang (DTS Play-Fi) for Home Assistant

A custom Home Assistant integration for the **Loewe klang** series of DTS
Play-Fi speakers. It shows what is currently playing and lets you control the
speaker from Home Assistant, much like the Play-Fi app.

This integration works with **any source** whereas the existing integrations (Cast, DLNA) only support their own protocol.

So far it has only been tested on the **klang mr3**. Other klang models use the
same Play-Fi platform and should work, but are unverified. Reports are welcome.

## Features

### Now playing and control

The speaker can be fed by several sources. The integration follows whichever
one is active and shows it on a single media player:

| | Google Cast | UPnP / DLNA | AirPlay | Spotify Connect | Other Play-Fi services⁴ |
| --- | :---: | :---: | :---: | :---: | :---: |
| Title and artist | ✓ | ✓ | ✓ | ✓ | ✓ |
| Album | ✓ | ✓ | ✓¹ | ✓ | ✓ |
| Cover art | ✓ | ✓ | ✓ | ✓ | ✓ |
| Progress and duration | ✓ | ✓ | – | ✓³ | – |
| Volume and mute | ✓ | ✓ | ✓ | ✓ | ✓ |
| Play and pause | ✓ | ✓ | ✓ | ✓ | ✓⁵ |
| Next and previous | ✓² | ✓ | ✓ | ✓ | ✓⁵ |
| Seek | ✓² | ✓ | – | ✓³ | – |
| Stop | ✓ | ✓ | – | pauses | – |
| Shuffle and repeat | – | ✓ | – | – | – |
| Source shown as | `Chromecast: <app>` | `DLNA`, … | `AirPlay` | `Spotify Connect` | Service name, e.g. `Tidal` |
| Data comes from | Cast media status | UPnP renderer | The speaker's Play-Fi broadcast | Home Assistant's Spotify integration, or the speaker's Play-Fi broadcast | The speaker's Play-Fi broadcast |

¹ Shown when the AirPlay sender provides it.

² When the Cast app allows it.

³ Only with Home Assistant's Spotify integration set up. The Play-Fi broadcast
has no position.

⁴ Services started from the Play-Fi app, such as Tidal, Qobuz, Deezer or
internet radio. They are handled generically from the same broadcast and have
not been tested, because they need subscriptions. Radio streams that report
only a station show the station as the title.

⁵ Only the controls the speaker marks as available for that service.

Volume and mute work the same for every source: they use the Cast receiver's
master volume, with UPnP as fallback. See [AirPlay](#airplay) and
[Spotify Connect](#spotify-connect) for how those two work and what they need.

### Other features

| Feature | How it works |
| --- | --- |
| Play media, TTS and the media browser | Cast default media receiver, with DLNA push as fallback |
| Auto discovery | SSDP. The speaker announces itself as a Phorus MediaRenderer |
| Firmware version sensors | Play-Fi firmware and (optional) Chromecast firmware, read from the speaker |
| Firmware update available | Chromecast built-in update flag from the device's setup info |
| Diagnostics download | Raw UPnP, Cast and Play-Fi state, for troubleshooting |
| Grouping | Join other klang speakers to this one's session, and save Play-Fi speaker and Spotify groups. See [Groups](#groups) |
| Presets | The speaker's preset buttons and what each one plays, as an attribute (read-only). See [Presets](#presets) |
| Play-Fi session and line input sensors | Read from the speaker over Play-Fi every 30 s |

Tested on a Loewe klang mr3 with Home Assistant 2026.2.3 and 2026.10.4.

## Installation

### HACS

1. In HACS, open **Custom repositories**.
2. Add this repository's URL with the category **Integration**.
3. Install **Loewe klang (DTS Play-Fi)** and restart Home Assistant.

### Manual

Copy `custom_components/loewe_klang` into your Home Assistant
`config/custom_components/` folder and restart Home Assistant.

## Setup

The speaker is normally discovered automatically. Confirm it under
**Settings → Devices & services**. You can also add it manually by choosing
**Add integration → Loewe klang** and entering the speaker's IP address.

Give the speaker a fixed IP address in your router if you can. If its address
changes, SSDP rediscovery updates the entry automatically once the old address
stops answering as this speaker.

The speaker also shows up in Home Assistant's built-in **Google Cast** and
**DLNA Digital Media Renderer** integrations. You can ignore those discoveries,
or keep the Cast entity alongside this one.

## Entity

The integration creates one `media_player` entity, for example
`media_player.loewe_klang_mr3` (the ID follows your speaker's name). Besides the standard media player attributes it
exposes the following:

- `source`: the active input, such as `Chromecast: Spotify`, `DLNA` or `AirPlay`.
- `play_fi_medium`: the raw PlayMedium value from the renderer.
- `airplay_session`: true while an AirPlay sender is connected, even when paused.
- `playfi_source`: the source the speaker reports in its Play-Fi broadcast, such as `airplay_media`.
- `spotify_entity`: the Spotify entity being mirrored during Spotify Connect playback.
- `group_members`: the speakers playing together, the playing one first.
- `playfi_groups` and `spotify_groups`: the saved groups the speaker is in.
- `presets`: the speaker's presets, each with its `button`, `name` (the playlist
  or station) and `source`.
- `auto_standby`: whether the speaker's auto standby is on.
- `power_sleep_mode`: whether the Play-Fi app's Power Sleep Timer (turn off
  after non-use) is on, or `null` on speakers without it (the klang mr3 has
  none).
- `upnp_transport_state`, `cast_app_id` and `cast_connected`: these help with troubleshooting.

It also creates firmware diagnostic entities:

- `sensor.loewe_klang_mr3_play_fi_firmware`: the installed Play-Fi firmware revision.
- `sensor.loewe_klang_mr3_chromecast_firmware`: the Chromecast build (disabled by default).
- `sensor.loewe_klang_mr3_play_fi_session`: `available`, `paired` (holds a
  session, also while Spotify Connect plays), `linked` (plays as part of
  another speaker's session) or `updating`.
- `sensor.loewe_klang_mr3_line_input`: the line/headphone input, e.g. `AUX`
  (disabled by default).
- `binary_sensor.loewe_klang_mr3_firmware_update_available`: on when the Chromecast
  built-in reports a firmware update. The Chromecast part updates itself over the
  air; the **Play-Fi firmware is still updated through the Play-Fi app or a USB
  stick** — see [docs/PROTOCOL.md](docs/PROTOCOL.md) for why there is no in-app
  update button.

Example: play a file or stream.

```yaml
action: media_player.play_media
target:
  entity_id: media_player.loewe_klang_mr3
data:
  media_content_type: music
  media_content_id: https://example.com/stream.mp3
```

## Dashboard cards

The integration includes three cards. They load automatically, with no resource
to add, and appear in the card picker.

| Card | Shows |
| --- | --- |
| `custom:loewe-klang-player-card` | Cover art, transport controls, progress, volume and a speakers panel for grouping |
| `custom:loewe-klang-mini-card` | Compact now playing with play/pause, next and volume |
| `custom:loewe-klang-status-card` | Source, Cast and AirPlay connections, and firmware |

```yaml
type: custom:loewe-klang-player-card
entity: media_player.loewe_klang_mr3
```

All three accept an optional `name`. The player and mini cards accept
`show_volume: false`, and the player card accepts `show_progress: false` and
`show_speakers: false`.

The player card's speakers button opens a panel for [groups](#groups): tick
other klang speakers to play together (join and unjoin), see and delete the
speaker's saved speaker and Spotify groups, and save a new group.
Controls only appear when the current source supports them.

## AirPlay

When you AirPlay to the speaker from an iPhone or Mac, neither UPnP nor Cast
sees the session. The speaker does, though: it relays the sender's track
metadata and accepts transport commands over the local Play-Fi protocol, the
same way the Play-Fi app shows and controls AirPlay from another device.

The integration listens to the speaker's Play-Fi status broadcast and shows the
title, artist, album and play/pause state with source `AirPlay`. Play, pause,
next and previous are sent back to the speaker, which forwards them to the
AirPlay sender. Volume uses the Cast master volume as usual. Reading the broadcast is
passive, so it never interrupts what is playing.

State changes appear within a couple of seconds, at the speaker's broadcast
rate. The album appears when the sender provides it, and cover art comes from
the speaker, which keeps the current track's picture. There is no progress bar
or seeking for AirPlay, because the speaker does not report the position.

Network requirements:

- Home Assistant must receive **UDP broadcasts on port 10102** from the
  speaker. This works out of the box on Home Assistant OS and in containers
  with host networking. In a bridged Docker or VM network the broadcast does
  not arrive. On macOS the application firewall decides per program, so the
  Python that runs Home Assistant must be allowed incoming connections.
- Home Assistant must reach the speaker on **TCP port 10113** for control.

If the broadcast is unavailable, an AirPlay session still shows as state `on`
with source `AirPlay` and volume control only. The protocol details are in
[docs/PLAYFI_CONTROL.md](docs/PLAYFI_CONTROL.md).

## Spotify Connect

When you play from the Spotify app with the speaker as the target, the speaker
streams from Spotify by itself, so neither UPnP nor Cast sees the session. The
integration gets it from one of two places.

**Without any setup**, it reads the speaker's Play-Fi broadcast, the same one
used for [AirPlay](#airplay). That gives the track, artist, album, cover art
and play/pause state with source `Spotify Connect`. Play, pause, next and
previous are sent to the speaker. Updates arrive within a couple of seconds.
The broadcast carries no playback position, so there is no progress bar or
seeking. The same network requirements as AirPlay apply.

**With Home Assistant's built-in Spotify integration** set up, that takes
priority and adds progress, duration and seeking. Commands then go through
Spotify. Any Spotify account in Home Assistant that is playing on this speaker
is picked up automatically. To limit it to one account, open **Settings →
Devices & services → Loewe klang → Configure** and pick that account's Spotify
entity. Updates arrive at the Spotify integration's polling rate, so a track
change can take up to about 30 seconds to show.

Cast and UPnP sessions on the speaker take priority over both.

## Groups

The speaker can play together with other klang speakers in two ways.

**Join and unjoin.** Home Assistant's `media_player.join` adds other klang
speakers to what this speaker is playing itself (AirPlay, Spotify Connect and
other Play-Fi services), the same way the Play-Fi app's speaker picker does.
`media_player.unjoin` takes a speaker out again; on the speaker that plays, it
ends the group.

```yaml
action: media_player.join
target:
  entity_id: media_player.loewe_klang_mr3
data:
  group_members:
    - media_player.loewe_klang_mr5
```

**Saved groups.** `loewe_klang.create_group` and `loewe_klang.delete_group`
manage the groups in the Play-Fi app's settings. The targeted speaker leads
the group. With `spotify: true` it is a Spotify group, which shows up in
Spotify as one speaker and plays on all members. Otherwise it is a speaker
group, a saved selection of speakers for the Play-Fi app.

```yaml
action: loewe_klang.create_group
target:
  entity_id: media_player.loewe_klang_mr3
data:
  name: Downstairs
  members:
    - media_player.loewe_klang_mr5
  spotify: true
```

The player card's speakers panel does all of this without any YAML (see
[Dashboard cards](#dashboard-cards)).

Both need the speakers' Play-Fi broadcasts, so the network requirements of
[AirPlay](#airplay) apply. Saved groups were tested on a klang mr3. Join and
unjoin send the same commands as the app; with a simulated second speaker
the klang mr3 accepted them and started contacting it, but a full join needs
a second real speaker to confirm. Reports are welcome.

Deleting a speaker group removes it from every speaker that holds it. The
Play-Fi app only removes it from the leader, so groups it deleted can linger
on other speakers; `delete_group` cleans them up.

## Presets

The speaker's presets are read every 15 minutes and listed in the `presets`
attribute, with the button each one is on:

```yaml
presets:
  - button: 3
    name: Daily Mix 1
    source: Spotify Connect
```

Presets are saved and played with the speaker's own buttons: hold a button
for 5 seconds while something plays to save it there. Home Assistant can't
play or save them. The local command for playing a preset (query 66) was
accepted but ignored by a klang mr3, with nothing playing, with AirPlay
paused and with the preset already loaded, and the Play-Fi app never uses
it.

## Limitations

- **Other Play-Fi services.** Streams started from the Play-Fi app (Tidal,
  Qobuz, radio and so on) are shown from the speaker's broadcast using a
  generic rule, but none has been tested yet, because they need
  subscriptions.
  If one shows nothing, download the diagnostics while it plays (the `playfi`
  block shows what the speaker reports) and open an issue.
- **Presets** can't be played or saved from Home Assistant (see
  [Presets](#presets)).
- **Power modes** can't be set. The app's Power Sleep Timer uses a command
  that put speakers to sleep in another user's tests, and the klang mr3
  doesn't support it, so it is shown but not changeable.
- **Stereo pairs** and **home theater** are not supported yet.
  The speaker has local Play-Fi commands for them, listed in
  [docs/PLAYFI_COMMANDS.md](docs/PLAYFI_COMMANDS.md).
- **Joining** is meant for what the speaker plays itself. Whether it also
  extends Cast or DLNA playback is unknown; for Cast, a Google Home speaker
  group works.
- **Input switching** and **EQ** are not supported. No local command for them
  has been found.
- **UPnP volume** on this firmware is a per-session DLNA value that the speaker
  may ignore. Volume and mute therefore go through Cast whenever it is
  connected.

## Security

Run this integration on a trusted network. It is limited by the protocols the
speaker offers:

- **No authentication on local protocols.** UPnP, Play-Fi control (TCP/10113)
  and Play-Fi broadcasts (UDP/10102) don't authenticate anyone. Anyone on the
  LAN can control the speaker and forge the state it reports, including what
  Home Assistant shows as playing.
- **Unverified Cast TLS.** pychromecast doesn't verify the Cast TLS certificate
  and has no option to do so, so someone able to intercept LAN traffic could
  impersonate the Cast receiver.

## Development

```bash
uv venv -p 3.14 .venv
VIRTUAL_ENV=.venv uv pip install homeassistant pytest-homeassistant-custom-component pychromecast
.venv/bin/python -m pytest
```

The tests use responses recorded from a real klang mr3, stored under
`tests/fixtures`, and Play-Fi frames captured off the wire (`tests/test_playfi.py`).
See [docs/PROTOCOL.md](docs/PROTOCOL.md) for what was learned about the speaker's
network interfaces and [docs/PLAYFI_CONTROL.md](docs/PLAYFI_CONTROL.md) for the
Play-Fi protocol.
