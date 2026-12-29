"""Isolated offline knowledge policy checks."""
import unittest
from unittest.mock import Mock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth.dependencies import ROLE_PERMISSIONS, get_current_user
from app.database import get_db
from app.knowledge import shared
from app.marketing_evidence import approved_rows, evidence
from app.models import KnowledgeChunk, KnowledgeDocument, User
from app.workspace_knowledge import router


class LocalKnowledge(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
        self.addCleanup(engine.dispose)
        for model in (User, KnowledgeDocument, KnowledgeChunk):
            model.__table__.create(engine)
        self.db = Session(engine)
        self.addCleanup(self.db.close)
        for index, flags in enumerate(({}, {"is_active": False}, {"is_deleted": True},
                                       {"processing_status": "UPLOADED"}, {}), 1):
            values = {"processing_status": "PROCESSED", "is_active": True, **flags}
            doc = KnowledgeDocument(name=f"file-{index}", file_type="TXT", content="example", **values)
            doc.chunks.append(KnowledgeChunk(content="example", chunk_index=0, category="faq",
                                             is_active=index != 5))
            self.db.add(doc)
        self.db.commit()
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_db] = lambda: self.db
        app.dependency_overrides[get_current_user] = lambda: Mock(role="SALES")
        self.client = TestClient(app, headers={"Authorization": "Bearer test"})
        self.addCleanup(self.client.close)
        self.root = "/api/workspace/knowledge"

    def test_search_overview_and_filter(self):
        info = self.client.get(self.root + "/overview").json()
        self.assertEqual((info["documents"], info["chunks"], info["statuses"]["approved"]), (4, 1, 1))
        result = self.client.post(self.root + "/search", json={"query": "example"}).json()
        self.assertEqual([item["document_name"] for item in result["results"]], ["file-1"])
        self.assertNotIn("file_path", str(result))
        self.assertEqual(self.client.post(self.root + "/search",
                                          json={"query": "example", "category": "product"}).json()["results"], [])
        self.assertEqual(self.client.post(self.root + "/search", json={"query": " "}).status_code, 422)
        self.assertEqual(self.client.post(self.root + "/search", json={"query": "example", "url": "x"}).status_code, 422)

    def test_permissions(self):
        for permission, endpoint in (("knowledge.read", "overview"), ("knowledge.search", "search")):
            with patch.dict(ROLE_PERMISSIONS, {"SALES": ROLE_PERMISSIONS["SALES"] - {permission}}):
                path = self.root + "/" + endpoint
                response = self.client.get(path) if endpoint == "overview" else self.client.post(
                    path, json={"query": "example"})
                self.assertEqual(response.status_code, 403)

    def test_citations_must_still_match(self):
        sources = [{"document_name": "file-1", "content": "example", "chunk_id": 1,
                    "category": "faq", "importance": "LOW"}]
        self.assertIs(shared.validate_sources(self.db, sources), sources)
        for changes in ({"chunk_id": 2}, {"chunk_id": 3}, {"chunk_id": 4}, {"chunk_id": 5},
                        {"content": "changed"}, {"provenance": {"remote": True}}):
            with self.assertRaises(HTTPException) as error:
                shared.validate_sources(self.db, [{**sources[0], **changes}])
            self.assertEqual(error.exception.status_code, 409)
        self.db.get(KnowledgeDocument, 1).is_active = False
        self.db.commit()
        with self.assertRaises(HTTPException):
            shared.validate_sources(self.db, sources)
        self.assertFalse(self.client.post(self.root + "/search", json={"query": "example"}).json()["results"])

    def test_no_external_sources_or_automatic_marketing_claims(self):
        self.assertFalse(shared.enabled())
        self.assertEqual(approved_rows(""), [])
        self.assertEqual(evidence([{"status": "approved"}], "", "zh"), {})
