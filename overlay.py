#!/usr/bin/env python3
"""Bottom-left, click-through GTK layer surfaces for Hermes on KDE Wayland."""

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Pango', '1.0')
gi.require_version('Gtk4LayerShell', '1.0')
from gi.repository import Gtk, Gdk, Gtk4LayerShell as GtkLayerShell, GLib, Gio, GObject, Pango
import math
from pathlib import Path
import signal
import sys
import os
import time
import cairo
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from math_render import RecordedAnswer, render_text
from hermes_query import ask, load_catalog
from hermes_sessions import list_sessions as list_hermes_sessions, session_turns as hermes_session_turns
from chat_sessions import SessionStore
from overlay_settings import DEFAULTS, clean, load_settings, save_settings, state_dir
from register_kde_shortcuts import register_shortcuts

_RENDER_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix='overlay-math')
_QUERY_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix='overlay-hermes')
_CATALOG_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix='overlay-catalog')
_SESSIONS_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix='overlay-sessions')
GUTTER = DEFAULTS['scrollbar_width']          # default scroll strip width
ANSWER_FONT_SIZE = DEFAULTS['font_size']      # default answer text size
QUERY_HISTORY_LIMIT = 500
QUESTION_LENGTH_LIMIT = 4000
DEFAULT_TEXT_OPACITY = DEFAULTS['text_opacity']
MIN_TEXT_OPACITY = 5
SETTINGS_WIDTH = 600                          # the two-row settings strip
POPUP_WIDTH = 340                             # dropdown lists scroll sideways beyond this
BAR_GAP = 4


def _render_with_anchor(text, anchor, width, size=ANSWER_FONT_SIZE):
    """Render the answer; return it with the scroll offset where the anchor (last turn) begins."""
    surface = render_text(text, size, width, True)
    if not anchor or anchor == text:
        return surface, 0
    tail = render_text(anchor, size, width, True)
    return surface, max(0, surface.get_height() - tail.get_height())


NEW_CHAT_ICON = 'chat-message-new-symbolic'


def new_chat_icon(display):
    """A chat bubble with a plus. Breeze lacks it, so borrow Adwaita's symbolic icon."""
    theme = Gtk.IconTheme.get_for_display(display)
    if not theme.has_icon(NEW_CHAT_ICON):
        data_dirs = os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'
        for base in data_dirs.split(':'):
            actions = os.path.join(base, 'icons/Adwaita/symbolic/actions')
            if os.path.isfile(f'{actions}/{NEW_CHAT_ICON}.svg'):
                theme.add_search_path(actions)
                break
    return NEW_CHAT_ICON if theme.has_icon(NEW_CHAT_ICON) else 'list-add-symbolic'


def _age(timestamp):
    if not timestamp:
        return ''
    seconds = max(0, time.time() - timestamp)
    for unit, size in (('d', 86400), ('h', 3600), ('m', 60)):
        if seconds >= size:
            return f'{int(seconds // size)}{unit} ago'
    return 'just now'


def _descendants(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from _descendants(child)
        child = child.get_next_sibling()


# Fix for gtk4-layer-shell linking issue.
# Respect HERMES_OVERLAY_LAYER_SHELL if set; otherwise probe common install paths.
_layer_shell = os.environ.get('HERMES_OVERLAY_LAYER_SHELL') or ''
if not _layer_shell:
    for _candidate in (
        '/usr/lib/libgtk4-layer-shell.so',
        '/usr/lib64/libgtk4-layer-shell.so',
        '/usr/lib/x86_64-linux-gnu/libgtk4-layer-shell.so.0',
        '/usr/local/lib/libgtk4-layer-shell.so',
    ):
        if os.path.exists(_candidate):
            _layer_shell = _candidate
            break
if _layer_shell:
    os.environ.setdefault('LD_PRELOAD', _layer_shell)

# Use GLib-integrated DBus API
from dbus_next.glib import MessageBus
from dbus_next import BusType
from dbus_next.service import ServiceInterface, method


class OverlayDBusInterface(ServiceInterface):
    """DBus interface for controlling the overlay."""
    def __init__(self, window):
        super().__init__('com.github.ScreenOverlay')
        self.window = window

    @method()
    def Show(self):
        GLib.idle_add(self.window.show_overlay)

    @method()
    def Hide(self):
        GLib.idle_add(self.window.hide_overlay)

    @method()
    def Toggle(self):
        GLib.idle_add(self.window.toggle_overlay)

    @method()
    def Prompt(self):
        GLib.idle_add(self.window.toggle_prompt)

    @method()
    def Open(self):
        GLib.idle_add(self.window.open_prompt)

    @method()
    def PromptClean(self):
        GLib.idle_add(self.window.toggle_prompt_clean)

    @staticmethod
    def _present_once(opener):
        # A returned Gtk.Window is truthy and would keep the idle source running.
        opener()
        return GLib.SOURCE_REMOVE

    @method()
    def Preferences(self):
        GLib.idle_add(self._present_once, self.window.open_preferences)

    @method()
    def Keybindings(self):
        GLib.idle_add(self._present_once, self.window.open_keybindings)

    @method()
    def Quit(self):
        GLib.idle_add(self.window.quit_app)

    @method()
    def SetText(self, text: 's'):
        GLib.idle_add(self.window.update_text, text)

    @method()
    def GetState(self) -> 's':
        return json.dumps(self.window.get_state())


OVERLAY_DBUS_NAME = 'com.github.ScreenOverlay'
OVERLAY_DBUS_PATH = '/com/github/ScreenOverlay/Control'
OVERLAY_DBUS_INTERFACE = 'com.github.ScreenOverlay'


def configure_layer(window, keyboard_mode, offset_x=12, offset_y=12, layer=GtkLayerShell.Layer.OVERLAY):
    GtkLayerShell.init_for_window(window)
    GtkLayerShell.set_layer(window, layer)
    GtkLayerShell.set_keyboard_mode(window, keyboard_mode)
    for edge, margin in ((GtkLayerShell.Edge.BOTTOM, offset_y), (GtkLayerShell.Edge.LEFT, offset_x)):
        GtkLayerShell.set_anchor(window, edge, True)
        GtkLayerShell.set_margin(window, edge, margin)
    GtkLayerShell.set_exclusive_zone(window, 0)
    window.set_decorated(False)
    window.set_resizable(False)
    window.add_css_class('overlay-window')


def pass_pointer_through(window):
    surface = window.get_surface()
    if surface is not None:
        surface.set_input_region(cairo.Region())
    return False


def _rect(widget, window):
    ok, bounds = widget.compute_bounds(window)
    if not ok or not widget.get_mapped() or bounds.get_width() <= 0:
        return None
    x, y = math.floor(bounds.get_x()), math.floor(bounds.get_y())
    return cairo.RectangleInt(x, y, math.ceil(bounds.get_x() + bounds.get_width()) - x,
                              math.ceil(bounds.get_y() + bounds.get_height()) - y)


class DragShield(Gtk.Window):
    """Full-screen, click-through outline that previews where a dragged bar will land."""

    def __init__(self, application):
        super().__init__(application=application, title='Hermes Overlay placement')
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)
        for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT,
                     GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(self, edge, True)
        GtkLayerShell.set_exclusive_zone(self, -1)
        self.set_decorated(False)
        self.add_css_class('overlay-window')
        self.box = (0, 0, 0, 0)
        area = Gtk.DrawingArea()
        area.set_draw_func(self._draw)
        self.area = area
        self.set_child(area)
        self.connect('realize', lambda *_: self.get_surface().connect('layout', lambda *_: pass_pointer_through(self)))
        self.connect('map', lambda *_: pass_pointer_through(self))

    def show_box(self, x, y_from_bottom, width, height):
        self.box = (x, y_from_bottom, width, height)
        self.area.queue_draw()

    def _draw(self, _area, context, width, height):
        x, bottom, w, h = self.box
        context.rectangle(x + .5, height - bottom - h + .5, w - 1, h - 1)
        context.set_source_rgba(.25, .5, 1, .18)
        context.fill_preserve()
        context.set_source_rgba(.2, .45, 1, .9)
        context.set_dash([6, 4])
        context.set_line_width(1.5)
        context.stroke()


class PromptWindow(Gtk.ApplicationWindow):
    def __init__(self, overlay):
        super().__init__(application=overlay.get_application(), title='Ask Hermes')
        self.overlay = overlay
        settings = overlay.settings
        self.provider = ''
        self.model = ''
        self._catalog = None
        self._catalog_pending = False
        self._hermes_sessions = None
        self._hermes_pending = False
        self._routes = []
        self._rebuilding = False
        self._history_path = state_dir() / 'query-history.json'
        self._history = self._load_history()
        self._history_index = None
        self._history_draft = ''
        self._theme = settings['theme']
        self._drag = None
        self._shield = None
        self.add_css_class('overlay-' + self._theme)
        configure_layer(self, GtkLayerShell.KeyboardMode.EXCLUSIVE, settings['offset_x'], settings['offset_y'])
        self.set_default_size(settings['prompt_width'], 30)
        self.connect('realize', self._realized)
        self.connect('map', self._mapped)
        self.entry = Gtk.Entry(placeholder_text='Ask Hermes  ·  Enter to send')
        self.entry.set_max_length(QUESTION_LENGTH_LIMIT)
        self.entry.set_tooltip_text('Up and Down browse submitted questions')
        self.entry.set_hexpand(True)
        self.entry.add_css_class('overlay-prompt')
        self.entry.connect('activate', lambda entry: overlay.submit_question(entry.get_text()))
        history_keys = Gtk.EventControllerKey()
        history_keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        history_keys.connect('key-pressed', self._history_key_pressed)
        self.entry.add_controller(history_keys)
        question = Gtk.Box(spacing=4)
        self.grip = Gtk.DrawingArea()
        self.grip.set_content_width(12)
        self.grip.set_tooltip_text('Drag to move the overlay')
        self.grip.add_css_class('overlay-grip')
        self.grip.set_draw_func(self._draw_grip)
        self.grip.set_cursor(Gdk.Cursor.new_from_name('move', None))
        drag = Gtk.GestureDrag()
        drag.connect('drag-begin', self._drag_begin)
        drag.connect('drag-update', self._drag_update)
        drag.connect('drag-end', self._drag_end)
        self.grip.add_controller(drag)
        question.append(self.grip)
        question.append(self.entry)
        self.settings_button = Gtk.Button(icon_name='emblem-system-symbolic', tooltip_text='Settings')
        self.settings_button.add_css_class('overlay-control')
        self.settings_button.connect('clicked', self._show_settings)
        question.append(self.settings_button)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.stack.set_overflow(Gtk.Overflow.HIDDEN)
        self.stack.set_hhomogeneous(False)
        self.stack.set_vhomogeneous(False)
        self.question_page = question
        self.stack.add_named(question, 'question')
        route = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.route_page = route
        chats = Gtk.Box(spacing=4)
        routing = Gtk.Box(spacing=4)
        route.append(chats)
        route.append(routing)
        self.back_button = Gtk.Button(label='Back', tooltip_text='Apply selection and go back')
        self.back_button.add_css_class('overlay-control')
        self.back_button.connect('clicked', self._apply_route)
        chats.append(self.back_button)
        self.session_picker = self._dropdown('Chat (type to search; also lists your Hermes sessions)', search=True)
        self._session_targets = []
        self.session_picker.connect('notify::selected', self._session_changed)
        chats.append(self.session_picker)
        self.rename_entry = Gtk.Entry(placeholder_text='Chat name  ·  Enter to save, Esc to cancel')
        self.rename_entry.set_hexpand(True)
        self.rename_entry.set_max_length(60)
        self.rename_entry.add_css_class('overlay-prompt')
        self.rename_entry.connect('activate', self._finish_rename)
        self.rename_entry.set_visible(False)
        chats.append(self.rename_entry)
        self.rename_button = Gtk.Button(icon_name='document-edit-symbolic', tooltip_text='Rename this chat')
        self.rename_button.add_css_class('overlay-control')
        self.rename_button.connect('clicked', self._start_rename)
        chats.append(self.rename_button)
        self.delete_button = Gtk.Button(icon_name='edit-delete-symbolic', tooltip_text='Delete this chat')
        self.delete_button.add_css_class('overlay-control')
        self.delete_button.connect('clicked', self._delete_chat)
        self._delete_armed = 0
        chats.append(self.delete_button)
        self.new_chat_button = Gtk.Button(icon_name=new_chat_icon(self.get_display()),
                                          tooltip_text='New chat (no context from earlier chats)')
        self.new_chat_button.add_css_class('overlay-control')
        self.new_chat_button.connect('clicked', self._new_chat)
        chats.append(self.new_chat_button)
        self.provider_picker = self._dropdown('Provider')
        self.model_picker = self._dropdown('Model')
        self.theme_picker = self._dropdown('Theme')
        self.theme_picker.set_model(Gtk.StringList.new(['Light', 'Dark']))
        self.theme_picker.set_hexpand(False)
        self.opacity_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, MIN_TEXT_OPACITY, 100, 1)
        self.opacity_scale.set_tooltip_text('Answer text opacity')
        self.opacity_scale.set_size_request(96, -1)
        self.opacity_scale.set_draw_value(True)
        self.opacity_scale.set_value_pos(Gtk.PositionType.RIGHT)
        self.opacity_scale.set_digits(0)
        self.opacity_scale.set_format_value_func(lambda _scale, value: f'{value:.0f}%')
        self.opacity_scale.add_css_class('overlay-opacity')
        self.opacity_scale.set_value(overlay.text_opacity)
        self.opacity_scale.connect('value-changed', self._opacity_changed)
        self.keys_button = Gtk.Button(label='K', tooltip_text='Keybindings')
        self.keys_button.add_css_class('overlay-control')
        self.keys_button.add_css_class('overlay-letter')
        self.keys_button.connect('clicked', lambda _button: overlay.open_keybindings())
        self.preferences_button = Gtk.Button(icon_name='preferences-system-symbolic',
                                             tooltip_text='Preferences: sizes, position, behaviour')
        self.preferences_button.add_css_class('overlay-control')
        self.preferences_button.connect('clicked', lambda _button: overlay.open_preferences())
        self.quit_button = Gtk.Button(icon_name='system-shutdown-symbolic', tooltip_text='Quit Hermes Overlay')
        self.quit_button.add_css_class('overlay-control')
        self.quit_button.connect('clicked', self._quit_clicked)
        self._quit_armed = 0
        self.provider_picker.connect('notify::selected', self._provider_changed)
        for widget in (self.provider_picker, self.model_picker, self.theme_picker, self.opacity_scale,
                       self.keys_button, self.preferences_button, self.quit_button):
            routing.append(widget)
        self.stack.add_named(route, 'route')
        route.set_visible(False)
        self.set_child(self.stack)
        self.apply_settings()
        self._refresh_placeholder()
        self.set_focus(self.entry)
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self._key_pressed, overlay.hide_overlay)
        self.add_controller(keys)

    # ----- settings -----------------------------------------------------------------------------
    def apply_settings(self):
        settings = self.overlay.settings
        self.question_page.set_size_request(settings['prompt_width'], -1)
        self.route_page.set_size_request(max(settings['prompt_width'], SETTINGS_WIDTH), -1)
        self.grip.set_visible(settings['draggable'])
        self.theme_picker.set_selected(int(settings['theme'] == 'dark'))
        self.opacity_scale.set_value(settings['text_opacity'])
        if self._theme != settings['theme']:
            self.remove_css_class('overlay-' + self._theme)
            self._theme = settings['theme']
            self.add_css_class('overlay-' + self._theme)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, settings['offset_x'])
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.BOTTOM, settings['offset_y'])
        self._pointer_region()
        GLib.idle_add(self._pointer_region)

    def _draw_grip(self, _area, context, width, height):
        dark = self._theme == 'dark'
        context.set_source_rgba(*((.93, .95, .97, .85) if dark else (.1, .12, .15, .7)))
        for row in range(4):
            for column in range(2):
                context.arc(width / 2 - 2.5 + column * 5, height / 2 - 7.5 + row * 5, 1.3, 0, 2 * math.pi)
                context.fill()

    # Layer surfaces cannot be moved by the compositor, and moving one mid-drag shifts the very
    # coordinates the drag is measured in. So the bar stays put while a full-screen, click-through
    # outline shows where it will land; it moves on release.
    def _drag_begin(self, _gesture, _x, _y):
        settings = self.overlay.settings
        # Store start position and accumulated deltas separately so the preview
        # tracks the pointer correctly no matter how GTK reports drag deltas.
        self._drag = [settings['offset_x'], settings['offset_y'], 0, 0]
        if self._shield is None:
            self._shield = DragShield(self.get_application())
        self._shield.set_visible(True)
        self._drag_update(_gesture, 0, 0)

    def _drag_update(self, _gesture, dx, dy):
        if self._drag is None:
            return
        start_x, start_y, acc_dx, acc_dy = self._drag
        acc_dx += dx
        acc_dy += dy
        width, height = self.get_width(), self.get_height()
        monitor = self.overlay.monitor_size()
        x = int(min(max(0, start_x + acc_dx), max(0, monitor[0] - width)))
        y = int(min(max(0, start_y - acc_dy), max(0, monitor[1] - height)))
        # Store start, accumulated deltas, and the final clamped position.
        self._drag = [start_x, start_y, acc_dx, acc_dy, x, y]
        self._shield.show_box(x, y, width, height)

    def _drag_end(self, gesture, dx, dy):
        self._drag_update(gesture, dx, dy)
        if self._drag is None:
            return
        _, _, _, _, x, y = self._drag
        self._drag = None
        if self._shield is not None:
            self._shield.set_visible(False)
        self.overlay.update_settings(offset_x=x, offset_y=y)

    # ----- history ------------------------------------------------------------------------------
    def _load_history(self):
        try:
            saved = json.loads(self._history_path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as error:
            logging.warning('Could not load overlay query history: %s', error)
            return []
        if not isinstance(saved, list):
            return []
        return [query for query in saved[-QUERY_HISTORY_LIMIT:]
                if isinstance(query, str) and 0 < len(query) <= QUESTION_LENGTH_LIMIT]

    def remember_question(self, question):
        self._history_index = None
        self._history_draft = ''
        if self._history and self._history[-1] == question:
            return
        self._history.append(question)
        del self._history[:-QUERY_HISTORY_LIMIT]
        try:
            self._history_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            Gio.File.new_for_path(str(self._history_path)).replace_contents(
                json.dumps(self._history, ensure_ascii=False).encode('utf-8'), None, False,
                Gio.FileCreateFlags.PRIVATE, None,
            )
        except (OSError, GLib.Error) as error:
            logging.warning('Could not save overlay query history: %s', error)

    def _history_key_pressed(self, _controller, key, _code, modifiers):
        if key not in (Gdk.KEY_Up, Gdk.KEY_Down) or modifiers & (
            Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK |
            Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SUPER_MASK | Gdk.ModifierType.META_MASK
        ):
            return False
        if not self._history:
            return False
        index = self._history_index
        if key == Gdk.KEY_Up:
            if index is None:
                self._history_draft = self.entry.get_text()
                index = len(self._history)
            index = max(0, index - 1)
        elif index is None:
            return False
        else:
            index += 1
        self._history_index = index if index < len(self._history) else None
        self.entry.set_text(self._history[index] if self._history_index is not None else self._history_draft)
        self.entry.set_position(-1)
        return True

    def _opacity_changed(self, scale):
        self.overlay.update_settings(text_opacity=int(round(scale.get_value())))

    # ----- surface and input region -------------------------------------------------------------
    def _mapped(self, *_):
        self._show_question()

    def _realized(self, *_):
        pass_pointer_through(self)
        self.get_surface().connect('layout', self._surface_layout)

    def _surface_layout(self, *_):
        self._pointer_region()
        self.overlay.prompt_layout_changed()

    def _pointer_region(self, *_):
        surface = self.get_surface()
        if surface is None or not self.get_mapped():
            return False
        width, height = surface.get_width(), surface.get_height()
        if self.choosing_route() or self.overlay.settings['keep_prompt_open']:
            # The settings strip and its native popovers must accept clicks; so must the whole bar
            # when it stays open after sending. Use an explicit full rectangle: GTK 4.14 (bundled in
            # the AppImage) keeps the old region on None.
            surface.set_input_region(cairo.Region(cairo.RectangleInt(0, 0, max(1, width), max(1, height))))
            return False
        region = cairo.Region()
        for widget in (self.settings_button, self.grip):
            rect = _rect(widget, self)
            if rect is not None:
                region.union(rect)
        surface.set_input_region(region)
        return False

    @staticmethod
    def _dropdown(label, search=False):
        dropdown = Gtk.DropDown()
        dropdown.set_tooltip_text(label)
        dropdown.set_hexpand(True)
        dropdown.add_css_class('overlay-picker')
        factory = Gtk.SignalListItemFactory()
        factory.connect('setup', lambda _factory, row: row.set_child(Gtk.Label(
            xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=20)))
        factory.connect('bind', lambda _factory, row: row.get_child().set_label(row.get_item().get_string()))
        dropdown.set_factory(factory)
        # The open list shows full names and scrolls sideways (Shift+wheel, touchpad, scroll bar).
        rows = Gtk.SignalListItemFactory()
        rows.connect('setup', lambda _factory, row: row.set_child(Gtk.Label(xalign=0)))
        rows.connect('bind', lambda _factory, row: row.get_child().set_label(row.get_item().get_string()))
        dropdown.set_list_factory(rows)
        if search:
            dropdown.set_enable_search(True)
            dropdown.set_search_match_mode(Gtk.StringFilterMatchMode.SUBSTRING)
            dropdown.set_expression(Gtk.PropertyExpression.new(Gtk.StringObject, None, 'string'))
            lists = [widget for widget in _descendants(dropdown) if isinstance(widget, Gtk.ListView)]
            for entry in (widget for widget in _descendants(dropdown) if isinstance(widget, Gtk.SearchEntry)):
                if lists:
                    # Up/Down in the search field move through the list, like the plain dropdowns.
                    arrows = Gtk.EventControllerKey()
                    arrows.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
                    arrows.connect('key-pressed', PromptWindow._search_arrows, dropdown, lists[0])
                    entry.add_controller(arrows)
        for widget in _descendants(dropdown):
            if isinstance(widget, Gtk.ScrolledWindow):
                widget.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
                widget.set_propagate_natural_width(True)
                widget.set_max_content_width(POPUP_WIDTH)
                widget.add_css_class('overlay-popup-scroll')
            elif isinstance(widget, Gtk.Popover):
                widget.add_css_class('overlay-popup')
        return dropdown

    @staticmethod
    def _search_arrows(_controller, keyval, _code, _state, dropdown, listview):
        """Arrow keys and Enter in the search field drive the list (GTK leaves focus in the field)."""
        model = listview.get_model()
        if model is None:
            return False
        count = model.get_n_items()
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            item = model.get_selected_item() if count else None
            items = dropdown.get_model()
            for index in range(items.get_n_items() if item is not None and items is not None else 0):
                if items.get_item(index) == item:
                    dropdown.set_selected(index)
                    break
            popover = listview.get_ancestor(Gtk.Popover)
            if popover is not None:
                popover.popdown()
            return True
        steps = {Gdk.KEY_Down: 1, Gdk.KEY_Up: -1, Gdk.KEY_Page_Down: 8, Gdk.KEY_Page_Up: -8}
        if keyval not in steps:
            return False
        if count:
            selected = model.get_selected()
            if selected == Gtk.INVALID_LIST_POSITION or selected >= count:
                selected = 0 if steps[keyval] > 0 else count - 1
            else:
                selected = max(0, min(count - 1, selected + steps[keyval]))
            model.set_selected(selected)
            listview.scroll_to(selected, Gtk.ListScrollFlags.NONE, None)
        return True

    def choosing_route(self):
        return self.stack.get_visible_child_name() == 'route'

    def _show_question(self):
        self._cancel_rename()
        self._disarm_delete()
        self._disarm_quit()
        self.question_page.set_visible(True)
        self.stack.set_visible_child_name('question')
        self.route_page.set_visible(False)
        self.set_default_size(self.overlay.settings['prompt_width'], 30)
        self.entry.grab_focus()
        self._refresh_placeholder()
        self.overlay.prompt_layout_changed()
        self._pointer_region()
        GLib.idle_add(self._pointer_region)

    def _show_settings(self, _button):
        self.theme_picker.set_selected(int(self._theme == 'dark'))
        self.opacity_scale.set_value(self.overlay.text_opacity)
        self._populate_sessions()
        self.route_page.set_visible(True)
        self.stack.set_visible_child_name('route')
        self.question_page.set_visible(False)
        self.back_button.grab_focus()
        self.overlay.prompt_layout_changed()
        self._pointer_region()
        GLib.idle_add(self._pointer_region)
        if not self._hermes_pending:
            self._hermes_pending = True
            future = _SESSIONS_POOL.submit(list_hermes_sessions)
            future.add_done_callback(lambda done: GLib.idle_add(self._hermes_sessions_ready, done))
        if self._catalog is not None:
            self._populate_pickers()
        else:
            self.provider_picker.set_model(Gtk.StringList.new(['Loading providers…']))
            self.model_picker.set_model(Gtk.StringList.new(['Default model']))
            self.provider_picker.set_sensitive(False)
            self.model_picker.set_sensitive(False)
            if not self._catalog_pending:
                self._catalog_pending = True
                future = _CATALOG_POOL.submit(load_catalog)
                future.add_done_callback(lambda done: GLib.idle_add(self._catalog_ready, done))

    def _catalog_ready(self, future):
        self._catalog_pending = False
        try:
            self._catalog = future.result()
        except RuntimeError as error:
            self.provider_picker.set_model(Gtk.StringList.new(['Catalog unavailable']))
            self.provider_picker.set_tooltip_text(str(error))
        else:
            if self.choosing_route():
                self._populate_pickers()
        return False

    def _hermes_sessions_ready(self, future):
        self._hermes_pending = False
        try:
            self._hermes_sessions = future.result()
        except Exception as error:      # a missing or locked Hermes store only hides the extra rows
            logging.warning('Could not list Hermes sessions: %s', error)
            self._hermes_sessions = []
        if self.choosing_route() and not self.rename_entry.get_visible():
            self._populate_sessions()
        return False

    def _populate_pickers(self):
        self._routes = self._catalog['providers']
        default_id = self._catalog['default_provider']
        default_models = next((row['models'] for row in self._routes if row['id'] == default_id), [])
        self._routes = [{'id': '', 'name': 'Default provider', 'models': default_models}, *self._routes]
        self._rebuilding = True
        self.provider_picker.set_model(Gtk.StringList.new([row['name'] for row in self._routes]))
        self.provider_picker.set_selected(next((i for i, row in enumerate(self._routes) if row['id'] == self.provider), 0))
        self.provider_picker.set_tooltip_text('Provider')
        self.provider_picker.set_sensitive(True)
        self._rebuilding = False
        self._set_models(self.model)

    def _provider_changed(self, *_):
        if self._catalog is not None and not self._rebuilding:
            self._set_models()

    def _set_models(self, preferred=''):
        index = self.provider_picker.get_selected()
        if index >= len(self._routes):
            return
        route = self._routes[index]
        self._model_ids = ([''] if not route['id'] else []) + route['models']
        names = [model or 'Default model' for model in self._model_ids]
        self.model_picker.set_model(Gtk.StringList.new(names))
        self.model_picker.set_selected(self._model_ids.index(preferred) if preferred in self._model_ids else 0)
        self.model_picker.set_sensitive(bool(names))

    def _apply_route(self, _button):
        if self.rename_entry.get_visible():
            self._finish_rename()
        self.overlay.update_settings(theme='dark' if self.theme_picker.get_selected() == 1 else 'light')
        if self._catalog is not None:
            self.provider = self._routes[self.provider_picker.get_selected()]['id']
            self.model = self._model_ids[self.model_picker.get_selected()]
        self._show_question()

    # ----- chats --------------------------------------------------------------------------------
    def _populate_sessions(self):
        store = self.overlay.sessions()
        rows = store.ordered()
        linked = {row['hermes_session_id'] for row in rows if row['hermes_session_id']}
        self._session_targets = [('chat', row['id']) for row in rows]
        names = [row['title'] for row in rows]
        for session in self._hermes_sessions or []:
            if session['id'] not in linked:
                self._session_targets.append(('hermes', session))
                age = _age(session['updated'])
                names.append(f'Hermes: {session["title"]}' + (f'  ·  {age}' if age else ''))
        self._rebuilding = True
        self.session_picker.set_model(Gtk.StringList.new(names))
        self.session_picker.set_selected(self._session_targets.index(('chat', store.active_id)))
        self._rebuilding = False

    def _session_changed(self, *_):
        index = self.session_picker.get_selected()
        if self._rebuilding or index >= len(self._session_targets):
            return
        self._disarm_delete()
        kind, target = self._session_targets[index]
        store = self.overlay.sessions()
        if kind == 'chat':
            store.switch(target)
        else:
            store.adopt(target['id'], target['title'], hermes_session_turns(target['id']))
            GLib.idle_add(self._populate_sessions)
        self._refresh_placeholder()
        self.overlay.chat_changed()

    def _new_chat(self, _button):
        self.overlay.sessions().new_session()
        self._populate_sessions()
        self.overlay.chat_changed()
        self._show_question()

    def _start_rename(self, _button):
        if self.rename_entry.get_visible():
            self._finish_rename()
            return
        self._disarm_delete()
        self.rename_entry.set_text(self.overlay.sessions().active()['title'])
        self.session_picker.set_visible(False)
        self.rename_entry.set_visible(True)
        self.rename_button.set_tooltip_text('Save name')
        self.rename_entry.grab_focus()
        self.rename_entry.select_region(0, -1)

    def _finish_rename(self, *_):
        store = self.overlay.sessions()
        store.rename(store.active_id, self.rename_entry.get_text())
        self._cancel_rename()
        self._populate_sessions()
        self._refresh_placeholder()

    def _cancel_rename(self):
        if self.rename_entry.get_visible():
            self.rename_entry.set_visible(False)
            self.session_picker.set_visible(True)
            self.rename_button.set_tooltip_text('Rename this chat')
            if self.choosing_route():
                self.session_picker.grab_focus()

    def _delete_chat(self, _button):
        self._cancel_rename()
        if not self._delete_armed:
            title = self.overlay.sessions().active()['title']
            self.delete_button.add_css_class('overlay-danger')
            self.delete_button.set_tooltip_text(f'Click again to delete “{title}”')
            self._delete_armed = GLib.timeout_add_seconds(4, self._delete_timeout)
            return
        self._disarm_delete()
        store = self.overlay.sessions()
        store.delete(store.active_id)
        self._populate_sessions()
        self._refresh_placeholder()
        self.overlay.chat_changed()

    def _delete_timeout(self):
        self._delete_armed = 0
        self._disarm_delete()
        return GLib.SOURCE_REMOVE

    def _disarm_delete(self):
        if self._delete_armed:
            GLib.source_remove(self._delete_armed)
            self._delete_armed = 0
        self.delete_button.remove_css_class('overlay-danger')
        self.delete_button.set_tooltip_text('Delete this chat')

    def _quit_clicked(self, _button):
        if not self._quit_armed:
            self.quit_button.add_css_class('overlay-danger')
            self.quit_button.set_tooltip_text('Click again to quit Hermes Overlay')
            self._quit_armed = GLib.timeout_add_seconds(4, self._quit_timeout)
            return
        self._disarm_quit()
        self.overlay.quit_app()

    def _quit_timeout(self):
        self._quit_armed = 0
        self._disarm_quit()
        return GLib.SOURCE_REMOVE

    def _disarm_quit(self):
        if self._quit_armed:
            GLib.source_remove(self._quit_armed)
            self._quit_armed = 0
        self.quit_button.remove_css_class('overlay-danger')
        self.quit_button.set_tooltip_text('Quit Hermes Overlay')

    def _refresh_placeholder(self):
        parts = ['Ask Hermes', self.overlay.sessions().active()['title']]
        if self.model:
            parts.append(self.model)
        self.entry.set_placeholder_text('  ·  '.join(parts))

    def _key_pressed(self, _controller, key, _code, _modifiers, dismiss):
        if key == Gdk.KEY_Escape:
            if self.rename_entry.get_visible():
                self._cancel_rename()
                return True
            dismiss()
            return True
        return False

    def destroy_shield(self):
        if self._shield is not None:
            self._shield.destroy()
            self._shield = None


class OverlayWindow(Gtk.ApplicationWindow):
    dismiss_shortcut_needed = GObject.Property(type=bool, default=False)

    def __init__(self, app, text="Overlay Active"):
        super().__init__(application=app, title="screen-overlay")
        self.text = text
        self.visible = False
        self.settings = load_settings()
        self.shortcuts = None
        self.preferences_window = None
        self.keybindings_window = None
        self._settings_save = 0
        self._input_region_applied = False
        self._query_running = False
        self._sessions = None
        self._show_history = True
        self._pending_turn = None
        self._monitor = None
        self._geometry_handler = 0
        self._scroll_offset = 0.0
        self._dynamic_css = Gtk.CssProvider()
        self.setup_window()
        self.setup_ui()
        self.prompt = None
        self.connect('notify::visible', self._visibility_changed)

    @property
    def text_opacity(self):
        return self.settings['text_opacity']

    @property
    def font_size(self):
        return self.settings['font_size']

    @property
    def gutter(self):
        return self.settings['scrollbar_width']

    def setup_window(self):
        configure_layer(self, GtkLayerShell.KeyboardMode.NONE, self.settings['offset_x'], self.settings['offset_y'])
        self.set_focusable(False)
        self.connect('realize', self._answer_realized)
        self.connect('unrealize', self._release_monitor)
        self.connect('map', self._mapped)

        css_provider = Gtk.CssProvider()
        css_provider.load_from_string("""
            window.overlay-window {
                background-color: transparent;
                background-image: none;
                box-shadow: none;
                border: none;
            }
            entry.overlay-prompt, entry.overlay-prompt:focus-within {
                min-height: 26px;
                padding: 0 8px;
                border: 1px solid rgba(55, 65, 80, 0.28);
                border-radius: 4px;
                box-shadow: none;
                background: rgba(250, 251, 253, 0.58);
                color: #151921;
                caret-color: #151921;
            }
            entry.overlay-prompt placeholder { color: #48515e; }
            button.overlay-control, dropdown.overlay-picker > button {
                min-height: 26px;
                min-width: 24px;
                padding: 0 6px;
                color: #151921;
                background: rgba(250, 251, 253, 0.63);
                border: 1px solid rgba(55, 65, 80, 0.28);
                border-radius: 4px;
                box-shadow: none;
            }
            button.overlay-control.overlay-letter { font-weight: 800; padding: 0 8px; }
            dropdown.overlay-picker > button row, dropdown.overlay-picker > button row:hover,
            dropdown.overlay-picker > button row:selected { background: none; color: inherit; box-shadow: none; }
            button.overlay-control:hover, dropdown.overlay-picker > button:hover {
                background: rgba(255, 255, 255, 0.96);
            }
            button.overlay-control.overlay-danger, .overlay-dark button.overlay-control.overlay-danger {
                background: rgba(196, 43, 43, 0.85);
                color: #ffffff;
                border-color: rgba(120, 20, 20, 0.6);
            }
            .overlay-light dropdown.overlay-picker popover contents { background: #f9fafc; color: #151921; }
            .overlay-dark entry.overlay-prompt, .overlay-dark button.overlay-control,
            .overlay-dark dropdown.overlay-picker > button {
                background: rgba(24, 28, 35, 0.62);
                color: #eef2f8;
                caret-color: #eef2f8;
                border-color: rgba(170, 180, 200, 0.35);
            }
            .overlay-dark entry.overlay-prompt placeholder { color: #bdc8d9; }
            .overlay-dark button.overlay-control:hover, .overlay-dark dropdown.overlay-picker > button:hover {
                background: rgba(45, 51, 62, 0.96);
            }
            .overlay-dark dropdown.overlay-picker popover contents { background: #22262e; color: #eef2f8; }
            scale.overlay-opacity {
                min-height: 26px;
                padding: 0 6px;
                color: #151921;
                background: rgba(250, 251, 253, 0.63);
                border: 1px solid rgba(55, 65, 80, 0.28);
                border-radius: 4px;
            }
            .overlay-dark scale.overlay-opacity {
                color: #eef2f8;
                background: rgba(24, 28, 35, 0.62);
                border-color: rgba(170, 180, 200, 0.35);
            }
        """)
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(display, css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Gtk.StyleContext.add_provider_for_display(display, self._dynamic_css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        self._load_dynamic_css()

    def _load_dynamic_css(self):
        size = self.settings['prompt_font_size']
        prompt_opacity = self.settings['prompt_opacity'] / 100
        button_opacity = self.settings['button_opacity'] / 100
        self._dynamic_css.load_from_string(
            f'entry.overlay-prompt, button.overlay-control, dropdown.overlay-picker > button, '
            f'scale.overlay-opacity {{ font-size: {size}px; }}'
            f'entry.overlay-prompt, entry.overlay-prompt:focus-within {{ background: rgba(250, 251, 253, {prompt_opacity:.2f}); }}'
            f'.overlay-dark entry.overlay-prompt, .overlay-dark entry.overlay-prompt:focus-within {{ background: rgba(24, 28, 35, {prompt_opacity:.2f}); }}'
            f'button.overlay-control, dropdown.overlay-picker > button {{ background: rgba(250, 251, 253, {button_opacity:.2f}); }}'
            f'.overlay-dark button.overlay-control, .overlay-dark dropdown.overlay-picker > button {{ background: rgba(24, 28, 35, {button_opacity:.2f}); }}'
        )

    def setup_ui(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_opacity(self.text_opacity / 100)
        self.set_child(box)
        self._max_width, self._max_height = self._limits(self.get_display().get_monitors().get_item(0))
        self._surface = render_text(self.text, self.font_size, self._text_width(), True)
        self._anchor = ''
        self._generation = 0
        self._rendering = False
        self._render_error = None
        self._pending_future = None
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_draw_func(self._draw)
        self.canvas.connect('resize', self._apply_input_policy)
        box.append(self.canvas)
        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect('scroll', self._wheel)
        self.canvas.add_controller(scroll)
        track = Gtk.GestureClick.new()
        track.connect('pressed', self._track_pressed)
        self.canvas.add_controller(track)
        self._resize_canvas()

    # ----- settings -----------------------------------------------------------------------------
    def update_settings(self, **changes):
        """Apply validated settings live; saved shortly after the last change."""
        applied = {}
        for key, value in changes.items():
            value = clean(key, value)
            if value is not None and self.settings.get(key) != value:
                self.settings[key] = value
                applied[key] = value
        if not applied:
            return
        if 'text_opacity' in applied:
            self.get_child().set_opacity(self.text_opacity / 100)
            if self.text and not self.visible:
                self.show_overlay()       # preview while adjusting
        if 'prompt_font_size' in applied:
            self._load_dynamic_css()
        if applied.keys() & {'prompt_opacity', 'button_opacity'}:
            self._load_dynamic_css()
        if applied.keys() & {'offset_x', 'offset_y'}:
            GtkLayerShell.set_margin(self, GtkLayerShell.Edge.LEFT, self.settings['offset_x'])
            self.prompt_layout_changed()
        if applied.keys() & {'font_size', 'scrollbar_width', 'width_percent', 'height_percent'}:
            monitor = self._monitor or self.get_display().get_monitors().get_item(0)
            self._max_width, self._max_height = self._limits(monitor)
            self.update_text(self.text, self._anchor)
            if self.text and not self.visible and applied.keys() & {'font_size', 'width_percent', 'height_percent'}:
                self.show_overlay()
        if self.prompt is not None:
            self.prompt.apply_settings()
        if self.preferences_window is not None and applied.keys() & {'offset_x', 'offset_y', 'theme', 'text_opacity'}:
            self.preferences_window.refresh()
        if self._settings_save:
            GLib.source_remove(self._settings_save)
        self._settings_save = GLib.timeout_add(300, self._save_settings)

    def _save_settings(self):
        self._settings_save = 0
        save_settings(self.settings)
        return GLib.SOURCE_REMOVE

    def set_text_opacity(self, percent):
        self.update_settings(text_opacity=percent)

    def monitor_size(self):
        monitor = self._monitor or self.get_display().get_monitors().get_item(0)
        if monitor is None:
            return 1920, 1080
        geometry = monitor.get_geometry()
        return geometry.width, geometry.height

    def _open_window(self, attribute, factory):
        # The bar holds the keyboard exclusively; hide it so the window can take focus.
        if self.prompt is not None and self.prompt.get_visible():
            self.prompt.set_visible(False)
        window = getattr(self, attribute)
        if window is None:
            window = factory(self)
            # We keep a reference for reuse. Never present a destroyed GTK toplevel.
            window.set_hide_on_close(True)
            window.connect('destroy', lambda *_: setattr(self, attribute, None))
            setattr(self, attribute, window)
        window.refresh()
        window.present()
        return window

    def open_preferences(self):
        from overlay_windows import PreferencesWindow
        return self._open_window('preferences_window', PreferencesWindow)

    def open_keybindings(self):
        from overlay_windows import KeybindingsWindow
        return self._open_window('keybindings_window', KeybindingsWindow)

    def quit_app(self):
        save_settings(self.settings)
        application = self.get_application()
        if application is not None:
            application.quit()

    # ----- answer view --------------------------------------------------------------------------
    def _limits(self, monitor):
        if monitor is None:
            return 64, 64
        geometry = monitor.get_geometry()
        return (max(1, geometry.width * self.settings['width_percent'] // 100),
                max(1, geometry.height * self.settings['height_percent'] // 100))

    def _text_width(self):
        return max(16, min(4096, self._max_width - self.gutter))

    def _answer_realized(self, *_):
        surface = self.get_surface()
        surface.connect('enter-monitor', lambda _surface, monitor: self._use_monitor(monitor))
        surface.connect('layout', self._apply_input_policy)
        self._apply_input_policy()

    def _use_monitor(self, monitor):
        if monitor is None:
            return
        if monitor != self._monitor:
            self._release_monitor()
            self._monitor = monitor
            self._geometry_handler = monitor.connect('notify::geometry', self._geometry_changed)
        self._geometry_changed(monitor)

    def _release_monitor(self, *_):
        if self._monitor is not None:
            self._monitor.disconnect(self._geometry_handler)
            self._monitor = None
            self._geometry_handler = 0

    def _geometry_changed(self, monitor, *_):
        width, height = self._limits(monitor)
        reflow = width != self._max_width
        self._max_width, self._max_height = width, height
        self._resize_canvas()
        if reflow:
            self.update_text(self.text, self._anchor)

    def _scroll_limit(self, height):
        return max(0, self._surface.get_height() - height)

    def _set_scroll(self, offset):
        self._scroll_offset = max(0, min(offset, self._scroll_limit(self.canvas.get_height())))
        self.canvas.queue_draw()

    def _wheel(self, controller, _dx, dy):
        step = 36 if controller.get_unit() == Gdk.ScrollUnit.WHEEL else 1
        self._set_scroll(self._scroll_offset + dy * step)
        return True

    def _track_pressed(self, _gesture, _n, _x, y):
        height = self.canvas.get_height()
        if height:
            self._set_scroll(y / height * self._surface.get_height() - height / 2)

    def _draw(self, area, context, width, height):
        limit = self._scroll_limit(height)
        offset = min(self._scroll_offset, limit)
        gutter = self.gutter
        context.save()
        context.rectangle(0, 0, width - (gutter if limit else 0), height)
        context.clip()
        target = self._surface.surface if isinstance(self._surface, RecordedAnswer) else self._surface
        context.set_source_surface(target, 0, -offset)
        context.paint()
        context.restore()
        if limit:
            total = self._surface.get_height()
            x = width - gutter / 2
            track = max(2, gutter / 8)
            thumb_width = max(4, gutter / 4)
            thumb = min(height, max(12, height * height / total))
            y = (height - thumb) * offset / limit
            context.set_line_cap(cairo.LINE_CAP_ROUND)
            context.set_source_rgba(.35, .35, .35, .55)
            context.set_line_width(track)
            context.move_to(x, 2)
            context.line_to(x, height - 2)
            context.stroke()
            context.set_source_rgba(.18, .18, .18, .95)
            context.set_line_width(thumb_width)
            context.move_to(x, y + 2)
            context.line_to(x, y + thumb - 2)
            context.stroke()

    def _resize_canvas(self):
        height = min(self._surface.get_height(), self._max_height)
        overflow = self._scroll_limit(height) > 0
        width = min(self._max_width, self._surface.get_width() + (self.gutter if overflow else 0))
        self.canvas.set_content_width(width)
        self.canvas.set_content_height(height)
        self.set_default_size(width, height)
        self._scroll_offset = min(self._scroll_offset, self._scroll_limit(height))
        self.canvas.queue_draw()

    def _render_finished(self, generation, future):
        if generation != self._generation:
            return False
        self._rendering = False
        try:
            self._surface, anchor_offset = future.result()
            self._render_error = None
            self._resize_canvas()
            # The canvas allocation lags a frame behind; clamp against the new viewport height.
            viewport = min(self._surface.get_height(), self._max_height)
            self._scroll_offset = max(0, min(anchor_offset, self._scroll_limit(viewport)))
            self.canvas.queue_draw()
            self._apply_input_policy()
        except Exception as error:
            self._render_error = str(error)
            print(f'Overlay render failed: {error}', file=sys.stderr)
            self._surface = render_text('Could not display this answer.', self.font_size, self._text_width(), True)
            self._resize_canvas()
            self._apply_input_policy()
        return False

    def get_state(self):
        controls = {}
        prompt = self.prompt
        if prompt is not None and prompt.get_visible():
            for name in ('settings_button', 'back_button', 'session_picker', 'rename_button',
                         'delete_button', 'new_chat_button', 'theme_picker', 'opacity_scale',
                         'provider_picker', 'model_picker', 'keys_button', 'preferences_button',
                         'quit_button', 'grip', 'entry'):
                widget = getattr(prompt, name)
                ok, bounds = widget.compute_bounds(prompt)
                if ok and widget.get_mapped():
                    controls[name] = [bounds.get_x(), bounds.get_y(), bounds.get_width(), bounds.get_height()]
        return {'visible': self.get_visible(), 'text': self.text,
                'prompt_size': [prompt.get_width(), prompt.get_height()] if prompt is not None else None,
                'prompt_controls': controls,
                'prompt_open': self.prompt is not None and self.prompt.get_visible(),
                'choosing_route': self.prompt is not None and self.prompt.get_visible() and self.prompt.choosing_route(),
                'query_running': self._query_running,
                'rendering': self._rendering, 'render_error': self._render_error,
                'render_width': self._surface.get_width(),
                'render_height': self._surface.get_height(),
                'viewport_width': self.get_width(), 'viewport_height': self.get_height(),
                'max_width': self._max_width, 'max_height': self._max_height,
                'scroll_offset': self._scroll_offset,
                'content_opacity': self.get_child().get_opacity(),
                'settings': dict(self.settings),
                'answer_margins': [GtkLayerShell.get_margin(self, GtkLayerShell.Edge.LEFT),
                                   GtkLayerShell.get_margin(self, GtkLayerShell.Edge.BOTTOM)],
                'windows': [name for name, window in (('preferences', self.preferences_window),
                                                      ('keybindings', self.keybindings_window))
                            if window is not None and window.get_visible()],
                'keyboard_mode': 'none' if GtkLayerShell.get_keyboard_mode(self) == GtkLayerShell.KeyboardMode.NONE else 'unexpected',
                'pointer_passthrough': self._input_region_applied}

    def _apply_input_policy(self, *_):
        surface = self.get_surface()
        if surface is not None:
            width, height = surface.get_width(), surface.get_height()
            gutter = self.gutter
            if self._scroll_limit(height) and width > gutter:
                surface.set_input_region(cairo.Region(cairo.RectangleInt(width - gutter, 0, gutter, height)))
            else:
                pass_pointer_through(self)
            self._input_region_applied = True
        return False

    def _mapped(self, *_):
        self._use_monitor(self.get_display().get_monitor_at_surface(self.get_surface()))
        self._apply_input_policy()
        GLib.idle_add(self._apply_input_policy)

    def show_overlay(self):
        if not self.visible:
            self.set_visible(True)
            self.visible = True
            self._apply_input_policy()

    def dismiss_overlay(self):
        # KDE can deliver Escape here instead of to the focused settings window.
        for window in (self.preferences_window, self.keybindings_window):
            if window is not None and window.get_visible():
                window.close()
        self.hide_overlay()

    def hide_overlay(self):
        if self.prompt is not None:
            self.prompt.set_visible(False)
        if self.visible:
            self.set_visible(False)
            self.visible = False

    def toggle_overlay(self):
        if self.visible:
            self.hide_overlay()
        else:
            self.show_overlay()

    def toggle_prompt(self, show_history=None):
        """Meta+Shift+B: open the composer with the current chat's history, or close everything."""
        if self.visible or (self.prompt is not None and self.prompt.get_visible()):
            self.hide_overlay()
            return
        self.open_prompt(show_history)

    def open_prompt(self, show_history=None):
        """Open the composer; unlike the shortcut, never closes it (start.sh, app launcher)."""
        if self.prompt is not None and self.prompt.get_visible():
            return
        if show_history is None:
            show_history = self.settings['show_history']
        self._show_history = show_history
        if self.prompt is None:
            self.prompt = PromptWindow(self)
            self.prompt.connect('notify::visible', self._prompt_visibility)
        self.prompt.set_visible(True)
        if show_history:
            self.show_chat_history()

    def toggle_prompt_clean(self):
        """Ctrl+Meta+Shift+B: same chat, but without earlier turns on screen."""
        self.toggle_prompt(show_history=False)

    def show_chat_history(self):
        store = self.sessions()
        chat = store.active_id
        pending = self._pending_turn[1:] if self._pending_turn and self._pending_turn[0] == chat else None
        text = store.transcript(chat, pending)
        if not text:
            if self.visible and not self._query_running:
                self.set_visible(False)
                self.visible = False
            return
        self.update_text(text, anchor=store.last_turn(chat, pending))
        self.show_overlay()

    def chat_changed(self):
        """The user switched, created or deleted a chat in settings."""
        if self._show_history and self.prompt is not None and self.prompt.get_visible():
            self.show_chat_history()

    def sessions(self):
        if self._sessions is None:
            self._sessions = SessionStore(state_dir() / 'sessions.json')
        return self._sessions

    def prompt_layout_changed(self):
        """Keep the answer just above the bar, wherever the bar is."""
        prompt = self.prompt
        margin = self.settings['offset_y']
        if prompt is not None and prompt.get_visible():
            surface = prompt.get_surface()
            height = surface.get_height() if surface is not None else 0
            expected = 64 if prompt.choosing_route() else 30
            # Right after a page switch the surface still has the old page's height.
            if height <= 0 or (prompt.choosing_route() and height < 50) or (not prompt.choosing_route() and height > 50):
                height = expected
            margin += height + BAR_GAP
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.BOTTOM, margin)

    def _prompt_visibility(self, prompt, _pspec):
        self.prompt_layout_changed()
        self._visibility_changed()

    def _visibility_changed(self, *_):
        visible = self.get_visible() or (self.prompt is not None and self.prompt.get_visible())
        if visible != self.dismiss_shortcut_needed:
            self.dismiss_shortcut_needed = visible

    def submit_question(self, question):
        question = question.strip()
        if not question or self._query_running:
            return
        self.prompt.remember_question(question)
        self.prompt.entry.set_text('')
        if not self.settings['keep_prompt_open']:
            self.prompt.set_visible(False)
        self._query_running = True
        chat = self.sessions().active()
        self._pending_turn = (chat['id'], question, 'Asking Hermes…')
        if self._show_history:
            self.show_chat_history()
        else:
            self.update_text('Asking Hermes…')
            self.show_overlay()
        future = _QUERY_POOL.submit(ask, question, self.prompt.provider, self.prompt.model,
                                    chat['hermes_session_id'])
        future.add_done_callback(lambda done: GLib.idle_add(self._answer_ready, done, chat['id'], question))

    def _answer_ready(self, future, chat_id, question):
        self._query_running = False
        self._pending_turn = None
        try:
            text, hermes_session_id = future.result()
        except RuntimeError as error:
            text = str(error)
            failed = True
        else:
            failed = False
            # Context continues in this chat even if the user switched away meanwhile.
            self.sessions().record_turn(chat_id, question, hermes_session_id, text)
            if self.prompt is not None:
                self.prompt._refresh_placeholder()
        store = self.sessions()
        if not self._show_history:
            self.update_text(text)
        elif failed:
            pending = (question, text)
            self.update_text(store.transcript(chat_id, pending), anchor=store.last_turn(chat_id, pending))
        else:
            self.update_text(store.transcript(chat_id), anchor=store.last_turn(chat_id))
        return False

    def update_text(self, text, anchor=''):
        """Render text. With anchor (the text's final part), scroll so that part starts at the top."""
        self.text = text
        self._scroll_offset = 0.0
        self._anchor = anchor
        self._generation += 1
        generation = self._generation
        if self._pending_future is not None:
            self._pending_future.cancel()
        self._rendering = True
        self._pending_future = _RENDER_POOL.submit(_render_with_anchor, text, anchor, self._text_width(), self.font_size)
        self._pending_future.add_done_callback(
            lambda future: GLib.idle_add(self._render_finished, generation, future))
        return False


class OverlayApplication(Gtk.Application):
    def __init__(self):
        # Use different app ID to avoid conflict with DBus name
        super().__init__(
            application_id='com.github.ScreenOverlayGTK'
        )
        self.window = None
        self.dbus_bus = None
        self.dbus_interface = None
        self.shortcuts = None
        self.shortcut_watch = 0

    def do_startup(self):
        Gtk.Application.do_startup(self)
        # Hold the application to keep it running (needed when window is hidden)
        self.hold()
        self.dbus_bus = MessageBus(bus_type=BusType.SESSION)
        self.dbus_bus.connect_sync()
        self.dbus_bus.request_name_sync(OVERLAY_DBUS_NAME)
        self.window = OverlayWindow(self)
        self.dbus_interface = OverlayDBusInterface(self.window)
        self.dbus_bus.export(OVERLAY_DBUS_PATH, self.dbus_interface)
        print('Hermes Overlay is running (D-Bus name %s).' % OVERLAY_DBUS_NAME, flush=True)
        self.shortcut_watch = Gio.bus_watch_name(
            Gio.BusType.SESSION, 'org.kde.kglobalaccel', Gio.BusNameWatcherFlags.NONE,
            self._shortcut_service_ready, self._shortcut_service_gone,
        )

    def _shortcut_service_ready(self, connection, _name, _owner):
        try:
            self.shortcuts = register_shortcuts(connection, self.window)
        except GLib.Error as error:
            logging.warning('Could not register Plasma shortcuts: %s', error.message)
        self.window.shortcuts = self.shortcuts

    def _shortcut_service_gone(self, *_):
        if self.shortcuts is not None:
            self.shortcuts.close()
            self.shortcuts = None
        if self.window is not None:
            self.window.shortcuts = None

    def do_activate(self):
        # Startup creates a hidden window. Re-activation leaves its state alone.
        pass

    def do_shutdown(self):
        if self.shortcut_watch:
            Gio.bus_unwatch_name(self.shortcut_watch)
        self._shortcut_service_gone()
        if self.window is not None and self.window._settings_save:
            save_settings(self.window.settings)
        if self.dbus_bus and self.dbus_interface:
            try:
                self.dbus_bus.unexport(OVERLAY_DBUS_PATH)
            except Exception:
                pass
        # Release the hold on shutdown
        self.release()
        Gtk.Application.do_shutdown(self)


def main():
    app = OverlayApplication()
    def terminate():
        app.quit()
        return GLib.SOURCE_REMOVE
    try:
        gi.require_version('GLibUnix', '2.0')
        from gi.repository import GLibUnix
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, terminate)
    except (ValueError, ImportError, AttributeError):
        # Older GLib (e.g. 2.80 in the AppImage) only has the GLib spelling.
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, terminate)
    return app.run(sys.argv)


if __name__ == '__main__':
    sys.exit(main())
