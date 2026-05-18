import uuid
from pathlib import Path
from fastapi import UploadFile
from PIL import Image
from config import UPLOAD_DIR, ALLOWED_EXTENSIONS, MAX_IMAGE_SIZE


class FileService:
    @staticmethod
    def _is_allowed_file(filename: str) -> bool:
        return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

    @staticmethod
    def _resize_image(image_path: Path, max_size: tuple) -> None:
        with Image.open(image_path) as img:
            if img.size[0] > max_size[0] or img.size[1] > max_size[1]:
                img.thumbnail(max_size)
                img.save(image_path)

    @staticmethod
    async def save_upload_file(file: UploadFile, prefix: str = "") -> str:
        if not FileService._is_allowed_file(file.filename):
            raise ValueError(f"File extension not allowed. Allowed: {ALLOWED_EXTENSIONS}")

        ext = file.filename.rsplit(".", 1)[1].lower()
        filename = f"{prefix}{uuid.uuid4().hex}.{ext}"
        file_path = UPLOAD_DIR / filename

        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)

        FileService._resize_image(file_path, MAX_IMAGE_SIZE)

        return str(file_path)

    @staticmethod
    def delete_file(file_path: str) -> None:
        path = Path(file_path)
        if path.exists():
            path.unlink()
