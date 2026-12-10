"""Shared helpers for the Dec 2026 feature tests (not a test module)."""
import uuid

PW = "Initial-pass-123"

HANDBOOK = (
    "# Company Handbook\n\n"
    "## Leave\nEmployees receive 24 days of paid annual leave every year. "
    "Up to 10 unused days can be carried forward into the next year. "
    "Sick leave is 12 days per year and cannot be carried forward.\n\n"
    "## Expenses\nExpense claims above 500 dollars require director approval within 10 days. "
    "Receipts must be uploaded to the Finance portal before reimbursement.\n\n"
    "## Security\nPasswords must be rotated every 90 days. "
    "Security incidents are reported to the Infosec team within 2 hours of discovery. "
    "Laptops are encrypted with BitLocker and refreshed every 3 years.\n"
)


def signup(c, email=None, company=None):
    email = email or f"u-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/auth/signup", json={"company_name": company or f"Co {uuid.uuid4().hex[:6]}",
                                         "full_name": "Asha Owner", "email": email, "password": PW})
    assert r.status_code == 201, r.text
    j = r.json()
    return email, {"Authorization": f"Bearer {j['token']['access_token']}"}, j


def add_member(c, h, role="employee"):
    email = f"m-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/users", headers=h, json={"email": email, "full_name": "Member One",
                                             "password": PW, "role": role})
    assert r.status_code == 201, r.text
    tok = c.post("/api/auth/login", json={"email": email, "password": PW}).json()["token"]["access_token"]
    return email, r.json()["id"], {"Authorization": f"Bearer {tok}"}


def upload(c, h, name="handbook.txt", text=HANDBOOK):
    r = c.post("/api/documents/upload", headers=h, files={"file": (name, text.encode(), "text/plain")})
    assert r.status_code == 201, r.text
    return r.json()["id"]
