"""接收本机浏览器扩展主动发送的商品，不向闲鱼发起请求。"""

import asyncio
import json
import re
from collections.abc import Callable

from .manual import listing
from .model import Item

WEB = "闲鱼网页"
PORT = 38471
ORIGIN = "chrome-extension://igifeknpdlofmnhmbiicgocpjbajfodb"


def decode_page(payload: bytes, *, full_page: bool = False) -> list[Item]:
    """校验扩展快照，丢弃重复编号，字段错误时拒绝整批。"""
    rows = json.loads(payload.decode("utf-8"))
    if not isinstance(rows, list) or not rows or (not full_page and len(rows) > 200):
        raise ValueError
    unique = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"id", "title", "price", "area"}:
            raise ValueError
        unpriced = full_page and row["price"] is None
        if unpriced:
            row["price"] = "0"
        if not all(
            isinstance(v, str) and len(v) <= 300 and v.isprintable()
            for v in row.values()
        ):
            raise ValueError
        key = row["id"]
        if not re.fullmatch(r"[0-9]{1,30}", key) or len(row["area"]) > 40:
            raise ValueError
        item = listing(
            "https://www.goofish.com/item?id=" + key,
            row["title"],
            row["price"],
            row["area"],
        )
        if unpriced:
            item.price = None
            item.status = "价格待核"
        elif item.price <= 0:
            raise ValueError
        unique[key] = item
    return list(unique.values())


async def receive(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    submit: Callable[[list[Item]], int],
) -> None:
    """仅接受固定扩展来源、指定路径和有长度上限的 JSON，返回关键词匹配数。"""
    status = "400 Bad Request"
    count = 0
    try:
        async with asyncio.timeout(5):
            if await reader.readline() != b"POST /items HTTP/1.1\r\n":
                raise ValueError
            headers = {}
            while (line := await reader.readline()) != b"\r\n":
                name, value = line.decode("latin1").split(":", 1)
                name = name.lower()
                if name in headers or len(headers) > 50:
                    raise ValueError
                headers[name] = value.strip()
            if (
                headers.get("origin") != ORIGIN
                or headers.get("host") != f"127.0.0.1:{PORT}"
                or headers.get("content-type") != "application/json"
                or "transfer-encoding" in headers
            ):
                raise ValueError
            size = int(headers.get("content-length", "0"))
            if not 0 < size <= 512000:
                raise ValueError
            items = decode_page(await reader.readexactly(size))
        count = submit(items)
        status = "200 OK" if count >= 0 else "409 Conflict"
    except (ValueError, TimeoutError, asyncio.IncompleteReadError, RecursionError):
        pass
    finally:
        body = json.dumps({"count": count}).encode()
        writer.write(
            f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
            + body
        )
        writer.close()
