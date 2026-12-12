# Single Color DLC

The built-in Single Color remains available. The separate `oshgp.single_color` package uses the existing script-free HTML/CSS renderer and `color` capability. Its existing Details controls select Use Theme or Custom Color, with independent names/colors for installed copies.

## Drawing contract

The host already computes `--crs-single-color` from the active state's Theme/custom color. `workerDrawingAppearance` now adds its resolved #RRGGBB value as `colors.singleColor`, falling back to the Theme background when necessary. The confined HTML/CSS bridge validates that value and sets `--crs-single-color` and its RGB companion. The Theme palette remains unchanged. The package stylesheet fills `#backgroundHost` with that drawing color. The official-variable list recognizes the CSS hook.

This adds a bounded drawing input, not package JavaScript or a new API. Existing origin/source validation stays in place. No CEF helper rebuild, new locale string, native-renderer exception or worker-script permission is required. Existing Canvas workers continue to receive their existing allowlisted palette; this package uses HTML/CSS.

## Validation and acceptance

The companion bundle supplies a source folder, native archive and local verification script. Verification uses the current real TemplateManager installer, named-copy API, saved color defaults and reload behavior, the confined HTML/CSS snapshot validator and a Node bridge check. Actual-machine colors, Theme/Custom switching, Preview/OBS/Presentation, Service Plan/Guest behavior and Admin publication/download checks remain to be accepted. Prior copy/update checks remain accepted.

Prepare the source folder/native archive in Admin Backgrounds & Cards using the patched CRS checkout for validation. Review author/license/description and source files, then validate and send to Loading Dock. Publish through Shipping after local acceptance. Do not claim publication from preparation alone.
