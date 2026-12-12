const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const path = require("node:path");
const root = process.argv[2] || path.join(__dirname, "..");
const source = fs.readFileSync(path.join(root, "templates/standard_renderer/index.html"), "utf8");
const roles = source.slice(source.indexOf("function presentationVisualRole"), source.indexOf("const embeddedOutput"));
const geometry = source.slice(source.indexOf("function resolvedMediaFullscreen"), source.indexOf("let settingsCardSizeFeedbackKey"));
function fixture(role, ratio = "16:9") {
  const c = {role, stage: {dataset: {aspectRatio: ratio}}};
  vm.createContext(c); vm.runInContext(roles + geometry, c);
  return c;
}
for (const content_type of ["bible", "hymn"]) {
  for (const ratio of ["16:9", "4:3"]) {
    const c = fixture("presentation", ratio);
    const base = {content_type, card_size:"small", card_position:"bottom", scroll_mode:"continuous"};
    let g = c.resolvedCardGeometry(base);
    assert.equal(g.width,82); assert.equal(g.height,78); assert.equal(g.position,"center");
    for (const presentation_card_mode of ["follow","fixed"]) {
      const full = {...base,presentation_card_size:"fullscreen",presentation_card_mode};
      g = c.resolvedCardGeometry(full);
      assert.equal(g.width,100); assert.equal(g.height,100);
      assert.equal(g.position,"center"); assert.equal(g.fillEdge,false);
      assert.equal(c.continuousUsesContext(full),true);
    }
  }
}
// Settings preview uses the same audience geometry.
const settings = fixture("settings-preview");
assert.equal(settings.resolvedCardGeometry({content_type:"bible",settings_preview_as_presentation:true,presentation_card_size:"fullscreen"}).width,100);
// Preview/OBS dimensions remain theirs; context compares the selected audience size.
for (const role of ["preview","output"]) {
  const c=fixture(role);
  const state={content_type:"bible",scroll_mode:"continuous",card_size:"auto_width",card_width:35,card_height:78,presentation_card_size:"large"};
  let g=c.resolvedCardGeometry(state);
  assert.equal(g.width,35);assert.equal(g.height,78);
  assert.equal(c.continuousUsesContext(state),true);
  const full={...state,presentation_card_size:"fullscreen"};
  g=c.resolvedCardGeometry(full);
  assert.equal(g.width,35);assert.equal(g.height,78);
  assert.equal(c.continuousUsesContext(full),false);
  assert.equal(c.continuousUsesContext({...full,card_height:90}),true);
  assert.equal(c.continuousUsesContext({...full,card_size:"custom",card_width:89,card_height:100}),false);
  assert.equal(c.continuousUsesContext({...full,card_size:"custom",card_width:90,card_height:90}),true);
}
// Presentation uses its centered Large Media area; Preview/OBS retain scene geometry.
for (const ratio of ["16:9","4:3"]) {
  for (const media_kind of ["video","image","html"]) {
    const c=fixture("presentation",ratio);
    const state={content_type:"announcement",media_kind,video_mode:"framed",card_size:"custom",card_width:60,card_height:15,video_fit:"cover"};
    const framed=c.resolvedCardGeometry(state);
    assert.equal(framed.width,82);
    assert.equal(framed.height,82); // Same 16:9 Media geometry for saved 4:3 settings.
    assert.equal(framed.position,"center");
    const full={...state,presentation_card_size:"fullscreen"};
    const geometry=c.resolvedCardGeometry(full);
    assert.equal(geometry.width,100);assert.equal(geometry.height,100);
    assert.equal(geometry.position,"center");
    assert.equal(c.resolvedMediaFullscreen(full),true);
    assert.deepEqual(c.resolvedCardGeometry({...full,presentation_card_size:"large"}),framed);
    for(const role of ["preview","output"]) {
      const remote=fixture(role,ratio);
      assert.equal(remote.resolvedMediaFullscreen(full),false);
      assert.equal(remote.resolvedCardGeometry(full).width,60);
      assert.equal(remote.resolvedCardGeometry(full).height,60);
    }
    assert.equal(c.resolvedMediaFullscreen({...full,presentation_card_size:"large",video_mode:"fullscreen"}),true);
    assert.equal(state.video_mode,"framed");assert.equal(state.video_fit,"cover");
  }
}
assert.equal(settings.resolvedMediaFullscreen({content_type:"announcement",video_mode:"framed",presentation_card_size:"fullscreen",settings_preview_as_presentation:true}),true);
console.log("PASS: Presentation sizes, role independence, aspect ratios, Media override and Continuous thresholds");

console.log("PASS: audience Large/fullscreen Media and independent Preview/OBS geometry across roles and aspect ratios.");
