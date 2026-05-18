from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from api.routes import router as defect_router
from services.scheduler_service import start_background_scheduler, stop_background_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_background_scheduler()
    yield
    stop_background_scheduler()


app = FastAPI(
    title="Defect Sample Enhancement API",
    description="Industrial manufacturing defect sample enhancement using AdaIN style transfer",
    version="1.1.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(defect_router)


@app.get("/")
async def root():
    return {
        "message": "Defect Sample Enhancement API",
        "version": "1.2.0",
        "docs": "/docs",
        "features": [
            "Redis connection pooling",
            "Task timeout auto-recovery",
            "Stuck task cleanup",
            "Memory management",
            "Concurrent task limit",
            "Batch processing (ZIP upload/download)",
            "Max 4 concurrent batch tasks"
        ]
    }


@app.get("/health")
async def health_check():
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
