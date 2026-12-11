# Output and OBS

[Contents](README.md)

## Set up the room display

1. Choose **Output > Open Presentation Window**.
2. Move the Presentation window to the audience display. Use the fullscreen
   button by the Presentation control or the default `Ctrl+Shift+F`.
3. Rehearse a Bible item and a video. Confirm that text fits the screen and
   that the audience audio level is appropriate.

The operator Preview is always muted. Presentation and OBS can have separate
playback volumes. Check their output independently.

## Set up OBS Browser Source

1. Use **Copy Output URL** beside the **Output URL** in the CRS header.
2. In OBS, add or select a **Browser** source in the intended scene and paste
   the copied URL. Set its size to match the scene and confirm it is visible.
3. Take a queue item in CRS and check it on the OBS canvas. Test a video with
   sound and check the OBS mixer before going live.

The Output URL serves the CRS browser output locally. OBS must be configured
to stream or record. If you also want CRS to switch OBS scenes, configure
the connection under **Settings > Integrations > OBS Studio**. Browser
output can operate with that integration disabled.

## Control live output

- **Show Idle** displays the configured Idle screen while preserving the
  queue position.
- **Blank Text** hides the current text. Use the control again to restore it.
- **Transparent Blank** makes the browser output transparent so OBS can
  reveal what is behind it. Test this with the intended scene.

If the OBS view is stale, confirm its URL and scene first. Then, if needed,
use **Refresh cache of current page** in the OBS Browser Source properties.
Refreshing may briefly interrupt output.

Related topics: [Service Queue](SERVICE_QUEUE.md) and
[Troubleshooting](TROUBLESHOOTING.md).

[Online Wiki](https://github.com/OSHGP/Chi-Rho-Studio-APP/wiki) for
projector setup, OBS screenshots and audio examples.
