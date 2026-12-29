"""Local directory intake. Only a confirmed, unchanged preview can insert rows."""

import csv
import hashlib
import hmac
import json
import time
from io import BytesIO, StringIO
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_to_tuple
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from .audit import record_audit
from .auth import require_role
from .auth.jwt import get_jwt_secret
from .database import get_db
from .models import Customer, Product, User
from .schemas import ProductCreate
from .security.file_security import FileSecurityError, calculate_file_hash, inspect_file

router = APIRouter(prefix="/api/workspace/directory")
Kind = Literal["customers", "products"]
admin = require_role("ADMIN")
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 1000
MAX_COLUMNS = 24
MAX_UNPACKED = 8 * 1024 * 1024
CUSTOMER_FIELDS = {
    "company_name": "公司名称", "contact_name": "联系人", "email": "邮箱",
    "country": "国家", "status": "状态",
}
PRODUCT_FIELDS = {
    "product_name": "产品名称", "model_number": "型号", "category": "分类",
    "material": "材质", "size": "尺寸", "surface_finish": "表面处理",
    "moq": "起订量", "packaging": "包装", "oem_odm": "OEM/ODM",
    "description": "描述", "keywords": "关键词", "image_url": "图片地址",
}
REQUIRED = {
    "customers": ("company_name", "contact_name", "email", "country"),
    "products": ("product_name", "model_number"),
}
DUPLICATE = "该行标识重复，无法新增"


class CustomerCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    company_name: str = Field(min_length=1, max_length=150)
    contact_name: str = Field(min_length=1, max_length=100)
    email: str = Field(max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    country: str = Field(min_length=1, max_length=80)
    status: str = Field(default="ACTIVE", min_length=1, max_length=30)


def normalize(value):
    return value.strip().casefold()


def lock(db):
    connection = db.connection()
    if connection.dialect.name == "sqlite" and not connection.connection.driver_connection.in_transaction:
        try:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        except OperationalError as exc:
            db.rollback()
            raise HTTPException(409, "数据正在更新，请重新预览") from exc


def existing_keys(db, kind):
    if kind == "customers":
        return {normalize(email) for email in db.scalars(select(Customer.email))}
    return {
        normalize(value) for row in db.execute(select(Product.model_number, Product.sku))
        for value in row if value
    }


def commit(db):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "数据已变化，请核对后重试") from exc


@router.post("/products", status_code=201)
def create_product(
    payload: ProductCreate, user: User = Depends(admin), db: Session = Depends(get_db),
):
    data = {key: value.strip() for key, value in payload.model_dump().items()}
    if not data["model_number"] or not data["product_name"]:
        raise HTTPException(422, "请填写产品名称和型号")
    lock(db)
    if normalize(data["model_number"]) in existing_keys(db, "products"):
        raise HTTPException(409, DUPLICATE)
    item = Product(**data, sku=data["model_number"], name=data["product_name"])
    db.add(item)
    db.flush()
    item_id = item.id
    record_audit(db, user, "PRODUCT_CREATE", "PRODUCT", item_id)
    commit(db)
    return {"id": item_id}


@router.post("/customers", status_code=201)
def create_customer(
    payload: CustomerCreate, user: User = Depends(require_role("ADMIN", "SALES_MANAGER")),
    db: Session = Depends(get_db),
):
    lock(db)
    email = normalize(payload.email)
    if email in existing_keys(db, "customers"):
        raise HTTPException(409, DUPLICATE)
    customer = Customer(**payload.model_dump(exclude={"email"}), email=email)
    db.add(customer)
    db.flush()
    customer_id = customer.id
    record_audit(db, user, "CUSTOMER_CREATE", "CUSTOMER", customer_id)
    commit(db)
    return {"id": customer_id}


def inspect_package(data):
    """Check the whole archive, including hidden sheets, before loading any cells."""
    with ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 100 or sum(e.file_size for e in entries) > MAX_UNPACKED:
            raise HTTPException(413, "工作簿解压后过大")
        names = set()
        for entry in entries:
            name = entry.filename
            if (
                name in names or entry.flag_bits & 1 or "\\" in name
                or name.startswith("/") or ".." in name.split("/")
                or name.lower().endswith(".bin") or name.startswith("xl/externalLinks/")
            ):
                raise HTTPException(422, "工作簿结构不受支持")
            names.add(name)
            if entry.is_dir():
                continue
            if not name.lower().endswith((".xml", ".rels")):
                raise HTTPException(422, "请移除图片或嵌入文件")
            raw = archive.read(entry)
            if b"\0" in raw or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                raise HTTPException(422, "工作簿含不安全的 XML")
            for _, element in ElementTree.iterparse(BytesIO(raw), events=("end",)):
                tag = element.tag.rsplit("}", 1)[-1]
                if tag == "f":
                    raise HTTPException(422, "请将公式转换为纯文本后重新上传")
                if element.get("TargetMode", "").lower() == "external":
                    raise HTTPException(422, "请移除工作簿外部链接")
                if tag == "row" and int(element.get("r", "1")) > MAX_ROWS + 1:
                    raise HTTPException(413, "工作表行数超过上限")
                if tag == "c" and element.get("r"):
                    row, col = coordinate_to_tuple(element.get("r"))
                    if row > MAX_ROWS + 1 or col > MAX_COLUMNS:
                        raise HTTPException(413, "表格超过行列上限")
                element.clear()


def read_rows(file):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "文件不能超过 2 MB")
    extension = Path(file.filename or "").suffix.lower()
    try:
        if extension == ".csv":
            inspect_file("data.txt", data, max_size=MAX_BYTES)
            rows = []
            for row in csv.reader(StringIO(data.decode("utf-8-sig"), newline=""), strict=True):
                if len(rows) > MAX_ROWS or len(row) > MAX_COLUMNS:
                    raise HTTPException(413, "最多支持 1000 条记录和 24 列")
                rows.append(row)
        elif extension == ".xlsx":
            inspect_file(file.filename, data, max_size=MAX_BYTES)
            inspect_package(data)
            workbook = load_workbook(BytesIO(data), read_only=True, keep_links=False)
            try:
                if len(workbook.sheetnames) != 1:
                    raise HTTPException(422, "请只保留一张工作表")
                sheet = workbook.worksheets[0]
                if (sheet.max_column or 0) > MAX_COLUMNS or (sheet.max_row or 0) > MAX_ROWS + 1:
                    raise HTTPException(413, "表格超过行列上限")
                sheet.reset_dimensions()
                rows = list(sheet.iter_rows(max_col=MAX_COLUMNS, values_only=True))
            finally:
                workbook.close()
        else:
            raise HTTPException(415, "仅支持 UTF-8 CSV 和 XLSX")
    except FileSecurityError as exc:
        raise HTTPException(exc.status_code, "文件为空、编码错误或格式不匹配") from exc
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, OSError, RuntimeError,
            BadZipFile, ElementTree.ParseError, InvalidFileException, csv.Error, AttributeError,
            NotImplementedError, EOFError) as exc:
        raise HTTPException(422, "表格解析失败，请检查格式或重新保存") from exc
    if len(rows) > MAX_ROWS + 1 or any(len(row) > MAX_COLUMNS for row in rows):
        raise HTTPException(413, "最多支持 1000 条记录和 24 列")
    if not rows:
        raise HTTPException(422, "表格为空")
    return rows, calculate_file_hash(data)


def columns(kind, header):
    fields = CUSTOMER_FIELDS if kind == "customers" else PRODUCT_FIELDS
    aliases = {normalize(label): key for key, label in fields.items()}
    aliases.update({key: key for key in fields})
    aliases.update({
        "公司": "company_name", "客户名称": "company_name", "电子邮箱": "email",
        "邮件地址": "email", "国家/地区": "country", "产品型号": "model_number",
        "产品分类": "category", "最小起订量": "moq",
    })
    columns = []
    for raw in header:
        label = normalize(str(raw or "")).replace(" ", "_")
        key = aliases.get(label)
        if label and (key not in fields or key in columns):
            raise HTTPException(422, "存在未知或重复列名，请使用空白模板")
        columns.append(key)
    missing = [fields[key] for key in REQUIRED[kind] if key not in columns]
    if missing:
        raise HTTPException(422, "缺少必要列：" + "、".join(missing))
    return columns


def validate_record(kind, keys, row):
    values = [str(value).strip() if value is not None else "" for value in row]
    if any(value.startswith(("=", "+", "-", "@")) for value in values):
        return {}, "请移除公式或公式前缀"
    if any(value and (i >= len(keys) or not keys[i]) for i, value in enumerate(values)):
        return {}, "存在未命名列"
    data = {key: value for key, value in zip(keys, values) if key and value}
    if any(len(value) > 4000 for value in data.values()):
        return data, "单个字段不能超过 4000 字符"
    fields = CUSTOMER_FIELDS if kind == "customers" else PRODUCT_FIELDS
    try:
        if kind == "customers":
            customer = CustomerCreate(**data)
            return customer.model_dump() | {"email": normalize(customer.email)}, ""
        product = ProductCreate(**data)
        return product.model_dump(), ""
    except ValidationError as exc:
        labels = [fields[error["loc"][0]] for error in exc.errors()]
        return data, "请检查" + "、".join(labels)


def preview_data(db, kind, rows):
    keys = columns(kind, rows[0])
    seen = existing_keys(db, kind)
    records = []
    for index, row in enumerate(rows[1:], 2):
        if not any(value is not None and str(value).strip() for value in row):
            continue
        data, error = validate_record(kind, keys, row)
        if not error:
            key = normalize(data["email" if kind == "customers" else "model_number"])
            if key in seen:
                error = DUPLICATE
            seen.add(key)
        records.append({"row": index, "data": data, "error": error})
    if not records:
        raise HTTPException(422, "表格中没有可检查的记录")
    return records


def sign(user, kind, digest, records, expires):
    message = json.dumps(["directory", user.id, user.token_version, kind, digest, records, expires], sort_keys=True)
    return hmac.new(get_jwt_secret().encode(), message.encode(), hashlib.sha256).hexdigest()


@router.post("/{kind}/preview")
def preview(kind: Kind, file: UploadFile = File(...), user: User = Depends(admin), db: Session = Depends(get_db)):
    rows, digest = read_rows(file)
    records = preview_data(db, kind, rows)
    expires = int(time.time()) + 900
    return {
        "rows": records, "valid": sum(not row["error"] for row in records),
        "preview_token": f"{expires}.{sign(user, kind, digest, records, expires)}",
    }


@router.post("/{kind}/confirm")
def confirm(
    kind: Kind, file: UploadFile = File(...), preview_token: str = Form(...),
    user: User = Depends(admin), db: Session = Depends(get_db),
):
    rows, digest = read_rows(file)
    lock(db)
    records = preview_data(db, kind, rows)
    expiry, _, signature = preview_token.partition(".")
    if (
        len(expiry) != 10 or not expiry.isascii() or not expiry.isdigit()
        or int(expiry) < time.time() or not signature.isascii()
        or not hmac.compare_digest(signature, sign(user, kind, digest, records, int(expiry)))
    ):
        raise HTTPException(409, "文件、预览或现有记录已变化，请重新预览")
    valid = [row for row in records if not row["error"]]
    if not valid:
        raise HTTPException(422, "没有可导入的记录")
    for row in valid:
        data = row["data"]
        if kind == "customers":
            db.add(Customer(**data))
        else:
            db.add(Product(**data, sku=data["model_number"], name=data["product_name"]))
    result = {"imported": len(valid), "skipped": len(records) - len(valid)}
    record_audit(db, user, "DIRECTORY_IMPORT", kind.upper(), after_data={**result, "file_hash": digest})
    commit(db)
    return result
