"""User preferences for Hermes Overlay and where its files lives.

By default everything is stored in ./data next to the project folder, so
the whole project is contained and portable. Set HERMES_OVERLAY_DATA_DIR
to override the data folder, or pass --home-data to start.sh to use the
normal per-user XDG folders instead. When running from an AppImage
(HERMES_OVERLAY_APPDIR is set), XDG dirs are used because the bundle is
read-only.
"""
import json
import logging
import os
from pathlib import Path

try:
    from gi.repository import Gio, GLib
    _HAS_GIO = True
except ImportError:
    _HAS_GIO = False

DEFAULTS = {
    'theme': 'light',             # light | dark
    'text_opacity': 32,           # % of the answer text; meant to be nearly invisible
    'prompt_opacity': 70,         # % of the prompt input area background
    'button_opacity': 100,        # % of the settings and control buttons
    'font_size': 14,              # answer text, px
    'prompt_font_size': 13,       # question bar text, px
    'scrollbar_width': 16,        # px; also the width of the clickable scroll strip
    'width_percent': 20,          # largest answer width, % of the screen
    'height_percent': 30,         # largest answer height, % of the screen
    'prompt_width': 420,          # question bar width, px
    'offset_x': 12,               # distance from the left screen edge, px
    'offset_y': 12,               # distance from the bottom screen edge, px
    'draggable': False,           # show a grip on the bar that moves the overlay
    'keep_prompt_open': False,    # after sending, keep the bar open and clickable
    'show_history': True,         # Meta+Shift+B shows the chat's earlier turns
}
LIMITS = {
    'text_opacity': (5, 100), 'prompt_opacity': (0, 100), 'button_opacity': (0, 100),
    'font_size': (8, 48), 'prompt_font_size': (8, 32),
    'scrollbar_width': (6, 48), 'width_percent': (5, 100), 'height_percent': (5, 100),
    'prompt_width': (200, 2000), 'offset_x': (0, 8000), 'offset_y': (0, 8000),
}
CHOICES = {'theme': ('light', 'dark')}


def _project_root():
    """The directory that contains this file (the project checkout)."""
    return Path(__file__).resolve().parent


def _base(kind):
    portable = os.environ.get('HERMES_OVERLAY_DATA_DIR')
    if portable:
        return Path(portable) / kind
    # Running from an AppImage: the bundle is read-only, use XDG dirs.
    if os.environ.get('HERMES_OVERLAY_APPDIR'):
        if _HAS_GIO:
            root = GLib.get_user_config_dir() if kind == 'config' else GLib.get_user_state_dir()
        else:
            root = os.path.expanduser('~/.config' if kind == 'config' else '~/.local/state')
        return Path(root) / 'hermes-overlay'
    # Default: keep everything contained in ./data next to the project.
    return _project_root() / 'data' / kind


def config_dir():
    return _base('config')


def state_dir():
    return _base('state')


def settings_path():
    return config_dir() / 'appearance.json'


def clean(key, value):
    """Return a valid value for key, or None if value cannot be used."""
    if key in CHOICES:
        return value if value in CHOICES[key] else None
    default = DEFAULTS.get(key)
    if isinstance(default, bool):
        return value if isinstance(value, bool) else None
    if key in LIMITS:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        low, high = LIMITS[key]
        return int(round(min(high, max(low, value))))
    return None


def load_settings():
    settings = dict(DEFAULTS)
    try:
        saved = json.loads(settings_path().read_text())
    except (OSError, ValueError):
        return settings
    if isinstance(saved, dict):
        for key in DEFAULTS:
            value = clean(key, saved.get(key))
            if value is not None:
                settings[key] = value
    return settings


def save_settings(settings):
    path = settings_path()
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        data = json.dumps({key: settings[key] for key in DEFAULTS}, indent=1).encode()
        if _HAS_GIO:
            Gio.File.new_for_path(str(path)).replace_contents(
                data, None, False, Gio.FileCreateFlags.PRIVATE, None,
            )
        else:
            # Atomic write without GLib
            tmp = path.with_suffix(path.suffix + '.tmp')
            tmp.write_bytes(data)
            os.replace(tmp, path)
        os.chmod(path, 0o600)
    except (OSError, ValueError) as error:
        logging.warning('Could not save overlay settings: %s', error)
