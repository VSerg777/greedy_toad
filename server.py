"""Public, read-only price dashboard. Only the Telegram webhook accepts bot updates."""
import gzip
import hmac
import json
import os
import re
from http import HTTPStatus
from pathlib import Path

from smart_dashboard import CatalogPlanner, detect_query_language, title_key
from telegram_bot import WEBHOOK, public_url, reply, webhook_secret

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
JSON = "application/json; charset=utf-8"
HTML = "text/html; charset=utf-8"
PAGES = {"/": "index.html", "/smart_search_test.html": "index.html",
         "/ui/groceries": "groceries.html", "/ui/drinks": "drinks.html"}
FILES = {"/miniapp.js": "application/javascript; charset=utf-8",
         "/greedy.png": "image/png", "/tipsy.png": "image/png"}
SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
BASE = os.environ.get("APP_URL") or os.environ.get("RENDER_EXTERNAL_URL")
if SECRET:
    SECRET = webhook_secret(SECRET)
if BASE:
    BASE = public_url(BASE)


def get_planner():
    with gzip.open(ROOT / "planner.json.gz", "rt", encoding="utf-8") as file:
        data = json.load(file)
    # No public route calls Ollama. A hosted query resolves against the CSV index.
    return CatalogPlanner(data, None)


planner = get_planner()


def grocery_plan(body):
    query = body.get("query")
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 500:
        raise ValueError("Введите запрос длиной до 500 символов.")
    if body.get('phase', 'titles') not in ('titles', 'catalog', 'plan'):
        raise ValueError("Здесь доступен поиск по каталогу.")
    query = query.strip()
    if title_key(query) in planner.by_title:
        language = 'ru' if re.search(r'[а-яё]', query, re.I) else 'en'
    else:
        language = detect_query_language(query, planner.catalog_terms)
    result = planner.plan(query, language, fast=True)
    result['language'] = language
    return result


def application(env, start_response):
    path = env["PATH_INFO"]
    method = env["REQUEST_METHOD"]

    def send(code, body, mime=JSON, headers=()):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        start_response(f"{code} {HTTPStatus(code).phrase}", [
            ("Content-Type", mime), ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            ("Content-Security-Policy", "object-src 'none'; frame-src 'self'; "
             "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org"),
            *headers,
        ])
        return [] if method == 'HEAD' else [body]

    if method in ("GET", "HEAD"):
        if path == "/healthz":
            return send(200, {"ok": True})
        if path in FILES:
            return send(200, (ROOT / path[1:]).read_bytes() if path == "/miniapp.js"
                        else (PUBLIC / path[1:]).read_bytes(), FILES[path])
        if path in PAGES:
            body = (PUBLIC / (PAGES[path]+".gz")).read_bytes()
            if "gzip" in env.get('HTTP_ACCEPT_ENCODING', ''):
                return send(200, body, HTML, [('Content-Encoding','gzip'), ('Vary','Accept-Encoding')])
            return send(200, gzip.decompress(body), HTML, [('Vary','Accept-Encoding')])
        return send(404, {"error": "Not found"})

    if method != 'POST' or path not in ('/api/plan', WEBHOOK):
        return send(404, {"error": "Not found"})
    if path == WEBHOOK:
        if not SECRET or not BASE:
            return send(404, {"error": "Not configured"})
        supplied = env.get("HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN", "")
        if not hmac.compare_digest(supplied.encode(), SECRET.encode()):
            return send(403, {"error": "Forbidden"})
    elif env.get('HTTP_SEC_FETCH_SITE','same-origin') != 'same-origin':
        return send(403, {"error": "Forbidden"})
    try:
        size = int(env.get("CONTENT_LENGTH") or "0")
        if not 0 < size <= (65536 if path == WEBHOOK else 16000):
            return send(413, {"error":"Invalid request size"})
        body = json.loads(env['wsgi.input'].read(size))
        if not isinstance(body, dict):
            raise ValueError('Ожидается объект JSON.')
        if path == WEBHOOK:
            # Telegram executes sendMessage supplied directly in a webhook response.
            return send(200, reply(body, BASE) or {})
        return send(200, grocery_plan(body))
    except (ValueError, RecursionError) as error:
        return send(400, {"error": str(error)[:200]})
