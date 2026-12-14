from datetime import datetime
from decimal import Decimal

from .model import Item, Task, now


def words(value: str) -> list[str]:
    """拆分中文顿号列表并忽略大小写。"""
    return [v.strip().casefold() for v in value.split("、") if v.strip()]


def matches(t: Task, x: Item) -> bool:
    """判断商品是否符合全部启用条件。"""
    if x.price is None:
        return False
    title = x.title.casefold()
    age = (
        datetime.now().timestamp() - datetime.fromisoformat(x.published).timestamp()
        if x.published
        else float("inf")
    )
    return (
        any(k in title for k in words(t.keyword))
        and all(k in title for k in words(t.include))
        and not any(k in title for k in words(t.exclude))
        and x.price >= t.low
        and (not t.high or x.price <= t.high)
        and (t.area in ("", "全国") or t.area in x.area)
        and (not t.hours or 0 <= age <= 3600 * t.hours)
        and (not t.condition or t.condition == x.condition)
        and x.status == "在售"
    )


def process(
    db,
    tid: int,
    rev: int,
    t: Task,
    items: list[Item],
    *,
    search: str | None = None,
    first: bool = True,
    final: bool = True,
) -> list[str]:
    """事务内按来源和商品 ID 去重，返回本次需要分发的通知正文。"""
    alerts = []
    with db.open() as c:
        c.execute("BEGIN IMMEDIATE")
        state = c.execute(
            "SELECT ready FROM tasks WHERE id=? AND active AND revision=?", (tid, rev)
        ).fetchone()
        if not state:
            return []
        # 后台按关键词建档，整轮结束才解除静默。部分页仍可立即保存、通知。
        ready = (
            state[0]
            if search is None
            else c.execute(
                "SELECT 1 FROM web_ready WHERE task=? AND keyword=?", (tid, search)
            ).fetchone()
        )
        # 新一轮只替换该任务、该关键词的列表索引。商品、收藏、价格历史继续保留。
        if search is not None:
            if first:
                c.execute(
                    "DELETE FROM web_items WHERE task=? AND keyword=?", (tid, search)
                )
            c.executemany(
                "INSERT OR IGNORE INTO web_items VALUES(?,?,?)",
                [(tid, search, t.source + ":" + x.id) for x in items],
            )
        for x in items:
            if search is None and not any(
                k in x.title.casefold() for k in words(t.keyword)
            ):
                continue
            key = t.source + ":" + x.id
            before = c.execute(
                "SELECT price,anchor FROM goods WHERE id=?", (key,)
            ).fetchone()
            anchor = before[1] if before else None
            stamp = now()
            hit = matches(t, x)
            previous = before[0] if before else None
            if before and previous is None and x.price is not None:
                # 待核价期间没有交易价格，恢复标价时与最近一次明确价格比较。
                last = c.execute(
                    "SELECT price FROM prices WHERE id=? ORDER BY rowid DESC LIMIT 1",
                    (key,),
                ).fetchone()
                previous = last[0] if last else None
            if x.price is not None and previous != x.price:
                c.execute("INSERT INTO prices VALUES(?,?,?)", (key, x.price, stamp))
            # 用上次提醒价作比较，让多次小降价可以累计。
            if hit and (
                anchor is None
                or (
                    t.drop
                    and Decimal(str(anchor)) - Decimal(str(x.price))
                    >= Decimal(str(t.drop))
                )
            ):
                if ready or not t.silent:
                    kind = "新品" if anchor is None else "降价"
                    alerts.append(
                        f"【{kind}】{x.title}  ¥{x.price:.2f}  {x.area}  发现于 {stamp}  {x.url}"
                    )
                anchor = x.price
            c.execute(
                """INSERT INTO goods(id,title,price,area,published,found,status,url,image,matched,anchor)
            VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
            title=excluded.title,price=excluded.price,area=excluded.area,published=excluded.published,
            status=excluded.status,url=excluded.url,image=excluded.image,matched=max(goods.matched,excluded.matched),anchor=excluded.anchor""",
                (
                    key,
                    x.title,
                    x.price,
                    x.area,
                    x.published,
                    stamp,
                    x.status,
                    x.url,
                    x.image,
                    hit,
                    anchor,
                ),
            )
        if final:
            if search is not None:
                c.execute("INSERT OR IGNORE INTO web_ready VALUES (?,?)", (tid, search))
            c.execute("UPDATE tasks SET ready=1 WHERE id=?", (tid,))
    return alerts
