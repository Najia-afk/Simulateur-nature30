"""Opaque server-side sessions shared by multiple web workers."""
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager, closing

from flask.sessions import SessionInterface, SessionMixin
from werkzeug.datastructures import CallbackDict


class ServerSession(CallbackDict, SessionMixin):
    def __init__(self, data=None, sid=None):
        super().__init__(data, lambda s: setattr(s, "modified", True))
        self.sid = sid or secrets.token_urlsafe(32)
        self.loaded = sid is not None
        self.modified = False
        self.old_sid = None

    def rotate(self):
        self.old_sid = self.sid
        self.sid = secrets.token_urlsafe(32)
        self.modified = True


class SQLiteSessionInterface(SessionInterface):
    def __init__(self, path):
        self.path = path
        if not os.path.isabs(path):
            raise ValueError("SESSION_DB_PATH doit être absolu")
        # A private directory and database are required; never create a world-readable store.
        fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        if os.name != "nt" and os.stat(path).st_mode & 0o077:
            raise ValueError("La base de sessions doit être privée (mode 0600)")
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS sessions (sid TEXT PRIMARY KEY, data TEXT NOT NULL, expires INTEGER NOT NULL)")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            with db:
                yield db

    def open_session(self, app, request):
        sid = request.cookies.get(self.get_cookie_name(app), "")
        if len(sid) != 43 or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for c in sid):
            return ServerSession()
        with self.connect() as db:
            row = db.execute("SELECT data FROM sessions WHERE sid = ? AND expires > ?", (sid, int(time.time()))).fetchone()
        if row:
            try:
                data = json.loads(row[0])
                if isinstance(data, dict):
                    return ServerSession(data, sid)
            except (ValueError, TypeError):
                pass
        return ServerSession()

    def save_session(self, app, session, response):
        name = self.get_cookie_name(app)
        now = int(time.time())
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
            if session.old_sid:
                db.execute("DELETE FROM sessions WHERE sid = ?", (session.old_sid,))
            if not session:
                db.execute("DELETE FROM sessions WHERE sid = ?", (session.sid,))
                response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="Lax")
                return
            # Do not recreate a session that was concurrently logged out or rotated.
            if session.modified:
                payload = json.dumps(dict(session), separators=(",", ":"))
                expires = now + int(app.permanent_session_lifetime.total_seconds())
                if session.old_sid or not getattr(session, "loaded", False):
                    db.execute("INSERT OR REPLACE INTO sessions VALUES (?, ?, ?)", (session.sid, payload, expires))
                else:
                    db.execute("UPDATE sessions SET data = ?, expires = ? WHERE sid = ?", (payload, expires, session.sid))
        response.set_cookie(name, session.sid, secure=True, httponly=True, samesite="Lax", path="/", max_age=int(app.permanent_session_lifetime.total_seconds()))
