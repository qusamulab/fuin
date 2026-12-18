from datetime import datetime

import pytest
from sqlalchemy.orm import Session

from fuin.server.database import App
from fuin.server.deps import get_engine


def test_list_apps_requires_auth(public_client):
    assert public_client.get("/apps").status_code == 401


def test_wrong_api_key_is_rejected(public_client):
    resp = public_client.get("/apps", headers={"X-API-Key": "not-the-key"})
    assert resp.status_code == 401


def test_list_apps_empty(client):
    resp = client.get("/apps")
    assert resp.status_code == 200
    assert resp.json() == []
    assert resp.headers["X-Total-Count"] == "0"


def test_download_not_found(client):
    assert client.get("/apps/nonexistent-app-id/download").status_code == 404


def test_delete_not_found(client):
    assert client.delete("/apps/nonexistent-app-id").status_code == 404


@pytest.fixture
def catalog(client):
    with Session(get_engine()) as session:
        for app_id, name, signature, year in [
            ("build-a", "org.demo_one", "ff12abcd", 2026),
            ("build-c", "net.other", "11223344", 2025),
            ("build-b", "org.demoXone", "cc55ee66", 2026),
        ]:
            session.add(
                App(
                    app_id=app_id,
                    package_name=name,
                    apk_signature=signature,
                    created_at=datetime(year, 1, 1),
                )
            )
        session.commit()
    return client


def test_list_apps_defaults_to_all_with_stable_order(catalog):
    response = catalog.get("/apps")
    assert [app["app_id"] for app in response.json()] == ["build-b", "build-a", "build-c"]
    assert response.headers["X-Total-Count"] == "3"


@pytest.mark.parametrize(
    ("query", "ids"),
    [
        ("  ORG.demo  ", ["build-b", "build-a"]),
        ("ild-C", ["build-c"]),
        ("12AB", ["build-a"]),
        ("demo_one", ["build-a"]),
        ("%", []),
        ("  ", ["build-b", "build-a", "build-c"]),
    ],
)
def test_literal_search_across_name_id_and_digest(catalog, query, ids):
    response = catalog.get("/apps", params={"q": query})
    assert [app["app_id"] for app in response.json()] == ids
    assert int(response.headers["X-Total-Count"]) == len(ids)


@pytest.mark.parametrize(("offset", "ids"), [(0, ["build-b"]), (1, ["build-a"]), (2, [])])
def test_total_counts_matching_rows_before_pagination(catalog, offset, ids):
    response = catalog.get("/apps", params={"q": "org", "limit": 1, "offset": offset})
    assert [app["app_id"] for app in response.json()] == ids
    assert response.headers["X-Total-Count"] == "2"


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"q": "a" * 257}])
def test_invalid_pagination_or_query_returns_422(client, params):
    assert client.get("/apps", params=params).status_code == 422


def test_unpaginated_clients_can_still_list_more_than_a_page(client):
    with Session(get_engine()) as session:
        session.add_all(App(package_name=f"org.demo{i}", apk_signature=str(i)) for i in range(101))
        session.commit()

    assert len(client.get("/apps").json()) == 101
    first = client.get("/apps?limit=100")
    assert first.headers["X-Total-Count"] == "101"
    assert len(first.json()) == 100
    assert len(client.get("/apps?offset=100").json()) == 1
