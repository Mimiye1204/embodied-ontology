# 具身本体论引擎 · 应用镜像（Neo4j + TimescaleDB 生产存储）
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先装依赖（利用镜像层缓存，源码变更不重装）
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    -i https://mirrors.aliyun.com/pypi/simple/

# 源码（.dockerignore 已排除 .venv/.git/产物）
COPY . .

EXPOSE 8091

# Docker 默认走生产存储（neo4j + timescale）；本地可覆盖回 memory/sqlite
ENV EO_GRAPH_DRIVER=neo4j \
    EO_TS_DRIVER=timescale

CMD ["python", "-m", "uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8091"]
