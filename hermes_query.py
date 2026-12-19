"""Send one question through the installed Hermes CLI, not a separate provider."""
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess

from host_env import host_environment


GUIDANCE = r'''Answer the question below for a small desktop overlay. Use plain text and short lines, not Markdown headings, bold, code fences, or tables. Use $...$ or \[...\] for equations.
By default show only the answer, with no unsolicited explanation, calculations, steps, or distractor analysis. For multiple choice give the choice letter and text. For free response give the requested result for each part. Include work, a proof, or a concise explanation only if the user explicitly asks for it, including when the question itself asks to explain or justify. If information is missing, say what is needed instead of guessing.

Question:
'''


def _hermes_environment():
    executable = os.environ.get('SCREEN_OVERLAY_HERMES') or shutil.which('hermes')
    if executable is None:
        executable = str(Path.home() / '.local/bin/hermes')
    # Hermes is a host program: give it the host environment, not the AppImage's.
    env = host_environment()
    if not os.environ.get('SCREEN_OVERLAY_HERMES'):
        executable = shutil.which('hermes', path=env.get('PATH')) or executable
    return executable, env


def load_catalog():
    executable, env = _hermes_environment()
    project = Path(__file__).resolve().parent
    try:
        runtime = subprocess.run(
            [executable, '--run-module', 'site'], cwd=project, env=env,
            capture_output=True, text=True, timeout=8, check=True,
        )
        # The isolated Hermes launcher ignores PYTHONPATH. Use its own virtualenv,
        # including the source checkout on git installs, instead of GTK's Python.
        paths = [Path(entry) for entry in ast.literal_eval(runtime.stdout.split('sys.path = ', 1)[1].split('\n]', 1)[0] + '\n]')]
        python = next(path.parents[2] / 'bin/python' for path in paths
                      if path.name == 'site-packages' and (path.parents[2] / 'pyvenv.cfg').is_file())
        source = next((str(path) for path in paths if (path / 'hermes_cli' / 'config.py').is_file()), '')
        completed = subprocess.run(
            [str(python), '-I', str(project / 'hermes_overlay_catalog.py'), source], cwd=project, env=env,
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=18, check=True,
        )
        marker = 'OVERLAY_CATALOG '
        return next(json.loads(line[len(marker):]) for line in completed.stdout.splitlines() if line.startswith(marker))
    except (OSError, subprocess.SubprocessError, ValueError, SyntaxError, IndexError, StopIteration) as error:
        raise RuntimeError('Could not load the Hermes provider catalog.') from error


class HermesUnavailable(RuntimeError):
    """Hermes or its provider failed; retrying without --resume would not help."""


class SessionMissing(RuntimeError):
    """The saved Hermes session no longer exists."""


def ask(question, provider='', model='', resume=''):
    """Return (answer, hermes_session_id). With resume, continue that Hermes session."""
    if resume:
        try:
            return _ask(question, provider, model, resume)
        except SessionMissing:
            # The saved session may have been deleted or pruned; start a fresh one
            # instead of leaving the chat unusable.
            pass
    return _ask(question, provider, model, '')


def _ask(question, provider, model, resume):
    executable, env = _hermes_environment()
    command = [executable, 'chat', '--query-file', '-', '--oneshot', '-Q', '--format', 'stream-json']
    if provider:
        command.append(f'--provider={provider}')
    if model:
        command.append(f'--model={model}')
    if resume:
        command.append(f'--resume={resume}')
    try:
        result = subprocess.run(
            command,
            input=GUIDANCE + question, encoding='utf-8', errors='replace',
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120,
            cwd=Path(__file__).resolve().parent, env=env,
        )
    except FileNotFoundError as error:
        raise HermesUnavailable('Hermes CLI was not found.') from error
    except subprocess.TimeoutExpired as error:
        raise HermesUnavailable('Hermes did not answer within two minutes.') from error
    except OSError as error:
        raise HermesUnavailable('Could not launch Hermes.') from error
    for line in reversed(result.stdout.split('\n')):
        if not line.startswith('{'):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get('type') == 'result':
            text = event.get('text')
            if result.returncode == 0 and event.get('exit_code') == 0 and isinstance(text, str) and text.strip():
                session_id = event.get('session_id')
                return text.strip(), session_id if isinstance(session_id, str) else ''
            reason = event.get('error') or text
            if isinstance(reason, str) and reason.strip():
                reason = reason.strip()
                if resume and reason.startswith('No session found'):
                    raise SessionMissing(reason)
                # Show Hermes' own explanation (for example a provider rate limit).
                summary = reason.split('\n\n', 1)[0]
                raise HermesUnavailable(summary if len(summary) <= 300 else summary[:299] + '…')
            break
    if provider or model:
        raise RuntimeError('Hermes returned no answer. Check the provider ID, model ID, and Hermes sign-in.')
    raise RuntimeError('Hermes returned no answer. Check that Hermes chat works in your terminal.')
