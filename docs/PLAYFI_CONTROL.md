# Play-Fi local protocol

Reverse-engineered from the DTS Play-Fi Android app so the integration can read
the speaker's own now-playing — AirPlay and Spotify Connect, which no other
local interface exposes — and control it, without interrupting playback. See
[PROTOCOL.md](PROTOCOL.md) for the non-Play-Fi interfaces.

## In one sentence

Play-Fi devices exchange `<api>…</api>` XML documents **encrypted with Blowfish
(ECB)** under a fixed key shared by every Play-Fi app and device; the speaker
broadcasts its state on the LAN, and accepts commands over a short TCP
connection — neither requires pairing.

## Cipher and framing

- **Cipher:** Blowfish, ECB mode, key `qAC3A4e26uDrpqUM` (16 bytes). This is not
  a per-user or per-device secret; it is a static obfuscation key embedded in
  the app, identical across installs. It lives in `const.py`.
- **Send:** take the XML, append a newline, null-pad to the 8-byte block size,
  Blowfish-encrypt, then append one `\n` delimiter. (Byte-for-byte identical to
  the app.)
- **Receive:** drop a trailing `\n` delimiter if present, Blowfish-decrypt, and
  read the `<api>…</api>` document (ignore any padding after it).

Because the on-wire bytes are ciphertext, the XML never appears in a raw packet
capture or a TLS hook — only after the app's native decrypt. The key was
recovered by disassembling `libphsslsocket.so` (standard Blowfish, confirmed by
decrypting live captures and re-encrypting a command to the exact wire bytes).

## Now playing (read) — passive, no pairing

The speaker **broadcasts** an announce to `255.255.255.255:10102` every few
seconds, unprompted. Decrypting it yields:

```
<api><phoruslink><event>
  <type>msg-phorus-broadcast-device-status</type>   (or speaker-to-phone-announce-response-pulse)
  <payload>
    <deviceid/> <ipaddress/> <name/> <capricaversion/> <volume/> <pstate/>  (1 = playing, 2 = paused)
    <metadata>
      <artist/> <album/> <trackname/> <imageurl/> <msource/>  (airplay_media, spotify_media, …)
      <station/>
      <transportcontrols> … PLAY_PAUSE / NEXT / PREVIOUS, each with <enabled> … </transportcontrols>
    </metadata>
    …
  </payload>
</event></phoruslink></api>
```

The integration binds UDP `10102`, keeps the datagrams sent from the speaker's
address (checked before decrypting, since anything on the LAN can send to this
port), and surfaces the metadata and transport state for the speaker's own
sessions: AirPlay (`airplay_media`) and Spotify Connect (`spotify_media`), both
verified, and any other service the speaker announces, handled generically
(the display name is derived from the `msource` value, e.g. `tidal_media` →
Tidal). For Spotify Connect, `<imageurl>` is the Spotify CDN cover. This is
read-only and never interrupts playback.

Other payload fields seen on a klang mr3:

| Field | Meaning |
| --- | --- |
| `<group>` | One per saved speaker group: `name`, `channel` (`s`), `leader` |
| `<servicegroup>` | One per Spotify group: `name`, `servicetype`, `leaderid` |
| `<linked>` | Speakers linked to this one's session (only seen empty) |
| `<paired>`, `<pairedname>` | The controller paired for playback, e.g. an iPhone |
| `<extin>` | Speaker-hosted service, e.g. `Spotify`; the app picks a Spotify group's leader by it |
| `<redist>` | Capability mask, see [PLAYFI_COMMANDS.md](PLAYFI_COMMANDS.md#capability-mask-and-power-sleep-mode) |
| `<vi>`, `<pv>` | Internal and previous volume |
| `<autopower>` | Auto standby, `on` when enabled |

The broadcast is about 3.5 KB, so it arrives as IP fragments. A capture filter
on `udp port 10102` keeps only the first fragment; filter on the speaker's
address instead (`src host <ip> and not tcp`) and let tshark reassemble.

The same announce also arrives over TCP. The app broadcasts its own announce
to port 10102, and each speaker connects back to the phone on TCP port
`10100` and sends its announce there as **hex text** of the ciphertext.
Unhex it, then decrypt as above.

Now and then the speaker sends a status frame without the `<metadata>` block,
mostly around source changes. The integration keeps the last full state
through such a frame unless they continue for several seconds.

## Control — a short TCP exchange, no pairing

Open a TCP connection to the speaker on port `10113`, send one encrypted
document, read the `granted` reply, close. These commands are implemented:

| Purpose | Document |
| --- | --- |
| Transport | `<api><query>31</query><transport>C</transport></api>` |
| Volume | `<api><query>56</query><remotevolumes><deviceids>ID:</deviceids><volumes>V:</volumes><internalvolumes>IV:</internalvolumes></remotevolumes></api>` |

Transport code `C` (from the app's enum): `0` shuffle-on, `1` shuffle-off,
`2` repeat-on, `3` repeat-off, `4` previous, `5` next, `6` play, `7` pause.
For volume, `V` is the target level or `255` to mute; `IV` is the current
internal volume.

Grouping uses `remotelink` (32) and `remoteunlink` (33) to add speakers to a
speaker's own session, and the `group` (8, 12) and `servicegroup` (18, 19)
commands to save speaker and Spotify groups. Their format and the announce
fields that report them are in
[PLAYFI_COMMANDS.md](PLAYFI_COMMANDS.md#groups-and-stereo-pairs).

The app has many more request templates (groups, presets, power, DSP and so
on). They are listed with their query IDs, untested, in
[PLAYFI_COMMANDS.md](PLAYFI_COMMANDS.md).

## What is and isn't used

- The integration uses the UDP broadcast for now-playing and TCP/10113 for
  transport control of an active AirPlay or Spotify Connect session. Master
  volume is set through
  the Cast receiver (the speaker's real volume), so the Play-Fi volume command
  is implemented but not relied on.
- Cover art comes from the announce's `<imageurl>`. A relative path is resolved
  against the speaker's HTTP server on port `8081` and Home Assistant proxies
  the image. The proxy only fetches images from the speaker itself or a public
  address, because the URL is unauthenticated.
- For AirPlay `<imageurl>` is unreliable. With Spotify via AirPlay it was empty
  for many tracks, arrived about 2.5 s late for others, and once went empty
  again on the same track. The speaker still has the picture: port `8081` serves
  the current one under any file name under `/images/airplay_media/`, and it
  matched the track when the announce had no URL. The picture usually changes at
  about the time of the announce for a new track, so the integration names the
  file after the track and waits 2 s after a track change before fetching. A
  track that really has no artwork would show the previous one (not observed).
- The mutual-TLS XML channel on port 10109 that an earlier draft targeted is a
  separate, legacy control path the app does not use; pairing on it interrupts
  the active source. It is intentionally avoided.

## Capturing the app

To see what the app sends for a feature, capture its traffic on a rooted
Android phone and decrypt it with the static key. No hooking is needed:

```bash
adb shell su -c 'tcpdump -i wlan0 -s 0 -U -w /data/local/tmp/c.pcap host <speaker-ip> or udp port 10102'
```

Use the feature in the app, pull the file, and decrypt each TCP/10113 payload
with `playfi.decode`. Commands are one document per connection, answered with
`<api><ELEMENT>granted</ELEMENT></api>`. Speaker groups, Spotify groups and
`remotelink` were captured this way. App 8.7.1.1491 on a OnePlus 6 was used.

## Testing with a fake speaker

A small script can pose as a second speaker. It broadcasts a copy of a real
announce with its own `deviceid`, `ipaddress` and `name`, answers the app's
discovery by connecting to the phone's port 10100 with the hex announce,
answers TCP 10113 with `granted` and keeps its own group state. The Play-Fi
app then lists it beside the real speaker (as a linkable speaker in the
speaker picker, and in the group screens), and the real speaker accepts
groups and links that name it. It can't stand in for a speaker's audio side
(UDP 10114, TCP 10120), so a link to it never completes.

On macOS the application firewall decides per program whether incoming
traffic is allowed: Homebrew's `python3` received broadcasts and connections
here, a uv-managed venv Python did not.

## Code

- `playfi.py` — pure cipher, framing, message builders, announce parser
  (`PlayFiState`). Unit-tested against real captured frames in
  `tests/test_playfi.py`.
- `playfi_client.py` — the UDP listener and the TCP control calls.
