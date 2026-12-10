(function (root) {
  'use strict';
  function mount(button, proposedPane, focusBoth) {
    let lastId=null;
    function refresh() {
      const ids=[...proposedPane.querySelectorAll('.paper-block.supervisor-review')].map(el=>el.dataset.block);
      button.textContent='Pedro y Concha: '+ids.length;
      button.disabled=ids.length===0;
      button.title=ids.length?'Ir al siguiente punto para consultar con Pedro y Concha':'No hay puntos pendientes para consultar';
      button.setAttribute('aria-label',ids.length+' puntos para consultar con Pedro y Concha. Ir al siguiente.');
      return ids;
    }
    button.addEventListener('click',()=>{
      const ids=refresh();
      if(!ids.length)return;
      lastId=ids[(ids.indexOf(lastId)+1)%ids.length];
      focusBoth(lastId);
    });
    refresh();
  }
  const api={mount};
  if(typeof module==='object'&&module.exports)module.exports=api;
  else root.SupervisorNavigation=api;
})(typeof window==='undefined'?globalThis:window);
