"""
Yanchi AI — FastAPI Application Entry Point
Ethiopian Labour Proclamation No. 1156/2019 — Legal Guidance & Wage Calculation Platform
"""

import sys
from pathlib import Path
from contextlib import asynccontextmanager

# Ensure backend root is always on sys.path regardless of how/where it is launched
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse

from app.config import get_settings
from app.api.routes import wage, legal_qa, audio, cfa
from app.core.rag_engine import RAGEngine

settings = get_settings()

STATIC_APP_FILE = BACKEND_DIR / "app" / "static" / "index.html"

# Shared RAG engine instance initialised on startup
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

    # Make the engine available to route modules via app state
    app.state.rag_engine = _rag_engine

    print(f"[{settings.APP_NAME}] RAG Engine loaded with {_rag_engine.document_count} labour law articles.")
    yield  # Application runs here

    # Shutdown: clean up
    _rag_engine = None


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description=(
        "AI-powered legal guidance and wage calculation platform "
        "under Ethiopian Labour Proclamation No. 1156/2019."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS — allow all origins so mobile clients (localhost, emulator, LAN) can connect
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "*",
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173",
        "http://localhost:8081",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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


# ---------------------------------------------------------------------------
# Custom OpenAPI — ensure file upload parameters render file pickers in Swagger
# ---------------------------------------------------------------------------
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
    # Swagger UI requires OpenAPI 3.0.x with format: "binary" to render <input type="file">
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


# ---------------------------------------------------------------------------
# Frontend Interactive Mobile Web App
# ---------------------------------------------------------------------------

STATIC_CALC_FILE = BACKEND_DIR / "app" / "static" / "calculator.html"

@app.get("/calculator", tags=["Frontend App"], response_class=HTMLResponse)
async def serve_calculator_app():
    """Serves the stealth normal calculator disguise matching user screenshot."""
    if STATIC_CALC_FILE.exists():
        return FileResponse(STATIC_CALC_FILE)
    return HTMLResponse("<h1>Calculator</h1><p>calculator.html not found.</p>")

@app.get("/app", tags=["Frontend App"], response_class=HTMLResponse)
async def serve_mobile_app():
    """Serves the complete bilingual Yanchi AI mobile app in browser."""
    if STATIC_APP_FILE.exists():
        return FileResponse(STATIC_APP_FILE)
    return HTMLResponse("<h1>Yanchi AI Web App</h1><p>Static index.html not found.</p>")

@app.get("/test-audio", tags=["Frontend App"], response_class=HTMLResponse)
async def serve_test_audio_page():
    """Simple standalone audio upload & test page with direct file picker."""
    html_content = """<!DOCTYPE html>
<html>
<head>
    <title>Yanchi AI - Audio Transcription Test</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; background: #121212; color: #fff; padding: 30px; max-width: 600px; margin: 0 auto; }
        .card { background: #1e1e1e; border: 1px solid #333; border-radius: 12px; padding: 24px; box-shadow: 0 4px 20px rgba(0,0,0,0.5); }
        h2 { margin-top: 0; color: #ff6b6b; font-size: 20px; }
        label { display: block; margin-top: 16px; margin-bottom: 6px; font-weight: 600; font-size: 14px; }
        input[type="file"] { width: 100%; padding: 10px; background: #2a2a2a; border: 1px dashed #555; border-radius: 8px; color: #ddd; box-sizing: border-box; }
        select { width: 100%; padding: 10px; background: #2a2a2a; border: 1px solid #444; border-radius: 8px; color: #fff; }
        button { width: 100%; margin-top: 20px; padding: 12px; background: #800020; color: #fff; font-size: 16px; font-weight: 700; border: none; border-radius: 8px; cursor: pointer; transition: background 0.2s; }
        button:hover { background: #a30029; }
        pre { margin-top: 20px; padding: 16px; background: #000; border-radius: 8px; color: #00ff88; font-size: 13px; overflow-x: auto; white-space: pre-wrap; word-break: break-all; }
        .badge { display: inline-block; padding: 4px 8px; background: #333; border-radius: 4px; font-size: 12px; margin-bottom: 15px; color: #aaa; }
    </style>
</head>
<body>
    <div class="card">
        <h2>🎙️ Yanchi AI — Audio Upload & Transcribe Test</h2>
        <div class="badge">Endpoint: POST /api/v1/transcribe</div>
        <form id="uploadForm">
            <label for="audioFile">Select Audio File (M4A, WAV, MP3, OGG, AAC):</label>
            <input type="file" id="audioFile" name="file" accept="audio/*,.m4a,.wav,.mp3,.ogg,.aac" required>
            
            <label for="lang">Language:</label>
            <select id="lang" name="language">
                <option value="am" selected>Amharic (am)</option>
                <option value="en">English (en)</option>
            </select>
            
            <button type="submit" id="submitBtn">Upload & Transcribe</button>
        </form>
        <div id="resultBox" style="display: none;">
            <label>Server Response:</label>
            <pre id="output"></pre>
        </div>
    </div>
    <script>
        document.getElementById('uploadForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            const btn = document.getElementById('submitBtn');
            const output = document.getElementById('output');
            const resultBox = document.getElementById('resultBox');
            const fileInput = document.getElementById('audioFile');
            if (!fileInput.files || fileInput.files.length === 0) {
                alert('Please select an audio file first.');
                return;
            }
            btn.disabled = true;
            btn.innerText = 'Uploading & Transcribing...';
            resultBox.style.display = 'block';
            output.innerText = 'Sending audio to http://localhost:8000/api/v1/transcribe...';
            
            try {
                const formData = new FormData();
                formData.append('file', fileInput.files[0]);
                formData.append('ghost_mode', 'true');
                formData.append('language', document.getElementById('lang').value);
                
                const res = await fetch('/api/v1/transcribe', {
                    method: 'POST',
                    body: formData
                });
                const data = await res.json();
                output.innerText = JSON.stringify(data, null, 2);
            } catch (err) {
                output.innerText = 'Error: ' + err.message;
            } finally {
                btn.disabled = false;
                btn.innerText = 'Upload & Transcribe';
            }
        });
    </script>
</body>
</html>"""
    return HTMLResponse(html_content)


# ---------------------------------------------------------------------------
# Root / health endpoints
# ---------------------------------------------------------------------------

@app.get("/", tags=["Health"])
async def root(request: Request):
    """
    Root endpoint:
    - If accessed from a web browser (accept: text/html), serves the interactive mobile app.
    - If accessed by API client, returns status JSON.
    """
    accept = request.headers.get("accept", "")
    if "text/html" in accept and STATIC_APP_FILE.exists():
        return FileResponse(STATIC_APP_FILE)

    return {
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "status": "ok",
        "web_app": "/app",
        "docs": "/docs",
    }


@app.get("/health", tags=["Health"])
async def health_check() -> dict:
    """
    Simple health check returning status ok and confirming whether required env vars are configured.
    """
    from rag_service import get_cfa_config
    from voice_service import get_aws_config

    cfa_cfg = get_cfa_config()
    aws_cfg = get_aws_config()
    is_configured = bool(cfa_cfg["api_key"] and cfa_cfg["vector_store_id"])

    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "proclamation": "Ethiopian Labour Proclamation No. 1156/2019 & ILO Conventions",
        "env_configured": is_configured,
        "cfa_sandbox": {
            "base_url": cfa_cfg["base_url"],
            "api_key_configured": bool(cfa_cfg["api_key"]),
            "vector_store_id": cfa_cfg["vector_store_id"],
            "model_name": cfa_cfg["model_name"],
        },
        "aws_transcribe": {
            "region": aws_cfg["region"],
            "access_key_configured": bool(aws_cfg["access_key"]),
            "s3_bucket_configured": bool(aws_cfg["s3_bucket"]),
        },
    }


@app.get(f"{API_PREFIX}/health", tags=["Health"])
async def api_health() -> dict:
    """Detailed health check with version information for /api/v1/health."""
    return {
        "status": "healthy",
        "version": settings.VERSION,
        "app": settings.APP_NAME,
        "proclamation": "Ethiopian Labour Proclamation No. 1156/2019",
    }


if __name__ == "__main__":
    import uvicorn
    print(f"\n========================================================")
    print(f" Starting {settings.APP_NAME} Backend & Web App on port 8000...")
    print(f" Web App:   http://localhost:8000/app")
    print(f" API Docs:  http://localhost:8000/docs")
    print(f"========================================================\n")
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
