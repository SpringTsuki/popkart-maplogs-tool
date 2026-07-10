"""
地图记录管理：history 数组，每条是一组 {current, previous}。
搜索时匹配 current.name，返回该组的 previous 和下一组的 current。
"""

import json
import os
import threading


MAP_LOG_PATH = "map_log.json"
_lock = threading.Lock()


def _empty_log():
    return {"history": []}


def load_logs():
    if not os.path.exists(MAP_LOG_PATH):
        return _empty_log()
    with open(MAP_LOG_PATH, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            return _empty_log()
    if not isinstance(data, dict) or "history" not in data:
        return _empty_log()
    return data


def _save_logs(data):
    with open(MAP_LOG_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def append_map(map_info, previous_map=None):
    """
    追加一组 {current, previous} 到 history。
    """
    if map_info is None:
        return
    with _lock:
        data = load_logs()
        entry = {
            "current": {
                "id": map_info["id"],
                "name": map_info["name"],
                "flag": map_info.get("flag"),
            },
            "previous": previous_map,
        }
        # 去重：与最后一条 current 相同则跳过
        history = data["history"]
        if history:
            last = history[-1]
            if last["current"]["id"] == entry["current"]["id"]:
                return
        history.append(entry)
        _save_logs(data)


def get_current():
    data = load_logs()
    history = data.get("history", [])
    if history:
        return history[-1]["current"]
    return None


def search(query):
    """
    同时搜索 current.name 和 previous.name，返回 (prev_entry, match_entry, next_entry)。
    - 优先匹配 current.name（取最后一条），得到 prev_entry 和 match_entry
    - 同时匹配 previous.name（取最后一条），其所在条目的 current 作为 next_entry
    - 两者结合，解决同一地图既出现在 current 又出现在 previous 的情况
    """
    query = (query or "").strip()
    if not query:
        return None, None, None

    with _lock:
        data = load_logs()
        history = data.get("history", [])
        query_lower = query.lower()

        def _match_name(obj):
            """检查对象 name 是否模糊匹配 query"""
            if obj is None:
                return False
            return query_lower in (obj.get("name") or "").lower()

        # 1) 从 current 匹配（从后往前，取最后一条）
        match_idx = None
        for i in range(len(history) - 1, -1, -1):
            if _match_name(history[i].get("current")):
                match_idx = i
                break

        # 2) 从 previous 匹配（从后往前，取最后一条）
        prev_match_entry = None  # 命中 previous 的那条记录
        for i in range(len(history) - 1, -1, -1):
            if _match_name(history[i].get("previous")):
                prev_match_entry = history[i]
                break

        # 两者都没命中
        if match_idx is None and prev_match_entry is None:
            return None, None, None

        # 确定 match_entry 和 prev_entry
        if match_idx is not None:
            entry = history[match_idx]
            prev_entry = entry.get("previous")
            match_entry = entry.get("current")
        else:
            # 只在 previous 中命中：match_entry 就是那个 previous
            prev_entry = None
            match_entry = prev_match_entry.get("previous")

        # 确定 next_entry：优先用 previous 命中条目的 current
        if prev_match_entry is not None:
            next_entry = prev_match_entry.get("current")
        elif match_idx is not None and match_idx + 1 < len(history):
            next_entry = history[match_idx + 1].get("current")
        else:
            next_entry = None

        return prev_entry, match_entry, next_entry


def get_history_count():
    data = load_logs()
    return len(data.get("history", []))


def clear_logs():
    with _lock:
        _save_logs(_empty_log())
