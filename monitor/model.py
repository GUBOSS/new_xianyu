from dataclasses import dataclass
from datetime import datetime


@dataclass
class Task:
    keyword: str
    include: str = ""
    exclude: str = ""
    low: float = 0
    high: float = 0
    area: str = ""
    hours: int = 0
    condition: str = ""
    interval: int = 60
    drop: float = 0
    silent: bool = True
    source: str = "Mock"
    sheet: str = ""
    web_minutes: int = 0


@dataclass
class Item:
    id: str
    title: str
    price: float | None
    area: str
    published: str
    url: str
    condition: str = ""
    status: str = "在售"
    image: str = ""


def now() -> str:
    """返回本地 ISO 时间，精确到秒。"""
    return datetime.now().isoformat(" ", "seconds")
