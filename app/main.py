"""Точка входа: поднимает локальный сервер и открывает окно (window.py: pywebview, запасной вариант — браузер)."""
import os
import sys
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "LocalAI")


def log(text):
    """Для разбора жалоб: версии, причина сбоя, запасной путь. Ни чатов, ни токена сессии здесь быть не должно."""
    path = os.path.join(DATA_DIR, "log.txt")
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        big = os.path.exists(path) and os.path.getsize(path) > 256 << 10
        with open(path, "w" if big else "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:   # диск полон или файл занят — из-за журнала программа падать не должна
        pass


class Api:
    """Доступно странице как window.pywebview.api."""

    def pick_folder(self, start=""):
        import webview
        kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or webview.FOLDER_DIALOG
        res = webview.windows[0].create_file_dialog(kind, directory=start if os.path.isdir(start or "") else "")
        return res[0] if res else None


MENU = {"undo", "redo", "cut", "copy", "paste", "pasteAndMatchStyle", "selectAll", "copyImage"}


def enable_edit_menu():
    """pywebview без режима отладки отключает меню правой кнопки целиком. Возвращаем штатное меню WebView2, но только
    с правкой текста: «Обновить», «Сохранить как» и прочее от браузера в программе не нужны."""
    from webview.platforms import edgechromium

    def on_menu(_, args):
        try:
            items = args.MenuItems
            for i in reversed(range(items.Count)):
                sep = str(items[i].Kind) == "Separator"
                # Разделитель оставляем только между двумя пунктами.
                if (sep and (i == items.Count - 1 or str(items[i + 1].Kind) == "Separator")) \
                        or (not sep and items[i].Name not in MENU):
                    items.RemoveAt(i)
            while items.Count and str(items[0].Kind) == "Separator":
                items.RemoveAt(0)
            args.Handled = items.Count == 0
        except Exception:
            args.Handled = True
            log("context menu:\n" + traceback.format_exc())

    ready = edgechromium.EdgeChrome.on_webview_ready

    def on_ready(self, sender, args):
        ready(self, sender, args)
        try:
            if args.IsSuccess:
                sender.CoreWebView2.ContextMenuRequested += on_menu
                sender.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True
        except Exception:   # старый WebView2 без ContextMenuRequested — останутся Ctrl+C и Ctrl+V
            log("context menu off:\n" + traceback.format_exc())
    edgechromium.EdgeChrome.on_webview_ready = on_ready


def main():
    if sys.argv[1:2] == ["--apply-update"]:   # мы — новая версия из папки update: ставим себя вместо старой
        import updater
        return updater.run_installer(sys.argv[2:], log)
    import single
    if not single.claim():
        return
    import engine
    import server
    import window
    log(f"--- Local AI {engine.APP_VERSION}, Windows {window.windows_version()}")
    srv, url = server.start()
    view = window.Window(log)
    try:
        try:
            try:
                enable_edit_menu()
            except Exception:
                log("context menu off:\n" + traceback.format_exc())
            # text_select: без него pywebview запрещает выделять текст, и Ctrl+C копировать нечего. Что не выделяется
            # (кнопки, панели), решает style.css.
            reason = view.run(url, width=1120, height=760, min_size=(820, 560),
                              background_color="#0b0d14", js_api=Api(), text_select=True)
        except Exception:
            reason = "error:\n" + traceback.format_exc()
        if reason:
            window.Browser(url, log).run(reason)
    finally:
        # Окно закрыто: Ollama (трей и сервер) не оставляем в фоне — она держит видеопамять.
        engine.shutdown()
        if view.stuck:   # зависший поток окна не дал бы процессу выйти
            os._exit(0)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log(traceback.format_exc())
        raise
