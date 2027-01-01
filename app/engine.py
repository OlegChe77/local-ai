"""Движок Ollama: поиск, скачивание/установка, запуск, загрузка моделей. LOCALAI_DEMO=1 — имитация без сети."""
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

PORT = int(os.environ.get("LOCALAI_OLLAMA_PORT") or 11434)   # другой порт — только для проверок рядом с чужой Ollama
DEFAULT_URL = f"http://127.0.0.1:{PORT}"   # здесь Ollama запускаем и обновляем мы; о своём адресе — раздел «адрес Ollama»
SETUP_URL = "https://ollama.com/download/OllamaSetup.exe"
RELEASES_URL = "https://api.github.com/repos/ollama/ollama/releases/latest"
REGISTRY = "https://registry.ollama.ai"
HF_REGISTRY = "https://huggingface.co"
HF_HOSTS = ("hf.co", "huggingface.co")
MANIFEST = "application/vnd.docker.distribution.manifest.v2+json"
NO_WINDOW = 0x08000000
DETACHED = 0x00000008
ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as _f:
        APP_VERSION = _f.read().strip()
except OSError:
    APP_VERSION = "0"
UA = {"User-Agent": f"LocalAI-Installer/{APP_VERSION}"}
DEMO = os.environ.get("LOCALAI_DEMO") == "1"

DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "LocalAI")
SETTINGS = os.path.join(DATA_DIR, "settings-demo.json" if DEMO else "settings.json")
DEFAULT_ENGINE_DIR = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama")
DEFAULT_MODELS_DIR = os.path.join(os.path.expanduser("~"), ".ollama", "models")
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"

_demo = {"engine": False, "models": [], "version": "0.40.0", "latest": "0.40.13", "fresh": set(), "models_dir": ""}
_show_cache = {}
_shutting = False

def _is_cert_error(e):
    reason = getattr(e, "reason", e)
    return isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(e)


def _urlopen(req, timeout):
    """urlopen для внешних https-адресов. «unable to get local issuer certificate» бывает, когда Python не видит
    корневой сертификат Windows (его подгружают лениво) или трафик перехватывает антивирус/прокси со своим корнем
    в хранилище Windows. При такой ошибке повторяем с проверкой средствами самой Windows (truststore);
    проверку сертификата не отключаем."""
    # Повтор — с новым Request: первый после системного прокси уже переписан под него.
    again = urllib.request.Request(req.full_url, req.data, dict(req.headers), method=req.get_method())
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except (urllib.error.URLError, ssl.SSLError) as e:
        if isinstance(e, urllib.error.HTTPError) or not _is_cert_error(e):
            raise
        first = e
    try:
        import truststore
        ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        raise first
    try:
        return urllib.request.urlopen(again, timeout=timeout, context=ctx)
    except (urllib.error.URLError, ssl.SSLError) as e:
        if isinstance(e, urllib.error.HTTPError) or not _is_cert_error(e):
            raise
        # Отказ Windows приходит на языке системы, net_error() его не узнает — отдаём ошибку OpenSSL.
        raise first from e


# ---------- настройки и папки ----------
def settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(**kw):
    data = dict(settings(), **kw)
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SETTINGS, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


# ---------- адрес Ollama ----------
# Свой адрес (ollama_url в настройках) — прокси или чужая Ollama. Программа ею только пользуется: не запускает, не гасит,
# не обновляет и не трогает папки на диске — custom() закрывает все такие пути.
class Address:
    def __init__(self, url, remote_ok=True):
        u = urllib.parse.urlsplit(url)
        self.url, self.host, self.port, self.path = url, u.hostname, u.port, u.path
        self.remote_ok = remote_ok   # пользователь согласился, что адрес не на этом компьютере
        self._here, self._seen, self._down = None, 0.0, 0.0
        # Сертификат https проверяет сама Windows: у Ollama в домашней сети он часто выдан своим центром из её хранилища.
        self.tls = _windows_tls() if u.scheme == "https" else None
        # Всегда напрямую: системный прокси Windows часто включён без исключения для 127.0.0.1, и urllib послал бы
        # через него и локальные запросы.
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), *([urllib.request.HTTPSHandler(context=self.tls)] if self.tls else []))

    def local(self):
        """Адрес на этом компьютере? Проверяем по факту: к чужому адресу сокет не привязать.
        Без согласия на чужой компьютер — каждые несколько секунд: сеть могла смениться, пока программа открыта."""
        if self._here is None or (not self.remote_ok and time.time() - self._seen > 3):
            try:
                infos = socket.getaddrinfo(self.host, 0, type=socket.SOCK_STREAM)
                for family, _, _, _, where in infos:
                    with socket.socket(family, socket.SOCK_STREAM) as s:
                        s.bind(where)
                self._here = bool(infos)
            except (OSError, UnicodeError):
                self._here = False
            self._seen = time.time()
        return self._here

    def allowed(self):
        """Адрес был на этом ПК, а теперь (сменилась сеть) ведёт на другой — без нового согласия туда не обращаемся."""
        return self.remote_ok or self.local()

    def port_open(self):
        if not self.allowed():
            return False
        # На Windows отказ в соединении приходит только через ~2 с повторов SYN — быстрый пробный connect.
        # Далёкому адресу нужно больше времени, поэтому неудачу пару секунд помним.
        near = self.local()
        if not near and time.time() - self._down < 2:
            return False
        try:
            socket.create_connection((self.host, self.port), timeout=0.3 if near else 3).close()
            return True
        except (OSError, UnicodeError):
            self._down = time.time()
            return False

    def open(self, req, timeout):
        if not self.allowed():
            raise ConnectionError("addr_moved")
        return self._opener.open(req, timeout=timeout)

    def connection(self, timeout):
        if self.tls:
            return http.client.HTTPSConnection(self.host, self.port, timeout=timeout, context=self.tls)
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)


def _windows_tls():
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        return ssl.create_default_context()


def local_open(req, timeout):
    return ADDR.open(req, timeout)


def custom():
    return ADDR.url != DEFAULT_URL


def parse_address(text):
    """«192.168.1.5», «localhost:11435», «https://ollama.home/ai/» → «http://192.168.1.5:11434» и т. п.; None — не адрес."""
    text = str(text or "").strip().strip('"')
    bare = "://" not in text
    try:
        u = urllib.parse.urlsplit("http://" + text if bare else text)
        host, port = (u.hostname or "").rstrip("."), u.port
        if ":" in host:
            host = f"[{socket.inet_ntop(socket.AF_INET6, socket.inet_pton(socket.AF_INET6, host))}]"
        else:
            host = host.encode("idna").decode() if not host.isascii() else host
            if not re.fullmatch(r"[a-z0-9_-]+(\.[a-z0-9_-]+)*", host):
                return None
    except (ValueError, OSError):
        return None
    path = re.sub(r"(/(api|v1))?/*$", "", u.path)   # адрес часто копируют вместе с /api
    if u.scheme not in ("http", "https") or "@" in u.netloc or u.query or u.fragment or port == 0 \
            or not re.fullmatch(r"[\w.~%/-]*", path, re.A):
        return None
    if host == "0.0.0.0":   # так Ollama слушает все адреса; обращаться надо к своему
        host = "127.0.0.1"
    return f"{u.scheme}://{host}:{port or (11434 if bare else 443 if u.scheme == 'https' else 80)}{path}"


def _probe(addr):
    """Связь с Ollama по адресу: {"ok", "version", "models"} или {"ok": False, "error"}."""
    try:
        if not addr.port_open():
            return {"ok": False, "error": "addr_down"}
        version_ = ""
        try:
            version_ = json.load(addr.open(addr.url + "/api/version", 8)).get("version", "")
        except urllib.error.HTTPError:
            pass   # прокси может отдавать не всё; без списка моделей работать нельзя, без версии — можно
        names = [m["name"] for m in json.load(addr.open(addr.url + "/api/tags", 15))["models"]]
        return {"ok": True, "version": str(version_), "models": names}
    except urllib.error.HTTPError as e:   # 502–504: прокси жив, а Ollama за ним нет
        return {"ok": False, "error": f"{'addr_behind' if e.code in (502, 503, 504) else 'addr_not_ollama'}:{e}"}
    except (ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException) as e:
        return {"ok": False, "error": f"addr_not_ollama:{e.__class__.__name__}: {e}"}
    except OSError as e:
        return {"ok": False, "error": f"{'addr_cert' if _is_cert_error(e) else 'addr_down'}:{e}"}


def check_address(text):
    """Проверка без сохранения: {"ok", "url", "default", "local", "version", "models"}."""
    import catalog
    url = parse_address(text)
    if not url:
        return {"ok": False, "error": "addr_bad"}
    if urllib.parse.urlsplit(url).hostname == "localhost":
        # Одни программы слушают 127.0.0.1, другие ::1; с именем каждый запрос ждал бы отказа от лишнего адреса.
        six = url.replace("localhost", "[::1]", 1)
        url = url.replace("localhost", "127.0.0.1", 1)
        if not DEMO and not Address(url).port_open() and Address(six).port_open():
            url = six
    addr = Address(url)
    res = {"ok": True, "url": url, "default": url == DEFAULT_URL, "local": addr.local(), "version": "", "models": []}
    got = {"ok": True, "version": _demo["latest"], "models": [m["id"] for m in _demo["models"]]} if DEMO else _probe(addr)
    res["running"] = got["ok"]
    if got["ok"] or not res["default"]:   # на обычном адресе Ollama запускаем мы сами — молчание там не ошибка
        res.update(got)
    res["models"] = [m for m in res["models"] if m != catalog.EMBED["id"]]
    return res


def set_address(text, remote_ok=False):
    """Проверить и запомнить адрес. Не на этом компьютере — только с явным согласием (remote_ok)."""
    global ADDR
    res = check_address(text)
    if not res["ok"]:
        return res
    if not res["local"] and not remote_ok:
        return dict(res, ok=False, error="addr_remote")
    if not (_job and _job.state == "running"):
        # Прежняя Ollama видеопамять больше не занимает. Свою при этом не гасим до выхода: прокси может вести к ней.
        _unload_used()
        for p in _ps() if not DEMO and not custom() and _our_serve() else []:
            unload(p.get("name", ""))
    with _lock:
        if _job and _job.state == "running":
            return {"ok": False, "error": "busy"}
        save_settings(ollama_url=None if res["default"] else res["url"], ollama_remote=not res["local"])
        ADDR = Address(res["url"], remote_ok=not res["local"])
        _serve["foreign"] = None if res["default"] else True
        _used.clear()
        _show_cache.clear()
    return res


def address_info():
    return {"url": ADDR.url, "default_url": DEFAULT_URL, "custom": custom(), "local": ADDR.local(),
            "host": ADDR.host, "error": "" if ADDR.allowed() else "addr_moved"}


def not_running():
    """Код ошибки «нет связи с Ollama»: свой адрес запускает не программа, и совет там другой."""
    return ("addr_off" if ADDR.allowed() else "addr_moved") if custom() else "engine_not_running"


_saved = settings()
ADDR = Address(parse_address(_saved.get("ollama_url")) or DEFAULT_URL, bool(_saved.get("ollama_remote")))


def _registry_engine_dir(field="InstallLocation"):
    """Поле записи установщика Ollama (Inno Setup): InstallLocation — на случай установки в свою папку,
    UninstallString — штатный деинсталлятор."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                try:
                    with winreg.OpenKey(root, winreg.EnumKey(root, i)) as k:
                        if str(winreg.QueryValueEx(k, "DisplayName")[0]).startswith("Ollama"):
                            return winreg.QueryValueEx(k, field)[0]
                except OSError:
                    continue
    except OSError:
        pass
    return None


def _user_env(name):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return os.path.expandvars(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return None


def _set_user_env(name, value):
    """Переменная среды пользователя (HKCU\\Environment) + WM_SETTINGCHANGE, чтобы её увидели новые процессы."""
    import ctypes
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        if value:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
        else:
            try:
                winreg.DeleteValue(k, name)
            except OSError:
                pass
    if value:
        os.environ[name] = value   # движок мы запускаем сами — он наследует нашу среду
    else:
        os.environ.pop(name, None)
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 3000, None)


def find_exe():
    local = os.environ.get("LOCALAPPDATA", "")
    for d in (settings().get("engine_dir"), _registry_engine_dir()):
        if d and os.path.exists(os.path.join(d, "ollama.exe")):
            return os.path.join(d, "ollama.exe")
    for p in (shutil.which("ollama"),
              os.path.join(local, "Programs", "Ollama", "ollama.exe"),
              os.path.join(os.environ.get("ProgramFiles", ""), "Ollama", "ollama.exe")):
        if p and os.path.exists(p):
            return p
    return None


def engine_dir():
    if DEMO:
        return settings().get("engine_dir") or DEFAULT_ENGINE_DIR
    exe = find_exe()
    return os.path.dirname(exe) if exe else settings().get("engine_dir") or DEFAULT_ENGINE_DIR


def models_dir():
    """Куда Ollama кладёт модели: OLLAMA_MODELS пользователя, иначе ~/.ollama/models."""
    if DEMO:
        return _demo["models_dir"] or settings().get("models_dir") or DEFAULT_MODELS_DIR
    return _user_env("OLLAMA_MODELS") or os.environ.get("OLLAMA_MODELS") or DEFAULT_MODELS_DIR


def _existing(path):
    while path and not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent
    return path


def free_gb(path):
    p = _existing(path)
    try:
        return round(shutil.disk_usage(p).free / 1024 ** 3, 1) if p else 0.0
    except OSError:
        return 0.0


def same_drive(a, b):
    return os.path.splitdrive(os.path.abspath(a))[0].lower() == os.path.splitdrive(os.path.abspath(b))[0].lower()


def _norm(p):
    return os.path.normcase(os.path.abspath(p)).rstrip("\\/")


def _inside(a, b):
    a, b = _norm(a), _norm(b)
    return a == b or a.startswith(b + os.sep)


def _store_dirs(path):
    """Папки хранилища Ollama: blobs, manifests, а с 0.40 ещё manifests-v2 и metadata. Чужое в папке не трогаем."""
    try:
        return [d for d in os.listdir(path) if os.path.isdir(os.path.join(path, d))
                and (d in ("blobs", "metadata") or d.startswith("manifests"))]
    except OSError:
        return []


def models_usage(path):
    """Сколько моделей лежит в папке: (число манифестов, ГиБ в blobs)."""
    count = max([sum(len(files) for _, _, files in os.walk(os.path.join(path, d)))
                 for d in _store_dirs(path) if d.startswith("manifests")] or [0])
    size = 0
    for root, _, files in os.walk(os.path.join(path, "blobs")):
        for f in files:
            try:
                size += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return count, round(size / 1024 ** 3, 2)


def check_dir(kind, path):
    """Проверка новой папки: путь абсолютный, диск есть, запись разрешена. Папку не создаёт."""
    path = os.path.expandvars((path or "").strip().strip('"'))
    if not path or not os.path.isabs(path) or not os.path.splitdrive(path)[0]:
        return {"ok": False, "error": "bad_path"}
    path = os.path.abspath(path)
    cur = engine_dir() if kind == "engine" else models_dir()
    res = {"ok": True, "path": path, "free_gb": free_gb(path), "same": _norm(path) == _norm(cur)}
    if res["same"]:
        return res
    base = _existing(path)
    if not base or not os.path.isdir(base):
        return {"ok": False, "error": "bad_path"}
    # Своя проба вместо tempfile: на Windows mkdtemp при отказе в доступе крутит до 10000 попыток.
    probe = os.path.join(base, f".localai-{os.getpid()}-{int(time.time() * 1000)}")
    try:
        os.mkdir(probe)
        os.rmdir(probe)
    except OSError:
        return {"ok": False, "error": "not_writable"}
    if kind == "models":
        if _inside(path, cur) or _inside(cur, path):
            return {"ok": False, "error": "nested"}
        count, size = (len(_demo["models"]), sum(m["size"] for m in _demo["models"])) if DEMO else models_usage(cur)
        res["old"] = {"path": cur, "count": count, "gb": round(size, 2)}
    return res


def paths():
    e, m = engine_dir(), models_dir()
    return {"engine": {"path": e, "free_gb": free_gb(e)},
            "models": {"path": m, "free_gb": free_gb(m)}, "same_drive": same_drive(e, m)}


def set_models_dir(path, move):
    """Сменить папку моделей. move — перенести старые (задача с прогрессом), иначе просто переключить."""
    if custom():
        raise RuntimeError("addr_foreign")
    if move:
        return _start(lambda: Job(["move"], None, "move", target=path))
    if _job and _job.state == "running":
        return False
    if DEMO:
        _demo["models"], _demo["models_dir"] = [], path
    else:
        _switch_models_dir(path)
        if find_exe():
            ensure_running()
    save_settings(models_dir=path)
    return True


def set_engine_dir(path):
    """Ollama ещё нет — просто запоминаем папку; есть — переустанавливаем туда (модели не трогаем)."""
    if custom():
        raise RuntimeError("addr_foreign")
    if not status()["installed"]:
        save_settings(engine_dir=path)
        return True
    return _start(lambda: Job(["engine"], None, "update", target=path))


def _switch_models_dir(path):
    stop_for_files()
    os.makedirs(path, exist_ok=True)
    _set_user_env("OLLAMA_MODELS", None if _norm(path) == _norm(DEFAULT_MODELS_DIR) else path)
    _show_cache.clear()


# ---------- состояние движка ----------
TRAY, SERVER = "ollama app.exe", "ollama.exe"
PID_FILE = os.path.join(DATA_DIR, "ollama.pid")   # какой «ollama serve» запустили мы: «pid время_создания»
_serve = {"foreign": None, "proxy": None}   # foreign: Ollama работала до нас (None — ещё не смотрели); proxy — с каким запустили


def _k32():
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = w.HANDLE
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, ctypes.c_void_p]
    k.TerminateProcess.argtypes = [w.HANDLE, w.UINT]
    k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    k.CloseHandle.argtypes = [w.HANDLE]
    k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    k.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
    return k


def _processes():
    """[(pid, родитель, имя файла)] через WinAPI: WMI и taskkill /IM на части ПК сломаны."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k, out, e = _k32(), [], Entry()
    snap = k.CreateToolhelp32Snapshot(0x2, 0)   # TH32CS_SNAPPROCESS
    e.dwSize = ctypes.sizeof(Entry)
    ok = k.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        out.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile.lower()))
        ok = k.Process32NextW(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    return out


def _proc_info(pid):
    """(полный путь exe, время создания) или ("", 0)."""
    import ctypes
    from ctypes import wintypes
    k = _k32()
    h = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return "", 0
    buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
    path = buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    t = [wintypes.FILETIME() for _ in range(4)]
    born = (t[0].dwHighDateTime << 32 | t[0].dwLowDateTime) if k.GetProcessTimes(h, *map(ctypes.byref, t)) else 0
    k.CloseHandle(h)
    return path, born


def _terminate(pids):
    k = _k32()
    for pid in pids:
        h = k.OpenProcess(0x0001 | 0x00100000, False, pid)   # PROCESS_TERMINATE | SYNCHRONIZE
        if h:
            k.TerminateProcess(h, 1)
            k.WaitForSingleObject(h, 3000)
            k.CloseHandle(h)


def _our_serve():
    """pid нашего «ollama serve» (и после аварийного закрытия программы — по файлу), если он ещё жив."""
    try:
        with open(PID_FILE, encoding="utf-8") as f:
            pid, born = map(int, f.read().split())
    except (OSError, ValueError):
        return None
    path, now_born = _proc_info(pid)
    return pid if path.lower().endswith(SERVER) and now_born == born else None


def kill_ollama(ours_only=False):
    """Остановить Ollama: нашу (serve с раннерами — они держат видеопамять) и всё, что запущено из папки движка
    (трей, сервер). Ollama из чужой папки — например, встроенную в другую программу — не трогаем.
    ours_only — только запущенную нами: при своём адресе Ollama из папки движка — уже не наше дело.
    Под тем же замком, что и запуск: иначе идущий запуск оживит движок сразу после остановки.
    False — порт по-прежнему занят чужой Ollama."""
    with _start_lock:
        home, ours, procs = engine_dir(), _our_serve(), _processes()
        port = Address(DEFAULT_URL)
        order = {}
        for pid, _, name in procs:
            if pid == ours or (not ours_only and ("ollama" in name or "llama" in name) and _inside(_proc_info(pid)[0] or "?:", home)):
                order[pid] = 0 if name == TRAY else 1 if name == SERVER else 2
        grew = True
        while grew:   # потомки: раннеры модели
            kids = [pid for pid, parent, name in procs if parent in order and pid not in order and "llama" in name]
            order.update(dict.fromkeys(kids, 2))
            grew = bool(kids)
        _terminate(sorted(order, key=order.get))   # сначала трей, иначе он перезапустит сервер
        try:
            os.remove(PID_FILE)
        except OSError:
            pass
        end = time.time() + 5
        while order and port.port_open() and time.time() < end:
            time.sleep(0.2)
        return not port.port_open()


def stop_for_files():
    """Остановка перед работой с файлами моделей или движка: чужая Ollama может держать те же файлы."""
    if custom():
        raise RuntimeError("addr_foreign")
    if not kill_ollama():
        raise RuntimeError("foreign_ollama")


_used = set()   # модели, которые в чужую Ollama загрузили мы


def note_use(model):
    if _serve["foreign"] and not loaded(model):
        _used.add(model)


def _unload_used():
    """Чужую Ollama не гасим, но свои модели из видеопамяти убираем."""
    for m in _used:
        unload(m)


def unload(model):
    import catalog
    path, body = ("/api/embed", {"input": []}) if model == catalog.EMBED["id"] else ("/api/generate", {})
    try:
        if loaded(model):
            local_open(urllib.request.Request(ADDR.url + path, headers={"Content-Type": "application/json"},
                                              data=json.dumps(dict(body, model=model, keep_alive=0)).encode()), timeout=10).read()
    except Exception:
        pass


def shutdown(wait=900):
    """Закрытие программы: отменяем задачу и ждём её конца (установщик Ollama прервать нельзя), потом гасим Ollama,
    если запустили её мы. Ollama, которая работала до нас, остаётся."""
    global _shutting
    _shutting = True
    job = _job
    if job and job.state == "running":
        cancel()
        end = time.time() + wait
        while job.state == "running" and time.time() < end:
            time.sleep(0.3)
    if DEMO:
        return
    if custom() or _serve["foreign"]:
        _unload_used()
        if custom() and _our_serve():   # запустили до смены адреса
            kill_ollama(ours_only=True)
    else:
        kill_ollama()


def _port_open():
    return ADDR.port_open()


def api_up():
    if not _port_open():
        return False
    try:
        local_open(ADDR.url + "/api/version", timeout=1.5 if ADDR.local() else 6).read()
        return True
    except urllib.error.HTTPError:   # прокси без /api/version
        return custom() and bool(_probe(ADDR)["ok"])
    except Exception:
        return False


def status():
    if DEMO:
        return {"installed": _demo["engine"], "running": _demo["engine"]}
    up = api_up()
    return {"installed": up or custom() or bool(find_exe()), "running": up}


_start_lock = threading.Lock()


def ensure_running(timeout=40, own=False):
    """own — вызов из самой задачи. Чужим вызовам (чат, состояние) нельзя поднимать движок, пока задача
    его намеренно остановила: при переносе он запустится со старой папкой, при установке — займёт файлы."""
    if DEMO:
        return True
    if custom():
        _serve["foreign"] = True
        return api_up()
    if api_up():
        if _serve["foreign"] is None:
            _serve["foreign"] = _our_serve() is None
        return True
    with _start_lock:   # состояние и чат могут спросить одновременно — запускаем один сервер
        if api_up():
            return True
        if not own and (_shutting or (_job and _job.state == "running"
                                      and (_job.step in ("engine", "move") or _job.kind == "uninstall"))):
            return False
        exe = find_exe()
        if not exe:
            return False
        # Только NO_WINDOW: с DETACHED_PROCESS у serve нет консоли, и каждый его дочерний ollama/llama-server
        # (раннер модели) получает собственное чёрное окно. Со скрытой консолью дети наследуют её.
        proxy = system_proxy()
        proc = subprocess.Popen([exe, "serve"], creationflags=NO_WINDOW, env=_serve_env(proxy),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _serve["proxy"] = proxy
        # Задача (обновление, перенос) перезапускает движок сама: если до нас он работал, таким и останется.
        _serve["foreign"] = bool(own and _serve["foreign"])
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(PID_FILE, "w", encoding="utf-8") as f:
                f.write(f"{proc.pid} {_proc_info(proc.pid)[1]}")
        except OSError:
            pass
        end = time.time() + timeout
        while time.time() < end:
            if api_up():
                return True
            time.sleep(0.5)
        return False


def wake():
    """Мы гасим Ollama при выходе, значит, при запуске поднимаем её сами — иначе список моделей пуст."""
    if api_up() or find_exe():
        ensure_running()


def system_proxy():
    """Прокси из настроек Windows («http://127.0.0.1:10809») или "". Ollama сама их не видит — только HTTPS_PROXY."""
    if os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"):
        return ""   # задан пользователем — унаследуется как есть
    try:
        p = urllib.request.getproxies_registry()
    except Exception:
        return ""
    return re.sub(r"^socks4?://", "socks5://", p.get("https") or p.get("http") or p.get("socks") or "")


def _serve_env(proxy):
    env = dict(os.environ)
    if PORT != 11434:
        env["OLLAMA_HOST"] = f"127.0.0.1:{PORT}"
    if proxy:
        # Только HTTPS_PROXY: HTTP_PROXY мешает клиентам Ollama обращаться к ней по http.
        env["HTTPS_PROXY"] = proxy
        env["NO_PROXY"] = ",".join(filter(None, (env.get("NO_PROXY"), "localhost,127.0.0.1")))
    return env


def _sync_proxy():
    """Прокси в Windows включили или выключили (VPN) уже после запуска Ollama — перезапускаем нашу с новым."""
    if not _serve["foreign"] and _serve["proxy"] is not None and system_proxy() != _serve["proxy"] and _our_serve():
        kill_ollama()


def _tags():
    if not _port_open():
        return []
    try:
        return json.load(local_open(ADDR.url + "/api/tags", timeout=5)).get("models", [])
    except Exception:
        return []


def models():
    import catalog
    if DEMO:
        return [dict(m, caps=_demo_caps(m["id"])) for m in _demo["models"] if m["id"] != catalog.EMBED["id"]]
    out = []
    for m in _tags():
        # Старые версии Ollama не отдают capabilities в /api/tags — тогда берём из /api/show.
        oc = m.get("capabilities") or show(m["name"], m.get("digest", "")).get("capabilities", [])
        if m["name"] == catalog.EMBED["id"] or ("embedding" in oc and "completion" not in oc):
            continue   # модели поиска (эмбеддинги) разговаривать не умеют
        out.append({"id": m["name"], "size": round(m.get("size", 0) / 1024 ** 3, 2),
                    "digest": m.get("digest", ""), "caps": catalog.caps_from_ollama(m["name"], oc)})
    return out


def has_model(name):
    """Любая модель, в том числе скрытая из списка чата (поиск по документам)."""
    return any(name == m["id"] for m in _demo["models"]) if DEMO else any(name == m["name"] for m in _tags())


def _demo_caps(name):
    import catalog
    import hf
    known = hf.demo_model(name)
    return known[5] if known else catalog.BY_ID.get(name, {}).get("caps", ["text"])


def show(name, digest=""):
    key = (name, digest)
    if key not in _show_cache:
        try:
            req = urllib.request.Request(ADDR.url + "/api/show", data=json.dumps({"model": name}).encode(),
                                         headers={"Content-Type": "application/json"})
            _show_cache[key] = json.load(local_open(req, timeout=10))
        except Exception:
            return {}
    return _show_cache[key]


def post(path, body, job=None, timeout=300):
    """Запрос к Ollama с ответом целиком. Отмена задачи обрывает и ожидание ответа."""
    conn = ADDR.connection(timeout)
    try:
        if not ensure_running(own=bool(job)):
            raise RuntimeError(not_running())
        if job:
            _check(job)
            job._resp = conn
        conn.request("POST", ADDR.path + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        resp = conn.getresponse()
        data = resp.read()
    except (OSError, http.client.HTTPException) as e:
        if job:
            _check(job)
        raise RuntimeError(chat_error(str(e) or e.__class__.__name__)) from e
    finally:
        if job:
            job._resp = None
        conn.close()
    if resp.status != 200:
        raise RuntimeError(chat_error(http_error_text(urllib.error.HTTPError(path, resp.status, resp.reason, None, io.BytesIO(data)))))
    return json.loads(data)


def caps(name):
    return next((m["caps"] for m in models() if m["id"] == name), [])


def version():
    if DEMO:
        return _demo["version"] if _demo["engine"] else ""
    if not _port_open():
        return ""
    try:
        return json.load(local_open(ADDR.url + "/api/version", timeout=3)).get("version", "")
    except Exception:
        return ""


def _where(p):
    """Где работает загруженная модель: по доле весов в видеопамяти из /api/ps."""
    size, vram = p.get("size") or 0, p.get("size_vram") or 0
    if not size:
        return None
    pct = round(vram * 100 / size)
    return {"mode": "gpu" if pct >= 99 else "cpu" if vram == 0 else "mixed", "vram_pct": pct,
            "ctx": p.get("context_length") or 0}


def loaded(name):
    """Модель уже в памяти (по /api/ps)? Если нет, первый ответ начнётся только после её загрузки."""
    return any(name in (p.get("name"), p.get("model")) for p in _ps())


def model_info(name):
    import catalog
    if DEMO:
        m = next((m for m in _demo["models"] if m["id"] == name), None)
        if not m:
            return None
        return {"id": name, "size": m["size"], "params": "8.2B",
                "quant": name.partition(":")[2] if name.startswith("hf.co/") else "Q4_K_M", "family": name.split(":")[0],
                "ctx_max": 40960, "caps": _demo_caps(name),
                "where": {"mode": "gpu", "vram_pct": 100, "ctx": 4096}, "version": version(), "ctx_cfg": ctx_config(name)}
    tag = next((m for m in _tags() if m["name"] == name), None)
    if not tag:
        return None
    sh = show(name, tag.get("digest", ""))
    mi, det = sh.get("model_info") or {}, sh.get("details") or tag.get("details") or {}
    arch = mi.get("general.architecture", "")
    loaded = next((p for p in _ps() if name in (p.get("name"), p.get("model"))), None)
    return {"id": name, "size": round(tag.get("size", 0) / 1024 ** 3, 2),
            "params": det.get("parameter_size", ""), "quant": det.get("quantization_level", ""),
            "family": det.get("family", ""),
            "ctx_max": mi.get(f"{arch}.context_length") or (tag.get("details") or {}).get("context_length") or 0,
            "caps": catalog.caps_from_ollama(name, tag.get("capabilities") or sh.get("capabilities", [])),
            "where": _where(loaded) if loaded else None, "version": version(), "ctx_cfg": ctx_config(name)}


# ---------- длина контекста ----------
CTX_STEPS = (4096, 8192, 16384, 32768, 65536)


def _kv_gb(mi, ctx):
    """Сколько ГиБ займёт память контекста (KV-кэш, f16) — по размерностям модели из /api/show."""
    a = mi.get("general.architecture", "")
    num = lambda k: (lambda v: sum(v) / len(v) if isinstance(v, list) and v else v)(mi.get(f"{a}.{k}")) or 0   # noqa: E731
    layers, heads = num("block_count"), num("attention.head_count")
    if not layers or not heads:
        return ctx / 8192 * 1.5   # размерности неизвестны — с запасом
    kv_heads = num("attention.head_count_kv") or heads
    dim = num("attention.key_length") or num("embedding_length") / heads
    rec = mi.get(f"{a}.attention.recurrent_layers")
    if isinstance(rec, list):
        layers = sum(1 for r in rec if not r)
    win = num("attention.sliding_window")
    # Со скользящим окном часть слоёв хранит только окно; долю таких слоёв берём с запасом — половину.
    tokens = ctx if not win else ctx / 2 + min(ctx, win) / 2
    return 2 * layers * kv_heads * dim * 2 * tokens / 1024 ** 3


def estimate_tokens(messages):
    """Оценка длины диалога в токенах: латиница ~3,5 символа на токен, кириллица ~2,6, цифры — по одной, знаки — почти."""
    n = 0.0
    for m in messages:
        text = m.get("content") or ""
        latin = len(re.findall(r"[A-Za-z ]", text))
        other = len(re.findall(r"[^\x00-\x7f]", text))
        cjk = len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", text))
        digits = len(re.findall(r"[0-9]", text))
        n += latin / 4.6 + (other - cjk) / 3.2 + cjk + digits * 1.05 + (len(text) - latin - other - digits) * 0.8 + 8
        n += 1000 * len(m.get("images") or [])
    return int(n)


CTX_MIN, CTX_MAX = 2048, 1 << 20   # границы своего значения; верхняя — если предел модели неизвестен
CTX_OLLAMA = 4096                  # сколько Ollama берёт сама, когда num_ctx не задан нигде (на мощных видеокартах больше)


def _ctx_facts(name):
    """Что о модели нужно для контекста: (размер в ГиБ, размерности, предел модели или 0, num_ctx из Modelfile или 0)."""
    if DEMO:
        m = next((m for m in _demo["models"] if m["id"] == name), {"size": 5})
        return m["size"], {"general.architecture": "d", "d.block_count": 36, "d.attention.head_count": 32,
                           "d.attention.head_count_kv": 8, "d.embedding_length": 4096}, 40960, 32768
    tag = next((m for m in _tags() if m["name"] == name), {})
    sh = show(name, tag.get("digest", ""))
    mi = sh.get("model_info") or {}
    declared = re.search(r"^num_ctx\s+(\d+)", sh.get("parameters") or "", re.M)
    return ((tag.get("size") or 0) / 1024 ** 3, mi,
            int(mi.get(f"{mi.get('general.architecture', '')}.context_length") or 0), int(declared[1]) if declared else 0)


def _used_gb(size, mi, ctx):
    return size * 1.05 + 0.7 + _kv_gb(mi, ctx)


def ctx_choice(name):
    """Выбор пользователя для модели: "auto", "file" (num_ctx из Modelfile) или число."""
    v = (settings().get("ctx") or {}).get(name)
    return v if v == "file" or (isinstance(v, int) and v > 0) else "auto"


def ctx_config(name):
    _, _, limit, declared = _ctx_facts(name)
    v = ctx_choice(name)
    return {"mode": v if isinstance(v, str) else "own", "value": v if isinstance(v, int) else 0, "file": declared,
            "min": CTX_MIN, "max": limit or CTX_MAX}


def set_ctx(name, value):
    """value: "auto", "file" или число; слишком большое уменьшаем до предела модели — Ollama всё равно сделает так же."""
    if value not in ("auto", "file"):
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise ValueError("ctx_bad") from None
        if value < CTX_MIN:
            raise ValueError("ctx_bad")
        value = min(value, _ctx_facts(name)[2] or CTX_MAX)
    with _lock:
        data = dict(settings().get("ctx") or {})
        data.pop(name, None)
        if value != "auto":
            data[name] = value
        save_settings(ctx=data)


def ctx_fit(name, hw, value):
    """Поместится ли модель с таким контекстом: {"ctx", "need", "vram", "mode": gpu|mixed|cpu|no}. None — сказать нечего:
    программа выбирает сама, num_ctx в Modelfile нет или модель работает на другом компьютере."""
    size, mi, limit, declared = _ctx_facts(name)
    ctx = declared if value == "file" else 0 if value == "auto" else int(value)
    if not ctx or not size or not ADDR.local():
        return None
    ctx = min(ctx, limit or ctx)
    vram, ram, need = hw.get("vram_gb") or 0, hw.get("ram_gb") or 8, _used_gb(size, mi, ctx)
    mode = "gpu" if vram and need <= vram * 0.9 else "no" if need > vram * 0.9 + ram * (0.5 if vram else 0.7) else "mixed" if vram else "cpu"
    return {"ctx": ctx, "need": round(need, 1), "vram": vram, "mode": mode}


def _over(need, ctx, messages):
    return None if need <= ctx else "last" if estimate_tokens(messages[-1:]) > ctx else "history"


def loaded_ctx(name):
    return next((p.get("context_length") or 0 for p in _ps() if name in (p.get("name"), p.get("model"))), 0)


def plan_ctx(name, hw, messages, think=False):
    """num_ctx под диалог: {"ctx", "need", "over", "options"}. Обычно — сколько помещается в видеопамять рядом с моделью;
    длинному диалогу или файлу — больше, пока хватает памяти. over: "last" — не влезает само сообщение,
    "history" — Ollama молча отбросит начало диалога, None — всё помещается. options — что передать Ollama.
    Контекст задал пользователь (fixed) — берём его как есть; точный потом уточняет fix_plan()."""
    size, mi, limit, declared = _ctx_facts(name)
    need, choice = estimate_tokens(messages), ctx_choice(name)
    if choice != "auto":
        known = declared if choice == "file" else choice
        ctx = min(known or CTX_OLLAMA, limit or CTX_MAX)
        # num_ctx нигде не задан — настоящий узнаем только после загрузки, заранее об обрезке не пугаем.
        return {"ctx": ctx, "need": need, "over": _over(need, ctx, messages) if known else None, "fixed": True,
                "options": {} if choice == "file" else {"num_ctx": ctx}}
    limit = limit or CTX_STEPS[-1]
    vram, ram = (hw.get("vram_gb") or 0, hw.get("ram_gb") or 8) if ADDR.local() else (8, 16)   # чужое железо — средний ПК
    used = lambda c: _used_gb(size, mi, c)   # noqa: E731
    on_gpu = [c for c in CTX_STEPS if vram and used(c) <= vram * 0.9]
    # Мимо видеокарты длинный контекст считается минутами — там потолок ниже.
    cap = CTX_STEPS[-1] if on_gpu else 32768 if vram else 16384
    room = [c for c in CTX_STEPS if c <= cap and used(c) <= vram * 0.9 + ram * 0.5]
    base = min(on_gpu[-1], 16384) if on_gpu else 8192 if ram >= 15 and 8192 in room else 4096
    want = need + (2048 if think else 1024)   # место для ответа
    top = max(room + on_gpu + [base])
    ctx = base if want <= base else next((c for c in CTX_STEPS if c >= want and c <= top), top)
    ctx = min(ctx, limit)
    now = loaded_ctx(name)
    if now >= ctx and now <= max(top, ctx):
        ctx = now   # уже загружена с достаточным контекстом — не перезагружаем
    return {"ctx": ctx, "need": need, "over": _over(need, ctx, messages), "fixed": False, "options": {"num_ctx": ctx}}


def fix_plan(plan, name, messages):
    """Модель загружена — заданный пользователем контекст сверяем с настоящим."""
    now = loaded_ctx(name) if plan["fixed"] else 0
    return dict(plan, ctx=now, over=_over(plan["need"], now, messages)) if now else plan


def was_cut(plan, line):
    """Последняя строка ответа: Ollama обрезала одно длинное сообщение? Тогда от него остаётся ровно половина
    контекста. Ловит случаи, когда оценка длины промахнулась."""
    if plan["over"] or b'"done":true' not in line.replace(b" ", b""):
        return False
    seen = json.loads(line).get("prompt_eval_count") or 0
    return abs(seen - plan["ctx"] / 2) <= 4 and plan["need"] > plan["ctx"] * 0.6


def _ps():
    try:
        return json.load(local_open(ADDR.url + "/api/ps", timeout=3)).get("models", []) if _port_open() else []
    except Exception:
        return []


# ---------- обновления ----------
def _ver(v):
    return tuple(int(p) if p.isdigit() else 0 for p in v.lstrip("v").split("-")[0].split("."))


def latest_version():
    if DEMO:
        return _demo["latest"]
    data = json.load(_urlopen(urllib.request.Request(RELEASES_URL, headers=UA), 10))
    return data.get("tag_name", "").lstrip("v")


def _manifest_url(name):
    """qwen3:8b → .../v2/library/qwen3/manifests/8b; у Hugging Face такой же реестр. Другие хосты не проверяем."""
    repo, _, tag = name.partition(":")
    parts = repo.split("/")
    if len(parts) > 1 and "." in parts[0]:
        if parts[0] in HF_HOSTS:
            return f"{HF_REGISTRY}/v2/{'/'.join(parts[1:])}/manifests/{tag or 'latest'}"
        if parts[0] != "registry.ollama.ai":
            return None
        parts = parts[1:]
    if len(parts) == 1:
        parts = ["library"] + parts
    return f"{REGISTRY}/v2/{'/'.join(parts)}/manifests/{tag or 'latest'}"


def registry_digest(name):
    """digest модели в Ollama = sha256 её манифеста в реестре (проверено на qwen3:8b)."""
    url = _manifest_url(name)
    if not url:
        return None
    body = _urlopen(urllib.request.Request(url, headers=dict(UA, Accept=MANIFEST)), 10).read()
    return hashlib.sha256(body).hexdigest()


def check_updates():
    cur = version()
    res = {"engine": {"current": cur, "latest": "", "available": False, "foreign": custom()}, "models": {}}
    try:
        if not custom():   # чужую Ollama обновляет её хозяин
            latest = latest_version()
            res["engine"].update(latest=latest, available=bool(cur and latest and _ver(latest) > _ver(cur)))
    except Exception as e:  # noqa: BLE001
        res["engine"]["error"] = str(e)
    for m in models():
        if DEMO:
            res["models"][m["id"]] = {"available": m["id"] not in _demo["fresh"], "checked": True}
            continue
        try:
            remote = registry_digest(m["id"])
            res["models"][m["id"]] = {"available": bool(remote and m["digest"] and remote != m["digest"]),
                                      "checked": remote is not None}
        except Exception as e:  # noqa: BLE001
            res["models"][m["id"]] = {"available": False, "checked": False, "error": str(e)}
    return res


def delete_model(name):
    if DEMO:
        _demo["models"] = [m for m in _demo["models"] if m["id"] != name]
        return True
    # Файл загруженной модели занят: Ollama уберёт её из списка, а гигабайты оставит («Access is denied»).
    if loaded(name):
        unload(name)
        end = time.time() + 10
        while loaded(name) and time.time() < end:
            time.sleep(0.2)
        time.sleep(1.5)   # раннер отпускает файл чуть позже, чем модель пропадает из /api/ps
    req = urllib.request.Request(ADDR.url + "/api/delete", method="DELETE",
                                 data=json.dumps({"name": name}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        local_open(req, timeout=30).read()
        return True
    except Exception:
        return False


# ---------- задача установки ----------
class Job:
    def __init__(self, steps, model, kind="install", target=None, work=None):
        self.steps, self.model, self.kind = steps, model, kind   # kind: install | update | move | uninstall | docs
        self.work = work            # своя работа задачи после скачивания модели (индексация документов)
        self.info = {}              # подробности для страницы: какой файл обрабатывается
        self.target = target        # новая папка: движка (переустановка) или моделей (перенос); у uninstall — что удалять
        self.step = steps[0] if steps else "done"
        self.phase = ""
        self.percent = 0.0
        self.done_b = self.total_b = 0
        self.speed = 0.0
        self.state = "running"      # running | done | error | cancelled
        self.error = ""
        self.attempt = 0            # номер повтора после сбоя сети (phase = retry)
        self.cancel = False
        self._resp = None
        self._mark = (time.time(), 0)

    def tick(self, done, total):
        self.done_b, self.total_b = done, total
        self.percent = round(done * 100 / total, 1) if total else 0.0
        now = time.time()
        t0, b0 = self._mark
        if now - t0 >= 1:
            self.speed = max(0.0, (done - b0) / (now - t0))
            self._mark = (now, done)

    def begin(self, step, phase):
        self.step, self.phase = step, phase
        self.percent, self.done_b, self.total_b, self.speed = 0.0, 0, 0, 0.0
        self._mark = (time.time(), 0)

    def dump(self):
        return {"steps": self.steps, "step": self.step, "phase": self.phase, "model": self.model, "kind": self.kind,
                "percent": self.percent, "done": self.done_b, "total": self.total_b,
                "speed": self.speed, "attempt": self.attempt, "state": self.state, "error": self.error, "target": self.target,
                "info": self.info}


class Cancelled(Exception):
    pass


_job = None
_lock = threading.Lock()


def current_job():
    return _job.dump() if _job else None


def _start(make_job):
    global _job
    with _lock:
        if _job and _job.state == "running":
            return False
        _job = make_job()
    threading.Thread(target=_run, args=(_job,), daemon=True).start()
    return True


def start_setup(model):
    """Ставит движок (если нет) и скачивает модель. Возвращает False, если задача уже идёт."""
    return _start(lambda: Job((["engine"] if not status()["installed"] else []) + ["model"], model))


def start_update(model=None):
    """Без model — обновить Ollama тем же установщиком; с model — повторный pull (качаются только изменённые слои)."""
    if not model and custom():
        return False
    return _start(lambda: Job(["model"] if model else ["engine"], model, "update"))


def cancel(job=None):
    job = job or _job
    if job and job.state == "running":
        job.cancel = True
        _abort(job._resp)


def _abort(resp):
    """Прервать чтение из другого потока. close() здесь ждал бы конца текущего чтения (у pull — минутами),
    поэтому закрываем сам сокет."""
    try:
        sock = resp.sock if isinstance(resp, http.client.HTTPConnection) else resp.fp.raw._sock
        socket.close(sock.detach())   # shutdown() на Windows ждущий select не будит
    except Exception:
        pass


# ---------- ошибки сети ----------
RETRIES = 6                          # подряд, без единого нового байта между ними
RETRY_WAIT = (2, 4, 8, 15, 30, 30)


def net_error(text):
    """Код понятной подсказки по тексту ошибки Ollama или urllib; "" — причина неизвестна."""
    low = text.lower()
    if "non-public" in low or "is not a public address" in low or re.search(r"\b198\.1[89]\.\d+\.\d+", low):
        return "fakeip"
    # Закрытая модель Hugging Face: страницу входа Ollama принимает за чужой сервер («realm host … does not match»).
    if "is restricted" in low or "realm host" in low:
        return "hf_gated"
    if "sharded gguf" in low:
        return "hf_sharded"
    if "valid quantization scheme" in low or "tag is not available" in low:
        return "hf_variant"
    if "no space left" in low or "not enough space" in low or "errno 28" in low or "disk is full" in low:
        return "disk_full"
    if "requires a newer version of ollama" in low:
        return "old_ollama"
    if "file does not exist" in low or "manifest unknown" in low:
        return "no_such_model"
    if re.search(r"\b(403|451)\b", low) and ("forbidden" in low or "status" in low or "http error" in low):
        return "net_denied"
    if "no such host" in low or "getaddrinfo" in low or "dial tcp: lookup" in low:
        return "net_dns"
    if "certificate" in low or "x509" in low:
        return "net_cert"
    if any(k in low for k in ("timed out", "timeout", "deadline exceeded", "connection", "forcibly closed", "eof",
                              "max retries", "reset by peer", "unreachable", "tls", "ssl", "wsarecv", "connectex",
                              "incompleteread", "too many requests", "stalled", "no location header", "winerror 100", "proxyconnect")) \
            or re.search(r"\b(429|5\d\d)\b", low):
        return "net_lost"
    return ""


def _with_retries(job, attempt):
    """Повторять скачивание при временных сбоях сети: докачка идёт с того же места. Счётчик сбрасывается,
    если между сбоями что-то скачалось."""
    fails, best = 0, 0
    while True:
        phase = job.phase
        try:
            return attempt()
        except Cancelled:
            raise
        except Exception as e:  # noqa: BLE001
            _check(job)
            text = str(e) or e.__class__.__name__
            code = net_error(text) or ("net_lost" if isinstance(e, (OSError, http.client.HTTPException)) else "")
            if job.done_b > best:
                fails, best = 0, job.done_b
            fails += 1
            if code not in ("net_lost", "net_dns") or fails > RETRIES:
                raise RuntimeError(f"{code}:{text}" if code else text) from e
            job.phase, job.attempt, job.speed = "retry", fails, 0.0
            end = time.time() + RETRY_WAIT[min(fails, len(RETRY_WAIT)) - 1]
            while time.time() < end:
                _check(job)
                time.sleep(0.2)
            job.phase = phase
        finally:
            job._resp = None


def _check(job):
    if job.cancel:
        raise Cancelled()


def _run(job):
    try:
        if job.kind == "uninstall":
            _uninstall(job)
            job.state, job.step, job.percent = "done", "done", 100.0
            return
        if "move" in job.steps:
            _move_models(job)
        if "engine" in job.steps:
            _install_engine(job, update=job.kind == "update")
        _check(job)
        if "model" in job.steps:
            job.begin("model", "start")
            if not ensure_running(own=True):
                raise RuntimeError(not_running())
            _with_retries(job, lambda: _pull(job))
        _check(job)
        if job.work:
            job.work(job)
        job.state, job.step, job.percent = "done", "done", 100.0
    except Cancelled:
        job.state = "cancelled"
    except Exception as e:  # noqa: BLE001 — показываем причину пользователю
        job.state, job.error = ("cancelled", "") if job.cancel else ("error", str(e) or e.__class__.__name__)


def _install_engine(job, update=False):
    # Своя папка: при переносе — job.target, при первой установке — из настроек; обычное обновление — на месте.
    old = engine_dir() if job.target else None
    known = {_norm(d) for d in (DEFAULT_ENGINE_DIR, _registry_engine_dir(), settings().get("engine_dir")) if d}
    target = job.target or (None if update else settings().get("engine_dir"))
    if custom():
        raise RuntimeError("addr_foreign")
    job.begin("engine", "download")
    if DEMO:
        total = 1100 * 1024 ** 2
        for i in range(1, 41):
            _check(job)
            job.tick(total * i // 40, total)
            time.sleep(0.08)
        job.begin("engine", "install")
        time.sleep(1.5)
        _demo["engine"] = True
        if job.target:
            save_settings(engine_dir=job.target)
        elif update:
            _demo["version"] = _demo["latest"]
        return
    # Постоянное место во %TEMP%: после отмены/обрыва докачиваем .part через Range.
    folder = os.path.join(tempfile.gettempdir(), "LocalAI")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "OllamaSetup.exe")
    part = path + ".part"
    if update:
        # Недокачанный файл мог остаться от прошлой версии — для обновления качаем заново.
        for f in (path, part):
            if os.path.exists(f):
                os.remove(f)
    if not os.path.exists(path):
        _with_retries(job, lambda: _download(job, part))
        os.replace(part, path)
    # Подпись должна быть действительной и выданной именно Ollama, иначе файл удаляем.
    sig = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         f"$s = Get-AuthenticodeSignature -LiteralPath '{path}'; \"$($s.Status)|$($s.SignerCertificate.Subject)\""],
        capture_output=True, text=True, creationflags=NO_WINDOW).stdout.strip()
    state_, _, subject = sig.partition("|")
    if state_ != "Valid" or "O=Ollama" not in subject:
        os.remove(path)
        raise RuntimeError(f"bad_signature:{state_ or 'unknown'}")
    job.begin("engine", "install")
    # Установщик сам запустит Ollama; если до нас её не было — она наша, и при выходе её надо погасить.
    _serve["foreign"] = bool(_serve["foreign"])
    if update:
        # Запущенный движок держит свои файлы — останавливаем; после установки он стартует снова.
        kill_ollama()
    cmd = f'"{path}" /VERYSILENT /NORESTART /SUPPRESSMSGBOXES'
    if target:
        cmd += f' /DIR="{target if len(target) <= 3 else target.rstrip(chr(92) + "/")}"'
    subprocess.run(cmd, timeout=900, creationflags=NO_WINDOW)
    if not (os.path.exists(os.path.join(target, "ollama.exe")) if target else find_exe()):
        raise RuntimeError("engine_install_failed")
    os.remove(path)
    if target:
        save_settings(engine_dir=target)
    # Перенос: старую копию удаляем, только если это точно была папка установки Ollama.
    if old and _norm(old) != _norm(target) and not _inside(target, old) and _norm(old) in known \
            and os.path.exists(os.path.join(old, "ollama app.exe")):
        shutil.rmtree(old, ignore_errors=True)
    threading.Thread(target=_hide_ollama_window, daemon=True).start()
    if update and not ensure_running(own=True):
        raise RuntimeError("engine_not_running")


def _hide_ollama_window(timeout=30):
    """Установщик сам запускает «ollama app.exe», и тот открывает своё окно поверх нашего.
    WM_CLOSE убирает его в трей, движок при этом продолжает работать."""
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    found = []

    def image(hwnd):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
        kernel32.CloseHandle(h)
        return os.path.basename(buf.value).lower() if ok else ""

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) and image(hwnd) == "ollama app.exe":
            found.append(hwnd)
        return True

    end = time.time() + timeout
    while time.time() < end and not found:
        user32.EnumWindows(visit, 0)
        time.sleep(0.5)
    for hwnd in found:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE


def _move_models(job):
    """Перенос моделей в job.target: Ollama стоп → blobs/manifests на новое место (на том же диске — мгновенно)
    → OLLAMA_MODELS → запуск. При отмене или ошибке всё возвращается, старая папка остаётся рабочей."""
    src, dst = models_dir(), job.target
    job.begin("move", "stop")
    if DEMO:
        total = int(sum(m["size"] for m in _demo["models"]) * 1024 ** 3) or 1
        job.phase = "copy"
        for i in range(1, 31):
            _check(job)
            job.tick(total * i // 30, total)
            time.sleep(0.08)
        job.begin("move", "restart")
        time.sleep(0.8)
        _demo["models_dir"] = dst
        save_settings(models_dir=dst)
        return
    files, subs = [], _store_dirs(src)
    for sub in subs:
        for root, _, names in os.walk(os.path.join(src, sub)):
            for n in names:
                s = os.path.join(root, n)
                files.append((s, os.path.join(dst, os.path.relpath(s, src)), os.path.getsize(s)))
    total = sum(f[2] for f in files) or 1
    fast = same_drive(src, dst)
    if not fast and free_gb(dst) * 1024 ** 3 < total + 512 * 1024 ** 2:
        raise RuntimeError("no_space")
    stop_for_files()
    moved, copied, done = [], [], 0
    job.phase = "copy"
    try:
        for s, d, size in files:
            _check(job)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            if os.path.exists(d) and os.path.getsize(d) == size:
                pass   # такой слой уже лежит в новой папке
            elif fast:
                os.replace(s, d)
                moved.append((s, d))
            else:
                copied.append(d)
                _copy(job, s, d, done, total)
            done += size
            job.tick(done, total)
        job.begin("move", "restart")
        _switch_models_dir(dst)
        save_settings(models_dir=dst)
    except BaseException:
        for s, d in moved:
            try:
                os.replace(d, s)
            except OSError:
                pass
        for d in copied:
            for f in (d, d + ".part"):
                if os.path.exists(f):
                    os.remove(f)
        if not _shutting:
            ensure_running(own=True)
        raise
    for sub in subs:
        shutil.rmtree(os.path.join(src, sub), ignore_errors=True)
    if not ensure_running(own=True):
        raise RuntimeError("engine_not_running")


def _copy(job, src, dst, base, total):
    with open(src, "rb") as fi, open(dst + ".part", "wb") as fo:
        while True:
            _check(job)
            chunk = fi.read(8 << 20)
            if not chunk:
                break
            fo.write(chunk)
            base += len(chunk)
            job.tick(base, total)
    os.replace(dst + ".part", dst)


def _download(job, part):
    done = os.path.getsize(part) if os.path.exists(part) else 0
    headers = dict(UA, **({"Range": f"bytes={done}-"} if done else {}))
    try:
        resp = _urlopen(urllib.request.Request(SETUP_URL, headers=headers), 30)
    except urllib.error.HTTPError as e:
        if e.code == 416 and done:  # .part уже целый; если нет — его отбракует проверка подписи
            return
        raise
    job._resp = resp
    if resp.status != 206:
        done = 0
    total = done + int(resp.headers.get("Content-Length") or 0)
    with open(part, "ab" if done else "wb") as f:
        while True:
            _check(job)
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            job.tick(done, total)
    job._resp = None
    if total and done != total:
        raise ConnectionError("connection closed before the end of the file")


_archs = {}   # путь к libllama.dll → (время изменения, содержимое)


def knows_arch(arch):
    """Запустит ли установленная Ollama модель такой архитектуры? Имена архитектур лежат в её libllama.dll строками.
    None — проверить не по чему (Ollama нет или она устроена иначе)."""
    if DEMO or custom() or not find_exe():
        return None
    path = os.path.join(engine_dir(), "lib", "ollama", "libllama.dll")
    try:
        stamp = os.path.getmtime(path)
        if _archs.get(path, (0,))[0] != stamp:
            with open(path, "rb") as f:
                _archs[path] = (stamp, f.read())
    except OSError:
        return None
    data = _archs[path][1]
    if b"\0llama\0" not in data:
        return None
    return b"\0" + arch.encode() + b"\0" in data


def _preload_small(name):
    """Шаблон и параметры, лежащие в репозитории Hugging Face обычными файлами, сайт отдаёт без перенаправления, и Ollama
    (0.40.16) обрывает на них установку: «no Location header in response». Передаём ей эти килобайты сами — через
    /api/blobs, он сверяет SHA-256. Не вышло — не страшно: Ollama попробует сама."""
    repo = name.partition("/")[2].partition(":")[0]
    try:
        man = json.load(_urlopen(urllib.request.Request(
            _manifest_url(name), headers=dict(UA, Accept=MANIFEST)), 15))
        for layer in man["layers"] + [man["config"]]:
            if layer["size"] > 1 << 20:
                continue
            url = f"{HF_REGISTRY}/v2/{repo}/blobs/{layer['digest']}"
            body = _urlopen(urllib.request.Request(url, headers=UA), 15).read()
            local_open(urllib.request.Request(f"{ADDR.url}/api/blobs/{layer['digest']}", data=body, method="POST"), timeout=15).read()
    except Exception:
        pass


def _pull(job):
    job.phase = "download"
    if DEMO:
        import catalog
        import hf
        known = hf.demo_model(job.model)
        size = known[3] if known else next((m for m in catalog.MODELS + [catalog.EMBED] if m["id"] == job.model), {"size": 2})["size"]
        total = int(size * 1024 ** 3)
        for i in range(1, 51):
            _check(job)
            job.tick(total * i // 50, total)
            time.sleep(0.1)
        job.phase = "verify"
        time.sleep(1)
        if not any(m["id"] == job.model for m in _demo["models"]):
            _demo["models"].append({"id": job.model, "size": size})
        _demo["fresh"].add(job.model)
        return
    _sync_proxy()
    if not ensure_running(own=True):   # и после сбоя: движок мог упасть или перезапускается с новым прокси
        raise RuntimeError(not_running())
    if job.model.split("/")[0] in HF_HOSTS:
        _preload_small(job.model)
        _check(job)
    req = urllib.request.Request(ADDR.url + "/api/pull", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"name": job.model, "stream": True}).encode())
    # Пока Ollama считает sha256 большого слоя, строк нет минутами (особенно на HDD).
    try:
        resp = local_open(req, timeout=900)
    except urllib.error.HTTPError as e:
        raise RuntimeError(http_error_text(e)) from e
    job._resp = resp
    layers = {}
    for line in resp:
        _check(job)
        msg = json.loads(line)
        if msg.get("error"):
            raise RuntimeError(msg["error"])
        status_ = msg.get("status", "")
        if msg.get("total"):
            layers[status_] = (msg.get("completed", 0), msg["total"])
            job.phase = "download"
            job.tick(sum(c for c, _ in layers.values()), sum(t for _, t in layers.values()))
        elif status_.startswith(("verifying", "writing")):
            job.phase = "verify"
        elif status_ == "success":
            return
    raise ConnectionError("connection to Ollama closed before the end of the download")


def http_error_text(e):
    """Текст ошибки из тела ответа Ollama ({"error": "…"}), а не только «HTTP Error 500»."""
    try:
        body = e.read().decode("utf-8", "replace").strip()
    except Exception:
        body = ""
    try:
        err = json.loads(body)["error"]
        body = err if isinstance(err, str) else err.get("message") or json.dumps(err, ensure_ascii=False)
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    return body[:600] or str(e)


def chat_error(text):
    """Известные ошибки ответа → «код:подробности», остальные — как есть."""
    low = text.lower()
    if "unknown model architecture" in low or "unsupported model architecture" in low:
        return "chat_arch:" + text
    if "requires more system memory" in low or "out of memory" in low or "failed to allocate" in low \
            or "unable to allocate" in low:
        return "chat_memory:" + text
    if "not found" in low and "model" in low:
        return "chat_no_model:" + text
    if "llama" in low and ("terminated" in low or "exit status" in low or "has stopped" in low):
        return "chat_crash:" + text
    return text


# ---------- полное удаление ----------
UNINSTALL_PARTS = ("models", "engine", "app")
OLLAMA_HOME = os.path.dirname(DEFAULT_MODELS_DIR)                     # ~/.ollama: ключи, история, модели
OLLAMA_DATA = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Ollama")   # логи и настройки трея
STARTUP_LNK = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup\Ollama.lnk")


def _app_exe():
    """Сам LocalAI.exe — только у собранной программы; при запуске из исходников удалять нечего."""
    return sys.executable if getattr(sys, "frozen", False) else ""


def uninstall_info():
    m = models_dir()
    count, gb = (len(_demo["models"]), round(sum(x["size"] for x in _demo["models"]), 2)) if DEMO else models_usage(m)
    return {"models": {"path": m, "count": count, "gb": gb},
            "engine": {"path": engine_dir(), "installed": status()["installed"]}, "foreign": custom(),
            "app": {"data": DATA_DIR, "exe": _app_exe()}}


def start_uninstall(parts):
    """Полное удаление: parts — что удалять из UNINSTALL_PARTS. Идущую задачу отменяем и ждём её конца."""
    global _job
    parts = [p for p in UNINSTALL_PARTS if p in parts and (p == "app" or not custom())]
    if not parts:
        return False
    with _lock:
        if _job and _job.state == "running" and _job.kind == "uninstall":
            return False
        prev, job = _job, Job(["u_stop"] + ["u_" + p for p in parts], None, "uninstall", target=parts)
        _job = job

    def run():
        if prev and prev.state == "running":
            cancel(prev)
            end = time.time() + 900   # установщик Ollama прервать нельзя — ждём
            while prev.state == "running" and time.time() < end:
                time.sleep(0.3)
        _run(job)
    threading.Thread(target=run, daemon=True).start()
    return True


def _rm_tree_progress(job, dirs):
    """Удалить папки целиком, двигая прогресс по объёму удалённых файлов."""
    files = [os.path.join(r, n) for d in dirs for r, _, ns in os.walk(d) for n in ns]
    sizes = {}
    for f in files:
        try:
            sizes[f] = os.path.getsize(f)
        except OSError:
            sizes[f] = 0
    total, done = sum(sizes.values()) or 1, 0
    job.phase = "delete"
    for f in files:
        try:
            os.remove(f)
        except OSError:
            pass
        done += sizes[f]
        job.tick(done, total)
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)
    left = [d for d in dirs if os.path.exists(d)]
    if left:
        raise RuntimeError("delete_failed:" + left[0])


def _rmdir_if_empty(path):
    try:
        os.rmdir(path)
    except OSError:
        pass


def _uninstall(job):
    parts = job.target
    job.begin("u_stop", "stop")
    if DEMO:   # имитация: на диске ничего не трогаем
        time.sleep(0.8)
        if "models" in parts:
            job.begin("u_models", "delete")
            total = int(sum(m["size"] for m in _demo["models"]) * 1024 ** 3) or 1
            for i in range(1, 26):
                job.tick(total * i // 25, total)
                time.sleep(0.06)
            _demo["models"] = []
        if "engine" in parts:
            job.begin("u_engine", "uninstall")
            time.sleep(1.5)
            _demo["engine"] = False
        if "app" in parts:
            job.begin("u_app", "cleanup")
            time.sleep(0.8)
        return
    if custom():   # удаляется только программа: чужая Ollama и её модели остаются
        kill_ollama(ours_only=True)
    else:
        stop_for_files()
    mdir, edir = models_dir(), engine_dir()
    if "models" in parts:
        # Только служебные папки Ollama; чужие файлы в папке моделей остаются.
        job.begin("u_models", "delete")
        _rm_tree_progress(job, [os.path.join(mdir, d) for d in _store_dirs(mdir)])
        _rmdir_if_empty(mdir)
        _set_user_env("OLLAMA_MODELS", None)
    if "engine" in parts:
        job.begin("u_engine", "uninstall")
        _uninstall_ollama(edir, keep=None if "models" in parts else mdir)
    if "app" not in parts:
        save_settings(**{k: None for k, p in (("models_dir", "models"), ("engine_dir", "engine")) if p in parts})
        return
    job.begin("u_app", "cleanup")
    shutil.rmtree(os.path.join(tempfile.gettempdir(), "LocalAI"), ignore_errors=True)   # скачанный установщик
    _schedule_self_delete()


def _uninstall_ollama(edir, keep):
    """Штатный деинсталлятор Ollama (Inno Setup), затем остатки. keep — папка моделей, которую надо сохранить:
    деинсталлятор Ollama сам стирает ~/.ollama/models, поэтому на время убираем её в сторону."""
    unins = os.path.join(edir, "unins000.exe")
    if not os.path.exists(unins):
        s = (_registry_engine_dir("UninstallString") or "").strip().strip('"')
        unins = s if s.lower().endswith(".exe") and os.path.exists(s) else ""
    known = {_norm(d) for d in (DEFAULT_ENGINE_DIR, _registry_engine_dir(), settings().get("engine_dir")) if d}
    aside = None
    if keep and os.path.isdir(keep) and (_inside(keep, OLLAMA_HOME) or _inside(keep, edir)):
        aside = os.path.join(os.path.dirname(edir) if _inside(keep, edir) else os.path.dirname(OLLAMA_HOME),
                             f".localai-keep-models-{os.getpid()}")
        os.replace(keep, aside)
    try:
        if unins:
            subprocess.run([unins, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=600, creationflags=NO_WINDOW)
            # Inno перезапускает себя из %TEMP% и сразу возвращает управление — ждём, пока файлы исчезнут.
            end = time.time() + 300
            while time.time() < end and (os.path.exists(os.path.join(edir, "ollama.exe"))
                                         or _registry_engine_dir("UninstallString")):
                time.sleep(1)
        elif os.path.exists(os.path.join(edir, "ollama.exe")) and _norm(edir) not in known:
            raise RuntimeError("no_uninstaller")   # чужая папка без деинсталлятора — стирать вслепую не будем
        # Остатки: папка движка (только известная папка установки), данные трея, автозапуск, ~/.ollama.
        if os.path.isdir(edir) and _norm(edir) in known:
            shutil.rmtree(edir, ignore_errors=True)
        shutil.rmtree(OLLAMA_DATA, ignore_errors=True)
        if os.path.exists(STARTUP_LNK):
            os.remove(STARTUP_LNK)
        for f in ("id_ed25519", "id_ed25519.pub", "history"):
            p = os.path.join(OLLAMA_HOME, f)
            if os.path.isfile(p):
                os.remove(p)
    finally:
        if aside:
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            os.replace(aside, keep)
    _rmdir_if_empty(os.path.join(OLLAMA_HOME, "models"))
    _rmdir_if_empty(OLLAMA_HOME)
    if os.path.exists(os.path.join(edir, "ollama.exe")):
        raise RuntimeError("engine_uninstall_failed")


def _schedule_self_delete():
    """Программа не может удалить себя на ходу: скрытый PowerShell ждёт выхода наших процессов
    (onefile: загрузчик-родитель и python-потомок), затем стирает exe, %APPDATA%\\LocalAI, распаковку _MEI и себя."""
    pids = [os.getpid()] + ([os.getppid()] if getattr(sys, "frozen", False) else [])
    targets = [DATA_DIR] + [p for p in (_app_exe(), getattr(sys, "_MEIPASS", "")) if p]
    q = lambda s: "'" + s.replace("'", "''") + "'"   # noqa: E731 — строка PowerShell
    script = os.path.join(tempfile.gettempdir(), f"localai-uninstall-{os.getpid()}.ps1")
    body = "\n".join([
        "$ErrorActionPreference = 'SilentlyContinue'",
        f"foreach ($id in @({','.join(map(str, pids))})) {{ Wait-Process -Id $id }}",
        "Start-Sleep -Seconds 1",
        f"$targets = @({','.join(q(t) for t in targets)})",
        # Профиль WebView2/Edge освобождается не сразу после выхода — несколько попыток.
        "for ($i = 0; $i -lt 30; $i++) {",
        "  $left = @($targets | Where-Object { Test-Path -LiteralPath $_ })",
        "  if ($left.Count -eq 0) { break }",
        "  foreach ($t in $left) { Remove-Item -LiteralPath $t -Recurse -Force }",
        "  Start-Sleep -Seconds 1",
        "}",
        "Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force",
    ])
    with open(script, "w", encoding="utf-8-sig") as f:   # BOM: PowerShell 5.1 иначе портит кириллицу в путях
        f.write(body)
    # Без DETACHED: PowerShell без консоли сразу выходит. BREAKAWAY — чтобы не погиб вместе с job-объектом родителя
    # (если job его не разрешает, запускаем без него).
    cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", script]
    for flags in (NO_WINDOW | 0x01000000, NO_WINDOW):   # CREATE_BREAKAWAY_FROM_JOB
        try:
            subprocess.Popen(cmd, creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True)
            return
        except OSError:
            continue
    raise RuntimeError("cleanup_failed")
