"""
跑跑卡丁车地图记录器 - PyQt5 GUI
功能：开始/暂停记录、搜索地图查前后图
"""

import sys
import time
import threading
import numpy as np
import cv2
import mss
import pygetwindow as gw
from rapidocr import RapidOCR

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QLineEdit, QLabel, QGroupBox, QPlainTextEdit, QStatusBar,
    QMessageBox, QFileDialog,
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt5.QtGui import QFont

from map_matcher import load_maps, find_best_match
from map_logger import append_map, get_current, search, get_history_count, clear_logs
from map_export import export_to_file, summary, FORMATS

# ==================== 配置 ====================
WINDOW_TITLE = "Popkart Client"
OFFSET_X, OFFSET_Y = 1606, 842
CROP_WIDTH, CROP_HEIGHT = 290, 104
SCALE_FACTOR = 1
MIN_SCORE = 0.7
TARGET_CHANNEL = "g"
BLOCK_SIZE = 15
C_VALUE = 5
MATCH_THRESHOLD = 0.5
POLL_INTERVAL = 5  # 秒
# =============================================


# ==================== 信号桥（线程 → GUI） ====================

class MonitorSignals(QObject):
    """后台监控线程通过信号安全更新 GUI"""
    status_update = pyqtSignal(str)         # 状态栏文字
    map_switch = pyqtSignal(str, str)       # (上一张, 当前) 地图切换提示
    log_update = pyqtSignal(str)            # 日志追加到文本框
    history_count = pyqtSignal(int)


# ==================== 监控线程 ====================

class MapMonitor(threading.Thread):
    """后台线程：截图 → OCR → 匹配 → 写入日志"""

    def __init__(self, signals):
        super().__init__(daemon=True)
        self.signals = signals
        self.running = False
        self.paused = False
        self.ocr = None
        self.maps = None
        self.current_map = None

    def _get_game_window(self):
        windows = gw.getWindowsWithTitle(WINDOW_TITLE)
        if not windows:
            return None
        win = windows[0]
        if win.isMinimized:
            win.restore()
            time.sleep(0.2)
        return win

    def _preprocess(self, img, channel=None):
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
            interpolation=cv2.INTER_CUBIC,
        )
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(target)
        binary = cv2.adaptiveThreshold(
            enhanced, 255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, BLOCK_SIZE, C_VALUE,
        )
        kernel = np.ones((2, 2), np.uint8)
        binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
        return binary

    def _parse_ocr(self, result):
        texts = []
        if result is None:
            return texts
        if hasattr(result, "txts") and result.txts:
            for i, txt in enumerate(result.txts):
                score = result.scores[i] if (hasattr(result, "scores") and result.scores) else 1.0
                if score >= MIN_SCORE and str(txt).strip():
                    texts.append(str(txt))
        return texts

    def run(self):
        self.ocr = RapidOCR()
        self.maps = load_maps()
        self.running = True

        self.signals.status_update.emit("正在定位游戏窗口...")
        win = self._get_game_window()
        if not win:
            self.signals.status_update.emit(f"错误：未找到窗口 '{WINDOW_TITLE}'")
            self.running = False
            return

        self.signals.status_update.emit(f"已绑定: {win.title} | 就绪")
        self.signals.history_count.emit(get_history_count())

        with mss.MSS() as sct:
            while self.running:
                if self.paused:
                    time.sleep(0.5)
                    continue

                current_win = self._get_game_window()
                if not current_win:
                    self.signals.status_update.emit("窗口丢失，等待中...")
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

                processed = self._preprocess(img_np)
                result = self.ocr(processed)
                texts = self._parse_ocr(result)

                channel_used = TARGET_CHANNEL
                if not texts and TARGET_CHANNEL != "gray":
                    processed_gray = self._preprocess(img_np, channel="gray")
                    result_gray = self.ocr(processed_gray)
                    texts_gray = self._parse_ocr(result_gray)
                    if texts_gray:
                        texts = texts_gray
                        channel_used = "gray"

                if texts:
                    for raw_text in texts:
                        matched = find_best_match(raw_text, self.maps, threshold=MATCH_THRESHOLD)
                        if matched:
                            mid, mname = matched
                            source = f"[{channel_used}]" if channel_used != TARGET_CHANNEL else ""
                            log_line = f"{source} OCR: \"{raw_text}\" → {mid} : {mname}"
                            self.signals.log_update.emit(log_line)

                            new_map = {"id": mid, "name": mname}
                            # 从 maps 中取 flag
                            for m in self.maps:
                                if m["id"] == mid:
                                    new_map["flag"] = m.get("flag")
                                    break

                            if not self.current_map or new_map["id"] != self.current_map["id"]:
                                prev_name = self.current_map["name"] if self.current_map else "(无)"
                                prev_flag = f" [{self.current_map['flag']}]" if (self.current_map and self.current_map.get("flag")) else ""
                                curr_flag = f" [{new_map['flag']}]" if new_map.get("flag") else ""
                                self.signals.map_switch.emit(
                                    f"{prev_name}{prev_flag}",
                                    f"{new_map['name']}{curr_flag}",
                                )
                                append_map(new_map, previous_map=self.current_map)
                                self.current_map = new_map
                                self.signals.history_count.emit(get_history_count())
                else:
                    self.signals.log_update.emit("未识别到文字")

                time.sleep(POLL_INTERVAL)

    def stop(self):
        self.running = False

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False


# ==================== GUI 主窗口 ====================

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.monitor = None
        self.signals = MonitorSignals()
        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self):
        self.setWindowTitle("跑跑卡丁车 - 地图记录器")
        self.setMinimumSize(600, 500)

        # 字体
        font_default = QFont("Microsoft YaHei", 9)
        font_mono = QFont("Consolas", 9)
        self.setFont(font_default)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(10)

        # ---- 控制区 ----
        control_group = QGroupBox("控制")
        control_layout = QHBoxLayout(control_group)

        self.btn_toggle = QPushButton("开始记录")
        self.btn_toggle.setMinimumHeight(36)
        self.btn_toggle.setStyleSheet("QPushButton { font-weight: bold; }")
        self.btn_toggle.clicked.connect(self._on_toggle)

        self.btn_stop = QPushButton("停止记录")
        self.btn_stop.setMinimumHeight(36)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._on_stop)

        self.btn_clear = QPushButton("清除历史")
        self.btn_clear.setMinimumHeight(36)
        self.btn_clear.clicked.connect(self._on_clear)

        self.btn_export = QPushButton("导出")
        self.btn_export.setMinimumHeight(36)
        self.btn_export.clicked.connect(self._on_export)

        self.lbl_count = QLabel("记录数: 0")

        self.lbl_status = QLabel("就绪")
        self.lbl_status.setStyleSheet("color: gray;")

        control_layout.addWidget(self.btn_toggle)
        control_layout.addWidget(self.btn_stop)
        control_layout.addWidget(self.btn_clear)
        control_layout.addWidget(self.btn_export)
        control_layout.addWidget(self.lbl_status)
        control_layout.addStretch()
        control_layout.addWidget(self.lbl_count)
        layout.addWidget(control_group)

        # ---- 搜索区 ----
        search_group = QGroupBox("搜索地图")
        search_layout = QVBoxLayout(search_group)

        input_layout = QHBoxLayout()
        self.input_search = QLineEdit()
        self.input_search.setPlaceholderText("输入地图名称（支持部分匹配）...")
        self.input_search.returnPressed.connect(self._on_search)
        self.btn_search = QPushButton("搜索")
        self.btn_search.clicked.connect(self._on_search)
        input_layout.addWidget(self.input_search)
        input_layout.addWidget(self.btn_search)

        self.lbl_result = QLabel("")
        self.lbl_result.setWordWrap(True)
        self.lbl_result.setMinimumHeight(80)
        self.lbl_result.setStyleSheet("""
            QLabel {
                background: #f5f5f5;
                border: 1px solid #ddd;
                border-radius: 4px;
                padding: 8px;
            }
        """)

        search_layout.addLayout(input_layout)
        search_layout.addWidget(self.lbl_result)
        layout.addWidget(search_group)

        # ---- 日志区 ----
        log_group = QGroupBox("识别日志")
        log_layout = QVBoxLayout(log_group)
        self.text_log = QPlainTextEdit()
        self.text_log.setReadOnly(True)
        self.text_log.setFont(font_mono)
        self.text_log.setMaximumBlockCount(500)
        log_layout.addWidget(self.text_log)
        layout.addWidget(log_group)

        # 状态栏
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("就绪 - 按「开始记录」启动监控")

    def _connect_signals(self):
        self.signals.status_update.connect(self._on_status_update)
        self.signals.map_switch.connect(self._on_map_switch)
        self.signals.log_update.connect(self._on_log_update)
        self.signals.history_count.connect(self._on_history_count)

    # ---- 槽函数 ----

    def _on_toggle(self):
        if self.monitor is None or not self.monitor.running:
            # 启动（首次或停止后重新开始，previous 自然为空）
            self.monitor = MapMonitor(self.signals)
            self.monitor.start()
            self.btn_toggle.setText("暂停记录")
            self.btn_toggle.setStyleSheet("QPushButton { font-weight: bold; color: red; }")
            self.btn_stop.setEnabled(True)
            self.lbl_status.setText("运行中...")
            self.lbl_status.setStyleSheet("color: green;")
            self.status_bar.showMessage("监控运行中...")
        else:
            # 切换暂停/恢复
            if self.monitor.paused:
                self.monitor.resume()
                self.btn_toggle.setText("暂停记录")
                self.btn_toggle.setStyleSheet("QPushButton { font-weight: bold; color: red; }")
                self.lbl_status.setText("运行中...")
                self.lbl_status.setStyleSheet("color: green;")
                self.status_bar.showMessage("已恢复记录")
            else:
                self.monitor.pause()
                self.btn_toggle.setText("继续记录")
                self.btn_toggle.setStyleSheet("QPushButton { font-weight: bold; color: orange; }")
                self.lbl_status.setText("已暂停")
                self.lbl_status.setStyleSheet("color: orange;")
                self.status_bar.showMessage("已暂停记录")

    def _on_stop(self):
        """停止记录，下次启动 previous 为空"""
        if self.monitor and self.monitor.running:
            self.monitor.stop()
        self.monitor = None
        self.btn_toggle.setText("开始记录")
        self.btn_toggle.setStyleSheet("QPushButton { font-weight: bold; }")
        self.btn_stop.setEnabled(False)
        self.lbl_status.setText("已停止")
        self.lbl_status.setStyleSheet("color: gray;")
        self.status_bar.showMessage("已停止记录")

    def _on_clear(self):
        """清除所有历史记录"""
        reply = QMessageBox.question(
            self, "确认", "确定要清除所有历史记录吗？此操作不可恢复。",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            clear_logs()
            self.lbl_count.setText("记录数: 0")
            self.lbl_result.setText("")
            self.status_bar.showMessage("历史记录已清除")

    def _on_export(self):
        """导出地图历史到文件"""
        filepath, _ = QFileDialog.getSaveFileName(
            self, "导出地图记录", "map_export.txt",
            "文本文件 (*.txt);;JSON 文件 (*.json);;所有文件 (*)",
        )
        if not filepath:
            return

        # 根据后缀选格式
        if filepath.endswith(".json"):
            fmt = "json"
        else:
            fmt = "list"

        try:
            export_to_file(filepath, fmt)
            self.status_bar.showMessage(f"已导出到: {filepath}")
            QMessageBox.information(self, "导出成功", f"已保存到:{filepath}")
        except Exception as e:
            QMessageBox.warning(self, "导出失败", str(e))

    def _on_status_update(self, text):
        self.lbl_status.setText(text)
        self.status_bar.showMessage(text)

    def _on_map_switch(self, prev, curr):
        self.status_bar.showMessage(f"地图切换: {prev} → {curr}")
        self.lbl_count.setText(f"记录数: {get_history_count()}")

    def _on_log_update(self, text):
        self.text_log.appendPlainText(text)

    def _on_history_count(self, count):
        self.lbl_count.setText(f"记录数: {count}")

    def _on_search(self):
        query = self.input_search.text().strip()
        if not query:
            QMessageBox.information(self, "提示", "请输入地图名称")
            return

        try:
            prev_entry, match_entry, next_entry = search(query)
        except Exception as e:
            self.lbl_result.setText(f"搜索出错: {e}")
            self.status_bar.showMessage(f"搜索异常: {e}")
            return

        if match_entry is None:
            self.lbl_result.setText(f"未找到包含「{query}」的地图记录")
            return

        def _fmt(e):
            if e is None:
                return "(无)"
            f = f" [{e['flag']}]" if e.get("flag") else ""
            return f"{e['name']}{f}"

        lines = []
        lines.append(f"◀ 上一张: {_fmt(prev_entry)}")
        lines.append(f"▶ 匹配项: {_fmt(match_entry)}")
        lines.append(f"▶ 下一张: {_fmt(next_entry)}")
        self.lbl_result.setText("\n".join(lines))

    def closeEvent(self, event):
        if self.monitor and self.monitor.running:
            self.monitor.stop()
        event.accept()


# ==================== 入口 ====================

def main():
    # 迁移旧格式（如果存在）
    try:
        from map_logger import migrate_old_format
        migrate_old_format()
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
