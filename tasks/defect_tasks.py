import time
import uuid
from pathlib import Path
from tasks.celery_app import celery
from models.adain_model import DefectEnhancementModel
from config import RESULT_DIR

_model_instance = None


def get_model_instance():
    global _model_instance
    if _model_instance is None:
        _model_instance = DefectEnhancementModel()
    return _model_instance


@celery.task(bind=True, name="generate_defect_sample")
def generate_defect_sample_task(
    self,
    content_path: str,
    style_mask_path: str,
    alpha: float = 1.0
):
    self.update_state(state="PROCESSING", meta={"status": "Initializing model"})

    try:
        model = get_model_instance()

        self.update_state(state="PROCESSING", meta={"status": "Loading images and generating defect"})
        time.sleep(1)

        output_filename = f"defect_{uuid.uuid4().hex}.png"
        output_path = str(RESULT_DIR / output_filename)

        result_path = model.generate_defect_sample(
            content_path=content_path,
            style_mask_path=style_mask_path,
            output_path=output_path,
            alpha=alpha
        )

        return {
            "status": "SUCCESS",
            "result_path": result_path,
            "filename": output_filename
        }

    except Exception as e:
        return {
            "status": "FAILURE",
            "error": str(e)
        }
