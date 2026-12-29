"""Use an isolated data directory, never a user's workspace or mailbox."""
from pathlib import Path
import atexit
import os
import secrets
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
folder = tempfile.TemporaryDirectory()
atexit.register(folder.cleanup)
os.environ.update(
    DATABASE_PATH=str(Path(folder.name)/"test.db"),
    STORAGE_ROOT=str(Path(folder.name)/"uploads"),
    MOCK_AI="true",MOCK_EMBEDDING="true",OPENAI_API_KEY="",
    SALES_DEMO="0",SALES_EMPTY_START="1",SALES_BRAND="",SALES_WEBSITE_KEY="",
    JWT_SECRET_KEY=secrets.token_urlsafe(48),
)
for key in ("USER","HOST","PORT","PASSWORD","FOLDER","SYNC_SECONDS","AUTH_ID"):
    os.environ["SALES_IMAP_"+key]=""
