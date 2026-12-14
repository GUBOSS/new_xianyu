import json
import sqlite3
from contextlib import contextmanager

from .model import Task


class DB:
    def __init__(self, path):
        self.path = path
        with self.open() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS manual_items(id TEXT PRIMARY KEY,data TEXT);
            CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,data TEXT,active INTEGER DEFAULT 0,ready INTEGER DEFAULT 0,revision INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS goods(id TEXT PRIMARY KEY,title TEXT,price REAL,area TEXT,published TEXT,found TEXT,status TEXT,url TEXT,image TEXT,fav INTEGER DEFAULT 0,matched INTEGER DEFAULT 0,anchor REAL);
            CREATE TABLE IF NOT EXISTS prices(id TEXT,price REAL,time TEXT);
            CREATE INDEX IF NOT EXISTS price_id ON prices(id);
            CREATE TABLE IF NOT EXISTS messages(time TEXT,channel TEXT,body TEXT,result TEXT);
            CREATE TABLE IF NOT EXISTS events(time TEXT,level TEXT,detail TEXT);
            """)

    @contextmanager
    def open(self):
        """返回独立连接，正常提交，异常回滚。"""
        c = sqlite3.connect(self.path)
        try:
            with c:
                yield c
        finally:
            c.close()

    def query(self, sql, args=()):
        """执行参数化 SQL 并返回全部结果行。"""
        with self.open() as c:
            return c.execute(sql, args).fetchall()

    def save(self, t: Task, tid=None):
        """保存任务，编辑时重建基线并使旧查询失效。"""
        data = json.dumps(vars(t))
        if tid is None:
            self.query("INSERT INTO tasks(data) VALUES(?)", (data,))
        else:
            self.query(
                "UPDATE tasks SET data=?,ready=0,revision=revision+1 WHERE id=?",
                (data, tid),
            )
