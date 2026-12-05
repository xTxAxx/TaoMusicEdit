const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../static/js/app.js"), "utf8");
const settle = () => new Promise(setImmediate);

function trimQueueHarness() {
  const elements = new Map();
  const streams = new Map();
  const tasks = [];
  const submissions = [];
  const cancellations = [];
  const field = (id) => {
    if (!elements.has(id)) elements.set(id, {});
    return elements.get(id);
  };

  class FakeEventSource extends EventTarget {
    constructor(url) {
      super();
      streams.set(url.split("/").at(-2), this);
    }
    send(type, data) { this.dispatchEvent(new MessageEvent(type, { data: JSON.stringify(data) })); }
    close() { this.closed = true; }
  }

  const context = vm.createContext({
    document: { getElementById: field, addEventListener() {} },
    EventSource: FakeEventSource,
  });
  vm.runInContext(source, context, { filename: "app.js" });
  const state = vm.runInContext("state", context);
  state.video = {};
  state.outputWritable = true;
  Object.assign(context, {
    validateTrim: () => ({ errors: [], params: {
      start_value: field("param-start_value").value,
      reencode: !!field("param-reencode").checked,
    } }),
    fetchJsonTimeout: (url, opts) => {
      if (url === "/api/trim") {
        return new Promise((resolve) => submissions.push({ payload: JSON.parse(opts.body), resolve }));
      }
      cancellations.push(url);
      return Promise.resolve({ ok: true });
    },
    addTask: (col, path, payload) => {
      const task = { col, path, name: path, payload, status: "pending", jobId: null,
        _el: { detail: {}, interrupt: {}, retry: {}, del: {} } };
      tasks.push(task);
      return task;
    },
    setTaskRunning: (task) => { task.status = "running"; context.updateTaskActions(task); },
    finalizeTask: (task, status) => { task.status = status; context.updateTaskActions(task); },
    collapseBatch() {},
  });

  const select = (name, start, output = "out", reencode = false) => {
    state.currentVideo = name;
    state.outputDir = output;
    field("outputPath").value = output;
    field("param-start_value").value = start;
    field("param-reencode").checked = reencode;
    context.updateActions();
  };
  const start = async (index) => {
    const id = `trim-${index + 1}`;
    submissions[index].resolve({ ok: true, job_id: id });
    await settle();
    return streams.get(id);
  };
  return { context, tasks, submissions, cancellations, select, start, field };
}

test("single-video export queues other videos in order with their original settings", async () => {
  const { context, tasks, submissions, select, start, field } = trimQueueHarness();
  select("first.mp4", "761");
  context.runTrim();
  select("second.mp4", "701", "second-output", true);
  assert.equal(field("btnTrim").disabled, false);
  assert.equal(field("btnTrimLabel").textContent, "加入队列");
  context.runTrim();
  assert.equal(field("btnTrim").disabled, true);
  assert.equal(tasks[1]._el.interrupt.disabled, false);
  context.runTrim();
  select("third.mp4", "51");
  context.runTrim();
  assert.equal(tasks.length, 3);
  assert.equal(submissions.length, 1);

  const first = await start(0);
  first.send("done", { ok: true });
  assert.equal(first.closed, true);
  assert.equal(submissions.length, 2);
  assert.deepEqual(submissions[1].payload, {
    path: "second.mp4", output_dir: "second-output", params: { start_value: "701", reencode: true },
  });
  submissions[1].resolve({ ok: false, message: "终点必须大于起点" });
  await settle();
  assert.equal(tasks[1].status, "fail");
  assert.equal(submissions[2].payload.path, "third.mp4");
  const third = await start(2);
  third.send("done", { ok: true });
  assert.equal(field("btnTrimLabel").textContent, "裁剪并导出");
  assert.equal(field("btnTrim").disabled, false);
});

test("cancelling a waiting export removes it and the next export waits for active cancellation", async () => {
  const { context, tasks, submissions, cancellations, select, start } = trimQueueHarness();
  for (const name of ["first.mp4", "second.mp4", "third.mp4"]) {
    select(name, "761");
    context.runTrim();
  }
  const first = await start(0);
  context.interruptTask(tasks[1]);
  assert.equal(tasks[1].status, "cancelled");
  assert.deepEqual(cancellations, []);
  context.interruptTask(tasks[0]);
  assert.deepEqual(cancellations, ["/api/jobs/trim-1/cancel"]);
  assert.equal(submissions.length, 1);

  first.send("cancelled", {});
  assert.equal(submissions[1].payload.path, "third.mp4");
});

test("cancel all clears waiting exports even while the active request is starting", async () => {
  const { context, tasks, submissions, cancellations, select, start, field } = trimQueueHarness();
  for (const name of ["first.mp4", "second.mp4"]) {
    select(name, "761");
    context.runTrim();
  }
  context.interruptColumnAll("trim");
  assert.equal(tasks[0].cancelling, true);
  assert.equal(tasks[1].status, "cancelled");
  assert.equal(field("btnTrim").disabled, false);
  assert.deepEqual(cancellations, []);

  const first = await start(0);
  assert.deepEqual(cancellations, ["/api/jobs/trim-1/cancel"]);
  first.send("cancelled", {});
  assert.equal(submissions.length, 1);
  assert.equal(field("btnTrimLabel").textContent, "裁剪并导出");
});
