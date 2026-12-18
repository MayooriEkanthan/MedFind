import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_check(client: AsyncClient):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_root_endpoint(client: AsyncClient):
    response = await client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "version" in data


@pytest.mark.asyncio
async def test_auth_registration_and_login(client: AsyncClient):
    # Register
    user_payload = {
        "email": "test@example.com",
        "password": "StrongPassword123!",
        "full_name": "Test User",
        "phone_number": "+1234567890",
        "role": "patient",
    }
    reg_response = await client.post("/api/auth/register", json=user_payload)
    assert reg_response.status_code == 201
    user_data = reg_response.json()
    assert user_data["email"] == "test@example.com"

    # Login
    login_payload = {
        "email": "test@example.com",
        "password": "StrongPassword123!",
    }
    login_response = await client.post("/api/auth/login", json=login_payload)
    assert login_response.status_code == 200
    token_data = login_response.json()
    assert "access_token" in token_data
    assert token_data["token_type"] == "bearer"

    # /api/auth/me with valid token
    me_response = await client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
    )
    assert me_response.status_code == 200
    assert me_response.json()["email"] == "test@example.com"


@pytest.mark.asyncio
async def test_auth_me_requires_token(client: AsyncClient):
    response = await client.get("/api/auth/me")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_admin_self_registration_blocked(client: AsyncClient):
    payload = {
        "email": "badadmin@example.com",
        "password": "StrongPassword123!",
        "full_name": "Bad Admin",
        "role": "admin",
    }
    response = await client.post("/api/auth/register", json=payload)
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_protected_routes_enforce_roles(client: AsyncClient):
    # Unauthenticated requests to protected endpoints fail with 401
    assert (await client.get("/api/admin/stats")).status_code == 401
    assert (await client.get("/api/holds/pharmacy/1")).status_code == 401
    assert (await client.get("/api/enquiries/pharmacy/1")).status_code == 401

    # Register and login as a patient
    await client.post(
        "/api/auth/register",
        json={
            "email": "patient_rbac@example.com",
            "password": "StrongPassword123!",
            "role": "patient",
        },
    )
    login_res = await client.post(
        "/api/auth/login",
        json={"email": "patient_rbac@example.com", "password": "StrongPassword123!"},
    )
    patient_token = login_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {patient_token}"}

    # Patient cannot access admin or pharmacy staff endpoints
    assert (await client.get("/api/admin/stats", headers=headers)).status_code == 403
    assert (await client.get("/api/holds/pharmacy/1", headers=headers)).status_code == 403
    assert (await client.get("/api/enquiries/pharmacy/1", headers=headers)).status_code == 403

    # Register and login as pharmacy staff
    await client.post(
        "/api/auth/register",
        json={
            "email": "staff_rbac@example.com",
            "password": "StrongPassword123!",
            "role": "pharmacy_staff",
        },
    )
    staff_login = await client.post(
        "/api/auth/login",
        json={"email": "staff_rbac@example.com", "password": "StrongPassword123!"},
    )
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}

    # Pharmacy staff still cannot access admin endpoints
    assert (await client.get("/api/admin/stats", headers=staff_headers)).status_code == 403
