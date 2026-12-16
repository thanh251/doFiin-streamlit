"""Start the API and Streamlit together; initialize an isolated local DB if unconfigured."""

import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent


def available(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError:
            raise SystemExit(
                f"Cổng {port} đang được sử dụng. Chọn DOFIIN_API_PORT/DOFIIN_UI_PORT khác."
            ) from None


def main():
    os.chdir(ROOT)
    load_dotenv(ROOT / ".env")
    api_port = int(os.getenv("DOFIIN_API_PORT", "8000"))
    ui_port = int(os.getenv("DOFIIN_UI_PORT", "8501"))
    if api_port == ui_port:
        raise SystemExit("API và Streamlit phải sử dụng hai cổng khác nhau.")
    available(api_port)
    available(ui_port)
    runtime = ROOT / ".local-runtime" / "dashboard"
    runtime.mkdir(parents=True, exist_ok=True)
    if not os.getenv("DATABASE_URL"):
        os.environ["DATABASE_URL"] = "sqlite:///" + str(runtime / "dashboard.db")
        print("Local database: .local-runtime/dashboard/dashboard.db", flush=True)
    if not os.getenv("JWT_SECRET"):
        secret_file = runtime / "jwt-secret"
        if not secret_file.exists():
            secret_file.write_text(secrets.token_urlsafe(48))
            secret_file.chmod(0o600)
        os.environ["JWT_SECRET"] = secret_file.read_text().strip()
    os.environ.setdefault("COOKIE_SECURE", "false")
    os.environ["DOFIIN_API_URL"] = f"http://127.0.0.1:{api_port}"
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    children = []
    try:
        children.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.dashboard_api:create_app",
                    "--factory",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(api_port),
                ]
            )
        )
        for _ in range(80):
            if children[0].poll() is not None:
                raise RuntimeError("FastAPI không khởi động được; xem log phía trên.")
            try:
                with urlopen(os.environ["DOFIIN_API_URL"] + "/ready", timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.25)
        else:
            raise RuntimeError("Hết thời gian chờ FastAPI.")
        children.append(
            subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "streamlit",
                    "run",
                    "streamlit_app.py",
                    "--server.address",
                    "127.0.0.1",
                    "--server.port",
                    str(ui_port),
                    "--server.headless",
                    "true",
                ]
            )
        )
        print(
            f"\nDashboard: http://127.0.0.1:{ui_port}\nAPI docs: http://127.0.0.1:{api_port}/docs\n",
            flush=True,
        )
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    main()
