"""End-to-end check of the built AppImage on the private KWin display (tests/run_wayland.sh).

  OVERLAY_APPIMAGE=dist/HermesOverlay-x86_64.AppImage bash tests/run_wayland.sh tests.test_appimage_live
"""
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

IMAGE = os.environ.get('OVERLAY_APPIMAGE')
# Stand-in for the hermes CLI: proves the overlay hands it the host environment, not the AppImage's.
STUB_HERMES = r'''#!/bin/bash
cat >/dev/null
if [[ -n "$PYTHONHOME$GI_TYPELIB_PATH$LD_PRELOAD" ]]; then leak=LEAKED; else leak=clean; fi
sed "s/LEAK/$leak/" <<'JSON'
{"type": "result", "exit_code": 0, "session_id": "live-1", "text": "Answer: $\\frac{1}{2}$ env=LEAK"}
JSON
'''


@unittest.skipUnless(IMAGE and os.environ.get('WAYLAND_DISPLAY') == 'overlay-test',
                     'needs OVERLAY_APPIMAGE and the private test display')
class AppImageLiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        hermes = Path(self.tmp.name) / 'hermes'
        # Stand-in for the hermes CLI: proves the overlay hands it the host environment, not the AppImage's.
        hermes.write_text(STUB_HERMES)
        hermes.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if k != 'LD_PRELOAD'}
        env['SCREEN_OVERLAY_HERMES'] = str(hermes)
        self.env = env
        self.proc = subprocess.Popen([os.path.abspath(IMAGE), '--service'], env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.state()  # wait until it answers

    def tearDown(self):
        self.proc.terminate()
        try:
            self.output = self.proc.communicate(timeout=10)[0]
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.output = self.proc.communicate()[0]
        # Wait until both D-Bus names are released, or the next test's overlay sees a running
        # instance, hands off to it and exits.
        end = time.monotonic() + 10
        while time.monotonic() < end and any(self.name_owned(name) for name in
                                             ('com.github.ScreenOverlay', 'com.github.ScreenOverlayGTK')):
            time.sleep(0.2)
        self.tmp.cleanup()

    @staticmethod
    def name_owned(name):
        reply = subprocess.run(['gdbus', 'call', '--session', '--dest', 'org.freedesktop.DBus',
                                '--object-path', '/org/freedesktop/DBus', '--method',
                                'org.freedesktop.DBus.NameHasOwner', name],
                               capture_output=True, text=True, timeout=10).stdout
        return 'true' in reply

    def cli(self, *args):
        return subprocess.run([os.path.abspath(IMAGE), *args], env=self.env, capture_output=True,
                              text=True, timeout=20)

    def state(self, timeout=20):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            result = self.cli('--state')
            if result.returncode == 0:
                return json.loads(result.stdout)
            time.sleep(0.3)
        self.fail('AppImage overlay never answered on D-Bus:\n' + (f'exit {self.proc.poll()}: ' + self.proc.stdout.read()[-3000:] if self.proc.poll() is not None else 'still running'))

    def key(self, code):
        subprocess.run([os.environ['OVERLAY_FAKE_INPUT'], 'key', str(code)], check=True, timeout=10)

    def wait_for(self, predicate, timeout=20):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            state = self.state()
            if predicate(state):
                return state
            time.sleep(0.2)
        self.fail(f'condition not reached; last state {state}')

    def test_type_question_get_rendered_answer_and_chat_history(self):
        self.cli('--prompt')
        self.wait_for(lambda s: s['prompt_open'])
        for code in (16, 28):     # "q", Enter: real keyboard input through the layer-shell surface
            self.key(code)
        state = self.wait_for(lambda s: not s['query_running'] and 'Answer' in s['text'] and not s['rendering'])
        self.assertEqual(state['text'], '› q\nAnswer: $\\frac{1}{2}$ env=clean')
        self.assertIsNone(state['render_error'])
        self.assertTrue(state['pointer_passthrough'])
        self.assertGreater(state['render_height'], 30)          # two lines incl. a rendered fraction
        self.cli('--hide')
        self.wait_for(lambda s: not s['visible'] and not s['prompt_open'])
        # Clean mode: same chat, nothing old on screen.
        self.cli('--prompt-clean')
        state = self.wait_for(lambda s: s['prompt_open'])
        self.assertFalse(state['visible'])
        self.cli('--hide')
        # History mode shows the saved turn again.
        self.cli('--prompt')
        state = self.wait_for(lambda s: s['prompt_open'] and s['visible'] and not s['rendering'])
        self.assertEqual(state['text'], '› q\nAnswer: $\\frac{1}{2}$ env=clean')


    def click(self, state, name):
        x, y, w, h = state['prompt_controls'][name]
        _width, height = state['prompt_size']
        # The bar is anchored bottom-left with a 12px margin on the 1024x768 test output.
        subprocess.run([os.environ['OVERLAY_FAKE_INPUT'], 'click', str(12 + x + w / 2),
                        str(768 - 12 - height + y + h / 2)], check=True, timeout=10)

    def test_buttons_are_clickable(self):
        self.cli('--prompt')
        state = self.wait_for(lambda s: s['prompt_open'] and 'settings_button' in s['prompt_controls'])
        self.click(state, 'settings_button')
        state = self.wait_for(lambda s: s['choosing_route'] and 'new_chat_button' in s['prompt_controls'], 8)
        self.click(state, 'rename_button')
        state = self.wait_for(lambda s: 'session_picker' not in s['prompt_controls'], 8)
        self.click(state, 'rename_button')       # second click saves
        state = self.wait_for(lambda s: 'session_picker' in s['prompt_controls'], 8)
        self.click(state, 'back_button')
        self.wait_for(lambda s: s['prompt_open'] and not s['choosing_route'], 8)
        # Dropdowns open a popup surface: pick Dark in the Theme dropdown with the mouse + keys.
        state = self.state()
        self.click(state, 'settings_button')
        state = self.wait_for(lambda s: s['choosing_route'] and 'theme_picker' in s['prompt_controls'], 8)
        self.click(state, 'theme_picker')
        time.sleep(0.5)
        self.key(108)   # Down
        self.key(28)    # Enter
        time.sleep(0.5)
        self.click(self.state(), 'back_button')
        self.wait_for(lambda s: not s['choosing_route'], 8)
        appearance = Path(os.environ['XDG_CONFIG_HOME']) / 'hermes-overlay' / 'appearance.json'
        self.assertEqual(json.loads(appearance.read_text())['theme'], 'dark')
        appearance.unlink()


    def test_icon_loaders_survive_short_lived_cli_calls(self):
        # Every CLI call is another AppImage mount that exits right away. The running overlay must keep
        # a loader cache pointing at its own mount, or its SVG icons go blank.
        for _ in range(3):
            self.cli('--state')
        environ = Path(f'/proc/{self.proc.pid}/environ').read_bytes().split(b'\0')
        cache = next(v.split(b'=', 1)[1].decode() for v in environ if v.startswith(b'GDK_PIXBUF_MODULE_FILE='))
        loaders = [line.split('"')[1] for line in Path(cache).read_text().splitlines() if line.startswith('"/')]
        self.assertTrue(loaders and all(Path(path).exists() for path in loaders), loaders)
        self.assertTrue(any('svg' in path for path in loaders))

    def test_opacity_slider_changes_answer_text_and_is_saved(self):
        self.cli('--text', 'Opacity sample')
        self.cli('--prompt')
        state = self.wait_for(lambda s: s['prompt_open'] and 'settings_button' in s['prompt_controls'])
        self.click(state, 'settings_button')
        state = self.wait_for(lambda s: s['choosing_route'] and 'opacity_scale' in s['prompt_controls'], 8)
        before = state['content_opacity']
        self.click(state, 'opacity_scale')            # click moves the slider and focuses it
        for _ in range(3):
            self.key(106)                              # Right arrow: +1% each
        state = self.wait_for(lambda s: abs(s['content_opacity'] - before) > 0.005, 8)
        self.assertTrue(state['visible'], 'the answer must be shown while adjusting')
        time.sleep(0.6)                                # saved after the slider settles
        appearance = Path(os.environ['XDG_CONFIG_HOME']) / 'hermes-overlay' / 'appearance.json'
        saved = json.loads(appearance.read_text())['text_opacity']
        self.assertEqual(saved, round(state['content_opacity'] * 100))
        appearance.unlink()


    def test_requested_settings_windows_stay_closed_after_escape(self):
        for name in ('preferences', 'keybindings'):
            with self.subTest(window=name):
                self.assertEqual(self.cli('--' + name).returncode, 0)
                self.wait_for(lambda state: name in state['windows'], 5)
                time.sleep(.4)
                self.key(1)
                time.sleep(.5)
                self.assertNotIn(name, self.state()['windows'])

    def test_k_and_preferences_buttons_open_their_windows_and_quit_stops_the_app(self):
        self.cli('--prompt')
        state = self.wait_for(lambda s: s['prompt_open'] and 'settings_button' in s['prompt_controls'])
        self.click(state, 'settings_button')
        state = self.wait_for(lambda s: s['choosing_route'] and 'keys_button' in s['prompt_controls'], 8)
        self.click(state, 'keys_button')
        self.wait_for(lambda s: 'keybindings' in s['windows'] and not s['prompt_open'], 8)
        self.cli('--prompt')
        state = self.wait_for(lambda s: s['prompt_open'] and 'settings_button' in s['prompt_controls'], 8)
        self.click(state, 'settings_button')
        state = self.wait_for(lambda s: s['choosing_route'] and 'preferences_button' in s['prompt_controls'], 8)
        self.click(state, 'preferences_button')
        self.wait_for(lambda s: 'preferences' in s['windows'], 8)
        self.assertEqual(self.cli('--quit').returncode, 0)
        self.assertEqual(self.proc.wait(timeout=15), 0, 'quit must end the app cleanly (no service restart)')


@unittest.skipUnless(IMAGE and os.environ.get('WAYLAND_DISPLAY') == 'overlay-test',
                     'needs OVERLAY_APPIMAGE and the private test display')
class PortableStartTests(unittest.TestCase):
    """start.sh runs the AppImage from a plain folder, keeping all data in that folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.folder = root / 'Hermes Overlay portable'
        self.folder.mkdir()
        source = Path(__file__).resolve().parents[1]
        (self.folder / 'start.sh').write_bytes((source / 'start.sh').read_bytes())
        (self.folder / 'start.sh').chmod(0o755)
        (self.folder / 'HermesOverlay-x86_64.AppImage').symlink_to(os.path.abspath(IMAGE))
        hermes = root / 'hermes'
        hermes.write_text(STUB_HERMES)
        hermes.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k != 'LD_PRELOAD'}
        self.env['SCREEN_OVERLAY_HERMES'] = str(hermes)
        # Fresh per-user folders, to prove portable mode never touches them.
        self.home_dirs = {name: root / name.lower() for name in ('XDG_STATE_HOME', 'XDG_CONFIG_HOME')}
        for name, path in self.home_dirs.items():
            path.mkdir()
            self.env[name] = str(path)

    def tearDown(self):
        self.start('--stop')
        self.tmp.cleanup()

    def start(self, *args):
        return subprocess.run([str(self.folder / 'start.sh'), *args], env=self.env, capture_output=True,
                              text=True, timeout=60)

    def state(self):
        result = self.start('--state')
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_start_ask_restart_stop(self):
        result = self.start()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('is running', result.stdout)
        self.assertEqual(self.start('--prompt').returncode, 0)
        time.sleep(1)
        for code in (16, 28):
            subprocess.run([os.environ['OVERLAY_FAKE_INPUT'], 'key', str(code)], check=True, timeout=10)
        end = time.monotonic() + 20
        while time.monotonic() < end and 'Answer' not in self.state()['text']:
            time.sleep(0.3)
        sessions = json.loads((self.folder / 'data' / 'state' / 'sessions.json').read_text())
        self.assertEqual(sessions['sessions'][0]['turns'][0]['q'], 'q')
        for path in self.home_dirs.values():
            self.assertEqual(list(path.iterdir()), [], f'portable mode wrote to {path}')
        again = self.start()
        self.assertIn('already running', again.stdout)
        self.assertTrue(self.state()['prompt_open'])
        stopped = self.start('--stop')
        self.assertIn('stopped', stopped.stdout)
        self.assertEqual(self.start('--status').returncode, 3)


if __name__ == '__main__':
    unittest.main()
