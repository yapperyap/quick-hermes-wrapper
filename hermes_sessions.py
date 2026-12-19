"""Read-only listing of Hermes' own sessions so an overlay chat can continue any of them."""
import os
from pathlib import Path
import re
import sqlite3
import subprocess

from host_env import host_environment

LIST_LIMIT = 100
TURN_LIMIT = 40
_GUIDANCE_SPLIT = 'Question:\n'
_NOTICE_PREFIXES = ('[CONTEXT COMPACTION', '[IMPORTANT:', '[Your active task list', '[INTERNAL NOTIFICATION')


def _database():
    home = os.environ.get('HERMES_HOME') or os.path.expanduser('~/.hermes')
    return Path(home) / 'state.db'


def _connect(path):
    connection = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=2)
    connection.execute('PRAGMA query_only = ON')
    return connection


def _question(text):
    """The user's words; the overlay's own sessions start with its answer-format guidance."""
    text = (text or '').strip()
    if text.startswith('Answer the question below for a small desktop overlay') and _GUIDANCE_SPLIT in text:
        text = text.rsplit(_GUIDANCE_SPLIT, 1)[1].strip()
    return text


def _snippet(text, length=60):
    line = ' '.join(text.split())
    return line if len(line) <= length else line[:length - 1].rstrip() + '…'


def list_sessions(limit=LIST_LIMIT, database=None):
    """Most recent first: [{'id', 'title', 'updated', 'messages'}]. Empty when Hermes has no store."""
    path = Path(database) if database else _database()
    if path.exists():
        try:
            return _list_sqlite(path, limit)
        except sqlite3.Error:
            pass
    return _list_cli(limit)


def _list_sqlite(path, limit):
    with _connect(path) as db:
        columns = {row[1] for row in db.execute('PRAGMA table_info(sessions)')}
        where = ['message_count > 0']
        where += [f'coalesce({name}, 0) = 0' for name in ('archived', 'hidden') if name in columns]
        updated = 'coalesce(last_activity_at, started_at)' if 'last_activity_at' in columns else 'started_at'
        rows = db.execute(
            f'SELECT id, title, {updated}, message_count FROM sessions WHERE {" AND ".join(where)} '
            f'ORDER BY {updated} DESC LIMIT ?', (limit,)).fetchall()
        result = []
        for session_id, title, updated_at, count in rows:
            if not title:
                first = db.execute("SELECT content FROM messages WHERE session_id = ? AND role = 'user' "
                                   'ORDER BY id LIMIT 1', (session_id,)).fetchone()
                title = _snippet(_question(first[0] if first else '')) or 'Untitled session'
            result.append({'id': session_id, 'title': _snippet(title), 'updated': float(updated_at or 0),
                           'messages': int(count or 0)})
        return result


def _list_cli(limit):
    try:
        output = subprocess.run(['hermes', 'sessions', 'list', '--limit', str(limit)], capture_output=True,
                                text=True, timeout=30, env=host_environment()).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    result = []
    for line in output.splitlines():
        match = re.match(r'^(.*?)\s{2,}.*?\s(\S+)$', line.rstrip())
        if match and '-' in match.group(2) and not line.startswith('Title'):
            result.append({'id': match.group(2), 'title': match.group(1).strip() or 'Untitled session',
                           'updated': 0.0, 'messages': 0})
    return result


def session_turns(session_id, limit=TURN_LIMIT, database=None):
    """The last visible (question, answer) pairs of a Hermes session, oldest first."""
    path = Path(database) if database else _database()
    if not path.exists():
        return []
    try:
        with _connect(path) as db:
            columns = {row[1] for row in db.execute('PRAGMA table_info(messages)')}
            active = ' AND coalesce(active, 1) = 1' if 'active' in columns else ''
            rows = db.execute(
                'SELECT role, content, tool_calls FROM messages WHERE session_id = ? '
                f"AND role IN ('user', 'assistant'){active} ORDER BY id", (session_id,)).fetchall()
    except sqlite3.Error:
        return []
    turns, question = [], None
    for role, content, tool_calls in rows:
        content = content if isinstance(content, str) else ''
        if role == 'user':
            if content.lstrip().startswith(_NOTICE_PREFIXES):
                continue           # Hermes' own notices, not something the user asked
            question = _question(content) or None
        elif question and content.strip() and not tool_calls:
            turns.append((question, content.strip()))
            question = None
    return turns[-limit:]
