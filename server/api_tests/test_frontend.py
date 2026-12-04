"""/app 与 offline-seed.js 同源托管和种子结构。

从 test_api.run_suite 拆出；只负责本域断言，跨域状态放在 SuiteContext。
"""
from __future__ import annotations

from .testkit import *  # noqa: F403
from . import testkit as tk


def run(ctx):
    # ---------------------------------------------------------------- 前端 + 离线种子
    section("16. /app 与 offline-seed.js")
    app_resp = root("GET", "/app")
    html = app_resp.text
    expect("GET /app → 200 HTML",
           app_resp.status == 200
           and "text/html" in app_resp.headers.get("content-type", "").lower()
           and len(html) > 100_000,
           f"HTTP {app_resp.status}")
    lowered_html = html.lower()
    expect("GET /app 返回完整 HTML 文档",
           "<!doctype html" in lowered_html or "<html" in lowered_html)
    expect("/app 在线 API 基址 + bootstrap 路径",
           "/api/v1" in html and "/bootstrap" in html)
    expect("/app 引用 window.CC_OFFLINE_SEED", "CC_OFFLINE_SEED" in html)
    expect("/app 明确标识离线能力", "离线" in html)
    expect("/app 品牌为传传", "传传" in html and OBSOLETE_BRAND not in html)
    expect("/app 引用 assets/images.js", "assets/images.js" in html)
    expect("/app 引用 assets/avatars.js", "assets/avatars.js" in html)

    script_match = re.search(
        r"<script\b[^>]*\bsrc=[\"']([^\"']*offline-seed\.js[^\"']*)[\"']",
        html, re.IGNORECASE,
    )
    expect("/app 通过 script 引入 offline-seed.js", bool(script_match),
           script_match.group(1) if script_match else "未找到 script src")
    seed_url = ""
    same_origin = False
    if script_match:
        seed_url = urllib.parse.urljoin(tk.ORIGIN + "/app", script_match.group(1))
        parsed = urllib.parse.urlparse(seed_url)
        same_origin = f"{parsed.scheme}://{parsed.netloc}" == tk.ORIGIN
        expect("offline-seed.js 与 /app 同源", same_origin, seed_url)
    else:
        expect("offline-seed.js 与 /app 同源", False, "缺少 script 引用")

    js_resp = absolute(seed_url) if seed_url else Resp(error="没有 script src")
    expect("GET offline-seed.js → 200 JS",
           js_resp.status == 200 and js_content_type(js_resp),
           f"HTTP {js_resp.status} {js_resp.headers.get('content-type', '')}")
    expect("offline-seed.js 定义 window.CC_OFFLINE_SEED",
           "window.CC_OFFLINE_SEED" in js_resp.text)

    offline_seed: Any = None
    parse_error = ""
    try:
        offline_seed = parse_offline_seed(js_resp.text)
    except Exception as exc:  # noqa: BLE001
        parse_error = f"{type(exc).__name__}: {exc}"
    expect("offline-seed.js 可解析为 JSON 快照", isinstance(offline_seed, dict), parse_error)

    root_seed = REPO / "offline-seed.js"
    expect("根目录 offline-seed.js 存在", root_seed.is_file(), str(root_seed.name))
    expect("服务端 JS 与根目录文件字节一致",
           root_seed.is_file() and js_resp.raw == root_seed.read_bytes(),
           f"字节数 {len(js_resp.raw)}")

    required_seed_keys = {"user", "users", "items", "orders", "comments", "categories"}
    seed_dict = offline_seed if isinstance(offline_seed, dict) else {}
    missing_seed_keys = sorted(required_seed_keys - set(seed_dict))
    expect("离线种子顶层字段完整", not missing_seed_keys,
           f"缺少 {missing_seed_keys[:3]}" if missing_seed_keys else "字段齐全")

    seed_users = as_list(seed_dict.get("users"))
    seed_items = as_list(seed_dict.get("items"))
    seed_orders = as_list(seed_dict.get("orders"))
    seed_comments = as_list(seed_dict.get("comments"))
    seed_user_ids = {u.get("id") for u in seed_users if isinstance(u, dict)}
    seed_item_ids = {i.get("id") for i in seed_items if isinstance(i, dict)}

    # 离线种子由 seed_data 推导；订单按主账号过滤，所以不要写死 13。
    seed_sellers = {i["id"]: i["seller"] for i in SEED_ITEMS}
    expected_me_orders = sum(
        1 for o in SEED_ORDERS
        if o["buyer"] == "me" or seed_sellers.get(o["item"]) == "me"
    )
    seed_consistent = (
        len(seed_users) == len(SEED_USERS)
        and len(seed_items) == len(SEED_ITEMS)
        and len(seed_orders) == expected_me_orders
        and len(seed_comments) == len(SEED_COMMENTS)
        and len(as_list(seed_dict.get("categories"))) == 7
        and all(o.get("itemId") in seed_item_ids for o in seed_orders if isinstance(o, dict))
        and all(c.get("itemId") in seed_item_ids and c.get("userId") in seed_user_ids
                for c in seed_comments if isinstance(c, dict))
    )
    expect("离线种子内部引用一致", seed_consistent,
           f"users={len(seed_users)}/{len(SEED_USERS)} "
           f"items={len(seed_items)}/{len(SEED_ITEMS)} "
           f"orders={len(seed_orders)}/{expected_me_orders} "
           f"comments={len(seed_comments)}/{len(SEED_COMMENTS)}")

    images_code = (REPO / "assets" / "images.js").read_text(encoding="utf-8")
    image_keys = set(re.findall(r'"([^"]+)"\s*:\s*new URL', images_code))
    missing_images = sorted({i["img"] for i in SEED_ITEMS if i["img"] not in image_keys})
    expect("种子商品图片都在 assets/images.js 中", not missing_images,
           f"缺少 {missing_images[:5]}" if missing_images else f"{len(image_keys)} 个图片键")
    missing_files = sorted(
        key for key in image_keys
        if not (REPO / "assets" / "img" / f"{key}.jpg").is_file()
    )
    expect("assets/images.js 引用的图片文件都存在", not missing_files,
           f"缺少 {missing_files[:5]}" if missing_files else f"{len(image_keys)} 个文件")

    # 外部图片：/app 与 /app/ 两种相对路径都能解析到同源静态资源。
    for script_name, marker in (("images.js", "window.IMG"), ("avatars.js", "window.AVATAR")):
        script_url = urllib.parse.urljoin(tk.ORIGIN + "/app", f"assets/{script_name}")
        script_resp = absolute(script_url)
        expect(f"GET assets/{script_name} → 200 JS",
               script_resp.status == 200 and js_content_type(script_resp),
               f"HTTP {script_resp.status}")
        expect(f"assets/{script_name} 定义 {marker}", marker in script_resp.text)

    image_url = urllib.parse.urljoin(tk.ORIGIN + "/app", "assets/img/i1.jpg")
    image_resp = absolute(image_url)
    expect("GET assets/img/i1.jpg → 200 JPEG",
           image_resp.status == 200
           and image_resp.headers.get("content-type", "").lower().startswith("image/"),
           f"HTTP {image_resp.status} {image_resp.headers.get('content-type', '')}")

    alias_resp = absolute(tk.ORIGIN + "/app/assets/img/i1.jpg")
    expect("/app/assets 图片别名可用",
           alias_resp.status == 200 and alias_resp.raw == image_resp.raw,
           f"HTTP {alias_resp.status}")