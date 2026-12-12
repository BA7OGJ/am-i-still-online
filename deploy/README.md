# 部署环境契约（阶段 5）

> 给「准备在服务器上开容器」的所有者。看完这一份就知道要准备什么、每个值填什么、
> 以及哪些事**不要**做（`agent.md` §9 的硬约束）。
> 本目录只包含**新增文件**，不改动服务器上任何已有配置。

## 0. 一句话

**一个容器、一个回环端口、一个数据目录、一份 `.env`、一个 OpenResty 站点文件。**

```
Cloudflare Tunnel ──▶ 127.0.0.1:8080（OpenResty 站点：静态页 + /api 反代）
                                   └─▶ 127.0.0.1:18080（容器 presence-api:8000）
                                                    └─▶ /app/data/presence.db（宿主 ./data）
```

## 1. 宿主机要求

| 项 | 要求 | 说明 |
|---|---|---|
| Docker | ≥ 24，Compose v2（`docker compose` 插件） | 本项目只用官方 `python:3.12-slim` 基础镜像 |
| 宿主机 Python / Node | **不需要** | 后端构建与前端构建都可以在容器里做 |
| 端口 | `127.0.0.1:18080`（可改） | **只绑回环**；公网走既有 Tunnel |
| 站点端口 | `127.0.0.1:8080`（OpenResty） | 与 Tunnel 的 ingress 对齐 |
| 数据目录 | `/opt/presence/data`，权限 `0700`，属主 `10001:10001` | SQLite 主库 + WAL |
| 磁盘 | ≥ 1 GB 可用 | 元数据 + 24h 事件，实测远小于此 |
| 内存 / CPU | 256 MB / 0.5 核 | 单进程 uvicorn + SQLite，无 Redis/队列 |
| 时区 | 建议容器 `TZ=Asia/Shanghai` | 数据库内全是 Unix 秒，展示时区在前端 |

## 2. 服务器上的目录布局

```text
/opt/presence/                  # 本项目根（其余服务不受影响）
├── docker-compose.yml          # 本项目编排（固定 name: presence）
├── .env                        # 0600，唯一存放密钥的文件（不入库）
├── backend/                    # 仓库里的 backend/（含 Dockerfile、migrations/、alembic.ini）
├── deploy/                     # 本目录（OpenResty 站点文件等）
├── data/                       # 0700，uid 10001，SQLite 在这里
└── frontend-dist/              # 可选：前端产物临时存放，装到 /srv/presence/dist

/srv/presence/dist/             # OpenResty 直接托管的前端产物（index.html + assets/）
```

## 3. 环境变量契约（只有这些会生效）

| 变量 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `PRESENCE_ADMIN_TOKEN` | **是** | 空 = 关闭管理接口 | 高熵随机串：`openssl rand -base64 48`。只进 `.env`（0600），**不进仓库、不进镜像** |
| `PRESENCE_DATA_DIR` | 否 | `/app/data` | compose 里已固定覆盖为容器内路径 |
| `PRESENCE_DB_URL` | 否 | `sqlite+pysqlite:////app/data/presence.db` | 想换 PostgreSQL 才需要改（默认不引入） |
| `PRESENCE_AUTO_MIGRATE` | 否 | `true` | 启动时 `alembic upgrade head` + 幂等 seed |
| `PRESENCE_CORS_ORIGINS` | 否 | 空 | 同域部署（前端与 `/api` 同一域名）**留空即可** |
| `PRESENCE_MAX_BODY_BYTES` | 否 | `16384` | 与站点 `client_max_body_size` 保持一致 |
| `PRESENCE_CLOCK_SKEW_SECONDS` | 否 | `120` | 上报防重放的时间容忍 |
| `PRESENCE_NONCE_TTL_SECONDS` | 否 | `60` | `X-Nonce` 去重窗口 |
| `PRESENCE_INGEST_RATE_TIMES` / `_SECONDS` | 否 | `60` / `60` | 上报限流（按设备） |
| `PRESENCE_PUBLIC_RATE_TIMES` / `_SECONDS` | 否 | `120` / `60` | 公开接口限流（按访客 IP） |
| `PRESENCE_LOG_LEVEL` | 否 | `info` | 生产建议 `warning` |
| `PRESENCE_API_PORT` | 否 | `18080` | compose 用：宿主机回环端口，站点 `proxy_pass` 必须一致 |

`.env.example` 里其余带 `[阶段4/5 规划]` 标记的键**当前无效**，填了也不会生效。

## 4. 端口 / 网络 / 卷契约

- **不映射任何端口到 `0.0.0.0`**：`8000` 只在容器内 `expose`；宿主机只有 `127.0.0.1:18080`。
- 数据库无端口（SQLite 文件），不引入 PostgreSQL 容器。
- 唯一持久卷：`./data → /app/data`；其余全部在只读根文件系统里，`/tmp` 用 tmpfs。
- 容器非 root（uid 10001）、`no-new-privileges`、`cap_drop: ALL`。
- Compose 项目名固定 `presence`，网络名 `presence_default`，**不会**与已有服务重名。

## 5. 反代与公网入口

- OpenResty：只**新增** `deploy/openresty/presence.conf`（站点文件），
  先 `openresty -t` 通过再 `openresty -s reload`；**不改** `nginx.conf` 与其它站点。
- 反代层限流是可选项：`presence-zones.conf` 必须落在被 include 的目录（通常是 `conf.d/`）。
  若你的主配置没有 include 该目录，**不要**为它去改全局配置——应用层已经有限流。
- Cloudflare Tunnel：ingress 指向 `http://127.0.0.1:8080`；公网 TLS 由 Cloudflare 提供，
  宿主机不需要证书，也不需要公网 IPv4。
- 管理台（`/admin.html` 与 `/api/v1/admin/*`）必须额外加网络级保护
  （IP 白名单 / Cloudflare Access / Basic Auth 任选其一），站内已给出示例位置。

## 6. 部署前预检（请在服务器上执行，把结果发我）

```bash
docker version --format '{{.Server.Version}}'
docker compose version
docker ps --format 'table {{.Names}}\t{{.Ports}}\t{{.Status}}'   # 已有容器
sudo ss -ltnp | grep -E ':(8000|8080|18080)\b'                   # 端口占用（应为空）
docker network ls                                                # 有无 presence_default 重名
grep -n "include" /etc/openresty/nginx.conf 2>/dev/null || grep -rn "include" /usr/local/openresty/nginx/conf/nginx.conf
ls /etc/openresty/conf.d/ 2>/dev/null                            # 站点目录结构
sudo cloudflared tunnel list                                     # 现有隧道
df -h /opt && free -m
```

期望：`8000/8080/18080` 都空闲；`presence_default` 不存在；能看到 `conf.d` 的 include。

## 7. 上线步骤

> **服务器访问 GitHub / Docker Hub / PyPI 不顺畅时**（国内常见）：
> 不必在服务器上 `git clone`。在开发机执行 `python scripts/make_deploy_bundle.py`（或手工打包）
> 生成 `presence-deploy-<commit>.tar.gz`（含源码、Dockerfile、站点配置、**已构建好的前端 dist**），
> `scp` 到服务器解包即可；服务器只需要能拉到一个 Python 基础镜像。
> 基础镜像与 PyPI 都慢时，在 `.env` 里换源，不用改 Dockerfile：
>
> ```ini
> PYTHON_IMAGE=registry.cn-hangzhou.aliyuncs.com/library/python:3.12-slim
> PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
> ```

```bash
# 1) 代码（仓库里已有 compose 与 Dockerfile）
sudo mkdir -p /opt/presence && cd /opt/presence
git clone <你的仓库地址> .        # 或 rsync 整个仓库目录

# 2) 前端产物（二选一）
#    a. 本地 Windows：cd frontend && npm ci && npm run build，再把 dist/ 传上去
#    b. 服务器上用容器构建（不需要宿主 Node）：
docker run --rm -v /opt/presence/frontend:/app -w /app node:22-alpine \
  sh -c "npm ci && npm run build"
sudo mkdir -p /srv/presence && sudo cp -r frontend/dist /srv/presence/

# 3) 密钥与数据目录
cp .env.example .env && chmod 600 .env
openssl rand -base64 48        # 输出就是 PRESENCE_ADMIN_TOKEN，手工填进 .env
mkdir -p data && chown -R 10001:10001 data && chmod 700 data
cat BUILD_INFO >> .env         # 版本回报：把打包时的 commit / 时间写进镜像（离线包才有）

# 4) 起容器
docker compose build
docker compose up -d
docker compose ps                 # 等 STATUS 变成 healthy
curl -fsS http://127.0.0.1:18080/healthz
curl -fsS http://127.0.0.1:18080/readyz
curl -fsS http://127.0.0.1:18080/api/v1/public/version   # 确认部署的是哪个提交

# 5) 站点
sudo cp deploy/openresty/presence.conf /etc/openresty/conf.d/presence.conf
#（可选）sudo cp deploy/openresty/presence-zones.conf /etc/openresty/conf.d/
sudo openresty -t && sudo openresty -s reload

# 6) 隧道（若域名还没路由）
sudo cloudflared tunnel route dns <隧道名> status.example.com
```

## 8. 验收清单

| 检查 | 期望 |
|---|---|
| `curl -i http://127.0.0.1:8080/` | 200，返回 `index.html` |
| `curl -i http://127.0.0.1:8080/api/v1/public/presence` | 200，含 `devices` / `presence` |
| `curl -i http://127.0.0.1:8080/api/v1/admin/session` | 401（无 Token），**不是** 500 |
| `https://status.example.com/` | 200，页面样式正常（`/assets/*.js` 为 `text/javascript`） |
| 抓包/日志 | 上报 payload 只有数字、时间戳与两个键盘结论 |
| `docker compose exec api python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/readyz').status)"` | 200 |
| `docker compose logs api` | 无 Token、无字段原值 |

## 9. 备份 / 升级 / 回滚

```bash
# 备份（SQLite 一致性：先停再打包）
docker compose stop api
tar czf /opt/presence/backups/presence-$(date +%F-%H%M).tgz -C /opt/presence data
docker compose start api

# 升级（迁移只增不改）
git pull && docker compose build && docker compose up -d
docker compose ps && docker compose logs --tail=50 api

# 回滚
docker compose down
tar xzf /opt/presence/backups/presence-<时间>.tgz -C /opt/presence   # 恢复 data/
docker compose up -d
```

## 10. 明确不做（避免动到已有服务）

- 不修改、不删除服务器上任何已有容器 / 卷 / 网络 / `nginx.conf` / 其它站点文件；
- 不执行 `docker system prune -a` 之类的全局清理；本项目只 `docker compose down`；
- 不把 `8000`（API）或任何数据库端口映射到 `0.0.0.0`；
- 不在镜像、compose 或仓库里出现任何真实 Token / 密码；
- 不为了限流去改 OpenResty 全局 `http` 块——除非你明确同意（见第 5 节）。

## 11. 需要你确认的三件事

1. **OpenResty 是宿主机进程还是容器？**
   - 宿主机：用本目录的配置（`proxy_pass 127.0.0.1:18080`），开箱可用；
   - 容器：把两个容器接到同一自定义网络，`proxy_pass http://presence-api:8000`，
     并去掉 compose 里的 `ports`（连回环也不用了）。告诉我，我改一版。
2. **主配置是否 include `conf.d/*.conf`？** 决定反代层限流能不能用（不能用就走应用层，已足够）。
3. **域名与隧道名**，以及管理台是否要独立子域 / Cloudflare Access 保护。
