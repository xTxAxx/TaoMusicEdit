# TaoMusicEdit 技术文档

本文面向开发与集成人员。[入门指南](README.md)介绍浏览器操作，[仓库结构](STRUCTURE.md)可用于定位源码，[检测模块](src/detector/README.md)和[裁剪模块](src/trimmer/README.md)分别提供命令行及 Python API 参考。

## 运行方式

Web 工作台推荐使用 Python 3.13。依赖见 [`requirements.txt`](src/webui/requirements.txt)，另需在 `PATH` 中提供 `ffmpeg` 和 `ffprobe`。前端为 Flask 模板和原生 JavaScript，无需构建；浏览器需支持 Popover API。

```sh
python -m pip install -r src/webui/requirements.txt
python run.py --host 127.0.0.1 --port 29619
```

`run.py` 转交给 `webui.app.main`。默认端口为 `29619`；只接受 `127.0.0.1`、`::1` 或 `localhost` 等回环地址。接口读写服务进程能够访问的本机文件，不提供远程用户认证或按用户划分的目录授权，不应通过反向代理或端口转发对外发布。

## 处理链路

- **素材与预览。** Flask 扫描工作目录；浏览器通过 `/media` 播放原文件，另用 `/api/frame` 获取指定位置的 JPEG。`/api/waveform` 按所请求的时间段提取音频并返回波形峰值，前端用它绘制时间轴，不将波形写回视频。
- **检测。** `VideoColorDetector` 通过 `ffprobe` 读取媒体信息，在指定时间窗口内抽帧，找到采样所定位的颜色区域的最后一个命中帧。它只给出建议起点，不修改源视频，也不识别没有固定颜色标记的任意片头。
- **裁剪。** `Trimmer` 将端点换算为时间，在校验后调用 FFmpeg。默认流复制，不重新压缩，但起点受关键帧限制；如需更精确的切口可启用重编码。导出先写到目标目录内的临时文件，随后提交到最终路径。

### 帧号与区间约定

| 场景 | 约定 |
| --- | --- |
| 检测器和 Web 检测结果的 `frame` | 从 `0` 开始；首帧是 `0`。 |
| 工作台显示的帧号、裁剪 CLI/API 的端点帧号 | 从 `1` 开始；对接时传入 `detected.frame + 1`，不要直接传零基帧号。 |
| 裁剪保留区间 | `[起点, 终点)`；起点必填，终点不填则保留到片尾。选择第 `N` 帧相当于 `(N - 1) / fps` 秒。 |
| 可变帧率（VFR） | 帧号使用探测得到的帧率换算，不保证与逐帧的真实时间戳一一对应；已知实际切点时优先传秒数。 |

Web 的「起点偏移（帧）」是全局设置，既用于单视频，也用于批量裁剪。帧号模式直接加偏移量，秒数模式加 `偏移帧数 / fps`；不修改检测记录或终点。批量裁剪由前端为每个有有效检测结果的视频提供起点，后端忽略批量请求中的终点，统一保留到片尾。

## Web API 与任务

下表列出主要路由。这些是工作台使用的本地接口，不是带独立版本号的公开服务。

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| `GET` / `POST` | `/api/workspace`、`/api/output-dir`、`/api/settings` | 读取或更新工作区、输出目录及设置。 |
| `GET` | `/api/list-dir`、`/api/probe`、`/media`、`/api/frame`、`/api/waveform` | 浏览目录、探测媒体、播放、取帧和读取波形。 |
| `POST` | `/api/detect`、`/api/trim` | 提交单文件检测或裁剪，受理后返回 `job_id`；处理结果通过任务接口读取。 |
| `POST` | `/api/batch/detect`、`/api/batch/trim` | 提交批量任务。检测的 `files` 是路径列表；裁剪的 `files` 是条目列表，可给每条指定 `path` 和 `frame` 或 `timestamp`。 |
| `GET` | `/api/jobs/<jid>/events`、`/api/jobs/<jid>` | 订阅 SSE 事件或查询任务快照；快照支持 `since` 游标增量读取。 |
| `POST` | `/api/jobs/<jid>/cancel`、`/api/jobs/<jid>/cancel-file` | 请求取消整项任务或指定批量文件；单文件索引 `index` 从 `1` 开始。 |
| `GET` | `/api/detect-cache` | 查询当前检测参数对应的有效缓存。 |
| `GET` / `POST` | `/api/detect-cache/config` | 读取或更新缓存配置。 |
| `POST` | `/api/detect-cache/prune`、`/api/detect-cache/clear` | 清理失效缓存条目或清空缓存。 |

单文件裁剪示例：向 `POST /api/trim` 发送以下 JSON（`Content-Type: application/json`）。

```json
{
  "path": "D:/videos/input.mp4",
  "output_dir": "D:/videos/export",
  "params": {
    "start_mode": "frame",
    "start_value": 150,
    "end_mode": "timestamp",
    "end_value": 24.5,
    "output_mode": "full",
    "reencode": true
  }
}
```

普通单视频导出由当前页面按提交顺序发给后端；这不是服务端全局串行保证。批处理按文件并行，优先采用设置中的正并发数（最多 `16`），其次采用正数 `--workers`，都未设置时最多用 `4` 个工作线程，不超过 CPU 核数。`JobManager` 在后台线程执行任务，事件包括 `started`、`progress`、批处理的 `file_done`，以及 `done`、`error`、`cancelled`。任务和有界事件缓冲都在内存中，服务重启后不会恢复；取消是请求，最终状态以任务事件或快照为准。

## 持久化与边界

- **用户设置。** `src/webui/settings.json` 保存工作目录、输出目录、检测和裁剪参数、缓存、并发及时间轴自动缩放比例。不保存单个视频的起止点。未设置工作目录或输出目录时，Web 工作台默认使用项目根目录；独立裁剪模块默认输出到输入文件所在目录。
- **检测缓存。** `src/webui/detect_cache.db` 使用 SQLite WAL。键由归一化绝对路径与有效检测参数指纹组成；读取时检查文件修改时间和大小，避免复用已更换文件的旧结果。缓存默认开启；上限 `0` 表示不限，正数上限按写入时间淘汰最旧条目。批量检测只有勾选「批量检测时跳过有效缓存」才会主动跳过重算。
- **硬件加速。** 检测的 `hwaccel` 控制抽帧解码，裁剪的 `hw_accel` 控制重编码策略，两者独立。不确定问题是驱动还是素材时，可分别切换到软件解码或软件编码以排查。

## 开发验证

在仓库根目录运行。Python 测试覆盖模块和 Web API；部分集成测试依赖 FFmpeg，使用本地 `input*.mp4` 素材的检测用例在缺失相应素材时会跳过。前端回归测试需要 Node.js 22 或更新版本，不需要安装 npm 依赖。

```sh
python -m pip install -r src/webui/requirements.txt "pytest>=7"
python -m pytest
node --test "src/webui/tests/*.cjs"
```
