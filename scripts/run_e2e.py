"""Start FastAPI + Next.js production server, execute Playwright E2E suite, and terminate cleanly."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.fixtures.synthetic_lectures import build_five_step_algebra_video

WEB_DIR = ROOT / "apps" / "web"
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
NEXT_BIN = WEB_DIR / "node_modules" / "next" / "dist" / "bin" / "next"


def wait_for_http(url: str, timeout_s: int = 35) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=2) as resp:
                if resp.status < 400:
                    return
        except Exception:
            time.sleep(0.5)
    raise TimeoutError(f"Service did not become ready at {url} within {timeout_s}s")


def _kill_proc_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False)
    else:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> int:
    sample_path = ROOT / "storage" / "e2e_sample.mp4"
    build_five_step_algebra_video(sample_path)

    log_dir = ROOT / "storage" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    api_log = open(log_dir / "e2e_api.log", "w", encoding="utf-8")
    web_log = open(log_dir / "e2e_web.log", "w", encoding="utf-8")

    api_proc = subprocess.Popen(
        [str(VENV_PY), "-m", "uvicorn", "services.api.app.main:app", "--host", "0.0.0.0", "--port", "8000"],
        cwd=str(ROOT),
        stdout=api_log,
        stderr=subprocess.STDOUT,
    )
    web_proc = subprocess.Popen(
        ["node", str(NEXT_BIN), "start", "-p", "3000"],
        cwd=str(WEB_DIR),
        stdout=web_log,
        stderr=subprocess.STDOUT,
    )
    try:
        wait_for_http("http://127.0.0.1:8000/health", 35)
        wait_for_http("http://127.0.0.1:3000", 35)
        res = subprocess.run(
            ["cmd", "/c", "npx", "playwright", "test"],
            cwd=str(WEB_DIR),
            check=False,
        )
        return res.returncode
    finally:
        sample_path.unlink(missing_ok=True)
        _kill_proc_tree(web_proc)
        _kill_proc_tree(api_proc)
        api_log.close()
        web_log.close()


if __name__ == "__main__":
    sys.exit(main())
