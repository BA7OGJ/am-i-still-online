# 16 — 运维手册

## 1. 安装

前提：已完成 `15-deployment.md` 第 9 节的环境检查与备份。

```bash
cd /opt/presence
cp .env.example .env && chmod 600 .env
# 编辑 .env，填写域名与管理员密码哈希
docker compose up -d --build
docker compose ps
docker compose logs -f api --tail=100
```

安装后验证：

- [ ] `docker compose ps` 中 api/web 为 `healthy`
- [ ] `https://status.<域名>/` 显示公开页
- [ ] `https://status.<域名>/api/v1/public/presence` 返回 JSON 且不含 Private 字段
- [ ] 无 Token 调用 `POST /api/v1/devices/{id}/fields` 返回 401
- [ ] 数据库端口未在宿主机监听：`ss -lntp | grep -E '8000|5432'` 应无结果

## 2. 客户端安装

### 2.1 Windows

```powershell
# 以普通用户运行，无需管理员
cd clients\windows\installer
.\install.ps1 -ServerUrl "https://status.example.com/api/v1" -DeviceId "dev_win01"
# 按提示输入设备 Token（写入 Credential Manager，不落盘）
```

卸载：

```powershell
.\uninstall.ps1         # 删除自启项、程序文件，保留配置（加 -Purge 则连配置与凭据一起删除）
```

### 2.2 Linux

```bash
cd clients/linux
./install.sh --server https://status.example.com/api/v1 --device-id dev_linux01
systemctl --user enable --now presence-client
systemctl --user status presence-client
```

卸载：

```bash
./uninstall.sh                # 保留配置
./uninstall.sh --purge        # 删除配置与 Token 文件
```

## 3. 升级

### 3.1 服务端

```bash
cd /opt/presence
# 1. 备份数据库（见第 5 节）
./scripts/backup.sh

# 2. 拉取新代码
git pull   # 或替换 backend/ frontend/ 目录

# 3. 重建并滚动重启
docker compose build
docker compose up -d

# 4. 数据库迁移（Alembic，若启动时未自动执行）
docker compose exec api alembic upgrade head

# 5. 验证
docker compose ps
curl -fsS https://status.<域名>/api/v1/public/presence >/dev/null && echo OK
```

回滚：

```bash
docker compose down
git checkout <上一个稳定版本>
docker compose up -d --build
# 若迁移不可逆，从备份恢复数据库（见第 5 节）
```

> 迁移约定：**只增不改**。破坏性变更分两个版本完成（先加新列、再迁移数据、最后删旧列）。

### 3.2 客户端

- Windows：下载新版本安装包，运行 `install.ps1 -Upgrade`，保留配置与凭据。
- Linux：`./install.sh --upgrade`，然后 `systemctl --user restart presence-client`。

客户端在协议不兼容时会在日志中输出明确错误，并以 `426` 提示升级。

## 4. 卸载

### 4.1 卸载服务端（保留数据）

```bash
cd /opt/presence
docker compose down          # 停止容器，数据卷保留
```

### 4.2 彻底卸载服务端（删除数据，不可逆）

```bash
cd /opt/presence
./scripts/backup.sh         # 先备份！
docker compose down -v      # 删除容器与卷
sudo rm -rf /opt/presence/data
```

同时移除：

- OpenResty：`rm /etc/openresty/conf.d/presence.conf` 与 `presence-zones.conf`，然后 `openresty -t && systemctl reload openresty`
- Cloudflare Tunnel：从 `config.yml` 中删除 `status.<域名>` 的 ingress 规则，`systemctl restart cloudflared`
- DNS：在 Cloudflare 控制台删除对应 CNAME

> 卸载前必须确认：已有其他服务的 ingress 与站点配置**未被误删**。使用 `grep -n presence` 逐项核对。

### 4.3 卸载客户端

见第 2 节。

## 5. 备份与恢复

### 5.1 备份策略

| 对象 | 频率 | 保留 | 位置 |
|---|---|---|---|
| SQLite 数据库 | 每日 03:00 | 14 份 | 本地 `/opt/presence/backups/` + R2 |
| `.env` | 变更时 | 最近 3 份 | 离线保存（密码管理器），**不上传 R2** |
| `config/presence.yaml` | 变更时 | 全部（Git） | 私有 Git 仓库 |
| OpenResty / cloudflared 配置 | 变更时 | 最近 3 份 | 本地 |

### 5.2 备份脚本（概要）

```bash
#!/usr/bin/env bash
# scripts/backup.sh
set -euo pipefail
TS=$(date +%Y%m%d-%H%M%S)
DEST=/opt/presence/backups
mkdir -p "$DEST"
# 使用 SQLite 在线备份，不直接复制 WAL 文件
docker compose exec -T api sqlite3 /app/data/presence.db ".backup /app/data/backup-$TS.db"
mv /opt/presence/data/backup-$TS.db "$DEST/"
gzip "$DEST/backup-$TS.db"
# 可选：上传 R2（需 rclone 已配置）
# rclone copy "$DEST/backup-$TS.db.gz" r2:presence-backups/
# 清理 14 天前的备份
find "$DEST" -name 'backup-*.db.gz' -mtime +14 -delete
```

> 若容器内没有 `sqlite3`，在 Dockerfile 中安装 `sqlite3` 包，或在宿主机使用 `sqlite3` 操作挂载文件（**不要直接复制正在写入的 .db 文件**，会丢失 WAL 内容）。

### 5.3 恢复

```bash
cd /opt/presence
docker compose stop api
gunzip -c backups/backup-XXXX.db.gz > data/presence.db
docker compose start api
curl -fsS http://127.0.0.1:8000/readyz   # 需进入容器执行
```

### 5.4 恢复演练

建议每季度执行一次恢复演练：在另一台机器或临时目录中恢复备份，确认 `readyz` 正常，且 `devices` 表行数与生产一致。

## 6. 日志

### 6.1 位置

| 日志 | 位置 | 保留 |
|---|---|---|
| 服务端应用日志 | `docker compose logs api` | Docker 驱动轮转（max-size 10m × 5） |
| 访问日志 | OpenResty `/var/log/openresty/presence.access.log` | 14 天（logrotate） |
| 错误日志 | OpenResty `/var/log/openresty/presence.error.log` | 14 天 |
| 审计日志 | 数据库 `admin_audit` 表 | 180 天 |
| Windows 客户端 | `%LOCALAPPDATA%\presence\logs\` | 7 天 |
| Linux 客户端 | `journalctl --user -u presence-client` | 由 journald 管理 |

### 6.2 Docker 日志轮转（在 `docker-compose.yml` 中配置）

```yaml
x-logging: &default-logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "5"

services:
  api:
    logging: *default-logging
  web:
    logging: *default-logging
```

### 6.3 日志检索示例

```bash
# 查看最近的上报错误
docker compose logs api --since 1h | grep '"level":"error"'

# 按设备查看
docker compose logs api | grep '"device_id":"dev_win01"'

# 确认无 Token 泄露（应无输出）
docker compose logs api | grep -E 'pst_|Bearer ' || echo "clean"

# 访问日志中的 5xx
awk '$9 ~ /^5/' /var/log/openresty/presence.access.log | tail
```

## 7. 故障排查

### 7.1 排查总流程

```
问题出现
  ├─ 公开页打不开？ → 7.2
  ├─ 页面显示旧数据 / Stale？ → 7.3
  ├─ 设备上报失败？ → 7.4
  ├─ 客户端无法启动？ → 7.5
  ├─ 键盘数据不更新？ → 7.6
  └─ 隐私问题（数据不该出现）？ → 7.7（优先处理）
```

### 7.2 公开页打不开

| 检查 | 命令 | 常见原因 |
|---|---|---|
| Tunnel 是否在线 | `sudo systemctl status cloudflared` | Tunnel 掉线 |
| 本机 OpenResty 能否访问 | `curl -I http://127.0.0.1:8080/` | 站点配置错误 |
| OpenResty 语法 | `sudo openresty -t` | 语法错误 |
| 容器健康 | `docker compose ps` | web/api 不健康 |
| DNS | `dig status.<域名>` | CNAME 未指向隧道 |
| Access 误拦截 | Cloudflare 控制台 Access 日志 | 公开路径误加了 Access |

### 7.3 页面显示旧数据

| 可能原因 | 判断 | 处理 |
|---|---|---|
| 客户端未运行 | `systemctl --user status presence-client` / 任务管理器 | 启动客户端 |
| 客户端队列积压 | 客户端本地状态页查看队列长度 | 等待补传或检查网络 |
| SSE 断开 | 浏览器 DevTools → Network 中 stream 是否断开 | 检查 `proxy_read_timeout` 与 `proxy_buffering off` |
| 缓存 | 检查 `Cache-Control` 响应头 | 确认 `/api/v1/public/` 的 max-age 不超过 5 秒 |
| 时钟偏差 | 对比服务器与客户端时间 | 同步 NTP |

### 7.4 设备上报失败

```bash
# 服务端：查看该设备最近的拒绝记录
docker compose logs api --since 30m | grep 'dev_win01'
```

| 错误码 | 含义 | 处理 |
|---|---|---|
| 401 `token_invalid` | Token 错误或已撤销 | 重新生成并更新客户端凭据 |
| 401 `timestamp_skew` | 客户端时间偏差超过 120 秒 | 同步系统时间（Windows：`w32tm /resync`；Linux：`timedatectl`） |
| 403 `device_disabled` | 设备被停用或全局暂停 | 在后台启用 |
| 409 | 序号重复 | 正常（幂等），无需处理 |
| 413 | 请求体过大 | 检查客户端是否发送了异常大的 payload |
| 422 `invalid_field` | 字段类型/范围错误 | 客户端版本过旧或 bug，查看响应中的字段名 |
| 429 | 限流 | 降低上报频率，检查是否有重复进程 |
| 503 | 数据库不可用 | `docker compose logs api`，检查磁盘与 SQLite 锁 |

### 7.5 客户端无法启动

**Windows**：

- 查看日志：`%LOCALAPPDATA%\presence\logs\`。
- 常见：Credential Manager 中无凭据 → 运行 `presence-client init`。
- 托盘不显示：检查是否被 Windows 隐藏图标（设置 → 任务栏 → 其他系统托盘图标）。

**Linux**：

```bash
journalctl --user -u presence-client -n 100 --no-pager
```

- `Cannot connect to display`：前台/锁屏类字段会 unavailable，但服务应继续运行；若服务直接退出，检查 `After=graphical-session.target`。
- `Secret Service unavailable`：回退到 0600 文件方式，属于正常降级。

### 7.6 键盘数据不更新

| 检查 | 方法 |
|---|---|
| 键盘模块是否开启 | 客户端配置 `modules.keyboard` |
| 外部统计软件是否运行 | 确认其进程存在 |
| 本地接收端口 | `curl -X POST http://127.0.0.1:17891/counts -d '{}'`（应返回 422，说明端口在听） |
| 输出格式 | 对照 `11-keyboard-stats.md` 第 3 节，检查是否含字符串字段 |
| 服务端拒绝 | 日志中搜索 `keyboard` 与 `422` |

### 7.7 隐私问题（最高优先级）

若发现不该公开的数据出现在公开页：

1. **立即**在后台开启"隐私模式"或"隐藏所有设备"。
2. 查看对应字段的 `privacy` 设置，确认是否误设为 `public`。
3. 检查公开序列化器是否被改动（对比 Git 历史）。
4. 运行公开过滤契约测试：`pytest tests/privacy -q`。
5. 确认数据库中是否已存入敏感数据：使用审计脚本 `scripts/audit_sensitive.py` 扫描。
6. 如已存入，执行清空（`PURGE`）并记录事故，修复后再恢复。
7. 如涉及 Token 泄露，立即撤销 Token 并轮换。

### 7.8 数据库问题

| 症状 | 原因 | 处理 |
|---|---|---|
| `database is locked` | 并发写 + 忙等超时 | 确认 WAL 已开启；检查是否有外部工具占用 db 文件 |
| 磁盘增长异常 | 历史未清理 | 检查 `retention.activity_hours`；执行 `VACUUM` |
| 启动报迁移错误 | Alembic 版本不一致 | `docker compose exec api alembic current` 对比 |

## 8. 常规维护清单

| 频率 | 任务 |
|---|---|
| 每日（自动） | 数据库备份、过期数据清理 |
| 每周 | 查看访问与错误日志；检查 `readyz` |
| 每月 | `docker image prune`（清理旧镜像，**注意不要误删其他服务的镜像**）；检查依赖安全公告 |
| 每季度 | 恢复演练；轮换管理员密码与 legacy Token |
| 事件后 | 填写简短复盘（见第 9 节） |

## 9. 事故复盘模板

```markdown
## 事件：<简述>
- 时间：
- 影响范围：
- 发现方式：
- 根因：
- 处理过程：
- 修复与预防：
- 是否涉及隐私数据暴露：是 / 否
```

## 10. 注意事项

- 清理 Docker 时**只针对本项目**：`docker compose down` 与按项目名过滤，不要使用 `docker system prune -a`，以免误删已有服务。
- 修改 OpenResty 与 cloudflared 前必须备份，且每次修改都要语法检查后再 reload。
- 不要把 `.env`、数据库文件、备份文件提交到 Git。

## 11. 待确认决策

- O-1：备份是否上传 R2？（建议：是，启用加密后再上传）
- O-2：日志保留 14 天是否合适？
- O-3：是否需要告警（如设备长时间离线、备份失败发送通知）？可选 Telegram/邮件，待你决定。
