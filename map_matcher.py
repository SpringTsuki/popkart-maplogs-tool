"""
地图名校验模块
加载 maps.json，用模糊匹配将 OCR 结果映射到正确的地图 ID 和名称。
"""

import json
import os
import sys
from difflib import SequenceMatcher


def load_maps(json_path="maps.json"):
    """加载地图名表，返回 maps 列表。兼容 PyInstaller 打包。"""
    # PyInstaller 打包后资源在 sys._MEIPASS
    if getattr(sys, "frozen", False):
        base = sys._MEIPASS
        json_path = os.path.join(base, os.path.basename(json_path))

    if not os.path.exists(json_path):
        raise FileNotFoundError(f"未找到地图文件: {json_path}")
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["maps"]


def similarity(a, b):
    """计算两个字符串的相似度 (0.0 ~ 1.0)"""
    return SequenceMatcher(None, a, b).ratio()


# OCR 可能把"反向"误识别到地图名前面的各种形态
_REVERSE_PREFIXES = ["反向", "[反向]", "[反]", "[反", "反", "rev", "R", "（反）", "(反)"]

# "反"的常见 OCR 误识别字符（如 反→饭、反→坂、反→返）
_REVERSE_MISTAKES = {"饭", "坂", "返", "贩", "板", "叛", "版", "扳", "畈", "仮", "仮"}


def _strip_reverse(ocr_clean):
    """
    检测并从 OCR 文本中去掉反向前缀。
    返回 (是否检测到反向, 去掉前缀后的文本)
    """
    for prefix in sorted(_REVERSE_PREFIXES, key=len, reverse=True):
        if ocr_clean.startswith(prefix):
            return True, ocr_clean[len(prefix):]
    return False, ocr_clean


def _looks_like_reverse_prefix(ocr_clean, name_clean):
    """
    检查 OCR 文本开头是否多出了形似"反"的误识别字符。
    例如 OCR 把"反龙行华夏龙之西湖"识别成了"饭陇行华夏龙之西湖"，
    name_clean = "龙行华夏龙之西湖"，多出来的"饭陇"中"饭"形似"反"。
    """
    if len(ocr_clean) <= len(name_clean):
        return False
    extra = ocr_clean[:len(ocr_clean) - len(name_clean)]
    for ch in extra:
        if ch in _REVERSE_MISTAKES:
            return True
    return False


def find_best_match(ocr_text, maps, threshold=0.5):
    """
    在 maps 列表中查找与 ocr_text 最匹配的地图。
    自动识别并处理"反向"前缀（含 OCR 误识别如 反→饭）。

    参数:
        ocr_text : str  - OCR 识别出的原始文本
        maps     : list - 地图列表，每项含 id, name
        threshold: float - 最低相似度阈值，低于此值视为无匹配

    返回:
        (id, name) 或 None
    """
    ocr_clean = ocr_text.replace(" ", "").strip()
    if not ocr_clean:
        return None

    # 第一层：检测已知反向前缀
    has_reverse, ocr_no_reverse = _strip_reverse(ocr_clean)

    best = None
    best_score = 0.0

    for m in maps:
        name_clean = m["name"].replace(" ", "")
        score = similarity(ocr_no_reverse, name_clean)

        if has_reverse and m.get("flag") == "反向":
            score += 0.05

        if score > best_score:
            best_score = score
            best = m

    if not best or best_score < threshold:
        return None

    # 第二层：补救 OCR 误识别（如"反"被识别成"饭"）
    # 如果匹配到的是非反向版，但存在同名反向版，且 OCR 文本开头有形似"反"的字符
    if not has_reverse and best.get("flag") != "反向":
        best_name_clean = best["name"].replace(" ", "")
        if _looks_like_reverse_prefix(ocr_clean, best_name_clean):
            # 查找同名反向版
            for m in maps:
                if m["name"] == best["name"] and m.get("flag") == "反向":
                    return m["id"], m["name"]

    return best["id"], best["name"]


# ============== 自测 ==============
if __name__ == "__main__":
    maps = load_maps()

    # # 模拟 OCR 常见错误
    # test_cases = [
    #     "矿山 曲折骨坡",       # 空格 + 错字
    #     "1森木 奇石",          # 数字干扰 + 错字
    #     "森林木桶",            # 缺空格
    #     "城镇高速工路",        # 错字
    #     "沙漠 旋转工地",       # 完全正确
    #     "完全不存在的图",      # 无匹配
    #     "冰河 企鹅岛",         # 完全正确
    #     # --- 反向场景 ---
    #     "反洛奇迪尔科内尔",        # "反" 黏在地图名前
    #     "[反]森林 发夹",           # [反] 前缀格式
    #     "反向矿山曲折滑坡",        # "反向" 完整前缀
    #     "R龙行华夏龙之遗迹",       # 英文 R 前缀
    #     # --- OCR 误识别反向 ---
    #     "饭陇行华夏龙之西湖",      # "反向" 被 OCR 误识别为 "饭陇"
    # ]
    #
    # print("=" * 50)
    # print("地图名校验测试")
    # print("=" * 50)
    #
    # for text in test_cases:
    #     result = find_best_match(text, maps, threshold=0.5)
    #     if result:
    #         mid, mname = result
    #         print(f"[匹配] OCR: \"{text}\"  →  {mid} : {mname}")
    #     else:
    #         print(f"[未匹配] OCR: \"{text}\"  →  无匹配结果")
