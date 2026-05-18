import time
import logging
from celery.result import AsyncResult
from tasks.defect_tasks import generate_defect_sample_task
from tasks.celery_app import celery
from services.redis_service import TaskCleanupService, get_redis_client
from config import TASK_PENDING_TIMEOUT, TASK_PROCESSING_TIMEOUT, MAX_CONCURRENT_TASKS

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class TaskService:
    _cleanup_service = None

    @classmethod
    def get_cleanup_service(cls) -> TaskCleanupService:
        if cls._cleanup_service is None:
            cls._cleanup_service = TaskCleanupService()
        return cls._cleanup_service

    @staticmethod
    def _get_active_task_count() -> int:
        try:
            redis_client = get_redis_client()
            active_count = 0
            for key in redis_client.scan_iter("celery-task-meta-*"):
                import json
                task_data = redis_client.get(key)
                if task_data:
                    task_meta = json.loads(task_data)
                    status = task_meta.get("status")
                    if status in ["PENDING", "PROCESSING", "STARTED"]:
                        active_count += 1
            return active_count
        except Exception as e:
            logger.error(f"Error getting active task count: {e}")
            return 0

    @staticmethod
    def submit_generation_task(
        content_path: str,
        style_mask_path: str,
        alpha: float = 1.0
    ) -> str:
        active_tasks = TaskService._get_active_task_count()
        if active_tasks >= MAX_CONCURRENT_TASKS:
            raise RuntimeError(
                f"Server is busy. Maximum concurrent tasks ({MAX_CONCURRENT_TASKS}) reached. "
                f"Please try again later."
            )

        task = generate_defect_sample_task.apply_async(
            args=[content_path, style_mask_path, alpha],
            time_limit=300,
            soft_time_limit=240
        )

        redis_client = get_redis_client()
        import json
        initial_meta = {
            "task_id": task.id,
            "status": "PENDING",
            "result": None,
            "date_done": time.time(),
            "traceback": None,
            "children": []
        }
        from config import CELERY_RESULT_EXPIRES
        redis_client.setex(
            f"celery-task-meta-{task.id}",
            CELERY_RESULT_EXPIRES,
            json.dumps(initial_meta)
        )

        logger.info(f"Task {task.id} submitted. Active tasks: {active_tasks + 1}/{MAX_CONCURRENT_TASKS}")
        return task.id

    @staticmethod
    def _check_task_timeout(task_id: str, task_status: str, task_date_done) -> dict:
        current_time = time.time()

        if task_date_done:
            from datetime import datetime
            if isinstance(task_date_done, str):
                try:
                    task_date_done = datetime.fromisoformat(task_date_done.replace("Z", "+00:00"))
                    task_timestamp = task_date_done.timestamp()
                except:
                    task_timestamp = current_time
            else:
                try:
                    task_timestamp = float(task_date_done)
                except:
                    task_timestamp = current_time

            elapsed = current_time - task_timestamp

            if task_status == "PENDING" and elapsed > TASK_PENDING_TIMEOUT:
                logger.warning(f"Task {task_id} pending timeout ({elapsed:.1f}s)")
                cleanup_service = TaskService.get_cleanup_service()
                cleanup_service.mark_timed_out_task(
                    task_id,
                    f"Task timed out while pending in queue (waited {elapsed:.1f}s)"
                )
                return {
                    "timeout": True,
                    "new_status": "FAILURE",
                    "error": f"Task timed out while pending (waited {elapsed:.1f}s)"
                }

            if task_status in ["PROCESSING", "STARTED"] and elapsed > TASK_PROCESSING_TIMEOUT:
                logger.warning(f"Task {task_id} processing timeout ({elapsed:.1f}s)")
                cleanup_service = TaskService.get_cleanup_service()
                cleanup_service.mark_timed_out_task(
                    task_id,
                    f"Task timed out while processing (ran {elapsed:.1f}s)"
                )
                return {
                    "timeout": True,
                    "new_status": "FAILURE",
                    "error": f"Task timed out while processing (ran {elapsed:.1f}s)"
                }

        return {"timeout": False}

    @staticmethod
    def get_task_status(task_id: str) -> dict:
        task = AsyncResult(task_id, app=celery)

        response = {
            "task_id": task_id,
            "status": task.status
        }

        task_date_done = None
        try:
            if task.state == "PENDING":
                redis_client = get_redis_client()
                task_data = redis_client.get(f"celery-task-meta-{task_id}")
                if task_data:
                    import json
                    task_meta = json.loads(task_data)
                    task_date_done = task_meta.get("date_done")
            elif hasattr(task, "result") and isinstance(task.result, dict):
                task_date_done = task.result.get("date_done")
        except Exception as e:
            logger.debug(f"Error getting task date: {e}")

        timeout_result = TaskService._check_task_timeout(
            task_id,
            task.status,
            task_date_done
        )

        if timeout_result.get("timeout"):
            response["status"] = timeout_result["new_status"]
            response["error"] = timeout_result["error"]
            return response

        if task.state == "PENDING":
            response["message"] = "Task is waiting in queue"
        elif task.state == "PROCESSING":
            try:
                response["message"] = task.info.get("status", "Processing")
            except:
                response["message"] = "Processing"
        elif task.state == "SUCCESS":
            try:
                result = task.result
                if isinstance(result, dict):
                    if result.get("status") == "SUCCESS":
                        response["result"] = {
                            "filename": result.get("filename"),
                            "result_path": result.get("result_path")
                        }
                    else:
                        response["status"] = "FAILURE"
                        response["error"] = result.get("error", "Unknown error")
                else:
                    response["error"] = "Invalid task result format"
            except Exception as e:
                response["status"] = "FAILURE"
                response["error"] = str(e)
        elif task.state == "FAILURE":
            try:
                if isinstance(task.result, dict):
                    response["error"] = task.result.get("error", str(task.result))
                else:
                    response["error"] = str(task.info) if task.info else "Task failed"
            except:
                response["error"] = "Task failed"

        return response

    @staticmethod
    def cancel_task(task_id: str) -> bool:
        task = AsyncResult(task_id, app=celery)
        if task.state in ["PENDING", "PROCESSING", "STARTED"]:
            task.revoke(terminate=True, signal="SIGTERM")

            cleanup_service = TaskService.get_cleanup_service()
            cleanup_service.mark_timed_out_task(task_id, "Task cancelled by user")

            logger.info(f"Task {task_id} cancelled by user")
            return True
        return False

    @staticmethod
    def cleanup_stuck_tasks() -> dict:
        cleanup_service = TaskService.get_cleanup_service()
        result = cleanup_service.cleanup_stuck_tasks()
        return result

    @staticmethod
    def cleanup_expired_results() -> int:
        cleanup_service = TaskService.get_cleanup_service()
        return cleanup_service.cleanup_expired_results()

    @staticmethod
    def get_system_status() -> dict:
        cleanup_service = TaskService.get_cleanup_service()
        memory_info = cleanup_service.get_redis_memory_usage()
        active_tasks = TaskService._get_active_task_count()

        return {
            "active_tasks": active_tasks,
            "max_concurrent_tasks": MAX_CONCURRENT_TASKS,
            "redis_memory": memory_info,
            "pending_timeout": TASK_PENDING_TIMEOUT,
            "processing_timeout": TASK_PROCESSING_TIMEOUT
        }
