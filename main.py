"""PyInstaller 打包入口脚本：无参数默认启动图形界面，有参数走命令行。"""

import sys


if __name__ == "__main__":
    if len(sys.argv) == 1:
        from session_bridge.gui import launch_gui
        raise SystemExit(launch_gui())
    else:
        from session_bridge.cli import main
        raise SystemExit(main())
