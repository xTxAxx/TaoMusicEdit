# TaoMusicEdit

TaoMusicEdit 是本地视频检测与裁剪工作台。**detector** 用颜色定位片头边界，**trimmer** 用 FFmpeg 导出保留区间。
在 **Web UI** 中可以预览检测结果、调整起止点，也可以批量检测和裁剪。

---

## 1. 功能特性

### Web UI（可视化工作流）

- **素材库**：搜索文件名或子目录，点击文件名预览，勾选加入批处理。
- **播放器与时间轴**：等比预览、逐帧查看、显示检测点、音频波形和保留区间。支持缩放、平移和键盘标记起止点。
- **区间裁剪**：起点和终点可分别用帧号或秒数设置，保留 `[起点, 终点)`。终点默认到片尾。可配置输出模式、目录和编码方式。
- **批处理与任务队列**：按文件并行处理，右下角状态栏显示进行中的任务数。打开队列可查看进度、日志和导出文件，或中断、重试任务。
- **日间与夜间主题**：首次跟随系统外观，手动选择后由浏览器记住。切换时平滑过渡。
- **设置与缓存**：工作区、输出目录和常用参数自动保存。检测结果可保存在本地 SQLite，刷新页面或重启服务后可复用。

### detector（视频颜色检测）
基于「反向跳帧 + 局部细化」算法，在视频前 N 秒内定位各检测点颜色同时匹配的**结尾帧**
（检测点默认取四角，数量与坐标均可配置），全程仅解码约 40~50 帧，不整片解码。
详细说明见 [detector/README.md](src/detector/README.md)。

### trimmer（高精度视频裁剪）
基于 FFmpeg，支持按**帧序号**或**时间戳**指定保留起点，并可选指定终点（**区间裁剪**，
保留 `[起点, 终点)` 区间；终点缺省时保留到片尾），默认流复制快速裁剪，可选重编码与 GPU 加速，
支持完整视频 / 无声视频 / 纯音频 / 分离音视频四种输出模式。输出统一先写入
`*.part.*` 临时文件、成功后原子替换为最终文件——中断 / 失败不会残留半成品，
也不会损坏已有输出。详细说明见 [trimmer/README.md](src/trimmer/README.md)。

---

## 2. 项目结构

采用行业标准的 **src/ 布局**：三个功能模块（detector / trimmer / webui）统一放在 `src/` 下，
根目录仅保留启动入口、测试与项目配置。各目录功能定位与文件存放规范详见 [STRUCTURE.md](STRUCTURE.md)。

```
TaoMusicEdit/
├── run.py                  # ★ 统一启动入口（推荐从这里启动）
├── pytest.ini              # pytest 配置（testpaths / pythonpath=src）
├── STRUCTURE.md            # 目录结构与文件存放规范说明
├── src/                    # 全部源码包
│   ├── detector/           # 视频颜色检测模块（可独立使用）
│   │   ├── cli.py / __main__.py  # 命令行入口
│   │   ├── config.py       # DetectorConfig 全部可调参数
│   │   ├── core/           # 核心算法（algorithm/detector/matcher/errors）
│   │   ├── utils/          # ffmpeg 抽帧、颜色工具、日志
│   │   └── tests/          # 测试
│   ├── trimmer/            # 视频裁剪模块（可独立使用）
│   │   ├── cli.py / __main__.py  # 命令行入口
│   │   ├── pyproject.toml  # 独立打包配置
│   │   ├── core/           # 核心（trimmer/ffmpeg/probe/errors）
│   │   ├── utils/          # 校验、日志
│   │   └── tests/          # 测试
│   └── webui/              # Web UI 后端 + 前端
│       ├── __init__.py     # 包标记（webui 作为包导入）
│       ├── app.py          # Flask 主应用（API 路由、任务编排）
│       ├── jobs.py         # 异步任务管理器（后台线程 + SSE + 取消）
│       ├── settings.py     # 设置持久化（读写 src/webui/settings.json）
│       ├── requirements.txt
│       ├── templates/index.html
│       ├── static/
│       │   ├── css/style.css
│       │   └── js/  (theme.js / params.js / player.js / app.js)
│       ├── tests/          # pytest API 测试
│       └── _vendor/        # 本地 vendored Flask 及其依赖（运行期生成，可重建）
└── *.mp4                   # 测试 / 演示用视频素材（不提交）
```

---

## 3. 环境要求

- 推荐 Python 3.13（当前验证环境）
- [FFmpeg](https://ffmpeg.org/)（含 `ffmpeg` 与 `ffprobe`，已加入 PATH）
- Web UI 需要支持 Popover API 的浏览器，例如当前版本的 Edge、Chrome 或 Firefox。

首次克隆项目后安装 Flask、OpenCV 和 NumPy。

```bash
python -m pip install -r src/webui/requirements.txt
```

---

## 4. 快速开始（统一入口）

在项目根目录运行：

```bash
python run.py        # 或 py run.py
```

启动后终端会打印访问地址，浏览器打开 **http://127.0.0.1:29619/** 即可使用。

可选命令行参数（`python run.py --help` 查看全部）：

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--host` | `127.0.0.1` | 监听地址。仅支持本机回环（`127.0.0.1` / `::1` / `localhost`）；非回环地址会被拒绝 |
| `--port` | `29619` | 监听端口（1~65535） |
| `--workers` | `0` | 批处理并发数兜底值。优先使用顶栏「设置」中的并发数（0~16），其次使用本参数。两者都为 0 时取 `min(CPU 核数, 4)` |

示例：

```bash
python run.py --port 29620 --workers 8
```

> 也可直接运行 `py src\webui\app.py`，参数与 `run.py` 一致。

---

## 5. Web UI 使用流程

### 工作台设计

桌面布局分为素材、预览与时间轴、编辑与输出三栏。窄窗会把编辑与输出面板排到时间轴下方。界面借鉴了以下工具的布局、区间标记和波形设计。 [Kdenlive](https://docs.kdenlive.org/en/user_interface/workspace_layouts.html) · [LosslessCut](https://github.com/mifi/lossless-cut#features) · [Shotcut](https://www.shotcut.org/features/)

日间和夜间主题取色自《蔚蓝档案》才羽桃井的粉色耳机、金发与深蓝制服。首次打开时跟随系统外观，点击右上角的「日间 / 夜间」按钮可渐变切换，浏览器会记住选择。启用系统的减少动态效果时，界面会即时换色。 [角色立绘参考](https://schaledb.com/images/student/portrait/13011.webp)

### 单视频

1. 在「素材」顶部打开工作目录，点击文件名预览。可按子目录或文件名搜索，或点击刷新重新扫描。
2. 在「编辑与输出」调整目标颜色和检测窗口，点击「检测当前视频」。命中后自动填入起点，可点击「定位」返回检测帧。
3. 直接在「保留区间」输入帧号或秒数，也可在时间轴定位后点击「标记起点」或「标记终点」。
   切换帧号与秒数会换算已填写的位置；秒数转帧号时取最近的帧。
   「起点偏移（帧）」默认 `0`，修改后自动保存，切换视频、刷新页面或重启后仍生效。例如检测到第 761 帧，输入 `10` 从第 771 帧开始，输入 `-10` 从第 751 帧开始。偏移在帧号和秒数模式下都生效，不修改检测结果。
   `I` / `O` 标记当前帧，`Space` 播放或暂停，`←` / `→` 逐帧。终点默认保留到片尾。
   在时间轴上滚轮平移，`Ctrl` + 滚轮以指针为锚点缩放，点「全览」恢复完整视图。
4. 选择输出模式与目录，确认流复制或重编码，再点击「裁剪并导出」。手动输入目录后按 `Enter` 应用。
   点击右下角状态栏的「任务队列」查看进度、日志或下载产物。
5. 高级检测选项在「检测参数」，后缀、覆盖与编码器选项在「文件命名与编码」。批处理并发、缓存和恢复默认位于顶栏「设置」。

### 批处理（批量检测 / 批量裁剪）

1. **选择文件**：勾选素材行的复选框，或用 `Ctrl` + 单击文件名切换勾选，用 `Shift` + 单击进行区间选择。
   「全选」加入当前搜索匹配的视频，「清空」取消所有勾选。切换预览、搜索和刷新时保留当前目录里仍存在的勾选项。
2. **批量检测**：点击「批量检测」按钮，对选中文件并行执行颜色检测（并发数见顶栏「设置」），
   队列实时显示每个文件与整体进度；结束后列出每个文件的检测结果
   （命中帧号 / 时间戳 / 未命中 / 失败原因），结果会自动缓存供批量裁剪使用；
   勾选「批量检测时跳过有效缓存」后，已有有效缓存结果的视频
   直接复用缓存、跳过重新检测。
3. **批量裁剪**：每个文件以自身的检测帧加上全局「起点偏移（帧）」为起点，保留到片尾。
   优先使用本次「批量检测」的结果，其次匹配持久化缓存中的有效结果；
   无有效检测结果的文件会自动标记跳过、不参与裁剪。点击「批量裁剪」按钮
   逐文件执行，结束后列出每个文件的输出文件列表。

### 任务队列

- 点击右下角「任务队列」打开浮层，按 `Esc` 或点击外部关闭。提交任务后可继续编辑，浮层由用户打开。
- 「检测」和「裁剪」各自显示进度和结果，可筛选「全部」「进行中」「成功」「失败 / 取消」。切换标签或筛选时浮层尺寸保持固定，任务较多时列表内部滚动。
- 「中断」只停止当前文件，「全部中断」停止当前类型的任务。「重试」按配置的并发数排队，「删除」移除已结束的记录。
- 批量任务完成后折叠成摘要，可展开查看逐文件明细。打开「日志」可查看详细过程，裁剪成功后可点击文件名下载产物。

### 参数说明

**Detector**（详见 [detector/README.md](src/detector/README.md)）

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| 目标颜色 | `#F7F10F` | 支持 `#RRGGBB` 或 `R,G,B` |
| 检测点坐标 | `20,20 1900,20 20,1060 1900,1060` | 自定义检测点（坐标成对，数量不限，针对 1920×1080） |
| 置信度阈值 | `0.97` | 匹配阈值 [0,1]，越高越严格 |
| 颜色容差 | `10.0` | RGB 欧氏距离容差，兼容有损编码 |
| 检测点自动缩放 | 开 | 按视频分辨率等比缩放检测点 |
| 检测窗口(秒) | `40` | 只检测视频前 N 秒 |
| 反向跳帧起始(秒) | `35` | 反向抽帧起始时间 |
| 粗扫步长(秒) | `5` | 初始大步长 |
| 细扫步长(秒) | `1` | 细化步长（须 ≤ 粗扫） |
| 帧提取器 | `ffmpeg` | `ffmpeg`（精确）/ `opencv`（回退） |
| GPU 硬解 | `自动` | 解码加速：自动 / 关闭 / d3d11va / dxva2 / cuda / qsv；后端不可用自动回退 CPU 软解 |

**Trimmer**（详见 [trimmer/README.md](src/trimmer/README.md)）

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| 起点方式 | `帧序号` | 帧序号或秒，帧序号从 1 开始 |
| 裁剪起点 | 必填 | 可用检测结果、点击「标记起点」或手动输入 |
| 终点方式 | `到片尾` | 到片尾、帧序号或秒 |
| 裁剪终点 | 可选 | 点击「标记终点」捕获当前帧，或手动输入，须大于起点 |
| 输出文件名后缀 | `_trim` | `input.mp4 → input_trim.mp4` |
| 输出模式 | `完整视频` | 完整 / 无声视频 / 纯音频 / 分离音视频 |
| 覆盖已存在文件 | 关 | 输出已存在时直接覆盖 |
| 重编码 | 关 | 默认流复制（快速）；重编码可精确到帧（区间双端同样适用） |
| GPU 加速 | `自动` | 自动 / 关闭 / 强制 |
| 视频/音频编码器 | 空 | 重编码时指定，留空自动匹配 |

---

## 6. 配置持久化

- 配置文件：`src/webui/settings.json`（首次保存设置后自动生成）。
- 保存内容：
  - 工作区路径、输出目录；
  - 「颜色检测」的 11 项参数（与 `DetectorConfig` 的界面可调字段一一对应）；
  - 「导出选项」的 7 项参数
    （suffix / output_mode / force / reencode / hw_accel / video_codec / audio_codec）；
  - 检测结果缓存配置（缓存开关、条目上限、跳过已缓存项）与批处理并发数。
- 不参与持久化：裁剪起点 / 终点（start_mode / start_value / end_mode / end_value）
  因视频而异，启动时默认留空 / 无终点；`DetectorConfig` 中未暴露给界面的字段
  （`reference_resolution`、`ffmpeg_path`、`ffprobe_path`、`log_level` 等）也不落盘。
- 保存时机：任意参数变化、工作区/输出目录变化后 **自动防抖保存**（约 400ms）；
  无需手动操作。
- 启动恢复：应用启动时读取配置文件，自动恢复上次的工作区、输出目录与参数；
  配置不存在或路径失效时回退到项目根目录。
- 恢复默认：顶栏「设置」中的「恢复默认设置」，删除配置文件并将各分组重置为默认值。
- 外观偏好保存在当前浏览器中，独立于服务端设置。

相关接口：

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/settings` | GET | 读取当前设置与默认值 |
| `/api/settings` | POST | 保存设置（服务端合并后落盘） |
| `/api/settings/reset` | POST | 恢复默认设置（删除配置文件） |
| `/api/detect-cache` | GET | 查询检测结果缓存（带 `path` 查单个视频，不带则返回全部有效条目） |
| `/api/detect-cache/config` | GET / POST | 读取 / 更新缓存配置（开关、条目上限、跳过已缓存） |
| `/api/detect-cache/prune` | POST | 清理失效条目（源文件已删除 / 已修改 / 结果损坏） |
| `/api/detect-cache/clear` | POST | 清空全部缓存条目 |

### 检测结果缓存（detect_cache）

- 数据文件：`src/webui/detect_cache.db`（SQLite，WAL 模式），单次检测与批量检测完成后自动写入。
- 有效性校验：按文件 mtime + 大小判断，源文件被修改或删除后缓存自动视为失效，不会返回过期结果。
- 自动复用：刷新页面 / 重启服务后，选中视频会自动匹配缓存中的检测结果并填入裁剪起点，
  无需重新检测；「批量裁剪」也会直接复用这些结果。
- 管理入口：顶栏「设置」可开关缓存、设置条目上限（0 表示不限，超出自动淘汰最旧的）、
  刷新统计、清理失效条目或一键清空。

---

## 7. 模块独立使用

两个模块均可脱离 Web UI 独立通过命令行或 Python API 使用。

### detector

```bash
# 直接运行（推荐，无需安装）
py src\detector\cli.py input1.mp4
# 示例输出: frame=734 time=24.466666666666665
py src\detector\cli.py input1.mp4 --target '#F7F10F' --threshold 0.9
# 模块方式运行（需在 src 目录下执行，或设置 PYTHONPATH=src）
py -m detector input1.mp4 --target '#F7F10F' --threshold 0.9
```

```python
from detector import VideoColorDetector
frame, time = VideoColorDetector().detect("input1.mp4")
print(frame, time)
```

### trimmer

```bash
# 直接运行（推荐，无需安装）
py src\trimmer\cli.py input1.mp4 -f 735 -o out.mp4 -y
py src\trimmer\cli.py input1.mp4 -t 24.5 -r --hw-accel auto
# 区间裁剪：保留 [24.5s, 3600s)
py src\trimmer\cli.py input1.mp4 -t 24.5 -T 3600
# 模块方式运行（需在 src 目录下执行，或设置 PYTHONPATH=src）
py -m trimmer input1.mp4 -t 24.5 -r --hw-accel auto
```

```python
from trimmer import Trimmer, TrimmerConfig
cfg = TrimmerConfig(input_path="input1.mp4", frame=735, output_dir="out", force=True)
result = Trimmer(cfg).run()
print(result.output_files)

# 区间裁剪：保留 [起点, 终点) 区间（终点缺省时保留到片尾）
cfg = TrimmerConfig(input_path="input1.mp4", timestamp=24.9, end_timestamp=3600.0)
result = Trimmer(cfg).run()
```

> 示例中的 `input1.mp4` 是约定的测试素材名（本仓库的实际素材为「编号_标题_*.mp4」
> 命名且不提交）。用实际素材跟练时，把命令中的 `input1.mp4` 换成实际文件名即可。

---

## 8. 运行测试

```bash
py -m pytest
```

测试涵盖颜色检测、FFmpeg 裁剪和 Web API。检测器中依赖真实素材 `input*.mp4` 的用例会在缺少对应素材时自动跳过。

---

## 9. 常见问题

- **端口被占用？** 用 `python run.py --port 29620` 换一个端口，或先结束占用 29619 的进程再启动。
- **「裁剪并导出」不可点击？** 检查是否已在素材库打开视频、设置起点并选择可写的输出目录。
  按钮上方显示当前缺少的条件。
- **页面样式/脚本不更新？** 本地开发未开 debug 缓存；已为静态资源加版本号，仍异常时按
  `Ctrl+F5` 强制刷新。
- **检测不到目标颜色？** 适当调大「颜色容差」或调低「置信度阈值」以兼容有损编码色偏。
- **裁剪起点/终点不精确？** 流复制模式下起终点会吸附到关键帧；勾选「重编码」可精确到帧
  （区间双端同样适用）。
- **中断后输出目录有残留文件？** 正常不会：裁剪输出统一先写 `*.part.*` 临时文件，
  成功后原子替换为最终文件、中断 / 失败自动清理。仅当进程被强杀等极端情况可能遗留，
  此类文件为不可播放的半成品，可安全删除。
- **FFmpeg 未加入 PATH？** 安装 FFmpeg 并加入 PATH，或通过模块的 `ffmpeg_path` /
  `ffprobe_path` 指定完整路径。
