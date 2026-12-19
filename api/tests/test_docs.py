"""Testy dokumentacji API: pilnują kryteriów akceptacji z treści zadania."""

from fastapi.testclient import TestClient

EXPECTED_DEPARTMENTS = {
    "human-resources@example.com",
    "help-desk@example.com",
    "it@example.com",
    "kadry@example.com",
    "other@example.com",
}


def test_swagger_is_served_at_required_path(client: TestClient) -> None:
    response = client.get("/api/v1/docs")

    assert response.status_code == 200
    assert "swagger" in response.text.lower()


def test_openapi_describes_messages_endpoint_and_departments(client: TestClient) -> None:
    schema = client.get("/api/v1/openapi.json").json()

    assert "post" in schema["paths"]["/api/v1/messages"]
    assert set(schema["components"]["schemas"]["Department"]["enum"]) == EXPECTED_DEPARTMENTS
