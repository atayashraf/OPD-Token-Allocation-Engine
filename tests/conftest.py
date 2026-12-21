import pytest
from fastapi.testclient import TestClient

from main import app
from src.services.data_store import DataStore, reset_data_store, get_data_store
from src.services.token_allocator import TokenAllocator

DATE = "2026-01-28"


@pytest.fixture
def store() -> DataStore:
    return DataStore()


@pytest.fixture
def allocator(store) -> TokenAllocator:
    return TokenAllocator(store)


@pytest.fixture
def doctor(store):
    return store.create_doctor("Dr. Test", "General Medicine")


@pytest.fixture
def make_slot(store, doctor):
    """Create a slot for the test doctor: make_slot("09:00", "10:00", capacity)."""
    def _make(start="09:00", end="10:00", capacity=3):
        return store.create_slot(doctor.id, start, end, capacity, DATE)
    return _make


@pytest.fixture
def client():
    reset_data_store()
    with TestClient(app) as c:
        yield c
    reset_data_store()
