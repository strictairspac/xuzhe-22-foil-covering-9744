"""集成测试配置。

设置 FOIL_TEST_DATABASE（例如 mysql+pymysql://root@127.0.0.1:13306/scenario）
才启用；未设置时全部跳过，避免默认依赖外部数据库。
"""

import os

import pytest
from sqlalchemy.engine import make_url


def pytest_configure():
    dsn = os.getenv("FOIL_TEST_DATABASE")
    if not dsn:
        return
    url = make_url(dsn)
    os.environ.setdefault("COMPOSE_PROJECT_NAME", "foil-test")
    os.environ.setdefault("JWT_SECRET", "0123456789abcdef0123456789abcdef")
    os.environ.setdefault("REDIS_URL", os.getenv("FOIL_TEST_REDIS", "redis://127.0.0.1:6379/0"))
    os.environ.setdefault("DEMO_PASSWORD", "Xuzhe-lab-2026")
    os.environ.setdefault("DB_DRIVER", url.drivername)
    os.environ.setdefault("DB_USER", url.username or "")
    os.environ.setdefault("DB_PASSWORD", url.password or "")
    os.environ.setdefault("DB_HOST", url.host or "127.0.0.1")
    os.environ.setdefault("DB_PORT_INTERNAL", str(url.port or 3306))
    os.environ.setdefault("DB_NAME", url.database)
    os.environ.setdefault("SEED_DEMO", "true")


@pytest.fixture(scope="session")
def client():
    if not os.getenv("FOIL_TEST_DATABASE"):
        pytest.skip("需要 FOIL_TEST_DATABASE")
    from fastapi.testclient import TestClient

    from src.database import engine
    from src.main import app
    from src.models import metadata

    metadata.drop_all(engine)
    metadata.create_all(engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def operator(client):
    response = client.post("/api/auth/login", json={
        "email": "operator@demo.local", "password": "Xuzhe-lab-2026",
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(autouse=True)
def clean_change_state(client):
    """每个用例从「无变更单、无绑定、无新索引」开始，避免共享库串扰。"""
    if not os.getenv("FOIL_TEST_DATABASE"):
        yield
        return
    from src.database import engine
    from src.models import index_binding, index_changes, trial_contracts, trial_rolls, trials, verifications

    def reset():
        with engine.begin() as connection:
            for table in (verifications, index_binding, index_changes, trial_contracts, trial_rolls, trials):
                connection.execute(table.delete())
            try:
                connection.exec_driver_sql("DROP INDEX idx_cover ON foil_rolls")
            except Exception:
                pass

    reset()
    yield
    reset()
