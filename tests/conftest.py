"""Pytest configuration: force the deterministic offline engine and isolate data.

Every test runs against the mock provider (no network, fully deterministic) with a
throwaway data directory, so the suite is fast and hermetic.
"""

from __future__ import annotations

import os
import tempfile

os.environ["QWENFINITY_FORCE_MOCK"] = "1"
os.environ["QWENFINITY_DATA_DIR"] = tempfile.mkdtemp(prefix="qwenfinity_test_")

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_cortex():
    """Reset the shared Cortex store and telemetry before each test."""
    from qwenfinity.cortex import cortex
    from qwenfinity.common import telemetry

    cortex.clear()
    telemetry.reset()
    yield
    cortex.clear()
