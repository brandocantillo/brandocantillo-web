"""El equipo editorial. Cada función es un agente con un solo trabajo.

  Curador (Haiku)        → propone temas a partir del Radar
  Investigador (Sonnet)  → busca en la web y arma un dossier con fuentes
  Estratega SEO (Haiku)  → palabra clave, intención, estructura, metadatos, FAQ, enlaces internos
  Columnista (Sonnet)    → escribe la columna con la voz de Brando
  Editor (Haiku)         → revisa muletillas de IA, ritmo, ortografía, datos sin fuente y longitud
  Columnista (Sonnet)    → corrige solo si el editor encontró problemas
  Corrector              → pulido final obligatorio de ortografía, tildes, puntuación y fluidez en español
  Distribuidor (Haiku)   → hilo para X, post de LinkedIn y texto para WhatsApp
  Relacionista (Haiku)   → pitches a periodistas, columna invitada y artículo LinkedIn para ganar enlaces de medios grandes
  Guionista (Sonnet)     → guion de 60-90 s para grabar el video de la columna (llega al bot de videos)
  Cazador de virales (Sonnet + web) → cada mañana, 5 temas de actualidad para VIDEO que pueden explotar
"""
import json, re
from datetime import datetime
from zoneinfo import ZoneInfo
from .core import CFG, SITE, VOZ, ROOT, claude, as_json, log

HOY = lambda: datetime.now(ZoneInfo(CFG["zona_horaria"]))
FECHA = lambda: HOY().strftime("%d/%m/%Y")

def _temp(clave, defecto):
    return CFG.get("temperaturas", {}).get(clave, defecto)

_CLAVES_POLITICA = ("polític", "politic", "campaña", "candidat", "elecci", "voto", "votant", "electoral",
                    "alcald", "gobern", "senad", "concej", "congreso", "presiden", "partido", "gobierno", "ministr")

def _es_tema_politico(tema):
    """True solo si la columna realmente trata de política/campañas (evita meter votos en temas tech, marketing o contenido)."""
    if not tema:
        return False
    cat = tema.get("categoria", "")
    texto = f"{tema.get('titulo', '')} {tema.get('angulo', '')} {tema.get('keyword', '')}".lower()
    if any(k in texto for k in _CLAVES_POLITICA):
        return True
    return cat in ("marketing-politico", "comunicacion-politica") and not any(
        k in texto for k in ("whatsapp", "wpp", "estafa", "robo", "hack", "phishing", "ciberseguridad",
                             "inteligencia artificial", "chatgpt", "emprend", "pyme", "derechos de autor",
                             "redes sociales", "algoritmo", "contenido", "posicionamiento", "branding",
                             "marketing", "ventas", "pauta", "seo", "negocio", "empresa", "tiktok", "instagram")
    )

def _historial():
    p = ROOT / "public/posts.json"
    if not p.exists():
        posts = []
        for f in sorted((ROOT / "content/posts").glob("*.md")):
            m = re.search(r'"title":\s*"(.*?)"', f.read_text(encoding="utf-8"))
            s = re.search(r'"slug":\s*"(.*?)"', f.read_text(encoding="utf-8"))
            if m and s: posts.append({"title": m.group(1), "url": f"/columnas/{s.group(1)}/"})
        return posts
    return json.loads(p.read_text(encoding="utf-8"))

# ------------------------------------------------------------------ 2. Curador
def _mezcla():
    """Cuántas columnas faltan esta semana en cada clúster (para equilibrar el posicionamiento)."""
    from datetime import timedelta
    hace7 = (HOY() - timedelta(days=7)).date().isoformat()
    recientes = [p for p in _historial_completo() if p.get("date", "")[:10] >= hace7]
    meta = {k: v for k, v in CFG.get("mezcla_semanal", {}).items() if not k.startswith("_")}
    return {k: max(0, v - sum(1 for p in recientes if p.get("category") == k)) for k, v in meta.items()}

def _historial_completo():
    out = []
    for f in sorted((ROOT / "content/posts").glob("*.md")):
        m = re.match(r"^---json\s*\n(.*?)\n---", f.read_text(encoding="utf-8"), re.S)
        if m:
            try: out.append(json.loads(m.group(1)))
            except Exception: pass
    return out

def curador(noticias, n_pol=None, n_ia=None, pista="", solo=None):
    total = (CFG["temas_politica_por_dia"] if n_pol is None else n_pol) + (CFG["temas_ia_por_dia"] if n_ia is None else n_ia)
    ya = [p["title"] for p in _historial()][:60]
    compact = {g: [f'- {x["titulo"]} ({x["url"]})' for x in v[:30]] for g, v in noticias.items()}
    bloques = "\n".join(f"{g.upper()}:\n" + "\n".join(v) for g, v in compact.items())
    cats = {k: v["name"] for k, v in SITE["categories"].items()}
    faltan = _mezcla()
    kw = CFG.get("keywords_objetivo", [])
    fase = len(_historial_completo()) < CFG.get("fase_inicial", {}).get("columnas", 0)
    regla_kw = (f"- FASE INICIAL: al menos 2 de los temas deben atacar directamente estas búsquedas objetivo o sus variantes long tail: {kw}." if fase
                else f"- Cuando encaje, conecta los temas con las búsquedas objetivo: {kw}.")
    prompt = f"""Hoy es {FECHA()}. Eres el editor jefe y estratega SEO del blog de Brando Cantillo ({SITE['url']}).
Objetivo del blog: posicionar a Brando en Google como referente nacional en MARKETING POLÍTICO y COMUNICACIÓN POLÍTICA en Colombia, además de marca personal y IA para emprendedores.

NOTICIAS Y TENDENCIAS DE HOY:
{bloques}

CLÚSTERES (categoria → nombre): {json.dumps(cats, ensure_ascii=False)}
COLUMNAS QUE FALTAN ESTA SEMANA POR CLÚSTER (prioriza los que más faltan): {json.dumps(faltan)}
COLUMNAS YA PUBLICADAS (no repetir ángulo): {json.dumps(ya, ensure_ascii=False)}
{('SOLO PROPÓN TEMAS DE: ' + solo) if solo else ''}
{('INDICACIÓN DE BRANDO: ' + pista) if pista else ''}

Propón {total} temas. Reglas:
- Mezcla dos tipos: (a) NEWSJACKING: un hecho de hoy en un gobierno, campaña, marca o creador (de Colombia o del mundo) leído en clave de estrategia, para captar búsquedas de actualidad y Google Discover; (b) EVERGREEN: guías que la gente busca todo el año ("cómo hacer una campaña al concejo", "estrategia de redes para candidatos", "cómo crear una marca personal", etc.).
- Cada tema apunta a una palabra clave con búsquedas reales en Colombia y a una intención clara.
- Política: analiza estrategias de comunicación sin tomar partido.
- ENFOQUE: {CFG.get("enfoque_editorial", "")}
- Ortografía impecable en español: usa artículos correctos, todas las tildes y signos de apertura (¿ ¡) en títulos y ángulos.
{regla_kw}
Responde SOLO JSON:
{{"temas":[{{"categoria":"una de {list(cats)}","tipo_seo":"newsjacking|evergreen","titulo":"titular atractivo, máx 90 caracteres","angulo":"la tesis en una frase","por_que_hoy":"qué noticia o búsqueda lo dispara","keyword":"palabra clave principal","fuentes":["url1","url2"]}}]}}"""
    txt, _ = claude(prompt, model="rapido", max_tokens=3000, temperature=_temp("seo", 0.3))
    temas = as_json(txt)["temas"]
    for t in temas:
        if t.get("categoria") not in SITE["categories"]: t["categoria"] = "comunicacion-politica"
    return temas

# ------------------------------------------------------------------ 3. Investigador
def investigador(tema):
    es_pol = _es_tema_politico(tema)
    punto_2 = ("Qué hicieron en términos de comunicación: mensaje, canal, vocero, timing, formato. Citas textuales cortas si existen, con fuente."
               if es_pol else "Cómo funciona el fenómeno o problema paso a paso en la práctica (mecanismo técnico, modus operandi, causas o soluciones concretas), con fuente.")
    punto_3 = ("Contexto colombiano relevante y verificado (normas, calendario electoral, casos locales similares) con fuente."
               if es_pol else "Contexto colombiano relevante y verificado (casos locales, cifras en Colombia, leyes/normas digitales o entidades que aplican — NO metas política ni elecciones), con fuente.")
    punto_4 = ("Casos comparables (otros países, otras campañas, otros creadores) y datos de estudios o encuestas, con fuente"
               if es_pol else "Pasos concretos de acción, prevención o herramientas prácticas con costos/alternativas reales, con fuente")
    prompt = f"""Hoy es {FECHA()}. Investiga para una columna de Brando Cantillo.
TEMA: {tema['titulo']}
TESIS: {tema.get('angulo','')}
CLÚSTER: {SITE['categories'][tema['categoria']]['name']} · TIPO SEO: {tema.get('tipo_seo','')}
PISTAS: {', '.join(tema.get('fuentes', []))}

Busca en la web y entrega un DOSSIER en español. Prioriza medios grandes y reconocidos, porque la columna los va a citar y enlazar (El Tiempo, Semana, El Espectador, La Silla Vacía, El Heraldo, El Pilón, Caracol, RCN, Infobae, BBC Mundo, El País, CNN en Español, Reuters, AP, Bloomberg, The New York Times, Forbes, Harvard Business Review, Think with Google, Meta, informes académicos o encuestas oficiales).
Incluye al menos {CFG['citas_externas_minimas'] + 2} datos citables, cada uno con: medio, fecha, dato y URL exacta.
1. Hechos verificados del caso (qué pasó, quién, cuándo, cifras), cada uno con su fuente (medio + URL).
2. {punto_2}
3. {punto_3}
4. {punto_4}.
5. Datos que NO pudiste verificar (para que el columnista no los use).
Sé preciso. Prioriza fuentes primarias y medios reconocidos. No escribas la columna."""
    dossier, fuentes = claude(prompt, model="rapido", max_tokens=4000, web_search=CFG["busquedas_max_por_columna"], temperature=_temp("editor", 0.2))
    log(f"Investigador: dossier {len(dossier)} caracteres, {len(fuentes)} fuentes")
    return dossier, fuentes

# ------------------------------------------------------------------ 4. Estratega SEO
def estratega_seo(tema, dossier):
    internos = [f'{p["title"]} → {p["url"]}' for p in _historial()[:40]]
    es_pol = _es_tema_politico(tema)
    obj_seo = ("OBJETIVO: posicionar a Brando Cantillo como referente en marketing y comunicación política en Colombia.\n"
               f"BÚSQUEDAS OBJETIVO DEL SITIO: {CFG.get('keywords_objetivo', [])}. Si el tema se relaciona, usa una como keyword principal o secundaria, e incluye un enlace interno a \"/\" con una de ellas como ancla (ej. \"estratega político en Colombia\")."
               if es_pol else
               "OBJETIVO: posicionar a Brando Cantillo como experto de referencia en redes sociales, marketing digital, emprendimiento, creación de contenido, estrategias de posicionamiento, nuevas tecnologías, IA y derecho digital en Colombia. "
               "IMPORTANTE: este tema NO es político; NO fuerces keywords ni anclas sobre política, campañas o votos (si enlazas a '/' o '/marketing/', usa un ancla coherente con el tema, como 'estratega digital', 'estrategias de posicionamiento' o 'marketing y contenido digital').")
    prompt = f"""Eres estratega SEO para el blog de Brando Cantillo ({SITE['url']}), en español de Colombia.
TEMA: {tema['titulo']} | KEYWORD SUGERIDA: {tema.get('keyword','')} | CLÚSTER: {SITE['categories'][tema['categoria']]['name']} | TIPO: {tema.get('tipo_seo','')}
PÁGINAS PILAR DE ESTE CLÚSTER (enlázalas): {json.dumps(CFG.get('paginas_pilar', {}).get(tema['categoria'], []))}
{obj_seo}
DOSSIER (resumen):
{dossier[:5000]}
COLUMNAS EXISTENTES PARA ENLAZAR: {json.dumps(internos, ensure_ascii=False)}

Diseña el plan SEO. Responde SOLO JSON:
{{"keyword":"principal (lo que la gente busca en Google Colombia)",
 "secundarias":["4-6 variaciones y long tail"],
 "intencion":"informativa|comercial|navegacional",
 "titulo":"H1 humano y atractivo, máx 95 caracteres, con la keyword natural",
 "seo_title":"título para Google, máx 60 caracteres, keyword al inicio",
 "description":"meta description 140-155 caracteres, con la keyword y un motivo para hacer clic",
 "dek":"subtítulo de 1-2 frases con la voz de Brando",
 "slug":"slug-corto-con-keyword",
 "h2":["{formato(tema)['h2']} subtítulos H2 que respondan a lo que se busca; al menos 1 en forma de pregunta real"],
 "faq":[{{"q":"pregunta real de búsqueda","a":"respuesta de 2-3 frases"}}],
 "enlaces_internos":[{{"texto":"ancla descriptiva con palabra clave","url":"/columnas/... o página pilar"}}],
 "frase_citable":"una frase de Brando, de máx 25 palabras, que un periodista pueda citar textualmente",
 "entidades":["personas, instituciones, lugares y conceptos que deben aparecer para que Google entienda el tema"]}}
Máximo 4 preguntas FAQ (las que la gente busca en "Otras preguntas de los usuarios"). Entre {CFG['enlaces_internos_minimos']} y 5 enlaces internos, solo de la lista de columnas existentes o de las páginas pilar.
Títulos: el seo_title debe ganar el clic (número, año, "cómo", "guía" o contraste), sin clickbait ni repetir la misma palabra clave a la fuerza en el H1.
Ortografía obligatoria: revisa tildes, artículos, concordancia y signos de apertura (¿ ¡) en titulo, seo_title, description, dek, h2, faq y frase_citable."""
    txt, _ = claude(prompt, model="rapido", max_tokens=2000, temperature=_temp("seo", 0.3))
    return as_json(txt)

# ------------------------------------------------------------------ Extensión según el tipo de columna
def formato(tema):
    """Actualidad/opinión: corta y al grano. Guía permanente: práctica, sin relleno (decisión de Brando, 22 nov 2026)."""
    if tema.get("tipo_seo") == "evergreen":
        return {"min": 1050, "obj": 1200, "max": 1350, "h2": "4-5", "citas": CFG["citas_externas_minimas"],
                "enfoque": ("GUÍA PRÁCTICA: céntrate en LO QUE HAY QUE HACER. Pasos concretos, en orden, con analogías cotidianas y ejemplos colombianos claros. "
                            "Nada de introducciones largas, historia del tema ni párrafos que repitan la idea. Cada sección debe dejar una acción.")}
    return {"min": 600, "obj": 700, "max": 800, "h2": "2-3", "citas": 3,
            "enfoque": ("COLUMNA DE ACTUALIDAD/OPINIÓN: explica QUÉ ESTÁ PASANDO, CÓMO FUNCIONA (con analogías fáciles de entender) y QUÉ DEBE HACER EL LECTOR. "
                        "Arranca con el hecho, desmenuza el problema como un experto que habla claro y cierra con una salida práctica. "
                        "Corta y directa: nada de contexto que no sea imprescindible.")}

# ------------------------------------------------------------------ 5. Columnista
SISTEMA_COLUMNISTA = f"""Eres Brando Cantillo escribiendo tu columna diaria. Escribes en español de Colombia, en primera persona.
Esta es tu guía de voz; síguela al pie de la letra:

{VOZ}

Reglas de oro:
- Aprópiate del tema como un verdadero experto de primera línea (sea redes sociales, marketing, emprendimiento, creación de contenido, estrategias de posicionamiento, nuevas tecnologías, IA, ciberseguridad, derecho digital o comunicación política) y hazlo fácil de entender: usa SIEMPRE al menos 2 analogías cotidianas o ejemplos concretos de la vida diaria para traducir lo técnico, legal o estratégico al lenguaje claro.
- Afirma directo, con seguridad de experto: PROHIBIDO escribir "Mi lectura es…", "Mi lectura:", "Mi apuesta es…", "En mi opinión", "Desde mi punto de vista", "A mi modo de ver" o "Lo que yo veo aquí es…". Di la idea de frente.
- Fidelidad 100 % al tema: si el tema NO es de política (por ejemplo redes sociales, marketing comercial, emprendimiento, creación de contenido, posicionamiento de marca, robo de WhatsApp, estafas digitales, IA, nuevas tecnologías o derechos de autor), PROHIBIDO meter votos, candidatos, elecciones ni campañas políticas. Habla solo del tema como experto en esa disciplina.
- Solo usas hechos, cifras y citas que estén en el dossier, y enlazas la fuente en el texto con formato markdown [texto](url) la primera vez que usas un dato.
- Las experiencias personales solo salen de la NOTA DE BRANDO. Si no hay nota, no inventas anécdotas: hablas desde el análisis.
- Escribes como una persona, no como un informe: ritmo variable, criterio claro, ejemplos colombianos concretos.
- Español de Colombia impecable: cero errores ortográficos, todas las tildes correctas, signos de apertura ¿ y ¡ obligatorios, trato consistente de tú (sin mezclar tú/usted), concordancia exacta y frases naturales que suenen bien leídas en voz alta. Sin calcos del inglés ni palabras inventadas.
- Formato markdown: párrafos y subtítulos con '## '. Sin H1, sin título al inicio, sin emojis, sin tablas. Listas solo si de verdad son pasos."""

def columnista(tema, dossier, seo, nota=""):
    f = formato(tema)
    es_pol = _es_tema_politico(tema)
    regla_dominio = (
        "DOMINIO DEL TEMA: tema político/comunicación política. Aplica tu experiencia en campañas y estrategia digital sin sonar panfletario."
        if es_pol else
        "DOMINIO DEL TEMA (CRÍTICO): este tema NO es político. PROHIBIDO hablar de votos, elecciones, candidatos o campañas políticas. "
        "Aprópiate del tema 100 % como un experto de primera línea en esa disciplina (redes sociales, marketing digital/comercial, emprendimiento, creación de contenido, estrategias de posicionamiento, nuevas tecnologías, IA, ciberseguridad o derecho digital), explica con analogías cotidianas y deja pasos claros que cualquier lector pueda entender y aplicar."
    )
    prompt = f"""Escribe la columna completa.
TÍTULO (no lo repitas en el texto): {seo['titulo']}
CLÚSTER: {SITE['categories'][tema['categoria']]['name']}
TESIS: {tema.get('angulo','')}
{regla_dominio}
KEYWORD PRINCIPAL: {seo['keyword']} (úsala en el primer párrafo y 3-5 veces más de forma natural; usa también: {', '.join(seo.get('secundarias', []))})
SUBTÍTULOS H2 A USAR (puedes ajustar la redacción para que suenen a ti): {json.dumps(seo['h2'], ensure_ascii=False)}
ENTIDADES QUE DEBEN APARECER: {', '.join(seo.get('entidades', []))}
ENLACES INTERNOS (inclúyelos TODOS de forma natural, con el ancla indicada): {json.dumps(seo.get('enlaces_internos', []), ensure_ascii=False)}
FRASE CITABLE (inclúyela tal cual, en un párrafo propio o como cita destacada con '> '): {seo.get('frase_citable','')}
CITAS A MEDIOS: cita y enlaza al menos {f['citas']} medios o estudios distintos del dossier, con atribución natural: "como publicó [El Tiempo](url)", "según un análisis de [La Silla Vacía](url)". Nunca copies párrafos de esos medios: resume con tus palabras y aporta tu análisis de experto.
NOTA DE BRANDO (su opinión o experiencia, úsala como eje si existe): {nota or '— sin nota —'}

DOSSIER DE INVESTIGACIÓN:
{dossier}

ENFOQUE: {f["enfoque"]}
PEDAGOGÍA OBLIGATORIA: incluye al menos 2 analogías cotidianas claras o ejemplos concretos que hagan fácil de entender cómo funciona el tema. Cero "Mi lectura es…", "Mi apuesta es…" ni rodeos de opinador.
Extensión: entre {f["min"]} y {f["max"]} palabras (ideal {f["obj"]}). No rellenes para llegar: si sobra, recorta. Revisa tildes, ortografía, trato consistente de tú y signos ¿ ¡ antes de entregar. Entrega solo el cuerpo en markdown."""
    txt, _ = claude(prompt, system=SISTEMA_COLUMNISTA, model="escritor", max_tokens=5000, temperature=_temp("escritor", 0.55))
    return txt.strip()

# ------------------------------------------------------------------ 6. Editor
def editor(cuerpo, dossier, tema=None):
    f = formato(tema or {})
    es_pol = _es_tema_politico(tema or {})
    palabras = len(re.findall(r"\w+", cuerpo))
    regla_desvio = "" if es_pol else "; (i) desvíos forzados a votos, elecciones, candidatos o campañas políticas (este tema NO es político; si menciona votos/campañas a la fuerza, márcalo para borrar)"
    prompt = f"""Eres el editor de estilo y verificador de Brando Cantillo. Revisa esta columna ({palabras} palabras).
GUÍA DE VOZ:
{VOZ}
DOSSIER (lo único verificado):
{dossier[:7000]}
COLUMNA:
{cuerpo}

Busca: (a) muletillas o fórmulas típicas de texto generado por IA y frases prohibidas por la guía; (b) estructuras repetidas (todas las secciones abren igual, tríadas, cierres moralizantes); (c) datos, cifras, citas o anécdotas que NO estén en el dossier ni en una nota de Brando; (d) párrafos de relleno o que repiten una idea (márcalos para borrar); (e) si se sale del rango de {f['min']} a {f['max']} palabras; (f) errores de ortografía, tildes faltantes o mal puestas, falta de signos de apertura ¿ o ¡, mezcla de tú/usted, fallas de concordancia gramatical o frases torpes/robóticas en español; (g) muletillas de autor prohibidas como "Mi lectura es…", "Mi lectura:", "Mi apuesta es…", "En mi opinión", "Desde mi punto de vista"; (h) falta de analogías cotidianas o ejemplos claros que ayuden a entender fácil el tema como un experto{regla_desvio}.
Responde SOLO JSON: {{"aprobada": true|false, "problemas": ["instrucción concreta de corrección, citando el fragmento"], "puntaje_voz": 1-10}}
Aprueba solo si no hay datos sin respaldo, no hay errores de ortografía/desvíos de tema ni frases como "Mi lectura es", tiene analogías/ejemplos claros y el puntaje de voz es 8 o más."""
    txt, _ = claude(prompt, model="rapido", max_tokens=1500, temperature=_temp("editor", 0.2))
    r = as_json(txt)
    links = re.findall(r"\]\((\S+?)\)", cuerpo)
    externos = {re.sub(r"^https?://(www\.)?", "", u).split("/")[0] for u in links if u.startswith("http") and SITE["url"].split("//")[1] not in u}
    internos = [u for u in links if u.startswith("/") or SITE["url"].split("//")[1] in u]
    if len(externos) < f["citas"]:
        r["aprobada"] = False; r.setdefault("problemas", []).append(f"Cita y enlaza al menos {f['citas']} medios distintos del dossier (hoy hay {len(externos)}).")
    if len(internos) < CFG["enlaces_internos_minimos"]:
        r["aprobada"] = False; r.setdefault("problemas", []).append(f"Incluye al menos {CFG['enlaces_internos_minimos']} enlaces internos a columnas o páginas pilar (hoy hay {len(internos)}).")
    if palabras < f["min"]:
        r["aprobada"] = False; r.setdefault("problemas", []).append(f"Amplía a unas {f['obj']} palabras con análisis útil, sin relleno (hoy tiene {palabras}).")
    if palabras > f["max"] + 80:
        r["aprobada"] = False; r.setdefault("problemas", []).append(f"Recorta a unas {f['obj']} palabras: quita contexto accesorio, repeticiones y párrafos de relleno (hoy tiene {palabras}).")
    return r

def revisar(cuerpo, instrucciones, dossier=""):
    prompt = f"""Corrige tu columna siguiendo estas instrucciones. Mantén lo que está bien; cambia solo lo necesario.
Aprovecha para dejar impecables la ortografía, las tildes, los signos ¿ ¡, el trato consistente de tú, la concordancia y la fluidez en español de Colombia, sin perder ningún enlace markdown.
INSTRUCCIONES:
{chr(10).join('- ' + i for i in instrucciones)}
{('DOSSIER (para verificar datos):' + chr(10) + dossier[:6000]) if dossier else ''}
COLUMNA ACTUAL:
{cuerpo}
Entrega la columna completa corregida, solo el cuerpo en markdown."""
    txt, _ = claude(prompt, system=SISTEMA_COLUMNISTA, model="escritor", max_tokens=7000, temperature=_temp("revision", 0.4))
    return txt.strip()

# ------------------------------------------------------------------ 6b. Corrector final (ortografía + estilo)
SISTEMA_CORRECTOR = """Eres el corrector de estilo y ortografía final del blog de Brando Cantillo (norma RAE, español de Colombia).
Tu trabajo es quirúrgico: dejar el texto 100 % limpio de errores ortográficos, de puntuación y de redacción torpe, conservando la voz directa de experto de Brando, sus analogías claras, todos los datos verificados y todos los enlaces markdown intactos."""

def corrector(cuerpo, permitir_h1=False):
    """Pasada final obligatoria a baja temperatura para eliminar errores de ortografía, tildes y redacción torpe."""
    regla_h1 = "Conserva el título inicial con '# ' y la línea de firma final." if permitir_h1 else "No agregues H1 ni título al inicio; conserva los subtítulos '## '."
    prompt = f"""Revisa y pule esta columna línea por línea antes de enviarla a Brando.

Reglas estrictas:
1. ORTOGRAFÍA Y TILDES: corrige absolutamente todos los errores ortográficos, palabras mal escritas, tildes faltantes o mal puestas (incluidas diacríticas como él/el, tú/tu, mí/mi, sí/si, más/mas, aún/aun, qué/que, cómo/como, por qué/porque, y pasados como habló, decidió, funcionó, ganó), artículos faltantes y errores de concordancia de género/número.
2. TRATO Y PUNTUACIÓN: mantén trato consistente de tú en todo el texto (corrige cualquier mezcla de tú/usted como "escoge... le duela" → "te duela"), corrige comas mal puestas (nunca coma entre sujeto y verbo), asegura los signos de apertura ¿ y ¡ en toda pregunta o exclamación, y elimina espacios dobles o saltos rotos.
3. ESTILO DE EXPERTO Y FLUIDEZ: reescribe únicamente las frases que suenen torpes, repetitivas, artificiales o traducidas del inglés para que suenen naturales, directas y fáciles de entender en español de Colombia. Elimina cualquier muletilla de IA ("es crucial", "cabe destacar", "sin lugar a dudas", "en un mundo cada vez más", "navegar el panorama", "juega un papel clave") y elimina muletillas de autor como "Mi lectura es…", "Mi lectura:", "Mi apuesta es…", "En mi opinión", "Desde mi punto de vista" convirtiéndolas en afirmaciones directas.
4. INTEGRIDAD: conserva EXACTAMENTE todos los enlaces markdown [texto](url) con sus URLs intactas (no borres ni modifiques ninguna URL), conserva las citas '> ', las analogías, los datos/cifras y la extensión aproximada del texto. No inventes información nueva.
5. FORMATO: {regla_h1} Sin emojis, sin comentarios tuyos antes ni después.

Entrega SOLO el texto final corregido en markdown:

{cuerpo}"""
    orig_palabras = len(re.findall(r"\w+", cuerpo))
    orig_urls = set(re.findall(r"\]\((\S+?)\)", cuerpo))
    try:
        pulido, _ = claude(prompt, system=SISTEMA_CORRECTOR, model="escritor", max_tokens=7000, temperature=_temp("corrector", 0.15))
        pulido = pulido.strip()
        if pulido.startswith("```"):
            pulido = re.sub(r"^```(?:markdown|md)?\s*\n|\n```$", "", pulido).strip()
        nuevas_palabras = len(re.findall(r"\w+", pulido))
        nuevas_urls = set(re.findall(r"\]\((\S+?)\)", pulido))
        if nuevas_palabras >= int(orig_palabras * 0.75) and orig_urls.issubset(nuevas_urls):
            log(f"Corrector OK ({orig_palabras} → {nuevas_palabras} palabras, {len(nuevas_urls)} enlaces conservados)")
            return pulido
        log(f"Corrector descartado por seguridad (palabras {orig_palabras}→{nuevas_palabras}, enlaces perdidos={len(orig_urls - nuevas_urls)})")
    except Exception as e:
        log("Corrector falló, se conserva borrador previo:", e)
    return cuerpo

# ------------------------------------------------------------------ 7. Distribuidor
def distribuidor(meta, cuerpo):
    url = f"{SITE['url']}/columnas/{meta['slug']}/"
    prompt = f"""Con la voz de Brando Cantillo (directo, opinión clara, español de Colombia impecable con tildes y signos ¿ ¡, sin emojis en exceso, sin hashtags de relleno), crea piezas para difundir esta columna.
TÍTULO: {meta['title']}
URL: {url}
COLUMNA:
{cuerpo[:9000]}
Responde SOLO JSON:
{{"hilo_x":["5-7 posts de máx 270 caracteres; el primero engancha sin clickbait; el último lleva la URL"],
 "linkedin":"post de 120-200 palabras con saltos de línea y la URL al final",
 "whatsapp":"mensaje de 2-3 líneas para estados o listas de difusión, con la URL"}}"""
    txt, _ = claude(prompt, model="rapido", max_tokens=1800, temperature=_temp("redes", 0.45))
    return as_json(txt)

# ------------------------------------------------------------------ 8. Relacionista (PR digital → enlaces y tráfico desde medios grandes)
def relacionista(meta, cuerpo, frase=""):
    url = f"{SITE['url']}/columnas/{meta['slug']}/"
    medios = sorted({s["title"].split(" - ")[-1][:60] for s in meta.get("sources", [])})
    prompt = f"""Eres el jefe de relaciones públicas digitales de Brando Cantillo ({SITE['job_title']}).
Objetivo: que medios y sitios grandes lo citen como fuente experta y enlacen a su web, para ganar autoridad en Google y tráfico de referencia.
COLUMNA: {meta['title']} — {url}
FRASE CITABLE: {frase}
MEDIOS QUE LA COLUMNA CITA: {medios}
RESUMEN:
{cuerpo[:5000]}

Entrega SOLO JSON:
{{"pitch_periodistas":[{{"medio":"medio colombiano o latino al que encaja (nacional o regional)","seccion":"política, opinión, tecnología, negocios…","asunto":"asunto del correo, máx 80 caracteres","cuerpo":"correo breve (90-130 palabras) ofreciendo a Brando como fuente experta sobre el tema, con 2 datos o ideas de la columna y el enlace"}}],
 "columna_invitada":{{"medios_sugeridos":["3 medios o portales que publican columnas de invitados"],"titulo":"titular distinto al original","entrada":"primer párrafo nuevo (no duplicar el texto del blog) que remite a la columna completa"}},
 "linkedin_articulo":"introducción de 120-160 palabras para publicar como artículo en LinkedIn, que cierre con 'Publicado originalmente en' + URL",
 "respuesta_experta":"un párrafo de 60-80 palabras que Brando puede usar para responder solicitudes de periodistas o foros sobre este tema, con el enlace"}}
Máximo 3 pitches. Tono profesional, ortografía y tildes impecables en español, sin exagerar credenciales."""
    txt, _ = claude(prompt, model="rapido", max_tokens=2500, temperature=_temp("redes", 0.45))
    return as_json(txt)

# ------------------------------------------------------------------ 8b. Guionista (video corto a partir de la columna)
def guionista(meta, cuerpo):
    """Guion para grabar hablando a cámara. Está pensado para el editor de video:
    cada cifra dicha en voz alta se vuelve una pantalla animada, cada cita una tarjeta,
    cada enumeración una lista y la pregunta final la pantalla de cierre."""
    url = f"{SITE['url']}/columnas/{meta['slug']}/"
    prompt = f"""Convierte esta columna en un guion para un video vertical de 60 a 90 segundos (150-220 palabras habladas) que Brando Cantillo graba hablando a cámara.
TÍTULO: {meta['title']}
URL: {url}
COLUMNA:
{cuerpo[:9000]}

Reglas del guion:
- Primera frase: la idea más fuerte de la columna, afirmación directa, sin saludo ni "hoy les quiero hablar de".
- Di las cifras en voz alta y completas ("el 70 %", "5 de cada 100"). Usa SOLO cifras que estén en la columna; no inventes ninguna.
- Si la columna cita a alguien, incluye una cita textual corta con atribución ("como dijo …: «…»").
- Si hay pasos o razones, enuméralas: "primero…, segundo…, tercero…".
- Frases cortas, para decir de corrido. Español natural y ortografía impecable (tildes y signos ¿ ¡). Sin emojis, sin hashtags, sin acotaciones entre paréntesis.
- Cierra con una pregunta al público.
Responde SOLO JSON:
{{"titulo":"título del video, máx 60 caracteres",
 "gancho":"la primera frase, tal cual",
 "guion":"el texto completo a decir, en párrafos cortos separados por \\n\\n",
 "cifras":["cifras que se dicen, tal cual"],
 "nota_editor":"1-2 líneas para el director de edición: qué enfatizar en pantalla (cifra, cita, lista)",
 "pie":"pie de foto para redes, 2-4 líneas, con la URL al final"}}"""
    txt, _ = claude(prompt, system=VOZ, model="escritor", max_tokens=2500, temperature=_temp("redes", 0.45))
    return as_json(txt)

# ------------------------------------------------------------------ 9. Columna mensual exclusiva para medios regionales
def columna_regional(medio, tema=None, nota="", avisar=lambda m: None):
    """Columna de opinión inédita (no se publica en el blog) para el espacio mensual en un medio regional."""
    if not tema:
        from . import radar
        temas = curador(radar.noticias(), n_pol=2, n_ia=0, solo="marketing-politico o comunicacion-politica",
                        pista=f"Columna de opinión para {medio}: un tema del Cesar o del Caribe colombiano con mirada estratégica.")
        tema = temas[0]
    avisar(f"🔎 Investigando para {medio}: {tema['titulo']}")
    dossier, fuentes = investigador(tema)
    prompt = f"""Escribe una columna de opinión INÉDITA para el diario {medio}, firmada por Brando Cantillo ({SITE['job_title']}).
TEMA: {tema['titulo']} · TESIS: {tema.get('angulo','')}
NOTA DE BRANDO: {nota or '— sin nota —'}
Extensión: 700 a 850 palabras (formato habitual de columna en prensa). Título fuerte de máximo 12 palabras en la primera línea con '# '.
Sin enlaces (es para prensa); las fuentes se mencionan en el texto ("según El Tiempo…"). Cierre con una línea de firma:
"Brando Cantillo es {SITE['job_title'].lower()}. Más análisis en {SITE['url'].replace('https://','')}"
DOSSIER:
{dossier}"""
    texto, _ = claude(prompt, system=SISTEMA_COLUMNISTA, model="escritor", max_tokens=3000, temperature=_temp("escritor", 0.55))
    avisar("📝 Pulido final de ortografía y estilo…")
    texto = corrector(texto.strip(), permitir_h1=True)
    return tema, texto

# ------------------------------------------------------------------ Orquestación
def escribir(tema, nota="", avisar=lambda m: None):
    avisar("🔎 Investigando…")
    dossier, fuentes = investigador(tema)
    avisar("🧭 Armando el plan SEO…")
    seo = estratega_seo(tema, dossier)
    avisar("✍️ Escribiendo la columna…")
    cuerpo = columnista(tema, dossier, seo, nota)
    for ronda in range(2):
        rev = editor(cuerpo, dossier, tema)
        log(f"Editor ronda {ronda+1}: aprobada={rev.get('aprobada')} voz={rev.get('puntaje_voz')} problemas={len(rev.get('problemas', []))}")
        if rev.get("aprobada"): break
        avisar(f"🧹 El editor pidió {len(rev.get('problemas', []))} ajustes, corrigiendo…")
        cuerpo = revisar(cuerpo, rev["problemas"], dossier)
    avisar("📝 Pulido final de ortografía y estilo…")
    cuerpo = corrector(cuerpo)
    usados = [f for f in fuentes if f["url"] in cuerpo] or fuentes[:6]
    meta = {"title": seo["titulo"], "seo_title": seo.get("seo_title", ""), "description": seo["description"], "dek": seo.get("dek", ""),
            "slug": seo["slug"], "date": HOY().replace(microsecond=0).isoformat(), "category": tema["categoria"],
            "seo_type": tema.get("tipo_seo", ""), "quote": seo.get("frase_citable", ""),
            "keywords": [seo["keyword"]] + seo.get("secundarias", []), "faq": seo.get("faq", []), "sources": usados}
    return meta, cuerpo, dossier


# ------------------------------------------------------------------ 10. Cazador de virales (videos)
def cazador_virales(material, ya=(), pista=""):
    """Elige temas de ACTUALIDAD para video con la fórmula del video del baneo de Instagram:
    algo que le está pasando a MUCHA gente hoy + Brando como el experto que lo explica y da la salida."""
    bloques = json.dumps(material, ensure_ascii=False)[:14000]
    prompt = f"""Hoy es {FECHA()}. Eres el productor de contenido de Brando Cantillo, estratega digital y político colombiano, abogado
especialista en derechos de autor y nuevas tecnologías, experto en IA, redes sociales y marca personal.

Su video más exitoso fue sobre el BANEO MASIVO DE CUENTAS DE INSTAGRAM: un tema que estaba afectando a miles de personas ESE día,
explicado por alguien que sabe, con la salida práctica ("qué hacer si te pasó"). Queremos repetir esa fórmula todos los días.

MATERIAL DE HOY (búsquedas en alza en Google y titulares de las últimas 24 h):
{bloques}

Primero usa la búsqueda web para confirmar qué está explotando HOY en Colombia y Latinoamérica en redes (tendencias de X, TikTok,
Instagram, YouTube) y DE QUÉ SE ESTÁ PELEANDO LA GENTE. Luego elige 5 temas de DOS TIPOS:
- 3 de tipo "debate" (las reglas de abajo).
- 2 de tipo "tip": consejos prácticos para que la gente mejore y potencie SUS redes (Instagram, TikTok, WhatsApp Business, LinkedIn,
  YouTube, marca personal, uso de IA para crear contenido). Mejor si salen de algo de HOY (función nueva, cambio de algoritmo,
  error que muchos están cometiendo); si no, un tip que todo el mundo debería aplicar. Deben ser concretos y aplicables en 5 minutos
  ("activa esto", "deja de hacer esto", "haz esto antes de publicar"), con 3 pasos máximo. Nada de consejos genéricos tipo "sé constante".
  Su gancho promete un resultado o señala un error ("Si tu Instagram no crece, revisa esto").
Para los de tipo "debate", PRIORIDAD NÚMERO UNO: QUE GENERE DEBATE.
Brando lo pidió así: lo que divida opiniones y llene los comentarios, sin importar el tema (farándula, deporte, política,
influencers, marcas, tecnología, consumo, cultura). Filtro:
1. DEBATE: hay dos bandos claros y la gente ya está discutiendo (comentarios, citas, respuestas). Es lo más importante.
2. MASIVO: le interesa a gente fuera de su nicho.
3. PUENTE: Brando lo lee desde lo que sabe (comunicación, estrategia, redes, reputación, IA, derecho y derechos de autor, marca personal).
   Casi cualquier tema sirve si se pregunta "¿qué estrategia hay detrás?" o "¿quién ganó y quién perdió en la conversación?".
4. VENTANA: está pasando ahora; si se graba en 1-2 días todavía sirve.
El video debe tomar una POSTURA clara y defendible sobre la estrategia o la comunicación (no tibia) y cerrar con una pregunta
que obligue a la gente a tomar bando en los comentarios.
Límites que no se negocian: en política partidista Brando opina sobre la ESTRATEGIA y la comunicación, no pide votos ni ataca
a candidatos como persona; nada de tragedias, muertes o víctimas; nada que exponga a personas privadas; no afirmes delitos ni
hechos que no confirmaste (sin difamación). No inventes datos: solo lo que confirmaste.
{('Temas ya propuestos o hechos (no repetir): ' + '; '.join(ya)) if ya else ''}
{('Indicación de Brando: ' + pista) if pista else ''}

Responde SOLO JSON:
{{"temas":[{{"tipo":"debate|tip","tema":"de qué se trata, máx 80 caracteres",
 "por_que_ahora":"la evidencia de que está viral hoy (volumen de búsquedas, tendencia, noticia)",
 "debate":"alto|medio","alcance":"alto|medio","urgencia":"graba hoy|graba mañana|esta semana",
 "bandos":"(debate) las dos posturas que se están peleando; (tip) el error que comete la gente",
 "angulo":"la postura de Brando en una frase (clara, defendible, que divida)",
 "gancho":"primera frase del video, directa, sin saludo (máx 15 palabras)",
 "guion":"guion de 45-70 s (110-170 palabras) para decir a cámara, en párrafos cortos separados por \\n\\n; en debate cierra con una pregunta que obligue a tomar bando; en tip, con una pregunta tipo "¿cuál vas a aplicar hoy?" o invitando a guardar el video",
 "portada":"TITULAR DE PORTADA en máx 7 palabras que se lea como una frase completa",
 "fuentes":["url"]}}]}}
Cuida ortografía, tildes y signos ¿ ¡ impecables en español en todos los campos."""
    txt, fuentes = claude(prompt, system=VOZ, model="rapido", max_tokens=5000, web_search=5, temperature=_temp("redes", 0.45))
    temas = as_json(txt)["temas"]
    return temas, fuentes
