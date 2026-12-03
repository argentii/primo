"""Start Primo:  python -m labelapp [--host 127.0.0.1] [--port 8000] [--no-browser]"""

import argparse
import os
import secrets
import threading
import webbrowser

import uvicorn

LOCAL = ("127.0.0.1", "localhost", "::1")


def main():
    ap = argparse.ArgumentParser(description="Primo: cable labels for the Brother PT-E550W")
    ap.add_argument("--host", default="127.0.0.1",
                    help="address to listen on (default 127.0.0.1, this computer only). Any other "
                         "address, such as 0.0.0.0, lets other computers in and requires the "
                         "access code printed at start-up")
    ap.add_argument("--port", type=int, default=8000, help="port for the web page (default 8000)")
    ap.add_argument("--no-browser", action="store_true", help="don't open a browser tab on start")
    args = ap.parse_args()

    url = f"http://localhost:{args.port}/"
    if args.host not in LOCAL:
        # Open to the network: there is no login, so require a fresh random code from everyone.
        code = secrets.token_urlsafe(12)
        os.environ["PRIMO_ACCESS_CODE"] = code
        os.environ["PRIMO_HOSTS"] = "*" if args.host in ("0.0.0.0", "::") else args.host
        shown = "<this computer's address>" if args.host in ("0.0.0.0", "::") else args.host
        url = f"http://localhost:{args.port}/?code={code}"
        print(f"Primo is open to other computers. Anyone on this network who has the code can use it.\n"
              f"  This computer:  {url}\n"
              f"  Others:         http://{shown}:{args.port}/?code={code}")
    print(f"Primo running at {url}  (Ctrl-C to stop)")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run("labelapp.app:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
