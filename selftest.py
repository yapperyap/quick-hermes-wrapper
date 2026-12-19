#!/usr/bin/python3
"""Check that the overlay's runtime works end to end; prints JSON, exits 1 on a hard failure."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main():
    report = {'python': sys.version.split()[0], 'appdir': os.environ.get('HERMES_OVERLAY_APPDIR', '')}
    problems = []
    try:
        import gi
        gi.require_version('Gtk', '4.0')
        gi.require_version('Gtk4LayerShell', '1.0')
        gi.require_version('Rsvg', '2.0')
        from gi.repository import Gtk, Gtk4LayerShell, Rsvg  # noqa: F401
        import dbus_next  # noqa: F401
        import sqlite3  # noqa: F401  (Hermes session list)
        import overlay_windows, hermes_sessions, overlay_settings  # noqa: F401,E401
        report['gtk'] = f'{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}'
        report['layer_shell'] = '.'.join(map(str, (Gtk4LayerShell.get_major_version(),
                                                    Gtk4LayerShell.get_minor_version(),
                                                    Gtk4LayerShell.get_micro_version())))
    except Exception as error:  # report every import problem as data
        problems.append(f'imports: {error}')
        print(json.dumps({**report, 'ok': False, 'problems': problems}, indent=2))
        return 1

    from math_render import render_text, _node
    report['node'] = _node()
    try:
        plain = render_text('x', 14, 300, True).get_height()
        fraction = render_text(r'$\frac{a}{b}$', 14, 300, True).get_height()
        report['math'] = 'ok' if fraction > plain else f'fraction not taller ({fraction} <= {plain})'
        if fraction <= plain:
            problems.append('math rendering')
    except Exception as error:
        report['math'] = str(error)
        problems.append(f'math: {error}')

    from hermes_query import _hermes_environment
    hermes, _env = _hermes_environment()
    found = os.access(hermes, os.X_OK)
    report['hermes_cli'] = hermes if found else 'not found on PATH (the overlay opens, but cannot answer)'

    if os.environ.get('WAYLAND_DISPLAY'):
        if Gtk.init_check():
            report['wayland_layer_shell'] = bool(Gtk4LayerShell.is_supported())
            if not report['wayland_layer_shell']:
                problems.append('compositor lacks wlr-layer-shell (KDE Plasma and wlroots compositors have it)')
            from gi.repository import Gdk
            theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
            from overlay import new_chat_icon
            report['new_chat_icon'] = new_chat_icon(Gdk.Display.get_default())
            report['icons'] = all(theme.has_icon(name) for name in
                                  ('document-edit-symbolic', 'edit-delete-symbolic', 'emblem-system-symbolic'))
        else:
            problems.append('could not connect to the Wayland display')
    else:
        report['wayland_layer_shell'] = 'skipped (no WAYLAND_DISPLAY)'

    report['ok'] = not problems
    report['problems'] = problems
    print(json.dumps(report, indent=2))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
