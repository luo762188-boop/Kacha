# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - macOS Sequoia 系统设置风格后台控制中心 (v2.0.1)
彻底重塑后台操作界面：
- 经典苹果左右双栏布局（左侧毛玻璃感导航栏 + 右侧分组白底圆角卡片）
- 自绘原生 Apple Toggle 开关（#34C759 翡翠绿胶囊），彻底淘汰传统丑陋复选框
- 三大清晰分区：通用与快捷操作 / 快捷键与标注 / 画质与后台管理
"""

from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import (
    QUALITY_OPTIONS,
    SCALE_OPTIONS,
    AppConfig,
    ConfigManager,
    format_trigger_label,
)
from ui_styles import APP_QSS, apply_card_shadow, create_app_icon


WHEEL_ACTIONS = [
    ("switch_tool", "切换标注工具（画笔/图形/马赛克等）"),
    ("brush_size", "调节画笔粗细"),
    ("switch_color", "切换画笔颜色"),
]


class AppleToggleSwitch(QWidget):
    """自绘 macOS / iOS 风格平滑胶囊开关。"""

    toggled = pyqtSignal(bool)

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self._checked = checked
        self.setFixedSize(44, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, val: bool) -> None:
        self._checked = bool(val)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._checked = not self._checked
            self.update()
            self.toggled.emit(self._checked)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QColor("#34C759") if self._checked else QColor("#D1D1D6")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 12.0, 12.0)

        knob_x = 22.0 if self._checked else 2.0
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(knob_x, 2.0, 20.0, 20.0))
        p.end()


class TriggerRecorderButton(QPushButton):
    binding_changed = pyqtSignal(str)

    def __init__(self, initial_binding: str, parent=None):
        super().__init__(parent)
        self.current_binding = initial_binding
        self.recording = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_text()
        self.clicked.connect(self.start_recording)

    def _update_text(self) -> None:
        if self.recording:
            self.setText("请按下鼠标中键 / 侧键 或 快捷键...")
            self.setStyleSheet(
                "background-color: rgba(0, 113, 227, 0.10); color: #0071E3; "
                "border: 1.5px solid #0071E3; border-radius: 9px; padding: 6px 12px; font-weight: 600;"
            )
        else:
            self.setText(f"{format_trigger_label(self.current_binding)}")
            self.setStyleSheet(
                "background-color: #F2F2F7; color: #1D1D1F; border: none; "
                "border-radius: 9px; padding: 6px 14px; font-weight: 600;"
            )

    def start_recording(self) -> None:
        self.recording = True
        self.grabKeyboard()
        self.grabMouse()
        self._update_text()

    def _finish_recording(self, new_binding: str) -> None:
        self.recording = False
        self.releaseKeyboard()
        self.releaseMouse()
        if new_binding:
            self.current_binding = new_binding
            self.binding_changed.emit(new_binding)
        self._update_text()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self.recording:
            super().mousePressEvent(event)
            return
        btn = event.button()
        if btn == Qt.MouseButton.MiddleButton:
            self._finish_recording("mouse_middle")
        elif btn == Qt.MouseButton.BackButton:
            self._finish_recording("mouse_x1")
        elif btn == Qt.MouseButton.ForwardButton:
            self._finish_recording("mouse_x2")
        elif btn == Qt.MouseButton.RightButton:
            self._finish_recording("")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self.recording:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self._finish_recording("")
            return
        if key in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
            return

        parts = []
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("ctrl")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("shift")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("alt")

        if Qt.Key.Key_F1 <= key <= Qt.Key.Key_F12:
            parts.append(f"f{key - Qt.Key.Key_F1 + 1}")
        elif key == Qt.Key.Key_Print:
            parts.append("printscreen")
        else:
            ch = event.text().lower().strip()
            if ch and ch.isalnum():
                parts.append(ch)
            else:
                return

        self._finish_recording("+".join(parts))


def _make_group_card(rows: list[QWidget]) -> QFrame:
    """macOS Inset Grouped 风格白底圆角卡片，内部行间带极细分割线。"""
    card = QFrame()
    card.setStyleSheet(
        "QFrame { background-color: #FFFFFF; border: 1px solid rgba(0, 0, 0, 0.06); border-radius: 13px; }"
    )
    box = QVBoxLayout(card)
    box.setContentsMargins(16, 4, 16, 4)
    box.setSpacing(0)
    for idx, row in enumerate(rows):
        box.addWidget(row)
        if idx < len(rows) - 1:
            sep = QFrame()
            sep.setFixedHeight(1)
            sep.setStyleSheet("background-color: #F0F0F2; border: none;")
            box.addWidget(sep)
    return card


def _make_setting_row(title: str, subtitle: str, right_widget: QWidget) -> QWidget:
    w = QWidget()
    w.setStyleSheet("background: transparent; border: none;")
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 12, 0, 12)
    h.setSpacing(14)

    text_col = QVBoxLayout()
    text_col.setSpacing(2)
    t = QLabel(title)
    t.setStyleSheet("font-size: 13.5px; font-weight: 500; color: #1D1D1F; border: none;")
    text_col.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setWordWrap(True)
        s.setStyleSheet("font-size: 11.5px; color: #86868B; border: none;")
        text_col.addWidget(s)
    h.addLayout(text_col, 1)
    h.addWidget(right_widget, alignment=Qt.AlignmentFlag.AlignVCenter)
    return w


class SettingsDialog(QDialog):
    """macOS 系统设置双栏风格后台控制中心。"""

    settings_saved = pyqtSignal()
    request_capture = pyqtSignal()
    request_organize = pyqtSignal()
    request_open_folder = pyqtSignal()
    request_exit = pyqtSignal()

    def __init__(self, config_mgr: ConfigManager, parent=None):
        super().__init__(parent)
        self.config_mgr = config_mgr
        self.cfg: AppConfig = config_mgr.config
        self._drag_pos = None
        self.nav_buttons: list[QPushButton] = []

        self.setWindowTitle("卡擦 · 偏好设置")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(710, 500)
        self.setStyleSheet(APP_QSS)

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 16, 16, 16)

        shell = QFrame()
        shell.setObjectName("ShellFrame")
        shell.setStyleSheet(
            "QFrame#ShellFrame { background-color: #F5F5F7; border: 1px solid rgba(0, 0, 0, 0.10); border-radius: 18px; }"
        )
        apply_card_shadow(shell, blur=38, y_offset=12)
        outer.addWidget(shell)

        main_row = QHBoxLayout(shell)
        main_row.setContentsMargins(0, 0, 0, 0)
        main_row.setSpacing(0)

        # ============== 左侧苹果风导航栏 ============== #
        sidebar = QFrame()
        sidebar.setFixedWidth(198)
        sidebar.setStyleSheet(
            "QFrame { background-color: #ECECEF; border-top-left-radius: 18px; border-bottom-left-radius: 18px;"
            "border-right: 1px solid rgba(0, 0, 0, 0.07); }"
        )
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(16, 20, 16, 18)
        sb.setSpacing(6)

        # 品牌头
        brand = QHBoxLayout()
        brand.setSpacing(10)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(create_app_icon(64).pixmap(36, 36))
        icon_lbl.setStyleSheet("border: none; background: transparent;")
        brand.addWidget(icon_lbl)

        b_text = QVBoxLayout()
        b_text.setSpacing(1)
        b_name = QLabel("卡擦 Kacha")
        b_name.setStyleSheet("font-size: 14.5px; font-weight: 700; color: #1D1D1F; border: none; background: transparent;")
        b_status = QLabel("● 后台运行中")
        b_status.setStyleSheet("font-size: 11px; color: #248A3D; font-weight: 500; border: none; background: transparent;")
        b_text.addWidget(b_name)
        b_text.addWidget(b_status)
        brand.addLayout(b_text)
        brand.addStretch()
        sb.addLayout(brand)
        sb.addSpacing(18)

        # 导航项
        for idx, label in enumerate(("通用与快捷操作", "快捷键与标注", "画质与后台管理")):
            btn = QPushButton(label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, i=idx: self._switch_tab(i))
            sb.addWidget(btn)
            self.nav_buttons.append(btn)

        sb.addStretch()

        btn_quit = QPushButton("退出卡擦")
        btn_quit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_quit.setStyleSheet(
            "QPushButton { background: transparent; color: #FF3B30; border: 1px solid rgba(255,59,48,0.22);"
            "border-radius: 9px; padding: 7px 12px; font-size: 12.5px; font-weight: 500; }"
            "QPushButton:hover { background: rgba(255,59,48,0.08); }"
        )
        btn_quit.clicked.connect(self.request_exit.emit)
        sb.addWidget(btn_quit)
        main_row.addWidget(sidebar)

        # ============== 右侧内容面板 ============== #
        right_wrap = QWidget()
        right_wrap.setStyleSheet("background: transparent;")
        rv = QVBoxLayout(right_wrap)
        rv.setContentsMargins(24, 18, 24, 18)
        rv.setSpacing(14)

        # 顶栏：页面标题 + 隐藏至托盘按钮
        top_bar = QHBoxLayout()
        self.page_title = QLabel("通用与快捷操作")
        self.page_title.setStyleSheet("font-size: 18px; font-weight: 700; color: #1D1D1F;")
        top_bar.addWidget(self.page_title)
        top_bar.addStretch()

        btn_hide = QPushButton("隐藏至托盘")
        btn_hide.setObjectName("GhostButton")
        btn_hide.clicked.connect(self.hide)
        top_bar.addWidget(btn_hide)
        rv.addLayout(top_bar)

        # 分页容器
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_general_page())
        self.stack.addWidget(self._build_shortcut_page())
        self.stack.addWidget(self._build_quality_page())
        rv.addWidget(self.stack, 1)

        # 底部保存栏
        bottom_bar = QHBoxLayout()
        tip = QLabel("修改后点击保存立即生效")
        tip.setStyleSheet("font-size: 11.5px; color: #86868B;")
        bottom_bar.addWidget(tip)
        bottom_bar.addStretch()

        btn_save = QPushButton("保存并隐藏")
        btn_save.setObjectName("PrimaryButton")
        btn_save.clicked.connect(self._save_and_hide)
        bottom_bar.addWidget(btn_save)
        rv.addLayout(bottom_bar)

        main_row.addWidget(right_wrap, 1)
        self._switch_tab(0)

    def _switch_tab(self, index: int) -> None:
        titles = ["通用与快捷操作", "快捷键与标注", "画质与后台管理"]
        self.stack.setCurrentIndex(index)
        self.page_title.setText(titles[index])
        for i, btn in enumerate(self.nav_buttons):
            if i == index:
                btn.setStyleSheet(
                    "QPushButton { background-color: #0071E3; color: #FFFFFF; border: none; "
                    "border-radius: 9px; padding: 8px 12px; font-size: 13px; font-weight: 600; text-align: left; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: transparent; color: #1D1D1F; border: none; "
                    "border-radius: 9px; padding: 8px 12px; font-size: 13px; font-weight: 500; text-align: left; }"
                    "QPushButton:hover { background-color: rgba(0, 0, 0, 0.05); }"
                )

    def _build_general_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(14)

        # 快捷操作卡片
        quick_card = QFrame()
        quick_card.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border: 1px solid rgba(0, 0, 0, 0.06); border-radius: 13px; }"
        )
        qh = QHBoxLayout(quick_card)
        qh.setContentsMargins(14, 14, 14, 14)
        qh.setSpacing(10)

        btn_cap = QPushButton("立即截图")
        btn_cap.setObjectName("PrimaryButton")
        btn_cap.clicked.connect(self._on_capture_click)

        btn_org = QPushButton("整理今日截图")
        btn_org.clicked.connect(self.request_organize.emit)

        btn_dir = QPushButton("打开桌面目录")
        btn_dir.clicked.connect(self.request_open_folder.emit)

        qh.addWidget(btn_cap, 1)
        qh.addWidget(btn_org, 1)
        qh.addWidget(btn_dir, 1)
        v.addWidget(quick_card)

        # 保存路径卡片
        path_box = QWidget()
        path_box.setStyleSheet("background: transparent; border: none;")
        ph = QHBoxLayout(path_box)
        ph.setContentsMargins(0, 0, 0, 0)
        ph.setSpacing(8)
        self.path_edit = QLineEdit(str(self.cfg.resolved_save_root()))
        self.path_edit.setReadOnly(True)
        self.path_edit.setFixedWidth(210)
        btn_browse = QPushButton("更改")
        btn_browse.clicked.connect(self._choose_dir)
        ph.addWidget(self.path_edit)
        ph.addWidget(btn_browse)

        self.toggle_exit_ask = AppleToggleSwitch(self.cfg.ask_organize_on_exit)
        self.toggle_monitor = AppleToggleSwitch(self.cfg.monitor_activity)

        v.addWidget(
            _make_group_card([
                _make_setting_row("默认存储目录", "按日期与首图识别内容自动建文件夹", path_box),
                _make_setting_row("退出时整理今日截图", "关闭软件前弹出缩略图归类与去重提醒", self.toggle_exit_ask),
                _make_setting_row("全局高优先级监听", "在全屏或管理员窗口下保持极速响应", self.toggle_monitor),
            ])
        )
        v.addStretch()
        return page

    def _build_shortcut_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(14)

        self.recorder_btn = TriggerRecorderButton(self.cfg.bindings.capture_trigger)

        self.combo_w1 = QComboBox()
        self.combo_w1.setFixedWidth(215)
        for k, label in WHEEL_ACTIONS:
            self.combo_w1.addItem(label, k)
        self.combo_w1.setCurrentIndex(max(0, self.combo_w1.findData(self.cfg.bindings.wheel_primary_action)))

        self.combo_w2 = QComboBox()
        self.combo_w2.setFixedWidth(215)
        for k, label in WHEEL_ACTIONS:
            self.combo_w2.addItem(label, k)
        self.combo_w2.setCurrentIndex(max(0, self.combo_w2.findData(self.cfg.bindings.wheel_secondary_action)))

        self.toggle_corner = AppleToggleSwitch(self.cfg.dock_corner_annotator)

        v.addWidget(
            _make_group_card([
                _make_setting_row("触发截图按键", "点击右侧按钮可直接录制鼠标按键或快捷键", self.recorder_btn),
                _make_setting_row("主滚轮（标注模式）", "滚动切换工具、颜色或粗细", self.combo_w1),
                _make_setting_row("副滚轮 / Shift+滚轮", "双滚轮协同快速微调参数", self.combo_w2),
                _make_setting_row("右下角悬浮标注模式", "截完图自动缩小到右下角继续标记，不遮挡主页面", self.toggle_corner),
            ])
        )
        v.addStretch()
        return page

    def _build_quality_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(14)

        self.combo_quality = QComboBox()
        self.combo_quality.setFixedWidth(220)
        for k, label in QUALITY_OPTIONS:
            self.combo_quality.addItem(label, k)
        self.combo_quality.setCurrentIndex(max(0, self.combo_quality.findData(self.cfg.image_quality)))

        self.combo_scale = QComboBox()
        self.combo_scale.setFixedWidth(220)
        for val, label in SCALE_OPTIONS:
            self.combo_scale.addItem(label, val)
        self.combo_scale.setCurrentIndex(max(0, self.combo_scale.findData(float(self.cfg.capture_scale))))

        self.toggle_idle = AppleToggleSwitch(self.cfg.idle_reminder_enabled)
        self.spin_idle = QSpinBox()
        self.spin_idle.setRange(10, 720)
        self.spin_idle.setSuffix(" 分钟")
        self.spin_idle.setValue(int(self.cfg.idle_reminder_minutes))
        self.spin_idle.setFixedWidth(104)

        v.addWidget(
            _make_group_card([
                _make_setting_row("截图保存画质", "推荐使用无损原画 PNG 保持文字极致锐利", self.combo_quality),
                _make_setting_row("输出清晰度倍率", "可提升 1080P 屏幕标注细节清晰度", self.combo_scale),
                _make_setting_row("闲置超时自动提醒", "长时间未截图自动询问是否继续运行", self.toggle_idle),
                _make_setting_row("闲置提醒时长", "默认 120 分钟（2 小时），暂不使用将进入退出流程", self.spin_idle),
            ])
        )
        v.addStretch()
        return page

    def _on_capture_click(self) -> None:
        self.hide()
        self.request_capture.emit()

    def _choose_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "选择截图保存根目录", str(self.cfg.resolved_save_root()))
        if chosen:
            self.path_edit.setText(chosen)

    def _save_and_hide(self) -> None:
        self.cfg.bindings.capture_trigger = self.recorder_btn.current_binding
        self.cfg.bindings.wheel_primary_action = self.combo_w1.currentData()
        self.cfg.bindings.wheel_secondary_action = self.combo_w2.currentData()
        self.cfg.image_quality = self.combo_quality.currentData()
        self.cfg.capture_scale = float(self.combo_scale.currentData())
        self.cfg.save_root = self.path_edit.text().strip()
        self.cfg.dock_corner_annotator = self.toggle_corner.isChecked()
        self.cfg.idle_reminder_enabled = self.toggle_idle.isChecked()
        self.cfg.idle_reminder_minutes = int(self.spin_idle.value())
        self.cfg.monitor_activity = self.toggle_monitor.isChecked()
        self.cfg.ask_organize_on_exit = self.toggle_exit_ask.isChecked()
        self.config_mgr.save(self.cfg)
        self.settings_saved.emit()
        self.hide()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._drag_pos = None
