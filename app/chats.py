"""Чаты на диске: %APPDATA%\\LocalAI\\chats\\<id>.json, по файлу на чат.

До версии 1.1 они лежали в localStorage окна: не больше ~5 МБ и 50 чатов, да ещё привязаны к порту сервера.
Повреждённый файл пропускаем, но не удаляем.

Группы — отдельным файлом _groups.json там же: {"groups": [{id, name, collapsed}], "of": {чат: группа}}. Сами чаты о группах
не знают: сохранение чата группу не сбивает, без файла групп все чаты просто в общем списке, а версия 1.2 его пропускает.
Имя с «_» не может совпасть с id чата. Рядом лежит прошлая версия (.bak) — на случай, если файл испортится."""
import json
import os
import re
import threading

import engine

DIR = os.path.join(engine.DATA_DIR, "chats-demo" if engine.DEMO else "chats")
ID = re.compile(r"[a-z0-9]{1,24}")
GROUPS = os.path.join(DIR, "_groups.json")
NAME_MAX = 60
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
        if not n.endswith(".json") or n.startswith("_"):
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


def _write(path, data):
    os.makedirs(DIR, exist_ok=True)
    with open(path + ".tmp", "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + ".tmp", path)   # целиком или никак: обрыв записи не портит прежний файл


def save(c):
    if not _valid(c):
        raise ValueError("bad_chat")
    path = _path(c.get("id"))
    data = json.dumps(c, ensure_ascii=False).encode("utf-8", "replace")
    with _lock:
        _write(path, data)


def delete(cid):
    with _lock:
        try:
            os.remove(_path(cid))
        except FileNotFoundError:
            pass


def _clean_groups(data):
    """Только то, что понимаем: одна испорченная запись не должна стоить остальных групп."""
    if not isinstance(data, dict) or not isinstance(data.get("groups"), list):
        raise ValueError("bad_groups")
    groups, ids = [], set()
    for g in data["groups"]:
        if not isinstance(g, dict) or not isinstance(g.get("id"), str) or not isinstance(g.get("name"), str):
            continue
        name = " ".join(g["name"].split())[:NAME_MAX]
        if name and ID.fullmatch(g["id"]) and g["id"] not in ids:
            ids.add(g["id"])
            groups.append({"id": g["id"], "name": name, "collapsed": bool(g.get("collapsed"))})
    of = data.get("of") if isinstance(data.get("of"), dict) else {}
    return {"groups": groups, "of": {c: g for c, g in of.items() if ID.fullmatch(c) and isinstance(g, str) and g in ids}}


def _read_groups(path):
    try:
        with open(path, encoding="utf-8") as f:
            return _clean_groups(json.load(f))
    except (OSError, ValueError, RecursionError):
        return None


def load_groups():
    with _lock:
        data = _read_groups(GROUPS) or _read_groups(GROUPS + ".bak") or {"groups": [], "of": {}}
    # Чаты могли удалить без нас (версия 1.2, проводник).
    data["of"] = {c: g for c, g in data["of"].items() if os.path.exists(_path(c))}
    return data


def save_groups(data):
    raw = json.dumps(_clean_groups(data), ensure_ascii=False).encode("utf-8", "replace")
    with _lock:
        if _read_groups(GROUPS):   # испорченным файлом хорошую копию не затираем
            os.replace(GROUPS, GROUPS + ".bak")
        _write(GROUPS, raw)
