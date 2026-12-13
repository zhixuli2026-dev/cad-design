"""Offline intent and UI math tests do not require a SolidCraft installation."""

import pytest

from dev import find_cli


@pytest.fixture(scope="module", autouse=True)
def native_dependency(request):
    if request.module.__name__.split(".")[-1] in {"test_service", "test_engine"}:
        find_cli()
