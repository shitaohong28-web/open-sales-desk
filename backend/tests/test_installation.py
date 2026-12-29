"""First run, intake, evidence and authorization on a new isolated workspace."""
import os
from pathlib import Path
import secrets
import subprocess
import sys


def test_new_installation(tmp_path):
    root = Path(__file__).resolve().parents[2]
    env = dict(os.environ)
    env.update(SALES_SETUP_LOCK="0", SALES_AI_ENABLED="0", SALES_DEMO="0",
               OPENAI_API_KEY="",MOCK_AI="true",MOCK_EMBEDDING="true")
    subprocess.run([sys.executable, "-B", "-X", "utf8", __file__, str(tmp_path)],
                   cwd=root,env=env,check=True,timeout=180)


def check(folder: Path):
    from fastapi.testclient import TestClient
    from run import create_app
    web = folder / "test-web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<html></html>")
    app = create_app(5190, directory=folder/"store", web=web)
    url = "http://127.0.0.1:5190"
    profile = {"workspace_name":"Example Studio", "username":"owner",
               "password":secrets.token_urlsafe(24),"email":"owner@example.test"}
    def ok(response):
        assert 200 <= response.status_code < 300, (response.request.url.path,response.status_code, response.text[:240])
        return response.json()
    with TestClient(app,base_url=url) as c:
        health = ok(c.get("/api/health"))
        assert health["integrity_check"] == "ok"
        assert health["ai_mode"] == "mock" and health["embedding_mode"] == "local"
        assert c.get("/api/health",headers={"Origin":"https://example.test"}).status_code == 403
        assert ok(c.get("/api/auth/status"))["bootstrap_required"]
        assert c.get("/api/inquiries").status_code == 401
        session=ok(c.post("/api/auth/bootstrap",json=profile))
        assert c.post("/api/auth/bootstrap",json=profile).status_code == 409
        c.headers.update({"Authorization":"Bearer "+session["access_token"]})
        assert ok(c.get("/api/workspace/profile"))["name"]=="Example Studio"
        assert ok(c.put("/api/workspace/profile",json={"name":"North Studio"}))["name"]=="North Studio"
        day=ok(c.get("/api/workspace/today"))
        assert day["products"]==day["customers"]==day["inquiries"]==0
        assert day["mode"]["ai"]=="mock"
        person={"username":"newuser","password":secrets.token_urlsafe(20),
                "display_name":"Sales User","email":"sales@example.test","role":"SALES"}
        ok(c.post("/api/users",json=person))
        member=ok(c.post("/api/auth/login",data={"username":person["username"],"password":person["password"]}))
        limited={"Authorization":"Bearer "+member["access_token"]}
        assert c.put("/api/workspace/profile",json={"name":"Not allowed"},headers=limited).status_code==403
        base="/api/workspace/directory/"
        sheets={
           "customers":"company_name,contact_name,email,country\nAcme,A User,buyer@example.test,Canada",
           "products":"product_name,model_number,description,category\nField Desk,FB-42,Folds into a case,Workspaces\nDesk Mini,FB-4,Small format,Workspaces",
        }
        for kind,csv in sheets.items():
            files={"file":("sheet.csv",csv.encode("utf-8-sig"),"text/csv")}
            preview=ok(c.post(base+kind+"/preview",files=files))
            assert preview["valid"]==(2 if kind=="products" else 1), preview["rows"]
            confirm=ok(c.post(base+kind+"/confirm",files=files,data={"preview_token":preview["preview_token"]}))
            assert confirm["skipped"]==0
        buyer=ok(c.get("/api/customers"))[0]
        assert buyer["last_contact_at"] == ""
        assert not ok(c.get("/api/customers",headers=limited))
        text="Quote 500 sets of FB-42 for a studio. Does it fold into a case?"
        inquiry=ok(c.post("/api/inquiries",json={"source":"manual","content":text,"customer_id":buyer["id"]}))
        assert ok(c.get("/api/customers"))[0]["last_contact_at"]
        assert len(ok(c.get("/api/inquiries?source=manual")))==1
        assert not ok(c.get("/api/inquiries?source=email"))
        rows=ok(c.post("/api/products/match",json={"inquiry_id":inquiry["id"],"requirement_text":text}))
        assert rows[0]["model_number"]=="FB-42" and rows[0]["match_score"]==100
        assert not any(r["model_number"]=="FB-4" and r["match_score"]==100 for r in rows)
        search_path="/api/workspace/knowledge/search"
        document=ok(c.post("/api/knowledge/upload",files={"file":(
            "field-guide.txt",b"Field Desk FB-42 folds into a case. Put it on a flat surface before use.","text/plain")}))
        assert not document["is_active"]
        did=document["id"]
        doc_url=f"/api/knowledge/documents/{did}"
        assert c.get("/api/knowledge/documents",headers=limited).status_code==403
        assert c.get(doc_url+"/chunks",headers=limited).status_code==403
        assert not ok(c.post(search_path,json={"query":"FB-42"},headers=limited))["results"]
        ok(c.patch(doc_url,json={"is_active":True}))
        assert ok(c.post(search_path,json={"query":"FB-42"},headers=limited))["results"]
        draft=ok(c.post("/api/reply/generate",json={
            "inquiry_id":inquiry["id"],"inquiry_text":text,"matched_products":rows}))
        assert draft["reply_id"] and draft["knowledge_sources"]
        validation={"subject":draft["subject"],"body":draft["body"],"knowledge_sources":draft["knowledge_sources"]}
        ok(c.post("/api/replies/validate",json=validation))
        ok(c.patch(doc_url,json={"is_active":False}))
        assert c.post("/api/replies/validate",json=validation).status_code==409
        assert not ok(c.post(search_path,json={"query":"FB-42"}))["results"]
        assert c.get("/api/inquiries/"+str(inquiry["id"]),headers=limited).status_code in (403,404)
        for fmt in ("DESCRIPTION","SELLING_POINTS","EMAIL","WHATSAPP","SEO","BROCHURE"):
            ad=ok(c.post("/api/workspace/marketing/generate",json={"product_id":rows[0]["product_id"],
                      "language":"en","expected_version":0,"content_type":fmt}))
            assert "FB-42" in ad["title"]+" "+ad["content"] and ad["source_references"]
    with TestClient(app,base_url=url) as restarted:
        assert not ok(restarted.get("/api/auth/status"))["bootstrap_required"]
        assert ok(restarted.get("/api/auth/status"))["workspace_name"]=="North Studio"
        token=ok(restarted.post("/api/auth/login",data={"username":"owner","password":profile["password"]}))
        restarted.headers.update({"Authorization":"Bearer "+token["access_token"]})
        assert len(ok(restarted.get("/api/inquiries")))==1
        assert len(ok(restarted.get("/api/products")))==2
        legacy = "/api/inquiries/analyze"
        assert restarted.post(legacy, data={"content":"  "}).status_code == 422
        assert restarted.post(legacy, files={"file":("brief.txt",b"unused","text/plain")}).status_code == 422
        assert len(ok(restarted.get("/api/inquiries"))) == 1
        response = ok(restarted.post(legacy, data={"content":"Please quote 37 pieces of FB-42."}))
        assert "37" in " ".join(response["key_requirements"])
        assert "certification" not in response["suggested_reply"] and response["confidence"] == 0
        assert len(ok(restarted.get("/api/inquiries"))) == 2
        assert ok(restarted.get("/api/health"))["integrity_check"]=="ok"
    from app.database import engine
    engine.dispose()


if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    check(Path(sys.argv[1]))
