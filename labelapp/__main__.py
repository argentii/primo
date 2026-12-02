"""Start Primo:  python -m labelapp [--host 127.0.0.1] [--port 8000] [--no-browser]"""

import argparse
import threading
import webbrowser

import uvicorn


def main():
    ap = argparse.ArgumentParser(description="Primo: cable labels for the Brother PT-E550W")
    ap.add_argument("--host", default="127.0.0.1",
                    help="address to listen on; use 0.0.0.0 to let other computers on the network use it")
    ap.add_argument("--port", type=int, default=8000, help="port for the web page (default 8000)")
    ap.add_argument("--no-browser", action="store_true", help="don't open a browser tab on start")
    args = ap.parse_args()

    url = f"http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}"
    print(f"Primo running at {url}  (Ctrl-C to stop)")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run("labelapp.app:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
