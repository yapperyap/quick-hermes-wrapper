"""Undo the AppImage runtime environment for programs that belong to the host (the hermes CLI).

AppRun records each variable it changes as HERMES_OVERLAY_ORIG_<NAME> (value) or lists it in
HERMES_OVERLAY_UNSET (was not set). Outside the AppImage both are absent and nothing changes.
"""
import os

PREFIX = 'HERMES_OVERLAY_ORIG_'


def host_environment(env=None):
    env = dict(os.environ if env is None else env)
    for name in env.pop('HERMES_OVERLAY_UNSET', '').split():
        env.pop(name, None)
    for key in [key for key in env if key.startswith(PREFIX)]:
        env[key[len(PREFIX):]] = env.pop(key)
    for name in ('APPDIR', 'APPIMAGE', 'ARGV0', 'OWD', 'HERMES_OVERLAY_APPDIR'):
        env.pop(name, None)
    env.pop('LD_PRELOAD', None)
    return env
