import json
import math
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from .model import Item, Task, now


class Restricted(Exception):
    """授权失效或受限，禁止自动重试。"""


class Source(Protocol):
    min_interval: int

    async def fetch(self, task: Task) -> list[Item]: ...


class Mock:
    min_interval = 2

    async def fetch(self, task: Task) -> list[Item]:
        """按任务生成稳定 ID 的演示商品及周期性变化的价格。"""
        key = task.keyword.split("、")[0]
        return [
            Item(f"{key}-{i}", f"{key} 13寸 {name}", price, area, now(), "", "九成新")
            for i, (name, price, area) in enumerate(
                [
                    (
                        "个人闲置",
                        4900 - int(datetime.now().timestamp() / 20) % 5 * 100,
                        "杭州",
                    ),
                    ("维修配件", 200, "上海"),
                ]
            )
        ]


class Local:
    min_interval = 2

    def __init__(self, path):
        self.path = Path(path)

    async def fetch(self, task: Task) -> list[Item]:
        """读取本地授权快照，任意异常记录导致本轮失败。"""
        rows = json.loads(self.path.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list):
            raise TypeError("需要数组")
        items = {}
        for row in rows:
            x = Item(**row)
            if (
                not all(isinstance(v, str) for k, v in vars(x).items() if k != "price")
                or not x.id.strip()
                or not x.title.strip()
            ):
                raise ValueError("字段错误")
            if (
                type(x.price) not in (int, float)
                or not math.isfinite(x.price)
                or x.price < 0
            ):
                raise ValueError("价格错误")
            datetime.fromisoformat(x.published)
            if x.url and (
                urlsplit(x.url).scheme not in ("http", "https")
                or not urlsplit(x.url).hostname
            ):
                raise ValueError("链接错误")
            if x.image:
                base = self.path.resolve().parent
                if Path(x.image).anchor or ".." in Path(x.image).parts:
                    raise ValueError("图片仅允许相对路径")
                image = (base / x.image).resolve()
                if not image.is_relative_to(base):
                    raise ValueError("图片路径越界")
                x.image = str(image)
            items[x.id] = x
        return list(items.values())
