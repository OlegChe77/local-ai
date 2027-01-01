"""Модели с Hugging Face: поиск GGUF, выбор варианта (квантования) под этот ПК и проверка перед установкой.
Ставит их Ollama сама: hf.co/<автор>/<модель>:<квант>. В демо — готовый список без сети."""
import json
import re
import statistics
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import catalog
import engine

SITE = "https://huggingface.co"
GB = 1024 ** 3
TTL = 3600
PAGE = 24            # сколько моделей разбираем подробно (на каждую — отдельный запрос)

_ID = r"[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9_][\w.-]{0,95}"
NAME = re.compile(rf"hf\.co/{_ID}:[\w][\w.-]{{0,127}}", re.A)

# Архитектуры, которые понимает Ollama 0.40.16 (таблица имён в её libllama.dll), кроме заведомо не чатовых.
# Это запасной список: если Ollama установлена, спрашиваем её саму — engine.knows_arch().
ARCHS = set("""llama llama4 deci falcon grok gpt2 gptj gptneox mpt baichuan starcoder refact bloom stablelm qwen qwen2
qwen2moe qwen2vl qwen3 qwen3moe qwen3next qwen3vl qwen3vlmoe qwen35 qwen35moe qwen4exp phi2 phi3 phimoe plamo plamo2
plamo3 codeshell orion internlm2 minicpm minicpm3 gemma gemma2 gemma3 gemma3n gemma4 starcoder2 mamba mamba2 jamba
falcon-h1 xverse command-r cohere2 cohere2moe dbrx olmo olmo2 olmoe muse-glimmer muse-spark openelm arctic deepseek
deepseek2 deepseek32 deepseek4 deepseek41 chatglm glm4 glm4moe glm-dsa bitnet jais jais2 nemotron nemotron_h
nemotron_h_moe exaone exaone4 exaone-moe rwkv6 rwkv6qwen2 rwkv7 arwkv7 granite granitemoe granitehybrid chameleon plm
bailingmoe bailingmoe2 bailingmoe3 dots1 arcee afmoe laguna ernie4_5 ernie4_5-moe hunyuan-moe hunyuan-dense hunyuan_vl
hy_v3 hy_v4 smollm3 gpt-oss lfm2 lfm2moe lfm3 dream smallthinker llada llada-moe seed_oss grovemoe apertus minimax-01
minimax-m2 minimax-m3 cogvlm pangu-embedded mistral3 mistral4 mistral-large4 mimo2 step35 kimi-linear kimi-k3 glm5-next
mellum nanbeige""".split())
# Не для чата: эмбеддинги, речь, черновые модели. Ollama часть из них знает, но разговаривать с ними нельзя.
NOT_CHAT_ARCH = re.compile(r"bert|embed|encoder|tts|wavtokenizer|dflash|eagle|-assistant$|whisper|audio|^clip$|^(t5|sd|flux)", re.I)
NOT_CHAT_TASK = re.compile(r"speech|audio|to-image|to-video|to-3d|feature-extraction|similarity|ranking|classification"
                           r"|segmentation|detection|fill-mask|depth", re.I)
ADULT = re.compile(r"uncensor|abliterat|heretic|nsfw|erotic|unbound|obliterat", re.I)   # в «популярных» не предлагаем

_QUANT = re.compile(r"(?:^|[-_.])((?:UD-)?I?Q(\d)(?:_(?:\d+|K|S|M|L|XL|XS|XXS|NL|P))*|BF16|F16|F32)(?=[-_.]|$)", re.I)
_SHARD = re.compile(r"-\d{5}-of-\d{5}\.gguf$|\.gguf[._-]?part|\.gguf-split", re.I)
_PARTS = re.compile(r"mmproj|imatrix|(^|/)(mtp|draft|vocab)[-_./]", re.I)   # служебные файлы рядом с моделью
_MOE = re.compile(r"\bA\d+(\.\d+)?B\b|moe|gpt-oss|mixtral", re.I)

_cache, _cache_lock = {}, threading.Lock()


class HFError(Exception):
    """Текст — «код:подробности», как у остальных ошибок программы."""


# ---------- сеть ----------
def _open(url, headers=None, timeout=20):
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=dict(engine.UA, **(headers or {}))), timeout=timeout)
    except urllib.error.HTTPError as e:
        text = engine.http_error_text(e)
        code = engine.net_error(text)
        if not code.startswith("hf_"):
            # Несуществующую и закрытую модель сайт без входа не различает: на обе отвечает 401.
            code = {401: "hf_not_found", 404: "hf_not_found", 429: "hf_busy"}.get(e.code) or engine.net_error(str(e)) or "net_lost"
        raise HFError(f"{code}:{text}") from e
    except OSError as e:
        raise HFError(f"{engine.net_error(str(e)) or 'net_lost'}:{e}") from e


def _get(url, headers=None):
    try:
        with _open(url, headers) as r:
            return r.read()
    except HFError:
        raise
    except Exception as e:  # noqa: BLE001 — обрыв посреди ответа
        raise HFError(f"net_lost:{e}") from e


def _cached(key, make, ttl=TTL):
    with _cache_lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    data = make()
    with _cache_lock:
        if len(_cache) > 400:
            _cache.clear()
        _cache[key] = (time.time(), data)
    return data


def _list(limit, **params):
    q = [("filter", "gguf"), ("sort", "downloads"), ("limit", str(limit))]
    q += [(k, v) for k, v in params.items() if v]
    q += [("expand[]", x) for x in ("downloads", "gated", "pipeline_tag", "cardData")]
    url = f"{SITE}/api/models?{urllib.parse.urlencode(q)}"
    return _cached(url, lambda: json.loads(_get(url)), 600 if params else TTL)


def _details(mid):
    url = f"{SITE}/api/models/{mid}?blobs=true"
    return _cached(url, lambda: json.loads(_get(url)))


# ---------- что за модель ----------
def parse(text):
    """Ссылка или имя модели → {"id", "tag", "file"}; обычный поисковый запрос → None."""
    s = re.sub(r"^\s*(ollama\s+(run|pull)\s+)?|\s+$", "", text or "")
    m = re.match(r"(?:https?://)?(?:www\.)?(?:huggingface\.co|hf\.co)/(.*)", s, re.I)
    rest = urllib.parse.unquote((m.group(1) if m else s).split("?")[0].split("#")[0]).strip("/")
    m2 = re.match(rf"({_ID})(?::([\w.-]+))?(?:/(?:blob|resolve|tree|raw)/[^/]+(?:/(.+))?)?(?:/.*)?$", rest, re.A)
    if not m2 or (not m and not re.fullmatch(rf"{_ID}(:[\w.-]+)?", rest, re.A)):
        return None
    file = m2.group(3) or ""
    return {"id": m2.group(1), "tag": m2.group(2) or "", "file": file if file.lower().endswith(".gguf") else ""}


def quant_of(path):
    """«…-UD-Q4_K_M.gguf» → ("UD-Q4_K_M", 4); без квантования в имени → ("", 0)."""
    found = list(_QUANT.finditer(re.sub(r"\.gguf$", "", path.rsplit("/", 1)[-1], flags=re.I)))
    if not found:
        return "", 0
    q = found[-1]
    return q.group(1).upper(), int(q.group(2) or (32 if q.group(1).upper() == "F32" else 16))


def _files(d):
    """Файлы репозитория: модели целиком, есть ли части, размер зрения (mmproj)."""
    whole, sharded, eyes = [], False, []
    for s in d.get("siblings") or []:
        path, size = s.get("rfilename", ""), s.get("size") or 0
        if _SHARD.search(path):
            sharded = True
        elif not path.lower().endswith(".gguf") or not size:
            continue
        elif "mmproj" in path.lower():
            eyes.append(size)
        elif not _PARTS.search(path):
            q, bits = quant_of(path)
            whole.append({"path": path, "size": size, "quant": q, "bits": bits})
    return whole, sharded, statistics.median(eyes) if eyes else 0


def _params(f):
    """Примерное число параметров по размеру файла: сведения сайта иногда относятся к служебному файлу."""
    return f["size"] * 8 / (f["bits"] + 0.5 if f["bits"] < 16 else f["bits"]) if f["bits"] else 0


def _main_files(files):
    """Рядом с моделью бывают её маленькие помощники (черновая модель и т. п.) — оставляем саму модель."""
    big = max(map(_params, files), default=0)
    return [f for f in files if not f["bits"] or _params(f) > big * 0.5]


class PC:
    """Железо и место на диске — всё, что нужно для оценки."""
    def __init__(self, hw, engine_installed, engine_free_gb):
        self.hw, self.installed, self.engine_free = hw, engine_installed, engine_free_gb

    def rate(self, gb, moe=False):
        mode = catalog.rate({"size": gb}, self.hw)
        disk = catalog.disk_ok(gb, self.hw, self.installed, self.engine_free)
        # MoE считает лишь малую часть весов за раз, поэтому быстрая и мимо видеокарты — как fast_cpu в каталоге.
        fast = mode == "gpu" or (mode != "no" and (moe or gb <= 1.5))
        return {"mode": mode, "disk_ok": disk, "verdict": "no" if mode == "no" or not disk else "fast" if fast else "slow"}


def pick(files, eyes, pc):
    """Лучший вариант под ПК. В видеопамяти целиком — самый качественный (но не тяжелее Q5, у маленьких — Q8:
    дальше растёт только размер). Мимо видеокарты — Q4: меньше файл, выше скорость. Ниже Q3 — лишь когда иначе никак."""
    gb = lambda f: (f["size"] + eyes) / GB   # noqa: E731
    room = [f for f in files if catalog.disk_ok(gb(f), pc.hw, pc.installed, pc.engine_free)] or files
    top = 8 if statistics.median(map(_params, files)) < 5e9 else 5
    on_gpu = [f for f in room if 3 <= f["bits"] <= top and pc.rate(gb(f))["mode"] == "gpu"]
    if on_gpu:
        return max(on_gpu, key=lambda f: f["size"])
    order = {4: 0, 5: 1, 3: 2, 6: 3, 8: 4, 7: 4, 2: 5, 1: 6, 16: 7, 32: 9}
    rest = sorted(room, key=lambda f: (order.get(f["bits"], 8), not f["quant"].endswith("Q4_K_M"), -f["size"]))
    return next((f for f in rest if pc.rate(gb(f))["mode"] != "no"), None) or min(room, key=lambda f: f["size"])


def _license(card):
    lic = card.get("license")
    lic = ", ".join(map(str, lic)) if isinstance(lic, list) else lic or ""
    return str(card.get("license_name") or lic) if lic in ("", "other") else str(lic)


def _caps(d, eyes):
    tpl = (d.get("gguf") or {}).get("chat_template") or ""
    tpl = tpl if isinstance(tpl, str) else json.dumps(tpl)
    out = ["text", "code"]
    if re.search(r"enable_thinking|<think|reasoning_content|thinking", tpl):
        out.append("think")
    if eyes:
        out.append("vision")
    return out + (["tools"] if re.search(r"\btools\b", tpl) else [])


def _arch_problem(arch):
    """"" — Ollama такую модель запустит; иначе код причины."""
    if not arch:
        return "hf_arch"
    if NOT_CHAT_ARCH.search(arch):
        return "hf_not_chat"
    knows = engine.knows_arch(arch)
    if knows is None:
        return "" if arch in ARCHS else "hf_arch"
    return "" if knows else "old_ollama" if arch in ARCHS else "hf_arch"


def describe(d, pc, tag="", file=""):
    """Сведения сайта → строка для списка. problem — код, почему поставить нельзя (тексты err_<код> в i18n)."""
    mid, card, gguf = d["id"], d.get("cardData") or {}, d.get("gguf") or {}
    author, _, repo = mid.partition("/")
    files, sharded, eyes = _files(d)
    item = {"id": mid, "author": author, "title": re.sub(r"[-_.]?gguf$", "", repo, flags=re.I) or repo,
            "downloads": d.get("downloads") or 0, "license": _license(card), "arch": gguf.get("architecture") or "",
            "caps": _caps(d, eyes), "problem": "", "size": 0, "quant": "", "name": "", "file": "",
            "mode": "no", "verdict": "no", "disk_ok": True, "moe": False, "chat": bool(gguf.get("chat_template"))}
    if d.get("gated"):
        item["problem"] = "hf_gated"
    elif NOT_CHAT_TASK.search(d.get("pipeline_tag") or ""):
        item["problem"] = "hf_not_chat"
    elif not files:
        item["problem"] = "hf_sharded" if sharded else "hf_no_gguf"
    want = [f for f in files if (file and f["path"] == file) or (tag and tag.upper() in (f["quant"], f["path"].rsplit("/", 1)[-1].upper()))]
    if (tag or file) and files and not want:
        item["problem"] = item["problem"] or ("hf_sharded" if _SHARD.search(file) else "hf_variant")
    if not files:
        return item
    f = pick(want or _main_files(files), eyes, pc)
    gb = (f["size"] + eyes) / GB
    item["moe"] = bool(_MOE.search(f"{repo} {item['arch']}"))
    item.update(pc.rate(gb, item["moe"]), size=round(gb, 2), file=f["path"], quant=f["quant"], need=round(catalog._need(gb), 1),
                name=f"hf.co/{mid}:{f['quant'] or f['path'].rsplit('/', 1)[-1]}")
    # Архитектура у сайта бывает от служебного файла — сомнительную перечитываем из самой модели.
    if not item["problem"] and item["arch"] not in ARCHS:
        try:
            item["arch"] = _cached(("arch", mid, f["path"]), lambda: read_arch(mid, f["path"]))
        except HFError:
            return item   # не прочиталось — перед установкой check() спросит ещё раз
    if not item["problem"]:
        item["problem"] = _arch_problem(item["arch"])
    return item


def read_arch(mid, path):
    """general.architecture из заголовка GGUF: качаем только первые килобайты файла."""
    url = f"{SITE}/{mid}/resolve/main/{urllib.parse.quote(path)}"
    try:
        with _open(url, {"Range": "bytes=0-65535"}) as r:
            b = r.read(65536)
    except HFError:
        raise
    except Exception as e:  # noqa: BLE001
        raise HFError(f"net_lost:{e}") from e
    if b[:4] != b"GGUF":
        return ""
    key = b"general.architecture"
    i = b.find(struct.pack("<Q", len(key)) + key + struct.pack("<I", 8))   # ключ, затем тип 8 — строка
    if i < 0:
        return ""
    i += 8 + len(key) + 4
    n = struct.unpack_from("<Q", b, i)[0]
    return b[i + 8:i + 8 + n].decode("utf-8", "replace") if n < 64 else ""


# ---------- поиск ----------
def _guess_gb(repo):
    """Размер в Q4 по названию («…-9B-…»), чтобы не запрашивать подробности того, что заведомо не влезет."""
    m = re.findall(r"(?<![A-Za-z\d.])E?(\d+(?:\.\d+)?)B(?![A-Za-z])", repo, re.I)
    return float(m[0]) * 0.6 if m else 0


def _choose(rows, pc, popular):
    """Какие модели разобрать подробно: сначала похожие на подходящие, затем немного остальных."""
    seen, good, heavy = set(), [], []
    for m in rows:
        repo = m["id"].partition("/")[2]
        if popular:
            base = (m.get("cardData") or {}).get("base_model")
            base = (base[0] if isinstance(base, list) and base else base) or repo
            if ADULT.search(m["id"]) or m.get("gated") or NOT_CHAT_TASK.search(m.get("pipeline_tag") or "") or base in seen:
                continue
            seen.add(base)
        gb = _guess_gb(repo)
        mode = pc.rate(gb, bool(_MOE.search(repo)))
        (good if not gb or mode["verdict"] == "fast" or (mode["verdict"] == "slow" and gb <= catalog.CPU_DENSE_LIMIT) else heavy).append(m)
    spare = max(PAGE // 4, PAGE - len(good))
    return good[:PAGE - min(spare, len(heavy))] + heavy[:spare]


ORDER = {"fast": 0, "slow": 1, "no": 2}


def _describe_all(rows, pc, popular=False):
    def one(m):
        try:
            return describe(_details(m["id"]), pc)
        except HFError as e:
            return e
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(one, rows))
    items = [x for x in got if isinstance(x, dict) and not (popular and (x["problem"] or not x["chat"]))]
    if not items and any(isinstance(x, HFError) for x in got):
        raise next(x for x in got if isinstance(x, HFError))
    items.sort(key=lambda x: 3 if x["problem"] else ORDER[x["verdict"]])   # внутри — как у сайта, по скачиваниям
    return items


def search(text, pc):
    """kind: popular | search | link | variants (у модели по ссылке нет GGUF — показываем готовые сборки других авторов)."""
    text = (text or "").strip()[:300]
    if engine.DEMO:
        return _demo_search(text, pc)
    try:
        ref = parse(text)
        if ref:
            try:
                item = describe(_details(ref["id"]), pc, ref["tag"], ref["file"])
            except HFError as e:
                if not str(e).startswith("hf_not_found") or "huggingface" in text or "hf.co" in text:
                    raise
                item = None   # «a/b» без адреса сайта могло быть просто запросом
            if item and item["problem"] not in ("hf_no_gguf", "hf_gated", "hf_sharded", "hf_variant"):
                return {"kind": "link", "items": [item]}
            if item:
                # Ставить нечего — сразу ищем сборки этой же модели у других авторов.
                base = ((_details(ref["id"]).get("cardData") or {}).get("base_model") if item["problem"] != "hf_no_gguf" else None) or ref["id"]
                base = base[0] if isinstance(base, list) else base
                rows = [m for m in _list(40, filter=f"base_model:quantized:{base}") if m["id"] != item["id"]]
                return {"kind": "variants" if rows else "link", "items": [item] + _describe_all(_choose(rows, pc, False), pc)}
        rows = _list(60, search=text) if text else _list(100)
        return {"kind": "search" if text else "popular", "items": _describe_all(_choose(rows, pc, not text), pc, not text)}
    except HFError as e:
        return {"kind": "error", "items": [], "error": str(e)}


def manifest(mid, tag):
    raw = _get(f"{SITE}/v2/{mid}/manifests/{urllib.parse.quote(tag)}", {"Accept": engine.MANIFEST})
    return json.loads(raw)


def check(mid, file, pc):
    """Последняя проверка перед установкой — у самого источника: что именно скачает Ollama, точный размер и архитектура."""
    if engine.DEMO:
        item = next((x for x in _demo_items(pc) if x["id"] == mid), None)
        return dict(item, error=item["problem"]) if item else {"error": "hf_not_found"}
    try:
        item = describe(_details(mid), pc, file=file)
        if item["problem"]:
            return dict(item, error=item["problem"])
        size = next(s["size"] for s in _details(mid)["siblings"] if s["rfilename"] == item["file"])
        last = None
        # Квант в имени бывает у нескольких файлов сразу — тогда называем файл целиком.
        for tag in dict.fromkeys(filter(None, (item["quant"], item["file"].rsplit("/", 1)[-1]))):
            try:
                layers = manifest(mid, tag)["layers"]
            except HFError as e:
                last = e
                continue
            kinds = {x["mediaType"].rsplit(".", 1)[-1]: x["size"] for x in layers}
            name = f"hf.co/{mid}:{tag}"
            if kinds.get("model") != size or not NAME.fullmatch(name):
                continue
            gb = sum(x["size"] for x in layers) / GB
            if "projector" not in kinds:
                item["caps"] = [c for c in item["caps"] if c != "vision"]
            item.update(pc.rate(gb, item["moe"]), name=name, size=round(gb, 2), need=round(catalog._need(gb), 1))
            arch = _cached(("arch", mid, item["file"]), lambda: read_arch(mid, item["file"]))
            return dict(item, arch=arch, error=_arch_problem(arch))
        return dict(item, error=str(last) if last else "hf_variant")
    except HFError as e:
        return {"error": str(e)}


# ---------- демо ----------
_DEMO = [   # id, скачивания, лицензия, ГиБ, квант, возможности, MoE, проблема
    ("unsloth/Qwen3.5-9B-GGUF", 4873639, "apache-2.0", 5.3, "UD-Q4_K_XL", ["text", "code", "think", "vision", "tools"], False, ""),
    ("unsloth/Qwen3.5-4B-GGUF", 3065845, "apache-2.0", 4.2, "Q8_0", ["text", "code", "think", "vision", "tools"], False, ""),
    ("bartowski/Llama-3.2-1B-Instruct-GGUF", 163172, "llama3.2", 1.23, "Q8_0", ["text", "code", "tools"], False, ""),
    ("unsloth/gemma-4-12b-it-GGUF", 2571384, "apache-2.0", 6.8, "Q4_K_M", ["text", "code", "think", "vision", "tools"], False, ""),
    ("bartowski/Mistral-Small-3.2-24B-GGUF", 410223, "apache-2.0", 13.3, "Q4_K_M", ["text", "code", "tools"], False, ""),
    ("unsloth/Llama-3.3-70B-Instruct-GGUF", 98211, "llama3.3", 39.6, "Q4_K_M", ["text", "code", "tools"], False, ""),
    ("google/gemma-3-4b-it-qat-q4_0-gguf", 51230, "gemma", 3.0, "Q4_0", ["text", "code", "vision"], False, "hf_gated"),
    ("unsloth/DeepSeek-R1-GGUF", 77120, "mit", 0, "", ["text", "code", "think"], True, "hf_sharded"),
    ("example/New-Architecture-7B-GGUF", 1200, "", 4.4, "Q4_K_M", ["text", "code"], False, "hf_arch"),
]


def _demo_items(pc):
    out = []
    for mid, dl, lic, gb, q, caps, moe, problem in _DEMO:
        author, _, repo = mid.partition("/")
        out.append({"id": mid, "author": author, "title": re.sub("-gguf$", "", repo, flags=re.I), "downloads": dl, "license": lic,
                    "arch": "", "caps": caps, "problem": problem, "size": gb, "quant": q, "file": "", "name": f"hf.co/{mid}:{q}" if q else "",
                    "moe": moe, "need": round(catalog._need(gb), 1), **pc.rate(gb, moe)})
    return sorted(out, key=lambda x: 3 if x["problem"] else ORDER[x["verdict"]])


def demo_model(name):
    return next((m for m in _DEMO if name == f"hf.co/{m[0]}:{m[4]}"), None)


def _demo_search(text, pc):
    time.sleep(0.6)
    if text.lower() == "offline":   # показать, как выглядит отсутствие сети
        return {"kind": "error", "items": [], "error": "net_dns:getaddrinfo failed"}
    ref, items = parse(text), _demo_items(pc)
    if ref:
        items = [x for x in items if x["id"].lower() == ref["id"].lower()]
        return {"kind": "link", "items": items} if items else {"kind": "error", "items": [], "error": "hf_not_found"}
    if text:
        return {"kind": "search", "items": [x for x in items if all(w in x["id"].lower() for w in text.lower().split())]}
    return {"kind": "popular", "items": [x for x in items if not x["problem"]]}
