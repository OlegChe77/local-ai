"""Один экземпляр программы: второй запуск не открывает второе окно, а показывает уже открытое.

Раньше второй экземпляр садился на другой порт (пустые чаты), а при закрытии гасил Ollama первому."""
import ctypes
import hashlib
import os
import re
import time
import webbrowser
from ctypes import wintypes

import engine

TITLE = "Local AI"
PID_FILE = os.path.join(engine.DATA_DIR, "app.pid")
URL_FILE = os.path.join(engine.DATA_DIR, "app.url")   # есть, только пока страница открыта в браузере (window.py)
BROWSERS = ("msedge.exe", "chrome.exe", "firefox.exe", "browser.exe", "opera.exe", "brave.exe", "vivaldi.exe")
_mutex = None   # держим до конца процесса


def _acquire():
    """Именованный мьютекс, свой для каждой папки данных. Его освобождает сама Windows — и при аварии."""
    global _mutex
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = wintypes.HANDLE
    k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    key = hashlib.sha256((os.path.normcase(engine.DATA_DIR) + str(engine.DEMO)).encode()).hexdigest()[:16]
    h = k.CreateMutexW(None, False, "Local\\LocalAI-" + key)
    if ctypes.get_last_error() == 183:   # ERROR_ALREADY_EXISTS
        k.CloseHandle(h)
        return False
    _mutex = h
    return True


def windows(any_title=False, tab=False):
    """Видимые окна программы: [(hwnd, pid, имя exe)]. tab — и «Local AI — Mozilla Firefox», когда открыта эта вкладка."""
    u, found = ctypes.windll.user32, []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        buf, owner = ctypes.create_unicode_buffer(256), wintypes.DWORD()
        u.GetWindowTextW(hwnd, buf, 256)
        t = buf.value
        if (t == TITLE or any_title and t or tab and re.match(TITLE + " [-–—] ", t)) and u.IsWindowVisible(hwnd):
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            found.append((hwnd, owner.value, os.path.basename(engine._proc_info(owner.value)[0]).lower()))
        return True

    u.EnumWindows(visit, 0)
    return found


def _show_first():
    """Поднять окно первого экземпляра: его собственное (pywebview) или окно Edge/Chrome запасного режима."""
    try:
        with open(PID_FILE, encoding="utf-8") as f:
            pid = int(f.read())
    except (OSError, ValueError):
        pid = 0
    u = ctypes.windll.user32
    found = [h for h, owner, exe in windows() if owner == pid or exe in ("msedge.exe", "chrome.exe")]
    try:
        with open(URL_FILE, encoding="utf-8") as f:
            url = f.read().strip()
    except OSError:
        url = ""
    if not found and re.fullmatch(r"http://127\.0\.0\.1:\d+/", url):   # страница во вкладке обычного браузера
        found = [h for h, _, exe in windows(tab=True) if exe in BROWSERS]
        if not found:   # вкладка не на виду — откроем ещё одну, чаты в обеих одни и те же
            return webbrowser.open(url + "?w=b0")
    for hwnd in found[:1]:
        if u.IsIconic(wintypes.HWND(hwnd)):
            u.ShowWindow(wintypes.HWND(hwnd), 9)   # SW_RESTORE
        u.SetForegroundWindow(wintypes.HWND(hwnd))
    return bool(found)


def claim(wait=25):
    """True — мы единственные. False — программа уже открыта (её окно показано), надо выйти.
    Окна может не быть: первая ещё запускается или уже закрывается — ждём."""
    end = time.time() + wait
    while not _acquire():
        if _show_first():
            return False
        if time.time() > end:
            ru = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x19
            ctypes.windll.user32.MessageBoxW(
                None, "Local AI уже запущена или ещё закрывается. Подождите минуту и откройте снова." if ru else
                "Local AI is already running or still closing. Wait a minute and open it again.", TITLE, 0x40)
            return False
        time.sleep(0.4)
    os.makedirs(engine.DATA_DIR, exist_ok=True)
    with open(PID_FILE, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    try:
        os.remove(URL_FILE)   # остался после аварии
    except OSError:
        pass
    return True
