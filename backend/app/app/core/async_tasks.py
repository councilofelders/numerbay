"""Shared async task dispatch and direct task runners."""

import base64
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

import requests
from fastapi.encoders import jsonable_encoder
from google.auth.transport.requests import AuthorizedSession

from app.core.config import settings

TASK_SEND_EMAIL = "send-email"
TASK_BATCH_UPDATE_NUMERAI_MODELS = "batch-update-numerai-models"
TASK_BATCH_UPDATE_NUMERAI_MODEL_SCORES = "batch-update-numerai-model-scores"
TASK_BATCH_SUBMIT_NUMERAI_MODELS = "batch-submit-numerai-models"
TASK_CHECK_NUMERAI_SUBMISSION = "check-numerai-submission"
TASK_SEND_NEW_ARTIFACT_EMAILS = "send-new-artifact-emails"
TASK_SEND_NEW_ORDER_ARTIFACT_EMAILS = "send-new-order-artifact-emails"
TASK_TRIGGER_WEBHOOK_FOR_PRODUCT = "trigger-webhook-for-product"
TASK_UPDATE_ACTIVE_ROUND = "update-active-round"
TASK_UPDATE_NUMERAI_MODEL = "update-numerai-model"
TASK_UPDATE_PAYMENT = "update-payment"
TASK_UPLOAD_NUMERAI_ARTIFACT = "upload-numerai-artifact"
TASK_VALIDATE_ARTIFACT_UPLOAD = "validate-artifact-upload"
TASK_SEND_ORDER_ARTIFACT_UPLOAD_REMINDER_EMAILS = (
    "send-order-artifact-upload-reminder-emails"
)
TASK_UPDATE_GLOBALS_STATS = "update-globals-stats"
TASK_BATCH_UPDATE_PAYMENTS = "batch-update-payments"
TASK_BATCH_UPDATE_STAKE_SNAPSHOTS = "batch-update-stake-snapshots"
TASK_BATCH_UPDATE_PRODUCT_SALES_STATS = "batch-update-product-sales-stats"
TASK_BATCH_UPDATE_POLLS = "batch-update-polls"
TASK_BATCH_PRUNE_STORAGE = "batch-prune-storage"


ASYNC_TASK_DEFINITIONS = {
    TASK_SEND_EMAIL: {
        "queue_setting": "GCP_TASKS_QUEUE_NOTIFICATIONS",
    },
    TASK_BATCH_UPDATE_NUMERAI_MODELS: {
        "queue_setting": "GCP_TASKS_QUEUE_OPS",
    },
    TASK_BATCH_UPDATE_NUMERAI_MODEL_SCORES: {
        "queue_setting": "GCP_TASKS_QUEUE_OPS",
    },
    TASK_BATCH_SUBMIT_NUMERAI_MODELS: {
        "queue_setting": "GCP_TASKS_QUEUE_SUBMISSIONS",
    },
    TASK_SEND_NEW_ARTIFACT_EMAILS: {
        "queue_setting": "GCP_TASKS_QUEUE_NOTIFICATIONS",
    },
    TASK_SEND_NEW_ORDER_ARTIFACT_EMAILS: {
        "queue_setting": "GCP_TASKS_QUEUE_NOTIFICATIONS",
    },
    TASK_TRIGGER_WEBHOOK_FOR_PRODUCT: {
        "queue_setting": "GCP_TASKS_QUEUE_WEBHOOKS",
    },
    TASK_UPDATE_NUMERAI_MODEL: {
        "queue_setting": "GCP_TASKS_QUEUE_OPS",
    },
    TASK_UPDATE_ACTIVE_ROUND: {
        "queue_setting": "GCP_TASKS_QUEUE_OPS",
    },
    TASK_UPDATE_PAYMENT: {
        "queue_setting": "GCP_TASKS_QUEUE_PAYMENTS",
    },
    TASK_UPLOAD_NUMERAI_ARTIFACT: {
        "queue_setting": "GCP_TASKS_QUEUE_SUBMISSIONS",
    },
    TASK_VALIDATE_ARTIFACT_UPLOAD: {
        "queue_setting": "GCP_TASKS_QUEUE_SUBMISSIONS",
    },
    TASK_CHECK_NUMERAI_SUBMISSION: {
        "queue_setting": "GCP_TASKS_QUEUE_SUBMISSIONS",
    },
}


def enqueue_async_task(
    task_name: str,
    *,
    args: Optional[List[Any]] = None,
    kwargs: Optional[Dict[str, Any]] = None,
    delay_seconds: Optional[float] = None,
    dedupe_key: Optional[str] = None,
) -> Any:
    """Send an async task to the currently configured owner."""

    definition = ASYNC_TASK_DEFINITIONS.get(task_name)
    if definition is None:
        raise ValueError(f"Unsupported async task: {task_name}")

    task_args = list(args or [])
    task_kwargs = dict(kwargs or {})

    return _enqueue_cloud_task(
        task_name=task_name,
        queue_name=getattr(settings, definition["queue_setting"]),
        args=task_args,
        kwargs=task_kwargs,
        delay_seconds=delay_seconds,
        dedupe_key=dedupe_key,
    )


def enqueue_send_email(
    *,
    email_to: str,
    subject_template: str = "",
    html_template: str = "",
    environment: Optional[Dict[str, Any]] = None,
) -> Any:
    """Enqueue the generic email task."""

    return enqueue_async_task(
        TASK_SEND_EMAIL,
        kwargs=dict(
            email_to=email_to,
            subject_template=subject_template,
            html_template=html_template,
            environment=environment or {},
        ),
    )


def enqueue_batch_update_numerai_models() -> Any:
    """Enqueue the Numerai model sync batch task."""

    return enqueue_async_task(TASK_BATCH_UPDATE_NUMERAI_MODELS)


def enqueue_batch_update_numerai_model_scores(
    *,
    retries: int = 0,
    delay_seconds: Optional[float] = None,
    dedupe_key: Optional[str] = None,
) -> Any:
    """Enqueue the Numerai model scores batch task."""

    return enqueue_async_task(
        TASK_BATCH_UPDATE_NUMERAI_MODEL_SCORES,
        kwargs=dict(retries=retries),
        delay_seconds=delay_seconds,
        dedupe_key=dedupe_key,
    )


def enqueue_batch_submit_numerai_models() -> Any:
    """Enqueue the batch submission seed task."""

    return enqueue_async_task(TASK_BATCH_SUBMIT_NUMERAI_MODELS)


def enqueue_trigger_webhook_for_product(
    product_id: int, order_id: Optional[int] = None
) -> Any:
    """Enqueue the product webhook task."""

    return enqueue_async_task(
        TASK_TRIGGER_WEBHOOK_FOR_PRODUCT,
        args=[product_id, order_id],
    )


def enqueue_update_numerai_model(
    user_id: int,
    *,
    retries: int = 0,
    delay_seconds: Optional[float] = None,
) -> Any:
    """Enqueue one Numerai model update task."""

    return enqueue_async_task(
        TASK_UPDATE_NUMERAI_MODEL,
        kwargs=dict(user_id=user_id, retries=retries),
        delay_seconds=delay_seconds,
    )


def enqueue_update_active_round(
    *,
    schedule_slot: Optional[str] = None,
    delay_seconds: Optional[float] = None,
) -> Any:
    """Enqueue one active-round sync task."""

    dedupe_key = None
    task_kwargs: Dict[str, Any] = {}
    if schedule_slot is not None:
        task_kwargs["schedule_slot"] = schedule_slot
        dedupe_key = get_active_round_dedupe_key(schedule_slot)

    return enqueue_async_task(
        TASK_UPDATE_ACTIVE_ROUND,
        kwargs=task_kwargs,
        delay_seconds=delay_seconds,
        dedupe_key=dedupe_key,
    )


def enqueue_send_new_artifact_emails(artifact_id: int) -> Any:
    """Enqueue new artifact notification fan-out."""

    return enqueue_async_task(
        TASK_SEND_NEW_ARTIFACT_EMAILS,
        args=[artifact_id],
    )


def enqueue_send_new_order_artifact_emails(artifact_id: str) -> Any:
    """Enqueue new order artifact notification fan-out."""

    return enqueue_async_task(
        TASK_SEND_NEW_ORDER_ARTIFACT_EMAILS,
        args=[artifact_id],
    )


def enqueue_update_payment(
    order_id: int,
    delay_seconds: Optional[float] = None,
    poll_slot: Optional[str] = None,
) -> Any:
    """Enqueue the payment update task."""

    task_kwargs: Dict[str, Any] = {}
    dedupe_key = None
    if poll_slot is not None:
        task_kwargs["poll_slot"] = poll_slot
        dedupe_key = get_payment_poll_dedupe_key(order_id, poll_slot)

    return enqueue_async_task(
        TASK_UPDATE_PAYMENT,
        args=[order_id],
        kwargs=task_kwargs,
        delay_seconds=delay_seconds,
        dedupe_key=dedupe_key,
    )


def enqueue_upload_numerai_artifact(
    *,
    order_id: int,
    object_name: str,
    model_id: str,
    buyer_id: int,
    tournament: int = 8,
    version: int = 1,
) -> Any:
    """Enqueue Numerai artifact upload."""

    return enqueue_async_task(
        TASK_UPLOAD_NUMERAI_ARTIFACT,
        kwargs=dict(
            order_id=order_id,
            object_name=object_name,
            model_id=model_id,
            buyer_id=buyer_id,
            tournament=tournament,
            version=version,
        ),
    )


def enqueue_validate_artifact_upload(
    artifact_id: int,
    *,
    skip_if_active: bool = True,
    delay_seconds: Optional[float] = None,
) -> Any:
    """Enqueue artifact upload validation."""

    return enqueue_async_task(
        TASK_VALIDATE_ARTIFACT_UPLOAD,
        kwargs=dict(
            artifact_id=artifact_id,
            skip_if_active=skip_if_active,
        ),
        delay_seconds=delay_seconds,
    )


def enqueue_check_numerai_submission(
    order_json: Dict[str, Any],
    *,
    retry: bool = True,
    delay_seconds: Optional[float] = None,
) -> Any:
    """Enqueue one order submission readiness check."""

    return enqueue_async_task(
        TASK_CHECK_NUMERAI_SUBMISSION,
        kwargs=dict(order_json=order_json, retry=retry),
        delay_seconds=delay_seconds,
    )


def enqueue_pending_payment_updates(poll_slot: Optional[str] = None) -> int:
    """Seed payment updates for all currently pending orders."""

    if poll_slot is None:
        poll_slot = get_current_payment_reconcile_slot()
    order_ids = _get_pending_order_ids()
    for order_id in order_ids:
        enqueue_update_payment(order_id, poll_slot=poll_slot)
    return len(order_ids)


def enqueue_pending_submission_checks() -> int:
    """Seed submission readiness checks for all currently pending submission orders."""

    orders = _get_pending_submission_orders_json()
    for order_json in orders:
        enqueue_check_numerai_submission(order_json)
    return len(orders)


def run_async_task(
    task_name: str,
    *,
    args: Optional[List[Any]] = None,
    kwargs: Optional[Dict[str, Any]] = None,
) -> Any:
    """Run the task body directly in-process."""

    task_runner = TASK_RUNNERS.get(task_name)
    if task_runner is None:
        raise ValueError(f"Unsupported async task: {task_name}")
    return task_runner(*(args or []), **(kwargs or {}))


def _enqueue_cloud_task(
    *,
    task_name: str,
    queue_name: str,
    args: List[Any],
    kwargs: Dict[str, Any],
    delay_seconds: Optional[float],
    dedupe_key: Optional[str],
) -> Dict[str, Any]:
    worker_url = settings.ASYNC_WORKER_DISPATCH_URL
    if not worker_url:
        raise RuntimeError("ASYNC_WORKER_DISPATCH_URL must be set for GCP async tasks")
    if not settings.ASYNC_WORKER_DISPATCH_TOKEN:
        raise RuntimeError(
            "ASYNC_WORKER_DISPATCH_TOKEN must be set for GCP async tasks"
        )

    payload = jsonable_encoder(
        {
            "task": task_name,
            "args": args,
            "kwargs": kwargs,
        }
    )
    request_body = {
        "task": {
            "httpRequest": {
                "httpMethod": "POST",
                "url": str(worker_url),
                "headers": {
                    "Content-Type": "application/json",
                },
                "body": base64.b64encode(json.dumps(payload).encode("utf-8")).decode(
                    "utf-8"
                ),
            }
        }
    }

    request_body["task"]["httpRequest"]["headers"][
        "X-Internal-Task-Token"
    ] = settings.ASYNC_WORKER_DISPATCH_TOKEN

    worker_service_account = settings.ASYNC_WORKER_SERVICE_ACCOUNT_EMAIL
    if worker_service_account:
        request_body["task"]["httpRequest"]["oidcToken"] = {
            "serviceAccountEmail": worker_service_account,
            "audience": str(worker_url),
        }

    if delay_seconds is not None:
        scheduled_at = datetime.now(timezone.utc) + timedelta(seconds=delay_seconds)
        request_body["task"]["scheduleTime"] = scheduled_at.isoformat().replace(
            "+00:00", "Z"
        )

    queue_parent = (
        f"projects/{settings.GCP_PROJECT}/locations/{settings.GCP_TASKS_LOCATION}"
        f"/queues/{queue_name}"
    )
    if dedupe_key:
        request_body["task"]["name"] = build_cloud_task_name(
            queue_parent=queue_parent,
            task_name=task_name,
            dedupe_key=dedupe_key,
        )

    try:
        response = _get_cloud_tasks_session().post(
            f"https://cloudtasks.googleapis.com/v2/{queue_parent}/tasks",
            json=request_body,
        )
        response.raise_for_status()
        return response.json()
    except requests.HTTPError as exc:
        if dedupe_key and exc.response is not None and exc.response.status_code == 409:
            return {"duplicate": True}
        raise


def _get_cloud_tasks_session() -> AuthorizedSession:
    import google.auth

    credentials, _ = google.auth.default(
        scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    return AuthorizedSession(credentials)


def _run_send_email(
    email_to: str,
    subject_template: str = "",
    html_template: str = "",
    environment: Dict[str, Any] = None,
) -> None:
    from app.utils import send_email

    send_email(
        email_to=email_to,
        subject_template=subject_template,
        html_template=html_template,
        environment=environment or {},
    )


def _run_update_numerai_model(
    user_id: Optional[int] = None,
    retries: int = 0,
    user_json: Optional[Dict[str, Any]] = None,
) -> Optional[Any]:
    from app import crud
    from app.api.dependencies import numerai
    from app.db.session import run_with_db_session
    from app.utils import encode_user_for_numerai

    if user_id is None:
        user_id = user_json.get("id") if user_json else None
    if user_id is None:
        print("Model update task missing user reference, skipped")
        return None

    try:

        def get_user_json(db):
            user = crud.user.get(db, id=user_id)
            if user is None:
                return None
            return encode_user_for_numerai(user)

        user_json = run_with_db_session(get_user_json)
        if user_json is None:
            print(f"User {user_id} not found, skipped model update")
            return None

        user_json_copy = user_json.copy()
        api_result = numerai.get_numerai_api_info(user_json_copy)
        user_json_copy["_api_data"] = api_result

        def update_user_and_models(db):
            user_has_valid_numerai_api = crud.user.update_numerai_api(
                db, user_json_copy
            )

            updated_username = None
            if user_has_valid_numerai_api["success"]:
                updated_username = crud.model.update_model(db, user_json)

            if updated_username is None:
                print(f"Trying to update user {user_json['username']} without auth")
                crud.model.update_model_unauthenticated(db, user_json)

            return updated_username

        run_with_db_session(update_user_and_models)
    except Exception as exc:  # pylint: disable=broad-except
        print(
            f"Error updating model scores for user {user_id}: "
            f"[{exc}], {retries} retries remaining"
        )
        if retries > 0:
            print(
                f"Retrying updating model scores for user {user_id} "
                f"in {settings.NUMERAI_PIPELINE_POLL_FREQUENCY_SECONDS} seconds"
            )
            enqueue_update_numerai_model(
                user_id,
                retries=retries - 1,
                delay_seconds=settings.NUMERAI_PIPELINE_POLL_FREQUENCY_SECONDS,
            )
    return None


def _run_batch_update_numerai_models() -> None:
    from app import crud
    from app.db.session import run_with_db_session

    def get_users_with_api_keys(db):
        return crud.user.search(
            db,
            filters={"numerai_api_key_public_id": ["any"]},
            limit=None,
        )["data"]

    users = run_with_db_session(get_users_with_api_keys)
    print(f"total: {len(users)}")
    for i, user in enumerate(users):
        enqueue_update_numerai_model(
            user.id,
            retries=10,
            delay_seconds=i * 2,
        )
    return None


def _run_batch_update_numerai_model_scores(retries: int = 0) -> None:
    from app import crud
    from app.api.dependencies import numerai
    from app.db.session import run_with_db_session

    try:
        pipeline_status = numerai.get_numerai_pipeline_status(tournament=8)

        if pipeline_status["isScoringDay"]:
            if pipeline_status.get("resolvedAt", None):
                print("Numerai pipeline completed, update model scores...")

                users = run_with_db_session(
                    lambda db: crud.user.search(
                        db,
                        filters={"numerai_api_key_public_id": ["any"]},
                        limit=None,
                    )["data"]
                )

                print(f"total: {len(users)}")
                for i, user in enumerate(users):
                    enqueue_update_numerai_model(
                        user.id,
                        retries=10,
                        delay_seconds=60 + i * 2,
                    )
            else:
                print(
                    f"Numerai pipeline not ready, checking again "
                    f"in {settings.NUMERAI_PIPELINE_POLL_FREQUENCY_SECONDS}s"
                )
                enqueue_batch_update_numerai_model_scores(
                    retries=retries,
                    delay_seconds=settings.NUMERAI_PIPELINE_POLL_FREQUENCY_SECONDS,
                )
    except Exception as exc:  # pylint: disable=broad-except
        print(
            f"Error starting model scores update [{exc}], {retries} retries remaining"
        )
        if retries > 0:
            print(
                f"Retrying starting model scores update "
                f"in {settings.NUMERAI_PIPELINE_POLL_FREQUENCY_SECONDS} seconds"
            )
            enqueue_batch_update_numerai_model_scores(
                retries=retries - 1,
                delay_seconds=settings.NUMERAI_PIPELINE_POLL_FREQUENCY_SECONDS,
            )
    return None


def _run_batch_submit_numerai_models() -> None:
    total_queued = enqueue_pending_submission_checks()
    print(f"total orders to submit: {total_queued}")
    return None


def _run_update_active_round(schedule_slot: Optional[str] = None) -> None:
    del schedule_slot
    import pandas as pd

    from app import crud
    from app.api.dependencies import numerai
    from app.api.dependencies.commons import on_round_open
    from app.db.session import run_with_db_session

    active_round = numerai.get_numerai_active_round()
    utc_time = datetime.now(timezone.utc)
    open_time = pd.to_datetime(active_round["openTime"]).to_pydatetime()
    close_staking_time = pd.to_datetime(
        active_round["closeStakingTime"]
    ).to_pydatetime()
    active_round_number = active_round["number"]

    print(
        f"UTC time: {utc_time}, round open: {open_time}, "
        f"round close: {close_staking_time}, round: {active_round_number}"
    )

    site_globals = run_with_db_session(lambda db: crud.globals.get_singleton(db))

    if open_time <= utc_time <= close_staking_time:

        def process_round_open(db) -> bool:
            locked_globals = _get_locked_globals(db, crud.globals.model)
            if locked_globals is None:
                locked_globals = crud.globals.get_singleton(db)

            was_round_transition = (
                locked_globals.active_round != active_round_number  # type: ignore
            )
            open_side_effects_pending = (
                locked_globals.selling_round == active_round_number  # type: ignore
                and getattr(locked_globals, "last_round_open_processed", None)
                != active_round_number
            )

            if not was_round_transition and not open_side_effects_pending:
                return False

            print(
                f"UTC time: {utc_time}, round open: {open_time}, "
                f"round close: {close_staking_time}, round: {active_round_number}"
            )
            if was_round_transition:
                print(f"Round {active_round_number} opened")
            else:
                print(
                    f"Round {active_round_number} open side effects pending, "
                    "processing"
                )

            locked_globals.active_round = active_round_number  # type: ignore
            locked_globals.selling_round = active_round_number  # type: ignore
            locked_globals.last_round_open_processed = (  # type: ignore
                active_round_number
            )
            db.add(locked_globals)
            db.commit()

            try:
                enqueue_batch_submit_numerai_models()
                on_round_open(db)
            except Exception:
                db.rollback()
                db.query(crud.globals.model).filter(
                    crud.globals.model.id == 0,
                    crud.globals.model.last_round_open_processed == active_round_number,
                ).update({"last_round_open_processed": None}, synchronize_session=False)
                db.commit()
                raise
            return True

        run_with_db_session(process_round_open)
    else:
        selling_round = active_round_number + 1
        round_closed = utc_time > close_staking_time
        if not run_with_db_session(
            lambda db: _claim_round_rollover(db, active_round_number, round_closed)
        ):
            print("Round already up-to-date, no action")
        else:
            print("Unfreeze activities, rollover completed")
            missed_orders: List[Dict[str, Any]] = []
            # Uploads are only accepted while globals tracks this round; if globals
            # never reached it, NumerBay rejected the uploads, so don't blame sellers.
            if (
                round_closed
                and settings.EMAILS_ENABLED
                and active_round_number
                in (site_globals.active_round, site_globals.selling_round)  # type: ignore
            ):
                try:
                    missed_orders = run_with_db_session(
                        lambda db: _collect_missed_orders_for_round(
                            db, active_round_number
                        )
                    )
                except Exception as exc:  # pylint: disable=broad-except
                    print(
                        f"Missed-order collection failed for round "
                        f"{active_round_number}: {exc}"
                    )

            def process_round_close(db):
                crud.product.bulk_expire(db, current_round=selling_round)
                crud.order_artifact.bulk_mark_for_pruning(
                    db, current_round=selling_round
                )
                crud.product.bulk_unmark_is_ready(db)

            # Email after cleanup: the Numerai deadline lookup has no request timeout
            # and must not hold up expiry, pruning or the is_ready reset.
            try:
                run_with_db_session(process_round_close)
            finally:
                _notify_missed_orders(
                    missed_orders=missed_orders, round_tournament=active_round_number
                )

    current_globals = run_with_db_session(
        lambda db: jsonable_encoder(crud.globals.get_singleton(db))
    )
    print(f"Current global state: {current_globals}")
    return None


def _claim_round_rollover(db, round_number: int, round_closed: bool) -> bool:
    """Advance globals past a round with one conditional UPDATE, so overlapping
    runs process each rollover (and its notifications) exactly once."""
    from sqlalchemy import or_

    from app.models.globals import Globals

    values: Dict[str, Any] = {
        "active_round": round_number,
        "selling_round": round_number + 1,
        "is_doing_round_rollover": False,
    }
    pending = or_(
        Globals.active_round.is_distinct_from(round_number),
        Globals.selling_round.is_distinct_from(round_number + 1),
    )
    if round_closed:
        values["last_round_close_processed"] = round_number
        pending = Globals.last_round_close_processed.is_distinct_from(round_number)
    claimed = (
        db.query(Globals)
        .filter(Globals.id == 0, pending)
        .update(values, synchronize_session=False)
    )
    db.commit()
    return claimed == 1


def _format_utc_time(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _get_round_close_staking_time(
    tournament: int, round_tournament: int
) -> Optional[datetime]:
    import pandas as pd

    from app.api.dependencies import numerai

    try:
        active_round = numerai.get_numerai_active_round(tournament)
        if active_round.get("number") == round_tournament and active_round.get(
            "closeStakingTime"
        ):
            return pd.to_datetime(active_round["closeStakingTime"]).to_pydatetime()
    except Exception as exc:  # pylint: disable=broad-except
        print(f"Failed to fetch closeStakingTime for tournament {tournament}: {exc}")
    return None


def _is_encrypted_order_missing(
    order: Any,
    round_tournament: int,
    *,
    is_per_round: bool,
    ignore_failed_direct: bool,
) -> bool:
    artifacts = order.artifacts or []
    if is_per_round:
        artifacts = [a for a in artifacts if a.round_tournament == round_tournament]
    has_file = any(a.state == "active" and not a.is_numerai_direct for a in artifacts)
    has_direct = (
        order.submit_state == "completed"
        and (not is_per_round or order.last_submit_round == round_tournament)
    ) or any(a.state == "active" and a.is_numerai_direct for a in artifacts)
    direct_failed = ignore_failed_direct and any(
        a.state == "failed" and a.is_numerai_direct for a in artifacts
    )
    return (order.mode == "file" and not has_file) or (
        order.submit_model_id is not None and not has_direct and not direct_failed
    )


def _is_order_missed(
    db,
    order: Any,
    round_tournament: int,
    artifact_cache: Dict[int, bool],
) -> bool:
    from app import crud

    category = order.product.category if order.product else None
    if not (category and category.is_per_round):
        return False
    if order.buyer_public_key is not None:
        return _is_encrypted_order_missing(
            order, round_tournament, is_per_round=True, ignore_failed_direct=True
        )
    if order.product_id not in artifact_cache:
        artifacts = crud.artifact.get_multi_by_product_round(
            db, product=order.product, round_tournament=round_tournament
        )
        artifact_cache[order.product_id] = any(
            a.state == "active" for a in artifacts or []
        )
    if artifact_cache[order.product_id]:
        return False
    return not (
        order.mode != "file"
        and order.submit_model_id is not None
        and order.submit_state == "completed"
        and order.last_submit_round == round_tournament
    )


def _collect_missed_orders_for_round(db, round_tournament: int) -> List[Dict[str, Any]]:
    from app import crud

    artifact_cache: Dict[int, bool] = {}
    missed: List[Dict[str, Any]] = []
    for order in crud.order.get_active_orders(db, round_order=round_tournament):
        if not _is_order_missed(db, order, round_tournament, artifact_cache):
            continue
        owner = order.product.owner
        missed.append(
            {
                "order_id": order.id,
                "product_id": order.product_id,
                "product_sku": order.product.sku,
                "tournament": order.product.category.tournament,
                "buyer_email": order.buyer.email if order.buyer else None,
                "buyer_username": order.buyer.username if order.buyer else None,
                "seller_email": owner.email if owner else None,
                "seller_username": owner.username if owner else None,
            }
        )
    return missed


def _notify_missed_orders(
    *,
    missed_orders: List[Dict[str, Any]],
    round_tournament: int,
) -> None:
    from app.utils import send_missed_upload_email

    close_times: Dict[int, Optional[str]] = {}
    seller_groups: Dict[Any, Dict[str, Any]] = {}
    for item in missed_orders:
        tournament = item["tournament"]
        if tournament not in close_times:
            close_dt = _get_round_close_staking_time(tournament, round_tournament)
            close_times[tournament] = (
                _format_utc_time(close_dt) if close_dt is not None else None
            )
        close_str = close_times[tournament]

        if item["buyer_email"]:
            try:
                send_missed_upload_email(
                    email_to=item["buyer_email"],
                    username=item["buyer_username"],
                    order_ids=str(item["order_id"]),
                    round_tournament=round_tournament,
                    product=item["product_sku"],
                    close_staking_time=close_str,
                )
            except Exception as exc:  # pylint: disable=broad-except
                print(f"Missed upload buyer email failed ({item['order_id']}): {exc}")

        if item["seller_email"]:
            group = seller_groups.setdefault(
                (item["seller_email"], item["product_id"]),
                {
                    "email_to": item["seller_email"],
                    "username": item["seller_username"],
                    "product": item["product_sku"],
                    "close_staking_time": close_str,
                    "order_ids": [],
                },
            )
            group["order_ids"].append(item["order_id"])

    for group in seller_groups.values():
        try:
            send_missed_upload_email(
                email_to=group["email_to"],
                username=group["username"],
                order_ids=", ".join(str(i) for i in group["order_ids"]),
                round_tournament=round_tournament,
                product=group["product"],
                close_staking_time=group["close_staking_time"],
                is_seller=True,
            )
        except Exception as exc:  # pylint: disable=broad-except
            print(f"Missed upload seller email failed ({group['product']}): {exc}")
    return None


def _get_locked_globals(db, globals_model):
    return (
        db.query(globals_model)
        .filter(globals_model.id == 0)
        .with_for_update()
        .one_or_none()
    )


def _run_send_new_artifact_emails(artifact_id: int) -> None:
    from app import crud
    from app.api.dependencies.artifacts import send_artifact_emails_for_active_orders
    from app.db.session import run_with_db_session

    if not settings.EMAILS_ENABLED:
        return None

    def send_artifact_emails(db):
        artifact = crud.artifact.get(db, id=artifact_id)
        if artifact is None:
            return None
        send_artifact_emails_for_active_orders(db, artifact)
        return None

    run_with_db_session(send_artifact_emails)
    return None


def _run_send_new_order_artifact_emails(artifact_id: str) -> None:
    from app import crud
    from app.db.session import run_with_db_session
    from app.utils import send_new_artifact_email, send_new_artifact_seller_email

    if not settings.EMAILS_ENABLED:
        return None

    def send_order_artifact_emails(db):
        artifact = crud.order_artifact.get(db, id=artifact_id)
        if artifact is None:
            return None

        order = artifact.order
        if order.buyer.email:
            send_new_artifact_email(
                email_to=order.buyer.email,
                username=order.buyer.username,
                round_order=order.round_order,
                product=order.product.sku,
                order_id=order.id,
                artifact=artifact.object_name,  # type: ignore[arg-type]
            )

        if order.product.owner.email:
            send_new_artifact_seller_email(
                email_to=order.product.owner.email,
                username=order.product.owner.username,
                round_tournament=artifact.round_tournament,  # type: ignore[arg-type]
                product=order.product.sku,
                artifact=artifact.object_name,  # type: ignore[arg-type]
            )
        return None

    run_with_db_session(send_order_artifact_emails)
    return None


def _run_update_payment(order_id: int, poll_slot: Optional[str] = None) -> None:
    del poll_slot
    _run_update_payment_in_db(order_id)
    return None


def get_current_scheduler_slot(now: Optional[datetime] = None) -> str:
    """Return the current UTC minute slot for scheduled reconciliation."""

    if now is None:
        now = datetime.now(timezone.utc)
    return now.astimezone(timezone.utc).strftime("%Y%m%d%H%M")


def get_current_payment_reconcile_slot(
    now: Optional[datetime] = None,
) -> str:
    """Return the current minute slot for payment reconciliation."""

    return get_current_scheduler_slot(now)


def get_active_round_dedupe_key(schedule_slot: str) -> str:
    """Return a deterministic dedupe key for one active-round sync slot."""

    return f"active-round-slot-{schedule_slot}"


def get_batch_update_numerai_model_scores_dedupe_key(schedule_slot: str) -> str:
    """Return a deterministic dedupe key for one model-scores sync slot."""

    return f"numerai-model-scores-slot-{schedule_slot}"


def get_payment_poll_dedupe_key(order_id: int, poll_slot: str) -> str:
    """Return a deterministic dedupe key for one order in one poll slot."""

    return f"order-{order_id}-slot-{poll_slot}"


def build_cloud_task_name(queue_parent: str, task_name: str, dedupe_key: str) -> str:
    """Return a stable Cloud Tasks task name for deduped dispatch."""

    safe_task_name = re.sub(r"[^A-Za-z0-9_-]", "-", task_name).strip("-") or "task"
    safe_dedupe_key = re.sub(r"[^A-Za-z0-9_-]", "-", dedupe_key).strip("-")
    return f"{queue_parent}/tasks/{safe_task_name}-{safe_dedupe_key}"


def _get_pending_order_ids() -> List[int]:
    from app import crud
    from app.db.session import run_with_db_session

    def get_pending_order_ids(db):
        orders = crud.order.get_multi_by_state(db, state="pending")
        return [order.id for order in orders]

    return run_with_db_session(get_pending_order_ids)


def _get_pending_submission_orders_json() -> List[Dict[str, Any]]:
    from app import crud
    from app.db.session import run_with_db_session

    def get_pending_submission_orders_json(db):
        site_globals = crud.globals.get_singleton(db)
        if site_globals is None or site_globals.selling_round is None:
            return []
        orders = crud.order.get_pending_submission_orders(
            db,
            round_order=site_globals.selling_round,
        )
        return [jsonable_encoder(order) for order in orders]

    return run_with_db_session(get_pending_submission_orders_json)


def _run_update_payment_in_db(order_id: int) -> None:
    from app.api.dependencies.orders import update_payment
    from app.db.session import run_with_db_session

    run_with_db_session(lambda db: update_payment(db, order_id))


def _send_failed_autosubmit_emails_in_db(order_id: int, artifact_name: str) -> None:
    from app import crud
    from app.api.dependencies.orders import send_failed_autosubmit_emails
    from app.db.session import run_with_db_session

    def send_failed_emails(db):
        order_obj = crud.order.get(db, id=order_id)
        if order_obj is None:
            return None
        send_failed_autosubmit_emails(
            order_obj=order_obj,
            artifact_name=artifact_name,
        )
        return None

    run_with_db_session(send_failed_emails)


def _run_check_numerai_submission(
    order_json: Dict[str, Any], retry: bool = True
) -> Optional[Any]:
    from app import crud
    from app.api import deps
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        order_id = order_json["id"]
        print(f"Checking artifact submission for order [{order_id}]")

        site_globals = crud.globals.get_singleton(db)
        if site_globals is None or site_globals.selling_round is None:
            return None
        selling_round = site_globals.selling_round  # type: ignore

        order = crud.order.get(db=db, id=order_id)
        if (
            order is None
            or order.state != "confirmed"
            or not order.submit_model_id
            or order.buyer_public_key is not None
            or selling_round not in (order.rounds or [])
        ):
            print(
                f"Stopping submission check for order [{order_id}]: "
                f"not active for round {selling_round}"
            )
            return None

        if (
            retry
            and order.submit_state == "completed"
            and order.last_submit_round == selling_round
        ):
            return None

        product = crud.product.get(db=db, id=order.product_id)
        if product is None or product.model is None:
            return None

        artifacts = crud.artifact.get_multi_by_product_round(
            db, product=product, round_tournament=selling_round  # type: ignore[arg-type]
        )
        csv_artifacts = [
            artifact
            for artifact in artifacts or []
            if artifact.object_name and artifact.object_name.endswith(".csv")
        ]

        missing_reason = None
        if not csv_artifacts:
            missing_reason = f"No csv artifact for order [{order_id}]"
        else:
            csv_artifact = csv_artifacts[-1]
            blob = deps.get_gcs_bucket().blob(csv_artifact.object_name)  # type: ignore[arg-type]
            if not blob.exists():
                missing_reason = f"Csv artifact for order [{order_id}] not yet uploaded"

        if missing_reason is not None:
            if (
                retry
                and not site_globals.is_doing_round_rollover
                and site_globals.active_round == selling_round
            ):
                print(
                    f"{missing_reason}, "
                    f"trying again in {settings.ARTIFACT_SUBMISSION_POLL_FREQUENCY_SECONDS}s"
                )
                enqueue_check_numerai_submission(
                    order_json,
                    delay_seconds=settings.ARTIFACT_SUBMISSION_POLL_FREQUENCY_SECONDS,
                )
            else:
                print(missing_reason)
            return None

        print(f"Uploading csv artifact {csv_artifact.object_name} for order {order_id}")
        enqueue_upload_numerai_artifact(
            order_id=order_id,
            object_name=csv_artifact.object_name,  # type: ignore[arg-type]
            model_id=order.submit_model_id,
            buyer_id=order.buyer_id,
            tournament=product.model.tournament,  # type: ignore[union-attr]
            version=1,
        )
        return None
    finally:
        db.close()


def _run_upload_numerai_artifact(
    order_id: int,
    object_name: str,
    model_id: str,
    buyer_id: int,
    tournament: int = 8,
    version: int = 1,
) -> Optional[Any]:
    from app import crud
    from app.api import deps
    from app.api.dependencies import numerai
    from app.api.dependencies.order_artifacts import generate_gcs_signed_url
    from app.db.session import run_with_db_session

    def mark_order_queued(db):
        order = crud.order.get(db=db, id=order_id)
        if not order:
            print(f"Order {order_id} not found, skipped")
            return None
        return crud.order.update(db, db_obj=order, obj_in={"submit_state": "queued"})

    order = run_with_db_session(mark_order_queued)
    if order is None:
        return None

    try:

        def get_buyer_credentials(db):
            buyer = crud.user.get(db, id=buyer_id)
            if buyer is None or not buyer.numerai_api_key_secret:
                raise ValueError(f"Buyer {buyer_id} missing Numerai API credentials")
            return (
                buyer.numerai_api_key_public_id,
                buyer.numerai_api_key_secret,
            )

        (
            numerai_api_key_public_id,
            numerai_api_key_secret,
        ) = run_with_db_session(get_buyer_credentials)

        url = generate_gcs_signed_url(
            bucket=deps.get_gcs_bucket(),
            object_name=object_name,
            action="GET",
            expiration_minutes=settings.ARTIFACT_DOWNLOAD_URL_EXPIRE_MINUTES,
            is_upload=False,
        )

        submission_auth = numerai.generate_numerai_submission_url(
            object_name=object_name,
            model_id=model_id,
            tournament=tournament,
            numerai_api_key_public_id=numerai_api_key_public_id,
            numerai_api_key_secret=numerai_api_key_secret,
        )

        file_stream = requests.get(url, stream=True)
        requests.put(
            submission_auth["url"], data=file_stream.content, stream=True
        ).raise_for_status()

        submission_id = numerai.validate_numerai_submission(
            object_name=submission_auth["filename"],
            model_id=model_id,
            tournament=tournament,
            numerai_api_key_public_id=numerai_api_key_public_id,
            numerai_api_key_secret=numerai_api_key_secret,
        )

        if submission_id:

            def mark_submission_completed(db):
                order_obj = crud.order.get(db, id=order_id)
                crud.order.update(
                    db,
                    db_obj=order_obj,  # type: ignore
                    obj_in={
                        "submit_state": "completed",
                        "last_submit_round": crud.globals.get_singleton(  # type: ignore
                            db=db
                        ).selling_round,
                    },
                )

            run_with_db_session(mark_submission_completed)
            return submission_id

        def mark_submission_failed(db):
            order_obj = crud.order.get(db, id=order_id)
            if order_obj is None:
                return None
            order_obj.submit_state = "failed"
            db.add(order_obj)
            db.commit()
            db.refresh(order_obj)

        run_with_db_session(mark_submission_failed)
        _send_failed_autosubmit_emails_in_db(order_id, object_name)
        return None
    except Exception as exc:  # pylint: disable=broad-except
        print(f"Error uploading artifact: {str(exc)}")

        def mark_submission_failed(db):
            order_obj = crud.order.get(db, id=order_id)
            if order_obj is None:
                return None
            order_obj.submit_state = "failed"
            db.add(order_obj)
            db.commit()
            db.refresh(order_obj)

        run_with_db_session(mark_submission_failed)
        _send_failed_autosubmit_emails_in_db(order_id, object_name)
        return None


def _run_validate_artifact_upload(
    artifact_id: int,
    skip_if_active: bool = True,
) -> None:
    from app import crud
    from app.api import deps
    from app.db.session import run_with_db_session
    from app.utils import send_failed_artifact_seller_email

    def validate_artifact(db):
        artifact = crud.artifact.get(db, id=artifact_id)

        if skip_if_active and artifact and artifact.state == "active":
            print(
                f"Artifact {artifact_id} {artifact.object_name} already validated, skipping"
            )
            return None

        if artifact is None or not artifact.object_name:
            return None

        bucket = deps.get_gcs_bucket()
        blob = bucket.blob(artifact.object_name)
        if not blob.exists():
            print(
                f"Artifact {artifact_id} {artifact.object_name} not uploaded, deleting"
            )

            if settings.EMAILS_ENABLED and artifact.product.owner.email:
                send_failed_artifact_seller_email(
                    email_to=artifact.product.owner.email,
                    username=artifact.product.owner.username,
                    round_tournament=artifact.round_tournament,  # type: ignore[arg-type]
                    product=artifact.product.sku,
                    artifact=artifact.object_name,
                )

            crud.artifact.update(db, db_obj=artifact, obj_in={"state": "failed"})
            return None

        print(
            f"Artifact {artifact_id} {artifact.object_name} is valid, "
            f"searching for orders to upload..."
        )

        selling_round = crud.globals.get_singleton(db=db).selling_round  # type: ignore
        orders = crud.order.get_active_orders(db, round_order=selling_round)
        for order in orders:
            if not order.submit_model_id:
                continue
            if order.product_id != artifact.product_id:
                continue

            print(f"Uploading csv artifact {artifact.object_name} for order {order.id}")
            enqueue_upload_numerai_artifact(
                order_id=order.id,
                object_name=artifact.object_name,
                model_id=order.submit_model_id,
                buyer_id=order.buyer_id,
                tournament=order.product.model.tournament,
                version=1,
            )

        print(f"Mark artifact {artifact.id} as active and send out email notifications")
        enqueue_send_new_artifact_emails(artifact.id)
        crud.artifact.update(db, db_obj=artifact, obj_in={"state": "active"})

        product = crud.product.get(db, id=artifact.product_id)
        if product and not product.is_ready:
            crud.product.update(db, db_obj=product, obj_in={"is_ready": True})
        return None

    run_with_db_session(validate_artifact)
    return None


def _run_trigger_webhook_for_product(
    product_id: int, order_id: Optional[int] = None
) -> None:
    from app import crud
    from app.api.deps import make_gcp_authorized_post_request
    from app.db.session import SessionLocal
    from app.utils import send_failed_webhook_email, send_succeeded_webhook_email

    if not settings.WEBHOOK_ENABLED:
        return None

    db = SessionLocal()
    try:
        site_globals = crud.globals.update_singleton(db)
        selling_round = site_globals.selling_round  # type: ignore
        if site_globals.active_round != selling_round:
            return None

        product = crud.product.get(db, id=product_id)
        if not product or not product.webhook:
            return None

        date_str = datetime.now().isoformat()
        response = make_gcp_authorized_post_request(
            settings.GCP_WEBHOOK_FUNCTION,  # type: ignore
            settings.GCP_WEBHOOK_FUNCTION,  # type: ignore
            payload={
                "url": product.webhook,
                "payload": {
                    "date": date_str,
                    "product_id": product.id,
                    "product_category": product.category.slug,  # type: ignore
                    "product_name": product.name,
                    "product_full_name": product.sku,
                    "model_id": product.model_id,
                    "tournament": product.category.tournament,  # type: ignore
                    "order_id": order_id,
                    "round_tournament": selling_round,
                },
            },
            headers={"Content-Type": "application/json"},
        )
        if response.status_code != 200:
            send_failed_webhook_email(
                email_to=product.owner.email,  # type: ignore
                username=product.owner.username,
                date=date_str,
                product=product.sku,
            )
            print(
                f"Webhook for {product.sku} ({product.id}) "
                f"returned an error {response.status_code}"
            )
            return None

        send_succeeded_webhook_email(
            email_to=product.owner.email,  # type: ignore
            username=product.owner.username,
            date=date_str,
            product=product.sku,
        )
        print(f"Webhook for {product.sku} ({product.id}) succeeded")
    finally:
        db.close()
    return None


def _run_send_order_artifact_upload_reminder_emails() -> None:
    from app import crud
    from app.api.dependencies.orders import send_order_upload_reminder_emails
    from app.db.session import SessionLocal

    if not settings.EMAILS_ENABLED:
        return None
    db = SessionLocal()
    try:
        selling_round = crud.globals.get_singleton(db=db).selling_round  # type: ignore

        orders = crud.order.get_active_orders(db, round_order=selling_round)
        utc_now = datetime.now(timezone.utc)
        close_time_by_tournament: Dict[int, Optional[datetime]] = {}
        for order in orders:
            if order.buyer_public_key is None:
                continue
            category = order.product.category if order.product else None
            is_per_round = bool(category and category.is_per_round)
            if not _is_encrypted_order_missing(
                order,
                selling_round,
                is_per_round=is_per_round,
                ignore_failed_direct=False,
            ):
                continue
            close_staking_time = None
            if is_per_round:
                tournament = category.tournament
                if tournament not in close_time_by_tournament:
                    close_time_by_tournament[
                        tournament
                    ] = _get_round_close_staking_time(tournament, selling_round)
                close_dt = close_time_by_tournament[tournament]
                if close_dt is not None:
                    if utc_now > close_dt:
                        continue
                    close_staking_time = _format_utc_time(close_dt)
            send_order_upload_reminder_emails(
                order,
                close_staking_time=close_staking_time,
                round_order=selling_round if is_per_round else None,
            )
    finally:
        db.close()
    return None


def _run_update_globals_stats() -> None:
    from app import crud
    from app.db.session import run_with_db_session

    run_with_db_session(crud.globals.update_stats)
    # Fresh session: stats calls Numerai first and must not hold a transaction open.
    run_with_db_session(crud.stats.update_stats)


def _run_batch_update_payments() -> None:
    total_queued = enqueue_pending_payment_updates()
    print(f"total pending orders: {total_queued}")


def _run_batch_update_stake_snapshots() -> None:
    from datetime import datetime

    from sqlalchemy import and_, select

    from app import crud
    from app.api.dependencies import numerai
    from app.db.session import SessionLocal
    from app.models.model import Model
    from app.models.stake_snapshot import StakeSnapshot

    db = SessionLocal()
    try:
        db.query(StakeSnapshot).filter(StakeSnapshot.model_id.is_(None)).update(
            {
                StakeSnapshot.model_id: select(Model.id)  # type: ignore
                .where(
                    and_(
                        Model.name == StakeSnapshot.name,
                        Model.tournament == StakeSnapshot.tournament,
                    )
                )
                .scalar_subquery()
            },
            synchronize_session=False,
        )
        db.commit()

        date_creation = datetime.utcnow()
        active_round = crud.globals.get_singleton(db=db).active_round  # type: ignore

        for tournament in (8, 11, 12):
            numerai_models = numerai.get_leaderboard(tournament=tournament)

            db_models = db.query(Model).filter(Model.tournament == tournament).all()
            db_models_dict = {}
            for model in db_models:
                db_models_dict[model.name] = model

            db_stake_snapshots_dict = {}
            for model in numerai_models:
                new_snapshot = StakeSnapshot(
                    date_creation=date_creation,
                    round_tournament=active_round,
                    name=model["username"],
                    tournament=tournament,
                    nmr_staked=model["nmrStaked"],
                    return_13_weeks=model["return13Weeks"],
                    return_52_weeks=model["return52Weeks"],
                )
                if model["username"] in db_models_dict:
                    new_snapshot.model_id = db_models_dict[model["username"]].id
                db_stake_snapshots_dict[model["username"]] = new_snapshot
            db.add_all(db_stake_snapshots_dict.values())
            db.commit()
    finally:
        db.close()


def _run_batch_update_product_sales_stats() -> None:
    from app import crud
    from app.db.session import run_with_db_session

    def update_sales_stats(db):
        products = crud.product.get_multi(db=db)
        for product in products:
            if product.model:
                product_sales_stats = crud.product.get_sales_stats(
                    db, product_id=product.id
                )
                product.total_qty_sales = product_sales_stats["total_qty_sales"]
                product.total_qty_sales_filtered = product_sales_stats[
                    "total_qty_sales_filtered"
                ]
                product.total_qty_delivered = product_sales_stats["total_qty_delivered"]
        db.commit()

    run_with_db_session(update_sales_stats)


def _run_batch_update_polls() -> None:
    from datetime import datetime

    from sqlalchemy import and_

    from app.db.session import run_with_db_session
    from app.models.poll import Poll

    def update_expired_polls(db):
        date_now = datetime.utcnow()
        expired_polls = db.query(Poll).filter(
            and_(Poll.date_finish <= date_now, Poll.is_finished.is_(False))
        )
        for poll in expired_polls:
            poll.is_finished = True
        db.commit()

    run_with_db_session(update_expired_polls)


def _run_batch_prune_storage() -> None:
    import functools

    from google.api_core.exceptions import NotFound
    from sqlalchemy import and_, func

    from app import crud
    from app.api import deps
    from app.db.session import run_with_db_session
    from app.models.artifact import Artifact
    from app.models.category import Category
    from app.models.order_artifact import OrderArtifact
    from app.models.product import Product

    def get_artifacts_to_prune(db):
        query_filters = [Category.is_per_round, Artifact.state != "pruned"]
        query_filter = functools.reduce(and_, query_filters)

        subq = (
            db.query(
                Artifact.product_id,
                func.max(Artifact.round_tournament).label("max_round"),
            )
            .group_by(Artifact.product_id)
            .subquery()
        )

        artifacts_to_prune = (
            db.query(Artifact)
            .join(Artifact.product)
            .join(Product.category)
            .join(
                subq,
                and_(
                    Artifact.product_id == subq.c.product_id,
                    Artifact.round_tournament < subq.c.max_round,
                ),
            )
            .filter(query_filter)
            .all()
        )

        return [
            {"id": artifact.id, "object_name": artifact.object_name}
            for artifact in artifacts_to_prune
        ]

    artifacts_to_prune = run_with_db_session(get_artifacts_to_prune)
    print(f"{len(artifacts_to_prune)} artifacts to prune")

    bucket = deps.get_gcs_bucket()
    for artifact in artifacts_to_prune:
        object_name = artifact["object_name"]
        if object_name:
            try:
                blob = bucket.blob(object_name)
                blob.delete()
            except NotFound:
                pass

    def mark_artifacts_pruned(db):
        for artifact_data in artifacts_to_prune:
            artifact = crud.artifact.get(db, id=artifact_data["id"])
            if artifact:
                artifact.state = "pruned"
        db.commit()

    run_with_db_session(mark_artifacts_pruned)

    def get_order_artifacts_to_prune(db):
        order_artifacts_to_prune = (
            db.query(OrderArtifact)
            .filter(OrderArtifact.state == "marked_for_pruning")
            .all()
        )
        return [
            {"id": artifact.id, "object_name": artifact.object_name}
            for artifact in order_artifacts_to_prune
        ]

    order_artifacts_to_prune = run_with_db_session(get_order_artifacts_to_prune)
    print(f"{len(order_artifacts_to_prune)} order artifacts to prune")

    for order_artifact in order_artifacts_to_prune:
        object_name = order_artifact["object_name"]
        if object_name:
            try:
                blob = bucket.blob(object_name)
                blob.delete()
            except NotFound:
                pass

    def mark_order_artifacts_pruned(db):
        for artifact_data in order_artifacts_to_prune:
            order_artifact = crud.order_artifact.get(db, id=artifact_data["id"])
            if order_artifact:
                order_artifact.state = "pruned"
        db.commit()

    run_with_db_session(mark_order_artifacts_pruned)


TASK_RUNNERS: Dict[str, Callable[..., Any]] = {
    TASK_BATCH_SUBMIT_NUMERAI_MODELS: _run_batch_submit_numerai_models,
    TASK_BATCH_UPDATE_NUMERAI_MODELS: _run_batch_update_numerai_models,
    TASK_BATCH_UPDATE_NUMERAI_MODEL_SCORES: _run_batch_update_numerai_model_scores,
    TASK_CHECK_NUMERAI_SUBMISSION: _run_check_numerai_submission,
    TASK_SEND_EMAIL: _run_send_email,
    TASK_SEND_NEW_ARTIFACT_EMAILS: _run_send_new_artifact_emails,
    TASK_SEND_NEW_ORDER_ARTIFACT_EMAILS: _run_send_new_order_artifact_emails,
    TASK_TRIGGER_WEBHOOK_FOR_PRODUCT: _run_trigger_webhook_for_product,
    TASK_UPDATE_ACTIVE_ROUND: _run_update_active_round,
    TASK_UPDATE_NUMERAI_MODEL: _run_update_numerai_model,
    TASK_UPDATE_PAYMENT: _run_update_payment,
    TASK_UPLOAD_NUMERAI_ARTIFACT: _run_upload_numerai_artifact,
    TASK_VALIDATE_ARTIFACT_UPLOAD: _run_validate_artifact_upload,
    TASK_SEND_ORDER_ARTIFACT_UPLOAD_REMINDER_EMAILS: (
        _run_send_order_artifact_upload_reminder_emails
    ),
    TASK_UPDATE_GLOBALS_STATS: _run_update_globals_stats,
    TASK_BATCH_UPDATE_PAYMENTS: _run_batch_update_payments,
    TASK_BATCH_UPDATE_STAKE_SNAPSHOTS: _run_batch_update_stake_snapshots,
    TASK_BATCH_UPDATE_PRODUCT_SALES_STATS: _run_batch_update_product_sales_stats,
    TASK_BATCH_UPDATE_POLLS: _run_batch_update_polls,
    TASK_BATCH_PRUNE_STORAGE: _run_batch_prune_storage,
}
