import time
import json
import os
import mss
import numpy as np
import cv2
import keyboard
import pygetwindow as gw
from rapidocr import RapidOCR

from map_matcher import load_maps, find_best_match
from map_logger import append_map, get_current

# ==================== 配置区域 ====================
WINDOW_TITLE = "Popkart Client"
OFFSET_X, OFFSET_Y = 1606, 842
CROP_WIDTH, CROP_HEIGHT = 290, 104
SCALE_FACTOR = 1
MIN_SCORE = 0.7
TARGET_CHANNEL = "g"        # 首选通道：r/g/b/gray
BLOCK_SIZE = 15
C_VALUE = 5
DEBUG = False               # True 时保存预处理结果到 debug_preprocess.png
DEBUG_RAW = False           # True 时保存原始截图到 debug_raw.png
MATCH_THRESHOLD = 0.5
# ==================================================


def get_game_window():
    windows = gw.getWindowsWithTitle(WINDOW_TITLE)
    if not windows:
        return None
    win = windows[0]
    if win.isMinimized:
        win.restore()
        time.sleep(0.2)
    return win


def preprocess_image(img, channel=None):
    """
    图像预处理流水线。
    channel: "r"/"g"/"b" 提取单通道, "gray" 转灰度, None 使用 TARGET_CHANNEL。
    """
    if channel is None:
        channel = TARGET_CHANNEL

    if channel == "gray":
        target = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
    else:
        b, g, r, a = cv2.split(img)
        channel_map = {"r": r, "g": g, "b": b}
        target = channel_map.get(channel, g)

    h, w = target.shape
    target = cv2.resize(
        target,
        (w * SCALE_FACTOR, h * SCALE_FACTOR),
        interpolation=cv2.INTER_CUBIC
    )

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(target)

    binary = cv2.adaptiveThreshold(
        enhanced, 255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY, BLOCK_SIZE, C_VALUE
    )

    kernel = np.ones((2, 2), np.uint8)
    binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)

    if DEBUG:
        suffix = f"_{channel}" if channel != TARGET_CHANNEL else ""
        cv2.imwrite(f"debug_preprocess{suffix}.png", binary)

    return binary


def parse_ocr_result(result, min_score=MIN_SCORE):
    texts = []
    if result is None:
        return texts
    if hasattr(result, 'txts') and result.txts:
        for i, txt in enumerate(result.txts):
            score = result.scores[i] if (hasattr(result, 'scores') and result.scores) else 1.0
            if score >= min_score and str(txt).strip():
                texts.append(str(txt))
    return texts


# ==================== 地图记录 ====================

def _get_map_info(maps, map_id):
    """从 maps 列表中按 id 查找地图信息（含 flag）"""
    for m in maps:
        if m["id"] == map_id:
            return {"id": m["id"], "name": m["name"], "flag": m.get("flag")}
    return None


def main():
    ocr = RapidOCR()
    maps = load_maps()

    # 加载上次状态
    curr = get_current()
    current_map = {"id": curr["id"], "name": curr["name"], "flag": curr.get("flag")} if curr else None

    print("正在定位游戏窗口...")
    win = get_game_window()
    if not win:
        print(f"错误：未找到窗口 '{WINDOW_TITLE}'，请确保游戏已启动。")
        return

    print(f"已绑定窗口: {win.title}")
    print(f"窗口左上角坐标: ({win.left}, {win.top})")
    print(f"截图区域: 偏移({OFFSET_X},{OFFSET_Y}) 大小({CROP_WIDTH}x{CROP_HEIGHT})")
    print(f"放大倍数: {SCALE_FACTOR}x | 目标通道: {TARGET_CHANNEL} | 最低置信度: {MIN_SCORE}")
    if current_map:
        flag_str = f" [{current_map['flag']}]" if current_map.get("flag") else ""
        print(f"上次记录地图: {current_map['name']}{flag_str}")
    print("按 'q' 键停止程序。\n")

    with mss.MSS() as sct:
        while True:
            current_win = get_game_window()
            if not current_win:
                print("窗口丢失，等待 2 秒...")
                time.sleep(2)
                continue

            area = {
                "top": current_win.top + OFFSET_Y,
                "left": current_win.left + OFFSET_X,
                "width": CROP_WIDTH,
                "height": CROP_HEIGHT,
            }

            screenshot = sct.grab(area)
            img_np = np.array(screenshot)

            if DEBUG_RAW:
                cv2.imwrite("debug_raw.png", img_np)

            # 首选通道
            processed = preprocess_image(img_np)
            result = ocr(processed)
            texts = parse_ocr_result(result)

            # 灰度回退：首选通道无结果时自动尝试灰度
            channel_used = TARGET_CHANNEL
            if not texts and TARGET_CHANNEL != "gray":
                processed_gray = preprocess_image(img_np, channel="gray")
                result_gray = ocr(processed_gray)
                texts_gray = parse_ocr_result(result_gray)
                if texts_gray:
                    texts = texts_gray
                    channel_used = "gray"

            if texts:
                for raw_text in texts:
                    matched = find_best_match(raw_text, maps, threshold=MATCH_THRESHOLD)
                    if matched:
                        mid, mname = matched
                        source = f"[{channel_used}]" if channel_used != TARGET_CHANNEL else ""
                        print(f"{source}[匹配] OCR: \"{raw_text}\"  →  {mid} : {mname}")

                        # 检测地图切换，写入 JSON
                        new_map = _get_map_info(maps, mid)
                        if new_map and (not current_map or new_map["id"] != current_map["id"]):
                            previous_map = current_map
                            current_map = new_map
                            append_map(new_map, previous_map=previous_map)
                            prev_name = previous_map["name"] if previous_map else "(无)"
                            flag_str = f" [{current_map['flag']}]" if current_map.get("flag") else ""
                            print(f"  >> 地图切换: {prev_name} → {current_map['name']}{flag_str}")
                    else:
                        print(f"[未匹配] OCR: \"{raw_text}\"  →  无匹配结果")
            else:
                print("未识别到文字")

            if keyboard.is_pressed("q"):
                print("用户按下 q 键，程序退出。")
                break

            time.sleep(5)

    print("程序结束")


if __name__ == "__main__":
    main()
