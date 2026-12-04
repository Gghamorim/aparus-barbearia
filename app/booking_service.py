
from datetime import date, datetime, time, timedelta
from uuid import uuid4

from app.auth import BARBER
from app.booking import Appointment, AppointmentNotFound, Barber, Service, SlotUnavailable

OPEN = time(9)
CLOSE = time(19)


class BookingService:
    def __init__(self, db):
        self.db = db

    def local(self, stamp):
        return datetime.fromtimestamp(stamp, self.db.zone)

    def bounds(self, day):
        return int(datetime.combine(day, time.min, self.db.zone).timestamp())

    def hours_on(self, conn, day):
        if day.weekday() == 6:
            return None
        hours = conn.execute("SELECT opens,closes FROM hours WHERE weekday=?", (day.weekday(),)).fetchone()
        if hours:
            return (max(OPEN, time.fromisoformat(hours["opens"])),
                    min(CLOSE, time.fromisoformat(hours["closes"])))

    def accepts(self, conn, barber_id, starts_at, duration, exclude=""):
        if starts_at.tzinfo is None or starts_at.utcoffset() is None:
            return False
        local = starts_at.astimezone(self.db.zone)
        hours = self.hours_on(conn, local.date())
        if not hours or duration > 600 or local < datetime.now(self.db.zone):
            return False
        opens, closes = hours
        last_start = datetime.combine(local.date(), closes, self.db.zone) - timedelta(minutes=duration)
        if local.time() < opens or local > last_start:
            return False
        end = local + timedelta(minutes=duration)
        return conn.execute(
            """SELECT 1 FROM appointments WHERE barber_id=? AND status<>'CANCELADO'
               AND starts<? AND ends>? AND id<>? LIMIT 1""",
            (barber_id, int(end.timestamp()), int(local.timestamp()), exclude),
        ).fetchone() is None

    def catalog(self, conn, service_id, barber_id):
        service = conn.execute("SELECT * FROM services WHERE id=? AND active=1", (service_id,)).fetchone()
        barber = conn.execute(
            "SELECT 1 FROM accounts WHERE id=? AND role=? AND active=1",
            (barber_id, BARBER),
        ).fetchone()
        if not service or not barber:
            raise SlotUnavailable("Serviço ou barbeiro indisponível.")
        return service

    async def list_services(self):
        with self.db.connect() as conn:
            rows = conn.execute(
                """SELECT id,name,NULLIF(duration_minutes,0) AS duration_minutes,price_cents
                   FROM services WHERE active=1 ORDER BY name"""
            )
            return [Service(**dict(row)) for row in rows]

    async def list_barbers(self, service_id):
        with self.db.connect() as conn:
            rows = conn.execute(
                """SELECT id,name FROM accounts WHERE role=? AND active=1
                   AND EXISTS(SELECT 1 FROM services WHERE id=? AND active=1 AND duration_minutes>0)
                   ORDER BY name""",
                (BARBER, service_id),
            )
            return [Barber(**dict(row)) for row in rows]

    async def list_available_slots(self, service_id, barber_id, day):
        with self.db.connect() as conn:
            try:
                service = self.catalog(conn, service_id, barber_id)
            except SlotUnavailable:
                return []
            if not service["duration_minutes"]:
                return []
            return list(self.slots_on(conn, barber_id, day, service["duration_minutes"]))

    def slots_on(self, conn, barber_id, day, duration, exclude=""):
        hours = self.hours_on(conn, day)
        if not hours or duration > 600:
            return
        opens, closes = hours
        slot = datetime.combine(day, opens, self.db.zone)
        close = datetime.combine(day, closes, self.db.zone)
        last_start = close - timedelta(minutes=duration)
        while slot <= last_start:
            if self.accepts(conn, barber_id, slot, duration, exclude):
                yield slot
            slot += timedelta(minutes=15)

    def unavailable(self, conn, barber_id, starts_at, duration, exclude=""):
        if starts_at.tzinfo is None or starts_at.utcoffset() is None:
            return SlotUnavailable("Informe o fuso horário do atendimento.")
        local = starts_at.astimezone(self.db.zone)
        day = max(local.date(), datetime.now(self.db.zone).date())
        alternatives = []
        search_days = min(14, (date.max - day).days + 1)
        for offset in range(search_days):
            slots = self.slots_on(conn, barber_id, day + timedelta(days=offset), duration, exclude)
            if offset == 0:
                slots = sorted(slots, key=lambda slot: (abs(slot - local), slot))
            for slot in slots:
                alternatives.append(slot)
                if len(alternatives) == 5:
                    break
            if len(alternatives) == 5:
                break
        return SlotUnavailable("Horário indisponível para este atendimento.", alternatives)

    def reserve(self, conn, customer_id, service_id, barber_id, starts_at):
        service = self.catalog(conn, service_id, barber_id)
        duration = service["duration_minutes"]
        if not duration:
            raise SlotUnavailable("Defina a duração do serviço antes de agendar.")
        if not self.accepts(conn, barber_id, starts_at, duration):
            raise self.unavailable(conn, barber_id, starts_at, duration)
        appointment_id = uuid4().hex
        starts = int(starts_at.timestamp())
        conn.execute(
            """INSERT INTO appointments (id,customer_id,service_id,barber_id,service_name,price_cents,starts,ends)
               VALUES (?,?,?,?,?,?,?,?)""",
            (appointment_id, customer_id, service_id, barber_id, service["name"], service["price_cents"],
             starts, starts + duration * 60),
        )
        return Appointment(appointment_id, service_id, barber_id, self.local(starts))

    async def book(self, customer_id, service_id, barber_id, starts_at):
        with self.db.connect(write=True) as conn:
            if not conn.execute("SELECT 1 FROM customers WHERE id=?", (customer_id,)).fetchone():
                raise AppointmentNotFound("Cliente não cadastrado.")
            return self.reserve(conn, customer_id, service_id, barber_id, starts_at)

    def owned(self, conn, customer_id, appointment_id):
        row = conn.execute(
            "SELECT * FROM appointments WHERE id=? AND customer_id=? AND status='AGENDADO'",
            (appointment_id, customer_id),
        ).fetchone()
        if not row:
            raise AppointmentNotFound("Agendamento não encontrado.")
        return row

    async def cancel(self, customer_id, appointment_id):
        with self.db.connect(write=True) as conn:
            self.owned(conn, customer_id, appointment_id)
            conn.execute("UPDATE appointments SET status='CANCELADO' WHERE id=?", (appointment_id,))

    async def reschedule(self, customer_id, appointment_id, starts_at):
        with self.db.connect(write=True) as conn:
            row = self.owned(conn, customer_id, appointment_id)
            self.catalog(conn, row["service_id"], row["barber_id"])
            duration_seconds = row["ends"] - row["starts"]
            duration = duration_seconds // 60
            if not self.accepts(conn, row["barber_id"], starts_at, duration, appointment_id):
                raise self.unavailable(conn, row["barber_id"], starts_at, duration, appointment_id)
            starts = int(starts_at.timestamp())
            conn.execute("UPDATE appointments SET starts=?,ends=? WHERE id=?",
                         (starts, starts + duration_seconds, appointment_id))
            return Appointment(appointment_id, row["service_id"], row["barber_id"], self.local(starts))
