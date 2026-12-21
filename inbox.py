"""Private profile-local admission, sliding debounce, provider-ID deduplication and type counters."""

from hashlib import sha256
import fcntl
import json
import logging
import sqlite3
import time

from .settings import MAX_DEBOUNCE

logger = logging.getLogger(__name__)
MAX_PENDING = 1000
MAX_BATCH = 12
DEDUP_SECONDS = 7 * 24 * 60 * 60
AUDIO = "audio"
REJECTED = "rejeitado"


class InboxFull(Exception):
    pass


class Inbox:
    def __init__(self, directory):
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or directory.stat().st_mode & 0o077:
            raise PermissionError("inbox directory must be private")
        self.lock = (directory / "inbox.lock").open("a")
        self.db = None
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.db = sqlite3.connect(directory / "inbox.sqlite3", timeout=0.25)
            self.db.executescript("""
                PRAGMA synchronous = FULL;
                PRAGMA secure_delete = ON;
                CREATE TABLE IF NOT EXISTS messages (
                    seq INTEGER PRIMARY KEY, digest TEXT NOT NULL UNIQUE,
                    sender TEXT, body TEXT, ready_at REAL, first_at REAL,
                    status TEXT NOT NULL, finished_at REAL
                );
                CREATE INDEX IF NOT EXISTS ready_messages ON messages(status, sender, seq);
                -- Per-type counters and the last sanitized structure, read by the dashboard tab.
                CREATE TABLE IF NOT EXISTS received (
                    kind TEXT PRIMARY KEY, total INTEGER NOT NULL, last_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS shapes (
                    kind TEXT PRIMARY KEY, shape TEXT NOT NULL, at REAL NOT NULL
                );
            """)
            # v0.4: provider message ID of a queued audio, resolved and transcribed at dispatch.
            columns = {row[1] for row in self.db.execute("PRAGMA table_info(messages)")}
            if "media" not in columns:
                with self.db:
                    self.db.execute("ALTER TABLE messages ADD COLUMN media TEXT")
            # A prior process may already have admitted these turns to Hermes. Never replay them.
            with self.db:
                self.db.execute("""
                    UPDATE messages SET status='unknown', sender=NULL, body=NULL, media=NULL, finished_at=?
                    WHERE status='running'
                """, (time.time(),))
        except BaseException:
            self.close()
            raise

    def close(self):
        try:
            if self.db is not None:
                self.db.close()
        finally:
            self.lock.close()

    def _count(self, kind, now):
        self.db.execute("""
            INSERT INTO received(kind, total, last_at) VALUES (?, 1, ?)
            ON CONFLICT(kind) DO UPDATE SET total = total + 1, last_at = excluded.last_at
        """, (kind, now))
        if kind != "text":
            logger.info("WhatsApp webhook received a %s message", kind)

    def _store_shape(self, kind, shape, now):
        self.db.execute("""
            INSERT INTO shapes(kind, shape, at) VALUES (?, ?, ?)
            ON CONFLICT(kind) DO UPDATE SET shape = excluded.shape, at = excluded.at
        """, (kind, json.dumps(shape, ensure_ascii=False), now))

    def enqueue(self, messages, debounce, shape=None):
        """Admit new messages; returns how many were queued for the agent.

        Every newly seen provider ID is counted by type. Register-only types are kept as finished
        rows (deduplication only). ``shape`` is stored as the last audio structure when an audio
        message is admitted."""
        now = time.time()
        count = 0
        audio_admitted = False
        with self.db:
            self.db.execute("DELETE FROM messages WHERE finished_at < ?", (now - DEDUP_SECONDS,))
            pending = self.db.execute("SELECT count(*) FROM messages WHERE finished_at IS NULL").fetchone()[0]
            for message in messages:
                key = sha256(message.upstream_id.encode("ascii")).hexdigest()
                if self.db.execute("SELECT 1 FROM messages WHERE digest=?", (key,)).fetchone():
                    continue
                kind = getattr(message, "kind", "text")
                if not getattr(message, "deliver", True):
                    self.db.execute("""
                        INSERT INTO messages(digest, status, finished_at) VALUES (?, 'ignored', ?)
                    """, (key, now))
                    self._count(kind, now)
                    continue
                if pending + count >= MAX_PENDING:
                    raise InboxFull
                first = now
                if debounce:
                    first = self.db.execute("""
                        SELECT coalesce(min(first_at), ?) FROM messages
                        WHERE status='queued' AND sender=? AND ready_at>?
                    """, (now, message.sender, now)).fetchone()[0]
                ready = min(now + debounce, first + MAX_DEBOUNCE)
                if debounce:
                    self.db.execute("""
                        UPDATE messages SET ready_at=?
                        WHERE status='queued' AND sender=? AND ready_at>?
                    """, (ready, message.sender, now))
                self.db.execute("""
                    INSERT INTO messages(digest,sender,body,ready_at,first_at,status,media)
                    VALUES (?, ?, ?, ?, ?, 'queued', ?)
                """, (key, message.sender, message.text, ready, first,
                      message.upstream_id if kind == AUDIO else None))
                self._count(kind, now)
                audio_admitted = audio_admitted or kind == AUDIO
                count += 1
            if audio_admitted and shape is not None:
                self._store_shape(AUDIO, shape, now)
        return count

    def record_rejected(self, shape):
        """Count a POST that passed the path secret but whose JSON was refused, keeping its structure."""
        now = time.time()
        with self.db:
            self._count(REJECTED, now)
            if shape is not None:
                self._store_shape(REJECTED, shape, now)

    def claim(self, busy_senders, debounce):
        now = time.time()
        heads = self.db.execute("""
            SELECT sender, seq FROM messages WHERE seq IN (
                SELECT min(seq) FROM messages WHERE status='queued' GROUP BY sender
            ) AND ready_at<=? ORDER BY seq
        """, (now,))
        sender = next((sender for sender, _ in heads if sender not in busy_senders), None)
        heads.close()
        if sender is None:
            return None
        with self.db:
            rows = self.db.execute("""
                SELECT seq, digest, body, media FROM messages
                WHERE sender=? AND status='queued'
                    AND ready_at=(SELECT ready_at FROM messages WHERE sender=? AND status='queued'
                                  ORDER BY seq LIMIT 1)
                    AND ready_at<=?
                ORDER BY seq LIMIT ?
            """, (sender, sender, now, MAX_BATCH if debounce else 1)).fetchall()
            if not rows:
                return None
            self.db.executemany("UPDATE messages SET status='running' WHERE seq=?", ((row[0],) for row in rows))
        return sender, rows

    def finish(self, rows, status):
        now = time.time()
        with self.db:
            self.db.executemany("""
                UPDATE messages SET status=?, sender=NULL, body=NULL, media=NULL, finished_at=?
                WHERE seq=? AND status='running'
            """, ((status, now, row[0]) for row in rows))
