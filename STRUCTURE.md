# 仓库结构

这里是找代码和测试的索引。使用工作台请看[入门指南](README.md)；了解运行方式、数据和接口请看[技术文档](TECHNICAL.md)。

| 路径 | 放什么 |
| --- | --- |
| `run.py` | 工作台启动入口，将 `src/` 加入 Python 搜索路径后调用 `webui.app.main`。 |
| `src/detector/` | 颜色检测：`config.py` 定义参数；`core/` 实现检测、定位和匹配；`utils/` 提供媒体探测、抽帧和颜色工具。见[检测模块手册](src/detector/README.md)。 |
| `src/trimmer/` | 视频裁剪：`core/` 负责媒体探测、执行 FFmpeg 和提交输出；`utils/validation.py` 校验输入和时间范围。独立打包配置在 `pyproject.toml`。见[裁剪模块手册](src/trimmer/README.md)。 |
| `src/webui/` | `app.py` 提供 Flask 路由和任务编排，`jobs.py` 管理进度与取消，`settings.py` 保存用户设置。 |
| `src/webui/templates/`、`src/webui/static/` | 工作台页面与前端资源：`app.js` 管理素材和任务，`player.js` 负责预览与时间轴，`params.js` 管理表单，`theme.js` 管理主题。 |
| `src/*/tests/`、`pytest.ini` | 测试和收集配置。Python 测试用 pytest，前端回归测试用 Node.js。 |
| `docs/` | 文档中引用的示意图，不存放编辑素材或导出文件。 |

## 维护约定

- 业务代码和测试放在对应的 `src/` 包下。命令行参数的定义在对应模块的 `cli.py`，`__main__.py` 提供 `python -m` 入口。
- pytest 通过 `pytest.ini` 将 `src/` 加入模块搜索路径。手动使用 `python -m detector` 或 `python -m trimmer` 时，应在 `src/` 下运行，或先将 `src/` 加入 `PYTHONPATH`。
- 本地工作区 `work/`、用户设置、数据库及其附属文件、测试缓存和 `src/webui/_vendor/` 都是本地产物，不提交。测试素材及导出视频也不应加入版本控制；`.gitignore` 并未覆盖所有视频名。
