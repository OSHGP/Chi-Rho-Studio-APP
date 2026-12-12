'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const cpp=fs.readFileSync(path.join(__dirname,'../cef_custom_html_runtime/src/crs_cef_osr_helper.cpp'),'utf8');
const source=cpp.split('R"OPERATORJS(')[1].split(')OPERATORJS"')[0];
const context={window:{}};vm.createContext(context);const operation=vm.runInContext('('+source+')',context);
let active='overview',calls=[];
const state=()=>({version:1,title:'Journey',revision:'m1',items:[{id:'overview',label:'Overview'},{id:'hill',label:'Hill Town'},{id:'empty',label:'Empty',enabled:false}],current:active});
context.window.ChiRhoOperatorControls={version:1,getState:state,activate:async id=>{calls.push(id);active=id;}};
(async()=>{
 assert.equal((await operation({},false)).state.current,'overview');
 assert.equal((await operation({menu_revision:'m1',action:'hill'},true)).state.current,'hill');assert.deepEqual(calls,['hill']);
 for(const packet of [{menu_revision:'old',action:'overview'},{menu_revision:'m1',action:'empty'},{menu_revision:'m1',action:'missing'}])assert.equal((await operation(packet,true)).ok,false);
 assert.deepEqual(calls,['hill']);
 context.window.ChiRhoOperatorControls.activate=()=>{throw Error('failure');};assert.equal((await operation({menu_revision:'m1',action:'overview'},true)).ok,false);
 context.window.ChiRhoOperatorControls.version=2;assert.equal((await operation({},false)).ok,false);
 delete context.window.ChiRhoOperatorControls;assert.equal((await operation({},false)).ok,false);
 // Native side rejects source/document mismatches before entering this fixed operation.
 assert(cpp.includes('data->GetString("source") != frame->GetURL()'));
 assert(cpp.includes('data->GetInt("document") != operator_document_'));
 assert(cpp.includes('operator_generation_ != operator_document_'));
 assert(cpp.includes('if (!browser_ || !package_only_ || packet_json.size() > 4096) return;'));
 console.log('PASS: live operator probe/action, disabled/missing/stale actions, async confirmation, exceptions and unsupported packages; native confinement guards present.');
})().catch(e=>{console.error(e);process.exitCode=1;});
