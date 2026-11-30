# Play-Fi commands

Request templates and their query IDs, from `libphsslsocket.so` in the Play-Fi
Android app (8.7.1.1491). Cipher and framing are in
[PLAYFI_CONTROL.md](PLAYFI_CONTROL.md).

> Tested on a klang mr3: `transport` (31), `remotevolumes` (56), the group
> commands 8, 11, 12, 18 and 19, `remoteunlink` (33), and the reads 1, 37,
> 60, 71 and 80 (see [Reads](#reads)). Rows marked ⚠️ can
> update firmware, change power state, turn off Cast or send credentials.

## Reading the tables

- Each request is `<api><query>N</query><ELEMENT>…</ELEMENT></api>` over
  TCP/10113.
- **ID** is the query ID `N` the app sends (see
  [Where the IDs come from](#where-the-ids-come-from)). An ID marked `?` is
  likely but not certain.
- **Reply** is the element the speaker answers with, e.g.
  `<remote_volumes_request>granted</remote_volumes_request>`. It is taken from
  the strings next to each template; for `remotevolumes` it matches a capture.
- `%s` is text and `%d` a number in the full templates (see the library).

## `<query>` requests

### Playback and volume

| ID | Element | Fields | Reply |
| --- | --- | --- | --- |
| 31 | `transport` | number: 0 shuffle on, 1 off, 2 repeat on, 3 off, 4 previous, 5 next, 6 play, 7 pause | `transport` |
| 56 | `remotevolumes` | `deviceids`, `volumes` (255 = mute), `internalvolumes`, each `X:`-separated | `remote_volumes_request` |
| 17 | `remotevolume` | `volume`, `volumeinternal` | `remote_volume` |
| 16 | `audiocue` | text, optional `channel` | `audio_cue` |

### Groups and stereo pairs

| ID | Element | Fields | Reply |
| --- | --- | --- | --- |
| 8 add, 9 remove, 10 edit, 11 rename, 12 delete | `group` | `deviceid` (before it), `name`, `oldname`, `channel`, `leader` | `group_add_device`, `group_remove_device`, `group_edit_device`, `group_rename`, `group_delete` |
| 18 add, 19 remove, 20 edit, 21 rename | `servicegroup` | `deviceid` (before it), `name`, `oldname`, `servicetype`, `leaderid`, `deviceid-000`… per member | `service_group_add`, `_remove`, `_edit`, `_rename` |
| 32 link, 33 unlink | `remotelink` / `remoteunlink` | `deviceid`, `volume`, `volumeinternal` | `remotelink` / `remoteunlink` |
| 13 add, 14 remove, 15 rename, 40 swap | `multichannel` | `deviceid` (before it), `name`, `oldname`, `channel` | `add_multichannel`, `remove_`, `rename_`, `swap_multichannel` |
| 72 | `multichannel` | `balance` | `stereopair_attribute_balance` |
| 67 | `multichanneldelay` | `deviceid`, `channel`, `delayms` | `multichanneldelay` |
| 69 | ⚠️ read | multichannel channel configuration; closed every port for minutes on mr1 and mr5 | `audiochannel_configuration` |

Group commands, as the app sends them (captured with the app, then sent by the
integration):

- **Speaker groups** (Settings → Speaker Groups) are named lists of speakers.
  A speaker can be in several. Add (8) goes to each member with that member's
  own `deviceid`; `leader` is the member's own id on the leader and `0` on
  the others. Rename (11) and delete (12) have an empty `leader`. `channel`
  is empty. Each speaker keeps its own copy, and the app shows a group's
  members by reading every speaker's announce. The app sends delete only to
  the leader, which leaves the other members' copies behind (it then hides
  them); the integration deletes on every speaker that holds the group.
- **Spotify groups** (Settings → Spotify Groups) show up in Spotify as one
  speaker that plays on every member. `servicetype` is
  `servicetype-spotify-connect`. Add (18) and remove (19) go to each member and
  list every member as `deviceid-000`, `deviceid-001`, …
- The app asks "Groups usually have two or more speakers" but saves a
  one-speaker group if confirmed. Both group kinds then show in the app at
  once, so the speaker is the source of truth.
- **`remotelink`** goes to the speaker that plays and adds `deviceid` to its
  own session, as the app's speaker picker ("Primary Speaker" plus linkable
  speakers) does. The app sent `<volume>20</volume><volumeinternal>125
  </volumeinternal>` with the mr3 at 20; `volumeinternal` comes from memory
  the library never sets, so its meaning is unknown. The library sends both
  empty when the volume is 254.

Speaker to speaker: after `remotelink` (and after a Spotify group is
created), the primary contacts the member directly. It sends 72-byte UDP
packets to the member's port 10114 every 200 ms, then opens TCP to the
member's port 10120 and sends framed messages: a 4-byte magic `11223344`, a
4-byte big-endian length, then ciphertext that the static key does not
decrypt. Until the member answers, the primary's `<linked>` stays empty and
the app shows a spinner. This was seen with a fake speaker (see
[PLAYFI_CONTROL.md](PLAYFI_CONTROL.md#testing-with-a-fake-speaker)); the
10120 protocol is not decoded.

The speaker reports its groups in every announce:
`<group><name/><channel/><leader/></group>` per speaker group,
`<servicegroup><name/><servicetype/><leaderid/></servicegroup>` per Spotify
group, and the linked speakers in `<linked>`. `<linked>` has only been seen
empty, on a single speaker, so its list format is unknown; the integration
reads any 12-digit hex device ids in it.

### Presets and playback handover

| ID | Element | Fields | Reply |
| --- | --- | --- | --- |
| 60 | `presetmanagement` | `index`, `count` (read) | |
| 61 | `presetmanagement` | `id`, track and service fields, `primaryvolume`, `linkeddeviceids`, `devicevolumes` (store) | |
| 66 | `presetindexplay` | `presetindex` | `presetindexplay` |
| 50 | `slingplayback` | track and service fields, `primarydeviceid`, `primarydevicevolume`, `primaryvolumeoverride`, `linkeddeviceids`, `linkedvolumes`, `linkedvolumeoverrides` | |

Track and service fields: `playlisttoken`, `artist`, `album`, `trackname`,
`imageurl`, `service`, `stationid`, `serviceicon`, `extra`, `contenttype`,
`trackindex`, `trackoffset`, `shufflemode`, `repeatmode`, `username`,
`clmode`, `sqt` (`slingplayback` adds `stationname`).

### Device, sound and power

| ID | Element | Fields | Reply |
| --- | --- | --- | --- |
| 22, 25 | *(none)* | bare query; 22 stops audio redistribution | |
| 23 set, 82 get | `application` | `name`, `sessionid` | `change_name` |
| unknown | `source` | followed by `deviceid`, `devicemake`, `devicemodel`, `devicename`, `deviceappalias` (cancels a pending request) | |
| 36 | `dspdelay` | `delayms` | `dspdelay` |
| 70 set, 71 get | `set_crossover` | number | `set_crossover`, `get_crossover` |
| 34, 35, 39 | `headfi` | `deviceid`, `input`, `headphoneonly` | `headfi` |
| 37 | read | headphone/line input, e.g. `AUX` | `headfi` |
| 73 | `connectionenable` | number | `connection_enable` |
| 74 | `networkqualitysetting` | number | `networkqualitysettingresponse` |
| 68 | `devicecloudrequest` | empty | `resultmessage` |
| 28 ? | ⚠️ `powermode` | number | `powermode` |
| 57 | ⚠️ `hostpowersleepmode` | `enable` | `hostpowersleepmoderesponse` |
| 41 recovery, 42 final, 43 cancel, 44 MCU | ⚠️ `deviceupdate` | `deviceid`, `updateuri`, `updateversion`, `updatecasturi`, `updatecastversion` | |

### Rear speakers, Cast, services and Alexa

| ID | Element | Fields |
| --- | --- | --- |
| 26 distance, 27 level, 75 HT enable, ⚠️ 76 (toggles home theater even bare), 77, 78 channel mask | `rcn` | one of: `deviceid` + `distance` + `channel`; `deviceid` + `level` + `channel`; `deviceid` + `htenable`; `deviceid`; `deviceid` + `channelbitmask` |
| 24 | ⚠️ `rcn` (a bare query ended the session and took UPnP down until a power cycle) | `ssid`, `security`, `password`, `channel`, `timeout`, `latency` |
| 79 set, 80 get, 81 reporting | ⚠️ `cast` | `castenable`, `castdevicereportingenable` |
| 62 start, 63 pause, 64 stop | `castplaybackstart` / `castplaybackpause` / `castplaybackstop` | empty |
| 65 | `castplaybackmetadata` | `artist`, `albumartist`, `album`, `track`, `subtitle`, `composer`, `genre`, `uri`, `coverarturi`, `audioformat`, `tracknumber`, `discnumber`, `duration` |
| 49 | ⚠️ `musicservicelogin` | `service`, `username`, `password`, `profileid` |
| 29, 30, 45–48, 52–55, 59 | `alexarequest` | empty (29, 45, 46, 48), or one of: `authcode` + `clientid` + `redirecturi` (30); `locale` (47); `notification_sounds_enabled` (52); `request_start_sound_enabled` (53); `request_end_sound_enabled` (54); `alexa_3pda_master_set` (55); `alexa_microphone_enable` (59) |
| 51 logout, 58 info | `alexa3pdarequest` / `alexa3pdarequestgetinfo` | empty |

Refusals seen in the library: `denied-full`, `denied-cleanup`,
`denied-pairing-not-allowed`, `denied-windows-nopremium`,
`denied-windows-deviceupdating`.

## Reads

These answer without changing anything, according to tests on mr1, mr3 and
mr5 by a user in issue #1 and to tests on a mr3 here. The integration polls 1
and 37 every 30 s and 60 every 15 minutes.

| ID | Request | Reply on a mr3 |
| --- | --- | --- |
| 1 | bare | `<status>paired</status>`: `available`, `paired`, `linked` or `updating` |
| 37 | bare | `<headfi>AUX</headfi>` |
| 60 | `<presetmanagement><index>0</index><count>N</count></presetmanagement>` | `<presetmanagement><resultcode>1</resultcode><resultmessage>denied</resultmessage></presetmanagement>` with no presets |
| 71 | bare | `<get_crossover>0</get_crossover>` (0 on every model tested) |
| 80 | bare | `<cast><response>granted</response><castenable>1</castenable><castdevicereportingenable>-1</castdevicereportingenable><castversion>156</castversion></cast>` |

The speaker keeps the connection open after replying, so read until no more
data arrives. With presets, 60 answers one `<api>` document per preset, back
to back, each holding `index` and a `<preset-NNN>` record (`id`, `trackname`,
`artist`, `album`, `service`, …); titles can be HTML-escaped several times.
The app itself sends 60 with an uninitialised `index` (e.g. -1500648960) and
`count` 125, three times, which confirms the speaker ignores both. Its
Hardware Presets screen says presets are saved by holding a physical preset
button for 5 seconds while something plays.
66 is meant to play by the 1-based position in that order. The issue
reporter saw it work (sometimes only with a following play command). On a
klang mr3 (firmware 50871009) it replied `granted` and changed nothing in
three tests: with nothing playing (status `available`, also followed by
transport play), with an AirPlay session paused, and with the preset's
playlist already loaded. No JNI wrapper in the app passes 66 to the shared
builder; the app's own presets are favourites stored on the phone, which it
plays itself. The integration therefore only reads presets; their `id` is
the button they are on, and the playlist or station name is in `stationid`
(the track fields are what played when the preset was saved). The issue reporter also found that query 61 saves
presets (Spotify only), 23 renames the speaker, 69 can take mr1 and mr5
offline, and 76 toggles the home theater flag even as a bare query.

61 saves a preset record in the flat order of the library's template (`id`,
`playlisttoken`, `artist`, `album`, `trackname`, `imageurl`, `service`,
`stationid`, `serviceicon`, `extra`, `contenttype`, `trackindex`,
`trackoffset`, `shufflemode`, `repeatmode`, `username`, `clmode`, `sqt`,
`primaryvolume`, `linkeddeviceids`, `devicevolumes`). The app uses it to edit
and delete existing presets; new ones are saved with the buttons. It is
untested here.

The announce's `<autopower>` is the auto standby setting (`on` when enabled).

### Capability mask and power sleep mode

`<redist>` is a 64-bit capability mask. The app parses it with
`Long.parseLong` and tests single bits for its device features. A klang mr3
reports `8814407516161`: bits 0, 16, 21, 23, 24, 25, 30, 34 and 43.

The app's Settings → Advanced Settings → Power Sleep Timer screen
("automatically turn off a device after non-use") lists speakers with bit 37
set and ticks those with bit 38 set. Toggling one sends 57
(`hostpowersleepmode`) with `enable` 1 or 0 to that speaker. The mr3 lacks
bit 37, and the app indeed shows it greyed out as "No Sleep Mode", so this
couldn't be tried here, and the issue reporter saw 0 and 2
put mr1/mr5 units to sleep. The integration shows the setting
(`power_sleep_mode`) but doesn't change it.

## Where the IDs come from

The IDs are constants compiled into the native library, not values from the
Java code. Each command has a JNI wrapper, such as
`Java_com_phorus_playfi_sdk_controller_SSLSocketJNI_groupAddDevice`. The
wrapper loads its ID into a register and calls a shared builder, which
`snprintf`s the ID into the template:

```
groupAddDevice:  mov w3, 8  ->  bl fcn.0005445c  ->  snprintf("<api><query>%d</query><deviceid>%s</deviceid><group>…")
```

Builders that serve several commands `switch` on the ID minus a base, so each
case number plus the base gives the ID. The preset builder, for example, uses
base 49, and case 17 (`presetindexplay`) is ID 66. Single-command builders put
the ID right before `snprintf` (`mov w3, 0x42` for `presetindexplay`).

As a check, the transport wrapper passes `0x1f` (31), the ID the integration
already uses.

`remotelink`/`remoteunlink` share one builder: the JNI wrapper picks 32 when
its `link` flag is set and 33 otherwise (`csel w3, 0x20, 0x21`).

Gaps:

- `negotiateCancel` (`source`) gets its ID from its caller, which wasn't
  traced.
- Two builders both map to 24: `headfi` connect and the `rcn` Wi-Fi settings.
  Tests by the issue reporter show 24 is the `rcn` one.
- `powermode` shares a builder with ID 22 and is compared against 28 there,
  but no wrapper was found for it.
- IDs 0–7, 34, 38, 39 and 83 have no template in the library, so they may be
  plain reads or come from another code path.

## Legacy `<phoruslink>` events

The library also has `phone-to-speaker-*` event templates for the old
mutual-TLS channel on port 10109, which the app does not use (see
PLAYFI_CONTROL.md). Types: `announce-broadcast-pulse`, `keep-alive-pulse`,
`pairing-request`, `unpairing-request`, `track-changed`,
`report-transport-control`, `volume-change-request`, `control-track-pause`,
`track-resume`, `link-device`, `unlink-device`, `set-device-name`,
⚠️ `device-update-request`, ⚠️ `device-update-recovery-request`,
⚠️ `reboot-device-for-update-request`, `device-audio-cue-request`,
`track-data-ack`, `track-seek`, `track-metadata`,
`media-format-change-request`, `switch-audio-input`, `switch-input-request`,
`start-redist-request`, `update-metadata-request`, `multichannel-request`,
`unmultichannel-response`, `third-party-data-passthrough-request`,
`third-party-query-data-passthrough-request`, `rcn-connect-request`,
`delete-rear-channel-request`, ⚠️ `music-service-login-request`,
`3pda-certificate-signing-request`, `3pda-device-configuration-request`.
