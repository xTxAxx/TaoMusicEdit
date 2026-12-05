# -*- coding: utf-8 -*-
"""异步任务管理器：后台线程 + SSE 事件流 + 取消机制。

用于在 Web 后端以非阻塞方式执行 detector / trimmer 等耗时模块，
通过 Server-Sent Events 向浏览器推送进度与最终结果，支持取消。
"""
from __future__ import annotations

import collections
import itertools
import json
import threading
import time
from typing import Any, Callable, Dict, Optional


class JobCancelled(BaseException):
    """任务取消信号。

    继承自 :class:`BaseException` 而非 :class:`Exception`，
    以绕过 detector 算法中 ``except Exception`` 对进度回调异常的吞没，
    确保取消能够沿调用栈向上传播。
    """


class FileCancelled(BaseException):
    """批量任务中单个文件的中断信号。

    仅终止该文件对应的工作线程，不影响同批其他文件的执行；
    同样继承自 :class:`BaseException` 以便穿透算法内部的异常捕获。
    """


class Job:
    """单个异步任务的运行状态与有界事件记录。

    事件只保存在有界回放缓冲中：轮询端按游标 ``events_since`` 增量拉取，
    SSE 每个连接各自维护游标，互不抢事件；发布事件永不等待客户端。
    """

    def __init__(self, job_id: str, kind: str, name: str):
        self.id = job_id
        self.kind = kind
        self.name = name
        self.status = "running"  # running / done / error / cancelled
        self.cancel_event = threading.Event()
        self.file_cancel: set = set()  # 批量任务中已请求中断的索引集合（1 基）
        self.result: Optional[dict] = None
        self.error: Optional[str] = None
        #: 最新一次 progress 事件快照（供重连 / 轮询兜底）
        self.last_progress: Optional[dict] = None
        #: 有界事件回放缓冲：seq 单调递增，供轮询与 SSE 各自消费
        self._lock = threading.Lock()
        self._ev_seq = 0
        self.recent: "collections.deque" = collections.deque(maxlen=2000)

    def publish(self, event: str, data: Any) -> None:
        """记录一条事件；不阻塞、不等待任何消费者。"""
        with self._lock:
            if event == "progress":
                self.last_progress = data  # 轮询端只取最新值
            self._ev_seq += 1
            item = {"seq": self._ev_seq, "type": event, "data": data, "ts": time.time()}
            self.recent.append(item)

    def events_since(self, seq: int) -> list:
        """返回 seq 之后的事件列表（轮询 / SSE 增量拉取）。"""
        with self._lock:
            return [item for item in self.recent if item["seq"] > seq]

    def current_seq(self) -> int:
        """当前最新事件序号。"""
        with self._lock:
            return self._ev_seq

    def earliest_seq(self) -> int:
        """回放缓冲中仍保留的最早事件序号；空缓冲返回 0。"""
        with self._lock:
            return self.recent[0]["seq"] if self.recent else 0

    def terminal_event(self) -> dict:
        """按当前状态构造终态事件（重连时终态已滚出缓冲的兜底快照）。"""
        if self.status == "done":
            etype, data = "done", self.result or {}
        elif self.status == "cancelled":
            etype, data = "cancelled", {"message": "任务已取消"}
        else:
            etype, data = "error", {"message": self.error or "任务执行失败"}
        return {"seq": self.current_seq(), "type": etype, "data": data, "ts": time.time()}


class JobManager:
    """全局任务注册表；每个任务在独立守护线程中执行。

    已结束任务保留有限数量（运行中任务永不淘汰），避免长期运行后内存持续增长。
    """

    #: 终态任务保留上限（超出后按完成顺序淘汰最旧的）
    MAX_FINISHED_JOBS = 100

    def __init__(self):
        self._jobs: Dict[str, Job] = {}
        self._lock = threading.Lock()
        self._counter = itertools.count(1)
        self._finished: "collections.deque" = collections.deque()

    def create(self, kind: str, name: str, func: Callable[[Job], Any]) -> str:
        """创建并启动任务，返回 job_id。"""
        with self._lock:
            jid = f"{kind}-{next(self._counter)}"
            job = Job(jid, kind, name)
            self._jobs[jid] = job
            self._prune_finished_locked()
        job.publish("started", {"kind": kind, "name": name})
        thread = threading.Thread(
            target=self._run, args=(job, func), daemon=True, name=f"job-{jid}"
        )
        thread.start()
        return jid

    def get(self, jid: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(jid)

    def cancel(self, jid: str) -> bool:
        """置位取消事件；模块在回调或执行循环中响应并终止。"""
        job = self.get(jid)
        if job is None:
            return False
        job.cancel_event.set()
        return True

    def _prune_finished_locked(self) -> None:
        """淘汰超出保留上限的终态任务（仅移除已登记完成的任务）。"""
        while len(self._finished) > self.MAX_FINISHED_JOBS:
            old = self._finished.popleft()
            self._jobs.pop(old, None)

    def _mark_finished(self, job: Job) -> None:
        with self._lock:
            if job.id in self._jobs:
                self._finished.append(job.id)
            self._prune_finished_locked()

    def _run(self, job: Job, func: Callable[[Job], Any]) -> None:
        try:
            result = func(job)
            if job.cancel_event.is_set():
                job.status = "cancelled"
                job.publish("cancelled", {"message": "任务已取消"})
            else:
                job.status = "done"
                job.result = result or {}
                job.publish("done", result or {})
        except JobCancelled:
            job.status = "cancelled"
            job.publish("cancelled", {"message": "任务已取消"})
        except KeyboardInterrupt:
            job.status = "cancelled"
            job.publish("cancelled", {"message": "任务已取消"})
        except Exception as exc:  # noqa: BLE001 - 统一兜底并返回友好信息
            job.status = "error"
            job.error = str(exc)
            job.publish("error", {"message": str(exc)})
        finally:
            self._mark_finished(job)


#: 全局唯一实例
manager = JobManager()


def sse_payload(item: dict) -> str:
    """将事件字典格式化为 SSE 报文。"""
    return (
        f"event: {item['type']}\n"
        f"data: {json.dumps(item['data'], ensure_ascii=False)}\n\n"
    )
