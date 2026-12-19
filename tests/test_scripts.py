"""install.sh / repair.sh / uninstall.sh in a throwaway HOME with stubbed systemctl and gdbus."""
import os
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
SCRIPTS = PROJECT / 'scripts'


def write_exe(path, body):
    path.write_text('#!/bin/bash\n' + textwrap.dedent(body))
    path.chmod(0o755)


class ScriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / 'home'
        self.home.mkdir()
        self.stubs = root / 'stubs'
        self.stubs.mkdir()
        self.log = root / 'calls.log'
        # systemctl: remembers enable/start; the overlay never answers on the dead bus below.
        write_exe(self.stubs / 'systemctl', f'''
            echo "systemctl $*" >> {self.log}
            case "$2" in
              is-active|is-failed) exit 3 ;;
              is-enabled) grep -q "enable screen-overlay.service" {self.log} && exit 0 || exit 1 ;;
              show-environment) echo WAYLAND_DISPLAY=wayland-test ;;
            esac
            exit 0
        ''')
        write_exe(self.stubs / 'gdbus', f'echo "gdbus $*" >> {self.log}; exit 1\n')
        self.env = {
            'HOME': str(self.home), 'PATH': f'{self.stubs}:/usr/bin:/bin',
            'HERMES_OVERLAY_SYSTEMCTL': str(self.stubs / 'systemctl'),
            'HERMES_OVERLAY_GDBUS': str(self.stubs / 'gdbus'),
            'DBUS_SESSION_BUS_ADDRESS': f'unix:path={root}/no-bus',   # never reach the real overlay
            'XDG_RUNTIME_DIR': str(root),
        }

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, name, *args, ok=True):
        result = subprocess.run(['bash', str(SCRIPTS / name), *args], env=self.env,
                                capture_output=True, text=True, timeout=120)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def path(self, relative):
        return self.home / relative

    def fake_appimage(self, mounts=True):
        image = Path(self.tmp.name) / 'HermesOverlay-x86_64.AppImage'
        version = 'echo 9.9.9; exit 0' if mounts else 'exit 127'
        write_exe(image, f'''
            case "$1" in
              --version) {version} ;;
              --appimage-extract) mkdir -p squashfs-root; cp "$0" squashfs-root/AppRun
                  sed -i 's/exit 127/echo 9.9.9; exit 0/' squashfs-root/AppRun ;;
              --selftest) echo '{{"ok": true}}' ;;
              *) exit 1 ;;
            esac
        ''')
        return image

    def test_appimage_install_repair_uninstall_keeps_user_data(self):
        image = self.fake_appimage()
        out = self.run_script('install.sh', '--appimage', str(image), '--no-start').stdout
        self.assertIn('appimage mode', out)
        installed = self.path('.local/share/hermes-overlay/HermesOverlay-x86_64.AppImage')
        self.assertTrue(installed.is_file())
        unit = self.path('.config/systemd/user/screen-overlay.service').read_text()
        self.assertIn(f'ExecStart={installed} --service', unit)
        wrapper = self.path('.local/bin/overlay-cli').read_text()
        self.assertIn(f'exec {installed} "$@"', wrapper)
        self.assertIn('Exec=' + str(self.path('.local/bin/overlay-cli')) + ' --open',
                      self.path('.local/share/applications/hermes-overlay.desktop').read_text())
        self.assertIn("MODE='appimage'", self.path('.local/share/hermes-overlay/install.env').read_text())

        # User data that must survive everything but --purge.
        state = self.path('.local/state/hermes-overlay')
        state.mkdir(parents=True)
        (state / 'sessions.json').write_text('{"sessions": []}')
        (state / 'query-history.json').write_text('[broken')
        (state / 'query-history.json').chmod(0o644)

        # Break things, then repair.
        self.path('.local/bin/hermes-overlay').unlink()
        installed.chmod(0o644)
        out = self.run_script('repair.sh').stdout
        self.assertIn('made it executable', out)
        self.assertTrue(self.path('.local/bin/hermes-overlay').exists())
        self.assertFalse((state / 'query-history.json').exists())
        backups = list(state.glob('query-history.json.damaged-*'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)
        self.assertIn('restart screen-overlay.service', self.log.read_text())

        check = self.run_script('repair.sh', '--check', ok=False)
        self.assertIn('the overlay is not running', check.stdout)   # stub service never runs
        self.assertNotIn('outdated', check.stdout)

        out = self.run_script('uninstall.sh').stdout
        self.assertIn('Kept your chats/history', out)
        for gone in ('.config/systemd/user/screen-overlay.service', '.local/bin/overlay-cli',
                     '.local/bin/hermes-overlay', '.local/share/applications/hermes-overlay.desktop',
                     '.local/share/hermes-overlay'):
            self.assertFalse(self.path(gone).exists(), gone)
        self.assertTrue((state / 'sessions.json').exists())
        self.assertIn('org.kde.KGlobalAccel.unregister com.github.ScreenOverlayGTK prompt-clean', self.log.read_text())

        self.run_script('uninstall.sh', '--purge')
        self.assertFalse(state.exists())

    def test_without_fuse_the_appimage_is_unpacked(self):
        out = self.run_script('install.sh', '--appimage', str(self.fake_appimage(mounts=False)), '--no-start').stdout
        self.assertIn('unpacking it instead', out)
        extracted = self.path('.local/share/hermes-overlay/extracted/AppRun')
        self.assertTrue(extracted.is_file())
        self.assertIn(f'ExecStart={extracted} --service',
                      self.path('.config/systemd/user/screen-overlay.service').read_text())

    def test_foreign_launchers_are_left_alone(self):
        bin_dir = self.path('.local/bin')
        bin_dir.mkdir(parents=True)
        (bin_dir / 'overlay-cli').write_text('#!/bin/sh\necho someone else\n')
        out = self.run_script('install.sh', '--appimage', str(self.fake_appimage()), '--no-start').stdout
        self.assertIn('belongs to something else', out)
        self.run_script('uninstall.sh')
        self.assertEqual((bin_dir / 'overlay-cli').read_text(), '#!/bin/sh\necho someone else\n')

    def test_old_source_install_is_recognised_and_migrated(self):
        units = self.path('.config/systemd/user')
        units.mkdir(parents=True)
        (units / 'screen-overlay.service').write_text(f'[Service]\nExecStart={PROJECT}/launcher.sh\n')
        (units / 'screen-overlay-hotkeys.service').write_text('[Service]\nExecStart=/bin/true\n')
        bin_dir = self.path('.local/bin')
        bin_dir.mkdir(parents=True)
        (bin_dir / 'overlay-cli').symlink_to(PROJECT / 'overlay-cli')
        out = self.run_script('install.sh', '--appimage', str(self.fake_appimage()), '--no-start').stdout
        self.assertIn('removed the old screen-overlay-hotkeys.service', out)
        self.assertFalse((bin_dir / 'overlay-cli').is_symlink())   # old symlink replaced by the wrapper
        self.assertTrue((PROJECT / 'overlay-cli').is_file())       # and the project file untouched


if __name__ == '__main__':
    unittest.main()
