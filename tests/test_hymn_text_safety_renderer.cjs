const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm'), path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/index.html'),'utf8');
for(const script of source.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)) new vm.Script(script[1]);
const context={};vm.createContext(context);
vm.runInContext(source.slice(source.indexOf('function escapeHtml('),source.indexOf('function hexToRgb('))+
  source.slice(source.indexOf('let renderWordSerial ='),source.indexOf('function hymnFooterText(')),context);
const payload='<script>alert(1)</script> <style>body{display:none}</style> <img src="https://example.invalid/probe" onerror="alert(1)"> [click](javascript:alert(1)) ![image](https://example.invalid/image) &lt;script&gt;';
for(const verse of [{text:payload}, {hymn_title_page:true}]) {
 const rendered=context.renderHymnSection(verse,{direction:'ltr',hymn_title:payload,hymn_number_label:payload,hymn_title_page_mode:'title_and_number'});
 assert(!/<(?:script|style|img|a|iframe)\b/i.test(rendered));
 assert(rendered.includes('&lt;script&gt;'));assert(rendered.includes('&lt;img'));
}
console.log('PASS: production hymn lyrics/title/number markup is escaped, links/images stay inert; complete renderer syntax.');
