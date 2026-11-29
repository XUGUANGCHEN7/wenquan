JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_admin_media_upload_requires_admin_role(client, merchant_headers):
    missing = client.post("/api/v1/admin/media",
                          files={"file": ("store.jpg", JPEG_BYTES, "image/jpeg")})
    assert missing.status_code == 401
    forbidden = client.post("/api/v1/admin/media", headers=merchant_headers,
                            files={"file": ("store.jpg", JPEG_BYTES, "image/jpeg")})
    assert forbidden.status_code == 403


def test_admin_media_upload_validates_magic_bytes_and_size(client, admin_headers):
    fake = client.post("/api/v1/admin/media", headers=admin_headers,
                       files={"file": ("fake.jpg", b"definitely not an image", "image/jpeg")})
    assert fake.status_code == 415
    assert fake.json()["code"] == "MEDIA_INVALID"

    too_big = b"\xff\xd8\xff" + b"\x00" * (2 * 1024 * 1024 - 2)
    oversize = client.post("/api/v1/admin/media", headers=admin_headers,
                           files={"file": ("big.jpg", too_big, "image/jpeg")})
    assert oversize.status_code == 413
    assert oversize.json()["code"] == "MEDIA_TOO_LARGE"


def test_admin_media_upload_stores_serves_and_audits(client, admin_headers, db):
    from sqlalchemy import select
    from app.modules.payments.models import AuditEvent

    response = client.post("/api/v1/admin/media", headers=admin_headers,
                          files={"file": ("storefront.png", PNG_BYTES, "image/png")})
    assert response.status_code == 201
    url = response.json()["url"]
    assert url.startswith("/media/uploads/")
    assert url.endswith(".png")

    served = client.get(url)
    assert served.status_code == 200
    assert served.content == PNG_BYTES

    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "MEDIA_UPLOADED")).all()
    assert events and events[-1].entity_id == url.rsplit("/", 1)[-1]


def test_merchant_image_url_persists_and_reaches_dining_api(client, admin_headers):
    created = client.post("/api/v1/admin/merchants", headers=admin_headers,
                          json={"name": "图片商家", "active": True, "image_url": "menu/a.jpg"})
    assert created.status_code == 201
    merchant_id = created.json()["id"]
    assert created.json()["image_url"] == "menu/a.jpg"

    cleared = client.patch(f"/api/v1/admin/merchants/{merchant_id}", headers=admin_headers,
                           json={"name": "图片商家", "active": True, "image_url": ""})
    assert cleared.status_code == 200
    assert cleared.json()["image_url"] is None

    client.patch(f"/api/v1/admin/merchants/{merchant_id}", headers=admin_headers,
                json={"name": "图片商家", "active": True, "image_url": "menu/b.jpg"})
    listing = client.get("/api/v1/admin/merchants", headers=admin_headers).json()
    entry = next(item for item in listing if item["id"] == merchant_id)
    assert entry["image_url"] == "menu/b.jpg"

    dining = client.get("/api/v1/dining/merchants")
    assert dining.status_code == 200
    public_entry = next(item for item in dining.json() if item["id"] == merchant_id)
    assert public_entry["image_url"] == "menu/b.jpg"
