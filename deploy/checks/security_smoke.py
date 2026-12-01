"""Security smoke checks against a DEPLOYED FuelTrack (run after every deployment).

    docker run --rm --network <project>_default -v ./deploy/checks:/c:ro fueltrack-api:<tag> \
        python -I /c/security_smoke.py https://web http://web <driver-employee-no> <password>

Exit code 0 = all checks passed. Uses only the public HTTP interface. Certificate
verification is off so the same script works with an internal CA or a test certificate;
the certificate itself is checked separately (docs/RUNBOOK.md).
"""

import ssl
import sys
import uuid

import httpx

HTTPS, HTTP, DRIVER, PASSWORD = sys.argv[1:5]
API = f"{HTTPS}/api/v1"
results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))


c = httpx.Client(verify=False, timeout=30, follow_redirects=False)

# --- transport
r = httpx.get(f"{HTTP}/vehicles", follow_redirects=False, timeout=10)
check("HTTP redirects to HTTPS", r.status_code == 301 and r.headers.get("location", "").startswith("https://"))
ctx = ssl.create_default_context()
ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
ctx.maximum_version = ssl.TLSVersion.TLSv1_1
try:
    httpx.get(f"{HTTPS}/", verify=ctx, timeout=10)
    check("TLS 1.1 refused", False, "handshake succeeded")
except (httpx.ConnectError, ssl.SSLError) as exc:
    check("TLS 1.1 refused", True, type(exc).__name__)

# --- headers
r = c.get(f"{API}/health")
h = r.headers
check("health 200 over HTTPS", r.status_code == 200)
check("HSTS", "max-age=" in h.get("strict-transport-security", ""))
check("CSP default-src 'self'", "default-src 'self'" in h.get("content-security-policy", ""))
check("X-Content-Type-Options nosniff", h.get("x-content-type-options") == "nosniff")
check("X-Frame-Options DENY", h.get("x-frame-options") == "DENY")
check("Permissions-Policy (no camera/mic/geo for the web app)", "camera=()" in h.get("permissions-policy", ""))
check("no server version leaked", h.get("server", "") in ("nginx", "") and "uvicorn" not in str(h).lower())
page = c.get(f"{HTTPS}/")
check("API responses not cached (no-store)", "no-store" in h.get("cache-control", ""))
check("SPA served with headers", page.status_code == 200 and "content-security-policy" in page.headers)

# --- surface
check("API docs not published", c.get(f"{HTTPS}/api/docs").status_code == 404)
check("OpenAPI schema not published", c.get(f"{HTTPS}/api/openapi.json").status_code == 404)
for path in ("/users", "/vehicles", "/transactions", "/validation-rules", "/me/driver-context"):
    check(f"anonymous {path} -> 401", c.get(f"{API}{path}").status_code == 401)
r = c.options(f"{API}/users", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
check("no CORS for foreign origins", "access-control-allow-origin" not in r.headers)
check("path traversal not served", c.get(f"{API}/attachments/..%2F..%2Fetc%2Fpasswd/content").status_code in (401, 404, 422))

# --- authenticated driver
device = {"fingerprint": uuid.uuid4().hex, "platform": "android", "app_version": "0.1.0"}
r = c.post(f"{API}/auth/login", json={"employee_no": DRIVER, "password": PASSWORD, "device": device})
check("driver login", r.status_code == 200, str(r.status_code))
if r.status_code == 200:
    auth = {"Authorization": f"Bearer {r.json()['access_token']}"}
    check("driver cannot list users", c.get(f"{API}/users", headers=auth).status_code == 403)
    check("driver cannot read rules", c.get(f"{API}/validation-rules", headers=auth).status_code == 403)
    check("unknown transaction -> 404", c.get(f"{API}/transactions/{uuid.uuid4()}", headers=auth).status_code == 404)
    ctx_json = c.get(f"{API}/me/driver-context", headers=auth).json()
    vehicle = ctx_json["vehicles"][0]
    body = {
        "client_uuid": str(uuid.uuid4()), "vehicle_id": vehicle["id"],
        "fueled_at": "2026-01-01T08:00:00Z", "odometer_km": (vehicle["last_odometer_km"] or 0) + 10,
        "quantity": "1.00", "fuel_type": vehicle["fuel_type"], "fill_type": "partial",
    }
    tx = c.post(f"{API}/transactions", headers=auth, json=body)
    if tx.status_code in (200, 201):
        url = f"{API}/transactions/{tx.json()['id']}/attachments"
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>'
        r = c.post(url, params={"kind": "receipt"}, content=svg, headers={**auth, "Content-Type": "image/jpeg"})
        check("SVG disguised as JPEG refused", r.status_code == 422, str(r.status_code))
        html = b"<html><script>alert(1)</script></html>"
        r = c.post(url, params={"kind": "receipt"}, content=html, headers={**auth, "Content-Type": "image/png"})
        check("HTML disguised as PNG refused", r.status_code == 422, str(r.status_code))
        big = b"\xff\xd8\xff" + b"\0" * (16 * 1024 * 1024)
        r = c.post(url, params={"kind": "receipt"}, content=big, headers={**auth, "Content-Type": "image/jpeg"})
        check("upload over 15 MB stopped at the proxy", r.status_code == 413, str(r.status_code))
    else:
        check("test transaction created", False, tx.text[:200])
cookie_login = c.post(f"{API}/auth/refresh", json={})
check("refresh without token -> 401", cookie_login.status_code == 401)

# --- brute force (per IP, before the per-account lockout)
codes = []
for _ in range(40):
    codes.append(
        c.post(
            f"{API}/auth/login",
            json={"employee_no": f"NOBODY-{uuid.uuid4().hex[:6]}", "password": "x"},
            headers={"X-Forwarded-For": "203.0.113.77"},  # forged: must be ignored
        ).status_code
    )
check("login rate limit (429 within 40 attempts)", 429 in codes, f"{codes.count(429)} x 429")

width = max(len(n) for n, _, _ in results)
failed = 0
for name, ok, detail in results:
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(width)}  {detail}")
print(f"\n{len(results) - failed}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
