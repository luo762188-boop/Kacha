# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - Apple 风格一键部署向导（自适应高分屏布局 + 实时日志报错 + 国内镜像加速）
修复：
1. 强制使用 python.exe（而非 pythonw.exe）执行子进程，彻底杜绝「一直在准备中」静默卡死
2. 内置国内清华镜像源加速选项，大幅缩短下载耗时，任何报错直接展示在界面并自动展开日志
3. 采用自适应内容高度与底栏优先布局，100%/125%/150%/200% DPI 缩放下按钮绝不裁切错位
"""

from __future__ import annotations

import os
import queue
import shutil
import string
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog


APP_DIR = Path(__file__).resolve().parent
CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
TSINGHUA_PYPI = "https://pypi.tuna.tsinghua.edu.cn/simple"


def enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def resolve_console_python() -> str:
    """将 pythonw.exe 映射为同目录 python.exe，确保 venv/pip 输出正常且不静默卡住。"""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        sibling = exe.with_name("python.exe")
        if sibling.exists():
            return str(sibling)
    found = shutil.which("python") or shutil.which("py")
    return found or sys.executable


def list_available_drives() -> list[tuple[str, float]]:
    drives: list[tuple[str, float]] = []
    if sys.platform == "win32":
        for letter in string.ascii_uppercase:
            root = f"{letter}:\\"
            if os.path.exists(root):
                try:
                    usage = shutil.disk_usage(root)
                    drives.append((root, round(usage.free / (1024 ** 3), 1)))
                except Exception:
                    pass
    else:
        usage = shutil.disk_usage("/")
        drives.append(("/", round(usage.free / (1024 ** 3), 1)))
    return drives



def find_inno_setup_compiler() -> Path | None:
    if sys.platform != "win32":
        return None
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe",
    ]
    for p in candidates:
        if p.exists():
            return p
    found = shutil.which("ISCC")
    return Path(found) if found else None

def create_windows_desktop_shortcut(target_exe: Path, icon_file: Path) -> None:
    if sys.platform != "win32":
        return
    ps_script = (
        '$ws = New-Object -ComObject WScript.Shell; '
        '$desktop = [Environment]::GetFolderPath("Desktop"); '
        '$sc = $ws.CreateShortcut((Join-Path $desktop "Kacha.lnk")); '
        f'$sc.TargetPath = "{target_exe}"; '
        f'$sc.WorkingDirectory = "{target_exe.parent}"; '
        f'$sc.IconLocation = "{icon_file if icon_file.exists() else target_exe}"; '
        '$sc.Save()'
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            stdin=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
            timeout=15,
            check=False,
        )
    except Exception:
        pass


class RoundedProgressBar(tk.Canvas):
    def __init__(self, master, height=10, bg_color="#FFFFFF", track_color="#E5E5EA", fill_color="#0071E3"):
        super().__init__(master, height=height, bg=bg_color, highlightthickness=0)
        self._h = height
        self._track_color = track_color
        self._fill_color = fill_color
        self._value = 0.0
        self._target = 0.0
        self.bind("<Configure>", lambda _e: self._draw())

    def set_color(self, fill_color: str) -> None:
        self._fill_color = fill_color
        self._draw()

    def set_target(self, pct: float) -> None:
        self._target = max(0.0, min(100.0, float(pct)))

    def tick(self) -> None:
        diff = self._target - self._value
        if abs(diff) > 0.15:
            self._value += diff * 0.2
            self._draw()
        elif self._value != self._target:
            self._value = self._target
            self._draw()

    def _round_rect(self, x1, y1, x2, y2, r, **kwargs):
        r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
        if x2 - x1 <= 1:
            return
        pts = [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]
        self.create_polygon(pts, smooth=True, **kwargs)

    def _draw(self) -> None:
        self.delete("all")
        w = max(200, self.winfo_width())
        r = self._h / 2
        self._round_rect(0, 0, w, self._h, r, fill=self._track_color, outline="")
        fill_w = max(self._h if self._value > 0 else 0, w * (self._value / 100.0))
        if fill_w > 0:
            self._round_rect(0, 0, fill_w, self._h, r, fill=self._fill_color, outline="")


class DeployWizardApp:
    STEPS = [
        "准备独立运行环境 (.venv)",
        "安装界面组件与轻量离线识别引擎",
        "编译带苹果风图标的单文件程序",
        "部署至目标磁盘并生成快捷方式",
    ]

    def __init__(self) -> None:
        enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.title("卡擦 Kacha · 一键部署")
        self.root.configure(bg="#FFFFFF")
        self.root.resizable(True, True)

        self.font = "Microsoft YaHei UI" if sys.platform == "win32" else "Sans"

        ico_path = APP_DIR / "kacha.ico"
        if sys.platform == "win32" and ico_path.exists():
            try:
                self.root.iconbitmap(str(ico_path))
            except Exception:
                pass

        self.drives = list_available_drives()
        default_drive = next(
            (d for d, _ in self.drives if not d.upper().startswith("C")),
            self.drives[0][0] if self.drives else "C:\\",
        )
        self.target_dir_var = tk.StringVar(value=str(Path(default_drive) / "Kacha"))
        self.use_mirror_var = tk.BooleanVar(value=True)
        self.create_shortcut_var = tk.BooleanVar(value=True)
        self.clean_cache_var = tk.BooleanVar(value=True)

        self.icon_photo = None
        icon_file = APP_DIR / "kacha_icon_64.png"
        if icon_file.exists():
            try:
                self.icon_photo = tk.PhotoImage(file=str(icon_file))
            except Exception:
                pass

        self.drive_buttons: dict[str, tk.Button] = {}
        self.msg_queue: queue.Queue = queue.Queue()
        self.step_labels: list[tk.Label] = []
        self.log_visible = False
        self.is_running = False
        self.cancelled = False
        self.start_ts = 0.0
        self.current_proc: subprocess.Popen | None = None
        self.final_exe: Path | None = None

        self.container = tk.Frame(self.root, bg="#FFFFFF", padx=28, pady=24)
        self.container.pack(fill="both", expand=True)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._render_setup_stage()

    def _fit_window(self, min_w: int = 560, extra_h: int = 12) -> None:
        """根据实际 DPI 与内容动态适配窗口尺寸并居中，绝不裁切按钮。"""
        self.root.update_idletasks()
        w = max(min_w, self.root.winfo_reqwidth() + 8)
        h = self.root.winfo_reqheight() + extra_h
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        h = min(h, sh - 80)
        x = max(20, (sw - w) // 2)
        y = max(30, (sh - h) // 2 - 20)
        self.root.minsize(min_w, min(h, 420))
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def _clear_container(self) -> None:
        for w in self.container.winfo_children():
            w.destroy()

    def _render_header(self, parent: tk.Frame, title: str, subtitle: str) -> tuple[tk.Label, tk.Label]:
        header = tk.Frame(parent, bg="#FFFFFF")
        header.pack(fill="x", pady=(0, 18))
        if self.icon_photo is not None:
            tk.Label(header, image=self.icon_photo, bg="#FFFFFF").pack(side="left", padx=(0, 14))
        col = tk.Frame(header, bg="#FFFFFF")
        col.pack(side="left", fill="x", expand=True)
        t_lbl = tk.Label(col, text=title, font=(self.font, 14, "bold"), fg="#1D1D1F", bg="#FFFFFF", anchor="w")
        t_lbl.pack(fill="x")
        s_lbl = tk.Label(
            col, text=subtitle, font=(self.font, 9), fg="#86868B", bg="#FFFFFF", anchor="w", wraplength=420, justify="left"
        )
        s_lbl.pack(fill="x", pady=(3, 0))
        return t_lbl, s_lbl

    # ---------------- 阶段 1：选择安装磁盘与选项 ---------------- #

    def _render_setup_stage(self) -> None:
        self._clear_container()

        # 先固定底部操作栏，保证任何缩放比例下“开始一键部署”按钮始终完整可见
        footer = tk.Frame(self.container, bg="#FFFFFF")
        footer.pack(side="bottom", fill="x", pady=(16, 0))

        tk.Frame(footer, bg="#E5E5EA", height=1).pack(fill="x", pady=(0, 14))

        btn_row = tk.Frame(footer, bg="#FFFFFF")
        btn_row.pack(fill="x")

        tk.Button(
            btn_row,
            text="退出",
            font=(self.font, 9),
            fg="#86868B",
            bg="#F2F2F7",
            activebackground="#E5E5EA",
            relief="flat",
            bd=0,
            padx=18,
            pady=9,
            cursor="hand2",
            command=self._on_close,
        ).pack(side="left")

        tk.Button(
            btn_row,
            text="开始一键部署",
            font=(self.font, 10, "bold"),
            fg="#FFFFFF",
            bg="#0071E3",
            activebackground="#0077ED",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=26,
            pady=9,
            cursor="hand2",
            command=self._start_deploy,
        ).pack(side="right")

        # 主体内容区
        body = tk.Frame(self.container, bg="#FFFFFF")
        body.pack(side="top", fill="both", expand=True)

        self._render_header(body, "部署「卡擦」到您的电脑", "选择安装磁盘与目标目录，一键构建独立可执行程序")

        tk.Label(body, text="选择安装磁盘", font=(self.font, 9, "bold"), fg="#515154", bg="#FFFFFF", anchor="w").pack(
            fill="x", pady=(0, 8)
        )

        drive_row = tk.Frame(body, bg="#FFFFFF")
        drive_row.pack(fill="x", pady=(0, 14))

        self.drive_buttons.clear()
        for drive_root, free_gb in self.drives[:4]:
            letter = drive_root.rstrip("\\")
            btn = tk.Button(
                drive_row,
                text=f"{letter}\n可用 {free_gb} GB",
                font=(self.font, 9),
                relief="flat",
                bd=0,
                padx=10,
                pady=8,
                cursor="hand2",
                command=lambda d=drive_root: self._select_drive(d),
            )
            btn.pack(side="left", padx=(0, 8), fill="x", expand=True)
            self.drive_buttons[drive_root] = btn
        self._refresh_drive_pills()

        tk.Label(body, text="部署目录", font=(self.font, 9, "bold"), fg="#515154", bg="#FFFFFF", anchor="w").pack(
            fill="x", pady=(0, 6)
        )

        path_row = tk.Frame(body, bg="#FFFFFF")
        path_row.pack(fill="x", pady=(0, 14))

        tk.Entry(
            path_row,
            textvariable=self.target_dir_var,
            font=(self.font, 10),
            fg="#1D1D1F",
            bg="#F5F5F7",
            relief="flat",
            highlightthickness=1,
            highlightbackground="#D2D2D7",
            highlightcolor="#0071E3",
        ).pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))

        tk.Button(
            path_row,
            text="浏览...",
            font=(self.font, 9),
            fg="#1D1D1F",
            bg="#F2F2F7",
            activebackground="#E5E5EA",
            relief="flat",
            bd=0,
            padx=14,
            pady=6,
            cursor="hand2",
            command=self._browse_dir,
        ).pack(side="right")

        opts = tk.Frame(body, bg="#F5F5F7", padx=14, pady=10)
        opts.pack(fill="x")

        for text, var in (
            ("使用清华镜像源加速下载依赖（推荐，避免网络超时）", self.use_mirror_var),
            ("在桌面创建「卡擦」快捷方式", self.create_shortcut_var),
            ("部署完成后自动清理临时编译缓存", self.clean_cache_var),
        ):
            tk.Checkbutton(
                opts,
                text=text,
                variable=var,
                font=(self.font, 9),
                fg="#1D1D1F",
                bg="#F5F5F7",
                activebackground="#F5F5F7",
                selectcolor="#FFFFFF",
                anchor="w",
            ).pack(fill="x", pady=2)

        self._fit_window(min_w=560)

    def _select_drive(self, drive_root: str) -> None:
        self.target_dir_var.set(str(Path(drive_root) / "Kacha"))
        self._refresh_drive_pills()

    def _refresh_drive_pills(self) -> None:
        cur = self.target_dir_var.get().upper()
        for drive_root, btn in self.drive_buttons.items():
            selected = cur.startswith(drive_root.upper())
            if selected:
                btn.configure(bg="#EBF4FF", fg="#0071E3", highlightbackground="#0071E3", highlightthickness=1)
            else:
                btn.configure(bg="#F5F5F7", fg="#1D1D1F", highlightbackground="#E5E5EA", highlightthickness=1)

    def _browse_dir(self) -> None:
        chosen = filedialog.askdirectory(title="选择卡擦部署目录", initialdir=self.target_dir_var.get())
        if chosen:
            self.target_dir_var.set(chosen)
            self._refresh_drive_pills()

    # ---------------- 阶段 2：平滑进度条与实时错误反馈 ---------------- #

    def _start_deploy(self) -> None:
        target_str = self.target_dir_var.get().strip()
        if not target_str:
            return
        self.target_dir = Path(target_str)
        self.final_exe = self.target_dir / "Kacha.exe"
        self.is_running = True
        self.cancelled = False
        self.log_visible = False
        self.start_ts = time.time()

        self._clear_container()

        footer = tk.Frame(self.container, bg="#FFFFFF")
        footer.pack(side="bottom", fill="x", pady=(14, 0))

        self.btn_log = tk.Button(
            footer,
            text="查看实时日志",
            font=(self.font, 9),
            fg="#515154",
            bg="#F2F2F7",
            activebackground="#E5E5EA",
            relief="flat",
            bd=0,
            padx=14,
            pady=7,
            cursor="hand2",
            command=self._toggle_log,
        )
        self.btn_log.pack(side="left")

        self.right_btns = tk.Frame(footer, bg="#FFFFFF")
        self.right_btns.pack(side="right")

        self.btn_cancel = tk.Button(
            self.right_btns,
            text="取消",
            font=(self.font, 9),
            fg="#515154",
            bg="#F2F2F7",
            activebackground="#E5E5EA",
            relief="flat",
            bd=0,
            padx=18,
            pady=7,
            cursor="hand2",
            command=self._on_close,
        )
        self.btn_cancel.pack(side="right")

        body = tk.Frame(self.container, bg="#FFFFFF")
        body.pack(side="top", fill="both", expand=True)

        self.title_lbl, self.sub_lbl = self._render_header(
            body, "正在部署「卡擦」", f"目标目录：{self.target_dir}"
        )

        prog_header = tk.Frame(body, bg="#FFFFFF")
        prog_header.pack(fill="x", pady=(0, 6))

        self.stage_lbl = tk.Label(
            prog_header, text="正在启动构建流程...", font=(self.font, 9, "bold"), fg="#0071E3", bg="#FFFFFF", anchor="w"
        )
        self.stage_lbl.pack(side="left", fill="x", expand=True)

        self.pct_lbl = tk.Label(
            prog_header, text="0% · 0s", font=(self.font, 9, "bold"), fg="#1D1D1F", bg="#FFFFFF", anchor="e"
        )
        self.pct_lbl.pack(side="right")

        self.progress = RoundedProgressBar(body, height=10)
        self.progress.pack(fill="x", pady=(0, 14))

        # 错误提示卡片（默认隐藏，出错时直接醒目展示原因）
        self.error_box = tk.Frame(body, bg="#FFF2F2", highlightbackground="#FFCCC7", highlightthickness=1, padx=12, pady=10)
        self.error_lbl = tk.Label(
            self.error_box,
            text="",
            font=(self.font, 9),
            fg="#CF1322",
            bg="#FFF2F2",
            anchor="w",
            justify="left",
            wraplength=480,
        )
        self.error_lbl.pack(fill="x")

        steps_card = tk.Frame(body, bg="#F5F5F7", padx=16, pady=12)
        steps_card.pack(fill="x", pady=(0, 8))

        self.step_labels = []
        for text in self.STEPS:
            lbl = tk.Label(
                steps_card, text=f"○  {text}", font=(self.font, 9), fg="#86868B", bg="#F5F5F7", anchor="w"
            )
            lbl.pack(fill="x", pady=3)
            self.step_labels.append(lbl)

        self.log_frame = tk.Frame(body, bg="#1C1C1E", padx=10, pady=8)
        self.log_text = tk.Text(
            self.log_frame,
            height=9,
            bg="#1C1C1E",
            fg="#D1D1D6",
            font=("Consolas", 8),
            relief="flat",
            bd=0,
            state="disabled",
            wrap="word",
        )
        self.log_text.pack(fill="both", expand=True)

        self._fit_window(min_w=560)
        self._last_pct = 0.0
        threading.Thread(target=self._run_build_pipeline, daemon=True).start()
        self._poll_loop()

    def _toggle_log(self) -> None:
        self.log_visible = not self.log_visible
        if self.log_visible:
            self.log_frame.pack(fill="both", expand=True, pady=(8, 0))
            self.btn_log.configure(text="收起实时日志")
        else:
            self.log_frame.pack_forget()
            self.btn_log.configure(text="查看实时日志")
        self._fit_window(min_w=560)

    def _append_log(self, line: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", line.rstrip() + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _set_step_state(self, active_idx: int, failed: bool = False) -> None:
        for i, lbl in enumerate(self.step_labels):
            text = self.STEPS[i]
            if i < active_idx:
                lbl.configure(text=f"✓  {text}", fg="#248A3D")
            elif i == active_idx:
                if failed:
                    lbl.configure(text=f"×  {text}", fg="#FF3B30")
                else:
                    lbl.configure(text=f"●  {text}", fg="#0071E3")
            else:
                lbl.configure(text=f"○  {text}", fg="#86868B")

    def _run_cmd(self, cmd: list[str], start_pct: float, end_pct: float, step_hint: str) -> tuple[int, str]:
        self.msg_queue.put(("log", f"> {' '.join(cmd)}"))
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
        # 兼容 Anaconda/Miniconda：将宿主 Python 的 Library\bin 加入 PATH，防止 venv 内 SSL 失败导致 pip 找不到包
        host_base = Path(resolve_console_python()).resolve().parent
        extra_bins = [str(host_base / "Library" / "bin"), str(host_base / "DLLs"), str(host_base)]
        existing_path = env.get("PATH", "")
        env["PATH"] = os.pathsep.join([p for p in extra_bins if Path(p).exists()] + [existing_path])

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(APP_DIR),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception as exc:
            err = f"无法启动命令 {cmd[0]}：{exc}"
            self.msg_queue.put(("log", err))
            return -1, err

        self.current_proc = proc
        cur = start_pct
        step_inc = max(0.3, (end_pct - start_pct) / 40.0)
        recent_lines: list[str] = []

        assert proc.stdout is not None
        for raw_line in proc.stdout:
            if self.cancelled:
                proc.terminate()
                return -1, "用户已取消"
            line = raw_line.strip()
            if line:
                recent_lines.append(line)
                recent_lines = recent_lines[-12:]
                self.msg_queue.put(("log", line))
                cur = min(end_pct - 0.5, cur + step_inc)
                short = line[:42] + ("..." if len(line) > 42 else "")
                self.msg_queue.put(("progress", cur, f"{step_hint} · {short}"))

        rc = proc.wait()
        self.current_proc = None
        if rc == 0:
            self.msg_queue.put(("progress", end_pct, f"{step_hint}完成"))
            return 0, ""
        tail = "\n".join(recent_lines[-5:]) if recent_lines else f"进程退出码：{rc}"
        return rc, tail

    def _run_build_pipeline(self) -> None:
        try:
            host_python = resolve_console_python()
            self.msg_queue.put(("log", f"使用 Python 解释器：{host_python}"))
            self.target_dir.mkdir(parents=True, exist_ok=True)

            venv_dir = APP_DIR / ".venv"
            venv_python = venv_dir / "Scripts" / "python.exe"
            venv_pyinstaller = venv_dir / "Scripts" / "pyinstaller.exe"

            # Step 1: 创建 venv
            self.msg_queue.put(("step", 0))
            self.msg_queue.put(("progress", 5, "正在创建独立运行环境..."))
            if not venv_python.exists():
                rc, err = self._run_cmd([host_python, "-m", "venv", str(venv_dir)], 5, 18, "创建环境")
                if rc != 0:
                    self.msg_queue.put(("error", 0, f"创建运行环境失败：\n{err}"))
                    return
            else:
                self.msg_queue.put(("log", "检测到已有 .venv，直接复用。"))
                self.msg_queue.put(("progress", 18, "已复用现有环境"))

            # 记录当前 Python 版本信息，方便排查版本兼容性
            import platform
            py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
            py_bits = platform.architecture()[0]
            self.msg_queue.put(("log", f"当前 Python 版本：{py_ver} ({py_bits})"))
            if sys.version_info < (3, 8):
                self.msg_queue.put(("error", 0, f"当前 Python 版本过低 ({py_ver})，PyQt6 需要 Python 3.8 及以上（推荐 3.10 或 3.11）。"))
                return

            # Step 2: 极速安装依赖（使用 --prefer-binary 跳过源码编译，不重复升级 pip）
            self.msg_queue.put(("step", 1))
            self.msg_queue.put(("progress", 22, "正在极速安装界面组件与轻量识别引擎..."))
            mirrors = [
                ("清华源", TSINGHUA_PYPI, "pypi.tuna.tsinghua.edu.cn"),
                ("阿里云源", "https://mirrors.aliyun.com/pypi/simple/", "mirrors.aliyun.com"),
                ("官方源", "https://pypi.org/simple", "pypi.org"),
            ] if self.use_mirror_var.get() else [("官方源", "https://pypi.org/simple", "pypi.org")]

            rc, err = -1, ""
            for m_name, m_url, m_host in mirrors:
                self.msg_queue.put(("log", f"尝试使用 {m_name} 极速安装预编译包..."))
                pip_cmd = [
                    str(venv_python), "-m", "pip", "install",
                    "--prefer-binary", "--progress-bar", "off",
                    "-r", str(APP_DIR / "requirements.txt"),
                    "-i", m_url, "--trusted-host", m_host,
                ]
                rc, err = self._run_cmd(pip_cmd, 22, 64, f"安装依赖({m_name})")
                if rc == 0:
                    break
                self.msg_queue.put(("log", f"{m_name} 安装失败，自动切换下一个源重试..."))

            if rc != 0:
                hint = ""
                if "PyQt6" in err:
                    hint = f"\n提示：检测到当前 Python 为 {py_ver} ({py_bits})，若为 32 位或过旧/过新版本，建议使用 64 位 Python 3.10 或 3.11。"
                self.msg_queue.put(("error", 1, f"依赖安装失败：{hint}\n{err}"))
                return

            # Step 3: PyInstaller 编译
            self.msg_queue.put(("step", 2))
            self.msg_queue.put(("progress", 68, "正在编译生成带专属封面的单文件 EXE..."))
            pyi_cmd = [
                str(venv_pyinstaller) if venv_pyinstaller.exists() else str(venv_python),
            ]
            if not venv_pyinstaller.exists():
                pyi_cmd += ["-m", "PyInstaller"]
            pyi_cmd += ["--clean", "--noconfirm", "--distpath", str(self.target_dir), str(APP_DIR / "Kacha.spec")]

            rc, err = self._run_cmd(pyi_cmd, 68, 93, "编译打包")
            if rc != 0:
                self.msg_queue.put(("error", 2, f"编译打包失败：\n{err}"))
                return

            # Step 4: 收尾与快捷方式
            self.msg_queue.put(("step", 3))
            self.msg_queue.put(("progress", 96, "正在完成部署与桌面快捷方式..."))
            assert self.final_exe is not None
            if not self.final_exe.exists():
                self.msg_queue.put(("error", 3, f"编译完成但未找到 {self.final_exe}，请检查杀毒软件是否拦截。"))
                return

            icon_dst = self.target_dir / "kacha.ico"
            if (APP_DIR / "kacha.ico").exists():
                shutil.copy2(APP_DIR / "kacha.ico", icon_dst)

            if self.create_shortcut_var.get():
                create_windows_desktop_shortcut(self.final_exe, icon_dst)

            if self.clean_cache_var.get():
                shutil.rmtree(APP_DIR / "build", ignore_errors=True)

            # 若本机装有 Inno Setup 6，顺带编译官方单文件安装程序 Kacha_Setup_v2.0.0.exe
            iscc = find_inno_setup_compiler()
            iss_file = APP_DIR / "Kacha_Setup.iss"
            if iscc and iss_file.exists():
                self.msg_queue.put(("progress", 98, "检测到 Inno Setup，正在封装官方单文件安装包..."))
                dist_copy = APP_DIR / "dist"
                dist_copy.mkdir(exist_ok=True)
                shutil.copy2(self.final_exe, dist_copy / "Kacha.exe")
                self._run_cmd([str(iscc), str(iss_file)], 98, 99.5, "生成官方安装包")
            self.msg_queue.put(("success", str(self.final_exe)))
        except Exception as exc:
            import traceback
            tb = traceback.format_exc()
            self.msg_queue.put(("log", tb))
            self.msg_queue.put(("error", 0, f"部署过程发生异常：{exc}"))

    def _poll_loop(self) -> None:
        try:
            while True:
                item = self.msg_queue.get_nowait()
                kind = item[0]
                if kind == "log":
                    self._append_log(item[1])
                elif kind == "step":
                    self._set_step_state(item[1], failed=False)
                elif kind == "progress":
                    pct, hint = item[1], item[2]
                    self._last_pct = pct
                    self.progress.set_target(pct)
                    self.stage_lbl.configure(text=hint)
                elif kind == "success":
                    self._on_success()
                elif kind == "error":
                    self._on_error(item[1], item[2])
        except queue.Empty:
            pass

        if self.is_running:
            elapsed = int(time.time() - self.start_ts)
            self.pct_lbl.configure(text=f"{int(self._last_pct)}% · {elapsed}s")
        self.progress.tick()
        if self.is_running:
            self.root.after(80, self._poll_loop)

    def _on_success(self) -> None:
        self.is_running = False
        self._last_pct = 100.0
        self._set_step_state(len(self.STEPS), failed=False)
        self.progress.set_color("#34C759")
        self.progress.set_target(100)
        self.progress.tick()
        self.pct_lbl.configure(text="100%", fg="#248A3D")
        self.stage_lbl.configure(text="部署完成", fg="#248A3D")
        self.title_lbl.configure(text="「卡擦」已准备就绪")
        self.sub_lbl.configure(text=f"安装位置：{self.final_exe}")

        for w in self.right_btns.winfo_children():
            w.destroy()

        tk.Button(
            self.right_btns,
            text="打开安装目录",
            font=(self.font, 9),
            fg="#1D1D1F",
            bg="#F2F2F7",
            activebackground="#E5E5EA",
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            cursor="hand2",
            command=self._open_target_dir,
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            self.right_btns,
            text="立即启动卡擦",
            font=(self.font, 9, "bold"),
            fg="#FFFFFF",
            bg="#0071E3",
            activebackground="#0077ED",
            relief="flat",
            bd=0,
            padx=18,
            pady=8,
            cursor="hand2",
            command=self._launch_exe,
        ).pack(side="left")

    def _on_error(self, step_idx: int, msg: str) -> None:
        self.is_running = False
        self._set_step_state(step_idx, failed=True)
        self.progress.set_color("#FF3B30")
        self.stage_lbl.configure(text="部署失败（下方显示详细原因）", fg="#FF3B30")
        self.title_lbl.configure(text="部署未完成")
        self.error_lbl.configure(text=msg)
        self.error_box.pack(fill="x", pady=(0, 10))

        for w in self.right_btns.winfo_children():
            w.destroy()

        tk.Button(
            self.right_btns,
            text="返回重试",
            font=(self.font, 9, "bold"),
            fg="#FFFFFF",
            bg="#0071E3",
            activebackground="#0077ED",
            relief="flat",
            bd=0,
            padx=18,
            pady=7,
            cursor="hand2",
            command=self._render_setup_stage,
        ).pack(side="left", padx=(0, 8))

        tk.Button(
            self.right_btns,
            text="关闭",
            font=(self.font, 9),
            fg="#515154",
            bg="#F2F2F7",
            activebackground="#E5E5EA",
            relief="flat",
            bd=0,
            padx=16,
            pady=7,
            cursor="hand2",
            command=self._on_close,
        ).pack(side="left")

        if not self.log_visible:
            self._toggle_log()
        else:
            self._fit_window(min_w=560)

    def _open_target_dir(self) -> None:
        if sys.platform == "win32" and self.final_exe:
            if self.final_exe.exists():
                subprocess.Popen(["explorer", f"/select,{self.final_exe}"])
            else:
                os.startfile(str(self.final_exe.parent))  # type: ignore[attr-defined]

    def _launch_exe(self) -> None:
        if sys.platform == "win32" and self.final_exe and self.final_exe.exists():
            os.startfile(str(self.final_exe))  # type: ignore[attr-defined]
            self._on_close()

    def _on_close(self) -> None:
        self.cancelled = True
        self.is_running = False
        if self.current_proc and self.current_proc.poll() is None:
            try:
                self.current_proc.terminate()
            except Exception:
                pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def _show_fatal_box(msg: str) -> None:
    try:
        (APP_DIR / "deploy_error.log").write_text(msg, encoding="utf-8")
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, msg[:1200], "Kacha Deploy Error", 0x10)
        except Exception:
            pass


if __name__ == "__main__":
    try:
        DeployWizardApp().run()
    except Exception:
        import traceback
        _show_fatal_box(traceback.format_exc())
