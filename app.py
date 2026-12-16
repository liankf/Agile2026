import fcntl
import json
import os
import secrets
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import segno
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for

import data

app = Flask(__name__)
app.secret_key = "dev"

SORTS = {
    "default": "預設",
    "price-asc": "價格：低到高",
    "price-desc": "價格：高到低",
    "discount-desc": "折扣：大到小",
    "discount-asc": "折扣：小到大",
}

TAIPEI = ZoneInfo("Asia/Taipei")
CANCELLATION_WINDOW = timedelta(minutes=30)


def now():
    return datetime.now(TAIPEI)


USERS = (1, 2)
INSTANCE = Path(app.instance_path)
STATE_FILE = INSTANCE / "reservation-state.json"
CART_FILE = INSTANCE / "cart.json"
ORDERS_FILE = INSTANCE / "orders.json"

# 鎖住讀取、驗證及寫入，讓不同執行緒和程序依序處理共享庫存。
STATE_LOCK = threading.Lock()
loaded_version = None
batch_date = now().date()
carts = {}
cart_stores = {}


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def load_state():
    global loaded_version, batch_date
    try:
        stat = STATE_FILE.stat()
        version = (stat.st_ino, stat.st_mtime_ns)
    except FileNotFoundError:
        version = None
    if carts and version == loaded_version:
        return

    saved = read_json(STATE_FILE, None)
    if saved is None:
        saved = {
            "carts": {"1": read_json(CART_FILE, {})},
            "orders": read_json(ORDERS_FILE, []),
        }

    carts.clear()
    carts.update({user: {int(item): qty for item, qty in saved["carts"].get(str(user), {}).items()}
                  for user in USERS})
    cart_stores.clear()
    cart_stores.update({int(user): store for user, store in saved.get("cart_stores", {}).items()})
    batch_date = date.fromisoformat(saved["batch_date"]) if "batch_date" in saved else batch_date
    data.ORDERS[:] = saved["orders"]
    for order in data.ORDERS:
        order.setdefault("user_id", 1)
        order["pickup_by"] = datetime.fromisoformat(order["pickup_by"])
        for line in order["lines"]:
            if line["expires_at"]:
                line["expires_at"] = datetime.fromisoformat(line["expires_at"])
        if "stock" not in saved and order["status"] == "待取餐":
            stock = data.STOCK[order["store_id"]]
            for line in order["lines"]:
                stock[line["item_id"]] -= line["qty"]
    if "stock" in saved:
        data.STOCK.clear()
        data.STOCK.update({int(store): {int(item): qty for item, qty in stock.items()}
                           for store, stock in saved["stock"].items()})
    loaded_version = version


def commit(*, next_carts=None, next_stores=None, next_orders=None, next_stock=None):
    global loaded_version
    next_carts = carts if next_carts is None else next_carts
    next_stores = cart_stores if next_stores is None else next_stores
    next_orders = data.ORDERS if next_orders is None else next_orders
    next_stock = data.STOCK if next_stock is None else next_stock
    state = {
        "carts": next_carts, "cart_stores": next_stores, "orders": next_orders,
        "stock": next_stock, "batch_date": batch_date.isoformat(),
    }
    temporary = STATE_FILE.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps(state, ensure_ascii=False, default=datetime.isoformat), encoding="utf-8")
        stat = temporary.stat()
        os.replace(temporary, STATE_FILE)
    except OSError:
        app.logger.exception("無法儲存預訂資料")
        return False

    if next_carts is not carts:
        carts.update(next_carts)
    if next_stores is not cart_stores:
        cart_stores.update(next_stores)
    if next_orders is not data.ORDERS:
        data.ORDERS[:] = next_orders
    if next_stock is not data.STOCK:
        data.STOCK.update(next_stock)
    loaded_version = (stat.st_ino, stat.st_mtime_ns)
    return True


@app.before_request
def acquire_state():
    if request.endpoint == "static" or request.endpoint is None:
        return
    user = request.args.get("user", "1")
    if user not in ("1", "2"):
        abort(400)
    g.user_id = int(user)
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_LOCK.acquire()
    g.state_locked = True
    g.state_lock_file = STATE_FILE.with_suffix(".lock").open("a")
    fcntl.flock(g.state_lock_file, fcntl.LOCK_EX)
    load_state()


@app.teardown_request
def release_state(exc):
    if g.pop("state_locked", False):
        lock_file = g.pop("state_lock_file", None)
        if lock_file is not None:
            lock_file.close()
        STATE_LOCK.release()


@app.url_defaults
def carry_user(endpoint, values):
    user_id = getattr(g, "user_id", 1)
    if endpoint not in ("static", "pickup_order") and user_id != 1:
        values.setdefault("user", user_id)


def active_cart():
    return carts[g.user_id]


def current_store():
    selected = session.get(f"store_{g.user_id}", session.get("store_id") if g.user_id == 1 else None)
    store_id = cart_stores.get(g.user_id, selected) if active_cart() else selected
    return data.get_store(store_id) or data.STORES[0]


def save_cart(items):
    if not commit(next_carts={**carts, g.user_id: items},
                  next_stores={**cart_stores, g.user_id: current_store()["id"]}):
        flash("無法儲存購物車，請再試一次", "error")
        return False
    return True


def expires_at(item, current):
    return data.expires_at(item, datetime.combine(batch_date, current.timetz()))


def item_status(item, expiry, current):
    if item is None or not item.get("listed", True):
        return "unlisted"
    if expiry <= current:
        return "expired"
    return ""


def current_category():
    category = request.args.get("category", "")
    if category and category not in data.CATEGORIES:
        abort(400)
    return category


@app.get("/")
def index():
    store = current_store()
    stock = data.STOCK[store["id"]]
    current = now()
    category = current_category()
    sort = session.get(f"sort_{g.user_id}", session.get("sort", "default") if g.user_id == 1 else "default")
    items = sorted_items(sort, stock, current)
    if category:
        items = [item for item in items if item["category"] == category]
    expires = {item["id"]: expires_at(item, current) for item in items}
    return render_template(
        "index.html",
        stores=data.STORES,
        store=store,
        categories=data.CATEGORIES,
        category=category,
        items=items,
        stock=stock,
        expires=expires,
        statuses={item["id"]: item_status(item, expires[item["id"]], current) for item in items},
        cart=active_cart(),
        added=request.args.get("added", type=int),
        sorts=SORTS,
        sort=sort,
    )


@app.post("/store")
def select_store():
    store = data.get_store(request.form.get("store_id", type=int))
    if store is None:
        abort(400)
    category = current_category()
    current = current_store()
    if active_cart() and store["id"] != current["id"]:
        flash(f"購物車裡還有「{current['name']}」的餐點，請先送出訂單或移除餐點，再切換門市", "error")
    else:
        session[f"store_{g.user_id}"] = store["id"]
    return redirect(url_for("index", category=category or None))


@app.post("/sort/<sort>")
def select_sort(sort):
    if sort not in SORTS:
        abort(404)
    session[f"sort_{g.user_id}"] = sort
    return redirect(url_for("index", category=current_category() or None))


def sorted_items(sort, stock, current):
    field, _, direction = sort.partition("-")
    items = [item for item in data.ITEMS if item.get("listed", True)]
    if field == "price":
        items = sorted(items, key=lambda item: item["price"], reverse=direction == "desc")
    elif field == "discount":
        items = sorted(items, key=lambda item: 1 - item["price"] / item["original_price"], reverse=direction == "desc")
    return sorted(items, key=lambda item: not stock.get(item["id"], 0) or expires_at(item, current) <= current)


@app.get("/cart")
def cart():
    lines = cart_lines()
    total = sum(line["subtotal"] for line in lines)
    return render_template(
        "cart.html",
        lines=lines,
        total=total,
        original_total=sum(line["original_subtotal"] for line in lines),
        pickup_by=pickup_deadline(lines),
        can_checkout=all(not line["status"] for line in lines),
        store=current_store(),
    )


@app.post("/cart/<int:item_id>/add")
def cart_add(item_id):
    item = data.get_item(item_id)
    if item is None:
        abort(404)
    category = current_category()
    if add_one(item):
        flash(f"已將「{item['name']}」加入購物車", "success")
        return redirect(url_for("index", category=category or None, added=item_id))
    return redirect(url_for("index", category=category or None))


@app.post("/cart/<int:item_id>/increase")
def cart_increase(item_id):
    item = data.get_item(item_id)
    if item is None:
        abort(404)
    add_one(item)
    return redirect(url_for("cart"))


@app.post("/cart/<int:item_id>/decrease")
def cart_decrease(item_id):
    items = active_cart().copy()
    item = data.get_item(item_id)
    current = now()
    if item_status(item, expires_at(item, current) if item else None, current):
        return redirect(url_for("cart"))
    if items.get(item_id, 0) > 1:
        items[item_id] -= 1
    else:
        items.pop(item_id, None)
    save_cart(items)
    return redirect(url_for("cart"))


@app.post("/cart/<int:item_id>/remove")
def cart_remove(item_id):
    items = active_cart().copy()
    items.pop(item_id, None)
    save_cart(items)
    return redirect(url_for("cart"))


@app.post("/checkout")
def checkout():
    lines = cart_lines()
    if not lines:
        flash("購物車是空的，沒有送出訂單", "error")
        return redirect(url_for("cart"))
    if any(line["status"] for line in lines):
        flash("預訂失敗，商品庫存或狀態已變更。請調整購物車後再試。", "error")
        return redirect(url_for("cart"))

    store_id = current_store()["id"]
    order = {
        "id": max((order["id"] for order in data.ORDERS), default=0) + 1,
        "user_id": g.user_id,
        "store_id": store_id,
        "lines": lines,
        "total": sum(line["subtotal"] for line in lines),
        "original_total": sum(line["original_subtotal"] for line in lines),
        "pickup_by": pickup_deadline(lines),
        "status": "待取餐",
        "pickup_token": secrets.token_urlsafe(24),
    }
    stock = data.STOCK[store_id].copy()
    for line in lines:
        stock[line["item_id"]] -= line["qty"]
    if not commit(next_orders=[*data.ORDERS, order],
                  next_carts={**carts, g.user_id: {}},
                  next_stock={**data.STOCK, store_id: stock}):
        flash("建立訂單失敗，請再試一次", "error")
        return redirect(url_for("cart"))
    flash(f"訂單 #{order['id']} 已送出，請到店付款取餐", "success")
    return redirect(url_for("orders"))


def add_one(item):
    current = now()
    if item_status(item, expires_at(item, current), current):
        flash(f"「{item['name']}」目前無法預訂", "error")
        return False
    item_id = item["id"]
    stock = data.STOCK[current_store()["id"]].get(item_id, 0)
    qty = active_cart().get(item_id, 0)
    if qty >= stock:
        flash(f"「{item['name']}」庫存只剩 {stock} 份，無法再增加", "error")
        return False
    return save_cart({**active_cart(), item_id: qty + 1})


def cart_lines():
    lines = []
    current = now()
    stock = data.STOCK[current_store()["id"]]
    for item_id, qty in active_cart().items():
        item = data.get_item(item_id)
        expiry = expires_at(item, current) if item else None
        in_stock = max(0, stock.get(item_id, 0))
        status = item_status(item, expiry, current)
        if not status and qty > in_stock:
            status = "insufficient"
        price = item["price"] if item else 0
        original_price = item["original_price"] if item else 0
        lines.append({
            "item_id": item_id,
            "name": item["name"] if item else f"商品 #{item_id}",
            "expires_at": expiry,
            "price": price,
            "qty": qty,
            "subtotal": price * qty,
            "original_subtotal": original_price * qty,
            "stock": in_stock,
            "remaining": max(0, in_stock - qty),
            "status": status,
        })
    return lines


def pickup_deadline(lines):
    """最後取餐時間：取所有餐點中最早到期的有效期限。"""
    return min((line["expires_at"] for line in lines if line["expires_at"]), default=None)


def order_status(order, current):
    status = order["status"]
    if status == "已取消" and order.get("cancel_reason") == "逾期未取餐":
        return "已逾期"
    if status == "待取餐" and current >= order["pickup_by"]:
        return "已逾期"
    return status


def status_label(status):
    return "已領取" if status == "已完成" else status


def can_cancel(order, status, current):
    return status == "待取餐" and current < order["pickup_by"] - CANCELLATION_WINDOW


@app.before_request
def expire_overdue_orders():
    """逾期未取餐的訂單標記為已逾期，庫存不回補。"""
    if not g.get("state_locked"):
        return
    current = now()
    orders = [
        {**order, "status": "已逾期"}
        if order["status"] != "已逾期" and order_status(order, current) == "已逾期" else order
        for order in data.ORDERS
    ]
    if orders != data.ORDERS:
        commit(next_orders=orders)


@app.get("/orders")
def orders():
    current = now()
    # 舊訂單在仍可取餐時取得並保存核銷碼。
    updated = [
        {**order, "pickup_token": secrets.token_urlsafe(24)}
        if order["user_id"] == g.user_id and order_status(order, current) == "待取餐"
        and not order.get("pickup_token") else order
        for order in data.ORDERS
    ]
    if updated != data.ORDERS:
        commit(next_orders=updated)

    rows = []
    for order in reversed(data.ORDERS):
        if order["user_id"] != g.user_id:
            continue
        status = order_status(order, current)
        qr = qr_svg(order) if status == "待取餐" and order.get("pickup_token") else None
        rows.append((order, data.get_store(order["store_id"]), status,
                     status_label(status), can_cancel(order, status, current), qr))
    return render_template("orders.html", rows=rows)


@app.post("/orders/<int:order_id>/cancel")
def cancel_order(order_id):
    order = data.get_order(order_id)
    if order is None or order["user_id"] != g.user_id:
        abort(404)
    current = now()
    status = order_status(order, current)
    if not can_cancel(order, status, current):
        message = "已無法取消" if status == "待取餐" else status_label(status)
        flash(f"訂單 #{order_id} {message}", "error")
    else:
        store_id = order["store_id"]
        stock = data.STOCK[store_id].copy()
        for line in order["lines"]:
            stock[line["item_id"]] = stock.get(line["item_id"], 0) + line["qty"]
        if commit(next_orders=orders_with_status(order_id, "已取消"),
                  next_stock={**data.STOCK, store_id: stock}):
            flash(f"訂單 #{order_id} 已取消", "success")
        else:
            flash("無法取消訂單，請再試一次", "error")
    return redirect(url_for("orders"))


def orders_with_status(order_id, status):
    return [{**order, "status": status} if order["id"] == order_id else order
            for order in data.ORDERS]


def qr_svg(order):
    url = url_for("pickup_order", order_id=order["id"], token=order["pickup_token"], _external=True)
    return segno.make(url, micro=False).svg_inline(scale=3, light="white")


@app.route("/orders/<int:order_id>/pickup/<token>", methods=["GET", "POST"])
def pickup_order(order_id, token):
    order = data.get_order(order_id)
    if not order or not order.get("pickup_token") or not secrets.compare_digest(
        order["pickup_token"].encode(), token.encode()
    ):
        abort(404)

    status = order_status(order, now())
    if request.method == "POST" and status == "待取餐":
        if commit(next_orders=orders_with_status(order_id, "已完成")):
            return redirect(url_for("pickup_order", order_id=order_id, token=token), code=303)
        flash("無法核銷訂單，請再試一次", "error")
    return render_template("pickup.html", order=order, pending=status == "待取餐",
                           label=status_label(status)), (409 if request.method == "POST" else 200)


@app.post("/theme")
def theme():
    choice = request.form.get("theme")
    if choice not in ("light", "dark"):
        abort(400)
    session["theme"] = choice
    target = request.form.get("next", "")
    if not target.startswith("/") or target.startswith("//"):
        target = "/"
    return redirect(target)


@app.template_filter("datetime")
def format_datetime(value):
    """顯示為 2026/12/04 24:00；午夜顯示成前一天的 24:00，較符合「當天結束」的直覺。"""
    if value.hour == 0 and value.minute == 0:
        return (value - timedelta(days=1)).strftime("%Y/%m/%d 24:00")
    return value.strftime("%Y/%m/%d %H:%M")


@app.context_processor
def template_globals():
    theme = session.get("theme", "light")
    other = "light" if theme == "dark" else "dark"
    return {
        "cart_count": sum(active_cart().values()),
        "users": USERS,
        "user_id": g.user_id,
        "theme": theme,
        "other_theme": other,
        "theme_label": "淺色" if other == "light" else "深色",
    }


if __name__ == "__main__":
    app.run(debug=True)
