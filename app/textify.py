"""Текст из документов пользователя: PDF (pypdfium2), DOCX (стандартная библиотека), TXT/MD. Файлы только читаем.

read(path) → ([(страница | None, текст), …], примечание) или Skip(причина). Причины и примечания — строки skip_<…> в ui/i18n.js."""
import io
import os
import re
import threading
import zipfile
import zlib
from xml.etree import ElementTree

EXTS = (".pdf", ".docx", ".txt", ".md", ".markdown")
MAX_BYTES = {".pdf": 300 << 20, ".docx": 200 << 20}   # остальное — 20 МБ
MAX_XML = 200 << 20                                    # распакованный document.xml: защита от «zip-бомб»
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_pdf_lock = threading.Lock()   # PDFium не потокобезопасен


class Skip(Exception):
    """Файл не читается — попадёт в список пропущенных."""


def read(path, check=lambda: None):
    """check() вызываем между страницами: он бросает исключение, если пользователь отменил индексацию."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if os.path.getsize(path) > MAX_BYTES.get(ext, 20 << 20):
            raise Skip("big")
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:   # занят другой программой, нет прав, исчез, файл только в облаке
        raise Skip("locked") from e
    if not data:
        raise Skip("empty")
    note = ""
    if ext == ".pdf":
        parts, note = _pdf(data, check)
    else:
        parts = _docx(data) if ext == ".docx" else [(None, _decode(data))]
    parts = [(p, clean(t)) for p, t in parts]
    parts = [(p, t) for p, t in parts if t]
    if not parts:
        raise Skip("empty")
    return parts, note


def clean(t):
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    t = re.sub(r"[\ufffe\x02]\n?|\u00ad\n?", "", t)          # перенос слова: PDFium помечает его U+FFFE или \x02
    t = re.sub(r"(?<=[a-zа-яё])-\n(?=[a-zа-яё])", "", t)
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r" ?\n ?", "\n", re.sub(r"\n\s*\n+", "\n\n", t)).strip()


# ---------- PDF ----------
def _pdf(data, check):
    import pypdfium2
    with _pdf_lock:
        try:
            pdf = pypdfium2.PdfDocument(data)
        except pypdfium2.PdfiumError as e:
            raise Skip("password" if getattr(e, "err_code", 0) == 4 or "password" in str(e).lower() else "broken") from e
        out, scans = [], 0
        try:
            for i in range(len(pdf)):
                check()
                try:
                    page = pdf[i]
                    text = page.get_textpage()
                    out.append((i + 1, text.get_text_range()))
                    text.close()
                    # Страница-картинка без текста среди обычных: её содержимое в индекс не попадёт — скажем об этом.
                    if len(out[-1][1].strip()) < 5 and next(page.get_objects(filter=[3]), None):   # FPDF_PAGEOBJ_IMAGE
                        scans += 1
                    page.close()
                except pypdfium2.PdfiumError:   # одна битая страница не мешает остальным
                    continue
        finally:
            pdf.close()
    if not out:
        raise Skip("broken")
    body = "".join(t for _, t in out)
    seen = re.sub(r"\s", "", body)
    # Скан: текста нет совсем или только номера страниц и штампы.
    if len(seen) < max(10, 3 * len(out)):
        raise Skip("scan")
    # Шрифт без таблицы символов: вместо букв — служебные коды, искать по ним нельзя.
    if sum(1 for c in seen if "\ue000" <= c <= "\uf8ff" or c == "\ufffd" or c < " ") > len(seen) * 0.3:
        raise Skip("garbled")
    return out, "partial" if scans else ""


# ---------- DOCX ----------
def _docx(data):
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":   # зашифрованный DOCX лежит в контейнере OLE
        raise Skip("password")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
            out = []
            for name in ("word/document.xml", "word/footnotes.xml", "word/endnotes.xml"):
                if name not in names:
                    continue
                if z.getinfo(name).file_size > MAX_XML:
                    raise Skip("big")
                out += _blocks(ElementTree.fromstring(z.read(name)))
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, EOFError, ValueError, RuntimeError,
            NotImplementedError, OSError, zlib.error) as e:
        raise Skip("broken") from e
    if "word/document.xml" not in names:
        raise Skip("broken")
    return [(None, "\n".join(out))]


def _blocks(el):
    """Абзацы и строки таблиц (ячейки через « | ») в порядке документа."""
    out = []
    for x in el:
        if x.tag == W + "p":
            out.append(_text(x))
        elif x.tag == W + "tbl":
            for row in _rows(x):
                cells = [" ".join(filter(None, _blocks(c))) for c in row if c.tag == W + "tc"]
                out.append(" | ".join(c.replace("\n", " ") for c in cells))
            out.append("")
        elif x.tag not in (FALLBACK, W + "sectPr"):
            out += _blocks(x)
    return out


def _rows(tbl):
    for x in tbl:
        if x.tag == W + "tr":
            yield x
        elif x.tag != W + "tbl":   # строки бывают обёрнуты в элементы управления
            yield from _rows(x)


def _text(p):
    out = []

    def walk(el):
        for x in el:
            if x.tag == W + "t":
                out.append(x.text or "")
            elif x.tag == W + "tab":
                out.append("\t")
            elif x.tag in (W + "br", W + "cr"):
                out.append("\n")
            elif x.tag == W + "noBreakHyphen":
                out.append("-")
            elif x.tag not in (FALLBACK, W + "pPr", W + "rPr"):   # Fallback повторяет текст надписи
                walk(x)
                if x.tag == W + "p":   # абзац внутри надписи
                    out.append("\n")
    walk(p)
    return "".join(out)


# ---------- TXT, MD ----------
def _decode(data):
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if data.startswith(bom):
            return data.decode(enc, "replace")
    if b"\x00" in data[:4096]:
        raise Skip("broken")   # двоичный файл с расширением .txt
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    # Старые русские файлы: Windows-1251 или DOS (866). В настоящем тексте больше всего строчных букв.
    score = lambda s: sum(1 for c in s if "а" <= c <= "я" or c == "ё")   # noqa: E731
    return max((data.decode(e, "replace") for e in ("cp1251", "cp866")), key=lambda s: score(s[:20000]))


# ---------- нарезка ----------
def split(text, size=1000, overlap=150):
    """Части около size символов: рвём по абзацу, строке, концу предложения или пробелу."""
    out, a, n = [], 0, len(text)
    while a < n:
        b = min(n, a + size)
        if b < n:
            win = text[a + size // 2:b]
            for pat in (r"\n\n", r"\n", r"[.!?…;]\s", r"\s"):
                hits = list(re.finditer(pat, win))
                if hits:
                    b = a + size // 2 + hits[-1].end()
                    break
        part = text[a:b].strip()
        if part:
            out.append(part)
        if b >= n:
            break
        a = b - overlap
        m = re.search(r"\s", text[a:b])   # не с середины слова
        a = a + m.end() if m else b
    return out
