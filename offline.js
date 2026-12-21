(function () {
  'use strict';
  const $=id=>document.getElementById(id);
  window.ReadingPosition.restorePreferences(document);
  const left=$('original-pane'),right=$('proposed-pane'),progress=$('scroll-progress');
  const progressBar=$('scroll-progress-bar');
  const blocks=new Map([left,right].map(pane=>[pane,[...pane.querySelectorAll('.paper-block')]]));
  let updating=false,frame,activePane=left,readingPosition;
  function updateProgress(pane=activePane) {
    const maximum=Math.max(0,pane.scrollHeight-pane.clientHeight);
    const percent=maximum?Math.round(Math.max(0,Math.min(1,pane.scrollTop/maximum))*100):0;
    const text=percent+'%';
    if(progress.textContent!==text)progress.textContent=text;
    if(progressBar.value!==percent)progressBar.value=percent;
  }
  function top(element,pane) {
    return element.getBoundingClientRect().top-pane.getBoundingClientRect().top+pane.scrollTop;
  }
  function focusBoth(id,focusExcerpt=false) {
    cancelAnimationFrame(frame);
    updating=true;
    for(const [side,pane] of [['original',left],['proposed',right]]) {
      if(side==='original'&&!$('show-original').checked)continue;
      const block=$(side+'-'+id);
      if(block) {
        const target=focusExcerpt?(block.querySelector('.supervisor-excerpt')||block):block;
        const inset=Math.max(0,(pane.clientHeight-target.getBoundingClientRect().height)/2);
        const maximum=Math.max(0,pane.scrollHeight-pane.clientHeight);
        pane.scrollTop=Math.max(0,Math.min(maximum,top(target,pane)-inset));
      }
    }
    updateProgress();
    requestAnimationFrame(()=>updating=false);
  }
  window.SupervisorNavigation.mount({previous:$('supervisor-previous'),next:$('supervisor-next'),
    position:$('supervisor-position')},right,focusBoth);
  function align(source,target) {
    if(!$('show-original').checked)return;
    const list=blocks.get(source),y=source.scrollTop;
    // Each bibliography has its own order and length after citation cleanup.
    const reference=source.querySelector('[data-reference-heading]');
    if(reference&&y>=top(reference,source)) {
      const otherReference=target.querySelector('[data-reference-heading]');
      const start=top(reference,source),otherStart=top(otherReference,target);
      const range=source.scrollHeight-source.clientHeight-start;
      const fraction=range>0?Math.max(0,Math.min(1,(y-start)/range)):0;
      const position=otherStart+fraction*Math.max(0,target.scrollHeight-target.clientHeight-otherStart);
      if(Math.abs(target.scrollTop-position)<1)return;
      updating=true;target.scrollTop=position;
      requestAnimationFrame(()=>updating=false);
      return;
    }
    let low=0,high=list.length-1;
    while(low<high) {
      const middle=Math.ceil((low+high)/2);
      if(top(list[middle],source)<=y+1)low=middle;
      else high=middle-1;
    }
    const block=list[low];
    if(!block)return;
    const other=$(target===left?'original-'+block.dataset.block:'proposed-'+block.dataset.block);
    const fraction=Math.max(0,(y-top(block,source))/Math.max(block.offsetHeight,1));
    const position=top(other,target)+fraction*other.offsetHeight;
    if(Math.abs(target.scrollTop-position)<1)return;
    updating=true;target.scrollTop=position;
    requestAnimationFrame(()=>updating=false);
  }
  for(const [source,target] of [[left,right],[right,left]]) {
    source.addEventListener('scroll',()=>{
      if(updating||readingPosition?.restoring||(source===left&&!$('show-original').checked))return;
      activePane=source;
      updateProgress();
      if(!$('sync').checked)return;
      cancelAnimationFrame(frame);
      frame=requestAnimationFrame(()=>align(source,target));
    },{passive:true});
  }
  $('sync').addEventListener('change',()=>{
    if($('sync').checked&&$('show-original').checked) {
      activePane=left;
      align(left,right);
      updateProgress();
    }
  });
  $('show-original').addEventListener('change',()=>{
    cancelAnimationFrame(frame);
    readingPosition.preserveLayout(()=>window.ReadingPosition.applyOriginalVisibility(document));
    if($('show-original').checked&&$('sync').checked)align(right,left);
    activePane=right;updateProgress();
  });
  $('word-diff').addEventListener('change',()=>{
    document.body.classList.toggle('words-off',!$('word-diff').checked);
    requestAnimationFrame(()=>updateProgress());
  });
  window.addEventListener('resize',()=>updateProgress());
  document.addEventListener('load',()=>updateProgress(),true);
  readingPosition=window.ReadingPosition.mount({document,panes:[left,right],focusBoth,
    initialBlock:document.body.dataset.initialBlock,
    onRestore(pane){activePane=pane;updateProgress();}});
})();
