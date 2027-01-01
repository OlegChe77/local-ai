"""Самообновление: сверка VERSION с последним релизом на GitHub, скачивание LocalAI.zip и замена exe.

Работающий exe себя не перезапишет, поэтому замену делает новая версия: распаковываем её в DATA_DIR\\update и
запускаем с ключом --apply-update. Она сообщает, что запустилась (файл ready), ждёт выхода старой, ставит себя на её
место и запускает. Не запустилась — старая программа продолжает работать и показывает ошибку. Данные пользователя
(%APPDATA%\\LocalAI, модели, Ollama) не затрагиваются.

Адрес архива строится из тега релиза, а не берётся из ответа API; архив сверяется с SHA-256 из API."""
import ctypes
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile

import engine

REPO = "OlegChe77/local-ai"
ASSET, EXE = "LocalAI.zip", "LocalAI.exe"
# LOCALAI_UPDATE_API / LOCALAI_UPDATE_ZIP — только для проверки обновления без релиза.
API_URL = os.environ.get("LOCALAI_UPDATE_API") or f"https://api.github.com/repos/{REPO}/releases/latest"
ZIP_URL = os.environ.get("LOCALAI_UPDATE_ZIP") or f"https://github.com/{REPO}/releases/download/{{tag}}/{ASSET}"
PAGE_URL = f"https://github.com/{REPO}/releases/latest"
TAG = re.compile(r"v?(\d{1,4}(?:\.\d{1,4}){0,3})")
STAGE = os.path.join(engine.DATA_DIR, "update")
MAX_ZIP, MAX_EXE = 200 << 20, 400 << 20
RECHECK = 12 * 3600

_lock = threading.Lock()
_state = {"latest": "", "tag": "", "digest": "", "busy": False, "phase": "", "percent": 0, "error": ""}


def _ver(s):
    m = TAG.fullmatch(str(s or "").strip())
    if not m:
        return None
    parts = [int(x) for x in m.group(1).split(".")]
    while len(parts) > 1 and not parts[-1]:   # 1.1 и 1.1.0 — одна версия
        parts.pop()
    return tuple(parts)


def _newer(a, b):
    return bool(_ver(a) and _ver(b) and _ver(a) > _ver(b))


def target_exe():
    return sys.executable if getattr(sys, "frozen", False) else ""


def status():
    s = {k: _state[k] for k in ("latest", "busy", "phase", "percent", "error")}
    # auto — можем заменить себя сами; из исходников — только открыть страницу релиза.
    return dict(s, current=engine.APP_VERSION, available=_newer(_state["latest"], engine.APP_VERSION),
                auto=bool(target_exe()) or engine.DEMO)


def check():
    if engine.DEMO and not os.environ.get("LOCALAI_UPDATE_API"):
        _state.update(latest="99.0", tag="v99.0")   # в демо плашка видна всегда
        return
    try:
        req = urllib.request.Request(API_URL, headers=dict(engine.UA, Accept="application/vnd.github+json"))
        with urllib.request.urlopen(req, timeout=15) as r:
            rel = json.loads(r.read(2_000_000).decode("utf-8"))
        tag = str(rel.get("tag_name") or "")
        if not _ver(tag):
            return
        digest = next((str(a.get("digest") or "") for a in rel.get("assets") or [] if a.get("name") == ASSET), None)
        if digest is None:   # релиз уже создан, а архив ещё не загружен — пока не предлагаем
            return
        _state.update(latest=tag.lstrip("v"), tag=tag,
                      digest=digest[7:].lower() if digest.startswith("sha256:") else "")
    except Exception:   # нет сети, лимит GitHub — проверим в следующий раз  # noqa: BLE001
        pass


def start_background():
    def loop():
        while True:
            check()
            time.sleep(RECHECK)
    threading.Thread(target=loop, daemon=True, name="updater").start()
    threading.Thread(target=_cleanup, daemon=True).start()


def _cleanup():
    """Остатки прошлого обновления: новая версия, которая нас поставила, ещё несколько секунд занимает свой файл."""
    for _ in range(20):
        if not os.path.isdir(STAGE) or _state["busy"]:
            return
        shutil.rmtree(STAGE, ignore_errors=True)
        time.sleep(1)


# ---------- установка ----------
def start_apply(on_ready):
    """Скачать и подготовить новую версию в фоне; on_ready() — закрыть программу. False — уже идёт или нечего ставить."""
    with _lock:
        if _state["busy"] or not status()["available"]:
            return False
        _state.update(busy=True, phase="download", percent=0, error="")
    threading.Thread(target=_apply, args=(on_ready,), daemon=True).start()
    return True


def _apply(on_ready):
    try:
        if engine.DEMO:
            for i in range(0, 101, 5):
                _state["percent"] = i
                time.sleep(0.1)
            _state.update(busy=False, phase="demo")
            return
        target = target_exe()
        probe = f"{target}.{os.getpid()}.tmp"
        try:
            open(probe, "wb").close()
            os.remove(probe)
        except OSError:
            raise RuntimeError("upd_readonly") from None
        new = _fetch(_state["tag"], _state["digest"])
        _state["phase"] = "restart"
        _launch_installer(new, target)
        on_ready()   # busy остаётся: программа закрывается
    except Exception as e:  # noqa: BLE001
        text = str(e) or e.__class__.__name__
        if isinstance(e, OSError) and e.errno == 28:
            text = "disk_full"
        elif isinstance(e, urllib.error.HTTPError) and e.code == 404:
            text = "upd_missing"
        elif isinstance(e, PermissionError):
            text = "upd_readonly:" + text
        elif isinstance(e, OSError):
            text = "upd_net:" + text
        _state.update(busy=False, phase="", error=text)
        shutil.rmtree(STAGE, ignore_errors=True)


def _fetch(tag, digest):
    """Скачать архив, проверить и распаковать из него только LocalAI.exe."""
    buf, h = io.BytesIO(), hashlib.sha256()
    with urllib.request.urlopen(urllib.request.Request(ZIP_URL.format(tag=tag), headers=engine.UA), timeout=60) as r:
        total = int(r.headers.get("Content-Length") or 0)
        while chunk := r.read(256 << 10):
            buf.write(chunk)
            h.update(chunk)
            if buf.tell() > MAX_ZIP:
                raise RuntimeError("upd_bad")
            _state["percent"] = round(buf.tell() * 100 / total) if total else 0
    if total and buf.tell() != total:
        raise ConnectionError("incomplete download")
    if digest and h.hexdigest() != digest:
        raise RuntimeError("upd_bad")
    shutil.rmtree(STAGE, ignore_errors=True)
    os.makedirs(STAGE, exist_ok=True)
    new = os.path.join(STAGE, EXE)
    try:
        with zipfile.ZipFile(buf) as z:
            info = next((i for i in z.infolist() if i.filename.replace("\\", "/").split("/")[-1].lower() == EXE.lower()), None)
            if not info or info.file_size > MAX_EXE:
                raise RuntimeError("upd_bad")
            with z.open(info) as src, open(new, "wb") as dst:   # CRC проверяется при чтении
                shutil.copyfileobj(src, dst, 1 << 20)
    except (zipfile.BadZipFile, EOFError):
        raise RuntimeError("upd_bad") from None
    with open(new, "rb") as f:
        if f.read(2) != b"MZ":
            raise RuntimeError("upd_bad")
    return new


def _spawn(cmd):
    """Запуск другого onefile-exe: сбросить окружение PyInstaller, иначе он примет нашу распаковку за свою."""
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    for flags in (0x01000000, 0):   # CREATE_BREAKAWAY_FROM_JOB, если job-объект разрешает
        try:
            return subprocess.Popen(cmd, env=env, creationflags=flags, close_fds=True, cwd=os.path.dirname(cmd[0]),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except PermissionError:
            if not flags:
                raise


def _launch_installer(new, target):
    ready = os.path.join(STAGE, "ready")
    # onefile: загрузчик-родитель держит exe, пока жив, поэтому ждать надо оба процесса.
    try:
        proc = _spawn([new, "--apply-update", target, str(os.getpid()), str(os.getppid())])
    except OSError as e:   # файл не для этой Windows или его не пускает антивирус
        raise RuntimeError(f"upd_start:{e}") from e
    end = time.time() + 60   # антивирус может долго проверять новый файл
    while time.time() < end:
        if os.path.exists(ready):
            return
        if proc.poll() is not None:
            break
        time.sleep(0.2)
    proc.kill()
    raise RuntimeError("upd_start")


def run_installer(argv, log):
    """Режим «LocalAI.exe --apply-update <куда> <pid>…» — выполняет новая версия из папки update."""
    target, pids = argv[0], [int(p) for p in argv[1:]]
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    handles = [h for h in (k32.OpenProcess(0x00100000, False, p) for p in pids) if h]   # SYNCHRONIZE
    with open(os.path.join(STAGE, "ready"), "w"):
        pass
    for h in handles:
        k32.WaitForSingleObject(h, 180_000)
    backup, tmp = target + ".old", target + ".new"
    try:
        shutil.copyfile(sys.executable, tmp)
        for i in range(60):   # файл ещё могут держать загрузчик или антивирус
            try:
                os.replace(target, backup)
                break
            except OSError:
                if i == 59:
                    raise
                time.sleep(0.5)
        try:
            os.replace(tmp, target)
        except OSError:
            os.replace(backup, target)
            raise
    except OSError as e:
        log(f"update failed: {e}")
    for f in (tmp, backup):
        for _ in range(10):
            try:
                os.remove(f)
                break
            except FileNotFoundError:
                break
            except OSError:
                time.sleep(0.5)
    _spawn([target])   # новая версия, а при неудаче — прежняя
