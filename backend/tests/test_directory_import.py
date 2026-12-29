from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.auth.jwt import create_access_token
from app.database import Base, get_db
from app.directory_import import router
from app.models import AuditLog, Customer, Product
from tests.auth_helpers import seed_test_user

BASE = "/api/workspace/directory"
CUSTOMER = {
    "company_name": "测试公司", "contact_name": "测试联系人",
    "email": "customer@example.test", "country": "测试地区",
}


@pytest.fixture(scope="module")
def directory(tmp_path_factory):
    path = tmp_path_factory.mktemp("directory") / "test.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine)
    app = FastAPI()
    app.include_router(router)

    def session():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = session
    clients = {}
    for role in ("ADMIN", "SALES_MANAGER", "SALES"):
        user_id = seed_test_user(sessions, role, role)
        clients[role] = TestClient(app, headers={"Authorization": "Bearer " + create_access_token(user_id, 0)})
    yield clients, sessions
    for client in clients.values():
        client.close()
    engine.dispose()


def upload(client, kind, file, token=None):
    action = "confirm" if token else "preview"
    return client.post(
        f"{BASE}/{kind}/{action}", files={"file": file},
        data={"preview_token": token} if token else None,
    )


def workbook(*rows):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    stream = BytesIO()
    book.save(stream)
    book.close()
    return "data.xlsx", stream.getvalue()


def test_permissions_and_manual_create(directory):
    clients, sessions = directory
    sales, manager = clients["SALES"], clients["SALES_MANAGER"]
    assert TestClient(sales.app).post(BASE + "/customers", json=CUSTOMER).status_code == 401
    assert sales.post(BASE + "/customers", json=CUSTOMER).status_code == 403
    assert manager.post(BASE + "/customers", json=CUSTOMER).status_code == 201
    assert manager.post(BASE + "/customers", json=dict(CUSTOMER, email=CUSTOMER["email"].upper())).status_code == 409
    for client in (manager, sales):
        assert upload(client, "customers", ("data.csv", b"email")).status_code == 403
        assert client.post(BASE + "/products", json={"product_name": "测试", "model_number": "test"}).status_code == 403
    with sessions() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "CUSTOMER_CREATE")).user_id


def test_csv_preview_confirmation_and_replay(directory):
    clients, sessions = directory
    admin = clients["ADMIN"]
    file = ("data.csv", (
        "\ufeff公司名称,联系人,邮箱,国家\n"
        "测试,联系人,new@example.test,地区\n"
        "测试,联系人,NEW@example.test,地区\n"
        "测试,联系人,invalid,地区\n"
        "测试,联系人,customer@example.test,地区\n"
        "=1+2,联系人,other@example.test,地区\n"
    ).encode())
    preview = upload(admin, "customers", file).json()
    assert preview["valid"] == 1
    assert [r["row"] for r in preview["rows"]] == [2, 3, 4, 5, 6]
    assert all(row["error"] for row in preview["rows"][1:])
    with sessions() as db:
        assert not db.scalar(select(Customer).where(Customer.email == "new@example.test"))
    token = preview["preview_token"]
    assert upload(admin, "customers", (file[0], file[1] + b"\n"), token).status_code == 409
    assert upload(admin, "customers", file, token).json() == {"imported": 1, "skipped": 4}
    assert upload(admin, "customers", file, token).status_code == 409
    with sessions() as db:
        assert db.scalar(select(Customer).where(Customer.email == "new@example.test"))
        log = db.scalar(select(AuditLog).where(AuditLog.action == "DIRECTORY_IMPORT"))
        assert "example.test" not in log.after_data


def test_excel_and_concurrent_duplicate(directory):
    clients, sessions = directory
    admin = clients["ADMIN"]
    file = workbook(["Product Name", "Model Number", "材质"], ["测试", "test-row", "测试材质"])
    preview = upload(admin, "products", file).json()
    assert preview["valid"] == 1
    assert upload(admin, "products", file, preview["preview_token"]).status_code == 200
    manual = {"product_name": "其他", "model_number": "TEST-ROW"}
    assert admin.post(BASE + "/products", json=manual).status_code == 409
    with sessions() as db:
        product = db.scalar(select(Product).where(Product.model_number == "test-row"))
        assert product.name == "测试" and product.sku == "test-row"
    file = workbook(["产品名称", "型号"], ["测试", "test-next"])
    preview = upload(admin, "products", file).json()
    assert admin.post(BASE + "/products", json=dict(manual, model_number="TEST-NEXT")).status_code == 201
    assert upload(admin, "products", file, preview["preview_token"]).status_code == 409


def test_unsafe_files(directory):
    client = directory[0]["ADMIN"]
    assert upload(client, "products", workbook(["产品名称", "型号"], ["=1+1", "test"])).status_code == 422
    assert upload(client, "products", workbook(["产品名称", "型号"], ["测试", "test"] + [""] * 23)).status_code == 413
    assert upload(client, "products", ("data.csv", b"\xff\xfe")).status_code == 415
    assert upload(client, "products", ("data.csv", b"x" * (2 * 1024 * 1024 + 1))).status_code == 413
    body = BytesIO()
    with ZipFile(body, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<root/>")
        archive.writestr("xl/workbook.xml", " " * (8 * 1024 * 1024))
    assert upload(client, "products", ("data.xlsx", body.getvalue())).status_code == 413
