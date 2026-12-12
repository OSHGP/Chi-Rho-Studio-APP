# OBS audio setup

Chi Rho Studio has one saved Volume/Mute setting for each queued Video or
permitted HTML item. Taking an item loads its saved starting volume and mute into the live controls.
Quick Volume/Mute then controls Presentation and OBS/browser audio together;
it does not alter saved item settings. The next Take loads its own saved state.
Preview remains silent.

The two outputs retain their existing playback paths. Presentation's HTML and
MP4 audio share one Qt system stream; OBS plays its own browser-source audio.
Linking controls does not add desktop-audio capture, an OBS offset in CRS, or a
second local mixer. System audio controls affect local Presentation; OBS's mixer
controls the broadcast separately.

## Balance the stream

Use the CRS Browser Source's OBS mixer fader to adjust its stream balance. This
changes OBS without changing the room/projector's Presentation level. Avoid
capturing Presentation desktop audio alongside CRS browser audio, which would
add a second copy of the same content to the stream.

## Limit loud peaks

In OBS, open the CRS audio source's Filters and add **Limiter**. Put it last in
the audio filter chain. If using a Gain filter, put Gain before Limiter. Choose
a threshold below 0 dB and check the OBS meter while playing louder media.
OBS's documented defaults are a -6 dB threshold and 60 ms release.

A limiter controls peaks; it does not repair clipping already present in a
recording or replace setting a sensible playback level. Later mixer boosts can
raise the limited signal again, so check the final stream meter too.

See OBS's [Limiter Filter guide](https://obsproject.com/kb/limiter-filter).

This page is ready to reuse as the wiki's OBS audio setup page.
