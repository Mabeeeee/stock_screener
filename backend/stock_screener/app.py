"""Point d'entrée : serveur FastAPI local + fenêtre native pywebview.

stock-screener            # prod : sert le frontend buildé (frontend/dist)
stock-screener --dev      # dev  : lance aussi Vite (hot reload) et pointe la fenêtre dessus
stock-screener --no-window  # serveur seul, à ouvrir dans un navigateur
"""

import argparse
import shutil
import socket
import subprocess
import threading
import time
from contextlib import closing, suppress

import uvicorn

from stock_screener import config
from stock_screener.api import create_app
from stock_screener.db import open_database
from stock_screener.prices.refresher import PriceRefresher
from stock_screener.providers.yfinance_prices import YFinanceProvider
from stock_screener.referential.background import start_refresh_if_stale

HOST = "127.0.0.1"


def _free_port() -> int:
    with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def _wait_for_port(port: int, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)) as sock:
            if sock.connect_ex((HOST, port)) == 0:
                return
        time.sleep(0.1)
    raise TimeoutError(f"Rien n'écoute sur {HOST}:{port} après {timeout:.0f} s")


def _start_api(port: int, serve_frontend: bool) -> tuple[uvicorn.Server, PriceRefresher]:
    static_dir = config.frontend_dist() if serve_frontend else None
    if serve_frontend and not static_dir.is_dir():
        raise SystemExit(
            f"Frontend introuvable dans {static_dir}. Lance `npm run build` dans frontend/, "
            "ou utilise --dev."
        )
    engine = open_database()
    start_refresh_if_stale(engine)  # référentiel Euronext, en parallèle des cours
    provider = YFinanceProvider()
    refresher = PriceRefresher(engine, provider)
    refresher.start()  # synchronisation complète tout de suite, puis toutes les 5 min en séance
    app = create_app(static_dir, engine=engine, price_provider=provider, refresher=refresher)
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    _wait_for_port(port)
    return server, refresher


def _start_vite() -> subprocess.Popen:
    npm = shutil.which("npm")
    if npm is None:
        raise SystemExit("npm introuvable : installe Node (`brew install node`).")
    proc = subprocess.Popen(
        [npm, "run", "dev", "--", "--host", HOST, "--port", "5173", "--strictPort"],
        cwd=config.frontend_dir(),
    )
    _wait_for_port(5173)
    return proc


def main() -> None:
    parser = argparse.ArgumentParser(prog="stock-screener")
    parser.add_argument("--dev", action="store_true", help="mode développement (Vite)")
    parser.add_argument("--no-window", action="store_true", help="serveur seul, sans fenêtre")
    args = parser.parse_args()

    vite = None
    if args.dev:
        server, refresher = _start_api(config.DEV_API_PORT, serve_frontend=False)
        vite = _start_vite()
        url = config.DEV_FRONTEND_URL
    else:
        port = _free_port()
        server, refresher = _start_api(port, serve_frontend=True)
        url = f"http://{HOST}:{port}"

    try:
        if args.no_window:
            print(f"Stock Screener disponible sur {url} (Ctrl+C pour quitter)", flush=True)
            with suppress(KeyboardInterrupt):
                while True:
                    time.sleep(1)
        else:
            import webview  # import tardif : inutile en mode --no-window

            webview.create_window(
                config.WINDOW_TITLE, url, width=1440, height=900, min_size=(1024, 700)
            )
            webview.start(debug=args.dev)
    finally:
        server.should_exit = True
        refresher.stop()
        if vite is not None:
            vite.terminate()
            vite.wait(timeout=10)


if __name__ == "__main__":
    main()
