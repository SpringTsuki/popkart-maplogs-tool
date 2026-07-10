"""
PyInstaller 打包脚本。
运行前请确保已安装依赖：
    pip install pyinstaller rapidocr opencv-python numpy mss pygetwindow PyQt5

打包命令说明：
    --onefile     单文件 exe
    --windowed    隐藏控制台
    --add-data    把 maps.json 打包进去
    --collect-all 把 rapidocr 的模型文件一起打包
"""

import subprocess
import sys
import os

# ---- 可调整项 ----
APP_NAME = "PopkartMapLogger"       # 生成的 exe 名
ENTRY_SCRIPT = "gui.py"             # 入口
ICON_FILE = None                    # 图标路径，如 "icon.ico"，没有就 None
# -----------------

def build():
    # 拼接 --add-data（Windows 用分号，Linux/Mac 用冒号）
    sep = ";" if os.name == "nt" else ":"
    maps_data = f"maps.json{sep}."

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--windowed",
        "--name", APP_NAME,
        "--add-data", maps_data,
        "--collect-all", "rapidocr",
        "--hidden-import", "PyQt5.sip",
        "--clean",
    ]

    if ICON_FILE and os.path.exists(ICON_FILE):
        cmd += ["--icon", ICON_FILE]

    cmd.append(ENTRY_SCRIPT)

    print(">>> 开始打包...")
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)

    print(f"\n✓ 打包完成！exe 在 dist/{APP_NAME}.exe")


if __name__ == "__main__":
    build()
