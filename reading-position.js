(function (root) {
  'use strict';
  const key='autocusum:reading-position:v1';
  const preferences=['sync','word-diff','show-original'];
  function read() {
    try {return JSON.parse(root.localStorage.getItem(key))||{};} catch {return {};}
  }
  function restorePreferences(document) {
    const saved=read();
    for(const id of preferences) {
      if(typeof saved[id]==='boolean')document.getElementById(id).checked=saved[id];
    }
    document.body.classList.toggle('words-off',!document.getElementById('word-diff').checked);
    applyOriginalVisibility(document);
  }
  function originalVisible(document) {
    return document.getElementById('show-original').checked;
  }
  function applyOriginalVisibility(document) {
    const visible=originalVisible(document);
    document.body.classList.toggle('original-hidden',!visible);
    document.getElementById('sync').disabled=!visible;
  }
  function mount({document,panes,focusBoth,initialBlock,onRestore}) {
    const saved=read();
    let visible=originalVisible(document);
    let ready=false,interacted=false,frame,layoutFrame,active=saved.active===1||!visible?1:0;
    let positions=Array.isArray(saved.panes)?saved.panes:[];
    const controller={restoring:true};
    const top=(block,pane)=>block.getBoundingClientRect().top-pane.getBoundingClientRect().top+pane.scrollTop;
    function capture(pane) {
      const maximum=Math.max(0,pane.scrollHeight-pane.clientHeight);
      const blocks=[...pane.querySelectorAll('.paper-block')].filter(block=>block.offsetHeight>0);
      const block=blocks.filter(block=>top(block,pane)<=pane.scrollTop+1).at(-1)||blocks[0];
      return {
        block:block?.dataset.block,
        fraction:block?(pane.scrollTop-top(block,pane))/block.offsetHeight:0,
        progress:maximum?pane.scrollTop/maximum:0,
        bottom:maximum>0&&maximum-pane.scrollTop<1
      };
    }
    function save() {
      if(!ready||controller.restoring)return;
      positions=panes.map((pane,index)=>index===0&&!visible?positions[index]||{}:capture(pane));
      const state={panes:positions,active,hash:root.location.hash};
      for(const id of preferences)state[id]=document.getElementById(id).checked;
      try {root.localStorage.setItem(key,JSON.stringify(state));} catch { /* Storage may be disabled. */ }
    }
    function scheduleSave() {
      root.cancelAnimationFrame(frame);
      frame=root.requestAnimationFrame(save);
    }
    function restorePositions() {
      panes.forEach((pane,index)=>{
        if(index===0&&!visible)return;
        const position=positions[index]||{};
        const block=[...pane.querySelectorAll('.paper-block')].find(block=>block.dataset.block===position.block);
        const maximum=Math.max(0,pane.scrollHeight-pane.clientHeight);
        let y=Number.isFinite(position.progress)?position.progress*maximum:0;
        if(block&&Number.isFinite(position.fraction))y=top(block,pane)+position.fraction*block.offsetHeight;
        pane.scrollTop=Math.max(0,Math.min(maximum,position.bottom?maximum:y));
      });
    }
    controller.preserveLayout=change=>{
      positions=panes.map((pane,index)=>index===0&&!visible?positions[index]||{}:capture(pane));
      controller.restoring=true;
      change();
      visible=originalVisible(document);
      restorePositions();
      if(!visible)active=1;
      onRestore(panes[active]);
      root.cancelAnimationFrame(layoutFrame);
      layoutFrame=root.requestAnimationFrame(()=>{controller.restoring=!ready;scheduleSave();});
    };
    panes.forEach((pane,index)=>pane.addEventListener('scroll',()=>{
      if(controller.restoring||(index===0&&!visible))return;
      active=index;
      scheduleSave();
    },{passive:true}));
    for(const id of preferences)document.getElementById(id).addEventListener('change',scheduleSave);
    root.addEventListener('pagehide',save);
    document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden')save();});
    // A slow image/font must not pull the reader away after they start using the page.
    function interaction(event) {
      if(event.type==='keydown'&&!['ArrowUp','ArrowDown','PageUp','PageDown','Home','End',' '].includes(event.key))return;
      if(!ready)interacted=true;
    }
    for(const event of ['wheel','touchstart','pointerdown','keydown'])
      document.addEventListener(event,interaction,{passive:true,capture:true});
    const loaded=document.readyState==='complete'?Promise.resolve():new Promise(resolve=>root.addEventListener('load',resolve,{once:true}));
    controller.ready=Promise.all([loaded,Promise.resolve(document.fonts?.ready).catch(()=>{})]).then(()=>new Promise(resolve=>{
      root.requestAnimationFrame(()=>{
        const requested=root.location.hash.slice(1);
        const explicit=requested&&document.getElementById('original-'+requested)&&root.location.hash!==saved.hash;
        if(!interacted) {
          if(explicit)focusBoth(requested);
          else if(Array.isArray(saved.panes)&&saved.panes.length===2) {
            restorePositions();
          } else focusBoth(requested&&document.getElementById('original-'+requested)?requested:initialBlock);
        }
        root.requestAnimationFrame(()=>{
          ready=true;controller.restoring=false;
          onRestore(panes[active]);save();resolve();
        });
      });
    }));
    return controller;
  }
  const api={restorePreferences,applyOriginalVisibility,mount};
  if(typeof module==='object'&&module.exports)module.exports=api;
  else root.ReadingPosition=api;
})(typeof window==='object'?window:globalThis);
