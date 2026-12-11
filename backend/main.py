"""
Yanchi AI — FastAPI Application Entry Point
Ethiopian Labour Proclamation No. 1156/2019 — Legal Guidance & Wage Calculation Platform
"""

import json
import os
import sys
from pathlib import Path
from contextlib import asynccontextmanager

# Ensure backend root is always on sys.path regardless of how/where it is launched
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from app.config import get_settings
from app.api.routes import wage, legal_qa, audio, cfa
from app.core.rag_engine import RAGEngine
from app.core.security import issue_device_token

settings = get_settings()

STATIC_APP_FILE = BACKEND_DIR / "app" / "static" / "index.html"
STATIC_CALC_FILE = BACKEND_DIR / "app" / "static" / "calculator.html"

_rag_engine: RAGEngine | None = None


def get_rag_engine() -> RAGEngine:
    """Return the application-wide RAG engine (initialised at startup)."""
    if _rag_engine is None:
        raise RuntimeError("RAG engine has not been initialised. Is the app running?")
    return _rag_engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise heavy resources on startup, clean up on shutdown."""
    global _rag_engine
    _rag_engine = RAGEngine(vector_db_path=settings.VECTOR_DB_PATH)
    _rag_engine.load()
    app.state.rag_engine = _rag_engine
    print(f"[{settings.APP_NAME}] RAG Engine loaded with {_rag_engine.document_count} labour law articles.")
    yield
    _rag_engine = None


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description=(
        "AI-powered legal guidance and wage calculation platform "
        "under Ethiopian Labour Proclamation No. 1156/2019."
    ),
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Strict CORS — explicit allowed origins only (never '*' with credentials)
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-App-Key", "X-Device-Token", "X-Admin-Token"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
API_PREFIX = "/api/v1"

app.include_router(wage.router, prefix=API_PREFIX, tags=["Wage Calculator"])
app.include_router(legal_qa.router, prefix=API_PREFIX, tags=["Legal Q&A"])
app.include_router(audio.router, prefix=API_PREFIX, tags=["Audio"])
app.include_router(audio.router, prefix="/api/v2", tags=["Audio (v2)"])
app.include_router(cfa.router, prefix=API_PREFIX, tags=["CFA AI Sandbox"])
app.include_router(cfa.router, prefix="/api", tags=["CfA RAG"])


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    from fastapi.openapi.utils import get_openapi
    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    openapi_schema["openapi"] = "3.0.2"
    for schema_name, s in openapi_schema.get("components", {}).get("schemas", {}).items():
        if schema_name.startswith("Body_"):
            for prop_name, prop in s.get("properties", {}).items():
                if prop.get("contentMediaType") == "application/octet-stream" or prop_name in ("file", "audio"):
                    prop.pop("contentMediaType", None)
                    prop["type"] = "string"
                    prop["format"] = "binary"
    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi


def _render_web_app_html() -> HTMLResponse:
    """Serve index.html with runtime device token and configurable unlock code injected."""
    if not STATIC_APP_FILE.exists():
        return HTMLResponse("<h1>Utility App</h1><p>Static index.html not found.</p>")
    html = STATIC_APP_FILE.read_text(encoding="utf-8")
    boot_cfg = {
        "deviceToken": issue_device_token(),
        "apiBase": os.getenv("VITE_API_URL", "").rstrip("/"),
        "unlockCode": settings.CALCULATOR_UNLOCK_CODE,
    }
    script_tag = f"<script>window.__YANCHI_BOOT__ = {json.dumps(boot_cfg)};</script>"
    if "</head>" in html:
        html = html.replace("</head>", f"  {script_tag}\n</head>", 1)
    else:
        html = f"{script_tag}\n{html}"
    return HTMLResponse(content=html, headers={"Cache-Control": "no-store"})


@app.get("/calculator", tags=["Frontend App"], response_class=HTMLResponse)
async def serve_calculator_app():
    """Serves the stealth normal calculator disguise with configurable unlock code."""
    if not STATIC_CALC_FILE.exists():
        return HTMLResponse("<h1>Calculator</h1><p>calculator.html not found.</p>")
    html = STATIC_CALC_FILE.read_text(encoding="utf-8")
    boot_cfg = {"unlockCode": settings.CALCULATOR_UNLOCK_CODE}
    script_tag = f"<script>window.__YANCHI_CALC_BOOT__ = {json.dumps(boot_cfg)};</script>"
    if "</head>" in html:
        html = html.replace("</head>", f"  {script_tag}\n</head>", 1)
    return HTMLResponse(content=html, headers={"Cache-Control": "no-store"})


@app.get("/app", tags=["Frontend App"], response_class=HTMLResponse)
async def serve_mobile_app():
    """Serves the complete bilingual interactive web app in browser."""
    return _render_web_app_html()


@app.get("/test-audio", tags=["Frontend App"], response_class=HTMLResponse)
async def serve_test_audio_page():
    """Development-only audio upload test page (disabled in production)."""
    if settings.is_production:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    boot_token = issue_device_token()
    html_content = f"""<!DOCTYPE html>
<html>
<head>
    <title>Audio Upload Test</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #121212; color: #fff; padding: 30px; max-width: 600px; margin: 0 auto; }}
        .card {{ background: #1e1e1e; border: 1px solid #333; border-radius: 12px; padding: 24px; }}
        h2 {{ margin-top: 0; color: #ff6b6b; font-size: 20px; }}
        label {{ display: block; margin-top: 16px; margin-bottom: 6px; font-weight: 600; font-size: 14px; }}
        input[type="file"], select {{ width: 100%; padding: 10px; background: #2a2a2a; border: 1px solid #444; border-radius: 8px; color: #fff; box-sizing: border-box; }}
        button {{ width: 100%; margin-top: 20px; padding: 12px; background: #800020; color: #fff; font-size: 16px; font-weight: 700; border: none; border-radius: 8px; cursor: pointer; }}
        pre {{ margin-top: 20px; padding: 16px; background: #000; border-radius: 8px; color: #00ff88; font-size: 13px; overflow-x: auto; white-space: pre-wrap; }}
    </style>
</head>
<body>
    <div class="card">
        <h2>Audio Upload & Transcribe Test</h2>
        <form id="uploadForm">
            <label for="audioFile">Select Audio File:</label>
            <input type="file" id="audioFile" name="file" accept="audio/*,.m4a,.wav,.mp3,.ogg,.aac" required>
            <label for="lang">Language:</label>
            <select id="lang" name="language">
                <option value="am" selected>Amharic (am)</option>
                <option value="en">English (en)</option>
            </select>
            <button type="submit" id="submitBtn" aria-label="Upload and Transcribe Audio">Upload & Transcribe</button>
        </form>
        <div id="resultBox" style="display: none;">
            <label>Server Response:</label>
            <pre id="output"></pre>
        </div>
    </div>
    <script>
        const DEVICE_TOKEN = {json.dumps(boot_token)};
        document.getElementById('uploadForm').addEventListener('submit', async (e) => {{
            e.preventDefault();
            const btn = document.getElementById('submitBtn');
            const output = document.getElementById('output');
            const resultBox = document.getElementById('resultBox');
            const fileInput = document.getElementById('audioFile');
            if (!fileInput.files || fileInput.files.length === 0) return;
            btn.disabled = true;
            resultBox.style.display = 'block';
            output.textContent = 'Uploading...';
            try {{
                const formData = new FormData();
                formData.append('file', fileInput.files[0]);
                formData.append('ghost_mode', 'true');
                formData.append('language', document.getElementById('lang').value);
                const res = await fetch('/api/v1/transcribe', {{
                    method: 'POST',
                    headers: {{ 'X-Device-Token': DEVICE_TOKEN }},
                    body: formData
                }});
                const data = await res.json();
                output.textContent = JSON.stringify(data, null, 2);
            }} catch (err) {{
                output.textContent = 'Error: ' + err.message;
            }} finally {{
                btn.disabled = false;
            }}
        }});
    </script>
</body>
</html>"""
    return HTMLResponse(html_content, headers={"Cache-Control": "no-store"})


@app.get("/", tags=["Health"])
async def root(request: Request):
    accept = request.headers.get("accept", "")
    if "text/html" in accept and STATIC_APP_FILE.exists():
        return _render_web_app_html()

    return {
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "status": "ok",
        "web_app": "/app",
        "docs": None if settings.is_production else "/docs",
    }


@app.get("/health", tags=["Health"])
async def health_check() -> dict:
    """Health check reading exclusively from centralized app.config settings."""
    is_configured = bool(settings.CFA_API_KEY and settings.CFA_VECTOR_STORE_ID)
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "proclamation": "Ethiopian Labour Proclamation No. 1156/2019 & ILO Conventions",
        "env_configured": is_configured,
        "cfa_sandbox": {
            "base_url": settings.CFA_BASE_URL,
            "api_key_configured": bool(settings.CFA_API_KEY),
            "vector_store_id": settings.CFA_VECTOR_STORE_ID,
            "model_name": settings.CFA_MODEL_NAME,
        },
        "aws_transcribe": {
            "region": settings.AWS_REGION,
            "access_key_configured": bool(settings.AWS_ACCESS_KEY_ID),
            "s3_bucket_configured": bool(settings.S3_BUCKET_NAME),
        },
    }


@app.get(f"{API_PREFIX}/health", tags=["Health"])
async def api_health() -> dict:
    return {
        "status": "healthy",
        "version": settings.VERSION,
        "app": settings.APP_NAME,
        "proclamation": "Ethiopian Labour Proclamation No. 1156/2019",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=(settings.DEBUG and not settings.is_production),
    )
