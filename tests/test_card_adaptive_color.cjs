const assert=require('assert/strict'),fs=require('fs'),vm=require('vm'),path=require('path');
const source=fs.readFileSync(path.join(__dirname,'../templates/standard_renderer/index.html'),'utf8');
const math=source.match(/const cardAdaptiveInk = \(\(\) => \{[\s\S]*?\n\}\)\(\);/)[0];
const c={};vm.createContext(c);vm.runInContext(math+'\nglobalThis.ink=cardAdaptiveInk;',c);
const ink=c.ink;
const brown=Array.from({length:64},()=>[165,110,40]);
const palette=ink.imagePalette(brown),primary=ink.adaptiveInk(brown,palette);
assert.match(primary.color,/^#[0-9a-f]{6}$/);
const complementary=ink.complementaryPalette(palette,primary.color);
assert.equal(complementary.length,2);
function lum(hex){return ink.luminance([0,2,4].map(i=>parseInt(hex.slice(i+1,i+3),16)));}
function contrast(a,b){return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);}
for (const color of [[250,250,245],[5,10,15],[165,110,40],[150,180,80]]) {
 const samples=Array.from({length:64},()=>color);
 const result=ink.adaptiveInk(samples);
 assert(contrast(lum(result.color),ink.luminance(color))>=4.5);
}
// Extract complete production functions without a browser or canvas.
function fn(name){const start=source.indexOf('function '+name+'(');let depth=0,end=source.indexOf('{',start);for(;end<source.length;end++){if(source[end]==='{')depth++;if(source[end]==='}'&&!--depth)return source.slice(start,end+1);}}
const calls=[],properties={},classes=new Set();
const env={themeColors:{text_primary:'#fefefe',text_secondary:'#cccccc'},
 stage:{style:{setProperty:(k,v)=>properties[k]=v},classList:{add:(...a)=>a.forEach(x=>classes.add(x)),remove:(...a)=>a.forEach(x=>classes.delete(x))}},
 effectivePresentationAppearance:s=>s,sceneCardImage:{id:'card'},sceneBackgroundImage:{id:'background'},textFrame:{},
 hexToRgb:()=>'',applyAdaptiveCardColor:(...a)=>calls.push(['adaptive',...a]),
 sampleImageLuminances:()=>{calls.push(['legacy']);return [];}};
vm.createContext(env);vm.runInContext(fn('resetImageAutoContrast')+'\n'+fn('applyImageAutoContrast'),env);
for(const enabled of [false,true]){
 calls.length=0;env.applyImageAutoContrast({content_type:'text',card_source:'image',card_image_url:'/card',card_adaptive_color:enabled});
 assert.equal(calls[0][0],enabled?'adaptive':'legacy');
}
calls.length=0;env.applyImageAutoContrast({content_type:'hymn',card_source:'component',card_id:'plain_panel',card_adaptive_color:true});assert.equal(calls.length,0);assert.equal(classes.has('card-adaptive-color'),false);
// A fixed Presentation Card is the surface sampled, while the item owns the toggle.
env.effectivePresentationAppearance=s=>({...s,card_source:'image',card_image_url:'/presentation-card'});
calls.length=0;env.applyImageAutoContrast({content_type:'bible',card_source:'component',card_adaptive_color:true});assert.equal(calls[0][0],'adaptive');
// Cover crop sampling maps to the visible source, stretch samples the full width.
const draws=[];
const sampling={imageContrastContext:{clearRect(){},drawImage:(...a)=>draws.push(a),getImageData:()=>({data:new Uint8Array(16*16*4).fill(255)})},imageContrastCanvas:{},themeColors:{card_background:'#000000'},hexRgbArray:()=>[0,0,0]};vm.createContext(sampling);vm.runInContext(fn('sampleAdaptiveCardColors'),sampling);
const image={complete:true,naturalWidth:200,naturalHeight:100,getBoundingClientRect:()=>({left:0,top:0,right:100,bottom:100,width:100,height:100})};
sampling.sampleAdaptiveCardColors(image,image,'cover');assert.equal(draws[0][1],50);assert.equal(draws[0][3],100);
sampling.sampleAdaptiveCardColors(image,image,'stretch');assert.equal(draws[1][1],0);assert.equal(draws[1][3],200);
// Full production renderer syntax.
for(const match of source.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/g))new vm.Script(match[1]);
console.log('Card Adaptive Color: color contrast, complement, opt-in/fallback, Presentation surface, cover/stretch and renderer syntax passed.');
