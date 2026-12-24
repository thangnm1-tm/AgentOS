"""Process boundaries for isolated integration runs. Never packaged with the app."""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from app.core.worker import STEP_FETCH_RELEASE, TurnWorker


def _append_source_read_log(
    log_path: Path | None,
    *,
    worker_id: str,
    turn_id: UUID,
    lease_epoch: int,
    release_id: int,
) -> None:
    if log_path is None:
        return
    record = {
        "worker_id": worker_id,
        "turn_id": str(turn_id),
        "lease_epoch": lease_epoch,
        "release_id": release_id,
        "utc": datetime.now(UTC).isoformat(),
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, separators=(",", ":")) + "\n")


class ObservedWorker(TurnWorker):
    def __init__(self) -> None:
        super().__init__()
        self.disable_heartbeat = os.environ.get("AGENTOS_WORKER_DISABLE_HEARTBEAT") == "1"

    def process_claimed_turn(self, claimed):
        gate = os.getenv("AGENTOS_CLAIM_GATE")
        if gate:
            Path(gate + ".ready").touch()
            deadline = time.monotonic() + 25
            while not Path(gate).exists():
                if time.monotonic() > deadline:
                    raise TimeoutError("Claim gate never opened")
                time.sleep(0.05)
        return super().process_claimed_turn(claimed)

    def _before_commit(self, step: str, turn_id: UUID, epoch: int, release_id: int | None = None) -> None:
        path = os.getenv("AGENTOS_WORKER_SOURCE_READ_LOG")
        if path and release_id is not None:
            _append_source_read_log(
                Path(path),
                worker_id=self.worker_id,
                turn_id=turn_id,
                lease_epoch=epoch,
                release_id=release_id,
            )
        gate = os.getenv("AGENTOS_STEP_GATE")
        if gate and step == STEP_FETCH_RELEASE:
            Path(gate + ".ready").touch()
            deadline = time.monotonic() + 65
            while not Path(gate).exists():
                if time.monotonic() > deadline:
                    raise TimeoutError("Step gate never opened")
                time.sleep(0.05)
        time.sleep(float(os.getenv("AGENTOS_WORKER_STEP_DELAY_SECONDS", "0")))
        if step == os.getenv("AGENTOS_WORKER_EXIT_BEFORE_COMMIT"):
            os._exit(91)

    def _after_commit(self, step: str) -> None:
        if step == os.getenv("AGENTOS_WORKER_EXIT_AFTER_STEP"):
            os._exit(92)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ObservedWorker().run_forever()
