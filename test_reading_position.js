'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync(__dirname+'/reading-position.js','utf8');
function emitter(target={}) {
  const listeners=new Map();
  target.addEventListener=(name,fn)=>{
    if(!listeners.has(name))listeners.set(name,[]);
    listeners.get(name).push(fn);
  };
  target.emit=(name,event={})=>{for(const fn of listeners.get(name)||[])fn({type:name,...event});};
  return target;
}
function browser(storage=new Map(),{shift=0,hash='',brokenStorage=false}={}) {
  let fontReady;
  const frames=new Map();let frameId=0;
  const controls={'sync':emitter({checked:true}),'word-diff':emitter({checked:true}),'show-original':emitter({checked:true})};
  const classes=new Set();
  const document=emitter({readyState:'loading',visibilityState:'visible',
    fonts:{ready:new Promise(resolve=>fontReady=resolve)},
    body:{classList:{toggle(name,enabled){if(enabled)classes.add(name);else classes.delete(name);}}}});
  const panes=[0,1].map(side=>{
    const pane=emitter({scrollTop:0,scrollHeight:9000,clientHeight:500,
      getBoundingClientRect(){return {top:0};}});
    pane.blocks=[['a',0,1000],['b',1000+shift,1000+shift],['c',4000+shift,2000]].map(([id,y,height])=>({
      dataset:{block:id},offsetHeight:height,
      getBoundingClientRect(){return {top:y-pane.scrollTop};},side,y
    }));
    pane.querySelectorAll=()=>pane.blocks;
    return pane;
  });
  document.getElementById=id=>controls[id]||panes.flatMap(p=>p.blocks).find(b=>(b.side?'proposed-':'original-')+b.dataset.block===id);
  const window=emitter({location:{hash},localStorage:{
    getItem(key){if(brokenStorage)throw Error('disabled');return storage.get(key)||null;},
    setItem(key,value){if(brokenStorage)throw Error('disabled');storage.set(key,value);}},
    requestAnimationFrame(fn){frames.set(++frameId,fn);return frameId;},
    cancelAnimationFrame(id){frames.delete(id);}});
  vm.runInNewContext(code,{window,Promise,console});
  const focus=[];
  window.ReadingPosition.restorePreferences(document);
  const controller=window.ReadingPosition.mount({document,panes,initialBlock:'b',
    focusBoth(id){focus.push(id);for(const pane of panes)pane.scrollTop=pane.blocks.find(b=>b.dataset.block===id).y;},
    onRestore(pane){window.restoredPane=pane;}});
  function flush() {const pending=[...frames.values()];frames.clear();for(const fn of pending)fn();}
  async function settle() {
    for(let i=0;i<8;i++){await Promise.resolve();flush();}
    await controller.ready;
  }
  async function load() {document.readyState='complete';window.emit('load');fontReady();await settle();}
  return {window,document,panes,controls,focus,controller,flush,load,fontReady,classes,storage};
}
(async()=>{
  const first=browser();
  assert.equal(first.focus.length,0);
  first.window.emit('load');
  await Promise.resolve();first.flush();
  assert.equal(first.focus.length,0,'wait for fonts as well as images/load');
  await first.load();assert.deepEqual(first.focus,['b']);
  first.controls.sync.checked=false;first.controls.sync.emit('change');
  first.controls['word-diff'].checked=false;first.controls['word-diff'].emit('change');
  first.panes[0].scrollTop=1420;first.panes[0].emit('scroll');
  first.panes[1].scrollTop=4600;first.panes[1].emit('scroll');
  // Save synchronously on reload, even before a queued scroll callback runs.
  first.window.emit('pagehide');
  const reload=browser(first.storage,{shift:800});
  assert.equal(reload.controls.sync.checked,false);
  assert.equal(reload.controls['word-diff'].checked,false);
  assert(reload.classes.has('words-off'));
  await reload.load();
  assert.deepEqual(reload.focus,[],'saved reading position overrides the newly selected review paragraph');
  assert.equal(reload.panes[0].scrollTop,1800+.42*1800,'retain position within the same paragraph after upstream edits');
  assert.equal(reload.panes[1].scrollTop,5400,'restore the independently scrolled proposed pane');
  assert.equal(reload.window.restoredPane,reload.panes[1]);
  reload.panes[0].scrollTop=2010;reload.panes[0].emit('scroll');reload.flush();
  const again=browser(first.storage,{shift:800});await again.load();
  assert.equal(again.panes[0].scrollTop,2010,'save while reading, not only on page close');
  const linked=browser(first.storage,{hash:'#c'});await linked.load();
  assert.deepEqual(linked.focus,['c'],'a new explicit fragment can still navigate');
  linked.panes[0].scrollTop=4400;linked.panes[0].emit('scroll');linked.window.emit('pagehide');
  const sameHash=browser(first.storage,{hash:'#c'});await sameHash.load();
  assert.deepEqual(sameHash.focus,[],'refreshing the same fragment must not reset reading position');
  assert.equal(sameHash.panes[0].scrollTop,4400);
  sameHash.panes[1].scrollTop=8500;sameHash.panes[1].emit('scroll');
  sameHash.document.visibilityState='hidden';sameHash.document.emit('visibilitychange');
  const bottom=browser(first.storage,{shift:800});await bottom.load();
  assert.equal(bottom.panes[1].scrollTop,8500,'retain end-of-document position');
  const removed=browser(first.storage);removed.panes[0].blocks=removed.panes[0].blocks.filter(b=>b.dataset.block!=='c');
  await removed.load();assert(Number.isFinite(removed.panes[0].scrollTop),'missing anchors fall back to overall progress');
  const interrupted=browser();interrupted.document.emit('wheel');interrupted.panes[0].scrollTop=2345;
  await interrupted.load();assert.equal(interrupted.panes[0].scrollTop,2345);assert.deepEqual(interrupted.focus,[]);
  const disabled=browser(new Map(),{brokenStorage:true});await disabled.load();assert.deepEqual(disabled.focus,['b']);
  const corrupt=browser(new Map([['autocusum:reading-position:v1','{broken']]));await corrupt.load();assert.deepEqual(corrupt.focus,['b']);
  console.log('Reading position: refresh, independent panes, layout changes, preferences, load timing, links, missing anchors and unavailable storage passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
