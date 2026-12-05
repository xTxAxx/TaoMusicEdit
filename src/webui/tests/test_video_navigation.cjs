const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../static/js/app.js"), "utf8");

function navigationHarness() {
  const opened = [];
  const scrolled = [];
  const focused = [];
  const paths = ["first.mp4", "folder/hidden.mp4", "second.mp4"];
  const rows = paths.map((path) => ({
    querySelector: (selector) => selector === ".tree-row.file"
      ? { dataset: { path } }
      : { focus: () => focused.push(path) },
    closest: (selector) => selector === ".tree-dir:not(.open)" && path.includes("/"),
    scrollIntoView: () => scrolled.push(path),
  }));
  const context = vm.createContext({
    document: { addEventListener() {}, querySelectorAll: () => rows },
  });
  vm.runInContext(source, context, { filename: "app.js" });
  const state = vm.runInContext("state", context);
  context.selectVideo = (path) => { state.currentVideo = path; opened.push(path); };
  const press = (key, options = {}) => {
    const event = { key, preventDefault() { this.defaultPrevented = true; }, ...options };
    context.onVideoNavigationKey(event);
    return !!event.defaultPrevented;
  };
  return { state, opened, scrolled, focused, press };
}

test("PageUp and PageDown follow the visible library order without wrapping", () => {
  const { state, opened, scrolled, focused, press } = navigationHarness();
  state.sel.add("folder/hidden.mp4");
  assert.equal(press("PageDown"), true);
  press("PageDown");
  press("PageDown");
  press("PageUp", { target: { closest: (selector) => selector === "#fileTree .tree-open" } });
  press("PageUp");
  assert.deepEqual(opened, ["first.mp4", "second.mp4", "first.mp4"]);
  assert.deepEqual(scrolled, opened);
  assert.deepEqual(focused, ["first.mp4"]);
  assert.deepEqual([...state.sel], ["folder/hidden.mp4"]);
});

test("navigation keeps the position of a current video inside a collapsed folder", () => {
  const { state, opened, press } = navigationHarness();
  state.currentVideo = "folder/hidden.mp4";
  press("PageDown");
  state.currentVideo = "folder/hidden.mp4";
  press("PageUp");
  assert.deepEqual(opened, ["second.mp4", "first.mp4"]);
});

test("navigation ignores editing, modifiers, and held keys", () => {
  const { opened, press } = navigationHarness();
  assert.equal(press("PageDown", { target: { isContentEditable: true } }), false);
  assert.equal(press("PageDown", { target: { closest: () => true } }), false);
  assert.equal(press("PageUp", { ctrlKey: true }), false);
  assert.equal(press("PageUp", { shiftKey: true }), false);
  assert.equal(press("PageDown", { repeat: true }), true);
  assert.deepEqual(opened, []);
});
