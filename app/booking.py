from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    duration_minutes: int | None
    price_cents: int | None = None


@dataclass(frozen=True)
class Barber:
    id: str
    name: str


@dataclass(frozen=True)
class Appointment:
    id: str
    service_id: str
    barber_id: str
    starts_at: datetime


class BookingError(Exception):
    """Erro de negócio do agendamento."""


class SlotUnavailable(BookingError):
    """Horário indisponível para o serviço e barbeiro escolhidos."""

    def __init__(self, message: str, alternatives: list[datetime] | None = None):
        super().__init__(message)
        self.alternatives = alternatives or []


class AppointmentNotFound(BookingError):
    """Agendamento inexistente para o cliente informado."""


class Booking(Protocol):
    async def list_services(self) -> list[Service]: ...

    async def list_barbers(self, service_id: str) -> list[Barber]: ...

    async def list_available_slots(
        self, service_id: str, barber_id: str, day: date
    ) -> list[datetime]: ...

    async def book(
        self, customer_id: str, service_id: str, barber_id: str, starts_at: datetime
    ) -> Appointment:
        """Confirma a disponibilidade e reserva o horário em uma operação atômica."""
        ...

    async def cancel(self, customer_id: str, appointment_id: str) -> None:
        """Cancela um agendamento pertencente ao cliente."""
        ...

    async def reschedule(
        self, customer_id: str, appointment_id: str, starts_at: datetime
    ) -> Appointment:
        """Move o agendamento do cliente de forma atômica, mantendo o horário anterior em caso de falha."""
        ...
