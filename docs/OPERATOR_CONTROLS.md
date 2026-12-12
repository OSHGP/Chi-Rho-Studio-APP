# Operator controls and shortcuts

Chi Rho Studio is queue-first: selecting an item in the Service Queue does not normally take it live until the operator uses a take/show action.

Most operator shortcuts are editable under **Settings → Operator Controls → Keyboard Shortcuts**. The defaults below describe a fresh configuration.

## Queue and live-output defaults

| Action | Default |
|---|---|
| Take next queue item live | `Space` |
| Take selected queue item live | `Ctrl+Enter` |
| Select previous queue item without taking it live | `Ctrl+Up` |
| Select next queue item without taking it live | `Ctrl+Down` |
| Navigate active Bible/Hymn output backward | `Up` |
| Navigate active Bible/Hymn output backward | `Page Up` |
| Navigate active Bible/Hymn output forward | `Down` |
| Navigate active Bible/Hymn output forward | `Page Down` |
| Return to the planned starting verse / first hymn section | `Home` |
| Refresh current output | `Ctrl+R` |
| Return keyboard focus to Output / Presentation View | `Ctrl+Shift+P` |
| Open Presentation | `Ctrl+P` |
| Open Settings | `Ctrl+,` |

Keyboard focus matters for the plain navigation keys. When a text field or list owns the keys, use the focus action or click the Output/Presentation preview area before navigating live text.

## Fixed File shortcuts

These application commands are reserved rather than reassigned in the operator shortcut editor:

| Action | Shortcut |
|---|---|
| New → Empty Plan | `Ctrl+N` |
| New → Service Plan | `Ctrl+Shift+N` |
| Open Service Plan | `Ctrl+O` |
| Save Service Plan | `Ctrl+S` |
| Save Service Plan As | `Ctrl+Shift+S` |
| Exit | `Ctrl+Q` |

## Bible passage entry

In the default shortcut configuration, `Ctrl+F` opens the Bible tab and
focuses the **Passage** field. The field has separate shortcuts for adding and
showing a passage.

- plain `Enter` — **Add Next**
- `Shift+Enter` / `Shift+Return` — **Show** immediately without adding the passage to the Service Queue

The immediate Show path does not move the queue anchor.

## Function Buttons (F1–F12)

F1–F12 are unified Function Buttons. Each assignment can be **Not Assigned**, **Quick Action**, **OBS Scene**, or **Quick Recall**. Unassigned buttons stay hidden from the live Operator Controls.

### Quick Action

A Quick Action can control Presentation and/or OBS according to its configured action. It can be used for common output states without changing the normal Service Queue position.

### OBS Scene

An OBS Scene Function Button directly takes its configured OBS scene and transition. **Press Again** can be:

- **None** — stay on the configured OBS scene
- **Return to Queue** — return to the current CRS queue output
- **Take Next Item** — take the next Service Queue item

Moving through multiple OBS Scene Function Buttons does not move the CRS queue anchor.

### Quick Recall

Quick Recall temporarily recalls the marked **Opening Passage** or a configured Media item. **On Exit** can be **Return to Queue** or **Take Next Item**.

## Presentation and OBS ownership

Preview and Presentation switch content immediately. Configured Fade/Swipe/Slide transitions belong to OBS browser output only.

Native Video audio ownership is also deliberate:

- operator Preview — muted
- Presentation — CRS local audio
- OBS — browser-output audio

The main-window Quick Volume controls adjust Presentation audio temporarily and do not rewrite the queued Media settings.
