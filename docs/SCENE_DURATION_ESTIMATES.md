# CRS HTML visual duration estimates

Media Details shows a package-provided estimate beside Restart when a package declares `"duration_estimate": true`. It is advisory visual timing, not an audio length, countdown, playback command or guarantee. Unsupported packages have no duration label. A package may omit the field or set it to false.

- `Estimate: ~mm:ss` is a finite visual run.
- `Cycle: ~mm:ss` is one repeating visual cycle, not an overall end time.
- `Static` means no timed visual run for the current content/motion settings.
- `No fixed end` means the content remains visible indefinitely.

Hours appear when needed. Positive fractional seconds round up. Values must be finite numbers from 0 through 86,400 seconds. Open/static reports require zero. All labels are native translated plain text.

## Optional package feedback protocol

A supporting Settings preview sends the active package iframe:

```json
{"type":"chi-rho-duration-request","request":"opaque-request-id","href":"the-exact-document-URL"}
```

The package verifies `event.source === parent` and that `href === location.href`. It replies to that parent using the supplied request ID:

```json
{"type":"chi-rho-duration-estimate","request":"opaque-request-id","kind":"finite","seconds":30}
```

`kind` is finite, cycle, static or open. Use a fresh request's current content and keep replies bounded and event-driven. The supplied duration-estimate.js helper deduplicates equal replies. Recompute when relevant text/settings/font/layout change. A request for timing does not reapply controls or restart animation, allowing baked documents to report their own baked settings too.

The renderer accepts only the current Media iframe's reply, matching its active request and current Settings revision. It forwards numeric/status data to the existing local Settings service with the private preview token. The package does not receive that token. The service validates token, revision, capability, increasing report sequence, kind and finite/bounded time. It stores only the latest report for that preview and clears it on new state, channel close and server shutdown.

Only Settings previews request/forward these reports. Live Preview, OBS and Presentation do not request reports, and the values do not enter saved settings, service plans or transport state. Existing package-only resource policy is unchanged. Reports are authored advisory data, not trusted safety measurements.
