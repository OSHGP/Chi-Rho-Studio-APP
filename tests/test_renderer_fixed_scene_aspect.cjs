"use strict";
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const path = require("node:path");
const root = process.argv[2] || path.join(__dirname, "..");
const html = fs.readFileSync(path.join(root, "templates/standard_renderer/index.html"), "utf8");
const start = html.indexOf("function applyAspectRatio(state) {");
const end = html.indexOf("function resolvedMediaFullscreen(", start);
assert(start >= 0 && end > start, "Find the real aspect-ratio implementation");
const aspectLogic = html.slice(start, end);

// Saved 4:3 selections remain readable, but they never change logical layout.
for (const role of ["presentation", "preview", "settings-preview", "output"]) {
  for (const presentation_aspect_ratio of ["16:9", "4:3"]) {
    const vars = {};
    const stage = {dataset: {}};
    let fitRequests = 0;
    const context = {
      role,
      stage,
      document: {documentElement: {style: {
        setProperty: (key, value) => { vars[key] = value; }
      }}},
      fitStage() {},
      requestAnimationFrame(fn) { assert.equal(typeof fn, "function"); fitRequests++; },
    };
    vm.createContext(context);
    vm.runInContext(aspectLogic, context);
    context.applyAspectRatio({presentation_aspect_ratio, aspect_ratio: "4:3", settings_preview_as_presentation: true});
    assert.equal(stage.dataset.aspectRatio, "16:9", `${role} ${presentation_aspect_ratio}`);
    assert.equal(vars["--stage-width"], "1920px", `${role} ${presentation_aspect_ratio}`);
    assert.equal(vars["--stage-height"], "1080px", `${role} ${presentation_aspect_ratio}`);
    assert.equal(fitRequests, 1, `${role} ${presentation_aspect_ratio}`);
  }
}
console.log("PASS: all renderer roles retain the 1920x1080 logical scene with saved 4:3 settings");
