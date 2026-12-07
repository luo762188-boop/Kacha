# 卡擦 (Kacha) v2.0 详细开发文档

## 1. 项目概述与核心特性

**卡擦 (Kacha)** 是一款面向 Windows 10/11 桌面端的轻量级、高优先级后台智能截图与标注的免费开源工具。v2.0 版本在原有极速截图、本地 OCR 自动命名与简洁风格整理工作台基础上，全面升级了标注交互、画质引擎、闲置生命周期管理与官方单文件安装包构建能力。

| 核心维度         | v2.0 实现方案                                                                          |
|:------------ |:---------------------------------------------------------------------------------- |
| 触发与全局优先级     | Win32 底层 `WH_MOUSE_LL` / `WH_KEYBOARD_LL` 独立高优先级线程 + UAC 管理员清单 + `HWND_TOPMOST`    |
| 1:1 无缩放与智能吸附 | Qt 逻辑桌面几何映射物理高分屏像素，杜绝 DPI 放大；Win32 DWM 窗口边界枚举 + 习惯聚类预测 + 10px 边缘磁吸                 |
| 右侧简化风标注系统    | 竖向深色磨砂工具栏，支持点击图标与双滚轮联动；8 种工具（画笔/荧光笔/长方形/椭圆/直线/箭头/马赛克/文字）+ 8 色盘 + 3 档粗细 + 二次贝塞尔平滑曲线 |
| 右下角悬浮标注模式    | 后台开关开启后，框选完成立即释放主屏幕，在桌面右下角弹出紧凑置顶标注窗，100% 原始高分屏无损合成                                 |
| 高画质输出引擎      | 支持无损原画 PNG、高清 PNG、超清 4:4:4 JPG (98%) 三档格式与 1.0x / 1.5x / 2.0x 超清倍率                 |
| 本地极速识别与去重    | RapidOCR (ONNXRuntime PP-OCRv4) + 前台窗口语义 + 视觉特征兜底；dHash + 色彩直方图融合重复检测              |
| 2 小时闲置自动提醒   | 轻量 `QTimer` 监控最后截图时间，超期弹窗询问，选择「暂不使用」自动衔接入退出整理流程                                    |
| 部署与官方安装包     | 图形化部署向导（支持选盘、镜像加速、实时报错）+ Inno Setup 6 官方单文件安装程序 (`Kacha_Setup_v2.0.0.exe`)         |

---

## 2. 系统架构与模块关系

```mermaid
flowchart TB
    Entry["main.py (托盘常驻 / 控制器 / 闲置计时器)"]
    Hook["hooks.py (Win32 64位全局鼠键钩子)"]
    Cap["capture.py (1:1全屏浮层 / 智能吸附)"]
    Snap["snap_engine.py (DWM窗口枚举 / 习惯学习)"]
    Tools["annotation_tools.py (贝塞尔渲染 / 右侧竖向工具栏)"]
    Corner["corner_annotator.py (桌面右下角悬浮标注小窗)"]
    Rec["recognizer.py (RapidOCR + 窗口上下文 + 视觉分类)"]
    Store["storage.py (高画质保存 / 按日建目录 / 分类移动)"]
    Dedup["dedup.py (dHash + 直方图重复检测)"]
    Idle["idle_dialog.py (2小时闲置提醒)"]
    Exit["exit_dialog.py (退出个性化命名弹窗)"]
    Org["organizer_window.py (Apple风缩略图归类与重复检查器)"]
    Cfg["config.py (配置持久化与画质参数)"]

    Hook -->|"全局热键 / 中键信号"| Entry
    Entry --> Cap
    Cap --> Snap
    Cap --> Tools
    Cap -->|"开启右下角模式"| Corner
    Corner --> Tools
    Cap -->|"完成截图"| Entry
    Corner -->|"完成保存"| Entry
    Entry -->|"后台线程异步识别"| Rec
    Rec --> Store
    Entry -->|"每60秒检测"| Idle
    Idle -->|"暂不使用"| Exit
    Entry -->|"主动退出"| Exit
    Exit --> Org
    Org --> Dedup
    Org --> Store
    Entry --> Cfg
```

---

## 3. 目录结构与文件说明

```text
Kacha_App/
├── main.py                 
├── config.py                
├── hooks.py                 
├── capture.py               
├── snap_engine.py          
├── annotation_tools.py      
├── corner_annotator.py      
├── recognizer.py            
├── storage.py               
├── dedup.py                 
├── ui_styles.py             
├── settings_dialog.py       
├── idle_dialog.py           
├── exit_dialog.py           
├── organizer_window.py      
├── build_gui.py            
├── Kacha.spec              
├── Kacha_Setup.iss          
├── Start_Build.vbs          
├── build_exe.bat            
├── run_dev.bat              
├── requirements.txt        
├── kacha.ico / kacha_icon.png / kacha_icon_64.png 
└── DOCS_开发文档.md          
```

---

## 4. 核心子系统技术细节

### 4.1 高分屏 1:1 无缩放与高画质管线 (`capture.py`, `storage.py`)

- **杜绝截图放大**：使用 `mss` 抓取物理像素全屏图 `full_pil`，同时通过 `QGuiApplication.screens()` 合并得到 Qt 逻辑虚拟桌面矩形 `logical_geo`。绘制叠加层时严格将 `full_pixmap` 1:1 映射至 `self.rect()`，导出时按 `(scale_x, scale_y)` 映射回物理像素坐标裁剪。
- **三档画质与倍率**：
  - `lossless_png`（默认）：`PNG (compress_level=1)`，100% 无损且写入耗时极低。
  - `high_png`：`PNG (compress_level=6, optimize=True)`，无损高压缩比。
  - `ultra_jpg`：`JPEG (quality=98, subsampling=0)`，4:4:4 全色度保留，红笔与细字边缘无色散。
  - `capture_scale` 支持 `1.0x / 1.5x / 2.0x`：在 `LANCZOS` 升采样底图后叠加抗锯齿矢量标注，显著提升 1080P 屏幕下的文字与线条清晰度。

### 4.2 右侧竖向工具栏与贝塞尔丝滑标注 (`annotation_tools.py`)

- **右侧停靠逻辑**：框选完成后工具栏默认贴靠选区右侧 `12px` 并垂直居中；若靠近屏幕右边缘则自动切换至左侧或内侧，确保永不溢出屏幕。
- **流畅度优化**：
  1. 鼠标移动事件做 `1.5px` 平方距离阈值过滤，减少冗余采样点。
  2. 自由画笔与荧光笔采用二次贝塞尔中点插值 (`QPainterPath.quadTo`)，彻底消除折线锯齿。
  3. 绘制过程中采用局部区域重绘 `self.update(selection_rect.adjusted(-20, -20, 20, 20))` 降低 CPU/GPU 负载。
- **双通道交互**：既支持直接点击右侧 8 个矢量工具图标、8 色调色盘与细/中/粗按钮，也完整保留滚轮切工具、Shift/横滚轮调粗细、Ctrl+滚轮切颜色。

### 4.3 右下角悬浮标注模式 (`corner_annotator.py`)

- 在偏好设置中开启「截完图自动缩小至桌面右下角继续标注」后，`CaptureOverlay` 在选区确定瞬间即关闭释放全屏，并将原生裁剪图传递给 `CornerAnnotatorWindow`。
- 小窗默认停靠在主屏幕 `availableGeometry()` 右下角（`480×460`，可拖动、可一键「放大/缩小」），内部画布坐标实时归一化映射到原图物理分辨率，点击完成时按原生全分辨率合成保存，既不打断主页面工作流又不牺牲任何画质。

### 4.4 智能窗口吸附与习惯预测 (`snap_engine.py`)

- **64 位 Win32 安全枚举**：显式声明 `IsWindowVisible`、`DwmGetWindowAttribute` (`DWMWA_EXTENDED_FRAME_BOUNDS` 去除阴影误差)、`EnumWindows` 的 64 位 `wintypes.HWND` 原型，杜绝 64 位指针截断崩溃。
- **习惯学习 (`habits.json`)**：每次截图记录相对屏幕比例 `(nx, ny, nw, nh)` 与前台应用键名，按 `IoU >= 0.62` 聚类并给当前同应用加权 `2.2x`。悬停时优先推荐高频习惯区（绿色虚线框），其次吸附最顶层窗口（蓝色实线框），单击直接锁定，拖动则自动进入 `10px` 边缘磁吸自由框选。

### 4.5 2 小时未使用自动提醒与退出流程 (`main.py`, `idle_dialog.py`)

- `KachaController` 维护 `last_capture_ts`（软件启动与每次截图完成时刷新）及 60 秒间隔的 `QTimer`。
- 当连续闲置达到 `idle_reminder_minutes`（默认 `120` 分钟）且当前无活动标注窗时，弹出 `IdleReminderDialog`：
  - 选择「继续后台运行」：重置 `last_capture_ts`，继续静默运行。
  - 选择「暂不使用，准备退出」：直接调用 `request_exit()`，若今日有截图则弹出 `ExitPromptDialog` 进入缩略图归类与重复清理流程，整理完毕后安全退出。

### 4.6 64 位 Windows 全局钩子与 Anaconda DLL 冲突防护 (`hooks.py`, `main.py`)

- `hooks.py` 显式声明 `SetWindowsHookExW`、`UnhookWindowsHookEx`、`CallNextHookEx` 的 64 位 `LRESULT/HHOOK` 原型，防止 64 位系统句柄截断。
- 针对 Anaconda 环境下常见的 `ImportError: DLL load failed while importing QtCore: 找不到指定的程序`，采取三重防护：
  1. `requirements.txt` 锁定 `PyQt6>=6.4.2,<6.6.0` 稳定分支，避免依赖新版 MSVC 运行库独有符号。
  2. `main.py` 在导入 `PyQt6` 前调用 `os.add_dll_directory` 优先注册 `_MEIPASS\PyQt6\Qt6\bin`。
  3. `Kacha.spec` 剔除未使用的 WebEngine/Multimedia/Qml 等重型 Qt 模块并关闭 UPX 压缩，大幅提升打包速度与启动稳定性。

---

## 5. 数据持久化结构

所有用户配置与习惯数据均保存在 （仅本地存储，零网络上传）：

- **`config.json`**：保存按键/滚轮绑定、保存根目录、`image_quality`、`capture_scale`、`dock_corner_annotator`、`idle_reminder_enabled`、`idle_reminder_minutes` 等字段。
- **`habits.json`**：保存最近 120 次截图的归一化坐标与应用标识。
- **`crash.log`**：发生未捕获异常时自动落盘堆栈日志并弹窗提示。
- **截图存储规范**：`桌面\卡擦\YYYY-MM-DD_<第一张识别内容>\<序号>_<HHMMSS>_<识别内容>.<png|jpg>`，归类移动后的原图存放于当日目录下的对应子文件夹中。

---

## 6. 打包构建与官方单文件安装包 (`Kacha_Setup.exe`) 指南

### 方式 A：图形化一键部署（推荐日常自用）

1. 解压源码包，双击 **`Start_Build.vbs`**（全程零黑框，支持选择目标磁盘与清华镜像源加速）。
2. 构建完成后在所选磁盘目录直接生成带苹果风图标的 **`Kacha.exe`** 及桌面快捷方式。

### 方式 B：编译官方单文件安装程序（像官方软件一样分发安装）

1. 目前已上传体验版到云端，可以下载免费体验

---

## 7. 二次开发与常见问题排查

- **新增标注工具**：在 `annotation_tools.py` 的 `TOOLS_ORDER` 注册新工具键名，在 `make_tool_icon()` 中绘制 20×20 矢量图标，并在 `render_stroke()` 添加绘制分支即可，全屏浮层与右下角小窗会自动同步生效。
- **更换或扩展识别模型**：在 `recognizer.py` 的 `FastImageRecognizer.recognize()` 中插入自定义 ONNX 视觉分类模型或本地多模态接口，返回 `RecognitionResult(label, raw_text, engine, elapsed_ms)` 即可无缝接入自动命名体系。
- **常见排查**：
  - 全屏游戏无法呼出：请确保以管理员身份运行 `Kacha.exe`（`Kacha.spec` 已内置 `uac_admin=True`），且游戏设置为「无边框窗口模式」。
  - 异常日志位置：部署阶段查看同目录 `deploy_error.log`，运行阶段查看 `%APPDATA%\Kacha\crash.log`。

## 8. 结尾

- 特别鸣谢谷歌的Neon模型

- 报错等疑问可以联系邮箱：luo762188.@gmail.com

- 如果你觉得对您有帮助，可以给我打赏一下，谢谢大佬的支持。（祝大佬天天开心）

- <img width="1152" height="1152" alt="8d73374c688128dc0a4b693458da6e8" src="https://github.com/user-attachments/assets/fcf50be8-83cd-4310-b5fb-63d4f0b37765" />


