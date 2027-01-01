"""Окно программы (pywebview + WebView2), а если оно не работает — та же страница в Edge, Chrome или обычном браузере.

pywebview о сбое WebView2 не сообщает: окно остаётся пустым и тёмным. Поэтому за запуском следим сами: ошибка
инициализации и падение движка видны сразу, зависание — по отсутствию шагов вперёд (движок готов → страница
запрошена → первый /api/ping). Кто пингует, видно по метке ?w= в адресе: «win» — наше окно, «b1», «b2»… — браузер."""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import webbrowser
from ctypes import wintypes

import engine
import server
import single

STALL = 45          # с без шагов вперёд — окно не откроется. Первый запуск WebView2 на медленном ПК укладывается
CLOSE_WAIT = 5      # с на закрытие пустого окна; дольше — его поток завис
TAB_SILENCE = 1800  # с: вкладку обычного браузера система может усыпить, это ещё не закрытие
APP_SILENCE = 90    # с: окно Edge открыл другой процесс; в скрытом окне таймеры срабатывают раз в минуту
BYE_WAIT = 10       # с после прощания страницы: это могла быть перезагрузка (F5)

user32 = ctypes.WinDLL("user32")
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]


class Stuck(BaseException):
    """Прерывает webview.start(), если поток окна завис и не закрывается."""


def windows_version():
    """Без модуля platform: в Python 3.12 он спрашивает WMI, а тот бывает сломан и тормозит."""
    import winreg

    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("major", wintypes.DWORD), ("minor", wintypes.DWORD),
                    ("build", wintypes.DWORD), ("platform", wintypes.DWORD), ("sp", wintypes.WCHAR * 128)]
    i = Info(ctypes.sizeof(Info))
    ctypes.WinDLL("ntdll").RtlGetVersion(ctypes.byref(i))
    rev = ""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as k:
            rev = f".{winreg.QueryValueEx(k, 'UBR')[0]}"
    except OSError:
        pass
    return f"{i.major}.{i.minor}.{i.build}{rev}"


def profile_dir(name, log):
    """Папка профиля WebView2 или браузера. Недоступна для записи — временная: иначе движок не запустится."""
    path = os.path.join(engine.DATA_DIR, name)
    try:
        os.makedirs(path, exist_ok=True)
        with tempfile.TemporaryFile(dir=path):
            return path
    except OSError as e:
        log(f"profile folder '{name}' is not writable ({e.__class__.__name__} {e.errno}), using a temporary one")
        return os.path.join(tempfile.gettempdir(), f"LocalAI-{name}")


# ---------- своё окно ----------
class Window:
    def __init__(self, log):
        self.log, self.win, self.reason = log, None, ""
        self.engine_ready, self.stuck = False, False
        self._reloads = []
        self._done, self._lock = threading.Event(), threading.Lock()

    def run(self, url, **options):
        """Показать окно и ждать закрытия. Возвращает причину сбоя или "" — окно работало и закрыто."""
        import webview
        from webview.platforms import edgechromium
        from Microsoft.Web.WebView2.Core import CoreWebView2Environment
        try:
            version = CoreWebView2Environment.GetAvailableBrowserVersionString(None)
        except Exception as e:   # реестр может уверять, что WebView2 есть, — верим загрузчику
            self.log("WebView2: none")
            return "WebView2 not found: " + str(e).splitlines()[0]
        self.log(f"WebView2: {version}")
        from webview.platforms import winforms
        if winforms.renderer != "edgechromium":   # старый .NET: pywebview взял бы mshtml, где страница не работает
            return f"pywebview chose {winforms.renderer}"
        self._hook(edgechromium.EdgeChrome)
        self.win = webview.create_window(single.TITLE, url + "?w=win", **options)
        main = threading.get_ident()
        # Потоки свои и фоновые: тот, что запускает webview.start(func), не фоновый — после закрытия окна
        # он ждал бы вечно, и процесс оставался бы невидимым, держа порт и мьютекс.
        threading.Thread(target=self._close_on_quit, daemon=True).start()
        threading.Thread(target=self._watch, args=(main,), daemon=True).start()
        try:
            # private_mode=False — иначе pywebview не сохраняет localStorage (чаты, тема, модель) между запусками.
            webview.start(private_mode=False, storage_path=profile_dir("webview", self.log))
            with self._lock:
                self._done.set()
        except Stuck:
            self.stuck = True
        finally:
            self._done.set()
        if not self.reason and not server.pages.get("win"):
            self.log("window closed before the page appeared")
        return self.reason

    def _close_on_quit(self):   # обновление или полное удаление просит закрыть программу
        server.quit_event.wait()
        self.win.destroy()

    def fail(self, reason):
        """Из любого потока: окно не работает. Закрывает его _watch — обработчик WebView2 ждать не должен."""
        if not self._done.is_set() and not server.quit_event.is_set() and not user32.GetSystemMetrics(0x2000):
            self.reason = self.reason or reason   # 0x2000 — SM_SHUTTINGDOWN: Windows сама гасит процессы

    def _watch(self, main):
        begin, idle, step, seen = time.monotonic(), 0.0, None, False
        while not self.reason:
            if self._done.wait(0.25):
                return
            if seen:
                continue
            if server.pages.get("win"):
                seen = True
                self.log(f"page ready in {time.monotonic() - begin:.1f} s")
                continue
            now = (self.engine_ready, server.requested.get("win"))
            # Считаем свои шаги, а не часы: ПК мог уснуть, а перегруженному нужно больше времени.
            idle, step = (idle + 0.25, step) if now == step else (0.0, now)
            if idle >= STALL:
                self.fail(f"no response for {STALL} s (engine ready: {now[0]}, page requested: {bool(now[1])})")
        hwnd = next((h for h, pid, _ in single.windows() if pid == os.getpid()), None)
        if hwnd:
            user32.ShowWindowAsync(hwnd, 0)   # сразу, даже если поток окна завис
        threading.Thread(target=self._destroy, daemon=True).start()
        self._done.wait(CLOSE_WAIT)
        time.sleep(1)
        self._kill_engine()   # может освободить и поток окна
        if self._done.wait(CLOSE_WAIT):
            return
        with self._lock:
            if not self._done.is_set():
                self.log("the window does not close, leaving it hidden")
                ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(main), ctypes.py_object(Stuck))

    def _kill_engine(self):
        """Зависший WebView2 остался бы в памяти, и следующий запуск подключился бы к нему же."""
        me, born = os.getpid(), engine._proc_info(os.getpid())[1]
        # Время создания — потому что номера процессов повторяются: чужого «потомка» не трогаем.
        left = [pid for pid, parent, name in engine._processes() if parent == me and name == "msedgewebview2.exe"
                and engine._proc_info(pid)[1] > born]
        if left:
            self.log("WebView2 did not exit by itself, ending it")
            engine._terminate(left)

    def _destroy(self):
        try:
            self.win.destroy()
        except Exception:
            self.log("window close:\n" + traceback.format_exc())

    def _hook(self, chrome):
        ready = chrome.on_webview_ready

        def on_ready(view, sender, args):
            if not args.IsSuccess:
                return self.fail("WebView2 failed to start: " + str(args.InitializationException))
            try:
                ready(view, sender, args)
                self.engine_ready = True
                sender.NavigationCompleted += self._on_navigated
                sender.CoreWebView2.ProcessFailed += lambda _, a: self._on_process_failed(sender, a)
            except Exception:
                self.fail("WebView2 setup failed:\n" + traceback.format_exc())
        chrome.on_webview_ready = on_ready

    def _on_navigated(self, _, args):
        status = str(args.WebErrorStatus)
        if not args.IsSuccess and status != "OperationCanceled":
            self.fail("the page did not open: " + status)

    def _on_process_failed(self, view, args):
        kind = str(args.ProcessFailedKind)
        self.log("WebView2 process failed: " + kind)
        if kind == "BrowserProcessExited":   # окно уже не оживёт
            return self.fail("WebView2 browser process exited")
        if kind == "RenderProcessExited":    # страницу можно открыть заново; GPU и прочие процессы движок поднимет сам
            now = time.monotonic()
            self._reloads = [t for t in self._reloads if now - t < 60] + [now]
            if len(self._reloads) > 2:
                return self.fail("the page keeps crashing")
            try:
                view.Reload()
            except Exception as e:
                self.fail(f"reload failed: {e}")


# ---------- запасной путь: браузер ----------
def app_browsers():
    """Edge и Chrome: умеют показать страницу отдельным окном, без вкладок и адресной строки."""
    roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "ProgramW6432", "LOCALAPPDATA")]
    out = []
    for name, rel in (("msedge", r"Microsoft\Edge\Application\msedge.exe"), ("chrome", r"Google\Chrome\Application\chrome.exe")):
        found = [p for p in (os.path.join(r, rel) for r in roots if r) if os.path.isfile(p)] or [shutil.which(name)]
        out += [p for p in found[:1] if p]
    return out


def _spawn(cmd):
    """PyInstaller отдаёт потомкам свою папку распаковки для поиска DLL — браузеру она ни к чему и мешала бы её стереть."""
    k = ctypes.WinDLL("kernel32")
    k.SetDllDirectoryW(None)
    try:
        return subprocess.Popen(cmd, cwd=os.environ.get("SystemRoot"), stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        if hasattr(sys, "_MEIPASS"):
            k.SetDllDirectoryW(engine.ROOT)


class Browser:
    def __init__(self, url, log):
        self.url, self.log, self.proc, self.exe = url, log, None, ""
        self.own = False   # окно держит запущенный нами процесс, а не тот, которому он передал адрес

    def run(self, reason):
        """Открыть страницу в браузере и ждать, пока её закроют или программу попросят выйти."""
        server.fallback = True
        self.log("own window failed: " + reason)
        try:
            if server.page_alive():   # человек уже открыл адрес в браузере сам
                self.log("fallback: the page is already open")
            elif not self._open():
                return
            with open(single.URL_FILE, "w", encoding="utf-8") as f:
                f.write(self.url)
            self._wait_closed()
        finally:
            try:
                os.remove(single.URL_FILE)
            except OSError:
                pass
            self._close()

    def _open(self):
        browsers = app_browsers()
        for n, exe in enumerate(browsers, 1):
            self.exe = os.path.basename(exe).lower()
            # Профиль отдельный: чужие настройки, расширения и вкладки нам не нужны. У Chrome, если есть и Edge, — свой.
            profile = profile_dir("browser" if n == 1 else "browser-chrome", self.log)
            try:
                self.proc = _spawn([exe, f"--app={self.url}?w=b{n}", "--window-size=1120,760", f"--user-data-dir={profile}",
                                    "--no-first-run", "--no-default-browser-check", "--disable-background-mode",
                                    "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
                                    # иначе после закрытия окна Edge оставляет в фоне свой «ускоренный запуск»
                                    "--disable-features=msEdgeStartupBoost"])
            except OSError as e:
                self.log(f"fallback: {self.exe} did not start: {e}")
                continue
            if self._wait_page(STALL):
                self.log(f"fallback: {self.exe} window")
                return True
            self.log(f"fallback: {self.exe} did not show the page (exit code {self.proc.poll()})")
            self._close()
            if server.quit_event.is_set():
                return False
        self.proc, self.exe = None, ""
        if self._wait_page(5):   # вкладка от прошлого запуска ожила сама
            self.log("fallback: the page is already open")
            return True
        try:
            ok = webbrowser.open(f"{self.url}?w=b0")
        except Exception:
            ok = False
        if ok and self._wait_page(60):
            self.log("fallback: default browser")
            return True
        self.log("fallback: no browser showed the page, telling the user the address")
        box = threading.Thread(target=self._message, daemon=True)
        box.start()
        while box.is_alive() and not server.quit_event.wait(1):   # адрес работает, пока сообщение открыто
            pass
        return server.page_alive()

    def _wait_page(self, seconds):
        """Ждём первый сигнал страницы. Процесс браузера вышел — либо сбой, либо он передал адрес уже открытому."""
        gone = 0
        for _ in range(int(seconds * 4)):
            if server.page_alive():
                return True
            if server.quit_event.wait(0.25):
                return False
            gone += bool(self.proc and self.proc.poll() is not None)
            if gone > 80:
                return False
        return server.page_alive()

    def _message(self):
        ru = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x19
        text = (f"Local AI не смогла открыть своё окно.\n\nОткройте в любом браузере адрес:\n{self.url}\n\n"
                "Сначала откройте адрес, потом закройте это сообщение: без открытой страницы программа завершится.\n\n"
                f"Чтобы вернуть обычное окно, установите WebView2 Runtime с сайта Microsoft:\n{server.WEBVIEW2_URL}\n\n"
                "Ctrl+C копирует текст этого сообщения." if ru else
                f"Local AI could not open its window.\n\nOpen this address in any browser:\n{self.url}\n\n"
                "Open the address first, then close this message: without an open page the app will exit.\n\n"
                f"To get the normal window back, install WebView2 Runtime from Microsoft:\n{server.WEBVIEW2_URL}\n\n"
                "Ctrl+C copies the text of this message.")
        user32.MessageBoxW(None, text, single.TITLE, 0x30 | 0x10000 | 0x40000)   # значок «!», поверх других окон

    def _own_windows(self):
        """Окна нашего браузера; если он передал страницу другому процессу — окна с нашим заголовком."""
        pid = self.proc.pid if self.proc and self.proc.poll() is None else 0
        if not self.exe or self.own and not pid:   # своё окно уже закрыто; такой же заголовок — у чужого
            return []
        return [h for h, p, name in single.windows(any_title=bool(pid)) if (p == pid if pid else name == self.exe)]

    def _wait_closed(self):
        last, silent = None, 0
        while not server.quit_event.wait(1):
            now = server.last_signal()
            silent = 0 if now != last else silent + 1   # тики, а не часы: после сна ПК страница не успеет ответить
            last = now
            shown = bool(self.proc and self.proc.poll() is None and self._own_windows())
            self.own = self.own or shown
            if shown or not silent:
                continue
            if self.own:
                limit = 2
            elif now is None:
                limit = BYE_WAIT
            else:
                limit = APP_SILENCE if self.exe else TAB_SILENCE
            if silent >= limit:
                return self.log("fallback: the page is closed")

    def _close(self):
        """Закрыть окно браузера по-хорошему: после TerminateProcess он предлагал бы «восстановить страницы»."""
        if not self.exe:
            return   # вкладку обычного браузера не трогаем: страница сама скажет, что программа закрыта
        for h in self._own_windows():
            user32.PostMessageW(h, 0x10, 0, 0)   # WM_CLOSE
        if self.proc.poll() is None:
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
