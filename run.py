"""One command to run everything (Windows / macOS / Linux):  python run.py

Creates a venv, installs requirements, starts the backend (which also serves the
frontends), and opens the home page. Optional: python run.py --port 8010 --no-browser
"""
import argparse, os, subprocess, sys, threading, time, urllib.request, venv, webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(ROOT, "venv")
PY = os.path.join(VENV, "Scripts" if os.name == "nt" else "bin", "python")


def ensure_env():
    if not os.path.exists(PY):
        print("[1/3] Creating virtual environment...")
        venv.create(VENV, with_pip=True)
    check = subprocess.run([PY, "-c", "import fastapi, uvicorn, pydantic"], capture_output=True)
    if check.returncode != 0:
        print("[2/3] Installing requirements...")
        subprocess.check_call([PY, "-m", "pip", "install", "-r", os.path.join(ROOT, "requirements.txt")])
    else:
        print("[2/3] Requirements already installed.")


def open_when_ready(port, browser):
    url = f"http://127.0.0.1:{port}/"
    for _ in range(60):
        try:
            urllib.request.urlopen(url + "health", timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    print(f"\n  Home        : {url}\n  Speed site  : {url}demo/\n  SOS phone   : {url}sos-app/\n"
          f"  Dashboard   : {url}demo/sos-dashboard.html\n  API docs    : {url}docs\n")
    if browser:
        webbrowser.open(url)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    ensure_env()
    print(f"[3/3] Starting server on port {a.port} (Ctrl+C to stop)")
    threading.Thread(target=open_when_ready, args=(a.port, not a.no_browser), daemon=True).start()
    os.chdir(ROOT)
    subprocess.call([PY, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", str(a.port)])
