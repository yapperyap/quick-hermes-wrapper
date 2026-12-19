"""Run a private virtual KWin for GUI tests, never the user's compositor."""
import json, os, signal, subprocess, sys
from pathlib import Path
state=Path(sys.argv[1]); runtime=Path(sys.argv[2]); runtime.mkdir(parents=True,exist_ok=True);runtime.chmod(0o700)
env=dict(os.environ);env.update(XDG_RUNTIME_DIR=str(runtime),QT_QPA_PLATFORM='offscreen',LIBGL_ALWAYS_SOFTWARE='1',XDG_SESSION_TYPE='wayland',XDG_CURRENT_DESKTOP='KDE')
for key in ['DISPLAY','WAYLAND_DISPLAY','LD_PRELOAD']:env.pop(key,None)
state.write_text(json.dumps({'XDG_RUNTIME_DIR':str(runtime),'WAYLAND_DISPLAY':'overlay-test','DBUS_SESSION_BUS_ADDRESS':env['DBUS_SESSION_BUS_ADDRESS']}))
p=subprocess.Popen(['kwin_wayland','--virtual','--width','1024','--height','768','--socket','overlay-test','--no-lockscreen','--no-kactivities'],env=env)
def stop(*_):
 p.terminate()
signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
try:sys.exit(p.wait())
finally:
 if p.poll() is None:p.terminate();p.wait(timeout=10)
