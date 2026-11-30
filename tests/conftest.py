import pytest
from dotenv import load_dotenv

from src import providers
from src.observability import tracer

load_dotenv()


@pytest.fixture(autouse=True)
def _isolate():
    """Каждый тест ставит нужных провайдеров сам, после теста всё возвращается как было."""
    original = (providers.flight_provider, providers.hotel_provider, providers.booking_provider)
    tracer.reset()
    yield
    providers.flight_provider, providers.hotel_provider, providers.booking_provider = original
