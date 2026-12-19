#!/usr/bin/env python3
"""Cross-platform launcher for Hermes Overlay.

Detects the platform and runs the appropriate backend:
  - Linux: tries GTK4/layer-shell overlay first, falls back to tkinter
  - Windows/macOS: uses the tkinter cross-platform overlay (no Wayland needed)

All data is stored in ./data next to the project folder.
"""
import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
os.chdir(PROJECT_DIR)


def _has_gtk4():
    try:
        import gi  # noqa: F401
        gi.require_version('Gtk4LayerShell', '1.0')
        return True
    except Exception:
        return False


def main():
    import argparse

    parser = argparse.ArgumentParser(description='Hermes Overlay launcher')
    parser.add_argument('--stop', action='store_true', help='stop the overlay')
    parser.add_argument('--status', action='store_true', help='print running status')
    parser.add_argument('--prompt', action='store_true', help='open the question bar')
    parser.add_argument('--backend', choices=['auto', 'gtk', 'tkinter'], default='auto',
                        help='which backend to use')
    args = parser.parse_args()

    if args.backend == 'gtk' or (args.backend == 'auto' and _has_gtk4() and os.name != 'nt'):
        # Linux with GTK4 available
        from overlay import main as gtk_main
        return gtk_main()
    else:
        # Cross-platform tkinter backend (Windows, macOS, or Linux fallback)
        from overlay_crossplatform import main as tk_main
        return tk_main()


if __name__ == '__main__':
    sys.exit(main())
