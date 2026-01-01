"""pytest configuration for Surdantic tests."""

import asyncio
from typing import AsyncGenerator, Generator

import pytest
import pytest_asyncio

from surdantic import Surdantic, SurdanticConfig
from surdantic.db import SurrealClient
from surdantic.model.base import Model, _model_registry


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create an event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def test_config() -> SurdanticConfig:
    """Create a test configuration."""
    return SurdanticConfig(
        surreal_url="ws://localhost:8000/rpc",
        surreal_namespace="test",
        surreal_database="test",
        surreal_user="root",
        surreal_password="root",
        debug=True,
        jwt_secret="test-secret-key",
    )


@pytest_asyncio.fixture(scope="function")
async def db(test_config: SurdanticConfig) -> AsyncGenerator[SurrealClient, None]:
    """Create and connect to a test database."""
    client = SurrealClient(test_config)
    await client.connect()
    _model_registry.set_db(client)

    yield client

    # Cleanup: delete all test data
    # Note: In a real test setup, you'd use a separate test database
    await client.disconnect()


@pytest_asyncio.fixture(scope="function")
async def app(test_config: SurdanticConfig, db: SurrealClient) -> Surdantic:
    """Create a test Surdantic application."""
    app = Surdantic(config=test_config)
    app.db = db
    return app


@pytest.fixture
def anyio_backend() -> str:
    """Use asyncio for anyio."""
    return "asyncio"
