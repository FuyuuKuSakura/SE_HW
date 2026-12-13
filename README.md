# 传传 · 校园二手流转平台

传传是一个校园闲置流转平台：买家逛市场、下单、评价，卖家发布、确认、完成交易。当前版本把原来的单文件前端接到了真实的 FastAPI + SQLite 后端，支持两个浏览器窗口用不同账号完成一买一卖；同时保留可明确标识的离线演示模式。

- 产品版本：**0.0.3**
- API：**v2**，前缀 `/api/v1`
- 前端：根目录 `index.html`（单文件逻辑、原生 JS、Hash 路由）+ `assets/` 静态图片
- 后端：`server/`（FastAPI + SQLite）

## 30 秒启动

**macOS / Linux**

```bash
bash server/run.sh
```

**Windows**

```bat
server\run.bat
```

**手动启动**

```bash
cd server
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

启动后打开：

- 前端：**http://127.0.0.1:8000/app**
- Swagger：**http://127.0.0.1:8000/docs**

第一次启动且数据库为空时会自动建表并灌入种子数据：6 个用户、30 个同款、41 条挂单、13 笔订单、16 条评论。**正常启动不会清空已有数据**；要恢复演示数据，显式执行：

```bash
cd server
python seed.py              # 清空并重建
python seed.py --check      # 只做一致性检查
```

## 架构

```
┌──────────────────────────── 浏览器 ────────────────────────────┐
│  index.html                                                    │
│  ├── 在线模式：fetch /api/v1 → 内存快照 → 页面                   │
│  ├── 离线模式：offline-seed.js → localStorage → 页面             │
│  └── 图片：assets/images.js + assets/avatars.js → assets/img    │
└───────────────┬───────────────────────────────┬────────────────┘
                │ 在线                          │ 离线
                ▼                               ▼
      FastAPI（server/main.py）          window.CC_OFFLINE_SEED
      ├── /api/v1 28 个路由              与 /bootstrap.data 同构
      ├── HMAC token + 权限校验
      ├── 事务 / 状态机 / 条件更新
      └── SQLite（7 表 + 视图 + 触发器）
                │
                ▼
          server/zzj.db
```

关键点：

- **在线 API 优先。** 页面在 `http://127.0.0.1:8000/app` 时走同源 `/api/v1`；用 `file://` 或静态服务器打开时先尝试同源，失败后回退到 `http://127.0.0.1:8000/api/v1`。两条路都不通才进入离线模式。
- **统一数据。** 登录后调用 `GET /api/v1/bootstrap` 获取当前用户快照；所有写操作成功后重新拉取，列表、详情、订单和卖家统计读同一份后端数据。
- **离线能力保留且明确标识。** `offline-seed.js` 由后端种子生成，结构与 `/bootstrap` 的 `data` 完全一致；离线写操作只写 `localStorage`，页面会提示“后端不可用，已切换到内置种子数据”。
- **不静默混用。** 在线会话中写接口失败会显示真实错误；本地保存函数内部判断当前是否为离线模式，在线时不会把数据写进本地。登录时后端返回 4xx（如账号不存在）也不会偷偷切离线。
- **服务端强制权限。** 不能买自己的挂单，只有卖家能确认，只有买家能取消和评价；并发抢同一挂单只有一个成功。

更细的接口说明见 [`api.md`](api.md)，后端实现见 [`server/README.md`](server/README.md)。

## 演示账号

密码随意，演示环境不校验；账号必须存在。

| 账号 | 昵称 | 校区 | 用途 |
| --- | --- | --- | --- |
| `naiwa` / `me` | 奶蛙 | 南苑 3 栋 | 主账号，买卖都有 |
| `u2` | 陈默 | 北苑 1 栋 | 双窗口交易的卖家 |
| `u3` | 周雨 | 东苑 5 栋 | 毕业清仓 |
| `u4` | 林一舟 | 南苑 2 栋 | 骑行、健身装备 |
| `u5` | 苏可 | 西苑 7 栋 | 宿舍搬空 |
| `u6` | 何嘉 | 北苑 4 栋 | 新用户 |

登录页的账号列表来自 `GET /api/v1/auth/accounts`；也可以直接输入账号。

## 双窗口交易验收

1. **窗口 A** 用 `naiwa` 登录，在首页打开陈默（`u2`）的 iPhone 13 挂单 `i2`，选择自提并下单；
2. **窗口 B** 用 `u2` 登录，刷新订单列表，看到状态为“待确认”的订单；
3. 窗口 B 点击“确认交易”，订单变为“交易中”；
4. 窗口 A 刷新后点击“完成交易”，订单变为“已完成”，挂单变为“已售出”；
5. 窗口 A 给订单评价 5 星，窗口 B 的卖家主页评价数、平均星级和标签计数同步变化；
6. 换一个商品重复下单，可验证“不能买自己的挂单”“重复确认返回 40900”“取消后挂单回到在售”。

没有实时推送，**另一方需要手动刷新页面**。两个窗口连的是同一个 `server/zzj.db`，不是各自浏览器的副本。

## 在线 / 离线模式

| | 在线模式 | 离线模式 |
| --- | --- | --- |
| 触发 | `/app` 或 API 可达 | `file://` 打开且 API 不可用，或登录时确认后端不可用 |
| 数据来源 | `GET /api/v1/bootstrap` | `window.CC_OFFLINE_SEED` |
| 持久化 | SQLite；前端只缓存快照 | `localStorage` 的 `cc_offline_v3` |
| 写操作 | 调 `/api/v1`，成功后刷新快照 | 只改本地，不发请求 |
| 多账号 | 支持 `naiwa`、`u2`～`u6` | 种子只含 `me` 的订单；选其他账号会提示后以奶蛙进入 |
| 标识 | 登录页显示“后端已连接”，进入后无离线横幅 | 页头显示醒目离线横幅，登录页显示切换原因 |
| 跨设备 | 是，同一后端 | 否，只存在当前浏览器 |

离线种子由后端脚本生成，不要在 `offline-seed.js` 上手改：

```bash
cd server
python export_offline_seed.py          # 重新生成
python export_offline_seed.py --check  # 校验是否最新
```

同源部署时，`/app` 会同时提供 `index.html` 和 `offline-seed.js`，这是推荐的演示方式。

## 测试

```bash
# 后端接口自测：自动分配空闲端口 + 临时 SQLite，不读写演示库
cd server
python test_api.py

# 离线种子结构校验
python export_offline_seed.py --check

# 种子数据一致性（不写库）
python seed.py --check
```

后端自测覆盖认证、市场列表与近似搜索、同款聚合、发布/编辑/上下架、评论两层约束、下单事务、并发抢单、订单状态机、评价、取消放货、卖家统计和 `/bootstrap`。测试在导入应用前把 `ZZ_DB` 指向临时目录，结束时删除临时库；报告写入 `server/artifacts/api_test_report.txt`。不要在文档里手写一个可能过期的用例总数，以报告和控制台输出为准。

测试自动选择空闲端口并用临时数据库运行，不会修改 `server/zzj.db`；进程结束即删除临时库。

前端是原生 JS 单文件页面，没有构建步骤；CI 中可对 `index.html` 做静态 smoke 检查（确认 `offline-seed.js`、`assets/` 图片脚本引用、内联脚本语法和离线种子结构），不依赖 npm 包。

## CI

CI 配置在 [`.github/workflows/ci.yml`](.github/workflows/ci.yml)，复用仓库内脚本和 `Makefile`：

- **后端任务**：Ubuntu，Python 3.10 与 3.13 矩阵，Node.js 20；
  1. `bash -n server/run.sh` 检查启动脚本语法；
  2. `make seed-check`：隔离数据库 + 种子一致性断言；
  3. `make offline-seed-check`：校验离线种子与后端种子一致；
  4. `make test`：隔离数据库跑完整 HTTP 自测，并用 `check_test_report.py` 检查 `FAIL`、崩溃标志和用例数；
  5. `make launcher-check`：验证正常启动保留数据、只有显式 `--reset` 才重建；
  6. `make frontend-smoke`：静态检查 + `/app`、同源 `offline-seed.js`、`assets/` 图片、`/bootstrap` 与离线种子 id 集合一致；
  7. `make brand-check`：确认仓库中没有旧品牌。
- **Windows 任务**：Windows Server，`server\run.bat --help`、`--setup-only`，以及
  `--prepare-only` / `--reset --prepare-only` 的保留与重建语义。

任意一步失败即流水线失败。CI 不启动长期运行的服务；接口测试和前端 smoke 都使用临时数据库和自动分配的空闲端口。完整测试报告写入 `server/artifacts/api_test_report.txt`（仓库已忽略该目录）。

## 目录

```
.
├── README.md                  # 本文件：启动、架构、验收、模式、测试
├── CHANGELOG.md               # 产品版本与 API v2 变更
├── api.md                     # API v2 契约（响应包、错误码、状态机、bootstrap）
├── index.html                 # 单文件前端
├── offline-seed.js            # window.CC_OFFLINE_SEED，由后端种子生成
├── assets/                    # 商品图、头像与加载脚本
│   ├── images.js              # window.IMG → assets/img/i1…i33
│   ├── avatars.js             # window.AVATAR / AVATAR_FULL
│   ├── img/                   # 33 张商品图（含来源清单 SOURCES.md）
│   └── avatar/                # 主账号头像
├── Makefile                   # 本地与 CI 统一入口：seed-check / test / smoke / brand-check
├── .github/
│   ├── workflows/ci.yml       # GitHub Actions：Python 矩阵 + Windows 启动器
│   └── scripts/               # CI：品牌、种子、启动脚本、报告、前端 smoke
└── server/
    ├── README.md              # 后端启动、接口、数据库、测试、FAQ
    ├── main.py                # FastAPI 入口、/app、/offline-seed.js
    ├── schema.sql             # 7 表、索引、视图、触发器
    ├── seed.py                # 种子数据 + 一致性检查
    ├── export_offline_seed.py # 生成/校验 offline-seed.js
    ├── test_api.py            # HTTP 自测入口（临时库 + 空闲端口）
    ├── api_tests/             # 按域拆分的测试模块与共享 testkit
    ├── artifacts/             # 测试报告（运行后生成）
    ├── run.sh                 # macOS/Linux 一键启动
    ├── run.bat                # Windows 一键启动
    ├── requirements.txt
    └── app/
        ├── routers/           # 认证、商品、评论、订单、卖家、元数据
        ├── db.py              # SQLite 连接与迁移
        ├── errors.py          # 统一响应与错误码
        ├── serializers.py     # 数据库行 → 接口 JSON
        ├── responses.py       # OpenAPI 响应模型
        ├── schemas.py         # 请求体校验
        ├── security.py        # HMAC token
        └── search.py          # 近似搜索
```

## 文档索引

| 文档 | 内容 |
| --- | --- |
| [`api.md`](api.md) | API v2 真实契约：数据模型、28 个路由、错误码、状态机、搜索、bootstrap、offline-seed |
| [`server/README.md`](server/README.md) | 后端启动、账号、接口、数据库设计、前端接入、自测、常见问题 |
| [`CHANGELOG.md`](CHANGELOG.md) | 产品 0.0.3 / 0.0.2 与 API v2 的变更记录 |
| `http://127.0.0.1:8000/docs` | 由代码生成的 Swagger，可在线调试 |

## 已知演示边界

- 密码不校验，token 使用固定演示密钥；不是生产级认证。
- 单机 SQLite，无迁移框架、多实例和容量规划。
- 图片：可以上传自己的照片（`POST /api/v1/uploads`，jpg/png/webp ≤ 5 MB，落盘 `server/uploads/`），也可以从 `assets/` 的 33 张内建图里挑；没有对象存储和 CDN。
- 没有支付、担保交易、物流、退款。
- 没有 WebSocket / 轮询，双窗口验收需要手动刷新。
- `/bootstrap` 返回全量用户、挂单、评论和评价，没有隐私脱敏，只适合演示规模。
- 离线数据只存在当前浏览器；清除站点数据会丢失离线改动。
- 没有限流、审计、敏感词过滤、举报和内容审核。

这些边界不影响课程演示；上线前需要替换认证、存储、实时和内容安全方案。
