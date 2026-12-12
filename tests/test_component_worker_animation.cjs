const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(require('node:path').join(__dirname,'../manual-tests/worker-cloud-tunnel/worker.js'),'utf8');
function drawing(now) {
  const gradient={addColorStop(){}};
  const ctx={createRadialGradient:()=>gradient,beginPath(){},arc(){},fill(){},clearRect(){},save(){},restore(){},translate(){},rotate(){},scale(){},drawImage(){},fillRect(){}};
  const context={onmessage:null,console,Math,Date:{now:()=>context.now},performance:{now:()=>context.now},now,
    OffscreenCanvas:class {getContext(){return ctx;}},
    setTimeout:()=>1,clearTimeout(){},setInterval(){},postMessage(){}};
  vm.createContext(context);vm.runInContext(source,context);
  const state={width:1280,height:720,visible:true,animate:true,speed:15,rotation:.5,opening:.65,colors:{background:'#05080c'},
    timeline:{phase:.25,spin:1,phase_rate:.01,spin_rate:.02,timestamp_ms:5000}};
  context.onmessage({data:{type:'init',canvas:{getContext:()=>ctx},state}});
  return {context,state,read:name=>vm.runInContext(name,context),update:state=>context.onmessage({data:{type:'state',state}})};
}
const preview=drawing(5000),obs=drawing(9000);
preview.context.now=9000;vm.runInContext('tick()',preview.context);
assert.equal(preview.read('clock'),obs.read('clock'));
assert.equal(preview.read('spin'),obs.read('spin'));
obs.update({...obs.state,visible:false});obs.context.now=12000;
obs.update({...obs.state,visible:true});
preview.context.now=12000;vm.runInContext('tick()',preview.context);
assert.equal(preview.read('clock'),obs.read('clock'));
assert.equal(preview.read('spin'),obs.read('spin'));
const paused={...obs.state,animate:false,timeline:{phase:.32,spin:1.14,phase_rate:0,spin_rate:0,timestamp_ms:12000}};
obs.update(paused);obs.context.now=60000;obs.update(paused);
assert.equal(obs.read('clock'),.32);assert.equal(obs.read('spin'),1.14);
console.log('PASS: independently started Preview/OBS workers share phase and spin');
console.log('PASS: inactive layer resumes current phase; Animate off holds position');
