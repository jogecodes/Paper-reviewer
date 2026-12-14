(function (root) {
  'use strict';
  function mount({previous, next, position}, proposedPane, focusBoth) {
    let lastId=null;
    function refresh() {
      const ids=[...proposedPane.querySelectorAll('.paper-block.supervisor-review')].map(el=>el.dataset.block);
      if(!ids.includes(lastId))lastId=null;
      const index=ids.indexOf(lastId);
      const label='PC: '+(index<0?(ids.length?'—':'0'):index+1)+'/'+ids.length;
      if(position.textContent!==label)position.textContent=label;
      position.setAttribute('aria-label',index<0?
        ids.length+' puntos para consultar con Pedro y Concha; ninguno seleccionado':
        'Punto '+(index+1)+' de '+ids.length+' para consultar con Pedro y Concha');
      previous.disabled=next.disabled=ids.length===0;
      return ids;
    }
    function move(direction) {
      const ids=refresh();
      if(!ids.length)return;
      const index=ids.indexOf(lastId);
      lastId=ids[index<0?(direction>0?0:ids.length-1):(index+direction+ids.length)%ids.length];
      focusBoth(lastId);
      refresh();
    }
    previous.addEventListener('click',()=>move(-1));
    next.addEventListener('click',()=>move(1));
    // Recognize a cyan excerpt reached by scrolling or restored on refresh,
    // without moving either document or changing their saved reading positions.
    function trackVisible() {
      if(!proposedPane.getBoundingClientRect)return;
      const viewport=proposedPane.getBoundingClientRect(),center=(viewport.top+viewport.bottom)/2;
      let closest=null,distance=Infinity;
      for(const block of proposedPane.querySelectorAll('.paper-block.supervisor-review')) {
        const excerpt=block.querySelector('.supervisor-excerpt')||block;
        const box=excerpt.getBoundingClientRect();
        if(box.bottom<=viewport.top||box.top>=viewport.bottom)continue;
        const delta=Math.abs((box.top+box.bottom)/2-center);
        if(delta<distance){closest=block.dataset.block;distance=delta;}
      }
      if(closest)lastId=closest;
      refresh();
    }
    let queued=false;
    function scheduleTracking() {
      if(queued)return;
      queued=true;
      root.requestAnimationFrame(()=>{queued=false;trackVisible();});
    }
    if(root.requestAnimationFrame) {
      proposedPane.addEventListener('scroll',scheduleTracking,{passive:true});
      root.addEventListener('resize',scheduleTracking);
      root.addEventListener('load',scheduleTracking);
      scheduleTracking();
    }
    refresh();
    return {refresh};
  }
  const api={mount};
  if(typeof module==='object'&&module.exports)module.exports=api;
  else root.SupervisorNavigation=api;
})(typeof window==='undefined'?globalThis:window);
