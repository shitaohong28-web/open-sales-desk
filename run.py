"""Start a local Open Sales Desk installation, bound only to 127.0.0.1."""
from pathlib import Path
import argparse
import os
import sys
import socket
import threading
import webbrowser

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))


def create_app(port=5190, *, directory=None, web=None):
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    from local_server import configure, mount
    data = Path(directory or os.environ.get("SALES_DATA_DIR") or ROOT / "data").expanduser().absolute()
    static = Path(web or ROOT / "frontend" / "dist").absolute()
    if not (static / "index.html").is_file():
        raise RuntimeError("Build the web UI first. Run python start.py or see README.md.")
    configure(data, port)
    return mount(data, static, port, protected=os.getenv("SALES_SETUP_LOCK") == "1")


def main():
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=5190, type=int)
    parser.add_argument("--open", action="store_true", help="Open your browser after starting")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Use a port from 1024 to 65535")
    address = f"http://127.0.0.1:{args.port}/"
    with socket.socket() as check:
        try:
            check.bind(("127.0.0.1", args.port))
        except OSError:
            parser.error("This port is in use. Open your running workspace or choose --port 5195.")
    application = create_app(args.port)
    if (os.getenv("SALES_SETUP_LOCK") == "1" and
            (Path(os.environ["DATABASE_PATH"]).parent / "first-setup.txt").is_file()):
        print("First-run code file:", Path(os.environ["DATABASE_PATH"]).parent / "first-setup.txt", flush=True)
    print(f"Open Sales Desk  {address}",flush=True)
    if args.open:
        threading.Timer(1.5,webbrowser.open,args=[address]).start()
    uvicorn.run(application, host="127.0.0.1", port=args.port, proxy_headers=False,
                access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
