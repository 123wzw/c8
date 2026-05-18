from pydantic import BaseModel, Field
from typing import Optional, List


class GenerateRequest(BaseModel):
    content_path: str = Field(..., description="Path to the good sample image")
    style_mask_path: str = Field(..., description="Path to the defect mask image")
    alpha: Optional[float] = Field(1.0, ge=0.0, le=1.0, description="Style transfer strength")


class UploadResponse(BaseModel):
    success: bool
    content_path: str
    style_mask_path: str
    message: str


class TaskResponse(BaseModel):
    task_id: str
    status: str
    message: str


class TaskStatusResponse(BaseModel):
    task_id: str
    status: str
    message: Optional[str] = None
    result: Optional[dict] = None
    error: Optional[str] = None


class BatchGenerateRequest(BaseModel):
    batch_id: str = Field(..., description="Batch ID from upload response")
    style_mask_path: str = Field(..., description="Path to the defect mask image")
    alpha: Optional[float] = Field(1.0, ge=0.0, le=1.0, description="Style transfer strength")


class BatchTaskInfo(BaseModel):
    index: int
    original_file: str
    task_id: Optional[str] = None
    status: str
    error: Optional[str] = None
    result_file: Optional[str] = None


class BatchResponse(BaseModel):
    batch_id: str
    status: str
    total: int
    completed: int
    failed: int
    message: str


class BatchStatusResponse(BaseModel):
    batch_id: str
    status: str
    total: int
    completed: int
    failed: int
    tasks: List[BatchTaskInfo]
    result_zip: Optional[str] = None


class BatchListResponse(BaseModel):
    batches: List[dict]
