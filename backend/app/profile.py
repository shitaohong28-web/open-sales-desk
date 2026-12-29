"""One workspace per installation. Authentication remains role scoped."""
import hmac
import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String
from sqlalchemy.orm import Mapped, Session, mapped_column

from .audit import record_audit
from .auth import get_current_user, require_role
from .database import Base, get_db
from .models import User

router = APIRouter(prefix="/api/workspace", tags=["workspace"])
_owner_code = ""
_owner_file: Optional[Path] = None


class WorkspaceProfile(Base):
    __tablename__ = "workspace_profile"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))


def protect_first_run(path: Path):
    global _owner_code, _owner_file
    value = path.read_text(encoding="ascii").strip()
    if len(value) < 32 or len(value) > 120:
        raise RuntimeError("Setup key is missing or invalid")
    _owner_code, _owner_file = value, path


def owner_required() -> bool:
    return bool(_owner_code)


def verify_owner(value: str):
    if _owner_code and not hmac.compare_digest(_owner_code.encode(), value.encode()):
        raise HTTPException(403, "请用本机的启动入口打开首次设置。")


def finish_setup():
    global _owner_code
    if _owner_code:
        _owner_code = ""
        try:
            if _owner_file:
                _owner_file.unlink(missing_ok=True)
        except OSError:
            pass


def locked_name() -> str:
    return os.getenv("SALES_BRAND", "").strip()[:60]


def display_name(db: Session) -> str:
    if locked_name():
        return locked_name()
    row = db.get(WorkspaceProfile, 1)
    return row.name if row else "Open Sales Desk"


def update_name(db: Session, value: str):
    name = " ".join(value.split())
    if not name or not name.isprintable() or len(name) > 60:
        raise HTTPException(422, "请填写 1 至 60 字的工作区名称。")
    row = db.get(WorkspaceProfile, 1)
    if not row:
        row = WorkspaceProfile(id=1, name=name)
        db.add(row)
    else:
        row.name = name
    db.flush()


class Rename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)


@router.get("/profile")
def get_profile(actor: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"name": display_name(db), "editable": not locked_name() and actor.role == "ADMIN"}


@router.put("/profile")
def rename(body: Rename, actor: User = Depends(require_role("ADMIN")), db: Session = Depends(get_db)):
    if locked_name():
        raise HTTPException(403, "此版本的品牌名称由本机配置管理。")
    update_name(db, body.name)
    record_audit(db, actor, "WORKSPACE_RENAME", "WORKSPACE", 1)
    db.commit()
    return get_profile(actor, db)
