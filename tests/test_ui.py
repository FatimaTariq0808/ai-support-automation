"""The support console is served by the API itself."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


def test_root_redirects_to_ui() -> None:
    response = TestClient(app).get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/ui/"


def test_ui_assets_are_served() -> None:
    client = TestClient(app)
    assert "Nimbus Support Console" in client.get("/ui/").text
    assert client.get("/ui/app.js").status_code == 200
    assert client.get("/ui/styles.css").status_code == 200
    assert "Help Center" in client.get("/ui/support.html").text
    for asset in ["common.js", "support.js", "portal.css"]:
        assert client.get(f"/ui/{asset}").status_code == 200


def test_ui_never_renders_untrusted_text_as_html() -> None:
    """Customer text must go through textContent, never innerHTML (XSS)."""
    for script in STATIC.glob("*.js"):
        js = script.read_text()
        assert "innerHTML" not in js, script.name
        assert "insertAdjacentHTML" not in js, script.name
    for page in STATIC.glob("*.html"):
        assert not re.search(r"\son[a-z]+\s*=", page.read_text()), page.name  # no inline handlers


def test_help_shortcut_points_to_customer_page() -> None:
    response = TestClient(app).get("/help", follow_redirects=False)
    assert response.headers["location"] == "/ui/support.html"
