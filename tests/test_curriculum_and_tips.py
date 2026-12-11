from fastapi.testclient import TestClient

def test_curriculum_crud(client: TestClient, admin_headers):
    # 1. Create
    payload = {
        "alphabet_name": "pay",
        "level_key": "level_1",
        "category": "Words",
        "title": "Patang (Kite)",
        "urdu_text": "پتنگ",
        "roman_text": "Patang",
        "english_translation": "Kite",
        "order_index": 1,
        "is_active": True
    }
    c_resp = client.post("/api/v1/admin/curriculum", json=payload, headers=admin_headers)
    assert c_resp.status_code == 201
    item_id = c_resp.json()["item_id"]
    assert c_resp.json()["title"] == "Patang (Kite)"

    # 2. List & Filter
    list_resp = client.get("/api/v1/admin/curriculum?alphabet_name=pay", headers=admin_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] >= 1

    # 3. Update
    up_resp = client.patch(f"/api/v1/admin/curriculum/{item_id}", json={"title": "Patang (Urdu Kite)"}, headers=admin_headers)
    assert up_resp.status_code == 200
    assert up_resp.json()["title"] == "Patang (Urdu Kite)"

    # 4. Delete
    del_resp = client.delete(f"/api/v1/admin/curriculum/{item_id}", headers=admin_headers)
    assert del_resp.status_code == 200

def test_daily_tips_crud(client: TestClient, admin_headers):
    # Create
    payload = {
        "title": "Daily Practice Consistency",
        "content": "Short daily 15-minute practice sessions yield higher retention than long weekly sessions.",
        "category": "Parental Tips",
        "order_index": 2,
        "is_active": True
    }
    create_resp = client.post("/api/v1/admin/daily-tips", json=payload, headers=admin_headers)
    assert create_resp.status_code == 201
    tip_id = create_resp.json()["id"]

    # List
    list_resp = client.get("/api/v1/admin/daily-tips", headers=admin_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] >= 2

    # Delete
    del_resp = client.delete(f"/api/v1/admin/daily-tips/{tip_id}", headers=admin_headers)
    assert del_resp.status_code == 200
