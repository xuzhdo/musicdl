"""Entry point for launching MusicDL Studio as a desktop app or local web app."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser

from werkzeug.serving import make_server

from .server import create_app


def _pick_free_port(preferred: int = 0) -> int:
    if preferred > 0:
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(port: int, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                return
        except OSError:
            time.sleep(0.05)


def run_app(
    port: int = 0,
    browser_mode: bool = False,
    no_open: bool = False,
    debug: bool = False,
) -> None:
    window_ref: dict = {"window": None}

    def pick_folder_via_webview(initial_dir: str) -> str | None:
        win = window_ref.get("window")
        if win is None:
            return None
        try:
            import webview

            dialog_type = getattr(getattr(webview, "FileDialog", None), "FOLDER", getattr(webview, "FOLDER_DIALOG", 20))
            result = win.create_file_dialog(dialog_type, directory=initial_dir)
            if result and len(result) > 0:
                return str(result[0])
        except Exception:
            return None
        return None

    chosen_port = _pick_free_port(port)
    flask_app = create_app(folder_picker_cb=None if browser_mode else pick_folder_via_webview)
    url = f"http://127.0.0.1:{chosen_port}"

    # Start embedded WSGI server in daemon thread
    server = make_server("127.0.0.1", chosen_port, flask_app, threaded=True)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    _wait_for_server(chosen_port)

    use_webview = not browser_mode
    if use_webview:
        try:
            import webview  # noqa: F401
        except Exception:
            use_webview = False

    if use_webview:
        import webview

        win = webview.create_window(
            title="MusicDL Studio",
            url=url,
            width=1220,
            height=800,
            min_size=(880, 600),
            background_color="#F4F5F7",
            text_select=True,
        )
        window_ref["window"] = win
        try:
            webview.start(debug=debug)
        finally:
            server.shutdown()
    else:
        print(f"\n  MusicDL Studio running at {url}\n", flush=True)
        if not no_open:
            webbrowser.open(url)
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            server.shutdown()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="MusicDL Studio — Desktop & Web UI for musicdl")
    parser.add_argument("--port", type=int, default=0, help="Port to bind on 127.0.0.1 (0 = auto)")
    parser.add_argument("--browser", action="store_true", help="Open in default web browser instead of native desktop window")
    parser.add_argument("--no-open", action="store_true", help="In --browser mode, do not auto-open browser tab")
    parser.add_argument("--debug", action="store_true", help="Enable webview developer tools")
    args = parser.parse_args(argv)
    run_app(
        port=args.port,
        browser_mode=args.browser or bool(os.environ.get("MUSICDL_UI_BROWSER")),
        no_open=args.no_open,
        debug=args.debug,
    )


if __name__ == "__main__":
    main(sys.argv[1:])
