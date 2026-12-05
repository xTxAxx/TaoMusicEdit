const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

function loadTrimForm() {
  const fields = new Map(Object.entries({
    start_mode: "frame", start_value: "761", start_offset: "0",
    end_mode: "frame", end_value: "800",
  }).map(([key, value]) => [`param-${key}`, Object.assign(new EventTarget(), {
    value, validity: { badInput: false }, closest: () => null,
  })]));
  const video = { fps: 30, trim_fps: 30000 / 1001, nb_frames: 3000, duration: 101 };
  const context = vm.createContext({
    video, Event, document: { getElementById: (id) => fields.get(id), addEventListener() {} },
  });
  for (const file of ["params.js", "app.js"]) {
    const source = fs.readFileSync(path.join(__dirname, "../static/js", file), "utf8");
    vm.runInContext(source, context, { filename: file });
  }
  vm.runInContext("state.video = video; initTrimRangeControls();", context);
  const field = (key) => fields.get(`param-${key}`);
  const changeMode = (edge, mode) => {
    const select = field(`${edge}_mode`);
    select.value = mode;
    select.dispatchEvent(new Event("change"));
  };
  return { field, changeMode, video, context };
}

test("switching frame and seconds modes converts both endpoints at trim FPS", () => {
  const { field, changeMode, video } = loadTrimForm();
  field("start_offset").value = "10";
  for (const [edge, frame] of [["start", 761], ["end", 800]]) {
    changeMode(edge, "timestamp");
    assert.equal(Number(field(`${edge}_value`).value), (frame - 1) / video.trim_fps);
    changeMode(edge, "frame");
    assert.equal(field(`${edge}_value`).value, String(frame));
  }
  assert.equal(field("start_offset").value, "10");
  changeMode("end", "none");
  assert.equal(field("end_value").value, "");
  assert.equal(field("end_value").disabled, true);
});

test("first frame converts to valid zero seconds and back", () => {
  const { field, changeMode, context, video } = loadTrimForm();
  field("start_value").value = "1";
  changeMode("start", "timestamp");
  assert.equal(field("start_value").value, "0");
  assert.equal(context.validateTrim({ video }).errors.length, 0);
  changeMode("start", "frame");
  assert.equal(field("start_value").value, "1");
});

test("offset moves the effective start without changing the base", () => {
  const { field, changeMode, context, video } = loadTrimForm();
  for (const mode of ["frame", "timestamp"]) {
    changeMode("start", mode);
    const base = field("start_value").value;
    assert.equal(context.readTrimPoint(video, mode, base, 10).frameOneBased, 771);
    assert.equal(context.readTrimPoint(video, mode, base, -10).frameOneBased, 751);

    field("start_offset").value = "39";
    assert.equal(context.validateTrim({ video }).errors.length, 1);
    field("start_offset").value = "-761";
    assert.equal(context.validateTrim({ video }).errors.length, 1);
    field("start_offset").value = "-10";
    assert.equal(context.validateTrim({ video }).errors.length, 0);
    assert.equal(field("start_value").value, base);
  }
});

test("clearing a video's range keeps the shared offset and saves it", async () => {
  const { field, context } = loadTrimForm();
  field("start_offset").value = "-10";
  context.clearTrimRange();
  assert.equal(field("start_value").value, "");
  assert.equal(field("start_offset").value, "-10");

  const requests = [];
  context.fetch = async (url, options) => { requests.push([url, JSON.parse(options.body)]); };
  await context.saveSettings();
  assert.equal(requests[0][0], "/api/settings");
  assert.deepEqual(requests[0][1].trimmer, { start_offset: -10 });
});

test("batch sends original detections and retries keep the submitted offset", async () => {
  const { field, context } = loadTrimForm();
  const requests = [];
  const tasks = [];
  const fetchResponse = async (url, options) => {
    requests.push([url, JSON.parse(options.body)]);
    return { ok: true, job_id: url };
  };
  Object.assign(context, {
    fetch: async (...args) => ({ json: () => fetchResponse(...args) }),
    fetchJsonTimeout: fetchResponse,
    validateDetectResults: async () => {},
    addTask: (col, path, payload) => {
      const task = { col, path, payload };
      tasks.push(task);
      return task;
    },
    updateActions() {}, updateTaskActions() {}, openSSE() {}, setTaskRunning() {}, pollRetryJob() {},
  });
  vm.runInContext(`
    state.sel = new Set(["first.mp4", "second.mp4"]);
    state.outputDir = "out";
    state.batchDetectResults = {
      "first.mp4": { detected: true, frame: 760 },
      "second.mp4": { detected: true, frame: 900 },
    };
  `, context);
  field("start_offset").value = "-10";
  await context.runBatchTrim();
  assert.equal(requests[0][0], "/api/batch/trim");
  assert.deepEqual(requests[0][1].params, { start_offset: -10 });
  assert.deepEqual(requests[0][1].files, [
    { path: "first.mp4", frame: 761 }, { path: "second.mp4", frame: 901 },
  ]);

  field("start_offset").value = "5";
  await context.launchRetryJob(tasks[1]);
  assert.equal(requests[1][0], "/api/trim");
  assert.deepEqual(requests[1][1].params, { start_mode: "frame", start_value: 901, start_offset: -10 });
});
