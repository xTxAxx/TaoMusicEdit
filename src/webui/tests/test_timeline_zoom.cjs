const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class Element extends EventTarget {
  style = {};
  dataset = {};
  children = [];
  validity = { valid: true, badInput: false };
  clientWidth = 800;
  clientHeight = 0;
  paused = true;
  value = "";
  classList = { toggle() {}, remove() {} };

  set innerHTML(_) { this.children = []; }
  appendChild(child) { this.children.push(child); }
  getContext() { return { setTransform() {}, clearRect() {} }; }
  setAttribute() {}
  removeAttribute() {}
  load() {}
}

function harness() {
  const elements = new Map();
  const field = (id) => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  const requests = [];
  const video = { ok: true, duration: 200, fps: 30, width: 1920, height: 1080, nb_frames: 6000 };
  const context = vm.createContext({
    document: { getElementById: field, createElement: () => new Element(), addEventListener() {} },
    window: new EventTarget(),
    getComputedStyle: () => ({ getPropertyValue: () => "" }),
    MutationObserver: class { observe() {} },
    setTimeout: () => 1,
    clearTimeout() {},
    fetch: async (url, options) => {
      requests.push({ url, options });
      return { json: async () => url.startsWith("/api/probe?") ? video : { ok: true } };
    },
  });
  for (const script of ["params.js", "player.js", "app.js"]) {
    const source = fs.readFileSync(path.join(__dirname, "../static/js", script), "utf8");
    vm.runInContext(source, context, { filename: script });
  }
  const player = vm.runInContext("Player", context);
  player.init();
  return { context, field, player, requests };
}

function detection(time) {
  return { detected: true, timestamp: time, frame: time * 30 };
}

test("opening a cached video uses the persisted zoom and centers the detection", async () => {
  const { context, field, player, requests } = harness();
  const videoPath = "cached.mp4";
  Object.assign(context, {
    fetchCachedDetect: async () => detection(75),
    renderDetectResult() {}, showDetectResult() {}, updateActions() {},
  });
  context.restoreTimelineSettings({ timeline: { auto_zoom: 10 } });
  assert.equal(field("autoZoomFactor").value, "10");
  await player.loadVideo(videoPath);
  vm.runInContext('state.currentVideo = "cached.mp4"; state.video = Player.getInfo();', context);
  field("param-start_value").value = "1";
  await context.applyBatchResultForVideo(videoPath);

  assert.equal(field("zoomView").style.width, "80px");
  assert.equal(field("scrubMarks").children[0].style.left, "50%");
  await context.saveSettings();
  const settingsRequest = requests.find(({ url }) => url === "/api/settings");
  assert.deepEqual(JSON.parse(settingsRequest.options.body).timeline, { auto_zoom: 10 });

  await player.loadVideo("no-detection.mp4");
  player.setDetected(detection(75), videoPath, false, 10);
  assert.equal(field("zoomView").style.width, "800px");
  assert.equal(field("scrubMarks").children.length, 0);
});

test("auto zoom clamps at both edges and zero preserves manual zoom", async () => {
  const { field, player } = harness();
  const videoPath = "edges.mp4";
  await player.loadVideo(videoPath);
  for (const [time, left, mark] of [[1, "0px", "5%"], [199, "720px", "95%"]]) {
    player.setDetected(detection(time), videoPath, false, 10);
    assert.equal(field("zoomView").style.width, "80px");
    assert.equal(field("zoomView").style.left, left);
    assert.equal(field("scrubMarks").children[0].style.left, mark);
  }

  field("zoomReset").dispatchEvent(new Event("click"));
  assert.equal(field("zoomView").style.width, "800px");
  field("zoomIn").dispatchEvent(new Event("click"));
  const manuallyZoomed = field("zoomView").style.width;
  player.setDetected(detection(75), videoPath, false, 0);
  assert.equal(field("zoomView").style.width, manuallyZoomed);
  assert.equal(player.zoomToDetected(2.5), true);
  assert.equal(field("zoomView").style.width, "320px");
  assert.equal(field("scrubMarks").children[0].style.left, "50%");
});
