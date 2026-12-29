"""One-command local installation. All application files stay in this folder."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "frontend"
DIST = WEB / "dist"
ENV = ROOT / ".venv"
PY = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MARKER = ".desk-web"


def signature(paths):
    state = hashlib.sha256()
    for path in sorted(paths, key=lambda p: p.relative_to(ROOT).as_posix()):
        if path.is_file():
            state.update(path.relative_to(ROOT).as_posix().encode("utf8"))
            state.update(b"\x00")
            state.update(hashlib.sha256(path.read_bytes()).digest())
    return state.hexdigest()


def web_signature():
    sources = [p for p in WEB.iterdir() if p.suffix in {".html", ".ts", ".js", ".json"}]
    sources += [p for p in (WEB / "src").rglob("*") if p.name not in {".DS_Store", "desktop.ini", "Thumbs.db"}]
    assets = [p for p in DIST.rglob("*") if p.name not in {MARKER, ".DS_Store", "desktop.ini", "Thumbs.db"}]
    return signature(sources + assets)


def built():
    marker = DIST / MARKER
    return ((DIST / "index.html").is_file() and (DIST / "assets").is_dir()
            and marker.is_file() and marker.read_bytes() == web_signature().encode("ascii"))


def prepare():
    if sys.version_info < (3, 9):
        raise SystemExit("Install Python 3.11 or 3.12 and try again.")
    if not PY.is_file():
        print("Creating an isolated Python environment ...", flush=True)
        venv.EnvBuilder(with_pip=True).create(ENV)
    requirements = ROOT / "backend" / "requirements.txt"
    marker = ENV / ".desk-python"
    stamp = signature([requirements])
    if not marker.is_file() or marker.read_bytes() != stamp.encode("ascii"):
        subprocess.check_call([str(PY), "-m", "pip", "install", "-r", str(requirements)], cwd=ROOT)
        subprocess.check_call([str(PY), "-m", "pip", "check"], cwd=ROOT)
        marker.write_text(stamp, encoding="ascii")
    if not built():
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        node = shutil.which("node")
        if not npm or not node:
            raise SystemExit("Install Node.js 20+ with npm, or use the release ZIP with its built web interface.")
        version = subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"], text=True)
        if int(version.strip()) < 20:
            raise SystemExit("Install Node.js 20 or newer and try again.")
        subprocess.check_call([npm, "ci", "--no-audit", "--no-fund"], cwd=WEB)
        subprocess.check_call([npm, "run", "build"], cwd=WEB)
        (DIST / MARKER).write_text(web_signature(), encoding="ascii")
    if not built():
        raise SystemExit("The web application is incomplete. Please rebuild it.")


def run():
    parser = argparse.ArgumentParser(description="Install and run Open Sales Desk on this computer.")
    parser.add_argument("--port", type=int, default=5190)
    parser.add_argument("--no-browser", action="store_true", help="Start without opening a browser")
    parser.add_argument("--check", action="store_true", help="Install and check only. No server or database.")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Use a port from 1024 to 65535.")
    prepare()
    if args.check:
        subprocess.check_call([str(PY), "-B", "-c",
                               "import fastapi, uvicorn, sqlalchemy, multipart, openpyxl, pypdf, docx, httpx"],
                              cwd=ROOT)
        print("Open Sales Desk: Python dependencies and web build are ready.")
        return 0
    command = [str(PY), "-B", "-X", "utf8", str(ROOT / "run.py"), "--port", str(args.port)]
    if not args.no_browser:
        command.append("--open")
    return subprocess.call(command, cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(run())
