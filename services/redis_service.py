import redis
from redis.connection import ConnectionPool
import time
import logging
from typing import Optional, Set
from config import (
    REDIS_HOST,
    REDIS_PORT,
    REDIS_DB,
    REDIS_PASSWORD,
    REDIS_MAX_CONNECTIONS,
    REDIS_SOCKET_TIMEOUT,
    REDIS_SOCKET_CONNECT_TIMEOUT,
    TASK_PENDING_TIMEOUT,
    TASK_PROCESSING_TIMEOUT,
    CELERY_RESULT_EXPIRES
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class RedisPoolManager:
    _instance = None
    _pool: Optional[ConnectionPool] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init_pool()
        return cls._instance

    def _init_pool(self):
        self._pool = ConnectionPool(
            host=REDIS_HOST,
            port=REDIS_PORT,
            db=REDIS_DB,
            password=REDIS_PASSWORD,
            max_connections=REDIS_MAX_CONNECTIONS,
            socket_timeout=REDIS_SOCKET_TIMEOUT,
            socket_connect_timeout=REDIS_SOCKET_CONNECT_TIMEOUT,
            socket_keepalive=True,
            retry_on_timeout=True,
            decode_responses=False
        )
        logger.info("Redis connection pool initialized")

    def get_pool(self) -> ConnectionPool:
        return self._pool

    def get_client(self) -> redis.Redis:
        return redis.Redis(connection_pool=self._pool)

    def close(self):
        if self._pool:
            self._pool.disconnect()
            logger.info("Redis connection pool closed")


class TaskCleanupService:
    def __init__(self):
        self.redis_manager = RedisPoolManager()
        self.redis = self.redis_manager.get_client()

    def get_stuck_pending_tasks(self) -> Set[str]:
        stuck_tasks = set()
        current_time = time.time()

        try:
            for key in self.redis.scan_iter("celery-task-meta-*"):
                try:
                    task_data = self.redis.get(key)
                    if task_data:
                        import json
                        task_meta = json.loads(task_data)
                        task_status = task_meta.get("status", "PENDING")

                        if task_status == "PENDING":
                            task_time = task_meta.get("date_done")
                            if task_time:
                                from datetime import datetime
                                if isinstance(task_time, str):
                                    task_time = datetime.fromisoformat(task_time.replace("Z", "+00:00"))
                                    task_timestamp = task_time.timestamp()
                                else:
                                    task_timestamp = float(task_time)

                                if (current_time - task_timestamp) > TASK_PENDING_TIMEOUT:
                                    task_id = key.decode().replace("celery-task-meta-", "")
                                    stuck_tasks.add(task_id)
                except Exception as e:
                    logger.debug(f"Error processing task {key}: {e}")
                    continue
        except Exception as e:
            logger.error(f"Error scanning pending tasks: {e}")

        return stuck_tasks

    def get_stuck_processing_tasks(self) -> Set[str]:
        stuck_tasks = set()
        current_time = time.time()

        try:
            for key in self.redis.scan_iter("celery-task-meta-*"):
                try:
                    task_data = self.redis.get(key)
                    if task_data:
                        import json
                        task_meta = json.loads(task_data)
                        task_status = task_meta.get("status")

                        if task_status == "PROCESSING" or task_status == "STARTED":
                            task_time = task_meta.get("date_done")
                            if task_time:
                                from datetime import datetime
                                if isinstance(task_time, str):
                                    task_time = datetime.fromisoformat(task_time.replace("Z", "+00:00"))
                                    task_timestamp = task_time.timestamp()
                                else:
                                    task_timestamp = float(task_time)

                                if (current_time - task_timestamp) > TASK_PROCESSING_TIMEOUT:
                                    task_id = key.decode().replace("celery-task-meta-", "")
                                    stuck_tasks.add(task_id)
                except Exception as e:
                    logger.debug(f"Error processing task {key}: {e}")
                    continue
        except Exception as e:
            logger.error(f"Error scanning processing tasks: {e}")

        return stuck_tasks

    def cleanup_expired_results(self) -> int:
        cleaned_count = 0
        current_time = time.time()

        try:
            for key in self.redis.scan_iter("celery-task-meta-*"):
                try:
                    task_data = self.redis.get(key)
                    if task_data:
                        import json
                        task_meta = json.loads(task_data)
                        task_time = task_meta.get("date_done")

                        if task_time:
                            from datetime import datetime
                            if isinstance(task_time, str):
                                task_time = datetime.fromisoformat(task_time.replace("Z", "+00:00"))
                                task_timestamp = task_time.timestamp()
                            else:
                                task_timestamp = float(task_time)

                            if (current_time - task_timestamp) > CELERY_RESULT_EXPIRES:
                                self.redis.delete(key)
                                cleaned_count += 1
                except Exception as e:
                    logger.debug(f"Error cleaning task {key}: {e}")
                    continue
        except Exception as e:
            logger.error(f"Error cleaning expired results: {e}")

        if cleaned_count > 0:
            logger.info(f"Cleaned up {cleaned_count} expired task results")
        return cleaned_count

    def mark_timed_out_task(self, task_id: str, error_msg: str) -> bool:
        try:
            key = f"celery-task-meta-{task_id}"
            import json
            task_meta = {
                "task_id": task_id,
                "status": "FAILURE",
                "result": {"status": "FAILURE", "error": error_msg},
                "date_done": time.time(),
                "traceback": None,
                "children": []
            }
            self.redis.setex(key, CELERY_RESULT_EXPIRES, json.dumps(task_meta))
            logger.info(f"Marked task {task_id} as timed out: {error_msg}")
            return True
        except Exception as e:
            logger.error(f"Error marking task {task_id} as timed out: {e}")
            return False

    def cleanup_stuck_tasks(self) -> dict:
        stuck_pending = self.get_stuck_pending_tasks()
        stuck_processing = self.get_stuck_processing_tasks()

        result = {
            "stuck_pending": len(stuck_pending),
            "stuck_processing": len(stuck_processing),
            "cleaned": 0
        }

        for task_id in stuck_pending:
            if self.mark_timed_out_task(task_id, "Task timed out while pending in queue"):
                result["cleaned"] += 1

        for task_id in stuck_processing:
            if self.mark_timed_out_task(task_id, "Task timed out while processing"):
                result["cleaned"] += 1

        if result["cleaned"] > 0:
            logger.info(f"Cleaned up {result['cleaned']} stuck tasks")

        return result

    def get_redis_memory_usage(self) -> dict:
        try:
            info = self.redis.info("memory")
            return {
                "used_memory_human": info.get("used_memory_human", "N/A"),
                "used_memory_peak_human": info.get("used_memory_peak_human", "N/A"),
                "mem_fragmentation_ratio": info.get("mem_fragmentation_ratio", 0),
                "connected_clients": self.redis.info("clients").get("connected_clients", 0)
            }
        except Exception as e:
            logger.error(f"Error getting Redis memory info: {e}")
            return {}

    def force_gc_cleanup(self):
        try:
            self.redis.execute_command("MEMORY PURGE")
            logger.info("Redis memory purge executed")
        except Exception as e:
            logger.debug(f"Memory purge not supported: {e}")


def get_redis_client() -> redis.Redis:
    return RedisPoolManager().get_client()
