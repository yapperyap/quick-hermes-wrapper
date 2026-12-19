#!/usr/bin/env python3
"""
Global Hotkey Daemon for Wayland (KDE).
Listens for Meta+j (show) and Meta+k (hide) via evdev.
Communicates with overlay via DBus.
Requires: python3-evdev, python3-dbus-next
Run as user service (needs input group access).
"""

import asyncio
import evdev
from evdev import ecodes, categorize
from dbus_next.aio import MessageBus
from dbus_next import BusType
from dbus_next import Message
import sys
import os

# DBus interface for overlay control
OVERLAY_DBUS_NAME = 'com.github.ScreenOverlay'
OVERLAY_DBUS_PATH = '/com/github/ScreenOverlay/Control'
OVERLAY_DBUS_INTERFACE = 'com.github.ScreenOverlay'

# Key codes
KEY_J = ecodes.KEY_J
KEY_K = ecodes.KEY_K
KEY_LEFTMETA = ecodes.KEY_LEFTMETA
KEY_RIGHTMETA = ecodes.KEY_RIGHTMETA


class OverlayDBusClient:
    def __init__(self):
        self.bus = None
       
    async def connect(self):
        self.bus = await MessageBus(bus_type=BusType.SESSION).connect()
        print("Connected to overlay via DBus")
       
    async def _call(self, member):
        if self.bus:
            await self.bus.call(
                Message(
                    destination=OVERLAY_DBUS_NAME,
                    path=OVERLAY_DBUS_PATH,
                    interface=OVERLAY_DBUS_INTERFACE,
                    member=member
                )
            )
   
    async def show(self):
        await self._call('Show')
       
    async def hide(self):
        await self._call('Hide')
       
    async def toggle(self):
        await self._call('Toggle')


class HotkeyDaemon:
    def __init__(self):
        self.keyboard = None
        self.meta_pressed = False
        self.dbus_client = OverlayDBusClient()
       
    def find_keyboard(self):
        """Find a keyboard device that has Meta keys."""
        devices = [evdev.InputDevice(path) for path in evdev.list_devices()]
        for dev in devices:
            caps = dev.capabilities()
            if ecodes.EV_KEY in caps:
                keys = caps[ecodes.EV_KEY]
                if KEY_LEFTMETA in keys or KEY_RIGHTMETA in keys:
                    if KEY_J in keys and KEY_K in keys:
                        print(f"Found keyboard: {dev.path} ({dev.name})")
                        return dev
        return None
       
    async def setup_dbus(self):
        try:
            await self.dbus_client.connect()
        except Exception as e:
            print(f"DBus connection failed: {e}")
            print("Make sure overlay is running first.")
           
    async def grab_device(self):
        """Grab the keyboard device for exclusive access."""
        try:
            self.keyboard.grab()
            print(f"Grabbed {self.keyboard.path}")
        except Exception as e:
            print(f"Failed to grab device (need input group?): {e}")
            return False
        return True
       
    def release_device(self):
        if self.keyboard:
            try:
                self.keyboard.ungrab()
            except:
                pass
               
    async def process_events(self):
        """Main event loop."""
        async for event in self.keyboard.async_read_loop():
            if event.type != ecodes.EV_KEY:
                continue
               
            key_event = categorize(event)
            keycode = key_event.keycode
           
            # Handle Meta keys
            if keycode in (KEY_LEFTMETA, KEY_RIGHTMETA):
                if key_event.keystate == key_event.key_down:
                    self.meta_pressed = True
                elif key_event.keystate == key_event.key_up:
                    self.meta_pressed = False
                continue
               
            # Handle J/K with Meta
            if self.meta_pressed and key_event.keystate == key_event.key_down:
                if keycode == KEY_J:
                    print("Meta+J pressed -> SHOW overlay")
                    await self.dbus_client.show()
                elif keycode == KEY_K:
                    print("Meta+K pressed -> HIDE overlay")
                    await self.dbus_client.hide()
                   
    async def run(self):
        self.keyboard = self.find_keyboard()
        if not self.keyboard:
            print("No suitable keyboard found. Are you in the 'input' group?")
            return 1
           
        await self.setup_dbus()
       
        if not await self.grab_device():
            return 1
           
        try:
            print("Hotkey daemon running. Press Meta+J to show, Meta+K to hide.")
            await self.process_events()
        except KeyboardInterrupt:
            print("\nShutting down...")
        finally:
            self.release_device()
        return 0


async def main():
    daemon = HotkeyDaemon()
    return await daemon.run()


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))