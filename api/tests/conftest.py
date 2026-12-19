"""Wspólne elementy testów."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Klient HTTP, który wywołuje aplikację w pamięci (bez Dockera i sieci)."""
    with TestClient(app) as test_client:
        yield test_client
