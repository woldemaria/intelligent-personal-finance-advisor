"""API integration tests for registration, onboarding, dashboard auth, and tenancy."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes import get_db
from app.main import app
from app.models.database import Base


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def register_and_login(client: TestClient, email: str) -> str:
    response = client.post(
        "/api/v1/iam/register",
        json={"email": email, "password": "StrongPass123!", "preferred_language": "en"},
    )
    assert response.status_code == 200, response.text
    login = client.post(
        "/api/v1/iam/login",
        json={"email": email, "password": "StrongPass123!"},
    )
    assert login.status_code == 200, login.text
    assert login.json()["token_type"] == "bearer"
    return login.json()["access_token"]


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_registration_login_and_duplicate_email(client):
    register = client.post(
        "/api/v1/iam/register",
        json={"email": "Test@Example.test", "password": "StrongPass123!", "preferred_language": "en"},
    )
    assert register.status_code == 200
    assert register.json()["email"] == "test@example.test"

    duplicate = client.post(
        "/api/v1/iam/register",
        json={"email": "TEST@example.test", "password": "StrongPass123!", "preferred_language": "en"},
    )
    assert duplicate.status_code == 400

    login = client.post(
        "/api/v1/iam/login",
        json={"email": "TEST@example.test", "password": "StrongPass123!"},
    )
    assert login.status_code == 200
    assert login.json()["access_token"]

    invalid = client.post(
        "/api/v1/iam/login",
        json={"email": "test@example.test", "password": "incorrect-password"},
    )
    assert invalid.status_code == 401


def test_finance_activation_profile_and_dashboard_loading(client):
    token = register_and_login(client, "onboard@example.test")
    auth = headers(token)

    state = client.get("/api/v1/finance/profile", headers=auth)
    assert state.status_code == 200
    assert state.json() == {"finance_enabled": False, "profile_configured": False, "profile": None}

    blocked_summary = client.get("/api/v1/finance/summary", headers=auth)
    assert blocked_summary.status_code == 403

    enabled = client.post(
        "/api/v1/finance/activate", params={"enabled": "true"}, headers=auth
    )
    assert enabled.status_code == 200
    assert enabled.json() == {"finance_enabled": True}

    profile = client.put(
        "/api/v1/finance/profile",
        headers=auth,
        json={"monthly_income": "30000.00", "currency": "ETB", "risk_tolerance": "moderate"},
    )
    assert profile.status_code == 200
    assert profile.json()["monthly_income"] == "30000.00"
    assert profile.json()["currency"] == "ETB"

    setup_state = client.get("/api/v1/finance/profile", headers=auth)
    assert setup_state.status_code == 200
    assert setup_state.json()["finance_enabled"] is True
    assert setup_state.json()["profile_configured"] is True
    assert setup_state.json()["profile"]["monthly_income"] == "30000.00"

    paths = (
        "/api/v1/finance/summary",
        "/api/v1/finance/records",
        "/api/v1/finance/budgets",
        "/api/v1/finance/goals",
        "/api/v1/finance/debts",
        "/api/v1/banking/accounts",
        "/api/v1/payments",
    )
    for path in paths:
        response = client.get(path, headers=auth)
        assert response.status_code == 200, f"{path}: {response.status_code} {response.text}"

    summary = client.get("/api/v1/finance/summary", headers=auth).json()
    assert summary["currency"] == "ETB"
    assert summary["posted_income_etb"] == "30000.00"


def test_dashboard_endpoints_require_authentication(client):
    paths = (
        "/api/v1/finance/profile",
        "/api/v1/finance/summary",
        "/api/v1/finance/records",
        "/api/v1/finance/budgets",
        "/api/v1/finance/goals",
        "/api/v1/finance/debts",
        "/api/v1/banking/accounts",
        "/api/v1/payments",
    )
    for path in paths:
        response = client.get(path)
        assert response.status_code == 401, f"{path}: {response.status_code} {response.text}"


def test_financial_record_list_and_category_update_are_user_scoped(client):
    alice = headers(register_and_login(client, "alice@example.test"))
    bob = headers(register_and_login(client, "bob@example.test"))
    for auth in (alice, bob):
        enabled = client.post("/api/v1/finance/activate", params={"enabled": "true"}, headers=auth)
        assert enabled.status_code == 200

    created = client.post(
        "/api/v1/finance/records",
        headers=alice,
        json={"record_type": "expense", "category": "Groceries", "amount": "125.50", "currency": "ETB", "posting_state": "posted", "description": "Alice groceries"},
    )
    assert created.status_code == 200, created.text
    record_id = created.json()["record_id"]

    alice_rows = client.get("/api/v1/finance/records", headers=alice)
    bob_rows = client.get("/api/v1/finance/records", headers=bob)
    assert alice_rows.status_code == 200
    assert bob_rows.status_code == 200
    assert len(alice_rows.json()) == 1
    assert alice_rows.json()[0]["id"] == record_id
    assert bob_rows.json() == []

    cross_user_update = client.patch(
        f"/api/v1/finance/records/{record_id}",
        headers=bob,
        json={"category": "Unauthorized change"},
    )
    assert cross_user_update.status_code == 404

    unchanged = client.get("/api/v1/finance/records", headers=alice)
    assert unchanged.json()[0]["category"] == "Groceries"


def test_logout_revokes_the_current_bearer_session(client):
    token = register_and_login(client, "logout@example.test")
    auth = headers(token)

    before = client.get("/api/v1/finance/profile", headers=auth)
    assert before.status_code == 200

    logged_out = client.post("/api/v1/iam/logout", headers=auth)
    assert logged_out.status_code == 200
    assert logged_out.json() == {"logged_out": True}

    after = client.get("/api/v1/finance/profile", headers=auth)
    assert after.status_code == 401
