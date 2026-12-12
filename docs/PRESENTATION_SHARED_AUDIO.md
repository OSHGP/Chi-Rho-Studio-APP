# Shared Presentation audio

Local Presentation uses one Qt PCM sink for native MP4 and CEF HTML. Preview
remains silent. OBS keeps its own browser audio path; both output paths consume
the same live Volume/Mute policy.

## Saved starting settings and live controls

Media Library defaults initialize new queue occurrences. Each occurrence stores
video_output_volume and video_muted in the Service Plan. These are its starting
settings. Taking an item, including Update & Take or returning to the same
item, loads those values into OutputState.

Quick Volume/Mute directly controls that live state. Its slider and speaker
button display the level and mute currently applied to Presentation and OBS.
Unmute restores sound even when the item started muted. Live changes do not
edit the queue occurrence, Library defaults or saved .chirho. Taking another
item loads its own starting settings instead of carrying an offset forward.

Mute and volume are independent: mute preserves the chosen percentage.
The slider spans 0–100%; Adjustment step configures its keyboard movement.
Live edits advance the state revision without advancing content/transport
revisions, reloading HTML, or restarting Video. Controls are unavailable for
non-audio content. Unmute does not grant HTML audio permission or override
package-authored internal mute/volume.

## Playback paths

Native Video keeps QMediaPlayer/QVideoWidget and a permanently attached
QAudioBufferOutput requesting 48 kHz stereo float PCM. Its direct QAudioOutput
is detached. CEF captures 48 kHz stereo PCM using CefAudioHandler and sends it
over private authenticated loopback TCP. One retained QAudioSink handles both
local sources with bounded buffering, source ownership and seek flushing.
Identical gain refreshes do not rewrite sink volume.

OBS HTML stays in an opaque sandbox. A trusted script injected into the served
UTF-8 response receives parent audio policy messages, validates sender/origin/
source path, and applies media/WebAudio gain. Startup remains silent until
policy arrives. The /obs-html-audio/ route leaves package files, checksums, Bake
and approvals unchanged; relative resources retain range/path/symlink checks.
Nested authored HTML and third-party graph overrides remain untested.

Closing Presentation stops local sound; OBS remains independent. CEF session
shutdown rejects pending warm/navigation callbacks. Physical system routing
remains with the operating system; CRS adds no device selector or OS-specific
mixer synchronization. Broadcast balancing/limiting stays in OBS; see
[OBS audio setup](OBS_AUDIO.md).

## Verification

User passed the shared PCM prototype: one local system stream, retained system
volume across source switches, app volume/mute, lip sync through seek and
transport operations, and audio stopping on close. Integrated checks passed
HTML/MP4 switching, linked slider/mute across outputs, equal loudness using the
same source audio, seek/Restart, EOF/Loop, Presentation reopen and clean shutdown.
Volume levels persist with .chirho. The saved Mute flag previously acted as an
additional gate beneath Quick Mute; the current model removes that gate.

User passed saved-muted HTML/MP4 Take → Quick Unmute in both outputs and
per-Take starting settings, including restoring saved state on return/Update
& Take. Live changes leave saved queue/library values unchanged; Preview stays
silent. User also passed saving Library audio defaults. Integrated Linux
system-volume and application-mute checks passed across HTML/MP4 switches;
unmuting restores sound and OBS remains independent of Presentation system
controls. Windows/macOS builds remain separate open checks. No split-volume
compatibility layer is retained before release.

When Save as Defaults is used with a bound queue occurrence, the status says
“Updated queue item and saved default audio settings: {title}. Output was not
changed.” Queue audio controls already save that occurrence while editing;
the button additionally saves Library defaults. Library-only saves retain
the existing default-settings message. The combined status uses the queued
reference and does not Take, restart, or change live output.

User passed the mixed-content output handoff across Preview, OBS/test stream
and Presentation: each view follows its configured appearance; MP4 sound stops
on the next queued item; HTML audio handoff, transitions, transparent
backgrounds and Transparent Blank queue items work. Specialized release cases
for keyboard focus, queue/lifecycle behavior, EOF and appearance remain in TODO.
