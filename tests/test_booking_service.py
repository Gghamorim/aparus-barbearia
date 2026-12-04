
from datetime import datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.booking import AppointmentNotFound, SlotUnavailable
from app.booking_service import BookingService
from app.db import Database


class BookingServiceTest(unittest.IsolatedAsyncioTestCase):
    async def test_overlap_reschedule_and_cancellation(self):
        with TemporaryDirectory() as temp:
            db = Database(Path(temp) / "test.sqlite")
            db.initialize()
            booking = BookingService(db)
            today = datetime.now(db.zone).date()
            day = today + timedelta(days=7 - today.weekday())
            start = datetime.combine(day, time(9), db.zone)
            with db.connect(write=True) as conn:
                conn.execute("INSERT INTO accounts VALUES ('b','Teste','teste','unused','BARBEIRO',1)")
                conn.execute("INSERT INTO customers VALUES ('c','Sintético','00000000000')")
                conn.execute("INSERT INTO services VALUES ('s','Teste',30,0,1)")
            first = await booking.book("c", "s", "b", start)
            second = await booking.book("c", "s", "b", start + timedelta(hours=1))
            with self.assertRaises(SlotUnavailable) as rejected:
                await booking.reschedule("c", first.id, second.starts_at)
            self.assertTrue(rejected.exception.alternatives)
            self.assertNotIn(second.starts_at, rejected.exception.alternatives)
            slots = await booking.list_available_slots("s", "b", day)
            self.assertNotIn(start, slots)
            self.assertIn(start + timedelta(minutes=30), slots)
            with self.assertRaises(AppointmentNotFound):
                await booking.cancel("outro", first.id)
            await booking.cancel("c", first.id)
            moved = await booking.reschedule("c", second.id, start)
            self.assertEqual(moved.starts_at, start)
            self.assertEqual(moved.id, second.id)
