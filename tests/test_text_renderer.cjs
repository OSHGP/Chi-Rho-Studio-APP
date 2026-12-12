/* Exercise production Text DOM construction and reveal updates without CEF. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const inline = html.slice(html.indexOf('<script>') + 8, html.lastIndexOf('</script>'));
new vm.Script(inline); // Entire edited renderer must still parse.
class Element {
  constructor(tag='div') {
    this.tagName=tag;this.children=[];this.style={};this.dataset={};this.attributes={};this.className='';this.textContent='';
    this.classList={add:(...values)=>{this.className+=' '+values.join(' ');}};
  }
  appendChild(element) { this.children.push(element); }
  replaceChildren(...elements) { this.children=elements; }
  setAttribute(key,value) { this.attributes[key]=value; }
  querySelectorAll() {
    const descendants = element => element.children.flatMap(child => [child, ...descendants(child)]);
    return descendants(this).filter(child => 'textStep' in child.dataset);
  }
}
const source=html.slice(html.indexOf('function syncTextReveal('),html.indexOf('function renderHymnSection('));
const renderSignature=html.slice(html.indexOf('function renderDomSignature('),html.indexOf('function settingsMediaPlaceholderLabel('));
const content=new Element();
const context={content,document:{createElement:tag=>new Element(tag)}};
vm.createContext(context);vm.runInContext(source+renderSignature,context);
const rows=[
  {kind:'heading',level:3,step:0,tokens:[{style:'plain',text:'The Good Samaritan'}]},
  {kind:'blank',step:0,tokens:[]},
  {kind:'list',level:0,marker:'1.',step:1,tokens:[{style:'strong',text:'The question'}]},
  {kind:'list',level:1,marker:'1.',step:1,tokens:[{style:'em',text:'State the question'}]},
  {kind:'blank',step:0,tokens:[]},
  {kind:'blank',step:0,tokens:[]},
  {kind:'list',level:0,marker:'2.',step:2,tokens:[{style:'plain',text:'<img src=x onerror=alert(1)>'}]},
];
const state={content_type:'text',direction:'rtl',text_alignment:'start',text_rows:rows,text_visible_steps:0};
context.renderTextDocument(state);
const doc=content.children[0];
assert.equal(doc.dir,'rtl');assert.equal(doc.style.textAlign,'start');
const rowNodes=content.querySelectorAll();
assert.equal(rowNodes.length,rows.length);
assert.equal(doc.children[2].className,'text-list-block');
assert.equal(doc.children[2].children[0],rowNodes[2]);
assert.equal(doc.dataset.textAlign,'start');
assert.equal(rowNodes[0].attributes['aria-hidden'],'false');
assert.equal(rowNodes[2].attributes['aria-hidden'],'true');
assert.equal(rowNodes[2].children[0].dir,'ltr'); // numbering stays readable in RTL
assert.equal(rowNodes[3].children[1].children[0].tagName,'em');
assert.match(rowNodes[4].className,/text-blank/);
assert.match(rowNodes[5].className,/text-blank/);
assert.equal(rowNodes[6].children[1].children[0].tagName,'span');
assert.equal(rowNodes[6].children[1].children[0].textContent,'<img src=x onerror=alert(1)>');
context.syncTextReveal({...state,text_visible_steps:1});
assert.equal(content.children[0],doc); // cue changes retain the entire laid-out document
assert.equal(rowNodes[2].attributes['aria-hidden'],'false');
assert.equal(rowNodes[3].attributes['aria-hidden'],'false');
assert.equal(rowNodes[6].attributes['aria-hidden'],'true');
context.syncTextReveal({...state,text_visible_steps:2});
assert.equal(rowNodes[6].attributes['aria-hidden'],'false');
context.syncTextReveal(state);
assert.equal(rowNodes[2].attributes['aria-hidden'],'true');
assert.equal(rowNodes[0].attributes['aria-hidden'],'false');
assert.equal(context.renderDomSignature(state),context.renderDomSignature({...state,text_visible_steps:2}));
for (const alignment of ['left', 'center', 'right', 'start']) {
  context.renderTextDocument({...state,text_alignment:alignment});
  assert.equal(content.children[0].dataset.textAlign,alignment);
  const block=content.children[0].children[2];
  assert.equal(block.className,'text-list-block');
  assert.equal(block.children.filter(row=>row.className.includes('text-list')).length,3);
}
console.log('Text renderer: persistent DOM, grouped reveals, reverse cues, blank lines, RTL markers, literal HTML and complete renderer syntax passed.');

context.renderTextDocument({...state,text_title:'<b>Literal title</b>',text_show_title:true,text_title_alignment:'right',text_alignment:'left',text_rows:[
  {kind:'line',step:1,tokens:[{text:'Body',style:'plain'}]},
  {kind:'rule',step:2,tokens:[]},
  {kind:'line',step:2,tokens:[{text:'Both',style:'strong_em'}]},
]});
const titled=content.children[0];
assert.equal(titled.children[0].className,'text-title');
assert.equal(titled.children[0].textContent,'<b>Literal title</b>');
assert.equal(titled.children[0].style.textAlign,'right');
assert.equal(titled.style.textAlign,'left');
assert.equal(titled.children[2].children[0].tagName,'hr');
assert.equal(titled.children[3].children[0].children[0].tagName,'strong');
assert.equal(titled.children[3].children[0].children[0].children[0].tagName,'em');
context.syncTextReveal({...state,text_visible_steps:1});
assert.equal(titled.children[2].attributes['aria-hidden'],'true');
assert.equal(titled.children[3].attributes['aria-hidden'],'true');
context.syncTextReveal({...state,text_visible_steps:2});
assert.equal(titled.children[2].attributes['aria-hidden'],'false');
assert.equal(titled.children[3].attributes['aria-hidden'],'false');
context.renderTextDocument({...state,text_title:'Queue only',text_show_title:false});
assert.notEqual(content.children[0].children[0].className,'text-title');
console.log('Text title alignment, literal title, horizontal rules and combined emphasis passed.');
