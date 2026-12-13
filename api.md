# 传传 · 校园二手流转平台 API 契约

- 产品版本：0.0.3
- API 版本：v2（服务端 `2.0.0`，前缀 `/api/v1`）
- 更新日期：2026-11-23
- 实现：FastAPI + SQLite（`server/`）
- 在线调试：启动后端后打开 `http://127.0.0.1:8000/docs`

本文描述**已经实现**的 HTTP 契约，不是待实现的设计稿。字段名、枚举、错误码与状态流转均以 `server/app` 中的路由、序列化器和 `server/schema.sql` 为准；Swagger 文档由同一份代码生成。

---

## 1. 系统与数据流

### 1.1 运行入口

| 入口 | 说明 |
| --- | --- |
| `GET /app` | 同源返回仓库根目录的 `index.html` |
| `GET /offline-seed.js` | 同源返回离线种子（`/app/offline-seed.js` 为别名） |
| `GET /docs` | Swagger UI，可直接发请求 |
| `GET /api/v1/*` | 业务接口 |
| 根目录 `offline-seed.js` | 离线种子脚本，定义 `window.CC_OFFLINE_SEED` |

后端启动时会幂等重放 schema（建表、补列、索引与触发器），**仅当数据库为空**时灌入种子数据。正常重启不会清空已有数据。需要重置时显式执行 `python seed.py`。

### 1.2 在线 / 离线双模式

前端优先使用在线 API。两种模式的数据来源必须明确区分：

**在线模式**

1. `POST /api/v1/auth/login` 取得 token；
2. `GET /api/v1/bootstrap` 取得当前用户的全量快照，写入前端内存缓存；
3. 所有读写都走 `/api/v1`，写操作成功后重新拉取 `/bootstrap`；
4. 登录页显示“后端已连接”，进入后无离线横幅。

**离线模式**

1. 页面通过 `<script src="offline-seed.js">` 载入 `window.CC_OFFLINE_SEED`；
2. 以该快照初始化内存缓存，改动写入浏览器 `localStorage`；
3. 页头显示“离线模式”横幅，本机改动只保存在浏览器；
4. 离线写入不会发送到服务端，也不会伪装成在线成功。

在线请求失败时返回真实错误并提示用户，**不会把写操作静默改写到本地存储**。离线种子只在 `file://` 打开或启动时确认 API 不可用时使用，避免同一会话混用两套数据。

### 1.3 `/bootstrap` 与 `offline-seed.js`

`GET /api/v1/bootstrap` 的 `data` 是前端内存缓存的完整快照：

```json
{
  "user": {},
  "users": [],
  "items": [],
  "orders": [],
  "comments": [],
  "reviews": [],
  "categories": [],
  "conditions": [],
  "modes": []
}
```

`offline-seed.js` 由 `server/export_offline_seed.py` 从后端种子生成，必须直接赋值一个与上面**同构**的对象（不包含 `code` / `message` 外层）：

```javascript
window.CC_OFFLINE_SEED = {
  user: { /* User */ },
  users: [ /* User[] */ ],
  items: [ /* Item[] */ ],
  orders: [ /* Order[] */ ],
  comments: [ /* Comment[]，平铺，回复通过 parentId 关联 */ ],
  reviews: [ /* Review[] */ ],
  categories: ["数码", "家电", "家具", "图书", "服饰", "运动", "其他"],
  conditions: ["99新", "95新", "9成新", "8成新", "7成新"],
  modes: [{ "key": "sale", "label": "出售" }, { "key": "donate", "label": "捐赠" }]
};
```

快照口径：

| 字段 | 口径 |
| --- | --- |
| `user` | 当前登录用户 |
| `users` | 全部用户，按 `id` 升序 |
| `items` | 全部挂单（含他人、含非在售），按 `createdAt` 倒序 |
| `orders` | 只包含当前用户作为买家或卖家的订单，按 `createdAt` 倒序 |
| `comments` | 全部评论，平铺；一级评论和卖家回复都通过 `parentId` 关联 |
| `reviews` | 全部交易评价，按 `createdAt` 倒序 |
| `categories` / `conditions` / `modes` | 与 `GET /categories` 一致 |

`/bootstrap` 是联调扩展接口，不分页，适合演示规模。种子规模为 6 个用户、30 个同款、41 条挂单、13 笔订单、16 条评论。

---

## 2. 通用约定

### 2.1 基础信息

| 项目 | 约定 |
| --- | --- |
| Base URL | `/api/v1` |
| 编码 | UTF-8 |
| 请求体 | `application/json` |
| 鉴权 | `Authorization: Bearer <token>` |
| token 来源 | `POST /auth/login`；演示环境使用 HMAC 签名，不是 JWT |
| 时间 | ISO 8601 字符串，带时区偏移，例如 `2026-10-27T12:48:00+08:00` |
| 金额 | 整数，单位元；捐赠固定为 `0` |
| ID | 字符串，服务端生成；客户端不要解析格式 |
| 分页 | `page` 从 1 开始，`pageSize` 默认 12、最大 50 |

需要登录的接口在缺少 token 时返回 `40100`，token 签名不合法时返回 `40101`。`GET /auth/accounts` 与 `GET /categories` 不需要登录。

### 2.2 响应包

成功和业务失败都使用同一外层：

```json
{
  "code": 0,
  "message": "ok",
  "data": {}
}
```

```json
{
  "code": 40901,
  "message": "挂单当前状态为 reserved，不可下单",
  "data": null
}
```

- `code === 0` 表示成功。
- 业务失败时 `data` 为 `null`，HTTP 状态码同步设置。
- 参数校验失败统一为 `40002`，`message` 可直接展示。
- 框架级 404 / 405 也会被包装，`code` 为 `HTTP 状态码 × 100`（例如未知路径 `40400`、方法不允许 `40500`）。

### 2.3 错误码

| code | HTTP | 触发场景 |
| --- | --- | --- |
| 40002 | 400 | 请求体字段缺失、类型错误、枚举非法、价格非法、评论长度非法等 |
| 40100 | 401 | 缺少 `Authorization: Bearer <token>` |
| 40101 | 401 | token 签名无效 |
| 40300 | 403 | 无权限：编辑他人挂单、对自己的挂单下单、非交易双方查看订单、买家确认订单等 |
| 40301 | 403 | 无权操作该资源：非卖家回复评论、删除他人评论 |
| 40400 | 404 | 用户、挂单、同款、订单、评论不存在 |
| 40900 | 409 | 当前状态不允许该操作：重复确认、重复评价、编辑已预订/已售挂单等 |
| 40901 | 409 | 挂单不可下单（已预订、已售出、已下架或并发抢单失败） |
| 40902 | 409 | 评论重复提交：同一评论已有卖家回复、尝试三级评论 |
| 40903 | 409 | 捐赠订单选择了快递 |
| 50000 | 500 | 服务端内部错误；数据库约束冲突会被翻译为 `40900` / `40002`，不直接暴露 SQL 细节 |

### 2.4 分页结构

分页接口返回：

```json
{
  "list": [],
  "page": 1,
  "pageSize": 12,
  "total": 21,
  "hasMore": true
}
```

`GET /items/mine` 和 `GET /orders` 返回数组，不分页。

---

## 3. 数据模型

### 3.1 User

```json
{
  "id": "u2",
  "name": "陈默",
  "avatar": "avatar_u2.png",
  "credit": "信用极好",
  "campus": "北苑 1 栋",
  "joinedAt": "2025-10-12T20:00:00+08:00",
  "bio": "数码爱好者，换机比较勤，东西都保养得很好。"
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 用户 ID；内置主账号为 `me` |
| `name` | string | 昵称 |
| `avatar` | string/null | 头像标识或 URL；不是图片二进制 |
| `credit` | string | 信用等级文案 |
| `campus` | string/null | 常用交易地点 |
| `joinedAt` | string | 加入时间 |
| `bio` | string/null | 简介 |

### 3.2 Item（一条挂单）

```json
{
  "id": "i2",
  "productId": "p_iphone13",
  "sellerId": "u2",
  "sellerName": "陈默",
  "title": "iPhone 13 128G 星光色",
  "price": 2399,
  "originalPrice": 5999,
  "mode": "sale",
  "category": "数码",
  "condition": "95新",
  "img": "i1",
  "desc": "换新机出，一直带壳贴膜，屏幕无划痕，电池健康 91%。",
  "location": "北苑 1 栋",
  "status": "on_sale",
  "createdAt": "2026-10-25T10:24:00+08:00",
  "updatedAt": "2026-10-25T10:24:00+08:00"
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 挂单 ID；新发布挂单为 `i` + 12 位十六进制，种子数据使用 `i1`～`i41` |
| `productId` | string | 同款 ID；相同 `productId + mode` 在首页聚合 |
| `sellerId` / `sellerName` | string | 卖家 |
| `title` | string | 1–60 字 |
| `price` | int | 出售必须大于 0；捐赠固定 0 |
| `originalPrice` | int/null | 原价，可为空 |
| `mode` | enum | `sale` / `donate` |
| `category` / `condition` | enum | 见第 4 节 |
| `img` | string/null | 内置图片标识（`i1`～`i33`），不是上传文件 |
| `desc` | string/null | 描述，最大 500 字 |
| `location` | string/null | 交易地点 |
| `status` | enum | `on_sale` / `reserved` / `sold` / `off_shelf` |
| `createdAt` | string | 发布时间 |
| `updatedAt` | string | 最后更新时间；旧数据没有该列时回退为 `createdAt` |

数据库对 `items.updated_at` 有自动补齐触发器；通过接口修改挂单或状态时会同步刷新。

### 3.3 OfferBrief

同款聚合、同款详情和详情页“其他卖家”中的精简挂单：

```json
{
  "id": "i3",
  "sellerId": "u6",
  "sellerName": "何嘉",
  "price": 2199,
  "condition": "8成新",
  "status": "on_sale",
  "location": "北苑 4 栋",
  "createdAt": "2026-10-24T17:36:00+08:00"
}
```

### 3.4 ProductGroup（`groupBy=product`）

```json
{
  "productId": "p_iphone13",
  "title": "iPhone 13 128G 星光色",
  "category": "数码",
  "mode": "sale",
  "img": "i1",
  "minPrice": 2199,
  "sellerCount": 2,
  "offerCount": 3,
  "score": 0,
  "matchType": null,
  "createdAt": "2026-10-25T10:24:00+08:00",
  "offers": []
}
```

| 字段 | 说明 |
| --- | --- |
| `title` | 该组中标题最短的一条，作为代表标题 |
| `minPrice` | 在售挂单最低价 |
| `sellerCount` | 在售挂单的去重卖家数 |
| `offerCount` | 组内挂单数 |
| `score` / `matchType` | 无搜索词时分别为 `0` / `null`；有搜索词时为组内最高分和对应匹配类型 |
| `createdAt` | 组内最新挂单时间 |
| `offers` | OfferBrief 数组，在售优先、价格升序 |

### 3.5 Order

```json
{
  "id": "ZZ20261029A1B2C3",
  "itemId": "i28",
  "productId": "p_textbook_calc",
  "mode": "sale",
  "buyerId": "me",
  "sellerId": "u2",
  "buyerName": "奶蛙",
  "sellerName": "陈默",
  "buyer": { "id": "me", "name": "奶蛙", "avatar": "naiwa.png" },
  "seller": { "id": "u2", "name": "陈默", "avatar": "avatar_u2.png" },
  "price": 12,
  "item": {
    "id": "i28",
    "title": "高等数学 同济第七版 上册",
    "img": "i18",
    "price": 12,
    "condition": "8成新"
  },
  "tradeMethod": "自提",
  "message": "下周一二都可以，你定时间。",
  "status": "pending",
  "reviewed": false,
  "createdAt": "2026-10-27T12:48:00+08:00",
  "confirmedAt": null,
  "completedAt": null,
  "cancelledAt": null,
  "review": null
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | string | 订单号，形如 `ZZYYYYMMDD` + 6 位大写十六进制 |
| `itemId` | string | 被锁定的具体挂单 |
| `productId` | string | 下单时的同款快照 |
| `mode` | enum | 下单时的流转方式 |
| `buyerId` / `sellerId` | string | 买卖双方 ID |
| `buyerName` / `sellerName` | string | 买卖双方昵称（便于列表直接展示） |
| `buyer` / `seller` | object | `{id, name, avatar}` |
| `price` | int | 成交价快照；捐赠为 0 |
| `item` | object | `{id, title, img, price, condition}`；`price` 为成交价快照，`condition` 为读取时挂单成色 |
| `tradeMethod` | enum | `自提` / `快递` |
| `message` | string/null | 买家留言，可为空字符串或 `null` |
| `status` | enum | `pending` / `trading` / `completed` / `cancelled` |
| `reviewed` | bool | 是否已评价 |
| `createdAt` | string | 下单时间 |
| `confirmedAt` / `completedAt` / `cancelledAt` | string/null | 对应状态时间 |
| `review` | object/null | 订单内嵌评价，见 3.6 |

订单列表直接提供 `buyerName` / `sellerName`；需要完整挂单描述时再查 `GET /items/{id}`。

### 3.6 Review

评价有两种返回形态：

**订单内嵌评价**（`Order.review`，以及下单/确认/完成/取消/评价接口的返回值）：

```json
{
  "id": "r06",
  "stars": 5,
  "tags": ["成色很好"],
  "text": "车况很好，骑起来很顺。",
  "createdAt": "2026-10-26T08:00:00+08:00"
}
```

**独立评价列表**（`GET /items/{id}/reviews`、`GET /sellers/{id}/reviews`、`/bootstrap.reviews`）：

```json
{
  "id": "r02",
  "orderId": "ZZ20261016005",
  "stars": 5,
  "tags": ["描述相符", "沟通顺畅"],
  "text": "椅子很稳，卖家还帮忙搬下楼，感谢！",
  "createdAt": "2026-10-22T12:48:00+08:00",
  "buyer": { "id": "u3", "name": "周雨", "avatar": "avatar_u3.png" },
  "item": { "id": "i23", "title": "布艺单人休闲椅", "img": "i4" }
}
```

| 字段 | 说明 |
| --- | --- |
| `stars` | 1–5 |
| `tags` | 字符串数组；服务端去重，但演示环境不校验标签白名单 |
| `text` | 评价正文，最大 500 字，可为空 |
| `buyer` / `item` | 独立列表返回；订单内嵌评价不重复返回。挂单评价列表只回填 `item.id`，`title` / `img` 为 `null`；卖家评价和 `/bootstrap.reviews` 回填完整 `item` |

### 3.7 Comment

```json
{
  "id": "c1",
  "itemId": "i2",
  "userId": "u3",
  "user": { "id": "u3", "name": "周雨", "avatar": "avatar_u3.png" },
  "parentId": null,
  "content": "这台电池循环多少次呀？",
  "createdAt": "2026-10-25T20:00:00+08:00",
  "replies": []
}
```

| 字段 | 说明 |
| --- | --- |
| `id` | 评论 ID |
| `itemId` | 所属挂单 |
| `userId` / `user` | 评论人 |
| `parentId` | 一级评论为 `null`；卖家回复指向一级评论 ID |
| `content` | 1–200 字 |
| `replies` | 仅评论列表中的一级评论会内嵌；最多一条卖家回复 |

`/bootstrap.comments` 是平铺结构，所有元素的 `replies` 均为空数组，前端需按 `parentId` 自行组装。

### 3.8 SellerProfile

```json
{
  "id": "me",
  "name": "奶蛙",
  "avatar": "naiwa.png",
  "credit": "信用极好",
  "campus": "南苑 3 栋",
  "joinedAt": "2025-09-02T20:00:00+08:00",
  "bio": "喜欢折腾数码，也爱把闲置送给需要的人。",
  "onSale": 4,
  "soldCount": 3,
  "donatedCount": 1,
  "soldAmount": 4958,
  "reviewCount": 4,
  "avgStars": 4.75,
  "positiveRate": 100.0,
  "tags": [
    { "name": "沟通顺畅", "count": 3 },
    { "name": "成色很好", "count": 2 }
  ]
}
```

用户字段在顶层，**没有再包一层 `user` 或 `stats`**。统计口径来自 `v_seller_stats` 视图：

- `soldCount` / `soldAmount` 只统计已完成的 `sale` 订单；
- `donatedCount` 单独统计已完成的 `donate` 订单；
- `positiveRate` 为 4–5 星占比，范围 0–100；
- `avgStars` 保留 2 位小数，无评价时为 0；
- `tags` 按出现次数倒序。

---

## 4. 枚举

### 4.1 分类

`数码`、`家电`、`家具`、`图书`、`服饰`、`运动`、`其他`

### 4.2 成色

`99新`、`95新`、`9成新`、`8成新`、`7成新`

### 4.3 挂单状态

| 值 | 含义 | 允许的操作 |
| --- | --- | --- |
| `on_sale` | 在售 | 买家下单；卖家编辑、下架 |
| `reserved` | 已预订 | 等待交易完成；不可编辑、不可上下架 |
| `sold` | 已售出 | 只读 |
| `off_shelf` | 已下架 | 卖家重新上架 |

### 4.4 订单状态

| 值 | 含义 |
| --- | --- |
| `pending` | 待卖家确认 |
| `trading` | 交易中（卖家已确认） |
| `completed` | 已完成 |
| `cancelled` | 已取消 |

### 4.5 流转方式

| 值 | 规则 |
| --- | --- |
| `sale` | `price > 0`，支持自提 / 快递 |
| `donate` | `price = 0`，订单只能自提 |

---

## 5. 接口清单

共 29 个 `/api/v1` 路由，其中 11 个会写业务数据（含图片上传）。`/auth/accounts` 与 `/bootstrap` 是前端联调扩展，其余为业务契约。

### 5.1 认证

#### POST /auth/login

演示环境不校验密码，但账号必须存在。

```json
{ "account": "naiwa", "password": "任意" }
```

- `account` 为空或为 `naiwa` 时映射到内置主账号 `me`；
- 也接受用户 ID 或昵称，例如 `u2`、`陈默`；
- 密码字段可省略，服务端忽略。

响应 `data`：

```json
{
  "token": "me.1a2b3c4d5e6f7a8b9c0d",
  "user": {
    "id": "me",
    "name": "奶蛙",
    "avatar": "naiwa.png",
    "credit": "信用极好",
    "campus": "南苑 3 栋",
    "joinedAt": "2025-09-02T20:00:00+08:00",
    "bio": "喜欢折腾数码，也爱把闲置送给需要的人。"
  }
}
```

账号不存在返回 `40400`。

#### GET /auth/me

需要登录，返回当前 User。

#### GET /auth/accounts

公开接口，返回演示账号：

```json
{
  "account": "u2",
  "name": "陈默",
  "campus": "北苑 1 栋",
  "note": "密码随意，演示环境不校验"
}
```

开两个浏览器窗口时，分别用 `naiwa`（主账号 `me`）和 `u2` 登录即可演示真实的一买一卖。

### 5.2 商品市场

#### GET /items

需要登录。只返回 `status = on_sale` 且 `sellerId !== 当前用户` 的挂单。

查询参数：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `q` | 空 | 关键词 |
| `match` | `fuzzy` | `fuzzy` / `exact` |
| `minScore` | `0.34` | 近似搜索最低分，0–1 |
| `category` | 空 | 分类；空或 `全部` 表示不过滤 |
| `mode` | 空 | `sale` / `donate` |
| `sort` | `latest` | `latest` / `price_asc` / `price_desc` / `relevance` |
| `groupBy` | `product` | `product` 同款聚合 / `offer` 平铺挂单 |
| `page` | `1` | 页码 |
| `pageSize` | `12` | 1–50 |

行为：

- `groupBy=product`：按 `(productId, mode)` 聚合，`list` 为 ProductGroup；
- `groupBy=offer`：`list` 为 Item；
- 有搜索词且 `sort=latest` 时自动改为 `relevance`；`sort=relevance` 但没有搜索词时退回 `latest`；
- 搜索结果的 Item 额外带 `score` 与 `matchType`；ProductGroup 始终带这两个字段。

响应：

```json
{
  "list": [],
  "page": 1,
  "pageSize": 12,
  "total": 21,
  "hasMore": true
}
```

#### GET /items/mine

需要登录。返回当前用户发布的挂单数组，按 `createdAt` 倒序。

查询参数：`status`（`on_sale` / `reserved` / `sold` / `off_shelf`）、`mode`（`sale` / `donate`），均可省略。

#### GET /items/{itemId}

需要登录。返回 Item，并附加：

```json
{
  "seller": {
    "id": "u2",
    "name": "陈默",
    "credit": "信用极好",
    "campus": "北苑 1 栋",
    "onSaleCount": 2
  },
  "reviewCount": 0,
  "commentCount": 1,
  "latestOrderStatus": null,
  "sameProductOffers": []
}
```

- `seller.onSaleCount` 是卖家当前在售数；
- `reviewCount` 是交易评价数；
- `commentCount` 是一级评论数；
- `latestOrderStatus` 是该挂单最近一笔非取消订单的状态，没有则为 `null`；
- `sameProductOffers` 是同 `productId`、同 `mode` 的其他挂单（OfferBrief）。

不存在返回 `40400`。

#### POST /items

需要登录，发布挂单。

```json
{
  "title": "罗技 C270 摄像头",
  "price": 129,
  "originalPrice": 299,
  "mode": "sale",
  "productId": "p_iphone13",
  "category": "数码",
  "condition": "95新",
  "img": "i8",
  "desc": "线上答辩用的，画质清晰。",
  "location": "南苑 3 栋"
}
```

| 字段 | 必填 | 约束 |
| --- | --- | --- |
| `title` | 是 | 1–60 字 |
| `price` | 出售时是 | 整数；出售必须大于 0，捐赠会被强制写为 0 |
| `originalPrice` | 否 | 整数，≥ 0 |
| `mode` | 否 | 默认 `sale` |
| `productId` | 否 | 传入时必须已存在，否则 `40002`；不传则自动生成 `p_` + 12 位十六进制 |
| `category` | 是 | 分类枚举 |
| `condition` | 是 | 成色枚举 |
| `img` | 否 | 内置图片标识（`i1`～`i33`），前端按 `assets/images.js` 解析 |
| `desc` | 否 | 最大 500 字 |
| `location` | 否 | 文本 |

- `sellerId` 强制为当前用户，`status` 强制为 `on_sale`；
- 出售价小于等于 0 返回 `40002`；
- 响应 `data` 为新 Item。

#### PATCH /items/{itemId}

需要登录，仅挂单归属人可调用。

可改字段：`title`、`price`、`originalPrice`、`mode`、`category`、`condition`、`img`、`desc`、`location`。不能改 `productId`、`sellerId`、`status`。

规则：

- 空对象返回 `40002`；
- `title`、`price`、`mode`、`category`、`condition` 不允许显式传 `null`；`img`、`desc`、`originalPrice`、`location` 可以传 `null` 清空；
- 非归属人返回 `40300`；
- `reserved` / `sold` 状态返回 `40900`；
- 改为 `donate` 时必须显式把 `price` 设为 0；如果原挂单价格已经为 0，可以省略。只传 `mode` 且原价大于 0 会返回 `40002`；
- 改为 `sale` 时价格必须大于 0；
- 响应为更新后的 Item。

#### PATCH /items/{itemId}/status

需要登录，仅归属人。请求：

```json
{ "status": "off_shelf" }
```

`status` 只能是 `on_sale` / `off_shelf`。`reserved` / `sold` 返回 `40900`；非归属人返回 `40300`。响应为更新后的 Item。

#### GET /items/{itemId}/reviews

需要登录。该挂单的交易评价分页列表，按 `createdAt` 倒序。

```json
{
  "list": [
    {
      "id": "r02",
      "orderId": "ZZ20261016005",
      "stars": 5,
      "tags": ["描述相符", "沟通顺畅"],
      "text": "椅子很稳，卖家还帮忙搬下楼，感谢！",
      "createdAt": "2026-10-22T12:48:00+08:00",
      "buyer": { "id": "u3", "name": "周雨", "avatar": "avatar_u3.png" },
      "item": { "id": "i23", "title": null, "img": null }
    }
  ],
  "page": 1,
  "pageSize": 12,
  "total": 1,
  "hasMore": false
}
```

当前 `GET /items/{id}/reviews` 只回填评价的 `item.id`，`item.title` / `item.img` 为 `null`；`GET /sellers/{id}/reviews` 和 `/bootstrap.reviews` 会回填完整标题与图片。

#### GET /products/{productId}

需要登录。返回同款信息与全部卖家挂单：

```json
{
  "productId": "p_iphone13",
  "title": "iPhone 13 128G",
  "category": "数码",
  "mode": "sale",
  "offers": [],
  "minPrice": 2199,
  "sellerCount": 2
}
```

- `offers` 为 OfferBrief，在售优先、价格升序；
- `minPrice` 与 `sellerCount` 只统计 `on_sale`；
- 不存在返回 `40400`。

### 5.3 商品评论

#### GET /items/{itemId}/comments

需要登录。返回一级评论分页，一级评论按 `createdAt` 倒序，内嵌回复按 `createdAt` 正序。

```json
{
  "list": [
    {
      "id": "c1",
      "itemId": "i2",
      "userId": "u3",
      "user": { "id": "u3", "name": "周雨", "avatar": "avatar_u3.png" },
      "parentId": null,
      "content": "这台电池循环多少次呀？",
      "createdAt": "2026-10-25T20:00:00+08:00",
      "replies": [
        {
          "id": "c2",
          "itemId": "i2",
          "userId": "u2",
          "user": { "id": "u2", "name": "陈默", "avatar": "avatar_u2.png" },
          "parentId": "c1",
          "content": "120 次，健康 91%。可以来北苑当面验机。",
          "createdAt": "2026-10-25T22:24:00+08:00",
          "replies": []
        }
      ]
    }
  ],
  "page": 1,
  "pageSize": 12,
  "total": 1,
  "hasMore": false
}
```

`total` 只统计一级评论。

#### POST /items/{itemId}/comments

需要登录。发一级评论或卖家回复。

```json
{ "content": "这台电池循环多少次呀？" }
```

```json
{ "content": "120 次，健康 91%。可以来北苑当面验机。", "parentId": "c1" }
```

规则：

1. `content` 去首尾空白后必须为 1–200 字，否则 `40002`；
2. 不带 `parentId`：任意登录用户可发一级评论；
3. 带 `parentId`：父评论必须存在且属于同一挂单，否则 `40400`；
4. 父评论本身是回复（第三层）返回 `40902`；
5. 只有该挂单卖家可以回复，否则 `40301`；
6. 每条一级评论最多一条卖家回复，重复回复返回 `40902`；
7. 响应为新建 Comment，一级评论的 `replies` 为空数组。

#### DELETE /comments/{commentId}

需要登录。只能删除自己发布的评论或回复；否则 `40301`。

删除一级评论时，其卖家回复由数据库外键级联删除。响应：

```json
{ "deleted": true }
```

### 5.4 订单

#### POST /orders

需要登录，买家下单或申请领取捐赠。

```json
{
  "itemId": "i2",
  "tradeMethod": "自提",
  "message": "今晚方便看机吗？"
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `itemId` | 是 | 具体挂单 |
| `tradeMethod` | 否 | `自提` / `快递`，默认 `自提` |
| `message` | 否 | 最多 200 字 |

校验顺序与规则：

1. 挂单不存在 → `40400`；
2. 对自己的挂单下单 → `40300`；
3. 捐赠订单选择快递 → `40903`；
4. 挂单不是 `on_sale` → `40901`；
5. 通过条件更新 `WHERE status = 'on_sale'` 锁货；并发抢单失败同样返回 `40901`；
6. 订单 `status = pending`，挂单 `status = reserved`，两件事在同一事务内完成；
7. 订单保存 `productId`、`mode`、`price`、`item.title`、`item.img` 快照；
8. 响应为完整 Order。

订单号由服务端生成：`ZZ` + 日期 + 6 位随机十六进制，例如 `ZZ20261029A1B2C3`。主键冲突时服务端会自动重试。

#### GET /orders

需要登录。

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `role` | 是 | `buyer` / `seller` |
| `status` | 否 | `pending` / `trading` / `completed` / `cancelled` |
| `mode` | 否 | `sale` / `donate` |

返回 Order 数组，按 `createdAt` 倒序。缺少 `role` 返回 `40002`。

#### GET /orders/{orderId}

需要登录。只有买家或卖家本人可查看，否则 `40300`；不存在 `40400`。返回完整 Order。

#### POST /orders/{orderId}/confirm

卖家确认交易。

- 权限：卖家本人，否则 `40300`；
- 前置状态：`pending`，否则 `40900`；
- 结果：`pending → trading`，写入 `confirmedAt`；
- 响应：更新后的 Order。

#### POST /orders/{orderId}/complete

完成交易。

- 权限：买家或卖家本人，否则 `40300`；
- 前置状态：`trading`，否则 `40900`；
- 结果：订单 `trading → completed`，写入 `completedAt`；挂单变为 `sold`；
- 响应：更新后的 Order。

生产环境若改为仅买家确认收货，只需收紧此接口权限，状态机不变。

#### POST /orders/{orderId}/cancel

买家取消订单。

- 权限：买家本人，否则 `40300`；
- 前置状态：`pending`，否则 `40900`；
- 结果：订单 `pending → cancelled`，写入 `cancelledAt`；挂单从 `reserved` 回到 `on_sale`；
- 响应：更新后的 Order。

#### POST /orders/{orderId}/review

买家评价。

```json
{
  "stars": 5,
  "tags": ["描述相符", "沟通顺畅"],
  "text": "手机成色很好，卖家很爽快。"
}
```

- 权限：买家本人，否则 `40300`；
- 前置状态：`completed` 且 `reviewed = false`，否则 `40900`；
- `stars` 必须为 1–5；`text` 最多 500 字；
- `tags` 会去重后写入；演示环境不校验标签白名单和数量；
- 结果：写入 Review，订单 `reviewed = true`；
- 重复评价返回 `40900`，不是 `40902`；
- 响应为带 `review` 的 Order。

### 5.5 卖家主页与统计

#### GET /sellers/{sellerId}/profile

需要登录。用户不存在返回 `40400`。返回 SellerProfile（见 3.8）。

#### GET /sellers/{sellerId}/items

需要登录。分页返回该卖家的挂单。

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `status` | `on_sale` | `on_sale` / `reserved` / `sold` / `off_shelf` / `all` |
| `mode` | 空 | `sale` / `donate` |
| `page` / `pageSize` | 1 / 12 | 常规分页 |

响应为分页结构，`list` 为 Item。

#### GET /sellers/{sellerId}/sold

需要登录。分页返回该卖家**已完成**的交易，包含捐赠。

```json
{
  "list": [
    {
      "orderId": "ZZ20261016005",
      "itemId": "i23",
      "itemTitle": "布艺单人休闲椅",
      "itemImg": "i4",
      "mode": "sale",
      "price": 399,
      "completedAt": "2026-10-22T05:36:00+08:00",
      "buyer": { "id": "u3", "name": "周雨", "avatar": "avatar_u3.png" },
      "review": { "stars": 5, "tags": ["描述相符", "沟通顺畅"] }
    }
  ],
  "page": 1,
  "pageSize": 12,
  "total": 4,
  "hasMore": true
}
```

`review` 只含 `stars` 与 `tags`，没有正文；未评价时为 `null`。

#### GET /sellers/{sellerId}/reviews

需要登录。用户不存在返回 `40400`。

```json
{
  "stats": { "reviewCount": 4, "avgStars": 4.75, "positiveRate": 100.0 },
  "tags": [{ "name": "沟通顺畅", "count": 3 }],
  "list": [],
  "page": 1,
  "pageSize": 12,
  "total": 4,
  "hasMore": true
}
```

`list` 为独立 Review（含 `buyer` 与 `item`），按 `createdAt` 倒序。

#### GET /seller/stats

需要登录。当前用户的工作台统计：

```json
{
  "onSaleCount": 4,
  "pendingOrderCount": 1,
  "completedAmount": 4958,
  "donatedCount": 1,
  "soldCount": 3,
  "reviewCount": 4,
  "avgStars": 4.75,
  "positiveRate": 100.0
}
```

`completedAmount` 与 `soldCount` 只统计出售订单，捐赠单独计入 `donatedCount`。

### 5.6 元数据与快照

#### GET /categories

公开接口。

```json
{
  "categories": ["数码", "家电", "家具", "图书", "服饰", "运动", "其他"],
  "conditions": ["99新", "95新", "9成新", "8成新", "7成新"],
  "modes": [
    { "key": "sale", "label": "出售" },
    { "key": "donate", "label": "捐赠" }
  ]
}
```

#### GET /bootstrap

需要登录。返回 1.3 节描述的全量快照。前端每次登录和每次写操作成功后都应重新拉取，避免内存状态与数据库分叉。

### 5.7 图片上传

#### POST /uploads

需要登录。`multipart/form-data`，字段名 `file`。

- 只接受 jpeg / png / webp，靠文件头魔数判断，不看 `Content-Type`；
- 单文件上限 5 MB，超出返回 `41300`；
- 文件名由服务端生成（uuid），不使用客户端文件名；
- 落盘到 `server/uploads/`，通过 `/uploads/<name>` 静态访问（`/app/uploads/<name>` 为别名）。

响应 `data`：

```json
{ "url": "/uploads/9f2c1a7b3d4e5f60.jpg", "size": 41262, "ext": "jpg" }
```

拿到 `url` 后在发布挂单时带上 `imageUrl`：

```json
{
  "title": "扫地机器人 T10 白色",
  "price": 450,
  "category": "数码",
  "condition": "95新",
  "mode": "sale",
  "imageUrl": "/uploads/9f2c1a7b3d4e5f60.jpg",
  "desc": "去年买的，用了半年，配件齐全。"
}
```

`imageUrl` 只接受 `/uploads/` 前缀，防止把任意 URL 写进库；挂单响应里 `imageUrl` 优先于内置图库的 `img` 键。

---

## 6. 近似搜索实现

### 6.1 归一化与同义词

1. 转小写并去掉所有空白；
2. 内置一层同义词表，命中后把扩展词一起参与匹配；
3. 只查标题、描述、分类三个字段，不做卖家昵称和地点匹配。

常见映射包括：

| 输入 | 扩展 |
| --- | --- |
| `手机` | `iphone`、`智能机` |
| `平果手机` | `iphone` |
| `macbok` | `macbook` |
| `笔记本` | `macbook`、`电脑` |
| `单车` | `自行车`、`公路车` |
| `自行车` | `单车`、`公路车` |
| `降噪耳机` | `airpods`、`sony` |
| `耳机` | `airpods`、`蓝牙耳机` |
| `充电宝` | `移动电源` |
| `固态` / `硬盘` | `ssd`、`固态硬盘` |

### 6.2 打分

字段权重：

| 字段 | 权重 |
| --- | --- |
| 标题 | 1.00 |
| 描述 | 0.78 |
| 分类 | 0.60 |

对每个字段：

- 查询词被字段包含：得分 `(0.82 + 0.18 × 覆盖率) × 权重`，覆盖率 = 查询长度 / 字段长度；
- 不包含：取中文 bigram Dice 系数与英文/数字编辑距离相似度（× 0.95）的较大值，再乘权重；
- 所有字段、所有同义词扩展取最高分，保留 3 位小数并截断到 0–1。

匹配类型：

- 原始查询词被任一字段包含时 `matchType = "exact"`；
- 只有同义词或模糊相似命中时 `matchType = "fuzzy"`；
- `match=exact` 会丢弃所有非 `exact` 结果；
- `match=fuzzy` 会丢弃分数低于 `minScore` 的结果，默认 `0.34`。

排序：有搜索词且用户选择“最新发布”时按相关度倒序；显式选择价格排序时价格优先。

---

## 7. 状态机

### 7.1 挂单

```
on_sale ──买家下单──▶ reserved ──完成交易──▶ sold
   │                      │
   │ 卖家下架              │ 买家取消
   ▼                      ▼
off_shelf ──卖家上架──▶ on_sale
```

规则：

- 只有 `on_sale` 可下单；
- 下单即锁为 `reserved`，防止同一挂单超卖；
- 订单取消，挂单回 `on_sale`；
- 订单完成，挂单变 `sold`；
- `reserved` / `sold` 不允许编辑或上下架；
- 同款其他卖家的挂单不受影响。

### 7.2 订单

```
pending ──卖家确认──▶ trading ──完成交易──▶ completed
   │
   └──买家取消──▶ cancelled
```

每次状态变更都在事务中校验前置状态，并使用条件更新防止并发重复流转；非法流转返回 `40900`。

### 7.3 捐赠

捐赠复用同一套订单状态机：

- 发布时 `mode = donate`、`price = 0`；
- 下单时 `tradeMethod` 只能是 `自提`，否则 `40903`；
- 订单、评价、取消、完成规则与出售一致；
- 统计时成交额与出售单数不含捐赠，捐赠单独计算。

---

## 8. 静态入口与同源部署

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/` | 服务信息：`service`、`version`、`docs`、`frontend`、`offline_seed`、`api_base` |
| GET | `/app` | 返回仓库根目录 `index.html` |
| GET | `/offline-seed.js` | 同源返回仓库根目录 `offline-seed.js`（`Cache-Control: no-cache`） |
| GET | `/app/offline-seed.js` | 同上，兼容 `/app/` 形式的相对路径 |
| GET | `/assets/*` | 商品图、头像和 `images.js` / `avatars.js` |
| GET | `/app/assets/*` | 同上，兼容 `/app/` 形式的相对路径 |
| GET | `/docs` | Swagger UI |
| GET | `/openapi.json` | OpenAPI 描述 |

后端已开启 CORS（允许所有来源、方法和请求头），因此 `file://` 打开前端或使用独立静态服务器也能访问 API。演示时仍推荐 `http://127.0.0.1:8000/app`，因为前后端同源，且能同源加载 `offline-seed.js`。

`GET /app` 找不到 `index.html` 时返回 `40400`。

---

## 9. 演示边界与后续方向

当前实现面向课程演示，以下能力不在契约内：

- 密码校验、注册、找回密码、token 过期与刷新；
- 支付、担保交易、物流跟踪、退款；
- 图片上传、对象存储、内容审核；
- 站内私信、实时推送（双窗口演示需要手动刷新对方页面）；
- 评论点赞、举报、多级嵌套；
- 多实例部署、限流、审计、隐私脱敏。

如果继续演进，优先保持响应包、错误码和状态机不变，替换认证、存储与实时层即可。
