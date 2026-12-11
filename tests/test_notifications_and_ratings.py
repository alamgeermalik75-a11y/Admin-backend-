from fastapi.testclient import TestClient

def test_send_and_list_notifications(client: TestClient, admin_headers):
    # Send broadcast notification
    send_payload = {
        "title": "System Update Announcement",
        "message": "New Urdu vocabulary games have been added to Level 2.",
        "target_type": "all",
        "target_patient_uids": []
    }
    send_resp = client.post("/api/v1/admin/notifications/send", json=send_payload, headers=admin_headers)
    assert send_resp.status_code == 200
    assert "successfully dispatched" in send_resp.json()["message"]

    # List notifications
    list_resp = client.get("/api/v1/admin/notifications", headers=admin_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] >= 2

def test_rating_list_and_moderate(client: TestClient, admin_headers):
    # List ratings
    list_resp = client.get("/api/v1/admin/ratings", headers=admin_headers)
    assert list_resp.status_code == 200
    assert "average_rating" in list_resp.json()
    assert list_resp.json()["total"] >= 1

    # Moderate rating
    mod_resp = client.patch(
        "/api/v1/admin/ratings/rate-001/moderate",
        json={"moderation_status": "flagged", "reason": "Audit review required for language check"},
        headers=admin_headers
    )
    assert mod_resp.status_code == 200
    assert mod_resp.json()["moderation_status"] == "flagged"
    assert mod_resp.json()["is_moderated"] is True
