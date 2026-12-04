
from datetime import date, datetime, time, timedelta
import sqlite3
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.auth import ADMIN, BARBER, administrator, current_user, hash_password
from app.booking import SlotUnavailable
from app.booking_service import CLOSE, OPEN
from app.config import ContactPhone
from app.reports import summarize

router = APIRouter(prefix="/api/panel", tags=["Painel"])
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Password = Annotated[str, StringConstraints(min_length=6, max_length=128)]


class BarberInput(BaseModel):
    name: Label
    login: Label
    password: Password | None = None
    active: bool = True


class ServiceInput(BaseModel):
    name: Label
    duration_minutes: int | None = Field(default=None, ge=5, le=720)
    price_cents: int = Field(ge=0, le=100_000_000)
    active: bool = True


class ContactInput(BaseModel):
    phone: ContactPhone


class HoursInput(BaseModel):
    weekday: int = Field(ge=0, le=6)
    opens: time
    closes: time

    @model_validator(mode="after")
    def validate_hours(self):
        for value in (self.opens, self.closes):
            if value.tzinfo is not None or value.second or value.microsecond:
                raise ValueError("Use horários locais no formato HH:MM.")
        if self.closes <= self.opens:
            raise ValueError("O fechamento deve ser posterior à abertura.")
        if self.weekday == 6 or self.opens < OPEN or self.closes > CLOSE:
            raise ValueError("O expediente deve ficar entre 09:00 e 19:00, de segunda a sábado.")
        return self


class AppointmentInput(BaseModel):
    customer_name: Label
    customer_phone: Annotated[str, StringConstraints(strip_whitespace=True, min_length=7, max_length=30,
                                                       pattern=r"^[0-9+(). -]+$")]
    barber_id: Label
    service_id: Label
    starts_at: datetime

    @field_validator("starts_at")
    @classmethod
    def minute_precision(cls, value):
        if value.second or value.microsecond:
            raise ValueError("Informe data e hora com precisão de minutos.")
        return value

    @field_validator("customer_phone")
    @classmethod
    def phone_has_digits(cls, value):
        if not 7 <= sum(char.isdigit() for char in value) <= 15:
            raise ValueError("Informe um telefone com 7 a 15 dígitos.")
        return value


class StatusInput(BaseModel):
    status: Literal["CONCLUIDO", "CANCELADO", "FALTOU"]


def period(booking, start, end):
    if not 0 <= (end - start).days <= 365 or end == date.max:
        raise HTTPException(422, "Informe um período válido de até 366 dias.")
    return booking.bounds(start), booking.bounds(end + timedelta(days=1))


def scope(user):
    return None if user["role"] == ADMIN else user["id"]


@router.get("/settings")
def settings(request: Request, user=Depends(current_user)):
    booking = request.app.state.booking
    now = datetime.now(booking.db.zone)
    return {"today": now.date().isoformat(), "timezone": booking.db.zone.key,
            "utc_offset_minutes": int(now.utcoffset().total_seconds() // 60)}


@router.get("/business-contact", dependencies=[Depends(administrator)])
def business_contact(request: Request):
    with request.app.state.db.connect() as conn:
        row = conn.execute("SELECT phone FROM business_contact WHERE id=1").fetchone()
    return {"phone": row["phone"] if row else request.app.state.settings.panel_contact_phone}


@router.put("/business-contact", dependencies=[Depends(administrator)])
def update_business_contact(data: ContactInput, request: Request):
    with request.app.state.db.connect(write=True) as conn:
        conn.execute(
            "INSERT INTO business_contact VALUES (1,?) ON CONFLICT(id) DO UPDATE SET phone=excluded.phone",
            (data.phone,),
        )
    return {"phone": data.phone}


@router.get("/appointments")
def appointments(request: Request, start: date, end: date, user=Depends(current_user)):
    booking = request.app.state.booking
    lower, upper = period(booking, start, end)
    with booking.db.connect() as conn:
        rows = conn.execute(
            """SELECT p.id,p.starts,p.ends,p.status,p.service_name,a.name AS barber_name,
                      c.name AS customer_name,c.phone AS customer_phone
               FROM appointments p JOIN accounts a ON a.id=p.barber_id JOIN customers c ON c.id=p.customer_id
               WHERE p.starts>=? AND p.starts<? AND (? IS NULL OR p.barber_id=?) ORDER BY p.starts""",
            (lower, upper, scope(user), scope(user)),
        )
        return [{**dict(row), "starts": booking.local(row["starts"]), "ends": booking.local(row["ends"])}
                for row in rows]


@router.post("/appointments", status_code=201, dependencies=[Depends(administrator)])
def create_appointment(data: AppointmentInput, request: Request):
    booking = request.app.state.booking
    customer = uuid4().hex
    starts_at = data.starts_at
    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=booking.db.zone)
    try:
        with booking.db.connect(write=True) as conn:
            conn.execute("INSERT INTO customers VALUES (?,?,?)", (customer, data.customer_name, data.customer_phone))
            appointment = booking.reserve(conn, customer, data.service_id, data.barber_id, starts_at)
    except SlotUnavailable as exc:
        raise HTTPException(409, {"message": str(exc), "alternatives": [
            value.isoformat() for value in exc.alternatives
        ]}) from exc
    return {"id": appointment.id}


@router.patch("/appointments/{appointment_id}/status")
def update_status(appointment_id: str, data: StatusInput, request: Request, user=Depends(current_user)):
    with request.app.state.db.connect(write=True) as conn:
        row = conn.execute(
            "SELECT status FROM appointments WHERE id=? AND (? IS NULL OR barber_id=?)",
            (appointment_id, scope(user), scope(user)),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Agendamento não encontrado.")
        if row["status"] not in ("AGENDADO", data.status):
            raise HTTPException(409, "O atendimento já foi encerrado.")
        conn.execute("UPDATE appointments SET status=? WHERE id=?", (data.status, appointment_id))
    return {"status": data.status}


@router.get("/dashboard")
def dashboard(request: Request, start: date, end: date, user=Depends(current_user)):
    booking = request.app.state.booking
    lower, upper = period(booking, start, end)
    with booking.db.connect() as conn:
        data = summarize(conn, lower, upper, scope(user))
    if user["role"] == BARBER:
        data["totals"].pop("revenue_cents")
        data.pop("barbers")
    return data


@router.get("/barbers", dependencies=[Depends(administrator)])
def barbers(request: Request):
    with request.app.state.db.connect() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT id,name,login,active,password<>'' AS has_password FROM accounts WHERE role=? ORDER BY name",
            (BARBER,),
        )]


def save_barber(request, data, barber_id=None):
    if barber_id is None and data.password is None:
        raise HTTPException(422, "Informe uma senha inicial.")
    password = hash_password(data.password) if data.password is not None else None
    try:
        with request.app.state.db.connect(write=True) as conn:
            if barber_id is None:
                barber_id = uuid4().hex
                conn.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?)",
                             (barber_id, data.name, data.login.casefold(), password, BARBER, data.active))
            else:
                result = conn.execute(
                    """UPDATE accounts SET name=?,login=?,password=COALESCE(?,password),active=?
                       WHERE id=? AND role=?""",
                    (data.name, data.login.casefold(), password, data.active, barber_id, BARBER),
                )
                if not result.rowcount:
                    raise HTTPException(404, "Barbeiro não encontrado.")
                if password or not data.active:
                    conn.execute("DELETE FROM sessions WHERE account_id=?", (barber_id,))
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Esse login já está em uso.") from exc
    return {"id": barber_id}


@router.post("/barbers", status_code=201, dependencies=[Depends(administrator)])
def add_barber(data: BarberInput, request: Request):
    return save_barber(request, data)


@router.put("/barbers/{barber_id}", dependencies=[Depends(administrator)])
def edit_barber(barber_id: str, data: BarberInput, request: Request):
    return save_barber(request, data, barber_id)


@router.get("/subscription-plans", dependencies=[Depends(administrator)])
def subscription_plans(request: Request):
    with request.app.state.db.connect() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT id,name,monthly_price_cents FROM subscription_plans ORDER BY name"
        )]


@router.get("/services", dependencies=[Depends(administrator)])
def services(request: Request):
    with request.app.state.db.connect() as conn:
        return [dict(row) for row in conn.execute(
            """SELECT id,name,NULLIF(duration_minutes,0) AS duration_minutes,price_cents,active
               FROM services ORDER BY name"""
        )]


@router.post("/services", status_code=201, dependencies=[Depends(administrator)])
def add_service(data: ServiceInput, request: Request):
    service_id = uuid4().hex
    with request.app.state.db.connect(write=True) as conn:
        conn.execute("INSERT INTO services VALUES (?,?,?,?,?)",
                     (service_id, data.name, data.duration_minutes or 0, data.price_cents, data.active))
    return {"id": service_id}


@router.put("/services/{service_id}", dependencies=[Depends(administrator)])
def edit_service(service_id: str, data: ServiceInput, request: Request):
    with request.app.state.db.connect(write=True) as conn:
        result = conn.execute("UPDATE services SET name=?,duration_minutes=?,price_cents=?,active=? WHERE id=?",
                              (data.name, data.duration_minutes or 0, data.price_cents, data.active, service_id))
        if not result.rowcount:
            raise HTTPException(404, "Serviço não encontrado.")
    return {"id": service_id}


@router.get("/hours", dependencies=[Depends(administrator)])
def hours(request: Request):
    with request.app.state.db.connect() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM hours ORDER BY weekday")]


@router.put("/hours", dependencies=[Depends(administrator)])
def update_hours(data: list[HoursInput], request: Request):
    if len(data) != len({item.weekday for item in data}):
        raise HTTPException(422, "Cada dia deve ter apenas um intervalo de funcionamento.")
    with request.app.state.db.connect(write=True) as conn:
        conn.execute("DELETE FROM hours")
        conn.executemany("INSERT INTO hours VALUES (?,?,?)",
                         [(item.weekday, item.opens.isoformat(timespec="minutes"),
                           item.closes.isoformat(timespec="minutes")) for item in data])
    return {"saved": True}
