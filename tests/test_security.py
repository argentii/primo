"""Primo has no login, so it must only answer its own page on this computer."""

import importlib
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def client(monkeypatch=None, hosts="", code="", base="http://localhost"):
    if monkeypatch is not None:
        monkeypatch.setenv("PRIMO_HOSTS", hosts)
        monkeypatch.setenv("PRIMO_ACCESS_CODE", code)
    import labelapp.app as appmod
    appmod = importlib.reload(appmod)  # the guard reads its settings when the app is built
    return TestClient(appmod.app, base_url=base)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("PRIMO_HOSTS", raising=False)
    monkeypatch.delenv("PRIMO_ACCESS_CODE", raising=False)


def test_only_answers_on_localhost():
    for base in ("http://localhost:8000", "http://127.0.0.1:8000", "http://[::1]:8000"):
        assert client(base=base).get("/api/options").status_code == 200, base
    # DNS rebinding: a hostile domain pointed at this computer
    r = client(base="http://attacker.example:8000").get("/api/presets")
    assert r.status_code == 421 and "localhost" in r.text


def test_actions_from_other_sites_are_refused():
    c = client()
    body = {"target": "127.0.0.1:9"}
    assert c.post("/api/check", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/check", json=body, headers={"Origin": "null"}).status_code == 403
    assert c.post("/api/check", json=body, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    # a plain cross-site form upload, which browsers send without asking first
    r = c.post("/api/extract", files={"file": ("x.pdf", b"%PDF-1.4", "application/pdf")},
               headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    # Primo's own page, and tools like curl that send neither header
    assert c.post("/api/check", json=body, headers={"Origin": "http://localhost"}).status_code == 200
    assert c.post("/api/check", json=body, headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
    assert c.post("/api/check", json=body).status_code == 200


def test_security_headers_and_no_api_pages():
    c = client()
    for path in ("/", "/static/app.js", "/api/options"):
        h = c.get(path).headers
        assert "frame-ancestors 'none'" in h["content-security-policy"], path
        assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff"
        assert h["referrer-policy"] == "no-referrer"
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert c.get(path).status_code == 404, path


def test_access_code_when_open_to_the_network(monkeypatch):
    c = client(monkeypatch, hosts="*", code="s3cret", base="http://192.168.1.20:8000")
    assert c.get("/api/options").status_code == 401
    assert c.get("/api/options?code=wrong").status_code == 401
    r = c.get("/?code=s3cret", follow_redirects=False)
    assert r.status_code == 303 and "primo_access=s3cret" in r.headers["set-cookie"]
    assert "HttpOnly" in r.headers["set-cookie"] and "SameSite=Strict" in r.headers["set-cookie"]
    c.cookies.set("primo_access", "s3cret")
    assert c.get("/api/options").status_code == 200


def test_oversized_requests_are_capped():
    c = client()
    # numbers are clamped, not trusted
    r = c.post("/api/quick/preview", json={"text": "AB", "settings": {
        "font_size_pt": 100000, "min_length_mm": 1e9, "padding_mm": 1e9, "rotate": "none",
        "label_type": "general", "repeat": 1}})
    assert r.status_code == 200
    assert r.json()["length_mm"] <= 2 * 1000 + 2 * 127 + 10
    # too many cables, over-long text, too many presets
    cables = [{"label": f"A{i}.X-B{i}.Y"} for i in range(2001)]
    assert c.post("/api/plan", json={"cables": cables}).status_code == 422
    assert c.post("/api/plan", json={"cables": [{"label": "A.X-B.Y", "src": "S" * 500}]}).status_code == 422
    cfg = json.loads((ROOT / "presets.default.json").read_text())
    cfg["presets"] = [{"id": f"p{i}", "name": f"P{i}", "match": [], "overrides": {}} for i in range(51)]
    assert c.put("/api/presets", json=cfg).status_code == 400
