"""Внешние системы: поиск рейсов, поиск отелей, бронирование.

Это заглушки. Агент знает только интерфейс (Protocol), поэтому реальный сервис
подключается заменой объекта внизу файла. Провайдеры со сбоями нужны, чтобы
показать повторы чтения, кэш успешных результатов и деградацию.
"""

import asyncio
import random
import uuid
from typing import Protocol

_AIRLINES = ["AeroLumen", "Northwind Air", "BlueArc Airways", "Continental Skyline"]
_HOTEL_NAMES = ["Harbor View Inn", "The Old Quarter Hotel", "Meridian Suites", "Garden Court Hotel"]


class FlightProvider(Protocol):
    async def search(self, destination: str, depart_date: str, return_date: str, party_size: int) -> str: ...


class HotelProvider(Protocol):
    async def search(self, destination: str, check_in: str, check_out: str, party_size: int) -> str: ...


class BookingProvider(Protocol):
    async def reserve(self, destination: str, dates: str, flight: str, hotel: str) -> str: ...


def _hotel_options() -> str:
    return "\n".join(
        f"{name}: ${random.randint(60, 320)}/night, rating {round(random.uniform(3.5, 4.9), 1)}"
        for name in random.sample(_HOTEL_NAMES, k=2)
    )


class MockFlightProvider:
    async def search(self, destination: str, depart_date: str, return_date: str, party_size: int = 1) -> str:
        return "\n".join(
            f"{airline}: ${random.randint(180, 850) * party_size} total, ~{random.randint(2, 14)}h flight time"
            for airline in random.sample(_AIRLINES, k=3)
        )


class MockHotelProvider:
    async def search(self, destination: str, check_in: str, check_out: str, party_size: int = 1) -> str:
        return _hotel_options()


class ErrorFlightProvider:
    """Всегда отвечает ошибкой: сервис лежит, повторы не помогут."""

    async def search(self, destination: str, depart_date: str, return_date: str, party_size: int = 1) -> str:
        await asyncio.sleep(0.1)
        raise TimeoutError("Resource was busy, ask again")


class SingleErrorHotelProvider:
    """Первый запрос по направлению падает, второй проходит. В кэш попадает только успех."""

    def __init__(self):
        self._failed_once: set[str] = set()
        self._cache: dict[str, str] = {}

    async def search(self, destination: str, check_in: str, check_out: str, party_size: int = 1) -> str:
        if destination in self._cache:
            return self._cache[destination]

        if destination not in self._failed_once:
            self._failed_once.add(destination)
            await asyncio.sleep(0.1)
            raise TimeoutError("Resource was busy, ask again")

        result = _hotel_options()
        self._cache[destination] = result
        return result


class MockBookingProvider:
    async def reserve(self, destination: str, dates: str, flight: str, hotel: str) -> str:
        return f"TRIP-{uuid.uuid4().hex[:8].upper()}"


flight_provider: FlightProvider = MockFlightProvider()
hotel_provider: HotelProvider = SingleErrorHotelProvider()
booking_provider: BookingProvider = MockBookingProvider()
