"""
service/market_agent_service.py
Windows NT Service for MarketAgent — powered by pywin32.

Commands (run as Administrator):
  python service\market_agent_service.py install   → register the service
  python service\market_agent_service.py start     → start it
  python service\market_agent_service.py stop      → stop it
  python service\market_agent_service.py restart   → restart it
  python service\market_agent_service.py remove    → unregister it
  python service\market_agent_service.py debug     → run in console (no service wrapper)
  python service\market_agent_service.py status    → print current state
"""

import sys
import os
import threading
import time

# ── Ensure project root is on sys.path when running under the SCM ────────────
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import win32serviceutil
import win32service
import win32event
import win32api
import servicemanager
import pywintypes

from logging_setup.logger import setup_logger
from loguru import logger


class MarketAgentService(win32serviceutil.ServiceFramework):

    _svc_name_         = 'MarketAgent'
    _svc_display_name_ = 'MarketAgent — Market Intelligence'
    _svc_description_  = (
        'Monitors stocks, ETFs and cryptocurrencies. '
        'Sends advisory Telegram alerts. '
        'No orders are placed. Advisory use only.'
    )

    # Service start mode: SERVICE_AUTO_START so it survives reboots
    _svc_start_type_   = win32service.SERVICE_AUTO_START

    # Restart the service automatically up to 3 times after failure
    _svc_error_control_ = win32service.SERVICE_ERROR_NORMAL

    def __init__(self, args):
        win32serviceutil.ServiceFramework.__init__(self, args)
        # Event that SvcStop() sets to signal the main thread to exit
        self._stop_event      = win32event.CreateEvent(None, 0, 0, None)
        self._scheduler       = None
        self._scheduler_thread = None

    # ── Called by SCM when the service should start ──────────────────────────

    def SvcDoRun(self):
        servicemanager.LogMsg(
            servicemanager.EVENTLOG_INFORMATION_TYPE,
            servicemanager.PYS_SERVICE_STARTED,
            (self._svc_name_, ' is starting'),
        )
        try:
            setup_logger()
            logger.info("MarketAgent service starting...")
            self._report(win32service.SERVICE_START_PENDING)
            self._start_scheduler()
            self._report(win32service.SERVICE_RUNNING)
            logger.info("MarketAgent service running.")

            # Block until SvcStop() fires the event
            win32event.WaitForSingleObject(self._stop_event, win32event.INFINITE)

        except Exception as exc:
            logger.critical(f"Fatal service error: {exc}")
            servicemanager.LogErrorMsg(f"MarketAgent fatal error: {exc}")
            self._report(win32service.SERVICE_STOPPED)
            return

        self._shutdown()

    # ── Called by SCM when the service should stop ───────────────────────────

    def SvcStop(self):
        logger.info("Stop signal received.")
        self._report(win32service.SERVICE_STOP_PENDING)
        win32event.SetEvent(self._stop_event)

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _report(self, state: int) -> None:
        """Report service state to the Windows SCM."""
        self.ReportServiceStatus(state)

    def _start_scheduler(self) -> None:
        """Launch the APScheduler in a background daemon thread."""
        from scheduler.job_runner import start_scheduler

        def _run():
            try:
                # blocking=False → returns the scheduler object without blocking
                self._scheduler = start_scheduler(blocking=False)
                logger.info("Scheduler thread running.")
            except Exception as exc:
                logger.critical(f"Scheduler failed to start: {exc}")
                win32event.SetEvent(self._stop_event)   # force service stop

        self._scheduler_thread = threading.Thread(
            target=_run,
            name='market-agent-scheduler',
            daemon=True,
        )
        self._scheduler_thread.start()

        # Give the scheduler up to 15 s to initialise before reporting RUNNING
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if self._scheduler is not None:
                break
            time.sleep(0.5)

    def _shutdown(self) -> None:
        """Graceful shutdown: stop scheduler then report STOPPED."""
        logger.info("Shutting down scheduler...")
        if self._scheduler and self._scheduler.running:
            try:
                self._scheduler.shutdown(wait=False)
                logger.info("Scheduler stopped.")
            except Exception as exc:
                logger.warning(f"Scheduler shutdown error (ignored): {exc}")

        servicemanager.LogMsg(
            servicemanager.EVENTLOG_INFORMATION_TYPE,
            servicemanager.PYS_SERVICE_STOPPED,
            (self._svc_name_, ''),
        )
        logger.info("MarketAgent service stopped.")
        self._report(win32service.SERVICE_STOPPED)


# ── Custom 'status' command ───────────────────────────────────────────────────

def _print_status():
    try:
        status = win32serviceutil.QueryServiceStatus('MarketAgent')
        codes = {
            1: 'STOPPED',
            2: 'START PENDING',
            3: 'STOP PENDING',
            4: 'RUNNING',
            5: 'CONTINUE PENDING',
            6: 'PAUSE PENDING',
            7: 'PAUSED',
        }
        print(f"MarketAgent service: {codes.get(status[1], 'UNKNOWN')}")
    except pywintypes.error as exc:
        print(f"Cannot query service: {exc}")


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'status':
        _print_status()
        sys.exit(0)

    if len(sys.argv) == 1:
        # No arguments → launched by SCM
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(MarketAgentService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(MarketAgentService)
