# Defect Sample Enhancement API

基于 FastAPI 和 PyTorch 的工业制造瑕疵样本增强后端服务，使用 AdaIN (Arbitrary Style Transfer) 模型将瑕疵掩码的纹理风格迁移到良品图片上。

**v1.1.0 更新**: 新增高并发优化、Redis 连接池、任务超时自动回收、内存管理等功能。

## 项目结构

```
c8/
├── api/                    # API 层
│   ├── __init__.py
│   ├── routes.py          # 路由定义
│   └── schemas.py         # Pydantic 数据模型
├── models/                 # 模型层
│   ├── __init__.py
│   └── adain_model.py     # AdaIN PyTorch 模型
├── services/              # 服务层
│   ├── __init__.py
│   ├── file_service.py    # 文件处理服务
│   ├── task_service.py    # 任务管理服务 (增强版)
│   ├── redis_service.py   # Redis 连接池和任务清理服务
│   └── scheduler_service.py # 后台定时任务调度
├── tasks/                 # Celery 任务层
│   ├── __init__.py
│   ├── celery_app.py      # Celery 配置 (增强版)
│   └── defect_tasks.py    # 瑕疵生成任务
├── static/                # 静态文件
│   ├── uploads/           # 上传文件目录
│   └── results/           # 生成结果目录
├── config.py              # 配置文件 (增强版)
├── main.py                # FastAPI 入口
└── requirements.txt       # 依赖包
```

## 核心优化特性

### 1. Redis 连接池管理
- 单例模式连接池，避免高并发下连接泄漏
- 最大连接数限制：100
- Socket 超时设置：30秒
- 连接健康检查：每30秒

### 2. 任务超时自动回收
- **Pending 超时**: 5分钟 - 任务在队列中等待过久自动标记失败
- **Processing 超时**: 10分钟 - 任务处理时间过长自动标记失败
- 查询接口自动检测超时并更新状态

### 3. 并发任务限制
- 最大并发任务数：50
- 超过限制时返回 503 状态码，提示稍后重试
- 防止系统过载

### 4. 定时任务清理
- 每 60 秒自动清理卡住的任务
- 每 60 秒自动清理过期的任务结果（TTL: 1小时）
- 后台异步执行，不影响主服务

### 5. Celery 配置优化
- 任务结果过期时间：1小时
- 结果缓存上限：1000
- Worker 最大内存限制：500MB
- Broker 心跳检测：10秒
- 任务延迟确认，Worker 丢失时重试

## 环境要求

- Python 3.9+
- Redis Server (用于 Celery 任务队列)

## 安装依赖

```bash
pip install -r requirements.txt
```

## 启动服务

### 1. 启动 Redis

确保 Redis 服务在 localhost:6379 运行。

### 2. 启动 Celery Worker

```bash
celery -A tasks.celery_app worker --loglevel=info --pool=solo
```

### 3. 启动 FastAPI 服务

```bash
python main.py
```

或使用 uvicorn:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

## API 接口

访问 `http://localhost:8000/docs` 查看完整的 Swagger 文档。

### 核心业务接口

#### 单张图片处理
1. **上传图片** `POST /api/v1/upload`
2. **提交生成任务** `POST /api/v1/generate`
3. **查询任务状态** `GET /api/v1/task/{task_id}`
4. **获取结果图片** `GET /api/v1/results/{filename}`
5. **取消任务** `DELETE /api/v1/task/{task_id}`

#### 批量图片处理
1. **批量上传** `POST /api/v1/batch/upload`
   - 上传包含多张良品图片的 ZIP 压缩包 + 瑕疵掩码图片
   - 返回 batch_id 和 mask_path

2. **批量生成** `POST /api/v1/batch/generate`
   - 提交批量生成任务，最大并发 4 个任务
   - 请求体: `{ "batch_id": "...", "style_mask_path": "...", "alpha": 1.0 }`

3. **查询批量状态** `GET /api/v1/batch/{batch_id}`
   - 查看所有子任务的进度和状态
   - 统计完成、失败数量

4. **下载批量结果** `GET /api/v1/batch/{batch_id}/download`
   - 将所有生成的瑕疵样本打包成 ZIP 下载

5. **列出所有批量任务** `GET /api/v1/batches`
6. **清理批量任务** `DELETE /api/v1/batch/{batch_id}`

### 管理接口

1. **清理卡住任务** `POST /api/v1/admin/cleanup-stuck`
   - 手动触发卡住任务清理
   - 返回清理的任务数量

2. **清理过期结果** `POST /api/v1/admin/cleanup-expired`
   - 手动清理过期的任务结果
   - 释放 Redis 内存

3. **系统状态查询** `GET /api/v1/admin/system-status`
   - 当前活跃任务数
   - 最大并发任务限制
   - Redis 内存使用情况
   - 连接客户端数
   - 超时配置信息

## 使用流程

### 单张图片处理

1. 调用 `/api/v1/upload` 上传两张图片，获取文件路径
2. 调用 `/api/v1/generate` 提交生成任务，获取 `task_id`
3. 轮询 `/api/v1/task/{task_id}` 查询任务状态
   - 如果任务超时，会自动返回 FAILURE 状态并说明超时原因
   - 无需担心任务永久 PENDING
4. 任务完成后，通过 `/api/v1/results/{filename}` 获取结果图片

### 批量图片处理

1. **上传批量文件**
   - 调用 `/api/v1/batch/upload` 上传：
     - `content_zip`: 包含多张良品图片的 ZIP 压缩包
     - `defect_mask`: 瑕疵掩码图片
   - 返回: `batch_id`（ZIP解压后的批次ID）和 `style_mask_path`（掩码路径）

2. **提交批量生成**
   - 调用 `/api/v1/batch/generate`
   - 请求体:
     ```json
     {
       "batch_id": "从上传返回的batch_id",
       "style_mask_path": "从上传返回的mask_path",
       "alpha": 1.0
     }
     ```
   - 系统自动以 **最大4并发** 提交所有子任务

3. **查询批量进度**
   - 轮询 `/api/v1/batch/{batch_id}`
   - 返回所有子任务的详细状态（PENDING/PROCESSING/SUCCESS/FAILURE）
   - 统计完成数、失败数、总体进度

4. **下载批量结果**
   - 所有任务完成后，调用 `/api/v1/batch/{batch_id}/download`
   - 系统自动将所有生成的瑕疵样本打包成 ZIP 下载
   - 文件名格式: `{原文件名}_defect{扩展名}`

5. **管理批量任务**
   - 查看所有批次: `/api/v1/batches`
   - 清理批次资源: `/api/v1/batch/{batch_id}` (DELETE)

## 配置说明 (config.py)

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `REDIS_MAX_CONNECTIONS` | 100 | Redis 最大连接数 |
| `REDIS_SOCKET_TIMEOUT` | 30 | Socket 超时（秒） |
| `CELERY_RESULT_EXPIRES` | 3600 | 任务结果过期时间（秒） |
| `TASK_PENDING_TIMEOUT` | 300 | Pending 状态超时（秒） |
| `TASK_PROCESSING_TIMEOUT` | 600 | Processing 状态超时（秒） |
| `MAX_CONCURRENT_TASKS` | 50 | 最大并发任务数 |

## 技术栈

- **后端框架**: FastAPI
- **AI 框架**: PyTorch, torchvision
- **任务队列**: Celery + Redis
- **连接池**: redis-py ConnectionPool
- **图像处理**: Pillow, NumPy
