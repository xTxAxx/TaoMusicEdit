const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../static/js/app.js"), "utf8");
const settle = () => new Promise(setImmediate);

function trimQueueHarness() {
  const elements = new Map();
  const tasks = [];
  const submissions = [];
  const cancellations = [];
  const statuses = [];
  const timers = [];
  const field = (id) => {
    if (!elements.has(id)) elements.set(id, {});
    return elements.get(id);
  };

  const context = vm.createContext({
    document: { getElementById: field, addEventListener() {} },
    setTimeout: (callback) => timers.push(callback),
    fetch: (url, options) => {
      assert.equal(url, "/api/trim");
      assert.equal(options.signal, undefined);
      return new Promise((resolve) => submissions.push({
        payload: JSON.parse(options.body), resolve: (data) => resolve({ json: async () => data }),
      }));
    },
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
    fetchJsonTimeout: (url) => {
      if (url.endsWith("/cancel")) {
        cancellations.push(url);
        return Promise.resolve({ ok: true });
      }
      return new Promise((resolve, reject) => statuses.push({ url, resolve, reject }));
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
    assert.equal(statuses.at(-1).url, `/api/jobs/${id}?since=0`);
    return async (status, data = {}) => {
      statuses.at(-1).resolve({ ok: true, status, ...data });
      await settle();
    };
  };
  return { context, tasks, submissions, cancellations, statuses, timers, select, start, field };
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
  await first("done", { result: { ok: true } });
  assert.equal(submissions.length, 2);
  assert.deepEqual(submissions[1].payload, {
    path: "second.mp4", output_dir: "second-output", params: { start_value: "701", reencode: true },
    defer_media_validation: true,
  });
  submissions[1].resolve({ ok: false, message: "终点必须大于起点" });
  await settle();
  assert.equal(tasks[1].status, "fail");
  assert.equal(submissions[2].payload.path, "third.mp4");
  const third = await start(2);
  await third("done", { result: { ok: true } });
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

  await first("cancelled");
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
  await first("cancelled");
  assert.equal(submissions.length, 1);
  assert.equal(field("btnTrimLabel").textContent, "裁剪并导出");
});

test("four exports complete in order despite temporary status timeouts", async () => {
  const { context, tasks, submissions, statuses, timers, select, start } = trimQueueHarness();
  const names = ["first.mp4", "second.mp4", "third.mp4", "fourth.mp4"];
  for (const name of names) {
    select(name, "761");
    context.runTrim();
  }
  for (const [index, name] of names.entries()) {
    assert.equal(submissions.length, index + 1);
    assert.equal(submissions[index].payload.path, name);
    const complete = await start(index);
    if (index === 0 || index === 2) {
      await complete("running", { events: [{ seq: 1, type: "started" }] });
      for (let attempts = 0; attempts < 3; attempts++) {
        timers.shift()();
        assert.equal(statuses.at(-1).url, `/api/jobs/trim-${index + 1}?since=1`);
        statuses.at(-1).reject(new Error("status request timed out"));
        await settle();
        assert.equal(submissions.length, index + 1);
      }
      assert.match(tasks[index]._el.detail.textContent, /重连/);
      timers.shift()();
    }
    await complete("done", { result: { ok: true } });
  }
  assert.deepEqual(tasks.map((task) => task.status), names.map(() => "success"));
});
