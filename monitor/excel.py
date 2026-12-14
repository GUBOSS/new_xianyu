"""兼容参考项目的本地 Excel 快照，不读取账号或请求网页。"""

import asyncio
import re
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook

from .manual import listing
from .model import Item, Task

SOURCE = "闲鱼 Excel"
STAMP = re.compile(r"(.+)_([0-9]{8}_[0-9]{6})", re.DOTALL)


class SheetError(ValueError):
    """可直接展示的导入错误，不含表格内容。"""


def newest(path: Path) -> Path:
    """对参考项目的时间戳命名选取同组最新文件，普通文件按原路径读取。"""
    match = STAMP.fullmatch(path.stem)
    if not match:
        return path
    candidates = [path]
    for other in path.parent.iterdir():
        m = STAMP.fullmatch(other.stem)
        if (
            other.suffix.lower() == ".xlsx"
            and m
            and m[1] == match[1]
            and other.is_file()
        ):
            candidates.append(other)
    return max(candidates, key=lambda p: p.stem)


def read_sheet(path: Path) -> list[Item]:
    """只读首张表，校验价格、链接和表头，忽略无效行及嵌入对象。"""
    path = newest(path)
    if not path.is_file():
        raise SheetError("找不到 Excel 文件，请编辑任务重新选择")
    try:
        with ZipFile(path) as archive:
            if sum(i.file_size for i in archive.infolist()) > 256 * 1024**2:
                raise SheetError("工作簿解压后超过 256 MB，请拆分")
        wb = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    except BadZipFile as exc:
        raise SheetError("文件写入中或格式错误，下一轮会重读") from exc
    try:
        rows = wb.worksheets[0].iter_rows(max_col=6, values_only=True)
        header = next(rows, ())
        if header[:5] != ("用户名字", "简介", "链接", "价格", "地区"):
            raise SheetError("首行应为 用户名字、简介、链接、价格、地区、图片")
        items = {}
        for _, desc, url, amount, area, _pic in rows:
            if not isinstance(desc, str) or not isinstance(url, str):
                continue
            title = desc.split(" +++ ", 1)[-1].strip()
            price = (
                re.sub(r"^[¥￥]\s*", "", str(amount).strip()).removesuffix("元").strip()
            )
            if re.fullmatch(r"[0-9]{1,3}(,[0-9]{3})+(\.[0-9]{1,2})?", price):
                price = price.replace(",", "")
            try:
                item = listing(url.strip(), title, price, str(area or "").strip())
            except ValueError:
                continue
            items[item.id] = item
        if not items:
            raise SheetError("未读到有效商品，请检查简介、闲鱼详情链接及价格")
        return list(items.values())
    finally:
        wb.close()


class Excel:
    min_interval = 2

    async def fetch(self, task: Task) -> list[Item]:
        """在线程池读取该任务选择的报价表，返回按 ID 去重的商品。"""
        return await asyncio.to_thread(read_sheet, Path(task.sheet))
