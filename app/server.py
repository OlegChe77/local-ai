"""Локальный HTTP-сервер: отдаёт интерфейс и JSON API. Только 127.0.0.1 + токен сессии."""
import json
import mimetypes
import os
import re
import secrets
import socket
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import catalog
import chats
import docs
import engine
import hf
import hw
import updater

DONATE_URL = "https://dalink.to/olegche"
CONTACT_URL = "https://t.me/ZeroCool77"
WEBVIEW2_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"
UI_DIR = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "ui")
TOKEN = secrets.token_urlsafe(24)

DEMO_HELPERS = {   # имитация ответов помощников: (ru, en)
    "translate": ("Good morning, colleagues! *(демо: перевод имитирован)*", "Доброе утро, коллеги! *(demo: simulated translation)*"),
    "fix": ("Здравствуйте, я хотел бы узнать, когда будет готов заказ.\n\n**Исправлено:**\n- запятые и опечатки *(демо: ответ имитирован)*",
            "Hello, I would like to know when the order will be ready.\n\n**Corrected:**\n- commas and typos *(demo: simulated reply)*"),
    "summary": ("Коротко о главном *(демо: ответ имитирован)*:\n- срок — до 20 октября\n- стоимость — 184 000 ₽",
                "In short *(demo: simulated reply)*:\n- deadline: October 20\n- cost: 184,000 ₽"),
    "letter": ("**Тема:** Просьба о тишине после 22:00\n\nЗдравствуйте!\n\nПожалуйста, не шумите после 22:00. Спасибо за понимание!\n\n[Ваше имя] *(демо)*",
               "**Subject:** Quiet hours after 10 pm\n\nHello,\n\nPlease keep the noise down after 10 pm. Thank you!\n\n[Your name] *(demo)*"),
    "code": ("Код выводит приветствие на экран *(демо: ответ имитирован)*:\n\n```python\nprint('hello')\n```",
             "The code prints a greeting *(demo: simulated reply)*:\n\n```python\nprint('hello')\n```")}
_hw_cache = {}
_updates = {"t": 0.0, "data": None}
UPDATES_TTL = 3600
pages = {}       # метка страницы (?w=) → время последнего /api/ping; простилась — метки нет. «win» — своё окно программы
requested = {}   # метка → время запроса самой страницы
fallback = False   # своё окно не открылось, страница — в браузере (window.py)
quit_event = threading.Event()   # страница просит закрыть программу (после полного удаления)


def _mark(query):
    w = urllib.parse.parse_qs(query).get("w", [""])[0]
    return w if re.fullmatch(r"win|b\d", w) else ""   # "" — адрес открыли вручную


def last_signal():
    """Когда последний раз отзывалась страница в браузере; None — таких нет или все закрыты."""
    return max((t for w, t in list(pages.items()) if w != "win"), default=None)


def page_alive():
    t = last_signal()
    return t is not None and time.monotonic() - t < 10


def get_hw(refresh=False):
    if refresh or "hw" not in _hw_cache:
        _hw_cache["hw"] = hw.detect()
    return _hw_cache["hw"]


def pc():
    """Железо, место и наличие Ollama — для оценки моделей с Hugging Face."""
    paths = engine.paths()
    return hf.PC(dict(get_hw(), disk_free_gb=free_gb(paths)), engine.status()["installed"],
                 None if paths["same_drive"] else paths["engine"]["free_gb"])


def free_gb(paths):
    """Место под модели; на другом компьютере мы его не знаем и не мешаем."""
    return paths["models"]["free_gb"] if engine.ADDR.local() else 1e6


def build_state(refresh=False):
    engine.wake()
    eng = engine.status()
    paths = engine.paths()
    info = dict(get_hw(refresh), disk_free_gb=paths["models"]["free_gb"])
    return {
        "hw": info,
        "engine": eng,
        "paths": paths,
        "address": engine.address_info(),
        "installed": [dict(m, mode=catalog.rate(m, info)) for m in engine.models()],
        "models": catalog.recommend(dict(info, disk_free_gb=free_gb(paths)), eng["installed"],
                                    None if paths["same_drive"] else paths["engine"]["free_gb"]),
        "demo": engine.DEMO,
        "version": engine.APP_VERSION,
        "fallback": fallback,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "LocalAI"
    # HTTP/1.1: поток чата идёт chunked — WebView2/антивирус не ждут конца соединения, чтобы показать ответ.
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # --- утилиты ---
    def _send(self, code, body=b"", ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode())

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _guard(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            self.close_connection = True  # тело запроса не прочитано — соединение не переиспользуем
            self._send(403, b"forbidden", "text/plain")
            return False
        if self.path.startswith("/api/") and self.headers.get("X-Token") != TOKEN:
            self.close_connection = True
            self._json({"error": "forbidden"}, 403)
            return False
        return True

    # --- маршруты ---
    def do_GET(self):
        if not self._guard():
            return
        path, _, query = self.path.partition("?")
        if path == "/api/state":
            return self._json(build_state("refresh" in query))
        if path == "/api/model":
            name = urllib.parse.parse_qs(query).get("name", [""])[0]
            info = engine.model_info(name)
            return self._json(info or {"error": "not_found"}, 200 if info else 404)
        if path == "/api/ctx":
            q = urllib.parse.parse_qs(query)
            try:
                return self._json({"fit": engine.ctx_fit(q.get("name", [""])[0], get_hw(), q.get("value", ["auto"])[0])})
            except ValueError:
                return self._json({"fit": None})
        if path == "/api/updates":
            # Сеть (GitHub, реестр Ollama) — не чаще раза в час, если не попросили явно.
            if "force" in query or not _updates["data"] or time.time() - _updates["t"] > UPDATES_TTL:
                _updates["data"], _updates["t"] = engine.check_updates(), time.time()
            return self._json(_updates["data"])
        if path == "/api/hf":
            return self._json(hf.search(urllib.parse.parse_qs(query).get("q", [""])[0], pc()))
        if path == "/api/job":
            return self._json(engine.current_job())
        if path == "/api/chats":
            return self._json(chats.load())
        if path == "/api/chats/groups":
            return self._json(chats.load_groups())
        if path == "/api/docs":
            try:
                return self._json(docs.status("check" in query))
            except (OSError, sqlite3.Error) as e:
                return self._json({"error": f"docs_db:{e}"}, 500)
        if path == "/api/app-update":
            return self._json(updater.status())
        if path == "/api/uninstall":
            return self._json(engine.uninstall_info())
        if path == "/api/ping":
            pages[_mark(query)] = time.monotonic()
            return self._json({"ok": True})
        rel = "index.html" if path == "/" else path.lstrip("/")
        full = os.path.normpath(os.path.join(UI_DIR, rel))
        if not full.startswith(UI_DIR) or not os.path.isfile(full):
            return self._send(404, b"not found", "text/plain")
        data = open(full, "rb").read()
        if rel == "index.html":
            requested[_mark(query)] = time.monotonic()
            data = data.replace(b"__TOKEN__", TOKEN.encode())
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        self._send(200, data, ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") else ""))

    def do_POST(self):
        if not self._guard():
            return
        data = self._body()
        if self.path == "/api/setup":
            model = data.get("model", "")
            if model not in catalog.BY_ID and not hf.NAME.fullmatch(model):
                return self._json({"error": "unknown_model"}, 400)
            return self._json({"started": engine.start_setup(model)})
        if self.path == "/api/hf/check":
            return self._json(hf.check(data.get("id", ""), data.get("file", ""), pc()))
        if self.path == "/api/hf/page":
            ref = hf.parse(data.get("id", ""))
            if ref:
                webbrowser.open(f"{hf.SITE}/{ref['id']}")
            return self._json({"ok": bool(ref)})
        if self.path == "/api/update":
            model = data.get("model")
            if model and model not in {m["id"] for m in engine.models()}:
                return self._json({"error": "unknown_model"}, 400)
            if not model and engine.custom():
                return self._json({"error": "addr_foreign"})
            _updates["data"] = None
            return self._json({"started": engine.start_update(model)})
        if self.path in ("/api/address/check", "/api/address"):
            if self.path == "/api/address/check":
                return self._json(engine.check_address(data.get("url", "")))
            _updates["data"] = None
            return self._json(engine.set_address(data.get("url") or engine.DEFAULT_URL, bool(data.get("remote_ok"))))
        if self.path == "/api/ctx":
            try:
                engine.set_ctx(data.get("model", ""), data.get("value"))
            except (ValueError, OSError) as e:
                return self._json({"ok": False, "error": str(e)})
            return self._json({"ok": True, "ctx_cfg": engine.ctx_config(data.get("model", ""))})
        if self.path in ("/api/paths/check", "/api/paths"):
            kind = data.get("kind")
            if kind not in ("engine", "models"):
                return self._json({"error": "bad_kind"}, 400)
            if engine.custom():
                return self._json({"ok": False, "error": "addr_foreign"})
            chk = engine.check_dir(kind, data.get("path", ""))
            if self.path == "/api/paths/check" or not chk["ok"]:
                return self._json(chk)
            if chk["same"]:
                return self._json({"ok": True, "job": False})
            if kind == "engine":
                ok = engine.set_engine_dir(chk["path"])
                return self._json({"ok": ok, "job": ok and engine.status()["installed"], **({} if ok else {"error": "busy"})})
            move = bool(data.get("move"))
            try:
                ok = engine.set_models_dir(chk["path"], move)
            except RuntimeError as e:   # файлы держит чужая Ollama
                return self._json({"ok": False, "error": str(e)})
            return self._json({"ok": ok, "job": ok and move, **({} if ok else {"error": "busy"})})
        if self.path == "/api/cancel":
            engine.cancel()
            return self._json({"ok": True})
        if self.path == "/api/delete":
            return self._json({"ok": engine.delete_model(data.get("model", ""))})
        if self.path == "/api/uninstall":
            return self._json({"started": engine.start_uninstall(data.get("parts") or [])})
        if self.path == "/api/quit":
            if not engine.DEMO:
                quit_event.set()
            return self._json({"ok": not engine.DEMO})
        if self.path.partition("?")[0] == "/api/bye":   # страницу в браузере закрывают или перезагружают
            pages.pop(_mark(self.path.partition("?")[2]), None)
            return self._json({"ok": True})
        if self.path in ("/api/help", "/api/contacts", "/api/webview2"):
            webbrowser.open({"/api/help": DONATE_URL, "/api/contacts": CONTACT_URL}.get(self.path, WEBVIEW2_URL))
            return self._json({"ok": True})
        if self.path in ("/api/chats/save", "/api/chats/delete", "/api/chats/groups"):
            try:
                if self.path.endswith("groups"):
                    chats.save_groups(data)
                else:
                    chats.save(data) if self.path.endswith("save") else chats.delete(data.get("id"))
            except (OSError, ValueError) as e:
                return self._json({"ok": False, "error": str(e)}, 500 if isinstance(e, OSError) else 400)
            return self._json({"ok": True})
        if self.path.startswith("/api/docs/"):
            return self._docs(self.path[len("/api/docs/"):], data)
        if self.path == "/api/app-update":
            if data.get("page") or not updater.status()["auto"]:
                webbrowser.open(updater.PAGE_URL)
                return self._json({"started": False, "page": True})
            job = engine.current_job()
            if job and job["state"] == "running":
                return self._json({"started": False, "error": "busy"})
            return self._json({"started": updater.start_apply(quit_event.set)})
        if self.path == "/api/chat":
            return self._chat(data)
        self._send(404, b"not found", "text/plain")

    def _docs(self, action, data):
        try:
            if action == "index":
                path = docs.check_dir(data.get("path"))
                if not path:
                    return self._json({"error": "docs_folder"})
                return self._json({"ok": True, "path": path} if data.get("check") else
                                  {"started": docs.start(path)})
            job = engine.current_job()
            if action == "delete":
                if job and job["state"] == "running" and job["kind"] == "docs":
                    return self._json({"error": "busy"})
                docs.delete(bool(data.get("model")))
                return self._json({"ok": True})
            if action == "open":
                err = docs.open_file(data.get("path"))
                return self._json({"error": err} if err else {"ok": True})
        except (OSError, sqlite3.Error) as e:
            return self._json({"error": f"docs_db:{e}"})
        self._send(404, b"not found", "text/plain")

    def _chat(self, data):
        model = data.get("model", "")
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def chunk(b):
            self.wfile.write(b"%x\r\n%s\r\n" % (len(b), b))
            self.wfile.flush()

        def emit(obj):
            chunk(json.dumps(obj, ensure_ascii=False).encode() + b"\n")

        try:
            self._chat_stream(data, model, chunk, emit)
            chunk(b"")  # конец chunked-ответа
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def _chat_stream(self, data, model, chunk, emit):
        try:
            if engine.DEMO:
                emit({"status": "search" if data.get("docs") else "loading"})
                time.sleep(1.5)
                if data.get("think"):
                    for w in "Пользователь спрашивает… Подумаю, как ответить коротко. / Thinking it over…".split(" "):
                        emit({"message": {"content": "", "thinking": w + " "}})
                        time.sleep(0.12)
                sources, text = docs.demo_reply(data.get("query")) if data.get("docs") else (None, "")
                if sources:
                    emit({"sources": sources})
                if data.get("helper"):
                    text = DEMO_HELPERS.get(data["helper"], ("", ""))[data.get("lang") == "en"]
                text = text or "Это демо-режим: ответ имитирован. / Demo mode: this reply is simulated. **Markdown** works:\n\n```python\nprint('hello')\n```"
                for i in range(0, len(text), 4):
                    emit({"message": {"content": text[i:i + 4]}})
                    time.sleep(0.03)
                return emit({"done": True, "eval_count": len(text) // 4, "eval_duration": int(len(text) / 4 * 0.03e9)})
            # Первый вопрос после запуска ждёт загрузки модели в память (иногда десятки секунд) — сообщаем сразу.
            # При вопросе по документам сначала идёт поиск, а «загрузка» — после него.
            ask_docs = bool(data.get("docs") and data.get("messages"))
            if ask_docs or not engine.loaded(model):
                emit({"status": "search" if ask_docs else "loading"})
            if not engine.ensure_running():
                return emit({"error": engine.not_running()})
            caps = engine.caps(model)
            messages = data.get("messages", [])
            if "vision" not in caps:
                messages = [{k: v for k, v in m.items() if k != "images"} for m in messages]
            if ask_docs:
                engine.note_use(docs.EMBED)   # до загрузки: из чужой Ollama убираем только то, что загрузили сами
                messages, sources = docs.prepare(messages, data.get("query"), model, get_hw(), "think" in caps and bool(data.get("think")))
                emit({"sources": sources, "status": "" if engine.loaded(model) else "loading"})
            body = {"model": model, "messages": messages, "stream": True}
            if "think" in caps:
                body["think"] = bool(data.get("think"))
            plan = engine.plan_ctx(model, get_hw(), messages, body.get("think", False))
            if plan["options"]:
                body["options"] = plan["options"]

            def warn():   # Ollama обрезает диалог молча — предупреждаем
                if plan["over"]:
                    emit({"warn": plan["over"], "ctx": plan["ctx"], "need": plan["need"]})
            warn()
            if engine.loaded_ctx(model) not in (0, plan["ctx"]):
                emit({"status": "loading"})   # другой контекст — Ollama загрузит модель заново
            engine.note_use(model)
            req = urllib.request.Request(engine.ADDR.url + "/api/chat", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            with engine.local_open(req, timeout=600) as resp:
                for n, line in enumerate(resp):
                    if n == 0 and plan["fixed"]:
                        before, plan = plan["over"], engine.fix_plan(plan, model, messages)
                        if plan["over"] != before:
                            warn()
                    chunk(line)
                    if engine.was_cut(plan, line):
                        emit({"warn": "last", "ctx": plan["ctx"], "need": max(plan["need"], plan["ctx"] + 1)})
        except urllib.error.HTTPError as e:
            emit({"error": engine.chat_error(engine.http_error_text(e))})
        except OSError as e:
            if isinstance(e, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                raise
            emit({"error": str(e)})
        except Exception as e:  # noqa: BLE001
            emit({"error": str(e)})


class Server(ThreadingHTTPServer):
    # Без SO_REUSEADDR: на Windows с ним сервер молча садится на занятый порт рядом с чужим.
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


# Постоянный порт: localStorage (чаты, тема, модель) привязан к origin вместе с портом.
DEFAULT_PORT = 28765


def start():
    env = os.environ.get("LOCALAI_PORT")
    try:
        srv = Server(("127.0.0.1", int(env) if env else DEFAULT_PORT), Handler)
    except OSError:   # порт занят (второй экземпляр или чужая программа) — любой свободный
        if env:
            raise
        srv = Server(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=get_hw, daemon=True).start()
    threading.Thread(target=engine.wake, daemon=True).start()
    updater.start_background()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"
