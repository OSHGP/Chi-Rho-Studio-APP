# Chi Rho Studio — Language / Translation Notes

These notes are for translators and anyone adding user-facing text to Chi Rho Studio.

The operator interface is intentionally compact. A translation can be grammatically correct and still be unsuitable if it makes a button, selector, or narrow operator pane grow or truncate.

## Core rule

**Translate the action, not every English word.**

For compact controls, prefer a short visible label and put the full explanation in a tooltip or nearby help text.

Examples:

- `Manage Hymns…` may become simply `Hymns…` when the button clearly opens hymn management.
- `Reset Order` may become simply `Reset` when the tooltip explains exactly what is reset.
- `Save these settings as defaults for this media` should be a short action such as `Save as Defaults`; the surrounding section already supplies the context.

## Character limits

These are **translation targets for visible text**, not a substitute for rendered-width testing. Spaces, punctuation, and the ellipsis character (`…`) count toward the total.

| Control type | Preferred maximum | Review if longer than | Notes |
| --- | ---: | ---: | --- |
| Tiny action / badge | 8 characters | 10 | Examples: Show, None, Mute |
| Compact stacked button | 12 characters | 14 | Hymn Order buttons; currently about 112 logical px |
| Inline / Manage button | 14 characters | 18 | Buttons beside a selector or list footer |
| Standard action button | 20 characters | 24 | Ordinary dialog/settings actions |
| Wide row action | 24 characters | 32 | Full-width or nearly full-width action rows |
| Narrow combo/dropdown choice | 20 characters | 28 | Prefer short nouns or verb phrases |
| Form label / checkbox | 28 characters | 36 | Move explanation to tooltip/help text when possible |
| Group/section title | 32 characters | 44 | Titles may wrap only when the page is designed for it |
| Tooltip / explanatory note | No fixed limit | — | Use natural sentences; wrapping is expected |

If a faithful translation cannot fit the preferred maximum, shorten the visible wording rather than abbreviating it into something obscure. Use the tooltip or explanatory note for the exact behavior.

## High-risk Chi Rho controls

These controls live in narrow front-end areas and should stay especially short.

| Translation key | Maximum | English reference |
| --- | ---: | --- |
| `bible.live` | 8 | `Show` |
| `bible.manage_bibles` | 14 | `Manage Bibles…` |
| `hymns.manage_library` | 14 | `Manage Hymns…` |
| `hymns.move_up` | 12 | `Move Up` |
| `hymns.move_down` | 12 | `Move Down` |
| `hymns.repeat_section` | 12 | `Repeat` |
| `hymns.reload_original` | 12 | `Reset Order` |
| `hymns.select_all` | 12 | `Check All` |
| `hymns.clear_all` | 12 | `Uncheck All` |
| `media.manage_library` | 14 | `Manage Media…` |
| `media.save_queue_settings_as_defaults` | 24 | `Save as Defaults` |
| `settings.presentation.open_output` | 14 | `Output…` |
| `settings.presentation.open_appearance` | 14 | `Appearance…` |

Function Button dropdown choices and other operator actions should normally stay at **18 characters or fewer** where a shorter equivalent is available.

### Product wording vs technical capability names

Operator-facing wording may be friendlier than the internal/package capability name. For example, the UI displays **Gentle Motion** while the existing technical setting/capability remains `reduced_motion`. Do not rename stable saved fields, package capabilities, or internal identifiers merely to match translated UI wording.

## Built-in content names vs creator-owned names

Background, Card, and Theme names follow a strict ownership rule:

- **Chi Rho Studio built-ins are UI text.** Their visible names and built-in descriptions should be localized through the language catalog.
- **Built-in IDs never change with language.** Saved settings and Service Plans continue to store canonical IDs such as `single_color`, `soft_glass`, or `sanctuary`.
- **Imported or user-created names belong to the creator.** Display the name exactly as supplied in the package/theme; do not translate, transliterate, shorten, or rewrite it.
- **Imported descriptions are creator-owned too.** Do not machine-translate or silently replace package metadata.
- **A user-renamed built-in Theme becomes user-owned by name.** Preserve that explicit name instead of replacing it with the localized built-in label.

Current built-in names shown in narrow selectors should follow the same compact-text targets as other combo choices. Creator-owned imported names are exempt from translation character targets: if a creator chooses a long name, preserve it and let the UI provide normal tooltip/elision behavior rather than altering the name.

The same ownership rule applies to **Card Image** and **Background Image** library entries. Image titles and author/creator metadata are shown exactly as supplied/imported; only CRS-owned labels such as `Card Image`, `Background Image`, `Filter`, `Random`, and `Enable` are translated.

Library **Keywords** are also user/creator-owned metadata. Do not translate the
actual keyword values a creator or operator enters. Translate only CRS-owned UI
labels such as `Filter Keyword`, `Keywords`, `Select All`, `Enabled only`, and
the type-filter choices.

This separation is intentional: localization changes only what the operator *sees* for stock Chi Rho Studio content; it must never change the stable saved identifier or an imported creator's metadata.

## Width is still the final authority

Character count is a translator guardrail. It is not a geometry measurement.

Different scripts, fonts, DPI settings, and Qt styles give the same number of characters different rendered widths. Chi Rho Studio therefore still uses rendered logical-pixel width for compact controls where a hard UI budget is required.

When reviewing a language pack:

1. Check the character targets above first.
2. Run the language in Chi Rho Studio at the normal minimum/small operator-window size.
3. Look for clipped text, `…` elision, controls pushing neighboring fields, or unexpected horizontal growth.
4. Prefer shorter wording before changing layout geometry.
5. Use tooltips/help text to preserve details removed from the visible label.

Russian is intentionally useful as a Cyrillic/long-label stress test during development.

## Translation rules

- Preserve JSON keys exactly.
- Preserve placeholders exactly, including braces, for example `{reference}`, `{title}`, and `{count}`.
- Keep user-owned names unchanged: OBS scene names, Media titles, Function Button labels, Bible/version names, file paths, and URLs are not translated.
- Prefer ordinary, clear words over formal or administrative phrases when both mean the same thing.
- Prefer short nouns for buttons that open a clearly named library or management screen.
- Prefer short verbs for immediate actions.
- Do not repeat context already visible in the group title, row label, or surrounding panel.
- Use the single Unicode ellipsis character `…` for actions that open another window/dialog when the English key does so.

## Russian compact examples

The following are intentional compact UI translations, not literal word-for-word translations:

| English | Compact Russian |
| --- | --- |
| Manage Bibles… | `Библии…` |
| Manage Hymns… | `Гимны…` |
| Manage Media… | `Медиатека…` |
| Reset Order | `Сбросить` |
| Uncheck All | `Снять всё` |
| Save as Defaults | `Сохранить по умолчанию` |
| Output… | `Вывод…` |
| Appearance… | `Оформление…` |

The surrounding UI and tooltips provide the omitted detail.

### Background motion terms

Use **Travel** consistently for the optional Background control that means
**motion distance before repeating/resetting**. Do not translate it as duration
or animation time. **Speed** remains how fast the motion moves. Keep the visible
Travel label compact; the English form is **Travel — Short to Long**.

Background settings are grouped as **Background / Motion / Text**. Keep these
section names short. The visible dimming action is **Dim behind text** rather
than the longer “Automatically dim behind text”; its Russian compact form is
**Затемнять за текстом**. The surrounding **Text** section already supplies the
context, so translations should not add unnecessary explanatory words.

