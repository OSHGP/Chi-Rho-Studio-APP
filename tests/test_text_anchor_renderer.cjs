const fs = require('fs');
const path = require('path');
const assert = require('assert/strict');
const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const declaration = source.match(/const resolvedContentAnchor = [\s\S]*?;/)[0];
const resolve = new Function('state', 'presentationVisualRole', declaration + '\nreturn resolvedContentAnchor;');
for (const presentation of [false,true]) {
  for (const inherited of ['top','center','bottom']) {
    for (const override of ['top','center','bottom']) {
      assert.equal(resolve({content_type:'text',content_anchor:inherited,text_content_anchor:override}, () => presentation),override);
    }
    for (const unset of [undefined,'default']) {
      assert.equal(resolve({content_type:'text',content_anchor:inherited,text_content_anchor:unset}, () => presentation),inherited);
    }
  }
}
assert.equal(resolve({content_type:'text'},()=>true),'center');
assert.equal(resolve({content_type:'bible',content_anchor:'top'},()=>true),'center');
assert.equal(resolve({content_type:'hymn',content_anchor:'bottom'},()=>false),'bottom');
console.log('Text anchor: explicit overrides, per-output defaults, and Bible/Hymn behavior passed.');
