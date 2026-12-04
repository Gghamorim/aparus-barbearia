
import asyncio
from datetime import datetime, timedelta
from http.cookies import SimpleCookie
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.auth import ADMIN, hash_password
from app.config import Settings
from app.main import create_app


async def request(app, method, path, body=None, cookie="", csrf=""):
    route, _, params = path.partition("?")
    headers = [(b"content-type", b"application/json")]
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    if csrf:
        headers.append((b"x-csrf-token", csrf.encode()))
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
        "method": method, "path": route, "query_string": params.encode(),
        "headers": headers, "scheme": "https", "client": ("127.0.0.1", 1234),
        "server": ("test.local", 443), "http_version": "1.1",
    }
    messages = []
    first = True

    async def receive():
        nonlocal first
        if first:
            first = False
            return {"type": "http.request", "body": json.dumps(body).encode() if body is not None else b""}
        await asyncio.Future()

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    response = messages[0]
    raw = b"".join(message.get("body", b"") for message in messages[1:])
    return response["status"], dict(response["headers"]), raw


class PanelPermissionsTest(unittest.IsolatedAsyncioTestCase):
    async def test_end_to_end(self):
        with TemporaryDirectory() as temp:
            app = create_app(Settings(
                panel_db_path=Path(temp) / "test.sqlite", panel_secure_cookie=True,
                panel_contact_phone="+12025550101",
            ))
            async with app.router.lifespan_context(app):
                health, _, raw = await request(app, "GET", "/health")
                self.assertEqual((health, json.loads(raw)), (200, {"status": "ok"}))
                for path in ("/login", "/painel", "/painel/assets/panel.css", "/painel/assets/panel.js"):
                    self.assertEqual((await request(app, "GET", path))[0], 200)
                self.assertEqual((await request(app, "GET", "/api/panel/me"))[0], 401)

                password = "senha-sintetica-teste"
                with app.state.db.connect(write=True) as conn:
                    conn.execute("INSERT INTO accounts VALUES (?,?,?,?,?,1)",
                                 ("admin", "Admin teste", "admin", hash_password(password), ADMIN))

                async def login(name):
                    status, headers, raw = await request(app, "POST", "/api/panel/login", {
                        "login": name, "password": password,
                    })
                    self.assertEqual(status, 200, raw)
                    cookie = SimpleCookie(headers[b"set-cookie"].decode())["papitp_session"]
                    self.assertTrue(cookie["httponly"] and cookie["secure"])
                    return f"papitp_session={cookie.value}", json.loads(raw)["csrf"]

                async def call(session, method, path, body=None, expected=200):
                    status, headers, raw = await request(app, method, "/api/panel" + path, body, *session)
                    self.assertEqual(status, expected, raw)
                    self.assertEqual(headers[b"cache-control"], b"no-store")
                    return json.loads(raw) if raw else None

                admin = await login("admin")
                plans = await call(admin, "GET", "/subscription-plans")
                self.assertEqual(plans, [{"id": "plano-mensal", "name": "Plano mensal", "monthly_price_cents": 9999}])
                self.assertEqual(await call(admin, "GET", "/services"), [])
                self.assertEqual(await app.state.booking.list_services(), [])
                self.assertEqual(await call(admin, "GET", "/business-contact"), {"phone": "+12025550101"})
                await call(admin, "PUT", "/business-contact", {"phone": "123"}, 422)
                await call(admin, "PUT", "/business-contact", {"phone": "+12025550102"})
                self.assertEqual(await call(admin, "GET", "/business-contact"), {"phone": "+12025550102"})
                with app.state.db.connect(write=True) as conn:
                    conn.execute("INSERT INTO accounts VALUES ('pending','Pendente','pending','','BARBEIRO',1)")
                await call(admin, "POST", "/login", {"login": "pending", "password": password}, 401)
                pending = next(row for row in await call(admin, "GET", "/barbers") if row["id"] == "pending")
                self.assertFalse(pending["has_password"])
                await call(admin, "PUT", "/barbers/pending", {
                    "name": "Pendente", "login": "pending", "password": password,
                })
                activated = await login("pending")
                self.assertEqual((await call(activated, "GET", "/me"))["id"], "pending")
                today = datetime.now(app.state.db.zone).date()
                day = today + timedelta(days=7 - today.weekday())
                sunday = day - timedelta(days=1)
                settings = await call(admin, "GET", "/settings")
                self.assertEqual(settings["timezone"], "America/Sao_Paulo")
                self.assertEqual(await call(admin, "GET", "/hours"), [
                    {"weekday": i, "opens": "09:00", "closes": "19:00"} for i in range(6)
                ])
                await call(admin, "PUT", "/hours", [{"weekday": 6, "opens": "09:00", "closes": "19:00"}], 422)
                await call(admin, "PUT", "/hours", [{"weekday": 0, "opens": "08:00", "closes": "19:00"}], 422)
                service = await call(admin, "POST", "/services", {
                    "name": "Serviço de teste", "duration_minutes": 30, "price_cents": 5000,
                }, 201)
                self.assertEqual((await app.state.booking.list_services())[0].price_cents, 5000)
                pending_service = await call(admin, "POST", "/services", {
                    "name": "Serviço sem duração", "price_cents": 1200,
                }, 201)
                catalog = await app.state.booking.list_services()
                pending_item = next(item for item in catalog if item.id == pending_service["id"])
                self.assertIsNone(pending_item.duration_minutes)
                self.assertEqual(pending_item.price_cents, 1200)
                barbers = []
                for number in (1, 2):
                    barbers.append(await call(admin, "POST", "/barbers", {
                        "name": f"Barbeiro de teste {number}", "login": f"barber{number}", "password": password,
                    }, 201))
                for index, barber in enumerate(barbers):
                    booking = {
                        "customer_name": f"Cliente sintético {index}", "customer_phone": "00000000000",
                        "service_id": service["id"], "barber_id": barber["id"],
                        "starts_at": f"{day}T21:30:00Z",
                    }
                    barber["appointment"] = (await call(admin, "POST", "/appointments", booking, 201))["id"]
                    await call(admin, "POST", "/appointments", booking, 409)
                with app.state.db.connect() as conn:
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0], 2)
                rejected = await call(admin, "POST", "/appointments", {
                    **booking, "service_id": pending_service["id"], "starts_at": f"{day}T10:00",
                }, 409)
                self.assertEqual(rejected["detail"]["alternatives"], [])
                self.assertEqual(await app.state.booking.list_barbers(pending_service["id"]), [])
                for invalid in (f"{sunday}T10:00", f"{day}T08:59", f"{day}T18:31", f"{day}T19:00"):
                    rejected = await call(admin, "POST", "/appointments", {**booking, "starts_at": invalid}, 409)
                    alternatives = rejected["detail"]["alternatives"]
                    self.assertTrue(alternatives)
                    for value in alternatives:
                        starts = datetime.fromisoformat(value)
                        self.assertLess(starts.weekday(), 6)
                        self.assertGreaterEqual(starts.strftime("%H:%M"), "09:00")
                        self.assertLessEqual(starts.strftime("%H:%M"), "18:30")
                        self.assertNotEqual(starts, datetime.fromisoformat(booking["starts_at"]))

                barber = await login("barber1")
                period = f"?start={day}&end={day}"
                self.assertEqual(len(await call(admin, "GET", "/appointments" + period)), 2)
                personal = await call(barber, "GET", "/appointments" + period)
                self.assertEqual([row["id"] for row in personal], [barbers[0]["appointment"]])
                self.assertEqual(personal[0]["customer_phone"], "00000000000")
                self.assertEqual(personal[0]["ends"], f"{day}T19:00:00-03:00")
                await call(barber, "GET", "/barbers", expected=403)
                await call(barber, "GET", "/services", expected=403)
                await call(barber, "GET", "/hours", expected=403)
                await call(barber, "GET", "/business-contact", expected=403)
                await call(barber, "PUT", "/business-contact", {"phone": "+12025550103"}, 403)
                await call(barber, "POST", "/appointments", booking, 403)
                other = "/appointments/" + barbers[1]["appointment"] + "/status"
                own = "/appointments/" + barbers[0]["appointment"] + "/status"
                complete = {"status": "CONCLUIDO"}
                await call(barber, "PATCH", other, complete, 404)
                await call((barber[0], ""), "PATCH", own, complete, 403)
                await call(barber, "PATCH", own, complete)
                self.assertNotIn("revenue_cents", (await call(barber, "GET", "/dashboard" + period))["totals"])
                self.assertEqual((await call(admin, "GET", "/dashboard" + period))["totals"]["revenue_cents"], 5000)
                await call(barber, "POST", "/logout", expected=204)
                await call(barber, "GET", "/me", expected=401)
