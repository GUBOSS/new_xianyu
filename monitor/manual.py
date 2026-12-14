import json
import re
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

from .db import DB
from .model import Item, Task


def listing(
    url: str,
    title: str,
    price: str,
    area: str = "",
    published: str = "",
    condition: str = "",
) -> Item:
    """校验手填字段并返回商品。链接、价格或日期错误时抛出 ValueError。"""
    page = urlsplit(url)
    ids = parse_qs(page.query, keep_blank_values=True).get("id", [])
    if (
        page.scheme != "https"
        or page.netloc not in {"www.goofish.com", "goofish.com"}
        or page.path.rstrip("/") != "/item"
        or len(ids) != 1
        or not re.fullmatch(r"[0-9]+", ids[0])
    ):
        raise ValueError(
            "请从浏览器复制包含商品 id 的闲鱼详情页完整地址，不支持短链接。"
        )
    if not title.strip() or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", price):
        raise ValueError("请填写标题和非负价格，最多两位小数。")
    if published:
        try:
            datetime.fromisoformat(published)
        except ValueError as exc:
            raise ValueError("发布时间示例 2026-01-01 12:00，不清楚请留空。") from exc
    # 不留存分享参数，避免将跟踪标识带入推送。
    return Item(
        ids[0],
        title.strip(),
        float(price),
        area,
        published,
        "https://www.goofish.com/item?id=" + ids[0],
        condition,
    )


class Manual:
    min_interval = 2

    def __init__(self, db: DB) -> None:
        """使用当前用户数据库存储手动报价。"""
        self.db = db

    def save(self, item: Item) -> None:
        """按商品 ID 更新最近一次手动录入的快照。"""
        self.db.query(
            "INSERT OR REPLACE INTO manual_items VALUES(?,?)",
            (item.id, json.dumps(vars(item))),
        )

    async def fetch(self, task: Task) -> list[Item]:
        """为任务返回本地快照，交给统一规则筛选。"""
        return [
            Item(**json.loads(row[0]))
            for row in self.db.query("SELECT data FROM manual_items")
        ]
