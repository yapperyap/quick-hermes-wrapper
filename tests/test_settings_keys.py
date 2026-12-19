"""Unit tests: preferences file, key-code conversion and the Hermes session list."""
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gi
gi.require_version('Gdk', '4.0')
from gi.repository import Gdk

import overlay_settings
import register_kde_shortcuts as keys
import hermes_sessions
from chat_sessions import SessionStore


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {'HERMES_OVERLAY_DATA_DIR': self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_portable_dir_holds_config_and_state(self):
        self.assertEqual(overlay_settings.config_dir(), Path(self.tmp.name) / 'config')
        self.assertEqual(overlay_settings.state_dir(), Path(self.tmp.name) / 'state')

    def test_defaults_clamping_and_round_trip(self):
        self.assertEqual(overlay_settings.load_settings(), overlay_settings.DEFAULTS)
        path = overlay_settings.settings_path()
        path.parent.mkdir(parents=True)
        # Old appearance.json files only had these two keys; bad values fall back or clamp.
        path.write_text(json.dumps({'theme': 'dark', 'text_opacity': 70, 'font_size': 400,
                                    'offset_x': -5, 'draggable': 'yes', 'width_percent': True}))
        settings = overlay_settings.load_settings()
        self.assertEqual((settings['theme'], settings['text_opacity']), ('dark', 70))
        self.assertEqual(settings['font_size'], 48)
        self.assertEqual(settings['offset_x'], 0)
        self.assertIs(settings['draggable'], False)
        self.assertEqual(settings['width_percent'], 20)
        settings['keep_prompt_open'] = True
        overlay_settings.save_settings(settings)
        self.assertEqual(overlay_settings.load_settings(), settings)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)


class KeyTextTests(unittest.TestCase):
    def test_qt_codes_round_trip_to_text(self):
        self.assertEqual(keys.key_text(keys.META | keys.SHIFT | ord('B')), 'Meta+Shift+B')
        self.assertEqual(keys.key_text(keys.CTRL | keys.ALT | ord('H')), 'Ctrl+Alt+H')
        self.assertEqual(keys.key_text(keys.META | 0x01000030 + 4), 'Meta+F5')
        self.assertEqual(keys.key_text(0), '')

    def test_gdk_presses_become_qt_codes(self):
        mask = Gdk.ModifierType
        self.assertEqual(keys.qt_from_gdk(Gdk.KEY_b, mask.SUPER_MASK | mask.SHIFT_MASK),
                         keys.META | keys.SHIFT | ord('B'))
        self.assertEqual(keys.qt_from_gdk(Gdk.KEY_F5, mask.CONTROL_MASK), keys.CTRL | 0x01000034)
        self.assertEqual(keys.qt_from_gdk(Gdk.KEY_space, mask.ALT_MASK), keys.ALT | 0x20)
        self.assertEqual(keys.qt_from_gdk(Gdk.KEY_Shift_L, mask.SHIFT_MASK), 0)

    def test_overrides_file_is_validated(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'HERMES_OVERLAY_DATA_DIR': tmp}):
            keys.save_overrides({'prompt': 123, 'quit': 0})
            keys.shortcuts_path().write_text(json.dumps({'prompt': 123, 'quit': 0, 'bogus': 5, 'show': 'x'}))
            self.assertEqual(keys.load_overrides(), {'prompt': 123, 'quit': 0})


class HermesSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / 'state.db'
        with sqlite3.connect(self.db) as db:
            db.execute('CREATE TABLE sessions (id TEXT, title TEXT, started_at REAL, last_activity_at REAL, '
                       'message_count INTEGER, archived INTEGER DEFAULT 0, hidden INTEGER DEFAULT 0)')
            db.execute('CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT, '
                       'content TEXT, tool_calls TEXT, active INTEGER DEFAULT 1)')
            db.executemany('INSERT INTO sessions (id, title, started_at, last_activity_at, message_count, archived) '
                           'VALUES (?, ?, ?, ?, ?, ?)', [
                               ('s-old', 'Old work', 1, 10, 4, 0), ('s-new', None, 2, 20, 4, 0),
                               ('s-archived', 'Gone', 3, 30, 2, 1), ('s-empty', 'Empty', 4, 40, 0, 0)])
            guidance = 'Answer the question below for a small desktop overlay. Blah.\n\nQuestion:\nWhat is 2+2?'
            db.executemany('INSERT INTO messages (session_id, role, content, tool_calls) VALUES (?, ?, ?, ?)', [
                ('s-new', 'user', guidance, None), ('s-new', 'assistant', 'Calling a tool', '[{}]'),
                ('s-new', 'tool', 'result', None), ('s-new', 'assistant', 'Answer: 4', None),
                ('s-new', 'user', '[IMPORTANT: background notice]', None), ('s-new', 'assistant', 'noted', None),
                ('s-new', 'user', 'And 3+3?', None), ('s-new', 'assistant', 'Answer: 6', None)])

    def tearDown(self):
        self.tmp.cleanup()

    def test_lists_recent_visible_sessions_with_readable_titles(self):
        rows = hermes_sessions.list_sessions(database=self.db)
        self.assertEqual([row['id'] for row in rows], ['s-new', 's-old'])
        self.assertEqual(rows[0]['title'], 'What is 2+2?')
        self.assertEqual(rows[1]['title'], 'Old work')

    def test_turns_skip_tools_notices_and_guidance(self):
        self.assertEqual(hermes_sessions.session_turns('s-new', database=self.db),
                         [('What is 2+2?', 'Answer: 4'), ('And 3+3?', 'Answer: 6')])

    def test_adopting_a_session_links_it_once(self):
        store = SessionStore(Path(self.tmp.name) / 'sessions.json')
        row = store.adopt('s-new', 'What is 2+2?', [('What is 2+2?', 'Answer: 4')])
        self.assertEqual(store.active_id, row['id'])
        self.assertEqual(store.transcript(row['id']), '› What is 2+2?\nAnswer: 4')
        store.new_session()
        again = store.adopt('s-new', 'Other title', [])
        self.assertEqual(again['id'], row['id'])
        self.assertEqual(sum(1 for r in store.sessions if r['hermes_session_id'] == 's-new'), 1)
        store.record_turn(row['id'], 'Next', 's-new', 'Reply')
        self.assertEqual(store.active()['title'], 'What is 2+2?', 'an adopted title is kept')


if __name__ == '__main__':
    unittest.main()
