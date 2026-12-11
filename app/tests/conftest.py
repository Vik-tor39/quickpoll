import fakeredis
import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture
def fake_redis():
    """Redis en memoria: los tests no necesitan un servidor Redis real."""
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def client(fake_redis):
    # Se sustituye la dependencia get_redis por fakeredis durante el test.
    main.app.dependency_overrides[main.get_redis] = lambda: fake_redis
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()
