"""Ordinary desktop windows for Hermes Overlay: Preferences and Keybindings.

They are normal toplevel windows (not layer surfaces) so they can be moved, take keyboard focus,
and record shortcuts. The question bar is hidden while one opens, because it holds the keyboard.
"""
from gi.repository import Gdk, GLib, Gtk

from overlay_settings import DEFAULTS, LIMITS
from register_kde_shortcuts import ACTIONS, ALT, CTRL, META, is_modifier_key, key_text, qt_from_gdk

_PERCENT = '%'
_PIXELS = 'px'


def _heading(text):
    label = Gtk.Label(xalign=0)
    label.set_markup(f'<b>{GLib.markup_escape_text(text)}</b>')
    label.set_margin_top(8)
    return label


def _close_on_escape(window, before=None):
    keys = Gtk.EventControllerKey()
    keys.set_propagation_phase(Gtk.PropagationPhase.BUBBLE)

    def pressed(_controller, keyval, _code, state):
        if keyval == Gdk.KEY_Escape and not state & Gtk.accelerator_get_default_mod_mask():
            if before is None or not before():
                window.close()
            return True
        return False
    keys.connect('key-pressed', pressed)
    window.add_controller(keys)


class PreferencesWindow(Gtk.Window):
    """Every overlay setting. Changes apply immediately and are saved."""
    ROWS = (
        ('Appearance', None, None),
        ('theme', 'Theme', 'theme'),
        ('text_opacity', 'Answer text opacity', _PERCENT),
        ('prompt_opacity', 'Prompt input area opacity', _PERCENT),
        ('button_opacity', 'Settings button opacity', _PERCENT),
        ('font_size', 'Answer text size', _PIXELS),
        ('prompt_font_size', 'Question bar text size', _PIXELS),
        ('scrollbar_width', 'Scroll bar width', _PIXELS),
        ('Size and position', None, None),
        ('width_percent', 'Answer width (largest, % of screen)', _PERCENT),
        ('height_percent', 'Answer height (largest, % of screen)', _PERCENT),
        ('prompt_width', 'Question bar width', _PIXELS),
        ('offset_x', 'Offset from the left edge', _PIXELS),
        ('offset_y', 'Offset from the bottom edge', _PIXELS),
        ('draggable', 'Drag the bar to reposition (grip on its left)', bool),
        ('Behaviour', None, None),
        ('keep_prompt_open', 'Keep the bar open and clickable after sending', bool),
        ('show_history', 'Show the chat history when opening the bar', bool),
    )

    def __init__(self, overlay):
        super().__init__(title='Hermes Overlay preferences', application=overlay.get_application())
        self.overlay = overlay
        self.controls = {}
        self._loading = False
        grid = Gtk.Grid(column_spacing=16, row_spacing=6)
        for side in ('start', 'end', 'top', 'bottom'):
            getattr(grid, f'set_margin_{side}')(14)
        row = 0
        for key, label, kind in self.ROWS:
            if label is None:
                grid.attach(_heading(key), 0, row, 2, 1)
                row += 1
                continue
            grid.attach(Gtk.Label(label=label, xalign=0, hexpand=True), 0, row, 1, 1)
            widget = self._control(key, kind)
            self.controls[key] = widget
            grid.attach(widget, 1, row, 1, 1)
            row += 1
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END, margin_top=10)
        reset = Gtk.Button(label='Reset to defaults')
        reset.connect('clicked', lambda _button: self._reset())
        close = Gtk.Button(label='Close')
        close.connect('clicked', lambda _button: self.close())
        buttons.append(reset)
        buttons.append(close)
        grid.attach(buttons, 0, row, 2, 1)
        self.reset_button = reset
        self.set_child(grid)
        _close_on_escape(self)
        self.refresh()

    def _control(self, key, kind):
        if kind == 'theme':
            widget = Gtk.DropDown.new_from_strings(['Light', 'Dark'])
            widget.connect('notify::selected', lambda w, _p: self._changed(key, ('light', 'dark')[w.get_selected()]))
        elif kind is bool:
            widget = Gtk.Switch(halign=Gtk.Align.END, valign=Gtk.Align.CENTER)
            widget.connect('notify::active', lambda w, _p: self._changed(key, w.get_active()))
        elif kind == _PERCENT:
            low, high = LIMITS[key]
            widget = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, 1)
            widget.set_size_request(180, -1)
            widget.set_draw_value(True)
            widget.set_value_pos(Gtk.PositionType.RIGHT)
            widget.set_digits(0)
            widget.set_format_value_func(lambda _scale, value: f'{value:.0f}%')
            widget.connect('value-changed', lambda w: self._changed(key, int(round(w.get_value()))))
        else:
            low, high = LIMITS[key]
            widget = Gtk.SpinButton.new_with_range(low, high, 1)
            widget.set_digits(0)
            widget.connect('value-changed', lambda w: self._changed(key, w.get_value_as_int()))
        widget.set_tooltip_text(f'Default: {DEFAULTS[key]}')
        return widget

    def _changed(self, key, value):
        if not self._loading:
            self.overlay.update_settings(**{key: value})

    def _reset(self):
        self.overlay.update_settings(**DEFAULTS)
        self.refresh()

    def refresh(self):
        """Show the current values (also after dragging the bar)."""
        self._loading = True
        try:
            for key, widget in self.controls.items():
                value = self.overlay.settings[key]
                if isinstance(widget, Gtk.DropDown):
                    widget.set_selected(1 if value == 'dark' else 0)
                elif isinstance(widget, Gtk.Switch):
                    widget.set_active(value)
                else:
                    widget.set_value(value)
        finally:
            self._loading = False


class KeybindingsWindow(Gtk.Window):
    """Record a custom global shortcut for each action, clear it, or go back to the default."""

    def __init__(self, overlay):
        super().__init__(title='Hermes Overlay keybindings', application=overlay.get_application())
        self.overlay = overlay
        self.recording = None
        self.record_buttons = {}
        self.clear_buttons = {}
        self.reset_buttons = {}
        grid = Gtk.Grid(column_spacing=8, row_spacing=6)
        for side in ('start', 'end', 'top', 'bottom'):
            getattr(grid, f'set_margin_{side}')(14)
        grid.attach(Gtk.Label(label='Click a shortcut, then press the new keys. Esc cancels, Backspace clears.',
                              xalign=0, wrap=True), 0, 0, 4, 1)
        for row, (name, label, *_rest) in enumerate(ACTIONS, start=1):
            grid.attach(Gtk.Label(label=label, xalign=0, hexpand=True), 0, row, 1, 1)
            record = Gtk.Button()
            record.set_size_request(170, -1)
            record.set_tooltip_text('Click, then press the new shortcut')
            record.connect('clicked', self._start, name)
            clear = Gtk.Button(icon_name='edit-clear-symbolic', tooltip_text='No shortcut')
            clear.connect('clicked', lambda _b, n=name: self._apply(n, 0))
            reset = Gtk.Button(icon_name='edit-undo-symbolic')
            reset.connect('clicked', lambda _b, n=name: self._apply(n, None))
            self.record_buttons[name], self.clear_buttons[name], self.reset_buttons[name] = record, clear, reset
            for column, widget in enumerate((record, clear, reset), start=1):
                grid.attach(widget, column, row, 1, 1)
        self.status = Gtk.Label(xalign=0, wrap=True, max_width_chars=60)
        self.status.set_margin_top(6)
        grid.attach(self.status, 0, len(ACTIONS) + 1, 4, 1)
        close = Gtk.Button(label='Close', halign=Gtk.Align.END)
        close.connect('clicked', lambda _button: self.close())
        grid.attach(close, 0, len(ACTIONS) + 2, 4, 1)
        self.set_child(grid)
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self._key)
        self.add_controller(keys)
        _close_on_escape(self)
        self.connect('close-request', lambda *_: self._stop() or False)
        self.refresh()

    @property
    def registration(self):
        return self.overlay.shortcuts

    def refresh(self):
        registration = self.registration
        for name, label, _text, default, _callback in ACTIONS:
            record = self.record_buttons[name]
            if self.recording == name:
                record.set_label('Press keys…')
            elif registration is None:
                record.set_label('Unavailable')
            else:
                record.set_label(key_text(registration.keys.get(name, 0)) or 'None')
            for button in (record, self.clear_buttons[name], self.reset_buttons[name]):
                button.set_sensitive(registration is not None)
            self.reset_buttons[name].set_tooltip_text(f'Back to the default ({key_text(default) or "none"})')
        if registration is None:
            self.status.set_label('Plasma global shortcuts are not available in this session. Bind '
                                  '“overlay‑cli ‑‑prompt” in your desktop’s shortcut settings instead.')
        elif registration.problems and not self.status.get_label():
            self.status.set_label(' '.join(registration.problems.values()))

    def _start(self, _button, name):
        if self.registration is None:
            return
        self._stop()
        self.recording = name
        self.registration.block(True)
        self.status.set_label('Press the new shortcut for “%s”.' % dict((a[0], a[1]) for a in ACTIONS)[name])
        self.refresh()

    def _stop(self):
        if self.recording is not None:
            self.recording = None
            if self.registration is not None:
                self.registration.block(False)
            self.refresh()

    def _key(self, _controller, keyval, keycode, state):
        if self.recording is None:
            return False
        if is_modifier_key(keyval):
            return True
        modifiers = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK |
                             Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.SHIFT_MASK)
        name = self.recording
        if keyval == Gdk.KEY_Escape and not modifiers:
            self._stop()
            self.status.set_label('Cancelled.')
            return True
        if keyval == Gdk.KEY_BackSpace and not modifiers:
            self._stop()
            self._apply(name, 0)
            return True
        code = qt_from_gdk(keyval, state, keycode, self.get_display())
        function_key = 0x01000030 <= (code & 0x01ffffff) <= 0x01000047
        if not code or not (code & (CTRL | ALT | META) or function_key):
            self.status.set_label('Use at least one of Ctrl, Alt or Meta with the key (or an F key).')
            return True
        self._stop()
        self._apply(name, code)
        return True

    def _apply(self, name, code):
        """code: Qt key, 0 = none, None = default."""
        registration = self.registration
        if registration is None:
            return
        self._stop()
        label = dict((a[0], a[1]) for a in ACTIONS)[name]
        problem = registration.reset(name) if code is None else registration.set_binding(name, code)
        if problem:
            self.status.set_label(problem)
        else:
            text = key_text(registration.keys.get(name, 0))
            self.status.set_label(f'“{label}” is now {text}.' if text else f'“{label}” has no shortcut.')
        self.refresh()
