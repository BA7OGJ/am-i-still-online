"""PyInstaller 打包入口：等价于 ``python -m presence_win``。

源码入口用的是包内相对导入，不能直接当脚本执行，故单列一个薄入口。
本轮**尚未**产出 exe 或安装器，此文件只为将来打包预留。
"""

from __future__ import annotations

import sys

from presence_win.cli import main

if __name__ == "__main__":
    sys.exit(main())
