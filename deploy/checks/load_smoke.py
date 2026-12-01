"""Load smoke test for the pilot: 20 drivers submitting at once while supervisors review.

    docker run --rm --network <project>_default -v ./deploy/checks:/c:ro -v ./docs/templates/examples:/ex:ro \
        -v ./mobile/test/fixtures:/fx:ro fueltrack-api python -I /c/load_smoke.py https://web

Setup (idempotent enough for a fresh stack with the dev seed): imports the 20 fake example
vehicles/drivers/assignments, gives each driver a password. Then each of the 20 drivers
submits FILLS fills with a photo, concurrently, while 3 supervisors load the queue.
Pilot reality is ~20-40 fills per day, so this is far above the real load.
"""

import statistics
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx

BASE = sys.argv[1]
API = f"{BASE}/api/v1"
FILLS = 5
PW = "Demo-Password-2026"
DRIVER_PW = "Load-Test-Pass-2026"
timings: dict[str, list[float]] = {}
errors: list[str] = []


def timed(name: str, fn):  # type: ignore[no-untyped-def]
    start = time.perf_counter()
    r = fn()
    timings.setdefault(name, []).append((time.perf_counter() - start) * 1000)
    if r.status_code >= 400:
        errors.append(f"{name}: {r.status_code} {r.text[:120]}")
    return r


def login(c: httpx.Client, emp: str, pw: str, device: bool = False) -> dict[str, str]:
    body: dict[str, object] = {"employee_no": emp, "password": pw}
    if device:
        body["device"] = {"fingerprint": uuid.uuid4().hex, "platform": "android"}
    r = c.post(f"{API}/auth/login", json=body)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def setup() -> list[str]:
    c = httpx.Client(verify=False, timeout=60)
    fleet = login(c, "DEMO-FADMIN", PW)
    for kind in ("vehicles", "drivers", "assignments"):
        data = open(f"/ex/example-{kind}-FAKE.csv", "rb").read()
        r = c.post(f"{API}/imports/{kind}", params={"dry_run": "false"}, content=data,
                   headers={**fleet, "Content-Type": "text/csv"})
        print(f"import {kind}: {r.json().get('imported', r.text[:100])}")
    users = c.get(f"{API}/users", headers=fleet, params={"q": "EX-D", "limit": 50}).json()["items"]
    drivers = []
    for u in users:
        c.post(f"{API}/users/{u['id']}/reset-password", headers=fleet, json={"new_password": "Temp-Pass-2026-x"})
        tokens = c.post(f"{API}/auth/login", json={
            "employee_no": u["employee_no"], "password": "Temp-Pass-2026-x",
            "device": {"fingerprint": uuid.uuid4().hex, "platform": "android"}}).json()
        c.post(f"{API}/auth/change-password", json={"current_password": "Temp-Pass-2026-x", "new_password": DRIVER_PW},
               headers={"Authorization": f"Bearer {tokens['access_token']}"})
        drivers.append(u["employee_no"])
    print(f"drivers ready: {len(drivers)}")
    return drivers


def driver_run(emp: str) -> None:
    c = httpx.Client(verify=False, timeout=60)
    h = login(c, emp, DRIVER_PW, device=True)
    ctx = timed("driver context", lambda: c.get(f"{API}/me/driver-context", headers=h)).json()
    v = ctx["vehicles"][0]
    odo = v["last_odometer_km"] or 0
    photo = open("/fx/receipt.jpg", "rb").read()
    for i in range(FILLS):
        odo += 300
        body = {
            "client_uuid": str(uuid.uuid4()), "vehicle_id": v["id"],
            "fueled_at": (datetime.now(UTC) - timedelta(minutes=60 - i)).isoformat(),
            "odometer_km": odo, "quantity": "40.00", "unit_price": "15.500", "total_amount": "620.00",
            "fuel_type": v["fuel_type"], "fill_type": "full", "receipt_no": f"LT-{uuid.uuid4().hex[:8]}",
        }
        tx = timed("submit fill", lambda: c.post(f"{API}/transactions", headers=h, json=body))
        if tx.status_code in (200, 201):
            # Each photo is unique (appended bytes) so reuse detection does not fire.
            data = photo + uuid.uuid4().bytes
            timed("upload photo", lambda: c.post(
                f"{API}/transactions/{tx.json()['id']}/attachments", params={"kind": "receipt"},
                content=data, headers={**h, "Content-Type": "image/jpeg"}))
        timed("my history", lambda: c.get(f"{API}/transactions", headers=h, params={"limit": 50}))


def supervisor_run(stop_at: float) -> None:
    c = httpx.Client(verify=False, timeout=60)
    h = login(c, "DEMO-SUP", PW)
    while time.time() < stop_at:
        timed("verification queue", lambda: c.get(f"{API}/transactions", headers=h,
                                                     params={"status": "pending", "limit": 25}))
        time.sleep(0.5)


drivers = setup()
start = time.time()
with ThreadPoolExecutor(max_workers=len(drivers) + 3) as pool:
    futures = [pool.submit(driver_run, d) for d in drivers]
    sups = [pool.submit(supervisor_run, start + 25) for _ in range(3)]
    for f in futures + sups:
        f.result()
elapsed = time.time() - start

print(f"\n{len(drivers)} drivers x {FILLS} fills, 3 supervisors, {elapsed:.1f} s")
print(f"{'action':<20} {'count':>6} {'median ms':>10} {'p95 ms':>8} {'max ms':>8}")
for name, values in timings.items():
    values.sort()
    p95 = values[max(0, int(len(values) * 0.95) - 1)]
    print(f"{name:<20} {len(values):>6} {statistics.median(values):>10.0f} {p95:>8.0f} {max(values):>8.0f}")
print(f"errors: {len(errors)}")
for e in errors[:10]:
    print("  ", e)
sys.exit(1 if errors else 0)
