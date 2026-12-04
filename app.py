import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import segno
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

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


def now():
    return datetime.now(TAIPEI)


# 訂單與購物車存在 instance/ 底下。部署只做 git reset --hard，不會動到沒被追蹤的檔案，
# 所以重新部署、重開服務後都還在。
ORDERS_FILE = Path(app.instance_path) / "orders.json"
CART_FILE = Path(app.instance_path) / "cart.json"


def write_json(path, value):
    """先寫到這個執行緒專用的暫存檔再整個換上，同時有兩個請求在寫也不會寫壞檔案。"""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False, default=datetime.isoformat), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        app.logger.exception("無法寫入 %s，資料只保留在記憶體中", path)


def save_orders():
    write_json(ORDERS_FILE, data.ORDERS)


def save_cart():
    write_json(CART_FILE, data.CART)


def load_cart():
    if not CART_FILE.exists():
        return
    for item_id, qty in json.loads(CART_FILE.read_text(encoding="utf-8")).items():
        if data.get_item(int(item_id)):  # JSON 的鍵是字串；已下架的品項直接略過
            data.CART[int(item_id)] = qty


def load_orders():
    if not ORDERS_FILE.exists():
        return
    for order in json.loads(ORDERS_FILE.read_text(encoding="utf-8")):
        order["pickup_by"] = datetime.fromisoformat(order["pickup_by"])
        for line in order["lines"]:
            line["expires_at"] = datetime.fromisoformat(line["expires_at"])
        data.ORDERS.append(order)
        # 庫存每次啟動都是新的一批：還在等取餐的訂單先扣掉，取消時退回才不會超過原本的數量
        if order["status"] == "待取餐":
            stock = data.STOCK[order["store_id"]]
            for line in order["lines"]:
                stock[line["item_id"]] -= line["qty"]


def current_store():
    return data.get_store(session.get("store_id", data.STORES[0]["id"]))


def current_category():
    category = request.args.get("category", "")
    if category and category not in data.CATEGORIES:
        abort(400)
    return category


@app.get("/")
def index():
    store = current_store()
    stock = data.STOCK[store["id"]]
    category = current_category()
    sort = session.get("sort", "default")
    items = sorted_items(sort, stock)
    if category:
        items = [item for item in items if item["category"] == category]
    return render_template(
        "index.html",
        stores=data.STORES,
        store=store,
        categories=data.CATEGORIES,
        category=category,
        items=items,
        stock=stock,
        expires={item["id"]: data.expires_at(item, now()) for item in items},
        cart=data.CART,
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
    if data.CART and store["id"] != current["id"]:
        flash(f"購物車裡還有「{current['name']}」的餐點，請先送出訂單或移除餐點，再切換門市", "error")
    else:
        session["store_id"] = store["id"]
    return redirect(url_for("index", category=category or None))


@app.post("/sort/<sort>")
def select_sort(sort):
    if sort not in SORTS:
        abort(404)
    session["sort"] = sort
    return redirect(url_for("index", category=current_category() or None))


def sorted_items(sort, stock):
    field, _, direction = sort.partition("-")
    items = data.ITEMS
    if field == "price":
        items = sorted(items, key=lambda item: item["price"], reverse=direction == "desc")
    elif field == "discount":
        items = sorted(items, key=lambda item: 1 - item["price"] / item["original_price"], reverse=direction == "desc")
    return sorted(items, key=lambda item: stock[item["id"]] == 0)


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
    qty = data.CART.get(item_id, 0) - 1
    if qty > 0:
        data.CART[item_id] = qty
    else:
        data.CART.pop(item_id, None)
    save_cart()
    return redirect(url_for("cart"))


@app.post("/cart/<int:item_id>/remove")
def cart_remove(item_id):
    data.CART.pop(item_id, None)
    save_cart()
    return redirect(url_for("cart"))


@app.post("/checkout")
def checkout():
    lines = cart_lines()
    if not lines:
        flash("購物車是空的，沒有送出訂單", "error")
        return redirect(url_for("cart"))
    store = current_store()
    order = {
        "id": len(data.ORDERS) + 1,
        "store_id": store["id"],
        "lines": lines,
        "total": sum(line["subtotal"] for line in lines),
        "original_total": sum(line["original_subtotal"] for line in lines),
        "pickup_by": pickup_deadline(lines),
        "status": "待取餐",
    }
    stock = data.STOCK[store["id"]]
    for line in lines:
        stock[line["item_id"]] -= line["qty"]
    data.ORDERS.append(order)
    save_orders()
    data.CART.clear()
    save_cart()
    flash(f"訂單 #{order['id']} 已送出，請到店付款取餐", "success")
    return redirect(url_for("orders"))


def add_one(item):
    stock = data.STOCK[current_store()["id"]][item["id"]]
    qty = data.CART.get(item["id"], 0)
    if qty >= stock:
        flash(f"「{item['name']}」庫存只剩 {stock} 份，無法再增加", "error")
        return False
    data.CART[item["id"]] = qty + 1
    save_cart()
    return True


def cart_lines():
    lines = []
    for item_id, qty in data.CART.items():
        item = data.get_item(item_id)
        lines.append({
            "item_id": item_id,
            "name": item["name"],
            "expires_at": data.expires_at(item, now()),
            "price": item["price"],
            "qty": qty,
            "subtotal": item["price"] * qty,
            "original_subtotal": item["original_price"] * qty,
        })
    return lines


def pickup_deadline(lines):
    """最後取餐時間：取所有餐點中最早到期的有效期限。"""
    if not lines:
        return None
    return min(line["expires_at"] for line in lines)


@app.before_request
def cancel_overdue_orders():
    """超過最後取餐時間仍未取餐的訂單直接取消；餐點已過期，不退回庫存。"""
    current = now()
    changed = False
    for order in data.ORDERS:
        if order["status"] == "待取餐" and current >= order["pickup_by"]:
            order["status"] = "已取消"
            order["cancel_reason"] = "逾期未取餐"
            changed = True
    if changed:
        save_orders()


@app.get("/orders")
def orders():
    rows = []
    for order in reversed(data.ORDERS):
        qr = qr_svg(order["id"]) if order["status"] == "待取餐" else None
        rows.append((order, data.get_store(order["store_id"]), qr))
    return render_template("orders.html", rows=rows)


@app.post("/orders/<int:order_id>/cancel")
def cancel_order(order_id):
    order = data.get_order(order_id)
    if order is None:
        abort(404)
    if order["status"] == "已取消":
        flash(f"訂單 #{order_id} 之前已經取消了", "error")
    else:
        order["status"] = "已取消"
        stock = data.STOCK[order["store_id"]]
        for line in order["lines"]:
            stock[line["item_id"]] += line["qty"]
        save_orders()
        flash(f"訂單 #{order_id} 已取消", "success")
    return redirect(url_for("orders"))


def qr_svg(order_id):
    return segno.make(f"ORDER-{order_id}", micro=False).svg_inline(scale=5.5, light="white")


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


load_orders()
load_cart()

@app.context_processor
def template_globals():
    theme = session.get("theme", "light")
    other = "light" if theme == "dark" else "dark"
    return {
        "cart_count": sum(data.CART.values()),
        "theme": theme,
        "other_theme": other,
        "theme_label": "淺色" if other == "light" else "深色",
    }


if __name__ == "__main__":
    app.run(debug=True)
