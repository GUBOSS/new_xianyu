import asyncio
import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from monitor.browser import ORIGIN, PORT, WEB, decode_page, receive
from monitor.db import DB
from monitor.model import Task
from monitor.ui import CONFIG
from monitor.worker import Worker


class Browser(unittest.IsolatedAsyncioTestCase):
    def test_manifest(self):
        manifest = json.loads(
            Path("extension/manifest.json").read_text(encoding="utf8")
        )
        digest = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()
        self.assertEqual(
            ORIGIN,
            "chrome-extension://"
            + digest[:32].translate(
                str.maketrans("0123456789abcdef", "abcdefghijklmnop")
            ),
        )
        self.assertEqual(set(manifest["permissions"]), {"activeTab", "scripting"})

    def test_invalid(self):
        for data in (
            b"[]",
            b'[{"id":"1","title":"x","area":"","price":"-1"}]',
            b'[{"id":"x","title":"x","area":"","price":"2"}]',
        ):
            with self.assertRaises(ValueError):
                decode_page(data)

    async def test_page(self):
        sample = os.getenv("XY_FIXTURE")
        rows = (
            json.loads(Path(sample).read_bytes())
            if sample
            else [
                {
                    "id": "101",
                    "title": "电脑 Air 13寸",
                    "price": "4900.25",
                    "area": "杭州",
                }
            ]
        )
        with tempfile.TemporaryDirectory() as d:
            db = DB(Path(d) / "test.db")
            db.save(Task("电脑", source=WEB, drop=100))
            db.save(Task("手机", source=WEB))
            db.query("UPDATE tasks SET active=1")
            worker = Worker(db, CONFIG, print)
            server = await asyncio.start_server(
                lambda r, w: receive(r, w, worker.accept_page), "127.0.0.1", 0
            )

            async def post(origin=ORIGIN):
                reader, writer = await asyncio.open_connection(
                    "127.0.0.1", server.sockets[0].getsockname()[1]
                )
                body = json.dumps(rows, ensure_ascii=False).encode()
                writer.write(
                    f"POST /items HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nOrigin: {origin}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode()
                    + body
                )
                response = await reader.read()
                writer.close()
                await writer.wait_closed()
                return int(response.split()[1])

            async with server:
                self.assertEqual(await post("https://example.org"), 400)
                self.assertEqual(db.query("select * from goods"), [])
                self.assertEqual(await post(), 200)
                self.assertEqual(
                    db.query("select ready from tasks order by id"), [(1,), (0,)]
                )
                self.assertTrue(worker.pending.empty())
                rows[0]["price"] = "4800.25"
                self.assertEqual(await post(), 200)
                self.assertEqual(await post(), 200)
                self.assertIn("降价", worker.pending.get_nowait())
                self.assertTrue(worker.pending.empty())
                db.query("update tasks set active=0")
                self.assertEqual(await post(), 409)
                self.assertEqual(len(db.query("select * from prices")), 2)
