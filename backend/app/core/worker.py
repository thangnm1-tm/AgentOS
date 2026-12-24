"""AgentOS 2.1 durable TurnWorker runtime (W2.2, W2.3, W2.5)."""

from __future__ import annotations

import logging
import os
import signal
import threading
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import LeaseLostError
from app.core.idempotency import compute_payload_sha256
from app.core.releases import LOCKED_SOURCE_URL, ReleaseNotFoundError, ReleaseSnapshotError, lookup_release
from app.core.state_machine import transition_turn
from app.core.turn_service import DIRECT_LOOKUP_NOTICE
from app.db.models import Turn, TurnStepResult
from app.db.session import WorkerSessionLocal

logger = logging.getLogger(__name__)

STEP_FETCH_RELEASE = "fetch_release_metadata"
STEP_RENDER_REPORT = "render_technical_report"
CHECKPOINT_VERSION = 1


class InvalidCheckpoint(Exception):
    """The persisted result cannot safely be reused or recomputed."""


def verified_step(turn: Turn, row: TurnStepResult | None) -> TurnStepResult | None:
    checkpoint = turn.checkpoint_json
    if turn.checkpoint_version != CHECKPOINT_VERSION:
        raise InvalidCheckpoint
    if checkpoint is None and row is None:
        return None
    if not isinstance(checkpoint, dict) or row is None or not isinstance(row.payload_json, dict):
        raise InvalidCheckpoint
    source = f"public_github_release:{turn.source_release_id}"
    payload = row.payload_json
    release = payload.get("release")
    attempt = checkpoint.get("attempt_count")
    if not (
        type(checkpoint.get("version")) is int
        and checkpoint["version"] == CHECKPOINT_VERSION
        and checkpoint.get("phase") == "report_pending"
        and checkpoint.get("step") == row.step_name == STEP_FETCH_RELEASE
        and checkpoint.get("source_id") == row.source_id == source
        and checkpoint.get("result_id") == str(row.id)
        and row.workspace_id == turn.workspace_id
        and row.turn_id == turn.id
        and type(attempt) is int
        and 1 <= attempt <= turn.attempt_count <= turn.max_attempts
        and checkpoint.get("max_attempts") == turn.max_attempts
        and row.lease_epoch <= turn.lease_epoch
        and payload.get("snapshot_sha256") == turn.snapshot_sha256
        and payload.get("source") == LOCKED_SOURCE_URL
        and isinstance(release, dict)
        and release.get("id") == turn.source_release_id
        and checkpoint.get("result_digest") == row.result_digest == compute_payload_sha256(release)
    ):
        raise InvalidCheckpoint
    return row


class TurnWorker:
    """Least-privilege worker executing queued/reclaimed turns with fencing and checkpoints."""

    def __init__(
        self,
        *,
        worker_id: str | None = None,
        lease_seconds: int | None = None,
        heartbeat_interval_seconds: float | None = None,
        poll_interval_seconds: float | None = None,
    ) -> None:
        settings = get_settings()
        env_worker_id = os.environ.get("AGENTOS_WORKER_ID", "").strip()
        self.worker_id = worker_id or env_worker_id or f"worker-{os.getpid()}-{uuid4().hex[:8]}"

        resolved_lease = lease_seconds if lease_seconds is not None else settings.worker_lease_seconds
        if resolved_lease < 1:
            raise ValueError("lease_seconds must be at least 1")
        self.lease_seconds = int(resolved_lease)

        resolved_heartbeat = (
            heartbeat_interval_seconds
            if heartbeat_interval_seconds is not None
            else settings.worker_heartbeat_interval_seconds
        )
        if resolved_heartbeat <= 0.0:
            raise ValueError("heartbeat_interval_seconds must be positive")
        self.heartbeat_interval_seconds = float(resolved_heartbeat)

        resolved_poll = (
            poll_interval_seconds
            if poll_interval_seconds is not None
            else settings.worker_poll_interval_seconds
        )
        if resolved_poll <= 0.0:
            raise ValueError("poll_interval_seconds must be positive")
        self.poll_interval_seconds = float(resolved_poll)

        self.disable_heartbeat = False

    def _before_commit(self, step: str, turn_id: UUID, epoch: int, release_id: int | None = None) -> None:
        """Boundary after external reads and before the fenced write."""

    def _after_commit(self, step: str) -> None:
        """Boundary after durable commit, outside the database transaction."""

    def claim_next_turn(self, db: Session) -> dict[str, Any] | None:
        """Atomically claim the oldest queued or lease-expired running turn."""
        with db.begin():
            stmt = (
                select(Turn)
                .where(
                    or_(
                        Turn.status == "queued",
                        and_(Turn.status == "running", Turn.lease_expires_at <= func.now()),
                    )
                )
                .order_by(Turn.created_at.asc(), Turn.id.asc())
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            turn = db.scalar(stmt)
            if turn is None:
                return None

            if turn.cancel_requested:
                transition_turn(
                    db,
                    turn=turn,
                    to_status="cancelled",
                    actor="worker",
                    event_type="turn_cancelled",
                    expected_status=turn.status,
                    expected_revision=turn.revision,
                    lease_epoch=turn.lease_epoch,
                    payload={"reason": "cancel_requested_before_execution"},
                    extra_updates={
                        "lease_owner": None,
                        "lease_expires_at": None,
                    },
                )
                return None

            if turn.status == "running" and turn.attempt_count >= turn.max_attempts:
                transition_turn(
                    db,
                    turn=turn,
                    to_status="failed",
                    actor="worker",
                    event_type="turn_failed",
                    expected_status="running",
                    expected_revision=turn.revision,
                    lease_epoch=turn.lease_epoch,
                    payload={"error_code": "MAX_ATTEMPTS_EXCEEDED"},
                    extra_updates={
                        "lease_owner": None,
                        "lease_expires_at": None,
                        "error_code": "MAX_ATTEMPTS_EXCEEDED",
                        "error_detail": "Exceeded maximum worker attempts",
                    },
                )
                return None

            event_type = "turn_claimed" if turn.status == "queued" else "lease_reclaimed"
            new_epoch = turn.lease_epoch + 1
            new_attempts = turn.attempt_count + 1
            lease_expires_expr = func.now() + text("make_interval(secs => :lease_secs)").bindparams(
                lease_secs=self.lease_seconds
            )

            transition_turn(
                db,
                turn=turn,
                to_status="running",
                actor="worker",
                event_type=event_type,
                expected_status=turn.status,
                expected_revision=turn.revision,
                lease_epoch=new_epoch,
                payload={
                    "worker_id": self.worker_id,
                    "lease_epoch": new_epoch,
                    "attempt_count": new_attempts,
                },
                extra_updates={
                    "lease_owner": self.worker_id,
                    "lease_epoch": new_epoch,
                    "lease_expires_at": lease_expires_expr,
                    "attempt_count": new_attempts,
                },
            )

            return {
                "workspace_id": turn.workspace_id,
                "turn_id": turn.id,
                "lease_epoch": new_epoch,
                "source_release_id": turn.source_release_id,
                "attempt_count": new_attempts,
                "max_attempts": turn.max_attempts,
            }

    def renew_lease(
        self,
        db: Session,
        *,
        workspace_id: UUID,
        turn_id: UUID,
        lease_epoch: int,
    ) -> None:
        """Conditionally extend the active lease only if owner, epoch, and expiry still match."""
        with db.begin():
            updated_id = db.execute(
                update(Turn)
                .where(
                    Turn.workspace_id == workspace_id,
                    Turn.id == turn_id,
                    Turn.status == "running",
                    Turn.lease_owner == self.worker_id,
                    Turn.lease_epoch == lease_epoch,
                    Turn.lease_expires_at > func.clock_timestamp(),
                )
                .values(
                    lease_expires_at=func.now()
                    + text("make_interval(secs => :lease_secs)").bindparams(lease_secs=self.lease_seconds),
                    updated_at=func.now(),
                )
                .returning(Turn.id)
            ).scalar_one_or_none()
            if updated_id is None:
                raise LeaseLostError("Lease lost or expired")

    def _lock_and_verify_lease(
        self,
        db: Session,
        workspace_id: UUID,
        turn_id: UUID,
        lease_epoch: int,
    ) -> Turn:
        turn = db.scalar(
            select(Turn).where(Turn.workspace_id == workspace_id, Turn.id == turn_id).with_for_update()
        )
        db_now = db.execute(select(func.clock_timestamp())).scalar_one()
        if (
            turn is None
            or turn.status != "running"
            or turn.lease_owner != self.worker_id
            or turn.lease_epoch != lease_epoch
            or turn.lease_expires_at is None
            or turn.lease_expires_at <= db_now
        ):
            raise LeaseLostError("Stale or lost lease")
        return turn

    def _heartbeat_loop(
        self,
        *,
        workspace_id: UUID,
        turn_id: UUID,
        lease_epoch: int,
        stop_event: threading.Event,
        lost_event: threading.Event,
    ) -> None:
        while not stop_event.wait(self.heartbeat_interval_seconds):
            try:
                with WorkerSessionLocal() as hb_db:
                    self.renew_lease(
                        hb_db,
                        workspace_id=workspace_id,
                        turn_id=turn_id,
                        lease_epoch=lease_epoch,
                    )
            except LeaseLostError:
                logger.warning(
                    "worker_lease_lost worker_id=%s turn_id=%s lease_epoch=%s",
                    self.worker_id,
                    turn_id,
                    lease_epoch,
                )
                lost_event.set()
                return
            except Exception as exc:
                logger.warning(
                    "worker_heartbeat_error worker_id=%s turn_id=%s lease_epoch=%s error_type=%s",
                    self.worker_id,
                    turn_id,
                    lease_epoch,
                    type(exc).__name__,
                )

    def _load_valid_step1_checkpoint(
        self,
        *,
        workspace_id: UUID,
        turn_id: UUID,
    ) -> UUID | None:
        with WorkerSessionLocal() as db:
            with db.begin():
                turn = db.scalar(select(Turn).where(Turn.workspace_id == workspace_id, Turn.id == turn_id))
                if turn is None:
                    raise LeaseLostError("Turn no longer exists")
                row = db.scalar(
                    select(TurnStepResult).where(
                        TurnStepResult.workspace_id == workspace_id,
                        TurnStepResult.turn_id == turn_id,
                        TurnStepResult.step_name == STEP_FETCH_RELEASE,
                    )
                )
                result = verified_step(turn, row)
                return result.id if result is not None else None

    def _fail_turn_safely(
        self,
        *,
        workspace_id: UUID,
        turn_id: UUID,
        lease_epoch: int,
        error_code: str,
        error_detail: str,
    ) -> str:
        try:
            with WorkerSessionLocal() as db:
                with db.begin():
                    turn = self._lock_and_verify_lease(db, workspace_id, turn_id, lease_epoch)
                    if turn.cancel_requested:
                        transition_turn(
                            db,
                            turn=turn,
                            to_status="cancelled",
                            actor="worker",
                            event_type="turn_cancelled",
                            expected_status="running",
                            expected_revision=turn.revision,
                            lease_epoch=lease_epoch,
                            payload={"reason": "cancel_requested_before_failure"},
                            extra_updates={"lease_owner": None, "lease_expires_at": None},
                        )
                        return "cancelled"
                    transition_turn(
                        db,
                        turn=turn,
                        to_status="failed",
                        actor="worker",
                        event_type="turn_failed",
                        expected_status="running",
                        expected_revision=turn.revision,
                        lease_epoch=lease_epoch,
                        payload={"error_code": error_code},
                        extra_updates={
                            "lease_owner": None,
                            "lease_expires_at": None,
                            "error_code": error_code,
                            "error_detail": error_detail,
                        },
                    )
                    return "failed"
        except LeaseLostError:
            logger.warning(
                "worker_fail_aborted_lease_lost worker_id=%s turn_id=%s lease_epoch=%s",
                self.worker_id,
                turn_id,
                lease_epoch,
            )

            return "lease_lost"

    def _run_step1_fetch_release(
        self,
        *,
        workspace_id: UUID,
        turn_id: UUID,
        lease_epoch: int,
        source_release_id: int,
    ) -> tuple[str, UUID | None]:
        reused_result_id = self._load_valid_step1_checkpoint(
            workspace_id=workspace_id,
            turn_id=turn_id,
        )
        if reused_result_id is not None:
            return "continue", reused_result_id

        release, source_url, snapshot_sha256 = lookup_release(source_release_id)
        self._before_commit(STEP_FETCH_RELEASE, turn_id, lease_epoch, source_release_id)
        with WorkerSessionLocal() as db:
            with db.begin():
                turn = self._lock_and_verify_lease(db, workspace_id, turn_id, lease_epoch)
                if turn.cancel_requested:
                    transition_turn(
                        db,
                        turn=turn,
                        to_status="cancelled",
                        actor="worker",
                        event_type="turn_cancelled",
                        expected_status="running",
                        expected_revision=turn.revision,
                        lease_epoch=lease_epoch,
                        payload={
                            "reason": "cancel_requested_before_step_commit",
                            "step": STEP_FETCH_RELEASE,
                        },
                        extra_updates={
                            "lease_owner": None,
                            "lease_expires_at": None,
                        },
                    )
                    return "cancelled", None

                step_row = db.scalar(
                    select(TurnStepResult).where(
                        TurnStepResult.workspace_id == workspace_id,
                        TurnStepResult.turn_id == turn_id,
                        TurnStepResult.step_name == STEP_FETCH_RELEASE,
                    )
                )
                if (
                    step_row is not None
                    or turn.checkpoint_json is not None
                    or snapshot_sha256 != turn.snapshot_sha256
                ):
                    raise InvalidCheckpoint
                result_digest = compute_payload_sha256(release)
                source_id = f"public_github_release:{release['id']}"
                step_row = TurnStepResult(
                    id=uuid4(),
                    workspace_id=workspace_id,
                    turn_id=turn_id,
                    step_name=STEP_FETCH_RELEASE,
                    source_id=source_id,
                    result_digest=result_digest,
                    payload_json={
                        "release": release,
                        "source": source_url,
                        "snapshot_sha256": snapshot_sha256,
                    },
                    lease_epoch=lease_epoch,
                )
                db.add(step_row)
                db.flush()

                result_id = step_row.id
                result_digest = step_row.result_digest
                source_id = step_row.source_id
                checkpoint_data: dict[str, Any] = {
                    "version": CHECKPOINT_VERSION,
                    "phase": "report_pending",
                    "step": STEP_FETCH_RELEASE,
                    "source_id": source_id,
                    "result_id": str(result_id),
                    "result_digest": result_digest,
                    "attempt_count": turn.attempt_count,
                    "max_attempts": turn.max_attempts,
                }
                transition_turn(
                    db,
                    turn=turn,
                    to_status="running",
                    actor="worker",
                    event_type="step_committed",
                    expected_status="running",
                    expected_revision=turn.revision,
                    lease_epoch=lease_epoch,
                    payload={
                        "step": STEP_FETCH_RELEASE,
                        "result_id": str(result_id),
                        "result_digest": result_digest,
                        "source_id": source_id,
                    },
                    extra_updates={
                        "checkpoint_json": checkpoint_data,
                        "checkpoint_version": CHECKPOINT_VERSION,
                    },
                )

        self._after_commit(STEP_FETCH_RELEASE)

        return "continue", result_id

    def _run_step2_render_report(
        self,
        *,
        workspace_id: UUID,
        turn_id: UUID,
        lease_epoch: int,
        step_result_id: UUID,
    ) -> str:
        with WorkerSessionLocal() as db:
            with db.begin():
                step_row = db.scalar(
                    select(TurnStepResult).where(
                        TurnStepResult.workspace_id == workspace_id,
                        TurnStepResult.turn_id == turn_id,
                        TurnStepResult.id == step_result_id,
                        TurnStepResult.step_name == STEP_FETCH_RELEASE,
                    )
                )
                active_turn = db.scalar(
                    select(Turn).where(Turn.id == turn_id, Turn.workspace_id == workspace_id)
                )
                if active_turn is None or step_row is None or verified_step(active_turn, step_row) is None:
                    raise InvalidCheckpoint
                step_id_str = str(step_row.id)
                step_digest = step_row.result_digest
                step_source_id = step_row.source_id
                result_json: dict[str, Any] = {
                    "result_id": step_id_str,
                    "result_digest": step_digest,
                    "source_id": step_source_id,
                    "release": step_row.payload_json["release"],
                    "source": step_row.payload_json["source"],
                    "snapshot_sha256": step_row.payload_json["snapshot_sha256"],
                    "ai_used": False,
                    "notice": DIRECT_LOOKUP_NOTICE,
                }

        self._before_commit(STEP_RENDER_REPORT, turn_id, lease_epoch)
        with WorkerSessionLocal() as db:
            with db.begin():
                turn = self._lock_and_verify_lease(db, workspace_id, turn_id, lease_epoch)
                if turn.cancel_requested:
                    transition_turn(
                        db,
                        turn=turn,
                        to_status="cancelled",
                        actor="worker",
                        event_type="turn_cancelled",
                        expected_status="running",
                        expected_revision=turn.revision,
                        lease_epoch=lease_epoch,
                        payload={
                            "reason": "cancel_requested_before_step_commit",
                            "step": STEP_RENDER_REPORT,
                        },
                        extra_updates={
                            "lease_owner": None,
                            "lease_expires_at": None,
                        },
                    )
                    return "cancelled"

                completed_checkpoint: dict[str, Any] = {
                    "version": CHECKPOINT_VERSION,
                    "phase": "completed",
                    "step": STEP_RENDER_REPORT,
                    "source_id": step_source_id,
                    "result_id": step_id_str,
                    "result_digest": step_digest,
                    "attempt_count": turn.attempt_count,
                    "max_attempts": turn.max_attempts,
                }
                transition_turn(
                    db,
                    turn=turn,
                    to_status="completed",
                    actor="worker",
                    event_type="turn_completed",
                    expected_status="running",
                    expected_revision=turn.revision,
                    lease_epoch=lease_epoch,
                    payload={
                        "step": STEP_RENDER_REPORT,
                        "result_id": step_id_str,
                        "result_digest": step_digest,
                    },
                    extra_updates={
                        "result_json": result_json,
                        "checkpoint_json": completed_checkpoint,
                        "checkpoint_version": CHECKPOINT_VERSION,
                        "lease_owner": None,
                        "lease_expires_at": None,
                    },
                )
                return "completed"

    def process_claimed_turn(self, claimed: dict[str, Any]) -> str:
        """Execute a claimed turn through checkpointed steps with background lease renewal."""
        workspace_id: UUID = claimed["workspace_id"]
        turn_id: UUID = claimed["turn_id"]
        lease_epoch: int = int(claimed["lease_epoch"])
        source_release_id: int = int(claimed["source_release_id"])

        hb_stop = threading.Event()
        lost_event = threading.Event()
        hb_thread: threading.Thread | None = None
        if not self.disable_heartbeat:
            hb_thread = threading.Thread(
                target=self._heartbeat_loop,
                kwargs={
                    "workspace_id": workspace_id,
                    "turn_id": turn_id,
                    "lease_epoch": lease_epoch,
                    "stop_event": hb_stop,
                    "lost_event": lost_event,
                },
                name=f"hb-{turn_id}",
                daemon=True,
            )
            hb_thread.start()

        try:
            step1_status, step_result_id = self._run_step1_fetch_release(
                workspace_id=workspace_id,
                turn_id=turn_id,
                lease_epoch=lease_epoch,
                source_release_id=source_release_id,
            )
            if step1_status == "cancelled" or step_result_id is None:
                return "cancelled"

            return self._run_step2_render_report(
                workspace_id=workspace_id,
                turn_id=turn_id,
                lease_epoch=lease_epoch,
                step_result_id=step_result_id,
            )
        except LeaseLostError:
            logger.warning(
                "worker_aborted_lease_lost worker_id=%s turn_id=%s lease_epoch=%s",
                self.worker_id,
                turn_id,
                lease_epoch,
            )
            return "lease_lost"
        except InvalidCheckpoint:
            return self._fail_turn_safely(
                workspace_id=workspace_id,
                turn_id=turn_id,
                lease_epoch=lease_epoch,
                error_code="CHECKPOINT_INCOMPATIBLE",
                error_detail="Review persisted source and checkpoint",
            )
        except ReleaseSnapshotError:
            return self._fail_turn_safely(
                workspace_id=workspace_id,
                turn_id=turn_id,
                lease_epoch=lease_epoch,
                error_code="SOURCE_SNAPSHOT_INVALID",
                error_detail="Source snapshot unavailable or integrity check failed",
            )
        except ReleaseNotFoundError:
            return self._fail_turn_safely(
                workspace_id=workspace_id,
                turn_id=turn_id,
                lease_epoch=lease_epoch,
                error_code="RELEASE_NOT_FOUND",
                error_detail="Release ID was not found in the locked snapshot",
            )
        finally:
            hb_stop.set()
            if hb_thread is not None:
                hb_thread.join(timeout=2.0)

    def run_once(self) -> str | None:
        """Claim and process a single turn, returning its outcome or None if idle."""
        with WorkerSessionLocal() as db:
            claimed = self.claim_next_turn(db)
        if claimed is None:
            return None
        return self.process_claimed_turn(claimed)

    def run_forever(self, stop_event: threading.Event | None = None) -> None:
        """Continuously poll and execute turns until SIGTERM, SIGINT, or stop_event."""
        effective_stop = stop_event if stop_event is not None else threading.Event()
        previous_handlers: dict[signal.Signals, Any] = {}
        install_signals = threading.current_thread() is threading.main_thread()

        if install_signals:

            def _handle_stop(_signum: int, _frame: Any) -> None:
                effective_stop.set()

            for sig in (signal.SIGTERM, signal.SIGINT):
                previous_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, _handle_stop)

        try:
            while not effective_stop.is_set():
                try:
                    outcome = self.run_once()
                except Exception as exc:
                    logger.warning(
                        "worker_loop_error worker_id=%s error_type=%s",
                        self.worker_id,
                        type(exc).__name__,
                    )
                    effective_stop.wait(self.poll_interval_seconds)
                    continue

                if outcome is None:
                    effective_stop.wait(self.poll_interval_seconds)
        finally:
            if install_signals:
                for sig, prev in previous_handlers.items():
                    signal.signal(sig, prev)


def main() -> int:
    """CLI entrypoint for running the AgentOS 2.1 TurnWorker."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    worker = TurnWorker()
    worker.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
