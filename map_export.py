"""
地图记录导出模块。
从 map_log.json 读取 history，按顺序导出地图路径。
支持闭环检测：A→B→C→D→A 以 A 作为开头与结尾。
"""

import json
import os

MAP_LOG_PATH = "map_log.json"


def _load_logs():
    if not os.path.exists(MAP_LOG_PATH):
        return {"history": []}
    with open(MAP_LOG_PATH, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return {"history": []}


def build_sequence():
    """
    从 history 构建去重后的地图序列。
    每个 entry 展开为 [previous, current]，过滤 None，
    再去除连续重复的地图。
    返回 list[dict]：每个元素含 id, name, flag。
    """
    data = _load_logs()
    history = data.get("history", [])

    if not history:
        return []

    raw = []
    for entry in history:
        prev = entry.get("previous")
        curr = entry.get("current")
        if prev:
            raw.append(prev)
        if curr:
            raw.append(curr)

    # 连续相同去重
    deduped = []
    for m in raw:
        if not deduped or deduped[-1]["id"] != m["id"]:
            deduped.append(m)

    return deduped


def find_cycles():
    """
    检测序列中的闭环。
    返回 list[dict]：每个闭环包含 map_name, map_id, start_index, end_index, segment。
    """
    seq = build_sequence()
    seen = {}
    cycles = []

    for i, m in enumerate(seq):
        mid = m["id"]
        if mid in seen:
            start = seen[mid]
            cycles.append({
                "map_name": m["name"],
                "map_id": mid,
                "start_index": start,
                "end_index": i,
                "segment": seq[start:i + 1],
            })
        seen[mid] = i

    return cycles


# ==================== 导出格式 ====================

def export_arrow():
    """箭头格式：A → B → C → D → A"""
    seq = build_sequence()
    if not seq:
        return "(空)"

    names = [m["name"] for m in seq]
    return " → ".join(names)


def export_list():
    """逐行格式，每行一张图"""
    seq = build_sequence()
    if not seq:
        return "(空)"

    lines = []
    for i, m in enumerate(seq, 1):
        flag = f" [{m['flag']}]" if m.get("flag") else ""
        lines.append(f"{i}. {m['name']}{flag}")
    return "\n".join(lines)


def export_json(indent=2):
    """JSON 格式"""
    return json.dumps(build_sequence(), ensure_ascii=False, indent=indent)


def export_cycles():
    """
    带闭环标注的导出。
    无闭环：等同于 export_arrow。
    有闭环：闭环段用 A→...→A 标注，其余逐行。
    """
    seq = build_sequence()
    if not seq:
        return "(空)"

    cycles = find_cycles()
    if not cycles:
        return export_arrow()

    cycle_starts = {c["start_index"] for c in cycles}
    lines = []
    i = 0
    while i < len(seq):
        if i in cycle_starts:
            cycle = next(c for c in cycles if c["start_index"] == i)
            names = [m["name"] for m in cycle["segment"]]
            lines.append(f"【闭环 {len(names)} 张】{' → '.join(names)}")
            i = cycle["end_index"] + 1
        else:
            m = seq[i]
            flag = f" [{m['flag']}]" if m.get("flag") else ""
            lines.append(f"  {m['name']}{flag}")
            i += 1

    return "\n".join(lines)


# ==================== 文件导出 ====================

FORMATS = {
    "arrow":  ("箭头格式", export_arrow),
    "list":   ("逐行列表", export_list),
    "json":   ("JSON",      export_json),
    "cycles": ("闭环标注", export_cycles),
}


def export_to_file(filepath, fmt="arrow"):
    """导出到指定文件路径"""
    if fmt not in FORMATS:
        raise ValueError(f"不支持的格式: {fmt}，可选 {list(FORMATS.keys())}")

    _, func = FORMATS[fmt]
    content = func()

    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)

    return filepath


def export_to_clipboard(fmt="arrow"):
    """尝试复制到剪贴板（Windows / macOS），失败返回内容字符串"""
    if fmt not in FORMATS:
        raise ValueError(f"不支持的格式: {fmt}")

    _, func = FORMATS[fmt]
    content = func()

    try:
        import subprocess
        if os.name == "nt":
            subprocess.run("clip", input=content, text=True, shell=True)
        else:
            subprocess.run("pbcopy", input=content, text=True)
        return True
    except Exception:
        return content  # 返回内容，让调用方兜底


# ==================== 简要预览 ====================

def summary():
    """返回导出预览摘要"""
    seq = build_sequence()
    total = len(seq)

    if total == 0:
        return "暂无记录"

    cycles = find_cycles()
    cycle_info = ""
    if cycles:
        names = [c["map_name"] for c in cycles]
        cycle_info = f"，含 {len(cycles)} 个闭环（{'、'.join(names)}）"

    first = seq[0]["name"]
    last = seq[-1]["name"]

    return f"共 {total} 张地图{cycle_info}\n起: {first}\n止: {last}"
