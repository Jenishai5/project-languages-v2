from fastapi.testclient import TestClient

from langapp.api.production import create_app
from langapp.config import Settings


def make_site(tmp_path):
    (tmp_path / "index.html").write_text("<div id=root></div>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path.parent / "secret.txt").write_text("nope")
    return TestClient(create_app(tmp_path))


def test_api_is_served_under_api(tmp_path):
    response = make_site(tmp_path).get("/api/agents/usage")
    assert response.status_code in (401, 503)


def test_files_and_react_routes_are_served(tmp_path):
    client = make_site(tmp_path)
    assert client.get("/").text == "<div id=root></div>"
    assert client.get("/dashboard").text == "<div id=root></div>"
    assert client.get("/lessons/3").text == "<div id=root></div>"
    assert client.get("/assets/app.js").text == "console.log(1)"


def test_missing_files_and_paths_outside_the_folder_are_404(tmp_path):
    client = make_site(tmp_path)
    assert client.get("/assets/missing.js").status_code == 404
    assert client.get("/..%2Fsecret.txt").status_code == 404


def test_railway_database_url_gets_the_psycopg_driver():
    settings = Settings(database_url="postgresql://u:p@host:5432/railway", test_database_url="postgres://u:p@h/db")
    assert settings.database_url == "postgresql+psycopg://u:p@host:5432/railway"
    assert settings.test_database_url == "postgresql+psycopg://u:p@h/db"
    assert Settings(database_url="postgresql+psycopg://x@h/d").database_url == "postgresql+psycopg://x@h/d"
