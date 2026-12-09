"""Unified ASGI entry point for EGG Monitoring and Siddha Prakriti."""
import sys
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.middleware.wsgi import WSGIMiddleware

BASE_DIR = Path(__file__).resolve().parent
PRAKRITI_DIR = BASE_DIR / "prakriti"
if str(PRAKRITI_DIR) not in sys.path:
    sys.path.insert(0, str(PRAKRITI_DIR))

from egg_app import app as egg_flask_app
import main as prakriti_module

app = FastAPI(title="Integrated EGG and Siddha Health Monitoring")

@app.get("/", response_class=HTMLResponse)
def dashboard():
    return HTMLResponse("""<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Health Monitoring Portal</title><style>*{box-sizing:border-box}body{margin:0;font-family:Inter,Arial,sans-serif;background:#f3f6fb;color:#172b4d}.wrap{max-width:1000px;margin:8vh auto;padding:24px}.hero{background:#123e65;color:white;padding:38px;border-radius:20px}.hero h1{margin:0 0 10px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:20px;margin-top:24px}.card{background:white;border:1px solid #e1e8f0;border-radius:16px;padding:26px;box-shadow:0 8px 28px #142b4610}.card h2{margin-top:0}.card a{display:inline-block;margin-top:12px;padding:12px 18px;background:#1769aa;color:white;text-decoration:none;border-radius:8px;font-weight:600}.muted{color:#64748b;line-height:1.6}</style></head><body><main class='wrap'><section class='hero'><h1>Health Monitoring System</h1><p>Integrated EGG Monitoring and Siddha Prakriti Assessment</p></section><section class='grid'><article class='card'><h2>EGG Monitoring</h2><p class='muted'>Patient registration, EGG sensor recording, signal processing, feature extraction and results.</p><a href='/egg/'>Open EGG module</a></article><article class='card'><h2>Siddha Prakriti</h2><p class='muted'>Patient assessment, forearm image upload or camera capture, KNN-based Prakriti classification and reports.</p><a href='/prakriti/'>Open Siddha module</a></article></section></main></body></html>""")

@app.get("/egg", include_in_schema=False)
def egg_redirect():
    return RedirectResponse("/egg/")

@app.get("/prakriti", include_in_schema=False)
def prakriti_redirect():
    return RedirectResponse("/prakriti/")

# Keep the original Flask application intact under /egg.
app.mount("/egg", WSGIMiddleware(egg_flask_app))
# Mount the original Siddha FastAPI app under /prakriti.
app.mount("/prakriti", prakriti_module.app)

@app.on_event("startup")
def initialize_prakriti():
    # Mounted FastAPI sub-app startup hooks are not automatically run by all
    # ASGI servers, so initialize its database/model warm-up explicitly.
    prakriti_module.init_db()
    import threading
    threading.Thread(target=prakriti_module._warmup, daemon=True).start()

@app.on_event("shutdown")
def stop_prakriti_camera():
    prakriti_module.camera.stop()
