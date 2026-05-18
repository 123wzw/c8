from fastapi import APIRouter, UploadFile, File, HTTPException, status
from fastapi.responses import FileResponse
from pathlib import Path
from api.schemas import (
    UploadResponse, TaskResponse, TaskStatusResponse, GenerateRequest,
    BatchGenerateRequest, BatchResponse, BatchStatusResponse, BatchListResponse
)
from services.file_service import FileService
from services.task_service import TaskService
from services.batch_service import BatchProcessingService
from config import RESULT_DIR

router = APIRouter(prefix="/api/v1", tags=["defect-enhancement"])


@router.post("/upload", response_model=UploadResponse)
async def upload_images(
    content_image: UploadFile = File(..., description="Standard good sample image"),
    defect_mask: UploadFile = File(..., description="Defect mask image")
):
    try:
        content_path = await FileService.save_upload_file(content_image, prefix="content_")
        mask_path = await FileService.save_upload_file(defect_mask, prefix="mask_")

        return UploadResponse(
            success=True,
            content_path=content_path,
            style_mask_path=mask_path,
            message="Images uploaded successfully"
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/generate", response_model=TaskResponse)
async def generate_defect(request: GenerateRequest):
    try:
        if not Path(request.content_path).exists():
            raise HTTPException(status_code=404, detail="Content image not found")
        if not Path(request.style_mask_path).exists():
            raise HTTPException(status_code=404, detail="Defect mask not found")

        task_id = TaskService.submit_generation_task(
            content_path=request.content_path,
            style_mask_path=request.style_mask_path,
            alpha=request.alpha
        )

        return TaskResponse(
            task_id=task_id,
            status="PENDING",
            message="Generation task submitted successfully"
        )
    except RuntimeError as e:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.get("/task/{task_id}", response_model=TaskStatusResponse)
async def get_task_status(task_id: str):
    try:
        result = TaskService.get_task_status(task_id)
        return TaskStatusResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.get("/results/{filename}")
async def get_result_image(filename: str):
    file_path = RESULT_DIR / filename
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(file_path)


@router.delete("/task/{task_id}")
async def cancel_task(task_id: str):
    try:
        success = TaskService.cancel_task(task_id)
        if success:
            return {"success": True, "message": "Task cancelled successfully"}
        return {"success": False, "message": "Task cannot be cancelled or already completed"}
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/batch/upload", response_model=UploadResponse)
async def batch_upload_zip(
    content_zip: UploadFile = File(..., description="ZIP file containing multiple good sample images"),
    defect_mask: UploadFile = File(..., description="Defect mask image")
):
    try:
        if not content_zip.filename.lower().endswith('.zip'):
            raise HTTPException(status_code=400, detail="Content file must be a ZIP archive")

        batch_id, extracted_files = await BatchProcessingService.extract_zip(content_zip)
        mask_path = await FileService.save_upload_file(defect_mask, prefix="mask_batch_")

        return UploadResponse(
            success=True,
            content_path=batch_id,
            style_mask_path=mask_path,
            message=f"Successfully extracted {len(extracted_files)} images from ZIP file"
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/batch/generate", response_model=BatchResponse)
async def batch_generate(request: BatchGenerateRequest):
    try:
        from services.batch_service import BATCH_DIR
        
        batch_id = request.batch_id
        
        batch_extract_dir = BATCH_DIR / batch_id
        if not batch_extract_dir.exists():
            raise HTTPException(status_code=404, detail="Batch not found. Please upload first")

        if not Path(request.style_mask_path).exists():
            raise HTTPException(status_code=404, detail="Defect mask not found")

        content_paths = []
        for ext in ['.png', '.jpg', '.jpeg', '.bmp']:
            content_paths.extend(str(p) for p in batch_extract_dir.glob(f"*{ext}"))
            content_paths.extend(str(p) for p in batch_extract_dir.glob(f"*{ext.upper()}"))

        if not content_paths:
            raise HTTPException(status_code=400, detail="No images found in batch")

        batch_info = await BatchProcessingService.submit_batch_tasks(
            batch_id=batch_id,
            content_paths=content_paths,
            style_mask_path=request.style_mask_path,
            alpha=request.alpha
        )

        return BatchResponse(
            batch_id=batch_id,
            status=batch_info["status"],
            total=batch_info["total"],
            completed=batch_info["completed"],
            failed=batch_info["failed"],
            message=f"Batch generation started with {len(content_paths)} images"
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.get("/batch/{batch_id}", response_model=BatchStatusResponse)
async def get_batch_status(batch_id: str):
    try:
        batch_info = BatchProcessingService.get_batch_status(batch_id)
        if not batch_info:
            raise HTTPException(status_code=404, detail="Batch not found")

        return BatchStatusResponse(**batch_info)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.get("/batch/{batch_id}/download")
async def download_batch_result(batch_id: str):
    try:
        zip_filename = BatchProcessingService.create_result_zip(batch_id)
        if not zip_filename:
            raise HTTPException(status_code=404, detail="No results available for this batch")

        from services.batch_service import BATCH_RESULT_DIR
        zip_path = BATCH_RESULT_DIR / zip_filename

        if not zip_path.exists():
            raise HTTPException(status_code=404, detail="Result ZIP not found")

        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename=f"defect_samples_{batch_id}.zip"
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.get("/batches", response_model=BatchListResponse)
async def list_all_batches():
    try:
        batches = BatchProcessingService.get_all_batches()
        return BatchListResponse(batches=batches)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.delete("/batch/{batch_id}")
async def cleanup_batch(batch_id: str):
    try:
        success = BatchProcessingService.cleanup_batch(batch_id)
        if success:
            return {"success": True, "message": "Batch cleaned up successfully"}
        return {"success": False, "message": "Batch not found"}
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/admin/cleanup-stuck")
async def cleanup_stuck_tasks():
    try:
        result = TaskService.cleanup_stuck_tasks()
        return {
            "success": True,
            "message": f"Cleaned {result['cleaned']} stuck tasks",
            "details": result
        }
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/admin/cleanup-expired")
async def cleanup_expired_results():
    try:
        count = TaskService.cleanup_expired_results()
        return {
            "success": True,
            "message": f"Cleaned {count} expired results"
        }
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.get("/admin/system-status")
async def get_system_status():
    try:
        status = TaskService.get_system_status()
        return {
            "success": True,
            "status": status
        }
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
