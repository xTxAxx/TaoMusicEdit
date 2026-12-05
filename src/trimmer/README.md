# trimmer：导出视频保留区间

`trimmer` 用 FFmpeg 从原文件导出一段视频、无声视频或音频，也可以分开保存音视频。起点必填；未指定终点时保留到片尾。默认流复制，速度快且不重新压缩，精确切口可选择重编码。

## 安装与命令行

先将 `ffmpeg` 和 `ffprobe` 加入 `PATH`。裁剪模块也可用 `TRIM_FFMPEG`、`TRIM_FFPROBE` 指定可执行文件。以下示例在仓库根目录运行，不必安装模块：

```sh
python src/trimmer/cli.py "input.mp4" -t 24.5
python src/trimmer/cli.py "input.mp4" -f 150 -T 24.5 --reencode
python src/trimmer/cli.py "input.mp4" -t 5 -T 20 --audio-only -d "exports"
```

也可以用 `python -m pip install ./src/trimmer` 安装独立包 `video-trimmer`，然后执行 `trimmer "input.mp4" -t 24.5`。

| 参数 | 用途 |
| --- | --- |
| `-t` / `--timestamp`、`-f` / `--frame` | 起点，二选一；秒数须大于 `0`，帧号从 `1` 开始。可用 `-f 1` 从视频开头保留。 |
| `-T` / `--end-timestamp`、`-F` / `--end-frame` | 终点，可省略；给定时必须晚于起点，不包含终点所在帧。起点和终点可用不同单位。 |
| `-d` / `--output-dir`、`-o` / `--output` | 设置输出目录，或直接指定主输出路径。默认在输入目录生成带 `_trim` 后缀的文件。 |
| `--no-audio`、`--audio-only`、`--split` | 分别输出无声视频、纯音频、分离的音视频；默认输出带原音频（如有）的视频。 |
| `--reencode`、`--hw-accel` | 启用重编码并控制硬件加速；`auto` 可回退到软件编码，`none` 不尝试硬件。对于 H.264/HEVC，`force` 在找不到硬件编码器或硬件编码失败时直接报错。 |
| `--force` | 允许覆盖既有输出，不允许覆盖同路径的输入文件。 |

分离输出默认使用 `_trim_video` 和 `_trim_audio` 后缀；视频通常沿用输入扩展名，单独音频的默认扩展名按探测到的输入音频编码决定，例如 AAC 对应 `.m4a`。完整参数见 `--help`。

## Python API

安装该包或将 `src/` 加入 `PYTHONPATH` 后可调用：

```python
from trimmer import OutputMode, Trimmer, TrimmerConfig

config = TrimmerConfig(
    input_path="input.mp4",
    timestamp=5.0,
    end_timestamp=20.0,
    output_dir="exports",
    output_mode=OutputMode.FULL,
    reencode=True,
)
result = Trimmer(config).run()
print(result.output_files)
```

`run()` 可接收进度回调 `progress_cb(percent, seconds)`、覆盖确认回调 `confirm_cb(path)` 和取消信号 `cancel_event`。结果提供输出路径和换算后的端点，`cut_duration` 是按端点计算的保留时长，不是对输出文件实测的时长。调用方可捕获 `TrimmerError` 并按 `code` 区分，例如 `VALIDATION_ERROR`、`OUTPUT_EXISTS`、`OVERWRITE_INPUT` 和 `FFMPEG_EXECUTION_ERROR`；取消信号会终止 FFmpeg，并抛出 `KeyboardInterrupt`。

## 精度、编码与输出保护

- **精度。** 帧号 `N` 换算为 `(N - 1) / fps` 秒。可变帧率素材中，这只是近似换算。流复制受关键帧和媒体包边界限制；短区间无法产生有效内容时会报错。重编码更接近指定端点，但仍应预览实际输出。
- **FFmpeg 版本。** 对 `4.4` 或更新版本，区间裁剪构造输入侧 `-ss` 和 `-to`；版本较早或未知时改用输出侧 `-t`，传入端点的时长差。这种回退下，流复制起点的偏差也可能影响实际结束位置。
- **硬件编码。** 重编码会尝试匹配输入编码，也可用 `--video-codec`、`--audio-codec` 指定。H.264/HEVC 的硬件编码候选取决于平台、FFmpeg 构建及显卡驱动；`auto` 会尝试其他候选并在必要时回退软件编码。
- **文件提交。** 裁剪先写同目录内的 `.<文件名>.part_<随机标识>.<扩展名>` 文件，生成成功后再替换为最终文件。分离模式先生成两份文件再提交；普通失败或取消会尝试清理临时文件，覆盖提交失败时会尝试恢复备份。这不是进程被强制终止或断电时的事务保证。

工作台集成、帧号转换和测试命令见[技术文档](../../TECHNICAL.md)。
