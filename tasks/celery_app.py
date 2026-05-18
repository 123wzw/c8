from celery import Celery
from config import (
    CELERY_BROKER_URL,
    CELERY_RESULT_BACKEND,
    REDIS_MAX_CONNECTIONS,
    REDIS_SOCKET_TIMEOUT,
    REDIS_SOCKET_CONNECT_TIMEOUT,
    REDIS_RETRY_ON_TIMEOUT,
    REDIS_HEALTH_CHECK_INTERVAL,
    CELERY_RESULT_EXPIRES,
    CELERY_TASK_RESULT_EXPIRES,
    CELERY_MAX_CACHED_RESULTS,
    TASK_PENDING_TIMEOUT,
    TASK_PROCESSING_TIMEOUT,
    MAX_CONCURRENT_TASKS
)

celery = Celery(
    "defect_enhancement",
    broker=CELERY_BROKER_URL,
    backend=CELERY_RESULT_BACKEND
)

celery.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=30 * 60,
    task_soft_time_limit=25 * 60,
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=1000,
    worker_send_task_events=True,
    worker_disable_rate_limits=False,
    worker_pool_restarts=True,
    broker_transport_options={
        "max_connections": REDIS_MAX_CONNECTIONS,
        "socket_timeout": REDIS_SOCKET_TIMEOUT,
        "socket_connect_timeout": REDIS_SOCKET_CONNECT_TIMEOUT,
        "retry_on_timeout": REDIS_RETRY_ON_TIMEOUT,
        "health_check_interval": REDIS_HEALTH_CHECK_INTERVAL,
        "socket_keepalive": True,
    },
    redis_backend_transport_options={
        "max_connections": REDIS_MAX_CONNECTIONS,
        "socket_timeout": REDIS_SOCKET_TIMEOUT,
        "socket_connect_timeout": REDIS_SOCKET_CONNECT_TIMEOUT,
        "retry_on_timeout": REDIS_RETRY_ON_TIMEOUT,
        "health_check_interval": REDIS_HEALTH_CHECK_INTERVAL,
    },
    result_backend_transport_options={
        "max_connections": REDIS_MAX_CONNECTIONS,
        "socket_timeout": REDIS_SOCKET_TIMEOUT,
        "socket_connect_timeout": REDIS_SOCKET_CONNECT_TIMEOUT,
        "retry_on_timeout": REDIS_RETRY_ON_TIMEOUT,
    },
    result_expires=CELERY_RESULT_EXPIRES,
    task_result_expires=CELERY_TASK_RESULT_EXPIRES,
    result_cache_max=CELERY_MAX_CACHED_RESULTS,
    result_persistent=False,
    result_extended=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_max_memory_per_child=500000,
    worker_cancel_long_running_tasks_on_connection_loss=True,
    broker_pool_limit=10,
    broker_connection_max_retries=10,
    broker_connection_timeout=4,
    broker_heartbeat=10,
    event_queue_ttl=300,
    event_queue_expires=60,
    worker_enable_remote_control=True,
)

import tasks.defect_tasks
