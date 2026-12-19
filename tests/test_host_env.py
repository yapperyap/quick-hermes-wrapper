import os, unittest
from host_env import host_environment


class HostEnvironmentTests(unittest.TestCase):
    def test_appimage_changes_are_undone_for_host_programs(self):
        env = host_environment({
            'PATH': '/usr/bin', 'HOME': '/home/testuser',
            'LD_LIBRARY_PATH': '/tmp/.mount/usr/lib', 'HERMES_OVERLAY_ORIG_LD_LIBRARY_PATH': '/opt/lib',
            'PYTHONHOME': '/tmp/.mount/usr', 'GI_TYPELIB_PATH': '/tmp/.mount/typelibs',
            'HERMES_OVERLAY_UNSET': 'PYTHONHOME GI_TYPELIB_PATH',
            'XDG_DATA_DIRS': '/tmp/.mount/share:/usr/share', 'HERMES_OVERLAY_ORIG_XDG_DATA_DIRS': '/usr/share',
            'LD_PRELOAD': '/tmp/.mount/liblayer.so', 'APPDIR': '/tmp/.mount', 'APPIMAGE': '/x.AppImage',
        })
        self.assertEqual(env, {'PATH': '/usr/bin', 'HOME': '/home/testuser', 'LD_LIBRARY_PATH': '/opt/lib',
                               'XDG_DATA_DIRS': '/usr/share'})

    def test_plain_environment_is_unchanged_except_preload(self):
        self.assertEqual(host_environment({'PATH': '/bin', 'LD_PRELOAD': 'x'}), {'PATH': '/bin'})


if __name__ == '__main__':
    unittest.main()
