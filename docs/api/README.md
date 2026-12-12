# API 文档入口

> 本文件是 API 文档的**导航与实现状态总览**。
> 完整规格（每个端点的请求/响应/错误码/示例）以
> [05-api-spec.md](../05-api-spec.md) 为准；本文件不复制规格，只回答三个问题：
> **有哪些接口、哪些真的能用、该按什么顺序读。**

## 1. 为什么保留 `docs/05-api-spec.md`，而不是把规格迁进 `docs/api/`

- `docs/00-README.md` 的 00–20 编号索引是仓库既有约定，`05` 已被
  `docs/00`、`docs/08`、根 `README.md` 等多处引用；迁移会制造一批死链。
- `docs/05` 已与实现对齐（2026-12-12 复核），继续作为**唯一规格**维护；
  本文件是它的入口页。新建 `docs/api/README.md` 只承担导航与状态矩阵，
  避免同一条响应示例在两个文件里各写一份、然后慢慢漂移。
- 如果未来 API 文档膨胀到需要拆分，再按「`docs/api/` 下按域拆分 + `05` 留跳转」的方式迁移；
  本轮不做。

## 2. 阅读顺序

| 顺序 | 读者 | 文档 |
|---|---|---|
| 1 | 所有人 | [05-api-spec.md](../05-api-spec.md) §1 通用约定、§2 鉴权、§3 防重放 |
| 2 | 写客户端 | [docs/clients/README.md](../clients/README.md)（鉴权头、`seq`、四端点、错误码与退避） |
| 3 | 写客户端 | [06-client-protocol.md](../06-client-protocol.md)（本地队列、脱敏、补传） |
| 4 | Android | [docs/clients/android.md](../clients/android.md) |
| 5 | 服务端/测试 | [05-api-spec.md](../05-api-spec.md) §4–§7、`backend/tests/test_client_contract.py` |
| 6 | 管理端 | [05-api-spec.md](../05-api-spec.md) §6、[13-admin-console.md](../13-admin-console.md) |

## 3. 基础约定（速查）

| 项 | 约定 |
|---|---|
| Base URL | `https://<域名>/api/v1`（健康检查无 `/api/v1` 前缀） |
| 内容类型 | 请求/响应 `application/json; charset=utf-8` |
| 时间 | Unix 秒（整数），字段名以 `_at` 结尾 |
| 请求体上限 | 16 KB（默认），超限 `413` |
| 错误结构 | `{"error": {"code", "message", "request_id"}}`；`message` 不回显字段原值 |
| 请求 ID | 响应头 `X-Request-Id`，与错误体 `request_id` 相同 |
| 缓存 | 公开查询带 `ETag` / `Cache-Control: public, max-age=5`，支持 `304` |
| OpenAPI | `GET /openapi.json`、`GET /docs`（Swagger UI）由 FastAPI 自动提供 |

鉴权速查：

| 场景 | 方式 | 失败 |
|---|---|---|
| 设备上报 / `server-time` | `Authorization: Bearer pst_...` + `X-Timestamp` + `X-Nonce` | `401`；设备停用 `403` |
| 管理接口 | `Authorization: Bearer <PRESENCE_ADMIN_TOKEN>` | `401 admin_unauthorized`；环境变量未配置 `503` |
| 公开查询 | 无 | 仅按 IP 限流，超限 `429` |

## 4. 实现状态总览（2026-12-12 复核）

> 图例：✅ 已实现且被测试覆盖；⬜ 规划中（文档保留，调用会得到 `404`/无此路由）。

### 4.1 健康检查

| 方法 | 路径 | 鉴权 | 状态 |
|---|---|---|---|
| GET | `/healthz` | 无 | ✅（`{status,version}`） |
| GET | `/readyz` | 无 | ✅（存储异常时 `503`） |

### 4.2 公开查询

| 方法 | 路径 | 鉴权 | 状态 |
|---|---|---|---|
| GET | `/api/v1/public/presence` | 无 | ✅（含 `theme` / `ui` / `page` 配置块） |
| GET | `/api/v1/public/devices` | 无 | ✅ |
| GET | `/api/v1/public/version` | 无 | ✅（版本回报：`name/version/api/commit/built_at`） |
| GET | `/api/v1/public/whoami` | 无 | ✅（访客自己的 IP + UA 粗分类，不落库） |
| GET | `/api/v1/public/stream`（SSE） | 无 | ⬜ 阶段 4；当前公开页轮询 |

### 4.3 设备上报

| 方法 | 路径 | 状态 |
|---|---|---|
| POST | `/api/v1/devices/{device_id}/heartbeat` | ✅ |
| POST | `/api/v1/devices/{device_id}/fields` | ✅ |
| POST | `/api/v1/devices/{device_id}/offline` | ✅ |
| POST | `/api/v1/devices/{device_id}/keyboard` | ✅（默认关闭，需 `settings.keyboard.enabled`） |
| GET | `/api/v1/devices/{device_id}/server-time` | ✅（同样要防重放头） |

### 4.4 管理接口

| 方法 | 路径 | 状态 |
|---|---|---|
| GET | `/api/v1/admin/session` | ✅（能力探测：`stage` / `capabilities`） |
| GET | `/api/v1/admin/devices` | ✅ |
| POST | `/api/v1/admin/devices` | ✅（明文 Token 只返回一次） |
| PATCH | `/api/v1/admin/devices/{device_id}` | ✅ |
| DELETE | `/api/v1/admin/devices/{device_id}` | ⬜ |
| GET | `/api/v1/admin/devices/{device_id}/tokens` | ✅ |
| POST | `/api/v1/admin/devices/{device_id}/tokens` | ✅ |
| POST | `/api/v1/admin/tokens/{token_id}/revoke` | ✅ |
| GET | `/api/v1/admin/fields` | ✅（**字段 registry 唯一入口**） |
| POST | `/api/v1/admin/fields` | ⬜（自定义字段新增未实现） |
| PATCH | `/api/v1/admin/fields/{key}` | ✅ |
| DELETE | `/api/v1/admin/fields/{key}` | ✅（内置字段不可删） |
| GET | `/api/v1/admin/settings` | ✅ |
| PUT | `/api/v1/admin/settings/{key}` | ✅ |
| GET | `/api/v1/admin/presence` | ✅ |
| PUT | `/api/v1/admin/presence/manual` | ✅ |
| DELETE | `/api/v1/admin/presence/manual` | ✅ |
| POST | `/api/v1/admin/controls/privacy-mode` | ✅ |
| POST | `/api/v1/admin/controls/pause-reporting` | ✅ |
| POST | `/api/v1/admin/controls/hide-all` | ⬜ |
| POST | `/api/v1/admin/session`（密码登录） | ⬜ 阶段 4（当前用环境变量 Token） |
| GET | `/api/v1/admin/audit` | ⬜ |
| POST | `/api/v1/admin/data/export` | ⬜ |
| POST | `/api/v1/admin/data/purge` | ⬜ |
| GET | `/api/v1/set`（legacy MacroDroid） | ⬜（默认关闭，见 docs/05 §4.5） |

## 5. 最小调用示例（合成数据）

```bash
BASE="https://status.example.com/api/v1"
ADMIN="Bearer <admin token>"
TS=$(date +%s)          # 必须与服务端时间相差 ≤120 秒

# 1) 创建设备，拿到 device_id 与一次性 Token
curl -sS -X POST "$BASE/admin/devices" \
  -H "Authorization: $ADMIN" -H "Content-Type: application/json" \
  -d '{"slug":"example-device","display_name":"示例设备","kind":"desktop","platform":"linux"}'

# 2) 心跳（seq 由客户端持久化递增）
curl -sS -X POST "$BASE/devices/dev_1a2b3c4d/heartbeat" \
  -H "Authorization: Bearer pst_<redacted>" \
  -H "X-Timestamp: $TS" -H "X-Nonce: 0123456789abcdef" \
  -H "Content-Type: application/json" \
  -d "{\"seq\":1,\"observed_at\":$TS,\"client_version\":\"0.1.0\"}"

# 3) 字段上报（同一次采集合并成一条；nonce 每次都要换）
curl -sS -X POST "$BASE/devices/dev_1a2b3c4d/fields" \
  -H "Authorization: Bearer pst_<redacted>" \
  -H "X-Timestamp: $TS" -H "X-Nonce: 0123456789abcdea" \
  -H "Content-Type: application/json" \
  -d "{\"seq\":2,\"observed_at\":$TS,\"fields\":{\"battery_percent\":72,\"charging\":false,\"power_mode\":\"balanced\",\"uptime_seconds\":86412}}"

# 4) 公开页（无需鉴权）
curl -sS "$BASE/public/presence"
```

> 所有示例中的设备名、ID、Token 均为占位符；不要在任何文件或工单中写真实 Token。

## 6. 字段 registry

- 入口：`GET /api/v1/admin/fields`（管理员 Bearer）。
- 权威定义：`backend/app/db/seed.py::BUILTIN_FIELDS`，当前 **22 个内置键**。
- 完整字段表（key / 类型 / 隐私 / ttl / 最小间隔 / 取值约束）见
  [05-api-spec.md §7](../05-api-spec.md#7-字段-registry21-个内置键)。
- 不存在公开的 registry 接口（registry 含隐私级别与停用字段，不对外暴露）。

## 7. 契约一致性测试

`backend/tests/test_client_contract.py` 用 Windows / Linux / Android 三种典型载荷固化以下事实：

- 三端走同一套端点头（Bearer + `X-Timestamp` + `X-Nonce`）与 `seq` 幂等语义；
- 三端上报键都被 `GET /api/v1/admin/fields` 覆盖；
- Linux 端 `uptime_seconds` / `battery_percent` / `charging` / `power_mode` / `online`
  与 Android 预留字段均已注册；
- `null` 上报落库为 `quality=unavailable`，不会被伪造或回填。

## 8. 维护规则

1. 端点实现状态变化时，**同时**改本文件 §4 与 [05-api-spec.md](../05-api-spec.md)。
2. 新增端点必须补：方法、路径、鉴权、请求/响应示例、错误码，并加契约测试。
3. 示例必须与代码一致；写文档时以路由实现与测试断言为准，不凭记忆。
4. 未实现的能力保持 ⬜ 标注，不写「将返回」式预言；避免把规划当现状。

## 变更记录

| 日期 | 说明 |
|---|---|
| 2026-12-12 | 初版：API 文档入口、实现状态矩阵、最小示例、registry 与契约测试索引 |
