import os
import zipfile
import uuid
import asyncio
import logging
from pathlib import Path
from typing import List, Dict, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from fastapi import UploadFile
from services.file_service import FileService
from services.task_service import TaskService
from config import UPLOAD_DIR, RESULT_DIR

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BATCH_DIR = UPLOAD_DIR / "batches"
BATCH_RESULT_DIR = RESULT_DIR / "batches"
BATCH_DIR.mkdir(parents=True, exist_ok=True)
BATCH_RESULT_DIR.mkdir(parents=True, exist_ok=True)

MAX_BATCH_CONCURRENCY = 4
ALLOWED_IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.bmp'}


class BatchProcessingService:
    _batch_status: Dict[str, dict] = {}

    @staticmethod
    async def extract_zip(file: UploadFile) -> tuple[str, List[str]]:
        batch_id = str(uuid.uuid4())
        batch_extract_dir = BATCH_DIR / batch_id
        batch_extract_dir.mkdir(parents=True, exist_ok=True)

        temp_zip_path = batch_extract_dir / f"upload_{batch_id}.zip"

        with open(temp_zip_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)

        extracted_files = []
        try:
            with zipfile.ZipFile(temp_zip_path, 'r') as zip_ref:
                for file_info in zip_ref.infolist():
                    if file_info.is_dir():
                        continue
                    
                    file_ext = Path(file_info.filename).suffix.lower()
                    if file_ext not in ALLOWED_IMAGE_EXTENSIONS:
                        continue
                    
                    extracted_path = zip_ref.extract(file_info, batch_extract_dir)
                    extracted_files.append(str(extracted_path))

        except zipfile.BadZipFile:
            raise ValueError("Invalid ZIP file")

        temp_zip_path.unlink()

        if not extracted_files:
            raise ValueError("No valid images found in ZIP file")

        logger.info(f"Batch {batch_id}: Extracted {len(extracted_files)} images")
        return batch_id, extracted_files

    @staticmethod
    def process_single_image(
        content_path: str,
        style_mask_path: str,
        alpha: float,
        batch_id: str,
        index: int
    ) -> dict:
        try:
            task_id = TaskService.submit_generation_task(
                content_path=content_path,
                style_mask_path=style_mask_path,
                alpha=alpha
            )
            return {
                "index": index,
                "original_file": Path(content_path).name,
                "task_id": task_id,
                "status": "PENDING",
                "error": None
            }
        except Exception as e:
            logger.error(f"Batch {batch_id}: Error submitting task for {content_path}: {e}")
            return {
                "index": index,
                "original_file": Path(content_path).name,
                "task_id": None,
                "status": "FAILURE",
                "error": str(e)
            }

    @staticmethod
    async def submit_batch_tasks(
        batch_id: str,
        content_paths: List[str],
        style_mask_path: str,
        alpha: float = 1.0
    ) -> dict:
        tasks = []
        
        with ThreadPoolExecutor(max_workers=MAX_BATCH_CONCURRENCY) as executor:
            futures = []
            for idx, content_path in enumerate(content_paths):
                future = executor.submit(
                    BatchProcessingService.process_single_image,
                    content_path,
                    style_mask_path,
                    alpha,
                    batch_id,
                    idx
                )
                futures.append(future)

            for future in as_completed(futures):
                tasks.append(future.result())

        tasks.sort(key=lambda x: x["index"])

        batch_info = {
            "batch_id": batch_id,
            "total": len(content_paths),
            "completed": 0,
            "failed": sum(1 for t in tasks if t["status"] == "FAILURE"),
            "status": "PROCESSING",
            "tasks": tasks,
            "result_zip": None,
            "created_at": asyncio.get_event_loop().time()
        }

        BatchProcessingService._batch_status[batch_id] = batch_info
        logger.info(f"Batch {batch_id}: Submitted {len(tasks)} tasks")

        return batch_info

    @staticmethod
    def get_batch_status(batch_id: str) -> Optional[dict]:
        batch_info = BatchProcessingService._batch_status.get(batch_id)
        if not batch_info:
            return None

        completed = 0
        failed = 0
        result_files = []

        for task in batch_info["tasks"]:
            if task["task_id"]:
                task_status = TaskService.get_task_status(task["task_id"])
                task["status"] = task_status.get("status", "PENDING")
                
                if task["status"] == "SUCCESS":
                    completed += 1
                    result = task_status.get("result", {})
                    if result:
                        task["result_file"] = result.get("filename")
                        result_files.append(result.get("filename"))
                elif task["status"] == "FAILURE":
                    failed += 1
                    task["error"] = task_status.get("error", "Unknown error")

        batch_info["completed"] = completed
        batch_info["failed"] = failed

        if completed + failed == batch_info["total"]:
            batch_info["status"] = "COMPLETED" if failed == 0 else "PARTIAL"
        elif completed > 0 or failed > 0:
            batch_info["status"] = "PROCESSING"

        return batch_info

    @staticmethod
    def create_result_zip(batch_id: str) -> Optional[str]:
        batch_info = BatchProcessingService.get_batch_status(batch_id)
        if not batch_info:
            return None

        result_files = []
        for task in batch_info["tasks"]:
            if task.get("result_file"):
                result_path = RESULT_DIR / task["result_file"]
                if result_path.exists():
                    result_files.append((result_path, task["original_file"]))

        if not result_files:
            return None

        zip_filename = f"batch_result_{batch_id}.zip"
        zip_path = BATCH_RESULT_DIR / zip_filename

        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for file_path, original_name in result_files:
                ext = Path(original_name).suffix
                base_name = Path(original_name).stem
                arcname = f"{base_name}_defect{ext}"
                zipf.write(file_path, arcname)

        batch_info["result_zip"] = zip_filename
        logger.info(f"Batch {batch_id}: Created result ZIP with {len(result_files)} files")

        return zip_filename

    @staticmethod
    def get_all_batches() -> List[dict]:
        return [
            {
                "batch_id": batch_id,
                "status": info["status"],
                "total": info["total"],
                "completed": info["completed"],
                "failed": info["failed"],
                "has_result": bool(info.get("result_zip"))
            }
            for batch_id, info in BatchProcessingService._batch_status.items()
        ]

    @staticmethod
    def cleanup_batch(batch_id: str) -> bool:
        batch_dir = BATCH_DIR / batch_id
        if batch_dir.exists():
            import shutil
            shutil.rmtree(batch_dir)

        if batch_id in BatchProcessingService._batch_status:
            del BatchProcessingService._batch_status[batch_id]

        return True
