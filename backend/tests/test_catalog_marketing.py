from hashlib import sha256

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, Product, ProductMarketingContent, User
from app.product_marketing import CONTENT_TYPES, draft, generate_marketing_content
from app.workspace_marketing import Edit, Generate, Review, Revision, edit, generate, review, revision, submit


@pytest.fixture
def catalog():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            User(username="author", email="author@example.test", role="SALES_MANAGER"),
            User(username="reviewer", email="reviewer@example.test", role="ADMIN"),
            Product(sku="P-42", model_number="P-42", name="折叠桌", product_name="折叠桌",
                    category="家具", description="桌面可折叠，带独立收纳袋。", material="铝合金"),
            Product(sku="Q-6", model_number="Q-6", name="Other"),
            Product(sku="TABLE", model_number="TABLE", name="Other"),
        ])
        db.commit()
        yield db, db.get(Product, 1), db.get(User, 1), db.get(User, 2)
    engine.dispose()


@pytest.mark.parametrize("language", ["zh", "en"])
def test_drafts_cite_catalog_fields(catalog, language):
    db, product, author, _ = catalog
    if language == "en":
        product.name = product.product_name = "Folding table"
        product.category = "Furniture"
        product.description = "The top folds flat and comes with a separate bag."
    db.commit()
    for kind in CONTENT_TYPES:
        result = generate(Generate(content_type=kind, language=language, expected_version=0,
                                   product_id=product.id), author, db)
        assert result["can_submit"], result
        assert product.description in result["content"] and product.category in result["content"]
        assert product.material not in result["content"]
        refs = {ref["field"]: ref for ref in result["source_references"]}
        assert set(refs) == {"product_name", "model_number", "description", "category"}
        for field, ref in refs.items():
            assert ref["id"] == product.id and ref["version"] == product.updated_at.isoformat()
            assert ref["value"] == getattr(product, field)
            assert ref["source_sha256"] == sha256(ref["value"].encode()).hexdigest()
    legacy = generate_marketing_content(db, product, "DESCRIPTION", language, author.id)
    assert product.description in legacy.content


def test_no_mixed_or_unsupported_copy(catalog):
    _, product, _, _ = catalog
    for language, description in [
        ("en", "桌面可折叠"), ("zh", "Folds flat."), ("zh", "保证当天发货"),
        ("zh", "带有独立收纳袋，价格优惠。"), ("zh", "铝合金支架"), ("zh", "通过认证"),
        ("en", "Made of wood"), ("en", "Guaranteed delivery"), ("en", "Only 5 USD"),
        ("en", "Best quality"), ("en", "Long description " * 30),
    ]:
        product.description = description
        _, text, refs = draft(product, "DESCRIPTION", language, [])
        assert description not in text
        assert not any(r["field"] == "description" for r in refs)
        if language == "en":
            assert product.category not in text


def test_edit_and_other_model_guard(catalog):
    db, product, author, _ = catalog
    result = generate(Generate(content_type="DESCRIPTION", language="zh", expected_version=0,
                               product_id=product.id), author, db)
    revised = edit(result["id"], Edit(title=result["title"], revision=result["revision"],
                                      content="Please contact us about this table."), author, db)
    assert revised["can_submit"]
    assert {r["field"] for r in revised["source_references"]} == {"product_name", "model_number"}
    unsafe = edit(revised["id"], Edit(title=revised["title"], revision=revised["revision"],
                                      content="另有型号 q-6 可选。"), author, db)
    assert not unsafe["can_submit"]
    with pytest.raises(HTTPException) as exc:
        submit(unsafe["id"], Revision(revision=unsafe["revision"]), author, db)
    assert exc.value.status_code == 422


def test_review_and_source_conflicts(catalog):
    db, product, author, reviewer = catalog
    def generate_one(kind):
        return generate(Generate(content_type=kind, language="zh", expected_version=0,
                                 product_id=product.id), author, db)

    first = generate_one("EMAIL")
    approved = submit(first["id"], Revision(revision=first["revision"]), author, db)
    assert review(first["id"], Review(revision=approved["revision"], decision="APPROVED"),
                  reviewer, db)["status"] == "APPROVED"
    second = generate_one("DESCRIPTION")
    pending = submit(second["id"], Revision(revision=second["revision"]), author, db)
    third = generate_one("SEO")
    product.description = "新的产品说明。"
    db.commit()
    with pytest.raises(HTTPException) as exc:
        review(pending["id"], Review(revision=pending["revision"], decision="APPROVED"), reviewer, db)
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException) as exc:
        submit(third["id"], Revision(revision=third["revision"]), author, db)
    assert exc.value.status_code == 409
    record = db.scalar(select(ProductMarketingContent).where(ProductMarketingContent.id == pending["id"]))
    assert record.status == "REVIEWING"
    # Refreshing the browser revision must not refresh the old source snapshot.
    with pytest.raises(HTTPException) as exc:
        review(record.id, Review(revision=revision(record, product), decision="APPROVED"), reviewer, db)
    assert exc.value.status_code == 409
