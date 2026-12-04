# Rama Shell V5

A themed desktop shell for PySide6 apps — **V5 is the new chrome and the
canonical package** (upgraded from `rama_shell_v4`).

## Layout

```
rama_shell_v5/
├── rama_shell_v5.py     # THE SHELL — frameless 3-pane chrome (QPainter)
├── __init__.py          # public API: AppShell, run, prefs, themes, widgets
├── core/                # prefs, themes, colors, fonts, filters, runtime
├── settings/            # SettingsPage + declarative fields
├── widgets/             # nav, selects, font picker, steppers, icons
├── design_systems/      # material + fluent component kits
├── services/            # actions, palette, log viewer, notifications,
│                        # plugins, profiles, theme editor, tray
├── style/               # UIStyle (QSS engine) + design tokens
├── _demo.py             # demo application (v4 showcase)
└── _demo_components.py  # demo building blocks
```

## The V5 shell

`rama_shell_v5.py` is a standalone frameless app that **replaces the v4
chrome**: rounded window + body card, top rail with sliding pill, retractable
left drawer (Pinned/Recents) and right panel, draggable dividers, floating
panel toggle, native macOS shortcuts, and live light/dark theming.

It merges the whole v4 library: `Prefs`, `UIStyle`, all themes, the
`SettingsPage` (independent window), `SectionedNav`, widgets, and services —
with per-window runtime binding identical to `AppShell`.

Run it:

```bash
pip install PySide6
python rama_shell_v5.py
```

## Library usage (unchanged API)

```python
from rama_shell_v5 import Toggle, Number, Choice, SettingsPage
```

`python -m rama_shell_v5` launches the V5 shell directly.
