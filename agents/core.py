"""Utilidades compartidas: configuración, DeepSeek API, búsqueda web, Telegram y estado. Solo librería estándar."""
import html as _html, json, os, re, time, uuid, urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/agentes.json").read_text(encoding="utf-8"))
SITE = json.loads((ROOT / "config/site.json").read_text(encoding="utf-8"))
VOZ = (ROOT / "config/voz-brando.md").read_text(encoding="utf-8")
DATA = ROOT / "data"; DATA.mkdir(exist_ok=True)
STATE_FILE = DATA / "state.json"

def env(k, required=True):
    v = os.environ.get(k, "").strip()
    if required and not v: raise SystemExit(f"Falta la variable de entorno {k}. Revisa el README, paso 'Secretos'.")
    return v

def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)

def http(url, data=None, headers=None, timeout=120):
    req = urllib.request.Request(url, data=data, headers=headers or {"User-Agent": "Mozilla/5.0 (BrandoBot)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

# ------------------------------------------------------------------ Búsqueda web gratuita (para DeepSeek)
def _buscar_gnews(consulta, limite=5):
    q = urllib.parse.quote(consulta)
    url = f"https://news.google.com/rss/search?q={q}&hl=es-419&gl=CO&ceid=CO:es-419"
    try:
        root = ET.fromstring(http(url, timeout=20))
    except Exception as e:
        log("Google News falló:", consulta[:50], e)
        return []
    out = []
    for it in root.iter("item"):
        titulo = (it.findtext("title") or "").strip()
        enlace = (it.findtext("link") or "").strip()
        fecha = (it.findtext("pubDate") or "").strip()
        src = it.find("source")
        medio = (src.text or "").strip() if src is not None else ""
        if titulo and enlace:
            out.append({"url": enlace, "title": f"{titulo} - {medio}" if medio and medio not in titulo else titulo,
                        "fecha": fecha, "snippet": ""})
        if len(out) >= limite:
            break
    return out

def _buscar_ddg(consulta, limite=5):
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(consulta)
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"}
    try:
        body = http(url, headers=headers, timeout=20).decode("utf-8", errors="ignore")
    except Exception as e:
        log("DuckDuckGo falló:", consulta[:50], e)
        return []
    out = []
    bloques = re.findall(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', body, re.S)
    snippets = re.findall(r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>|<div[^>]+class="result__snippet"[^>]*>(.*?)</div>', body, re.S)
    for idx, (href, raw_t) in enumerate(bloques):
        if "uddg=" in href:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
            href = qs.get("uddg", [href])[0]
        elif href.startswith("//"):
            href = "https:" + href
        if not href.startswith("http"):
            continue
        titulo = re.sub(r"<[^>]+>", "", _html.unescape(raw_t)).strip()
        snip = ""
        if idx < len(snippets):
            raw_s = snippets[idx][0] or snippets[idx][1]
            snip = re.sub(r"<[^>]+>", "", _html.unescape(raw_s)).strip()
        if titulo:
            out.append({"url": href, "title": titulo, "fecha": "", "snippet": snip[:260]})
        if len(out) >= limite:
            break
    return out

def _investigar_web(prompt, max_busquedas):
    """Genera consultas con DeepSeek y reúne fuentes reales de DuckDuckGo + Google News Colombia."""
    n_q = max(1, min(int(max_busquedas), 4))
    q_prompt = (f"A partir de esta solicitud de investigación, genera {n_q} consultas cortas y precisas "
                f"para buscar en Google/medios de Colombia y Latinoamérica. Responde SOLO un array JSON de strings.\n\n"
                f"{prompt[:1500]}")
    consultas = []
    try:
        txt, _ = _llamar_deepseek(q_prompt, system="", model="rapido", max_tokens=400, temperature=0.2, retries=2)
        parsed = as_json(txt)
        if isinstance(parsed, list):
            consultas = [str(x).strip() for x in parsed if str(x).strip()][:n_q]
    except Exception as e:
        log("No pude generar consultas automáticas:", e)
    if not consultas:
        m = re.search(r"TEMA:\s*(.+)", prompt)
        consultas = [(m.group(1).strip() if m else prompt[:120])]

    fuentes, vistas = [], set()
    for q in consultas:
        COSTO["searches"] += 1
        for item in (_buscar_ddg(q, limite=4) + _buscar_gnews(q, limite=3)):
            if item["url"] not in vistas:
                vistas.add(item["url"])
                fuentes.append(item)
    return fuentes[:20]

# ------------------------------------------------------------------ LLMs híbridos (DeepSeek + OpenRouter / Claude)
COSTO = {"in": 0, "out": 0, "searches": 0}
DEEPSEEK_URL = CFG.get("api_url", "https://api.deepseek.com/chat/completions")
OPENROUTER_URL = CFG.get("openrouter_url", "https://openrouter.ai/api/v1/chat/completions")
ANTHROPIC_URL = CFG.get("anthropic_url", "https://api.anthropic.com/v1/messages")

def _resolver_modelo(model):
    return str(CFG.get("modelos", {}).get(model, model))

def _llamar_openrouter(prompt, system="", model="escritor", max_tokens=2000, temperature=None, retries=3):
    """Llama a OpenRouter (acceso a Claude Sonnet, Gemini, GPT, etc. con una sola API key)."""
    modelo = _resolver_modelo(model)
    sin_temp = "reasoner" in modelo or "claude-sonnet-5" in modelo or "claude-opus-5" in modelo or "claude-haiku-5" in modelo
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})
    body = {"model": modelo, "messages": msgs, "max_tokens": min(max(int(max_tokens) * 2, 4000), 16384)}
    if not sin_temp:
        body["temperature"] = CFG.get("temperatura_defecto", 0.4) if temperature is None else temperature
    headers = {
        "Authorization": f"Bearer {env('OPENROUTER_API_KEY')}",
        "Content-Type": "application/json",
        "HTTP-Referer": SITE.get("url", "https://brandocantillo.com"),
        "X-Title": "Redaccion Brando Cantillo",
    }
    res = {}
    for i in range(retries):
        try:
            res = json.loads(http(OPENROUTER_URL, json.dumps(body).encode("utf-8"), headers, timeout=400))
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="ignore")[:500]
            if e.code in (429, 500, 502, 503, 529) and i < retries - 1:
                log(f"OpenRouter {e.code}, reintento…"); time.sleep(10 * (i + 1)); continue
            raise RuntimeError(f"OpenRouter API {e.code}: {msg}")
        except (urllib.error.URLError, TimeoutError) as e:
            if i < retries - 1:
                log(f"OpenRouter red ({e}), reintento…"); time.sleep(8 * (i + 1)); continue
            raise RuntimeError(f"OpenRouter red: {e}")
        if "error" in res and not res.get("choices"):
            raise RuntimeError(f"OpenRouter error: {str(res['error'])[:400]}")
        u = res.get("usage", {})
        COSTO["in"] += u.get("prompt_tokens", 0); COSTO["out"] += u.get("completion_tokens", 0)
        choice = (res.get("choices") or [{}])[0]
        out = (choice.get("message", {}).get("content") or "").strip()
        finish = choice.get("finish_reason")
        if out and finish != "length":
            return out, []
        if out and i == retries - 1:
            return out, []
        log(f"OpenRouter respuesta vacía o cortada (modelo={modelo}, finish_reason={finish}), reintento {i + 1}/{retries}")
        body["max_tokens"] = min(body["max_tokens"] * 2, 16384)
        time.sleep(3)
    raise RuntimeError(f"OpenRouter no devolvió texto tras {retries} intentos.")

def _llamar_anthropic(prompt, system="", model="escritor", max_tokens=2000, retries=3):
    """Llama a la API de Anthropic (Claude). Usa prompt caching en `system` para ahorrar tokens."""
    modelo = _resolver_modelo(model)
    body = {
        "model": modelo,
        "max_tokens": min(max(int(max_tokens) * 4, 12000), 32000),
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        body["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    headers = {
        "x-api-key": env("ANTHROPIC_API_KEY"),
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    res = {}
    for i in range(retries):
        try:
            res = json.loads(http(ANTHROPIC_URL, json.dumps(body).encode("utf-8"), headers, timeout=600))
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="ignore")[:500]
            if e.code in (429, 500, 502, 503, 529) and i < retries - 1:
                log(f"Claude {e.code}, reintento…"); time.sleep(10 * (i + 1)); continue
            raise RuntimeError(f"Claude API {e.code}: {msg}")
        except (urllib.error.URLError, TimeoutError) as e:
            if i < retries - 1:
                log(f"Claude red ({e}), reintento…"); time.sleep(8 * (i + 1)); continue
            raise RuntimeError(f"Claude red: {e}")
        u = res.get("usage", {})
        COSTO["in"] += u.get("input_tokens", 0); COSTO["out"] += u.get("output_tokens", 0)
        out = "".join(b["text"] for b in res.get("content", []) if b.get("type") == "text").strip()
        stop = res.get("stop_reason")
        if out and stop != "max_tokens":
            return out, []
        if out and i == retries - 1:
            return out, []
        log(f"Claude respuesta vacía o cortada (modelo={modelo}, stop_reason={stop}), reintento {i + 1}/{retries}")
        body["max_tokens"] = min(body["max_tokens"] * 2, 32000)
        time.sleep(3)
    raise RuntimeError(f"Claude no devolvió texto tras {retries} intentos (stop_reason={res.get('stop_reason')}).")

def _llamar_deepseek(prompt, system="", model="rapido", max_tokens=2000, temperature=None, retries=3):
    modelo = _resolver_modelo(model)
    if modelo.startswith("claude") or "/" in modelo:
        modelo = "deepseek-chat"
    es_reasoner = "reasoner" in modelo
    limite = 16000 if es_reasoner else 8192
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})
    body = {"model": modelo, "messages": msgs, "max_tokens": min(max(int(max_tokens), 1200), limite)}
    if not es_reasoner:
        body["temperature"] = CFG.get("temperatura_defecto", 0.4) if temperature is None else temperature
    headers = {"Authorization": f"Bearer {env('DEEPSEEK_API_KEY')}", "Content-Type": "application/json"}
    res = {}
    for i in range(retries):
        try:
            res = json.loads(http(DEEPSEEK_URL, json.dumps(body).encode("utf-8"), headers, timeout=300))
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="ignore")[:500]
            if e.code in (429, 500, 502, 503, 529) and i < retries - 1:
                log(f"DeepSeek {e.code}, reintento…"); time.sleep(10 * (i + 1)); continue
            raise RuntimeError(f"DeepSeek API {e.code}: {msg}")
        except (urllib.error.URLError, TimeoutError) as e:
            if i < retries - 1:
                log(f"DeepSeek red ({e}), reintento…"); time.sleep(8 * (i + 1)); continue
            raise RuntimeError(f"DeepSeek red: {e}")
        u = res.get("usage", {})
        COSTO["in"] += u.get("prompt_tokens", 0); COSTO["out"] += u.get("completion_tokens", 0)
        choice = (res.get("choices") or [{}])[0]
        out = (choice.get("message", {}).get("content") or "").strip()
        finish = choice.get("finish_reason")
        if out and finish != "length":
            return out, []
        if out and i == retries - 1:
            return out, []
        log(f"Respuesta vacía o cortada (modelo={modelo}, finish_reason={finish}), reintento {i + 1}/{retries}")
        body["max_tokens"] = min(body["max_tokens"] * 2, limite)
        time.sleep(3)
    raise RuntimeError(f"DeepSeek no devolvió texto tras {retries} intentos.")

def claude(prompt, system="", model="rapido", max_tokens=2000, web_search=0, temperature=None, retries=3):
    """Enruta según el modelo configurado: `claude-*` → Anthropic API (con respaldo a DeepSeek si falta clave), otros → DeepSeek API."""
    fuentes = []
    if web_search:
        fuentes = _investigar_web(prompt, web_search)
        if fuentes:
            listado = "\n".join(
                f"- {f['title']} | {f['url']}" + (f" ({f['fecha']})" if f.get("fecha") else "")
                + (f"\n  Extracto: {f['snippet']}" if f.get("snippet") else "")
                for f in fuentes
            )
            prompt = (f"{prompt}\n\n"
                      f"RESULTADOS DE BÚSQUEDA WEB EN TIEMPO REAL (prioriza y cita SOLO URLs reales de esta lista "
                      f"o de las pistas del tema; nunca inventes URLs ni cifras que no aparezcan aquí):\n{listado}")
    modelo = _resolver_modelo(model)
    if "/" in modelo:
        if env("OPENROUTER_API_KEY", required=False):
            out, _ = _llamar_openrouter(prompt, system=system, model=modelo, max_tokens=max_tokens,
                                        temperature=temperature, retries=retries)
            return out, [{"url": f["url"], "title": f["title"]} for f in fuentes]
        log("Falta OPENROUTER_API_KEY; usando respaldo deepseek-chat.")
    elif modelo.startswith("claude"):
        if env("ANTHROPIC_API_KEY", required=False):
            out, _ = _llamar_anthropic(prompt, system=system, model=modelo, max_tokens=max_tokens, retries=retries)
            return out, [{"url": f["url"], "title": f["title"]} for f in fuentes]
        log("Falta ANTHROPIC_API_KEY; usando respaldo deepseek-chat.")
    out, _ = _llamar_deepseek(prompt, system=system, model=modelo, max_tokens=max_tokens,
                              temperature=temperature, retries=retries)
    return out, [{"url": f["url"], "title": f["title"]} for f in fuentes]

llm = claude

def as_json(text):
    """Extrae el primer objeto/lista JSON de una respuesta."""
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m and m.group(1).strip(): text = m.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0: raise ValueError("La respuesta no trae JSON:\n" + text[:400])
    return json.JSONDecoder().raw_decode(text[start:])[0]

# ------------------------------------------------------------------ Telegram
def tg(method, **params):
    url = f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/{method}"
    data = json.dumps(params).encode()
    res = json.loads(http(url, data, {"content-type": "application/json"}, timeout=70))
    if not res.get("ok"): raise RuntimeError(f"Telegram {method}: {res}")
    return res["result"]

def chat_id(): return env("TELEGRAM_CHAT_ID")

def esc(s): return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def send(text, buttons=None):
    """buttons: lista de filas, cada fila lista de (texto, callback_data)."""
    chunks = [text[i:i + 3900] for i in range(0, len(text), 3900)] or [""]
    out = None
    for n, c in enumerate(chunks):
        p = {"chat_id": chat_id(), "text": c, "parse_mode": "HTML", "disable_web_page_preview": True}
        if buttons and n == len(chunks) - 1:
            p["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]}
        out = tg("sendMessage", **p)
    return out

def send_document(path, caption=""):
    boundary = uuid.uuid4().hex
    path = Path(path)
    parts = []
    for k, v in (("chat_id", chat_id()), ("caption", caption[:1000])):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{path.name}"\r\nContent-Type: text/markdown\r\n\r\n'.encode()
                 + path.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    url = f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/sendDocument"
    return json.loads(http(url, b"".join(parts), {"content-type": f"multipart/form-data; boundary={boundary}"}))

def send_video_bot(text, buttons=None):
    """Envía por el bot de VIDEOS (TELEGRAM_VIDEO_BOT_TOKEN). Este programa solo le escribe, nunca lee sus
    mensajes: esos los atiende el editor de video en el Mac. Si no hay token, usa el bot de columnas."""
    token = env("TELEGRAM_VIDEO_BOT_TOKEN", required=False)
    if not token:
        return send(text)  # sin botones: el bot de columnas no sabría qué hacer con ellos
    p = {"chat_id": chat_id(), "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True}
    if buttons:
        p["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]}
    res = json.loads(http(f"https://api.telegram.org/bot{token}/sendMessage", json.dumps(p).encode(),
                          {"content-type": "application/json"}, timeout=70))
    if not res.get("ok"): raise RuntimeError(f"Telegram (bot de videos): {res}")
    return res["result"]

# ------------------------------------------------------------------ Estado
def load_state():
    if STATE_FILE.exists(): return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"offset": 0, "proposal": None, "pending": None, "history": []}

def save_state(s):
    STATE_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")

# ------------------------------------------------------------------ Upload-Post (texto X / LinkedIn)
def publicar_texto(x=None, linkedin=None):
    """Publica texto en X y LinkedIn por Upload-Post (las cuentas ya conectadas allá).
    Devuelve {"x": "ok"|error, "linkedin": ...}. Sin UPLOAD_POST_API_KEY no hace nada."""
    key = env("UPLOAD_POST_API_KEY", required=False)
    if not key:
        return None
    user = env("UPLOAD_POST_USER", required=False) or "default"
    out = {}
    for red, texto in (("x", x), ("linkedin", linkedin)):
        if not texto:
            continue
        campos = [("user", user), ("platform[]", red), ("title", texto)]
        if red == "linkedin":
            campos.append(("linkedin_description", texto))
        # Upload-Post exige formulario multipart (con JSON responde "Username required in form data")
        limite = "----brando" + uuid.uuid4().hex
        partes = []
        for k, v in campos:
            partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n')
        datos = ("".join(partes) + f"--{limite}--\r\n").encode("utf-8")
        try:
            res = json.loads(http("https://api.upload-post.com/api/upload_text", datos,
                                  {"Authorization": f"Apikey {key}", "Content-Type": f"multipart/form-data; boundary={limite}"},
                                  timeout=120))
            r = (res.get("results") or {}).get(red) or {}
            out[red] = "ok" if res.get("success") and r.get("success", True) else str(r.get("error") or res)[:200]
        except urllib.error.HTTPError as e:
            out[red] = f"HTTP {e.code}: {e.read().decode(errors='ignore')[:200]}"
        except Exception as e:
            out[red] = str(e)[:200]
    return out
