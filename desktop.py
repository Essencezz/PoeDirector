import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

import webview

ROOT = Path(__file__).resolve().parent


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen([
        sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
        "--server.headless=true", "--server.address=127.0.0.1",
        f"--server.port={port}", "--browser.gatherUsageStats=false",
    ], cwd=ROOT)
    try:
        client = build_opener(ProxyHandler({}))
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise RuntimeError("Streamlit exited before startup")
            try:
                with client.open(url + "/_stcore/health", timeout=1) as response:
                    if response.read() == b"ok":
                        break
            except (URLError, TimeoutError):
                pass
            time.sleep(0.2)
        else:
            raise TimeoutError("Streamlit startup timed out")

        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.create_window("PoeDirector", url, width=1200, height=800,
                              min_size=(360, 320), text_select=True)
        webview.start(gui="edgechromium", icon=str(ROOT / "PoeDirector.ico"))
    finally:
        if server.poll() is None:
            server.terminate()
        server.wait()


if __name__ == "__main__":
    main()
