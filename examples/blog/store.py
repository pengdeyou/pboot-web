"""示例用的极简存储层（标准库 sqlite3）。

真实项目里这一层通常换成 ORM 或外部数据库，但接口形态一致：
所有方法都是同步的、可在 async 视图里直接调用（数据量小）。
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from datetime import UTC, datetime, timezone
from typing import Any


def hash_password(password: str, salt: bytes | None = None) -> str:
    """生成密码哈希，格式为 ``salt$hash``。"""
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120_000)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """校验密码。"""
    try:
        salt_hex, digest_hex = stored.split("$", 1)
    except ValueError:
        return False
    expected = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt_hex), 120_000
    )
    return expected.hex() == digest_hex


class Store:
    """一个线程安全的内存/文件数据库封装。"""

    def __init__(self, path: str = ":memory:") -> None:
        self.path = path
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._create_schema()

    def _create_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                author TEXT NOT NULL,
                image TEXT,
                created_at TEXT NOT NULL
            );
            """
        )
        self._conn.commit()

    # -- users ----------------------------------------------------------

    def create_user(self, username: str, password: str) -> int:
        cursor = self._conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, hash_password(password)),
        )
        self._conn.commit()
        return int(cursor.lastrowid or 0)

    def get_user(self, username: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        return dict(row) if row else None

    # -- posts ----------------------------------------------------------

    def count_posts(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) AS n FROM posts").fetchone()
        return int(row["n"])

    def list_posts(self, page: int = 1, per_page: int = 10) -> list[dict[str, Any]]:
        offset = max(page - 1, 0) * per_page
        rows = self._conn.execute(
            "SELECT * FROM posts ORDER BY id DESC LIMIT ? OFFSET ?",
            (per_page, offset),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_post(self, post_id: int) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM posts WHERE id = ?", (post_id,)
        ).fetchone()
        return dict(row) if row else None

    def create_post(
        self,
        title: str,
        content: str,
        author: str,
        image: str | None = None,
    ) -> dict[str, Any]:
        created_at = datetime.now(UTC).isoformat(timespec="seconds")
        cursor = self._conn.execute(
            "INSERT INTO posts (title, content, author, image, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (title, content, author, image, created_at),
        )
        self._conn.commit()
        post = self.get_post(int(cursor.lastrowid or 0))
        assert post is not None
        return post

    def delete_post(self, post_id: int) -> bool:
        cursor = self._conn.execute("DELETE FROM posts WHERE id = ?", (post_id,))
        self._conn.commit()
        return cursor.rowcount > 0

    def close(self) -> None:
        self._conn.close()
