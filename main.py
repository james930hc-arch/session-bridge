"""PyInstaller 打包入口脚本。"""

import sys
from session_bridge.cli import main

if __name__ == "__main__":
    rc = main()
    # 双击 exe 运行结束后暂停，避免窗口一闪而过
    if getattr(sys, "frozen", False) and len(sys.argv) == 1:
        try:
            input("\n按回车键退出...")
        except EOFError:
            pass
    raise SystemExit(rc)
