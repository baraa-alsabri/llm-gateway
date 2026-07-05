from __future__ import annotations

from app.models import User
from tests.conftest import AdminDb


def test_health_has_request_id(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"]


def test_create_user_from_admin_api(client, override_db, admin_headers):
    db = override_db(AdminDb())

    response = client.post(
        "/admin/users",
        headers=admin_headers,
        json={"name": "Acme", "label": "ops"},
    )

    assert response.status_code == 201
    assert response.headers["x-request-id"]
    assert response.json()["name"] == "Acme"
    assert db.added[0].label == "ops"


def test_admin_not_found_uses_error_envelope(client, override_db, admin_headers):
    override_db(AdminDb(user=None))

    response = client.get("/admin/users/404", headers=admin_headers)

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "User not found",
            "type": "request_error",
        }
    }


def test_delete_user_deletes_row(client, override_db, admin_headers):
    user = User(id=1, name="Acme", label="ops")
    db = override_db(AdminDb(user=user))

    response = client.delete("/admin/users/1", headers=admin_headers)

    assert response.status_code == 204
    assert response.headers["x-request-id"]
    assert db.deleted == [user]
