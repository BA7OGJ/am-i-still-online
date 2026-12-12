# 15 — 部署方案

> **已落地的可执行版本见 [`deploy/README.md`](../deploy/README.md)**：
> 仓库根新增 `docker-compose.yml`、`backend/Dockerfile`、`backend/.dockerignore`、
> `deploy/openresty/presence.conf`、`deploy/openresty/presence-zones.conf`。
> 本文件仍是设计依据；两者冲突时以 `deploy/README.md`（更新、且与代码一致）为准。

## 1. 前提与约束

| 项 | 现状 |
|---|---|
| 宿主机 | Debian Linux 服务器 |
| 容器 | Docker / Docker Compose，已有其他服务在运行 |
| 反向代理 | OpenResty（已有，**只新增站点配置**，不修改全局配置） |
| 公网入口 | Cloudflare Tunnel（已有），**无公网 IPv4 依赖** |
| 域名 | 已有 HTTPS 域名（建议子域名：`status.<你的域名>`） |
| 存储 | 可选 Cloudflare R2（用于头像/备份） |

部署前**必须先检查现有环境**，不得覆盖已有容器、网络、配置文件。

## 2. 目录布局

```
/opt/presence/
├── docker-compose.yml        # 本项目编排文件
├── .env                      # 环境变量（不入库，权限 0600）
├── .env.example              # 模板（入库）
├── backend/                  # 服务端源码与 Dockerfile
├── frontend/                 # 前端源码
├── clients/
│   ├── windows/
│   └── linux/
├── config/
│   └── presence.yaml         # 批量配置（见 13）
├── data/                     # SQLite 数据文件（卷挂载，权限 0700）
│   └── presence.db
├── backups/                  # 本地备份
└── docs/                     # 本套文档副本
```

## 3. 容器设计

```yaml
# /opt/presence/docker-compose.yml（示意，详细版在仓库中）
services:
  api:
    build: ./backend
    restart: unless-stopped
    env_file: .env
    volumes:
      - ./data:/app/data
      - ./config:/app/config:ro
    networks: [presence_internal]
    expose: ["8000"]                 # 仅容器网络，不映射宿主机端口
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys;urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=3)"]
      interval: 30s
      timeout: 5s
      retries: 3
    read_only: true
    tmpfs: [/tmp]
    security_opt: ["no-new-privileges:true"]
    user: "10001:10001"

  web:
    build: ./frontend               # 多阶段：构建产物打入 nginx:alpine 或仅输出到 volume
    restart: unless-stopped
    volumes:
      - ./frontend/dist:/usr/share/nginx/html:ro
    networks: [presence_internal]
    expose: ["80"]

networks:
  presence_internal:
    driver: bridge
```

要点：

- **不映射任何端口到宿主机**。OpenResty 通过 Docker 网络或 `127.0.0.1` 的一个专用端口访问（见第 5 节）。
- 数据库 SQLite 文件在卷中，不对外暴露。
- 若未来启用 PostgreSQL，作为内部服务加入 `presence_internal`，同样不映射端口。
- 所有容器非 root、只读根文件系统、`no-new-privileges`。

## 4. 环境变量（`.env.example`）

```bash
# 基础
PRESENCE_ENV=production
PRESENCE_PUBLIC_URL=https://status.example.com
PRESENCE_CORS_ORIGINS=https://status.example.com

# 数据库
PRESENCE_DB_URL=sqlite:////app/data/presence.db
# 切换 PostgreSQL 时改为：postgresql+psycopg://presence:***@pg:5432/presence

# 管理员
PRESENCE_ADMIN_PASSWORD_HASH=$argon2id$v=19$...   # 使用 scripts/hash_password.py 生成
PRESENCE_SESSION_HOURS=12

# 安全
PRESENCE_TIME_SKEW_SECONDS=120
PRESENCE_LEGACY_SET_ENABLED=false
PRESENCE_LEGACY_TOKEN=                             # 仅在启用 legacy 时填写

# 日志
PRESENCE_LOG_LEVEL=info
PRESENCE_LOG_FORMAT=json
```

规则：

- `.env` **不入库**；`.env.example` 只含占位符。
- 管理员密码只存哈希，明文不出现在任何文件中。
- 启动时若缺少必需变量，服务直接退出（fail fast）。

## 5. OpenResty 站点配置（独立文件）

**只新增文件**，例如 `/etc/openresty/sites-available/presence.conf`（或你现有的 `conf.d/` 目录），**不修改** `nginx.conf` 与其他站点。

```nginx
# /etc/openresty/conf.d/presence.conf
server {
    listen 127.0.0.1:8080;                    # 仅本机，由 Cloudflare Tunnel 转入
    server_name status.example.com;

    # 安全响应头
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy strict-origin-when-cross-origin always;
    add_header Strict-Transport-Security "max-age=31536000" always;

    # 公开页静态资源：长缓存（带 hash 文件名）
    location /assets/ {
        proxy_pass http://presence-web:80;     # 或 127.0.0.1:<映射端口>
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    # 公开页 HTML：短缓存
    location = / {
        proxy_pass http://presence-web:80;
        add_header Cache-Control "no-cache";
    }

    # 公开 API：短 TTL + 限流
    location /api/v1/public/ {
        limit_req zone=presence_public burst=40 nodelay;
        proxy_pass http://presence-api:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $http_cf_connecting_ip;
        proxy_set_header X-Real-IP $http_cf_connecting_ip;
        proxy_buffering off;                  # SSE 必须关闭缓冲
        proxy_read_timeout 3600s;
        add_header Cache-Control "public, max-age=5";
    }

    # SSE 单独路径，关闭缓冲
    location = /api/v1/public/stream {
        proxy_pass http://presence-api:8000;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
        proxy_set_header X-Forwarded-For $http_cf_connecting_ip;
    }

    # 设备上报：严格限流，不缓存
    location /api/v1/devices/ {
        limit_req zone=presence_ingest burst=20 nodelay;
        proxy_pass http://presence-api:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $http_cf_connecting_ip;
        client_max_body_size 16k;
    }

    # 管理接口：可选 IP 白名单，并依赖 Cloudflare Access
    location /api/v1/admin/ {
        # allow 你的固定 IP; deny all;   # 可选
        proxy_pass http://presence-api:8000;
        proxy_set_header Host $host;
        client_max_body_size 1m;
    }

    # 管理后台前端
    location /admin/ {
        proxy_pass http://presence-web:80;
    }

    # 旧 legacy 端点：默认关闭，由后端开关决定
    location = /api/v1/set {
        limit_req zone=presence_ingest burst=10 nodelay;
        proxy_pass http://presence-api:8000;
    }

    # 健康检查：不对外暴露
    location ~ ^/(healthz|readyz)$ {
        deny all;
        return 404;
    }

    access_log /var/log/openresty/presence.access.log;
    error_log  /var/log/openresty/presence.error.log warn;
}
```

限流区需在 **http 块**中声明。由于不能修改全局配置，改为把限流区定义放在一个独立的 `conf.d/presence-zones.conf` 中（OpenResty 会自动 include `conf.d/*.conf` 到 http 块，需先确认你的主配置确实包含该目录）：

```nginx
# /etc/openresty/conf.d/presence-zones.conf
limit_req_zone $http_cf_connecting_ip zone=presence_public:10m rate=120r/m;
limit_req_zone $http_cf_connecting_ip zone=presence_ingest:10m rate=60r/m;
```

> **注意**：若你的 OpenResty 主配置不 include `conf.d/`，则需要把这两行放到已有的 http 段里，这属于修改全局配置，**必须先征得你同意**，或改用不依赖 `limit_req` 的方案（仅在应用层限流）。

### 5.1 为什么监听 127.0.0.1:8080

Cloudflare Tunnel 运行在本机，通过 `127.0.0.1` 转发流量，OpenResty 不需要暴露任何公网端口。这与"不依赖公网 IPv4"完全一致。

## 6. Cloudflare Tunnel 配置

在已有的 `cloudflared` 配置中**新增一条 ingress 规则**（不删除已有规则）：

```yaml
# ~/.cloudflared/config.yml（已有文件，仅追加）
ingress:
  # ...已有规则保持不变...
  - hostname: status.example.com
    service: http://127.0.0.1:8080
  # 兜底规则必须在最后
  - service: http_status:404
```

DNS：在 Cloudflare 控制台为 `status.example.com` 添加 CNAME 指向隧道（`cloudflared tunnel route dns <tunnel> status.example.com`）。

> 注意：若已有 `ingress` 规则中有通配符域名，需确认新规则顺序在通配符之前，否则不生效。

### 6.1 Cloudflare Access（推荐）

对 `status.example.com/admin*` 与 `status.example.com/api/v1/admin/*` 创建 Access 应用，仅允许你的邮箱。公开路径不加 Access。

## 7. HTTPS 与证书

- 公网 TLS 由 **Cloudflare 边缘**提供，源站通过 Tunnel 加密，无需在服务器上管理证书。
- 若需要源站 HTTPS（Full Strict），可用 Cloudflare Origin Certificate，放在 OpenResty 的独立站点配置中。
- 开启 Cloudflare 的 "Always Use HTTPS" 与 HSTS。

## 8. 健康检查

| 端点 | 用途 | 访问范围 |
|---|---|---|
| `/healthz` | 存活（不查库） | 容器内部；docker healthcheck |
| `/readyz` | 就绪（含 `SELECT 1`） | 容器内部；运维检查 |

运维检查命令：

```bash
docker compose ps
docker compose exec api python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/readyz').read())"
```

## 9. 部署步骤（概要）

1. **环境检查**（必做）
   ```bash
   docker ps --format 'table {{.Names}}\t{{.Ports}}'
   docker network ls
   ls /etc/openresty/conf.d/
   grep -R "include" /etc/openresty/nginx.conf
   sudo cloudflared tunnel list
   ```
   确认：端口未冲突、网络名未冲突、现有 include 结构。

2. 创建目录并放置代码：`/opt/presence/`。
3. 生成管理员密码哈希：`docker compose run --rm api python scripts/hash_password.py`。
4. 复制 `.env.example` 为 `.env` 并填写。
5. 构建并启动：`docker compose up -d --build`。
6. 检查健康：`docker compose ps` 显示 `healthy`。
7. 在 `presence.conf` 中添加站点配置，`openresty -t` 测试语法，**确认无误后** `systemctl reload openresty`。
8. 在 `cloudflared` 配置中追加 ingress，`systemctl restart cloudflared`。
9. 浏览器访问 `https://status.example.com`，验证公开页。
10. 运行 YAML 导入（见 13）初始化设备与字段。
11. 在 Windows/Linux 客户端中配置 Token 并启动，观察仪表盘。

每一步之前都应备份已有配置：

```bash
sudo cp -a /etc/openresty /root/backup-openresty-$(date +%F)
sudo cp -a ~/.cloudflared /root/backup-cloudflared-$(date +%F)
```

## 10. 资源估算

| 资源 | 估算 |
|---|---|
| API 容器 | 内存 ~120 MB，CPU 空闲接近 0 |
| Web 容器 | 内存 ~10 MB |
| SQLite 数据 | < 50 MB |
| 磁盘（含镜像） | ~400 MB |

## 11. 待确认决策

- D-1：子域名是否使用 `status.<你的域名>`？
- D-2：OpenResty 主配置是否 include `conf.d/*.conf`？（决定限流区放置位置，**需要你告诉我或让我检查**）
- D-3：是否启用 Cloudflare Access 保护管理后台？（建议：是）
- D-4：Cloudflare R2 用于什么？（头像与数据库备份，建议）
