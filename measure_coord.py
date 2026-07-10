import pyautogui
import pygetwindow as gw
import time

WINDOW_TITLE = "Popkart Client"


def get_window():
    windows = gw.getWindowsWithTitle(WINDOW_TITLE)
    if not windows:
        print(f"未找到窗口：{WINDOW_TITLE}")
        exit()
    return windows[0]


def get_mouse_pos(prompt):
    input(prompt)
    x, y = pyautogui.position()
    print(f"  坐标：({x}, {y})")
    return x, y


def main():
    print("正在获取窗口...")
    win = get_window()
    win.activate()
    time.sleep(0.5)

    print(f"窗口左上角屏幕坐标：({win.left}, {win.top})")
    print("\n请按以下步骤操作，每次按 Enter 后移动鼠标到指定位置。\n")

    # 记录窗口内文字区域的左上角（相对于窗口左上角，但我们直接用屏幕坐标，最后自动减窗口坐标）
    print("第1步：将鼠标移动到**文字区域的左上角**（游戏内你想识别的文字的第一个字的位置）")
    left_x, left_y = get_mouse_pos("然后按 Enter 键...")

    print("第2步：将鼠标移动到**文字区域的右下角**（你想识别的文字的最后一个字的下方）")
    right_x, right_y = get_mouse_pos("然后按 Enter 键...")

    # 计算偏移量和宽高
    offset_x = left_x - win.left
    offset_y = left_y - win.top
    width = right_x - left_x
    height = right_y - left_y

    print("\n========== 测量结果 ==========")
    print(f"窗口左上角: ({win.left}, {win.top})")
    print(f"偏移量: offset_x = {offset_x}, offset_y = {offset_y}")
    print(f"识别区域大小: width = {width}, height = {height}")
    print("\n你可以直接复制下面配置到主程序：")
    print(f"OFFSET_X = {offset_x}")
    print(f"OFFSET_Y = {offset_y}")
    print(f"CROP_WIDTH = {width}")
    print(f"CROP_HEIGHT = {height}")
    print("================================")


if __name__ == "__main__":
    main()
