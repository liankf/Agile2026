from datetime import timedelta

STORES = [
    {"id": 1, "name": "大學路門市", "address": "大學路 12 號"},
    {"id": 2, "name": "中正路門市", "address": "中正路 88 號"},
    {"id": 3, "name": "站前門市", "address": "中山路 1 號"},
]

ITEMS = [
    {"id": 1, "name": "凱薩沙拉", "category": "沙拉", "price": 45, "original_price": 69, "expires_day": 0, "expires_time": "24:00"},
    {"id": 13, "name": "雞胸肉沙拉", "category": "沙拉", "price": 55, "original_price": 85, "expires_day": 0, "expires_time": "24:00"},
    {"id": 14, "name": "鮪魚玉米沙拉", "category": "沙拉", "price": 47, "original_price": 72, "expires_day": 0, "expires_time": "24:00"},
    {"id": 15, "name": "和風豆腐沙拉", "category": "沙拉", "price": 42, "original_price": 65, "expires_day": 0, "expires_time": "24:00"},
    {"id": 2, "name": "火腿蛋三明治", "category": "三明治", "price": 35, "original_price": 55, "expires_day": 0, "expires_time": "24:00"},
    {"id": 3, "name": "鮪魚蛋三明治", "category": "三明治", "price": 32, "original_price": 50, "expires_day": 0, "expires_time": "24:00"},
    {"id": 16, "name": "總匯三明治", "category": "三明治", "price": 44, "original_price": 68, "expires_day": 0, "expires_time": "24:00"},
    {"id": 17, "name": "豬排三明治", "category": "三明治", "price": 38, "original_price": 59, "expires_day": 0, "expires_time": "24:00"},
    {"id": 4, "name": "鮭魚飯糰", "category": "飯糰", "price": 29, "original_price": 45, "expires_day": 0, "expires_time": "24:00"},
    {"id": 5, "name": "肉鬆飯糰", "category": "飯糰", "price": 27, "original_price": 45, "expires_day": 0, "expires_time": "24:00"},
    {"id": 6, "name": "明太子飯糰", "category": "飯糰", "price": 33, "original_price": 50, "expires_day": 0, "expires_time": "24:00"},
    {"id": 7, "name": "野菜飯糰", "category": "飯糰", "price": 25, "original_price": 40, "expires_day": 0, "expires_time": "24:00"},
    {"id": 8, "name": "排骨便當", "category": "便當", "price": 49, "original_price": 79, "expires_day": 0, "expires_time": "24:00"},
    {"id": 9, "name": "雞腿便當", "category": "便當", "price": 55, "original_price": 85, "expires_day": 0, "expires_time": "24:00"},
    {"id": 18, "name": "燒肉便當", "category": "便當", "price": 52, "original_price": 80, "expires_day": 0, "expires_time": "24:00"},
    {"id": 19, "name": "鯖魚便當", "category": "便當", "price": 58, "original_price": 89, "expires_day": 0, "expires_time": "24:00"},
    {"id": 10, "name": "起司蛋糕", "category": "甜點", "price": 39, "original_price": 60, "expires_day": 1, "expires_time": "12:00"},
    {"id": 20, "name": "焦糖布丁", "category": "甜點", "price": 23, "original_price": 35, "expires_day": 1, "expires_time": "12:00"},
    {"id": 21, "name": "提拉米蘇", "category": "甜點", "price": 46, "original_price": 70, "expires_day": 1, "expires_time": "12:00"},
    {"id": 22, "name": "生乳捲", "category": "甜點", "price": 36, "original_price": 55, "expires_day": 1, "expires_time": "12:00"},
    {"id": 11, "name": "紅豆麵包", "category": "麵包", "price": 25, "original_price": 40, "expires_day": 1, "expires_time": "12:00"},
    {"id": 12, "name": "蒜香麵包", "category": "麵包", "price": 28, "original_price": 45, "expires_day": 1, "expires_time": "12:00"},
    {"id": 23, "name": "菠蘿麵包", "category": "麵包", "price": 22, "original_price": 35, "expires_day": 1, "expires_time": "12:00"},
    {"id": 24, "name": "奶酥麵包", "category": "麵包", "price": 26, "original_price": 40, "expires_day": 1, "expires_time": "12:00"},
]

CATEGORIES = list(dict.fromkeys(item["category"] for item in ITEMS))

# 有效期限以「第幾天 + 時間」描述（0 = 今天、1 = 明天），
# 由 expires_at() 換算成實際的日期時間，讓示範資料每天都是新的一批。

STOCK = {}
CART = {}
ORDERS = []


def reset():
    STOCK.clear()
    STOCK.update({
        1: {1: 4, 2: 2, 3: 6, 4: 3, 5: 4, 6: 1, 7: 2, 8: 5, 9: 3, 10: 1, 11: 0, 12: 2,
            13: 3, 14: 0, 15: 2, 16: 4, 17: 1, 18: 2, 19: 0, 20: 6, 21: 2, 22: 3, 23: 7, 24: 1},
        2: {1: 2, 2: 3, 3: 0, 4: 1, 5: 5, 6: 2, 7: 4, 8: 4, 9: 6, 10: 0, 11: 3, 12: 1,
            13: 1, 14: 3, 15: 0, 16: 2, 17: 5, 18: 0, 19: 3, 20: 2, 21: 4, 22: 1, 23: 2, 24: 3},
        3: {1: 0, 2: 4, 3: 2, 4: 5, 5: 0, 6: 3, 7: 1, 8: 2, 9: 1, 10: 2, 11: 4, 12: 0,
            13: 2, 14: 4, 15: 3, 16: 0, 17: 2, 18: 4, 19: 2, 20: 0, 21: 1, 22: 5, 23: 3, 24: 8},
    })
    CART.clear()
    ORDERS.clear()


def expires_at(item, now):
    hours, minutes = map(int, item["expires_time"].split(":"))
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight + timedelta(days=item["expires_day"], hours=hours, minutes=minutes)


def get_store(store_id):
    for store in STORES:
        if store["id"] == store_id:
            return store
    return None


def get_item(item_id):
    for item in ITEMS:
        if item["id"] == item_id:
            return item
    return None


def get_order(order_id):
    for order in ORDERS:
        if order["id"] == order_id:
            return order
    return None


reset()
