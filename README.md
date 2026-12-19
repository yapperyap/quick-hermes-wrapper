# Hermes Overlay on KDE Wayland

A small translucent question bar at the bottom left. The answer uses black text with a thin gray outline and no panel background. The question field and answer text pass clicks to the application underneath. Only the settings controls and, for long answers, the narrow scroll strip accept pointer input. Only the open question bar takes keyboard input.

## Use

- Open **Hermes Overlay** in the Plasma app launcher, or press **Meta+Shift+B**. The bar opens together with the current chat's earlier questions and answers, scrolled to the start of the latest one (scroll up in the strip on the right for older turns). If the bar or answer is open, Meta+Shift+B closes it.
- **Ctrl+Meta+Shift+B** opens the same bar without showing any earlier turns. It still continues the same chat, so Hermes keeps the context; only the new answer is shown. `overlay-cli --prompt-clean` does the same.
- Type or paste a question and press **Enter**. The bar closes, focus returns to the underlying app, and the answer appears in the same corner. **Esc** closes any visible overlay, including settings and answers. When the overlay is hidden, Escape is not grabbed.
- In the question field, **Up** recalls older submitted questions and **Down** returns toward your current draft. Recalled questions can be edited before sending. The overlay saves the latest 500 queries locally by default in `${XDG_STATE_HOME:-$HOME/.local/state}/hermes-overlay/query-history.json`; it does not save answers or unsent drafts there.
- Click the **gear** for settings. The top row has **Back**, a **Chat** dropdown, a **rename** (pencil) button, a **delete** (trash) button, and a **new chat** button (chat bubble with a plus). The bottom row has **Provider**, **Model**, **Theme**, **answer text opacity**, **prompt input area opacity**, **settings button opacity**, **K** (keybindings), **preferences** (sliders icon) and **quit** (click twice). Open dropdown lists show full names; long ones scroll sideways (Shift+wheel, touchpad, or the scroll bar).
- **Chat dropdown and Hermes sessions:** below your overlay chats it lists your 100 most recent Hermes sessions (from the CLI, Telegram, and so on), marked `Hermes:`. Type to search, then pick one: the overlay continues that Hermes session, shows its last 40 questions and answers, and keeps it in the list as a chat.
- **Preferences** (sliders icon, or `overlay-cli --preferences`): theme, answer text opacity, prompt input area opacity, settings button opacity, answer text size, question bar text size, scroll bar width, largest answer width and height (% of the screen), question bar width, offset from the left and bottom screen edges, **drag to reposition** (shows a grip on the bar's left: drag it and a dashed outline shows where the bar lands), **keep the bar open and clickable after sending** (keep typing follow-up questions and use the bar's buttons; Esc still closes it), and whether Meta+Shift+B shows the chat history. Every change applies immediately and is saved in `appearance.json`; **Reset to defaults** restores the original look.
- **Quit:** the quit button in settings (click twice), `overlay-cli --quit`, or `./start.sh --stop`. An installed service stays stopped until the next login or `systemctl --user start screen-overlay`.
- Rename: click the pencil, type a name, and press Enter (Esc cancels just the rename). Custom names are kept even after more questions.
- Delete: click the trash button; it turns red, and a second click within 4 seconds removes the chat from the overlay. The next most recent chat becomes current. The conversation is not deleted from Hermes' own session history.
- Chats: every question continues the current chat, so Hermes has the context of earlier questions in it. This includes after reopening the overlay or restarting it, since the last-used chat is remembered. Pick another chat from the **Chat** dropdown to switch to it. Click the **new chat** button to start a chat with no earlier context; it is titled after its first question. The 50 most recent chats are kept in `${XDG_STATE_HOME:-$HOME/.local/state}/hermes-overlay/sessions.json`, which stores titles, Hermes session IDs and the last 40 visible questions and answers per chat (private file, mode 0600). Hermes keeps the full conversation context in its own session store. If a chat's Hermes session was deleted, the next question quietly starts a fresh one.
- The model list follows the chosen provider. **Back** applies the selections and restores your draft. The default provider and model use the active Hermes profile; overrides stay active until changed or the overlay service restarts. The theme defaults to Light, and choosing Dark is saved separately from Hermes and from Plasma's theme.
- If Hermes or its provider fails (for example a rate limit), the overlay shows Hermes' own explanation.
- By default the answer is at most **20% of its monitor's width** and **30% of its height** (see Preferences). For long answers, wheel-scroll on the narrow right-hand scroll strip, or click the strip to jump. The answer text remains click-through.
- **Meta+J** shows the last answer and **Meta+K** hides both windows. A running question may still finish after you hide the overlay; Meta+J brings the result back.

Hermes is prompted to give just the answer, including the choice letter and text for multiple choice. It shows work or explains the answer only if the question asks for it. Equations use the existing local MathJax renderer. Each question is a separate Hermes one-shot request through the active Hermes profile.

## Keybindings

The overlay registers these global shortcuts with Plasma while it runs:

| Action | Default | How to change |
|---|---|---|
| Ask Hermes (open bar with chat history) | Meta+Shift+B | Keybindings window (K button in settings) |
| Ask Hermes without showing chat | Ctrl+Meta+Shift+B | Keybindings window |
| Show last answer | Meta+J | Keybindings window |
| Hide overlay | Meta+K | Keybindings window |
| Open overlay preferences | (none) | Keybindings window |
| Quit Hermes Overlay | (none) | Keybindings window |
| Dismiss visible overlay | Escape | Built-in, not configurable |

Open the Keybindings window by clicking **K** in the settings gear row, or run `overlay-cli --keybindings`. Click a shortcut, then press the new keys (Esc cancels, Backspace clears it). Plasma's shortcuts are paused while recording, so even a key already taken by another app reaches the window. Taken keys are refused with the name of their owner. The undo arrow puts the default back.

Custom keys are saved in `shortcuts.json` (in your config folder, or in `--data DIR` for portable mode) and also show up in Plasma's Shortcuts settings under *Hermes Overlay*. "Open overlay preferences" and "Quit Hermes Overlay" start without a key.

## Day-to-day use (contained mode)

For daily use, run the scripts from the `scripts/` folder. Nothing is installed system-wide; all data stays in `./data` next to the project.

**Linux / macOS:**
```bash
scripts/linux/start.sh                 # start the overlay in the background (GTK4 backend)
scripts/linux/start.sh --stop          # quit it
scripts/linux/start.sh --status        # print whether it runs
scripts/linux/start.sh --foreground    # run in this terminal
scripts/linux/start.sh --prompt        # open the question bar
scripts/linux/install.sh               # check dependencies and make scripts executable
python launch.py                       # cross-platform tkinter backend (no Wayland needed)
```

**Windows (native):**
```cmd
scripts/windows/install.bat            # check prerequisites (Python, GTK4, Node.js, Hermes)
scripts/windows/start.bat              # start the overlay (tkinter backend, no WSL needed)
scripts/windows/stop.bat               # stop the overlay
scripts/windows/status.bat             # print whether it runs
```

Hermes Overlay now runs natively on Windows using a tkinter-based backend (Python standard library), so no Wayland session or WSL is required. On Linux, the GTK4/layer-shell backend is used by default for the full-featured daemon mode; the tkinter backend is available via `python launch.py` as a lightweight fallback.

### First-time setup on a new system

Copy the whole folder to the target machine, then run:

```bash
scripts/linux/install.sh --check       # see what is installed and what is missing
scripts/linux/install.sh               # install missing dependencies (where supported)
scripts/linux/start.sh                 # run the overlay
```

`scripts/linux/install.sh` checks for python3, GTK4 + PyGObject, gtk4-layer-shell, nodejs (MathJax), python cairo, python dbus-next, the Hermes CLI, and a Wayland display. It reports what is missing and offers distribution-specific install commands where it can detect your package manager (pacman, apt-get, dnf).

## Install, uninstall and repair

The recommended install is the AppImage. It bundles its own GTK 4, gtk4-layer-shell, Python, librsvg and Node, so no system packages are needed. The host provides only glibc 2.39 or newer, the graphics drivers, fontconfig, and a Wayland compositor with layer-shell, such as KDE Plasma. Questions still go to your installed `hermes` CLI.

    packaging/build-appimage.sh                     # builds dist/HermesOverlay-x86_64.AppImage (needs Docker)
    dist/HermesOverlay-x86_64.AppImage --install    # or: projectscripts/install.sh --appimage
    hermes-overlay --repair                         # or: projectscripts/repair.sh   (--check only reports)
    hermes-overlay --uninstall                      # or: projectscripts/uninstall.sh (--purge also deletes chats/history/settings)

What each script does:

- **install** (projectscripts/install.sh) copies the AppImage to `~/.local/share/hermes-overlay/` and writes the `screen-overlay` systemd user service. It also writes the `~/.local/bin/overlay-cli` and `~/.local/bin/hermes-overlay` launchers, the app-menu entry and the icon, then starts the overlay. If the AppImage cannot mount itself because FUSE is missing, install unpacks it instead. `projectscripts/install.sh --source` instead runs from this checkout with system packages (`--install-deps` installs them with sudo). The installer refuses to restart while a question is open or being answered.
- **repair** (projectscripts/repair.sh) checks the program, a bundled self-test, the service unit, the launchers, the Wayland session environment, the service state and crashes, the KDE shortcut ownership, and the saved JSON files. It fixes whatever is wrong. A damaged chats or history file is moved aside, never deleted. It never restarts the overlay while you are using it.
- **uninstall** (projectscripts/uninstall.sh) removes everything the installer added and releases the KDE shortcuts. It keeps chats, query history and settings unless you pass `--purge`. It never touches this checkout or Hermes' own session history.

The AppImage is also the command line: `HermesOverlay-x86_64.AppImage --prompt | --prompt-clean | --show | --hide | --state | --selftest | --version`.

## Transparency settings

Three opacity controls are independent:

- **Answer text opacity** (`text_opacity`): the chat answer area (default 32%, nearly invisible).
- **Prompt input area opacity** (`prompt_opacity`): the question input field background (default 70%).
- **Settings button opacity** (`button_opacity`): the settings gear and control buttons (default 100%).

Each can be set from 0% (fully transparent) to 100% (fully opaque) in Preferences. Changes apply immediately.

## Troubleshooting

The service registers its global shortcuts with KGlobalAccel when Plasma is ready and reattaches to its own bindings after a restart. If another component owns a key, the service leaves it alone and logs the conflict. Keybinds do not require any particular app to have focus, but Plasma may block them on the lock screen or when global shortcuts are inhibited. There is no need to grant input-device access or run the legacy evdev daemon on KDE.

    ./overlay-cli --prompt
    ./overlay-cli --show
    ./overlay-cli --hide
    ./overlay-cli --state
    journalctl --user -u screen-overlay -n 20

To check local math rendering without querying a model:

    ./overlay-cli --text 'Energy: $E=mc^2$ and $\\frac{1}{2}mv^2$'
    ./overlay-cli --show

The CLI uses the installed `hermes chat` wrapper. If you get no answer, check the selected IDs, authorizations, and `hermes chat` in your terminal. The overlay never requests an API key. Do not put keys in the model or provider fields.

## Verification

    /usr/bin/python3 -m unittest discover -v
    bash tests/run_wayland.sh
    OVERLAY_APPIMAGE=dist/HermesOverlay-x86_64.AppImage bash tests/run_wayland.sh tests.test_appimage_live

The Wayland tests use a temporary configuration, private D-Bus session, and virtual KWin compositor. They exercise Meta+Shift+B, Ctrl+Meta+Shift+B, Meta+J, and Meta+K via key injection, focus, mouse click-through, a live harmless Hermes query, and passing an explicit provider/model to the CLI. `tests.test_appimage_live` starts the built AppImage on the same private display, types a question, and checks that the hermes CLI receives the host environment. `tests.test_scripts` runs install, repair and uninstall in a throwaway home with stubbed systemctl. `TMPDIR` must point at a private scratch directory. The regular test discovery skips the Wayland cases outside the isolated display.

## Platform support

The overlay targets Linux Wayland compositors with wlr-layer-shell support (KDE Plasma, Sway, Hyprland, etc.). GTK4 and gtk4-layer-shell are required. On macOS or Windows, GTK4 can be installed but the layer-shell backend requires a Wayland session (for example via WSL2 on Windows or a nested Wayland compositor on macOS).
