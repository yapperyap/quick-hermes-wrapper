import json, os, stat, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chat_sessions import SessionStore
import hermes_query


class SessionStoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / 'hermes-overlay' / 'sessions.json'

    def tearDown(self):
        self.dir.cleanup()

    def test_last_chat_is_resumed_after_restart(self):
        store = SessionStore(self.path)
        first = store.active()
        store.record_turn(first['id'], 'What is momentum?', 'hermes-1')
        reloaded = SessionStore(self.path)
        self.assertEqual(reloaded.active()['hermes_session_id'], 'hermes-1')
        self.assertEqual(reloaded.active()['title'], 'What is momentum?')
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_new_chat_and_switching(self):
        store = SessionStore(self.path)
        a = store.active()
        store.record_turn(a['id'], 'Chat A', 'hermes-a')
        b = store.new_session()
        self.assertNotEqual(a['id'], b['id'])
        self.assertEqual(b['hermes_session_id'], '')
        # A second "new chat" on an unused chat reuses it instead of adding blanks.
        self.assertEqual(store.new_session()['id'], b['id'])
        store.record_turn(b['id'], 'Chat B', 'hermes-b')
        self.assertEqual([row['title'] for row in store.ordered()], ['Chat B', 'Chat A'])
        store.switch(a['id'])
        self.assertEqual(SessionStore(self.path).active()['hermes_session_id'], 'hermes-a')

    def test_corrupt_file_starts_clean(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{not json')
        self.assertEqual(SessionStore(self.path).active()['hermes_session_id'], '')

    def test_long_title_is_shortened(self):
        store = SessionStore(self.path)
        store.record_turn(store.active()['id'], 'word ' * 30, 'x')
        self.assertLessEqual(len(store.active()['title']), 40)

    def test_turns_are_saved_and_become_the_transcript(self):
        store = SessionStore(self.path)
        chat = store.active()['id']
        store.record_turn(chat, 'Q1', 'h', 'A1')
        store.record_turn(chat, 'Q2', 'h', 'A2')
        reloaded = SessionStore(self.path)
        self.assertEqual(reloaded.transcript(chat), '› Q1\nA1\n\n› Q2\nA2')
        self.assertEqual(reloaded.transcript(chat, pending=('Q3', 'Asking Hermes…')),
                         '› Q1\nA1\n\n› Q2\nA2\n\n› Q3\nAsking Hermes…')
        self.assertEqual(reloaded.last_turn(chat, pending=None), '› Q2\nA2')
        self.assertEqual(SessionStore(self.path).transcript(store.new_session()['id']), '')

    def test_rename_survives_later_questions(self):
        store = SessionStore(self.path)
        chat = store.active()['id']
        self.assertTrue(store.rename(chat, '  Physics   homework  '))
        store.record_turn(chat, 'First question', 'h', 'A')
        self.assertEqual(SessionStore(self.path).active()['title'], 'Physics homework')
        self.assertFalse(store.rename(chat, '   '))
        self.assertEqual(store.active()['title'], 'Physics homework')

    def test_delete_picks_next_chat_or_starts_blank(self):
        store = SessionStore(self.path)
        a = store.active()['id']; store.record_turn(a, 'A', 'ha', 'x')
        b = store.new_session()['id']; store.record_turn(b, 'B', 'hb', 'y')
        store.delete(b)
        self.assertEqual(store.active_id, a)
        self.assertEqual([row['id'] for row in SessionStore(self.path).sessions], [a])
        store.delete(a)
        self.assertEqual(len(store.sessions), 1)
        self.assertEqual(store.active()['hermes_session_id'], '')
        self.assertNotEqual(store.active_id, a)


class ResumeArgumentTests(unittest.TestCase):
    def fake(self, folder, body):
        script = Path(folder) / 'hermes-fixture'
        script.write_text('#!/usr/bin/python3\nimport json,sys\nsys.stdin.read()\n' + body)
        script.chmod(0o700)
        return script

    def test_resume_is_passed_and_session_id_returned(self):
        with tempfile.TemporaryDirectory() as folder:
            script = self.fake(folder, (
                "assert '--resume=hermes-a' in sys.argv\n"
                "print(json.dumps({'type':'result','exit_code':0,'text':'ok','session_id':'hermes-a2'}))\n"))
            with patch.dict(os.environ, SCREEN_OVERLAY_HERMES=str(script)):
                self.assertEqual(hermes_query.ask('q', resume='hermes-a'), ('ok', 'hermes-a2'))

    def test_missing_session_falls_back_to_fresh_chat(self):
        with tempfile.TemporaryDirectory() as folder:
            script = self.fake(folder, (
                "if any(a.startswith('--resume') for a in sys.argv):\n"
                "    print(json.dumps({'type':'result','exit_code':1,'text':'','error':\"No session found matching 'gone'.\"}))\n"
                "    sys.exit(1)\n"
                "print(json.dumps({'type':'result','exit_code':0,'text':'fresh','session_id':'new'}))\n"))
            with patch.dict(os.environ, SCREEN_OVERLAY_HERMES=str(script)):
                self.assertEqual(hermes_query.ask('q', resume='gone'), ('fresh', 'new'))

    def test_provider_error_is_shown_and_not_retried_without_context(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / 'calls'
            script = self.fake(folder, (
                f"open({str(marker)!r},'a').write('x')\n"
                "print(json.dumps({'type':'result','exit_code':1,'text':'Provider rate-limited; resets in 20 min.\\n\\nDetails'}))\n"
                "sys.exit(1)\n"))
            with patch.dict(os.environ, SCREEN_OVERLAY_HERMES=str(script)):
                with self.assertRaisesRegex(hermes_query.HermesUnavailable, '^Provider rate-limited; resets in 20 min.$'):
                    hermes_query.ask('q', resume='kept')
            self.assertEqual(marker.read_text(), 'x')

    def test_timeout_is_not_retried(self):
        with patch('hermes_query.subprocess.run', side_effect=subprocess.TimeoutExpired('hermes', 120)) as run:
            with self.assertRaises(hermes_query.HermesUnavailable):
                hermes_query.ask('q', resume='slow')
        self.assertEqual(run.call_count, 1)


if __name__ == '__main__':
    unittest.main()
