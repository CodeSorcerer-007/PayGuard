"""Shared test fixtures using temporary file-backed SQLite databases and deterministic clock."""

from __future__ import annotations

from pathlib import Path

import pytest

from payguard.clock import FrozenClock
from payguard.config import load_settings
from payguard.service import PayGuardService
from payguard.signer import SimulatorSignerTransport

# Test clock: 2026-12-29 15:00:00 IST == 1798536600 UTC
TEST_EPOCH_1500_IST = 1798536600


@pytest.fixture()
def clock() -> FrozenClock:
    return FrozenClock(TEST_EPOCH_1500_IST)


@pytest.fixture()
def svc(tmp_path: Path, clock: FrozenClock):
    cfg = load_settings(data_dir=tmp_path / "ws", signer_mode="simulator", demo_mode=True)
    service = PayGuardService(cfg, clock=clock)
    yield service
    service.close()


@pytest.fixture()
def sim(svc: PayGuardService) -> SimulatorSignerTransport:
    assert isinstance(svc.transport, SimulatorSignerTransport)
    return svc.transport


def approve_limit(
    svc: PayGuardService,
    sim: SimulatorSignerTransport,
    *,
    amount_paise: int = 79999,
    inclusive_limit: bool = False,
    uses: int = 1,
    seller_id: str = "redbus_demo",
    purpose: str = "BUS",
    origin: str = "CHE",
    destination: str = "BLR",
    travel_date: str | None = None,
    passengers: int = 1,
    ttl_seconds: int = 300,
    review_seconds: int = 60,
) -> dict:
    chl = svc.create_limit_challenge(
        seller_id=seller_id,
        purpose=purpose,
        origin=origin,
        destination=destination,
        travel_date=travel_date,
        passengers=passengers,
        amount_paise=amount_paise,
        inclusive_limit=inclusive_limit,
        uses=uses,
        ttl_seconds=ttl_seconds,
        review_seconds=review_seconds,
    )
    # Require viewing all 3 pages first!
    ok_early, msg_early = sim.sim_press_approve()
    assert not ok_early
    assert "3 OLED pages" in msg_early
    sim.sim_press_details()
    sim.sim_press_details()
    ok, _ = sim.sim_press_approve()
    assert ok
    perms = svc.list_permissions()
    return next(p for p in perms if p["challenge_id"] == chl["challenge_id"])
