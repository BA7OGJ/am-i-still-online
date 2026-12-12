# presence 服务端镜像（FastAPI + SQLite + Alembic），非 root、只读根文件系统友好。
#
# 构建：docker compose build api
# 说明：
# - 源码树复制到 /app（不是只装进 site-packages）：启动时要按 app/db/migrate.py 的
#   `parents[2]` 找到 /app/alembic.ini 与 /app/migrations，否则自动迁移会失败。
# - 依赖版本全部由 backend/pyproject.toml 锁定，不在此处重复写版本号。
# 基础镜像可替换：服务器直连 Docker Hub 慢时，用 --build-arg 指向你自己的镜像源。
ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}

# 依赖源可替换：默认 PyPI；国内可用清华 / 阿里云镜像。
ARG PIP_INDEX_URL=https://pypi.org/simple

# 构建信息：部署后由 /api/v1/public/version 与 /healthz 回报，便于确认线上版本。
# 不传则接口里 commit/built_at 为 null（源码直跑时同理），不会编造。
ARG BUILD_COMMIT=
ARG BUILD_TIME=

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PRESENCE_BUILD_COMMIT=${BUILD_COMMIT} \
    PRESENCE_BUILD_TIME=${BUILD_TIME}

WORKDIR /app

COPY pyproject.toml /app/pyproject.toml
COPY app /app/app
COPY migrations /app/migrations
COPY alembic.ini /app/alembic.ini
RUN pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" .

# 非 root：uid 固定，宿主机 data/ 需要 chown 10001:10001。
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin presence \
    && mkdir -p /app/data \
    && chown -R 10001:10001 /app/data

USER 10001:10001

EXPOSE 8000

# 只信任反代传来的 X-Forwarded-For，这样公开接口「按 IP 限流」拿到的才是访客真实 IP。
# 用 "*" 而不是 "127.0.0.1"：端口发布到宿主机后，容器看到的来源是 docker 网关地址
# （随 Docker/iptables 实现而变）。该端口只发布在宿主机回环上，容器不直接对外，
# 能连到它的只有宿主机上的反代或本机进程。
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/readyz', timeout=3).read()"]

CMD ["uvicorn", "app.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--proxy-headers", \
     "--forwarded-allow-ips", "*", \
     "--log-level", "warning"]
