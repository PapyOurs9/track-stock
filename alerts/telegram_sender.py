"""
alerts/telegram_sender.py
Sends messages to Telegram using the HTTP Bot API directly via requests.

Design decisions:
  - No asyncio, no python-telegram-bot library.
  - Pure synchronous HTTP (requests.post) — safe in any thread context.
  - 3 retries with exponential backoff.
  - Handles rate limits (HTTP 429) by respecting Retry-After header.
  - On permanent failure: marks alert FAILED in DB + logs to SystemLogs.
  - Messages longer than 4096 chars are split automatically.
"""

from __future__ import annotations
import time
import requests
from loguru import logger

from config.settings import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from database.repositories import mark_alert_sent, mark_alert_failed, log_to_db

_MAX_RETRIES     = 3
_BASE_DELAY      = 3    # seconds, doubled on each retry
_TIMEOUT         = 15   # HTTP request timeout (seconds)
_MAX_MSG_LEN     = 4096 # Telegram hard limit per message


def send_telegram_message(
    message: str,
    alert_id: int | None = None,
    chat_id: str | None  = None,
    alert_type: str      = "INFO",
) -> bool:
    """
    Send a plain-text message to Telegram.

    Args:
        message    : text content (auto-split if > 4096 chars)
        alert_id   : if set, updates Alerts.delivery_status on success/failure
        chat_id    : override default chat — defaults to TELEGRAM_CHAT_ID
        alert_type : label used in DB logs

    Returns:
        True on success, False on permanent failure.
    """
    if not _credentials_ok():
        logger.error("Telegram not configured — TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID missing.")
        if alert_id:
            mark_alert_failed(alert_id, "NOT_CONFIGURED")
        return False

    target = chat_id or TELEGRAM_CHAT_ID
    chunks = _split_message(message)

    for chunk in chunks:
        ok = _send_with_retry(chunk, target, alert_id, alert_type)
        if not ok:
            return False

    if alert_id:
        mark_alert_sent(alert_id)
    return True


def send_system_error(module: str, error: str, job: str = "") -> None:
    """Send a system error alert. No alert_id — not tied to a signal."""
    from alerts.alert_formatter import format_system_error
    msg = format_system_error(module, error, job)
    send_telegram_message(msg, alert_type="SYSTEM_ERROR")


def test_telegram_connection() -> bool:
    """Send a ping to verify credentials. Returns True on success."""
    msg = (
        "✅ MarketAgent — Connection Test\n"
        "Bot is online and connected.\n"
        "Advisory system only. No orders are placed."
    )
    ok = send_telegram_message(msg, alert_type="INFO")
    logger.info(f"Telegram connection test: {'SUCCESS' if ok else 'FAILED'}.")
    return ok


# ── Internals ─────────────────────────────────────────────────────────────────

def _send_with_retry(
    text: str,
    chat_id: str,
    alert_id: int | None,
    alert_type: str,
) -> bool:
    url      = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload  = {"chat_id": chat_id, "text": text}
    last_err = ""

    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            resp = requests.post(url, json=payload, timeout=_TIMEOUT)

            if resp.status_code == 200:
                logger.info(
                    f"Telegram sent OK "
                    f"(alert_id={alert_id}, type={alert_type}, attempt={attempt})."
                )
                return True

            if resp.status_code == 429:
                # Rate limited — Telegram returns Retry-After in the JSON body
                retry_after = _parse_retry_after(resp) or (_BASE_DELAY * attempt * 2)
                logger.warning(
                    f"Telegram 429 rate-limit — waiting {retry_after}s "
                    f"(attempt {attempt})."
                )
                time.sleep(retry_after)
                last_err = "HTTP 429 Rate Limited"
                continue

            if resp.status_code == 403:
                # Bot was blocked or removed — no point retrying
                last_err = f"HTTP 403 Forbidden: {resp.text[:200]}"
                logger.error(f"Telegram Forbidden: {last_err}")
                break

            # Other HTTP error — retry
            last_err = f"HTTP {resp.status_code}: {resp.text[:200]}"
            logger.warning(
                f"Telegram HTTP error attempt {attempt}/{_MAX_RETRIES}: {last_err}"
            )
            time.sleep(_BASE_DELAY * attempt)

        except requests.Timeout:
            last_err = "Connection timed out"
            logger.warning(f"Telegram timeout attempt {attempt}/{_MAX_RETRIES}.")
            time.sleep(_BASE_DELAY * attempt)

        except requests.ConnectionError as exc:
            last_err = str(exc)
            logger.warning(
                f"Telegram connection error attempt {attempt}/{_MAX_RETRIES}: {exc}"
            )
            time.sleep(_BASE_DELAY * attempt)

        except Exception as exc:
            last_err = str(exc)
            logger.error(
                f"Telegram unexpected error attempt {attempt}/{_MAX_RETRIES}: {exc}"
            )
            time.sleep(_BASE_DELAY * attempt)

    # All retries exhausted
    logger.error(
        f"Telegram delivery failed after {_MAX_RETRIES} attempts "
        f"(alert_id={alert_id}): {last_err}"
    )
    if alert_id:
        mark_alert_failed(alert_id, last_err[:500])

    log_to_db(
        level="ERROR",
        module="telegram_sender",
        message=(
            f"Delivery failed — alert_id={alert_id}, "
            f"type={alert_type}: {last_err}"
        ),
        job_name="alerts",
    )
    return False


def _split_message(message: str) -> list[str]:
    """Split a message into chunks ≤ 4096 chars, splitting at newlines."""
    if len(message) <= _MAX_MSG_LEN:
        return [message]

    chunks: list[str] = []
    while message:
        if len(message) <= _MAX_MSG_LEN:
            chunks.append(message)
            break
        split_at = message.rfind("\n", 0, _MAX_MSG_LEN)
        if split_at == -1:
            split_at = _MAX_MSG_LEN
        chunks.append(message[:split_at])
        message = message[split_at:].lstrip("\n")

    return chunks


def _parse_retry_after(resp: requests.Response) -> int | None:
    """Extract retry_after seconds from Telegram rate-limit response."""
    try:
        body = resp.json()
        params = body.get("parameters", {})
        return int(params.get("retry_after", 0)) or None
    except Exception:
        return None


def _credentials_ok() -> bool:
    return bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)
