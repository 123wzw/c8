import asyncio
import logging
from typing import Optional
from services.task_service import TaskService

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class BackgroundScheduler:
    _instance = None
    _task: Optional[asyncio.Task] = None
    _running: bool = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    async def _cleanup_loop(self):
        while self._running:
            try:
                logger.info("Running scheduled cleanup...")

                stuck_result = TaskService.cleanup_stuck_tasks()
                if stuck_result["cleaned"] > 0:
                    logger.info(f"Cleaned {stuck_result['cleaned']} stuck tasks")

                expired_count = TaskService.cleanup_expired_results()
                if expired_count > 0:
                    logger.info(f"Cleaned {expired_count} expired results")

            except Exception as e:
                logger.error(f"Error in cleanup loop: {e}")

            await asyncio.sleep(60)

    def start(self):
        if not self._running:
            self._running = True
            self._task = asyncio.create_task(self._cleanup_loop())
            logger.info("Background scheduler started")

    def stop(self):
        if self._running:
            self._running = False
            if self._task:
                self._task.cancel()
            logger.info("Background scheduler stopped")


_scheduler = BackgroundScheduler()


def start_background_scheduler():
    _scheduler.start()


def stop_background_scheduler():
    _scheduler.stop()
