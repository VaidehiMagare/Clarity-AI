"""Test PDF content with isolated accounts and temporary uploads."""
import secrets
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfWriter

from app.core.config import DocumentSettings

pytestmark = pytest.mark.anyio


async def account(client):
    payload = {"email": f"preview-{uuid4().hex}@example.com", "password": secrets.token_urlsafe(24)}
    result = await client.post("/auth/register", json=dict(payload, full_name="Preview Tester"))
    assert result.status_code == 201
    login = await client.post("/auth/login", json=payload)
    assert login.status_code == 200
    return {"Authorization": "Bearer " + login.json()["access_token"]}


@pytest.fixture
async def uploaded(registration_client, tmp_path, monkeypatch):
    client, _ = registration_client
    monkeypatch.setattr(DocumentSettings, "upload_directory", property(lambda self: tmp_path))
    headers = await account(client)
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buf = BytesIO()
    writer.write(buf)
    data = buf.getvalue()
    upload = await client.post("/documents/upload", headers=headers,
                               files={"file": ("preview.pdf", data, "application/pdf")})
    assert upload.status_code == 201
    key = upload.json()["id"]
    return client, headers, f"/documents/{key}/content", data, tmp_path / f"{key}.pdf"


async def test_original_pdf(uploaded):
    client, headers, path, data, _ = uploaded
    response = await client.get(path, headers=headers)
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == "application/pdf"
    assert "no-store" in response.headers["cache-control"]
    assert response.headers["content-disposition"].startswith("inline")


async def test_preview_requires_login(uploaded):
    client, _, path, _, _ = uploaded
    assert (await client.get(path)).status_code == 401


async def test_preview_other_owner(uploaded):
    client, _, path, _, _ = uploaded
    other = await account(client)
    result = await client.get(path, headers=other)
    assert result.status_code == 404


async def test_missing_file(uploaded):
    client, headers, path, _, local = uploaded
    local.unlink()
    assert (await client.get(path, headers=headers)).status_code == 404
