# 传传 · 校园二手流转平台 —— 后端

FastAPI + SQLite 实现，对应 [`api.md`](../api.md) 的 API v2 契约。前端仍是根目录的单文件 `index.html`（图片在 `assets/`），但数据已经不再只存在浏览器里：在线模式读写真实后端，离线模式使用 `offline-seed.js` 和 `localStorage`，两种模式在界面上明确区分。

- `/api/v1` 共 **28 个路由**，其中 **10 个业务写接口**；
- 统一响应包 `{"code", "message", "data"}`，统一错误码与状态机；
- 自动建表、种子数据、离线种子导出和接口自测都在本目录。

## 30 秒跑起来

```bash
cd server
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

打开 **http://127.0.0.1:8000/app** 进入前端，**http://127.0.0.1:8000/docs** 打开 Swagger。

Windows 也可以双击 `run.bat`。macOS / Linux 可以用 `bash run.sh`。两者都会创建虚拟环境、安装固定版本依赖并启动服务；正常启动不会清空已有数据库。

第一次启动且数据库为空时，服务端自动执行 `seed.build()`，写入：

- 6 个用户、30 个同款、41 条挂单、13 笔订单、16 条评论；
- 8 条交易评价和 13 条评价标签；
- 挂单状态由订单状态推导，避免“订单已完成、商品还在售”的脏数据。

**启动与重置的区别：**

| 操作 | 行为 |
| --- | --- |
| `uvicorn main:app` | 只在数据库为空时初始化；已有数据原样保留 |
| `python seed.py` | 显式清空并重建种子数据 |
| `python seed.py --check` | 只做一致性检查，不写库 |
| `python export_offline_seed.py` | 用临时库生成根目录 `offline-seed.js`，不碰 `zzj.db` |
| `python export_offline_seed.py --check` | 校验 `offline-seed.js` 是否与种子数据一致 |

数据库默认是 `server/zzj.db`，可用环境变量 `ZZ_DB` 指向其他文件（测试和离线种子导出都利用这一点）。

## 演示账号

密码随意，演示环境不校验；账号必须存在。

| 账号 | 昵称 | 校区 | 定位 |
| --- | --- | --- | --- |
| `naiwa` / `me` | 奶蛙 | 南苑 3 栋 | 主视角，买卖都有 |
| `u2` | 陈默 | 北苑 1 栋 | 数码卖家，交易记录最多 |
| `u3` | 周雨 | 东苑 5 栋 | 毕业清仓 |
| `u4` | 林一舟 | 南苑 2 栋 | 骑行、健身装备 |
| `u5` | 苏可 | 西苑 7 栋 | 宿舍搬空 |
| `u6` | 何嘉 | 北苑 4 栋 | 新用户 |

前端登录页的账号列表来自 `GET /api/v1/auth/accounts`。在线模式下可以分别用 `naiwa` 和 `u2` 登录两个浏览器窗口。

### 双窗口交易验收

1. 窗口 A 用 `naiwa` 登录，在首页打开 `u2` 的 iPhone 挂单（种子中的 `i2`），下单并选择自提；
2. 窗口 B 用 `u2` 登录，刷新订单列表，能看到待确认订单；
3. 窗口 B 确认交易，订单变为“交易中”；
4. 窗口 A 刷新后完成交易，挂单变为“已售出”；
5. 窗口 A 给订单评价 5 星，窗口 B 的卖家主页平均星级和评价数同步变化。

两个窗口看到的是同一个 SQLite 数据库，不是各自浏览器里的副本。没有实时推送，另一方需要手动刷新。

## 架构

```
浏览器
├── index.html            单文件前端：Hash 路由 + 原生 JS
├── offline-seed.js       window.CC_OFFLINE_SEED（bootstrap data 快照）
├── assets/               商品图与头像（images.js / avatars.js + img/ + avatar/）
│
├── 在线模式 ── fetch /api/v1 ──▶ FastAPI（main.py）
│                                  ├── routers/   6 个路由模块
│                                  ├── serializers.py / responses.py
│                                  ├── security.py  HMAC token
│                                  ├── search.py    近似搜索
│                                  └── db.py        SQLite 连接
│                                        │
│                                        └── zzj.db（7 表 + 8 普通索引 + 1 唯一部分索引 + 1 视图 + 5 触发器）
│
└── 离线模式 ── localStorage（cc_offline_v3）
```

数据通道只有一条：`/api/v1/bootstrap` 返回的 `data` 与 `offline-seed.js` 同构。在线时前端缓存 `/bootstrap` 快照；离线时把 `window.CC_OFFLINE_SEED` 灌进同一个内存结构。在线写操作成功后重新拉取快照；离线写操作只写 `localStorage`，不会悄悄发给后端。

## 接口清单

统一前缀 `/api/v1`。带 ✍ 的是 10 个业务写接口。

### 认证

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/auth/login` | 登录，返回 `{token, user}`；密码不校验，不修改业务数据 |
| GET | `/auth/me` | 当前用户 |
| GET | `/auth/accounts` | 演示账号列表（公开） |

`POST /auth/login` 只签发 token，不计入 10 个业务写接口。

### 商品与评论

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/items` | 市场列表：同款聚合、近似搜索、分类/流转筛选、排序、分页 |
| GET | `/items/mine` | 我发布的挂单 |
| GET | `/items/{id}` | 详情：卖家卡、同款其他卖家、评价数、评论数、最近订单状态 |
| POST ✍ | `/items` | 发布；不传 `productId` 自动新建同款 |
| PATCH ✍ | `/items/{id}` | 编辑（仅归属人；`reserved` / `sold` 不可编辑） |
| PATCH ✍ | `/items/{id}/status` | 上架 / 下架 |
| GET | `/items/{id}/reviews` | 该挂单的交易评价 |
| GET | `/items/{id}/comments` | 一级评论分页，内嵌卖家回复 |
| POST ✍ | `/items/{id}/comments` | 发评论；带 `parentId` 即卖家回复 |
| DELETE ✍ | `/comments/{id}` | 删自己的评论（一级评论级联删回复） |

### 订单

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST ✍ | `/orders` | 下单 / 申请领取捐赠（事务：锁货 + 建单） |
| GET | `/orders?role=buyer\|seller` | 我的订单 |
| GET | `/orders/{id}` | 详情（仅交易双方） |
| POST ✍ | `/orders/{id}/confirm` | `pending → trading`（卖家） |
| POST ✍ | `/orders/{id}/complete` | `trading → completed`，挂单变 `sold` |
| POST ✍ | `/orders/{id}/cancel` | `pending → cancelled`，挂单回 `on_sale`（买家） |
| POST ✍ | `/orders/{id}/review` | 买家评价，每单一次 |

### 卖家、元数据与快照

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/sellers/{id}/profile` | 主页资料 + 在售/已售/捐出/成交额/好评率/标签 |
| GET | `/sellers/{id}/items` | 卖家挂单，默认在售，可分页 |
| GET | `/sellers/{id}/sold` | 已完成交易（含捐赠） |
| GET | `/sellers/{id}/reviews` | 收到的评价 + 标签计数 + 统计 |
| GET | `/seller/stats` | 工作台统计 |
| GET | `/products/{productId}` | 同款详情与全部卖家挂单 |
| GET | `/categories` | 分类 / 成色 / 流转方式枚举（公开） |
| GET | `/bootstrap` | 当前用户全量快照，前端内存缓存使用 |

`/auth/accounts` 与 `/bootstrap` 是前端联调扩展；其余为业务契约。路由总数仍为 28。

### 错误码

| code | HTTP | 含义 |
| --- | --- | --- |
| 40002 | 400 | 参数校验失败（价格非法、评论长度、字段缺失、约束冲突等） |
| 40100 | 401 | 未登录，缺少 token |
| 40101 | 401 | token 无效 |
| 40300 | 403 | 无权访问 / 对自己的挂单下单 / 买家确认订单 |
| 40301 | 403 | 无权操作该资源（非卖家回复、删别人评论） |
| 40400 | 404 | 资源不存在 |
| 40900 | 409 | 当前状态不允许该操作（重复确认、重复评价、编辑已预订/已售挂单） |
| 40901 | 409 | 挂单不可下单（已被预订 / 已售出 / 并发抢单失败） |
| 40902 | 409 | 重复提交（重复回复、三级评论） |
| 40903 | 409 | 捐赠商品不能选快递 |
| 50000 | 500 | 服务端内部错误；数据库约束冲突会映射到 `40900` / `40002` |

## 数据库设计

7 张表：`users`、`products`、`items`、`orders`、`reviews`、`review_tags`、`comments`。另有 1 个统计视图 `v_seller_stats`、8 个普通索引、1 个唯一部分索引和 5 个触发器。

```
users ──┬──< items >── products
        │      │
        │      ├──< orders >── users(buyer)
        │      │       │
        │      │       └──< reviews ──< review_tags
        │      │
        │      └──< comments (自引用，两层)
```

值得说明的设计点：

1. **商品状态由订单驱动。** 种子脚本根据订单推导挂单状态：`pending/trading → reserved`，`completed → sold`，`cancelled` 不影响有效订单。数据库触发器进一步禁止“没有已完成订单却把挂单标成 sold”。
2. **业务不变量写进约束。** `CHECK ((mode = 'sale' AND price > 0) OR (mode = 'donate' AND price = 0))`、`buyer_id <> seller_id`、捐赠只能 0 元自提。即使绕过接口直接写库，脏数据也插不进去。
3. **订单保存快照。** `title_snap`、`img_snap`、`price`、`product_id`、`mode` 固化成交时信息；商品后续改价或下架不影响历史订单。
4. **统计口径收敛到视图。** 商品详情、卖家主页和工作台都查 `v_seller_stats`；成交额和已售数不含捐赠，好评率为 4–5 星占比。
5. **评论两层由数据库兜底。** `comments.parent_id` 自引用，唯一索引限制每条一级评论最多一条回复，`BEFORE INSERT` 触发器堵死第三层。
6. **订单号并发安全。** 订单号是 `ZZ` + 日期 + 6 位随机十六进制；主键冲突时用 `SAVEPOINT` 重试，不再用 `COUNT(*)+1`。

### 三个必须用事务的地方

| 操作 | 两张表 |
| --- | --- |
| `POST /orders` 下单 | 插订单 + 挂单 `reserved` |
| `POST /orders/{id}/complete` | 订单 `completed` + 挂单 `sold` |
| `POST /orders/{id}/cancel` | 订单 `cancelled` + 挂单回 `on_sale` |

防超卖没有用“先查状态再更新”，而是把判断塞进 `WHERE status = 'on_sale'`，靠影响行数裁决：

```python
with conn:                                    # BEGIN / COMMIT / 出错 ROLLBACK
    cur = conn.execute(
        "UPDATE items SET status='reserved' WHERE id=? AND status='on_sale'", (item_id,))
    if cur.rowcount == 0:                     # 没抢到
        raise ApiError(409, 40901, "手慢了，这件刚被别人预订")
    conn.execute("INSERT INTO orders ...")    # 插单失败 → UPDATE 自动回滚
```

并发下第二个买家会得到 `40901`；数据库触发器 `trg_orders_no_duplicate_active` 是最后一道防线。

## 前端接入

前端不重写页面，只把数据层接到 API：

1. 在线：`POST /auth/login` 取 token，`GET /bootstrap` 灌入 `DB`，所有写操作调用对应接口，成功后再次 `GET /bootstrap`。
2. 离线：载入 `offline-seed.js`，把 `window.CC_OFFLINE_SEED` 灌入同一个 `DB`，写操作只调用 `saveOffline()`。
3. 在线请求失败时展示错误；`saveOffline()` 内部有 `if(!isOffline()) return`，从根上防止在线数据被写进本地。
4. token 与登录用户放在 `sessionStorage`；离线数据放在 `localStorage` 的 `cc_offline_v3`。

10 个业务写操作与接口的对应关系：

| 前端操作 | 接口 |
| --- | --- |
| 下单 / 申请领取 | `POST /orders` |
| 卖家确认 | `POST /orders/{id}/confirm` |
| 完成交易 | `POST /orders/{id}/complete` |
| 取消订单 | `POST /orders/{id}/cancel` |
| 提交评价 | `POST /orders/{id}/review` |
| 发布 / 编辑商品 | `POST /items` / `PATCH /items/{id}` |
| 上架 / 下架 | `PATCH /items/{id}/status` |
| 发一级评论 | `POST /items/{id}/comments` |
| 卖家回复 | `POST /items/{id}/comments` + `parentId` |
| 删除评论 | `DELETE /comments/{id}` |

在线写操作成功后统一刷新 `/bootstrap`，保证列表、详情、订单和卖家统计看到同一份数据。

### 离线种子

`offline-seed.js` 由 `export_offline_seed.py` 生成：

```bash
cd server
python export_offline_seed.py          # 写根目录 offline-seed.js
python export_offline_seed.py --check  # 校验是否最新
```

脚本使用临时 SQLite 库跑一遍 `seed.build()`，通过 `meta_routes.bootstrap(uid="me")` 取快照，因此离线种子与在线 `/bootstrap` 的 `data` 天然同构。当前快照属于主账号 `me`，订单只包含 `me` 参与的 11 笔；离线模式如果选择其他账号，会提示后以奶蛙进入，避免出现“选了陈默却没有陈默订单”的假象。

前端通过相对路径 `<script src="offline-seed.js">` 引入。后端需要同源托管该文件，`/app` 才能和根目录 `file://` 打开时使用同一份种子。

## 自测

```bash
cd server
python test_api.py
```

脚本在导入应用模块前把 `ZZ_DB` 指向临时目录，用后台 uvicorn 线程和真实 HTTP 请求跑测试；端口自动选择，不占用演示用的 `8000`。测试覆盖：

- 认证与 token 错误；
- 市场列表、同款聚合、近似搜索、分类/捐赠筛选、排序、分页；
- 挂单详情、发布、编辑、上下架、越权、字段与 ID 约束；
- 评论列表、一级评论、卖家回复、重复回复、三级评论、删除与级联；
- 下单事务、并发抢单、买卖双方权限、订单状态机；
- 评价与重复评价；
- 取消订单与放货；
- 卖家主页、已售、评价标签、工作台统计；
- `/categories`、`/products/{id}`、`/bootstrap`、统一错误包；
- `/app`、`/offline-seed.js` 与 `/assets/` 图片资源同源托管。

测试数据库是临时 SQLite，进程结束即删除，**不会读写演示库 `server/zzj.db`**。控制台输出完整结果，报告写入：

```
server/artifacts/api_test_report.txt
```

在仓库根目录可用 `make test` 执行同一套自测，`make ci` 会依次运行种子、接口、启动器、前端 smoke 和品牌检查。CI 通过 `.github/scripts/check_test_report.py` 解析日志，确认没有 `FAIL`、没有“自测中断”，且用例数与失败数符合预期。

## 常见问题

**端口 8000 被占用** → `uvicorn main:app --port 8010`，同时把前端的本机 API 回退地址改为 `http://127.0.0.1:8010/api/v1`；用 `/app` 同源访问时不需要改。

**`database is locked`** → 已开 WAL + 15 秒 timeout。检查是否有 DB Browser 等进程独占 `zzj.db`，或测试与开发服务同时写同一个库。

**改了 `schema.sql` 却没生效** → 表已存在时 `CREATE TABLE IF NOT EXISTS` 不会改结构。`init_schema` 会为老库补 `items.updated_at` 列；其他结构变更需要删除 `zzj.db` 后重新 `python seed.py`。

**`file://` 打开前端** → 后端已开 CORS（允许所有来源、方法和请求头）。前端会先尝试同源 `/api/v1`，失败后回退到 `http://127.0.0.1:8000/api/v1`；两者都不可用才进入离线模式。演示时仍推荐 `http://127.0.0.1:8000/app`。

**离线种子与在线数据不一致** → 先执行 `python export_offline_seed.py --check`，不一致就重新生成。`offline-seed.js` 是生成产物，不要手改。

**想换成 MySQL** → SQL 基本是标准语法，改动集中在 `app/db.py` 的连接管理和 `schema.sql` 的类型映射；路由层和响应模型不用重写。

## 已知边界

- 密码不校验，token 使用固定演示密钥，不是生产级认证；
- 单机 SQLite，无迁移框架、无多实例部署；
- 图片是 `assets/` 下的内建标识（`i1`～`i33`），没有上传与对象存储；
- 没有支付、担保、物流、退款；
- 没有 WebSocket / 轮询，双窗口演示需要手动刷新；
- `/bootstrap` 返回全量用户、挂单、评论和评价，未做隐私脱敏，只适合演示规模；
- 没有限流、审计、敏感词过滤和举报。

这些边界不影响课程演示，但上线前必须补齐。
