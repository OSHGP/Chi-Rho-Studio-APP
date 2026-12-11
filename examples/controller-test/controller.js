'use strict';
(() => {
  let ready=false, signature='', revision=1, mode='All controls';
  let destination='overview', cities=true, era='early';
  const destinations={'stop-a':[150,160,340,240], 'stop-b':[520,160,340,240], 'stop-c':[330,320,340,240]};
  function paint(){
    document.getElementById('diagram').setAttribute('viewBox',(destinations[destination]||[0,0,1000,600]).join(' '));
    document.getElementById('cities').style.display=cities?'':'none';
    document.getElementById('land').setAttribute('fill',era==='early'?'#96b68b':'#c4a77a');
    document.getElementById('status').textContent=`${destination} | Cities ${cities?'on':'off'} | ${era}`;
  }
  const tree=()=>({type:'tree',id:'places',label:'Prepared destinations',current:destination==='overview'?null:destination,nodes:[
    {id:'collection',label:'Collections',children:[{id:'regions',label:'Regions',children:[
      {id:'north',label:'North',children:[{id:'stop-a',label:'Stop A',icon:'pin'},{id:'stop-b',label:'Stop B',icon:'pin'},{id:'closed',label:'Unavailable stop',enabled:false}]},
      {id:'south',label:'South',children:[{id:'stop-c',label:'Stop C',icon:'pin'}]}
    ]}]}
  ]});
  function getState(){
    if(!ready)throw Error('Awaiting initial CRS scene settings');
    let controls;
    if(mode==='Tree only')controls=[tree()];
    else if(mode==='Buttons only')controls=[{type:'button',id:'overview',label:'Overview',icon:'map'},
      ...Object.keys(destinations).map((id,i)=>({type:'button',id,label:`Stop ${'ABC'[i]}`,icon:'pin'}))];
    else controls=[{type:'button',id:'overview',label:'Overview',icon:'map'},tree(),
      {type:'checkbox',id:'cities',label:'Cities',value:cities},
      {type:'select',id:'era',label:'Historical period',value:era,options:[
        {id:'early',label:'Early'},{id:'late',label:'Late'},{id:'future',label:'Unavailable',enabled:false}]}];
    return {version:2,title:'Controller Test -- '+mode,revision:'menu-'+revision,controls};
  }
  function activate(id,value){
    if(!ready)throw Error('Not ready');
    if(id==='overview' && mode!=='Tree only' && value===undefined)destination='overview';
    else if(Object.hasOwn(destinations,id) && value===undefined)destination=id;
    else if(mode==='All controls' && id==='cities' && typeof value==='boolean')cities=value;
    else if(mode==='All controls' && id==='era' && ['early','late'].includes(value))era=value;
    else throw Error('Unavailable action or invalid value');
    revision++;paint();
  }
  window.ChiRhoOperatorControls={version:2,getState,activate};
  window.ChiRhoViewState={version:1,schema:'controller-demo-v1',capture(){
    if(!ready)throw Error('Not ready');
    return {destination,cities,era};
  },restore(value){
    if(!ready || !value || !['overview',...Object.keys(destinations)].includes(value.destination)
      || typeof value.cities!=='boolean' || !['early','late'].includes(value.era))throw Error('Invalid view');
    destination=value.destination;cities=value.cities;era=value.era;revision++;paint();
  }};
  window.addEventListener('message',event=>{
    if(event.source!==window && event.source!==window.parent)return;
    const data=event.data;
    if(data?.type!=='chi-rho-scene-state' || data.schema!=='chi-rho-studio.scene-state'
        || data.version!==1 || !data.controls || typeof data.controls!=='object')return;
    const values=data.controls;
    const next=JSON.stringify([values.layout,values.start,values.cities,values.era]);
    if(next===signature)return;
    signature=next;
    mode=['All controls','Tree only','Buttons only'].includes(values.layout)?values.layout:'All controls';
    destination=['overview',...Object.keys(destinations)].includes(values.start)?values.start:'overview';
    cities=typeof values.cities==='boolean'?values.cities:true;
    era=['early','late'].includes(values.era)?values.era:'early';
    ready=true;revision++;paint();
  });
})();
