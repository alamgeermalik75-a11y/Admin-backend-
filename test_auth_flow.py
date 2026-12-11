import os
import requests
import sys
import time

# Credentials come from the environment (never from source): set them before running this script.
SUPER_ADMIN_EMAIL = os.environ.get("INITIAL_SUPER_ADMIN_EMAIL", "superadmin@speakeasy.internal")
SUPER_ADMIN_PASSWORD = os.environ.get("INITIAL_SUPER_ADMIN_PASSWORD", "")
DEMO_ADMIN_PASSWORD = os.environ.get("DEMO_ADMIN_PASSWORD", "")

BASE_URL = "http://127.0.0.1:8000/api/v1"

def print_test(name, passed, detail=""):
    mark = "[PASS]" if passed else "[FAIL]"
    print(f"{mark} | {name} {f'({detail})' if detail else ''}")
    if not passed:
        sys.exit(1)

def main():
    print("\n========================================================")
    print(" SpeechEasy Admin Auth & RBAC Complete Verification Suite ")
    print("========================================================\n")

    # 1. Unauthenticated Protection
    r = requests.get(f"{BASE_URL}/admin/admins")
    print_test("1. Unauthenticated GET /admin/admins returns 401", r.status_code == 401, f"Status: {r.status_code}")

    r = requests.get(f"{BASE_URL}/admin/invitations")
    print_test("2. Unauthenticated GET /admin/invitations returns 401", r.status_code == 401, f"Status: {r.status_code}")

    # 2. Super Admin Login
    r = requests.post(f"{BASE_URL}/admin/auth/login", json={
        "identifier": SUPER_ADMIN_EMAIL,
        "password": SUPER_ADMIN_PASSWORD
    })
    super_auth = r.json() if r.status_code == 200 else {}
    super_token = super_auth.get("access_token")
    super_headers = {"Authorization": f"Bearer {super_token}"}
    print_test("3. Super Admin Login succeeds", r.status_code == 200 and super_token is not None, f"Role: {super_auth.get('admin', {}).get('role')}")

    # 3. Standard Admin Login
    r = requests.post(f"{BASE_URL}/admin/auth/login", json={
        "identifier": "clinical.admin@speakeasy.internal",
        "password": DEMO_ADMIN_PASSWORD
    })
    admin_auth = r.json() if r.status_code == 200 else {}
    admin_token = admin_auth.get("access_token")
    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    print_test("4. Normal Admin Login succeeds", r.status_code == 200 and admin_token is not None, f"Role: {admin_auth.get('admin', {}).get('role')}")

    # 4. Normal Admin Restriction: Cannot invite
    r = requests.post(f"{BASE_URL}/admin/invitations", headers=admin_headers, json={
        "email": "hacker@test.com",
        "full_name": "Hacker",
        "role": "admin"
    })
    print_test("5. Normal Admin cannot create invitations (403 Forbidden)", r.status_code == 403, f"Status: {r.status_code}")

    # 5. Normal Admin Restriction: Cannot deactivate admins
    r = requests.post(f"{BASE_URL}/admin/admins/some-id/deactivate", headers=admin_headers)
    print_test("6. Normal Admin cannot deactivate admins (403 Forbidden)", r.status_code == 403, f"Status: {r.status_code}")

    # 6. Super Admin creates invitation
    test_email = f"invited.doctor.{int(time.time())}@speakeasy.internal"
    r = requests.post(f"{BASE_URL}/admin/invitations", headers=super_headers, json={
        "email": test_email,
        "full_name": "Dr. Sarah Taylor",
        "role": "admin"
    })
    inv_data = r.json() if r.status_code == 201 else {}
    invite_token = inv_data.get("token")
    print_test("7. Super Admin successfully creates invitation with raw token", r.status_code == 201 and invite_token is not None, f"Token: {invite_token[:8]}...")

    # 7. Validate Invitation endpoint
    r = requests.get(f"{BASE_URL}/admin/auth/validate-invitation?token={invite_token}")
    val_data = r.json() if r.status_code == 200 else {}
    print_test("8. Validate Invitation with valid token returns valid=True and locked email", r.status_code == 200 and val_data.get("valid") is True and val_data.get("email") == test_email, f"Email: {val_data.get('email')}")

    # 8. Validate invalid token
    r = requests.get(f"{BASE_URL}/admin/auth/validate-invitation?token=invalid-fake-token-xyz")
    print_test("9. Validate invalid token returns 400 Bad Request", r.status_code == 400, f"Status: {r.status_code}")

    # 9. Signup Step 1: Request OTP
    r = requests.post(f"{BASE_URL}/admin/auth/signup/request-otp", json={
        "token": invite_token,
        "email": test_email,
        "full_name": "Dr. Sarah Taylor",
        "password": "Password123!"
    })
    step1_data = r.json() if r.status_code == 200 else {}
    actual_otp = step1_data.get("debug_otp")
    print_test("10. Signup Step 1 (Request OTP) generates and dispatches OTP", r.status_code == 200, f"Status: {r.status_code}")

    # 10. Test Wrong Email during Step 1
    r = requests.post(f"{BASE_URL}/admin/auth/signup/request-otp", json={
        "token": invite_token,
        "email": "different.email@attacker.com",
        "full_name": "Dr. Sarah Taylor",
        "password": "Password123!"
    })
    print_test("11. Request OTP with mismatched email fails (400 Bad Request)", r.status_code == 400, f"Status: {r.status_code}")

    # 11. Signup Step 2: Verify OTP with WRONG OTP
    r = requests.post(f"{BASE_URL}/admin/auth/signup/verify-otp", json={
        "token": invite_token,
        "email": test_email,
        "otp": "000000"
    })
    print_test("12. Verify with wrong OTP fails (400 Bad Request)", r.status_code == 400, f"Detail: {r.json().get('detail')}")

    # 12. Signup Step 2: Verify OTP with CORRECT OTP
    r = requests.post(f"{BASE_URL}/admin/auth/signup/verify-otp", json={
        "token": invite_token,
        "email": test_email,
        "otp": actual_otp
    })
    print_test("13. Verify with correct OTP activates account and marks invitation used", r.status_code == 200, f"Response: {r.json().get('message')}")

    # 13. Invitation Token cannot be reused
    r = requests.get(f"{BASE_URL}/admin/auth/validate-invitation?token={invite_token}")
    print_test("14. Used invitation cannot be revalidated (400 Bad Request)", r.status_code == 400, f"Status: {r.status_code}")

    # 14. New Admin can now login
    r = requests.post(f"{BASE_URL}/admin/auth/login", json={
        "identifier": test_email,
        "password": "Password123!"
    })
    new_admin_auth = r.json() if r.status_code == 200 else {}
    new_admin_token = new_admin_auth.get("access_token")
    print_test("15. Newly created Admin logs in successfully", r.status_code == 200 and new_admin_token is not None, f"Admin ID: {new_admin_auth.get('admin', {}).get('id')}")

    # 15. Super Admin Lockout Guard: cannot deactivate the last active super admin
    # Find superadmin id
    r = requests.get(f"{BASE_URL}/admin/admins", headers=super_headers)
    admins_list = r.json().get("items", [])
    superadmin_obj = next((a for a in admins_list if a.get("email") == "superadmin@speakeasy.internal"), None)
    if superadmin_obj:
        r = requests.post(f"{BASE_URL}/admin/admins/{superadmin_obj['id']}/deactivate", headers=super_headers)
        print_test("16. Lockout Guard prevents deactivating the last active Super Admin (400)", r.status_code == 400, f"Detail: {r.json().get('detail')}")

    # 16. Real-time Account Status Deactivation check
    # Deactivate the new admin
    new_admin_id = new_admin_auth.get("admin", {}).get("id")
    r = requests.post(f"{BASE_URL}/admin/admins/{new_admin_id}/deactivate", headers=super_headers)
    print_test("17. Super Admin deactivates new admin account", r.status_code == 200, f"Status: {r.status_code}")

    # Calling protected endpoint with deactivated admin's JWT
    new_admin_headers = {"Authorization": f"Bearer {new_admin_token}"}
    r = requests.get(f"{BASE_URL}/admin/therapists", headers=new_admin_headers)
    print_test("18. Real-time check blocks deactivated admin JWT token immediately (403 Forbidden)", r.status_code == 403, f"Status: {r.status_code}")

    print("\n========================================================")
    print(" ALL 18 AUTOMATED RBAC & SECURITY ACCEPTANCE TESTS PASSED! ")
    print("========================================================\n")

if __name__ == "__main__":
    main()
