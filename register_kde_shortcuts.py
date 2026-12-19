"""Register and receive Plasma shortcuts via KGlobalAccel on the session bus.

Custom keys from the Keybindings window are saved in <config>/shortcuts.json as Qt key codes
(0 = no shortcut). Anything not listed there uses the default from ACTIONS.
"""
import json
import logging
import os

from gi.repository import Gdk, Gio, GLib

from overlay_settings import config_dir

SERVICE = 'org.kde.kglobalaccel'
MANAGER = 'org.kde.KGlobalAccel'
COMPONENT_IFACE = SERVICE + '.Component'
COMPONENT = 'com.github.ScreenOverlayGTK'
FRIENDLY = 'Hermes Overlay'
META = 0x10000000
SHIFT = 0x02000000
CTRL = 0x04000000
ALT = 0x08000000
MODIFIERS = CTRL | ALT | META | SHIFT
SET_PRESENT = 2
NO_AUTOLOAD = 4
ACTIONS = (
    ('prompt', 'Ask Hermes', 'Meta+Shift+B', META | SHIFT | ord('B'), 'toggle_prompt'),
    ('prompt-clean', 'Ask Hermes without showing the chat', 'Ctrl+Meta+Shift+B',
     CTRL | META | SHIFT | ord('B'), 'toggle_prompt_clean'),
    ('show', 'Show last answer', 'Meta+J', META | ord('J'), 'show_overlay'),
    ('hide', 'Hide overlay', 'Meta+K', META | ord('K'), 'hide_overlay'),
    ('preferences', 'Open overlay preferences', '', 0, 'open_preferences'),
    ('quit', 'Quit Hermes Overlay', '', 0, 'quit_app'),
)
DISMISS = ('dismiss', 'Dismiss visible overlay', 'Escape', 0x01000000, 'dismiss_overlay')

_SPECIAL = {
    'Escape': (0x01000000, 'Esc'), 'Tab': (0x01000001, 'Tab'), 'ISO_Left_Tab': (0x01000001, 'Tab'),
    'BackSpace': (0x01000003, 'Backspace'), 'Return': (0x01000004, 'Return'),
    'KP_Enter': (0x01000005, 'Enter'), 'Insert': (0x01000006, 'Ins'), 'Delete': (0x01000007, 'Del'),
    'Pause': (0x01000008, 'Pause'), 'Print': (0x01000009, 'Print'), 'Home': (0x01000010, 'Home'),
    'End': (0x01000011, 'End'), 'Left': (0x01000012, 'Left'), 'Up': (0x01000013, 'Up'),
    'Right': (0x01000014, 'Right'), 'Down': (0x01000015, 'Down'), 'Page_Up': (0x01000016, 'PgUp'),
    'Page_Down': (0x01000017, 'PgDown'), 'Menu': (0x01000055, 'Menu'), 'space': (0x20, 'Space'),
}
_SPECIAL.update({f'F{n}': (0x01000030 + n - 1, f'F{n}') for n in range(1, 25)})
_NAMES = {code: name for code, name in _SPECIAL.values()}
_MODIFIER_KEYS = {'Shift_L', 'Shift_R', 'Control_L', 'Control_R', 'Alt_L', 'Alt_R', 'Meta_L', 'Meta_R',
                  'Super_L', 'Super_R', 'Hyper_L', 'Hyper_R', 'ISO_Level3_Shift', 'Caps_Lock', 'Num_Lock'}


def key_text(code):
    """Qt key code -> 'Ctrl+Meta+Shift+B'; '' for none."""
    if not code:
        return ''
    parts = [name for mask, name in ((CTRL, 'Ctrl'), (ALT, 'Alt'), (META, 'Meta'), (SHIFT, 'Shift')) if code & mask]
    key = code & ~MODIFIERS
    parts.append(_NAMES.get(key) or (chr(key) if 0x20 < key < 0x110000 else f'0x{key:x}'))
    return '+'.join(parts)


def is_modifier_key(keyval):
    return (Gdk.keyval_name(keyval) or '') in _MODIFIER_KEYS


def qt_from_gdk(keyval, state, keycode=0, display=None):
    """Qt key code for a GDK key press, or 0 if it is only a modifier or cannot be bound."""
    if is_modifier_key(keyval):
        return 0
    base = keyval
    if display is not None and keycode:
        ok, unshifted, *_ = display.translate_key(keycode, 0, 0)
        if ok:
            base = unshifted
    name = Gdk.keyval_name(base) or ''
    if name in _SPECIAL:
        key = _SPECIAL[name][0]
    else:
        char = Gdk.keyval_to_unicode(Gdk.keyval_to_upper(base))
        if not char or char <= 0x20:
            return 0
        key = char
    modifiers = 0
    if state & Gdk.ModifierType.CONTROL_MASK:
        modifiers |= CTRL
    if state & Gdk.ModifierType.ALT_MASK:
        modifiers |= ALT
    if state & Gdk.ModifierType.SUPER_MASK:
        modifiers |= META
    if state & Gdk.ModifierType.SHIFT_MASK:
        modifiers |= SHIFT
    return key | modifiers


def shortcuts_path():
    return config_dir() / 'shortcuts.json'


def load_overrides():
    try:
        saved = json.loads(shortcuts_path().read_text())
    except (OSError, ValueError):
        return {}
    names = {spec[0] for spec in ACTIONS}
    return {name: code for name, code in saved.items() if name in names and isinstance(code, int)
            and not isinstance(code, bool) and code >= 0} if isinstance(saved, dict) else {}


def save_overrides(overrides):
    path = shortcuts_path()
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        Gio.File.new_for_path(str(path)).replace_contents(
            json.dumps(overrides, indent=1).encode(), None, False, Gio.FileCreateFlags.PRIVATE, None)
        os.chmod(path, 0o600)
    except (OSError, GLib.Error) as error:
        logging.warning('Could not save overlay shortcuts: %s', error)


class ShortcutRegistration:
    def __init__(self, connection, window):
        self.connection = connection
        self.window = window
        self.active = {}
        self.keys = {}          # action -> assigned Qt key (0 = none)
        self.problems = {}      # action -> why its key could not be assigned
        self.overrides = load_overrides()
        self.subscription = 0
        self.visibility_handler = 0

    def call(self, name, signature, args):
        return self.connection.call_sync(
            SERVICE, '/kglobalaccel', MANAGER, name, GLib.Variant(signature, args) if signature else None,
            None, Gio.DBusCallFlags.NO_AUTO_START, 1500, None,
        ).unpack()

    @staticmethod
    def spec(name):
        return next(spec for spec in (*ACTIONS, DISMISS) if spec[0] == name)

    @staticmethod
    def default(name):
        return ShortcutRegistration.spec(name)[3]

    def wanted(self, name):
        return self.overrides.get(name, self.default(name))

    def owner(self, key):
        """Friendly description of who already uses key, or ''."""
        try:
            infos, = self.call('globalShortcutsByKey', '((ai)i)', ([key, 0, 0, 0], 0))
        except GLib.Error:
            return ''
        for info in infos:
            if info[2] != COMPONENT:
                return f'{info[5]} ({info[3]})' if info[3] else info[5]
        return ''

    def _assign(self, name, key):
        """Give action name exactly key (0 = none). Returns '' or the reason it failed."""
        _, label, _, _, _ = self.spec(name)
        action = [COMPONENT, name, FRIENDLY, label]
        sequence = [([key, 0, 0, 0],)] if key else []
        if key:
            mine = next((other for other, code in self.keys.items() if code == key and other != name), None)
            if mine:
                return f'{key_text(key)} is already used by “{self.spec(mine)[1]}”.'
            available, = self.call('globalShortcutAvailable', '((ai)s)', (sequence[0], COMPONENT))
            if not available:
                saved, = self.call('shortcutKeys', '(as)', (action,))
                # Plasma reports our own persisted shortcut as unavailable too.
                if sequence[0] not in saved:
                    who = self.owner(key)
                    return f'{key_text(key)} is already used' + (f' by {who}.' if who else ' in Plasma.')
        self.call('doRegister', '(as)', (action,))
        keys, = self.call('setShortcutKeys', '(asa(ai)u)', (action, sequence, SET_PRESENT | NO_AUTOLOAD))
        self.active[name] = action
        if key and sequence[0] not in keys:
            self.keys[name] = 0
            return f'Plasma did not accept {key_text(key)}.'
        self.keys[name] = key
        return ''

    def _register_action(self, spec):
        name = spec[0]
        problem = self._assign(name, self.wanted(name))
        if problem:
            self.problems[name] = problem
            logging.warning('%s Left that shortcut unchanged.', problem)
        else:
            self.problems.pop(name, None)

    def set_binding(self, name, key):
        """Record a custom key for an action (0 clears it). Returns '' on success, else the reason."""
        problem = self._assign(name, key)
        if problem:
            return problem
        self.problems.pop(name, None)
        if key == self.default(name):
            self.overrides.pop(name, None)
        else:
            self.overrides[name] = key
        save_overrides(self.overrides)
        return ''

    def reset(self, name):
        return self.set_binding(name, self.default(name))

    def block(self, blocked):
        """While recording, stop Plasma from acting on shortcuts so the keys reach our window."""
        try:
            self.call('blockGlobalShortcuts', '(b)', (bool(blocked),))
        except GLib.Error as error:
            logging.warning('Could not pause Plasma shortcuts: %s', error.message)

    def start(self):
        callbacks = {name: callback for name, _, _, _, callback in (*ACTIONS, DISMISS)}
        # Release a scoped Escape binding left behind by a previous abrupt exit.
        self.call('unregister', '(ss)', (COMPONENT, DISMISS[0]))
        for spec in ACTIONS:
            self._register_action(spec)
        self.visibility_handler = self.window.connect('notify::dismiss-shortcut-needed', self._sync_dismiss)
        self._sync_dismiss()
        path, = self.call('getComponent', '(s)', (COMPONENT,))
        if path != '/':
            self.subscription = self.connection.signal_subscribe(
                SERVICE, None, 'globalShortcutPressed', path, COMPONENT,
                Gio.DBusSignalFlags.NONE, self.pressed, callbacks,
            )
        return self

    def _sync_dismiss(self, *_):
        name = DISMISS[0]
        try:
            if self.window.props.dismiss_shortcut_needed:
                if name not in self.active:
                    self._register_action(DISMISS)
            elif name in self.active:
                self.call('unregister', '(ss)', (COMPONENT, name))
                self.active.pop(name, None)
                self.keys.pop(name, None)
        except GLib.Error as error:
            logging.warning('Could not update scoped Escape shortcut: %s', error.message)

    def pressed(self, _bus, _sender, _path, interface, _signal, parameters, callbacks):
        if interface not in (COMPONENT_IFACE, MANAGER + '.Component') or parameters.get_type_string() != '(ssx)':
            return
        component, action, _timestamp = parameters.unpack()
        if component == COMPONENT and action in self.active and self.keys.get(action):
            getattr(self.window, callbacks[action])()

    def close(self):
        if self.visibility_handler:
            self.window.disconnect(self.visibility_handler)
            self.visibility_handler = 0
        if self.subscription:
            self.connection.signal_unsubscribe(self.subscription)
            self.subscription = 0
        for name, action in self.active.items():
            try:
                if name == DISMISS[0]:
                    self.call('unregister', '(ss)', (COMPONENT, name))
                else:
                    self.call('setInactive', '(as)', (action,))
            except GLib.Error:
                pass  # Plasma can exit first at logout.
        self.active.clear()


def register_shortcuts(connection, window):
    registration = ShortcutRegistration(connection, window)
    try:
        return registration.start()
    except GLib.Error:
        registration.close()
        raise
