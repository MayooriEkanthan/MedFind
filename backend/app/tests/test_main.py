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


@pytest.mark.asyncio
async def test_prescription_sample_and_text_upload(client: AsyncClient):
    sample_res = await client.get("/api/prescriptions/sample")
    assert sample_res.status_code == 200
    sample_data = sample_res.json()
    assert len(sample_data["extracted_medicines"]) == 3
    names = {m["name"].lower() for m in sample_data["extracted_medicines"]}
    assert "amoxicillin" in names
    assert "paracetamol" in names

    # Upload a plain-text prescription slip
    slip = b"Rx:\nAmoxicillin 500mg Capsule 1 cap every 8 hours x 5 days\nOmeprazole 20mg Capsule OD\n"
    upload_res = await client.post(
        "/api/prescriptions/upload",
        files={"file": ("rx_slip.txt", slip, "text/plain")},
    )
    assert upload_res.status_code == 200
    data = upload_res.json()
    assert data["ocr_engine"] == "text"
    extracted_names = {m["name"].lower() for m in data["extracted_medicines"]}
    assert "amoxicillin" in extracted_names
    assert "omeprazole" in extracted_names


@pytest.mark.asyncio
async def test_prescription_image_ocr_and_invalid_image(client: AsyncClient):
    from io import BytesIO
    from PIL import Image, ImageDraw

    # Invalid image bytes should return 400
    bad_res = await client.post(
        "/api/prescriptions/upload",
        files={"file": ("broken.png", b"not-a-valid-png", "image/png")},
    )
    assert bad_res.status_code == 400

    # Valid generated image with printed prescription text
    img = Image.new("RGB", (900, 300), "white")
    draw = ImageDraw.Draw(img)
    draw.text((40, 60), "Amoxicillin 500mg Capsule", fill="black")
    draw.text((40, 140), "Paracetamol 500mg Tablet TDS", fill="black")
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)

    res = await client.post(
        "/api/prescriptions/upload",
        files={"file": ("rx.png", buf.getvalue(), "image/png")},
    )
    assert res.status_code == 200
    payload = res.json()
    assert payload["filename"] == "rx.png"
    # On Windows with winocr enabled, verify real OCR extracted the medicines
    if payload["ocr_engine"] == "windows-ocr":
        names = {m["name"].lower() for m in payload["extracted_medicines"]}
        assert "amoxicillin" in names
        assert "paracetamol" in names
