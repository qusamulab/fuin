import re
from html.parser import HTMLParser
from urllib.parse import urljoin


def test_ui_accessible(public_client):
    resp = public_client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_ui_assets_and_module_imports_are_served_without_auth(public_client):
    class Assets(HTMLParser):
        urls: list[str]

        def __init__(self):
            super().__init__()
            self.urls = []

        def handle_starttag(self, tag, attrs):
            attributes = dict(attrs)
            if tag == "script" and attributes.get("src"):
                self.urls.append(attributes["src"])
            if tag == "link" and attributes.get("rel") == "stylesheet":
                self.urls.append(attributes["href"])

    assets = Assets()
    assets.feed(public_client.get("/").text)
    assert assets.urls
    pending = list(assets.urls)
    visited = set()
    while pending:
        url = pending.pop()
        if url in visited:
            continue
        visited.add(url)
        response = public_client.get(url)
        assert response.status_code == 200, url
        if url.endswith(".js"):
            assert "javascript" in response.headers["content-type"]
            imports = re.findall(r'from\s+"([^"]+)"', response.text)
            pending.extend(urljoin(url, module) for module in imports)
        elif url.endswith(".css"):
            assert "text/css" in response.headers["content-type"]


def test_health_needs_no_auth(public_client):
    resp = public_client.get("/health")

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
