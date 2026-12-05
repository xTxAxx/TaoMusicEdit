# detector：视频颜色检测

`detector` 面向带有固定颜色标记的片头。它在视频开头的指定窗口内搜索，返回所定位颜色片段的**最后一个命中帧**，而不是第一个未命中帧。它只做检测，不导出视频。

## 命令行

安装 Python 的 `opencv-python` 和 `numpy`，将 FFmpeg 套件中的 `ffmpeg` 和 `ffprobe` 加入 `PATH`。以下命令从仓库根目录运行：

```sh
python -m pip install opencv-python numpy
python src/detector/cli.py "video.mp4"
python src/detector/cli.py "video.mp4" --target "#F7F10F" --points "20,20" "1900,1060" --detail
```

成功时标准输出为单行 `frame=734 time=24.466666666666665`（示例）。`frame` 从 `0` 开始，`time` 单位是秒。未命中或遇到检测错误时返回退出码 `1`，提示写到标准错误；`--detail` 同样把诊断信息写到标准错误。其他选项见 `--help`。

## Python API

将 `src/` 加入 `PYTHONPATH` 后即可导入。可以传入一个 `DetectorConfig`，或通过 `VideoColorDetector` 的关键字参数覆盖默认值，二者不同时使用。

```python
from detector import DetectorConfig, VideoColorDetector

engine = VideoColorDetector(DetectorConfig(search_window=30.0, fine_step=0.5))
try:
    result = engine.detect("video.mp4", detail=True)
    if result.detected:
        print(result.frame, result.timestamp)
    elif result.details:
        print(result.details.message)
finally:
    engine.close()
```

- `Detection` 可解构为 `(frame, timestamp)`；未命中时两者为 `None`，不等同于异常。`detail=True` 可请求各检测点置信度、定位区间和阶段计数等诊断信息。
- `detect(..., progress_callback=callback)` 接收 `(stage, fraction, message)`，进度 `fraction` 在 `0–1` 之间。一次调用的回调优先于配置中的回调。
- 调用方可捕获 `DetectorError`，例如 `ConfigError`（配置不合法）、`VideoNotFoundError`（文件不存在）或 `UnsupportedFormatError`（无法解析或缺少视频流）。如果把帧号交给 `trimmer`，先加 `1`；也可直接使用正的时间戳。

## 匹配与搜索

| 参数 | 默认值及含义 |
| --- | --- |
| `target_color` | RGB `(247, 241, 15)`，即 `#F7F10F`。 |
| `points` | 参考 `1920×1080` 的四个角内侧：`(20,20)`、`(1900,20)`、`(20,1060)`、`(1900,1060)`。启用 `scale_points` 时按宽、高分别缩放；坐标最终限制在图像内。 |
| `confidence_threshold`、`color_tolerance` | 分别为 `0.97`、`10.0`。置信度基于 RGB 欧氏距离，容差内为 `1`，超出后线性下降；所有检测点均须达到阈值。 |
| `search_window`、`initial_start` | 搜索前 `40` 秒，反向采样起始参数为 `35` 秒，两者都受视频时长限制。 |
| `coarse_step`、`fine_step` | 粗扫 `5` 秒，细扫 `1` 秒；均须大于 `0`，且细步长不能大于粗步长。 |
| `extractor`、`hwaccel` | 默认用 `ffmpeg` 抽帧并自动尝试硬件解码，不可用时回退到软件解码。可显式选择 `opencv` 提取器，此时 FFmpeg 的硬解选项不适用，媒体探测仍需 `ffprobe`。 |

先反向抽样找到候选边界，再缩小范围并逐帧找末帧；粗扫完全未命中时，才在整个窗口按细步长补扫。这不是全窗口逐帧穷举：短暂的色块可能恰好落在采样点之间，后续分离的短色块也可能漏掉。遇到这种情况可减小步长，或调整检测点、窗口和颜色容差。抽帧数量取决于素材和参数，不是固定值。

配置全集见 [`config.py`](config.py)。跨模块的帧号约定和验证方式见[技术文档](../../TECHNICAL.md)。
