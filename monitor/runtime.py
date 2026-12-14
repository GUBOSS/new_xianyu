"""仅供随包的 Windows 运行库首次展开 WebEngine 使用。"""

import hashlib
import lzma
import os
import shutil
import tempfile
from pathlib import Path

ENGINE_SHA256 = "3b5daf776bb14d29cee0c2420e0fd5a85af56a68a43344e513917889f341ee63"


def prepare_engine(folder: Path) -> None:
    """在便携目录内解压已打包的库，校验后原子替换。源码和 PyInstaller 安装无需处理。"""
    engine = folder / "Qt6WebEngineCore.dll"
    archive = engine.with_suffix(".dll.xz")
    if engine.exists() or not archive.is_file():
        return
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as dest:
        temp = Path(dest.name)
    try:
        with lzma.open(archive) as src, temp.open("wb") as output:
            shutil.copyfileobj(src, output, 1024 * 1024)
        with temp.open("rb") as inp:
            if hashlib.file_digest(inp, "sha256").hexdigest() != ENGINE_SHA256:
                raise ValueError("内置浏览器组件校验失败")
        os.replace(temp, engine)
    finally:
        temp.unlink(missing_ok=True)
