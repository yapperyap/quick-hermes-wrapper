"""Overlay chat sessions: which Hermes session each overlay chat continues, plus its visible history."""
import json
import logging
import os
from pathlib import Path
import tempfile
import time
import uuid

SESSION_LIMIT = 50
TITLE_LENGTH = 40
NAME_LENGTH = 60
TURN_LIMIT = 40          # visible turns kept per chat; Hermes keeps the full context itself
ANSWER_LENGTH = 20000
QUESTION_LENGTH = 4000


def _title(question):
    line = ' '.join(question.split())
    return line if len(line) <= TITLE_LENGTH else line[:TITLE_LENGTH - 1].rstrip() + '…'


def _turn_text(question, answer):
    return f'› {question}\n{answer}'


class SessionStore:
    """Persisted list of overlay chats. The active chat is resumed by default."""

    def __init__(self, path):
        self.path = Path(path)
        self.sessions = []
        self.active_id = None
        self._load()
        if self.active() is None:
            if self.sessions:
                self.active_id = self.ordered()[0]['id']
            else:
                self.new_session(save=False)

    def _load(self):
        try:
            saved = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as error:
            logging.warning('Could not load overlay chat sessions: %s', error)
            return
        if not isinstance(saved, dict) or not isinstance(saved.get('sessions'), list):
            return
        for row in saved['sessions'][-SESSION_LIMIT:]:
            if (isinstance(row, dict) and isinstance(row.get('id'), str)
                    and isinstance(row.get('title'), str)
                    and isinstance(row.get('hermes_session_id') or '', str)):
                turns = row.get('turns') if isinstance(row.get('turns'), list) else []
                self.sessions.append({
                    'id': row['id'], 'title': row['title'],
                    'named': row.get('named') is True,
                    'hermes_session_id': row.get('hermes_session_id') or '',
                    'updated': float(row.get('updated') or 0),
                    'turns': [{'q': turn['q'], 'a': turn['a']} for turn in turns[-TURN_LIMIT:]
                              if isinstance(turn, dict) and isinstance(turn.get('q'), str)
                              and isinstance(turn.get('a'), str)],
                })
        active = saved.get('active')
        if any(row['id'] == active for row in self.sessions):
            self.active_id = active

    def save(self):
        data = json.dumps({'active': self.active_id, 'sessions': self.sessions},
                          ensure_ascii=False).encode('utf-8')
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd, temporary = tempfile.mkstemp(dir=self.path.parent, prefix='.sessions-')
            try:
                with os.fdopen(fd, 'wb') as handle:
                    handle.write(data)
                os.replace(temporary, self.path)
            except BaseException:
                os.unlink(temporary)
                raise
        except OSError as error:
            logging.warning('Could not save overlay chat sessions: %s', error)

    def _row(self, session_id):
        return next((row for row in self.sessions if row['id'] == session_id), None)

    def active(self):
        return self._row(self.active_id)

    def ordered(self):
        """Most recently used first; the dropdown order."""
        return sorted(self.sessions, key=lambda row: row['updated'], reverse=True)

    def new_session(self, save=True):
        current = self.active()
        if current is not None and not current['hermes_session_id'] and not current['turns']:
            # Already on an empty chat; do not pile up blank entries.
            current['updated'] = time.time()
        else:
            current = {'id': uuid.uuid4().hex, 'title': 'New chat', 'named': False,
                       'hermes_session_id': '', 'updated': time.time(), 'turns': []}
            self.sessions.append(current)
            # Drop the oldest chats beyond the limit, never the active one.
            while len(self.sessions) > SESSION_LIMIT:
                oldest = min((row for row in self.sessions if row is not current),
                             key=lambda row: row['updated'])
                self.sessions.remove(oldest)
        self.active_id = current['id']
        if save:
            self.save()
        return current

    def adopt(self, hermes_session_id, title, turns=()):
        """Continue an existing Hermes session in the overlay; reuses a chat already linked to it."""
        row = next((row for row in self.sessions if row['hermes_session_id'] == hermes_session_id), None)
        if row is None:
            title = ' '.join((title or '').split())[:NAME_LENGTH] or 'Hermes session'
            row = {'id': uuid.uuid4().hex, 'title': title, 'named': True,
                   'hermes_session_id': hermes_session_id, 'updated': time.time(),
                   'turns': [{'q': q[:QUESTION_LENGTH], 'a': a[:ANSWER_LENGTH]} for q, a in turns][-TURN_LIMIT:]}
            self.sessions.append(row)
            while len(self.sessions) > SESSION_LIMIT:
                oldest = min((other for other in self.sessions if other is not row), key=lambda other: other['updated'])
                self.sessions.remove(oldest)
        row['updated'] = time.time()
        self.active_id = row['id']
        self.save()
        return row

    def switch(self, session_id):
        row = self._row(session_id)
        if row is None:
            return None
        self.active_id = row['id']
        self.save()
        return row

    def rename(self, session_id, title):
        row = self._row(session_id)
        title = ' '.join(title.split())[:NAME_LENGTH]
        if row is None or not title:
            return False
        row['title'] = title
        row['named'] = True
        self.save()
        return True

    def delete(self, session_id):
        """Remove a chat from the overlay. Hermes' own session store is left untouched."""
        row = self._row(session_id)
        if row is None:
            return
        self.sessions.remove(row)
        if self.active_id == session_id:
            self.active_id = None
            if self.sessions:
                self.active_id = self.ordered()[0]['id']
            else:
                self.new_session(save=False)
        self.save()

    def record_turn(self, session_id, question, hermes_session_id, answer=''):
        """Attach Hermes' session ID and the visible turn so the chat resumes with history."""
        row = self._row(session_id)
        if row is None:
            return
        if not row['named'] and not row['hermes_session_id'] and not row['turns']:
            row['title'] = _title(question)
        if hermes_session_id:
            row['hermes_session_id'] = hermes_session_id
        if answer:
            row['turns'].append({'q': question[:QUESTION_LENGTH], 'a': answer[:ANSWER_LENGTH]})
            del row['turns'][:-TURN_LIMIT]
        row['updated'] = time.time()
        self.save()

    def _pairs(self, session_id, pending):
        row = self._row(session_id)
        pairs = [(turn['q'], turn['a']) for turn in row['turns']] if row else []
        if pending:
            pairs.append(pending)
        return pairs

    def transcript(self, session_id, pending=None):
        """Visible chat history, oldest first. pending is (question, status) for an unanswered turn."""
        return '\n\n'.join(_turn_text(q, a) for q, a in self._pairs(session_id, pending))

    def last_turn(self, session_id, pending=None):
        pairs = self._pairs(session_id, pending)
        return _turn_text(*pairs[-1]) if pairs else ''
