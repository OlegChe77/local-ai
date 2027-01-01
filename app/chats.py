"""Чаты на диске: %APPDATA%\\LocalAI\\chats\\<id>.json, по файлу на чат.

До версии 1.1 они лежали в localStorage окна: не больше ~5 МБ и 50 чатов, да ещё привязаны к порту сервера.
Повреждённый файл пропускаем, но не удаляем."""
import json
import os
import re
import threading

import engine

DIR = os.path.join(engine.DATA_DIR, "chats-demo" if engine.DEMO else "chats")
ID = re.compile(r"[a-z0-9]{1,24}")
_lock = threading.Lock()


def _path(cid):
    if not isinstance(cid, str) or not ID.fullmatch(cid):
        raise ValueError("bad_id")
    return os.path.join(DIR, cid + ".json")


def _valid(c):
    return isinstance(c, dict) and isinstance(c.get("messages"), list) and isinstance(c.get("title"), str)


def load():
    """Все чаты, новые сверху."""
    out = []
    try:
        names = os.listdir(DIR)
    except OSError:
        return out
    for n in names:
        if not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(DIR, n), encoding="utf-8") as f:
                c = json.load(f)
        except (OSError, ValueError):
            continue
        if _valid(c) and c.get("id") == n[:-5]:
            out.append(c)
    # id — время создания в base36, у всех одной длины; created есть у перенесённых и новых.
    return sorted(out, key=lambda c: (c.get("created") or 0, c["id"]), reverse=True)


def save(c):
    if not _valid(c):
        raise ValueError("bad_chat")
    path = _path(c.get("id"))
    data = json.dumps(c, ensure_ascii=False).encode("utf-8", "replace")
    with _lock:
        os.makedirs(DIR, exist_ok=True)
        with open(path + ".tmp", "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(path + ".tmp", path)   # целиком или никак: обрыв записи не портит прежний файл


def delete(cid):
    with _lock:
        try:
            os.remove(_path(cid))
        except FileNotFoundError:
            pass
