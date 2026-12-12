const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/index.html'),'utf8');
for(const match of source.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g))new vm.Script(match[1]);
for(const retired of ['gentleRainDrops','gentle-rain-layer','background-quiet_clouds','--rain-motion-duration'])
 assert(!source.includes(retired),`Retired native effect remains: ${retired}`);
const native=source.match(/const builtinBackgroundIds = (\[[^;]+\]);/);
assert.deepEqual(JSON.parse(native[1]),['transparent','single_color','two_color_gradient','gradient']);
// Native Rain used these helpers too. Image readability must retain them.
const context={};vm.createContext(context);
for(const name of ['hexToRgb','hexRgbArray','relativeLuminance','luminanceContrastRatio','imageTextCandidateScore']){
 const start=source.indexOf(`function ${name}(`);assert(start>=0,name);
 const end=source.indexOf('\n}',start)+2;vm.runInContext(source.slice(start,end),context);
}
assert.equal(context.relativeLuminance('#000000'),0);
assert.equal(context.relativeLuminance('#FFFFFF'),1);
assert.equal(context.imageTextCandidateScore('#FFFFFF',[0,0]).safe,1);
assert.equal(context.imageTextCandidateScore('#000000',[0,0]).safe,0);
console.log('PASS: renderer syntax, retired native layers removed, retained native IDs and image-text contrast helpers.');
