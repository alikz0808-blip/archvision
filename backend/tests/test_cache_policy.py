import httpx

from app.config import settings
from app.pipeline import m2_geo


def test_m2_partial_when_one_source_fails_so_it_is_not_cached():
    def handler(req: httpx.Request):
        if "reverse" in str(req.url):
            return httpx.Response(200, json={"display_name": "Алматы"})
        return httpx.Response(429, text="rate limited")

    prev, settings.offline = settings.offline, False
    try:
        with httpx.Client(transport=httpx.MockTransport(handler)) as c:
            out = m2_geo.run(c, 43.2, 76.9)
    finally:
        settings.offline = prev
    assert out.status == "partial"
    assert "429" in out.note


def test_head_requests_answer_like_get(client):
    for path in ("/api/meta", "/", "/examples"):
        got = client.head(path)
        assert got.status_code == 200, path
        assert got.content == b""
