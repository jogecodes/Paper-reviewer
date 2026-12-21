(function () {
  'use strict';
  const D=window.REVIEW_DATA, M=window.ReviewModel, $=id=>document.getElementById(id);
  if(!D||!M) { $('original-paper').textContent='No se pudo cargar el manuscrito.'; return; }
  window.ReadingPosition.restorePreferences(document);
  const proposals=new Map(D.initialProposals.map(p=>[p.blockId,p]));
  const progress=$('scroll-progress');
  const progressBar=$('scroll-progress-bar');
  let syncing=false, frame,activePane=$('original-pane'),readingPosition;
  function updateProgress(pane=activePane) {
    const maximum=Math.max(0,pane.scrollHeight-pane.clientHeight);
    const percent=maximum?Math.round(Math.max(0,Math.min(1,pane.scrollTop/maximum))*100):0;
    const text=percent+'%';
    if(progress.textContent!==text)progress.textContent=text;
    if(progressBar.value!==percent)progressBar.value=percent;
  }
  function plain(html) {
    const t=document.createElement('template');t.innerHTML=html;
    return (t.content.textContent||'').replace(/\s+/g,' ').trim();
  }
  function proposalHtml(p) { return p.proposedHtml??M.editableHtml(p.proposedLatex); }
  function wordHtml(tokens,side,tag='p') {
    const text=tokens.map(t=>t.type==='same'?M.escapeHtml(t.text):'<mark class="'+(side==='original'?'word-removed':'word-added')+'">'+M.escapeHtml(t.text)+'</mark>').join('');
    return text?(tag?'<'+tag+'>'+text+'</'+tag+'>':text):'';
  }
  function listWordHtml(original,proposed,side) {
    const lists=[original,proposed].map(markup=>{
      const t=document.createElement('template');t.innerHTML=markup;
      return t.content.querySelector('ul,ol');
    });
    const items=lists.map(list=>[...(list?.children||[])]);
    const selected=side==='original'?0:1;
    if(!lists[selected]) {
      const t=document.createElement('template');t.innerHTML=[original,proposed][selected];
      const paragraphs=[...t.content.querySelectorAll('p')];
      const parts=paragraphs.length?paragraphs.map(p=>p.outerHTML):[[original,proposed][selected]];
      return parts.map(markup=>wordHtml([{text:plain(markup),type:selected===0?'removed':'added'}],side)).join('');
    }
    const highlight=(a,b)=>{
      const diff=M.diffWords(plain(a),plain(b));
      return wordHtml(selected===0?diff.left:diff.right,side,'');
    };
    const output=[];
    for(let i=0;i<Math.max(...items.map(list=>list.length));i++) {
      if(!items[selected][i])continue;
      const parts=items.map(list=>{
        const copy=list[i]?.cloneNode(true);
        const label=copy?.firstElementChild?.tagName==='STRONG'?copy.firstElementChild:null;
        const title=label?.innerHTML||'';label?.remove();
        return [title,copy?.innerHTML||''];
      });
      const title=highlight(parts[0][0],parts[1][0]);
      const text=highlight(parts[0][1],parts[1][1]);
      output.push('<li>'+(title?'<strong>'+title+'</strong> ':'')+text+'</li>');
    }
    const tag=lists[selected]?.tagName.toLowerCase()||'ul';
    return '<'+tag+'>'+output.join('')+'</'+tag+'>';
  }
  function content(b,side) {
    const p=proposals.get(b.id);
    if(b.proposedOnly) {
      if(side==='original')return '';
      const markup=p?proposalHtml(p):(b.proposedHtml??b.html);
      if(b.kind==='paragraph'&&(p?.status??b.reviewStatus)!=='accepted'&&b.reviewFlag!=='supervisor'&&$('word-diff').checked)
        return '<p><mark class="word-added">'+M.escapeHtml(plain(markup))+'</mark></p>';
      return markup;
    }
    if(b.kind==='heading') {
      const heading=p&&side==='proposed'?M.escapeHtml(plain(proposalHtml(p))):b.html;
      return heading?'<h'+b.level+'>'+heading+'</h'+b.level+'>':'';
    }
    if(side==='original'&&['accepted','removed'].includes(b.originalReviewStatus))return b.html;
    if(side==='proposed'&&b.reviewFlag==='supervisor'&&b.reviewScope==='inline')return p?proposalHtml(p):(b.proposedHtml??b.html);
    if(p&&p.status!=='accepted'&&$('word-diff').checked) {
      if(b.kind==='list')return listWordHtml(b.html,proposalHtml(p),side);
      if(b.kind==='paragraph') {
        const diff=M.diffWords(plain(b.html),plain(proposalHtml(p)));
        return wordHtml(side==='original'?diff.left:diff.right,side);
      }
    }
    return side==='proposed'?(p?proposalHtml(p):(b.proposedHtml??b.html)):b.html;
  }
  function renderBlock(b,side) {
    const el=document.createElement('div');el.id=side+'-'+b.id;el.dataset.block=b.id;
    const sharedStatus=proposals.get(b.id)?.status||b.reviewStatus;
    const status=side==='original'?(b.originalReviewStatus??sharedStatus):sharedStatus;
    const p=proposals.get(b.id),removed=side==='original'&&(status==='removed'||(p&&!proposalHtml(p).trim()));
    el.className='paper-block '+side+(removed?' removed':status==='accepted'?' approved':status==='provisional'?' provisional':['pending','needs_changes'].includes(status)?' changed':'');el.innerHTML=content(b,side);
    if(b.reviewFlag==='supervisor') {
      el.classList.add('supervisor-review');
      if(b.reviewScope==='inline')el.classList.add('supervisor-inline');
      el.dataset.reviewLabel='Consultar: PC';el.title=b.reviewQuestion||'';
    }
    if(b.id===D.bibliography.heading)el.dataset.referenceHeading='true';
    return el;
  }
  for(const side of ['original','proposed']) {
    const paper=$(side+'-paper'), header=document.createElement('header');header.className='paper-header';
    header.innerHTML='<h1>'+D.title+'</h1><p>'+M.escapeHtml(D.authors)+'</p>';
    paper.append(header);
    const order=new Map(D.bibliography.proposedOrder.map((id,index)=>[id,index]));
    const ordered=side==='original'?D.blocks:[...D.blocks.filter(b=>b.kind!=='reference'),
      ...D.blocks.filter(b=>b.kind==='reference').sort((a,b)=>(order.get(a.id)??order.size)-(order.get(b.id)??order.size))];
    for(const b of ordered)paper.append(renderBlock(b,side));
  }
  function blockTop(el,pane) {return el.getBoundingClientRect().top-pane.getBoundingClientRect().top+pane.scrollTop;}
  function focusBoth(id,focusExcerpt=false) {
    cancelAnimationFrame(frame);
    syncing=true;
    for(const side of ['original','proposed']) {
      if(side==='original'&&!$('show-original').checked)continue;
      const pane=$(side+'-pane'),el=$(side+'-'+id);
      if(el) {
        const target=focusExcerpt?(el.querySelector('.supervisor-excerpt')||el):el;
        const inset=Math.max(0,(pane.clientHeight-target.getBoundingClientRect().height)/2);
        const maximum=Math.max(0,pane.scrollHeight-pane.clientHeight);
        pane.scrollTop=Math.max(0,Math.min(maximum,blockTop(target,pane)-inset));
      }
    }
    updateProgress();
    requestAnimationFrame(()=>syncing=false);
  }
  window.SupervisorNavigation.mount({previous:$('supervisor-previous'),next:$('supervisor-next'),
    position:$('supervisor-position')},$('proposed-pane'),focusBoth);
  function align(source,target) {
    if(!$('show-original').checked)return;
    const y=source.scrollTop, blocks=[...source.querySelectorAll('.paper-block')];
    const reference=source.querySelector('[data-reference-heading]');
    if(reference&&y>=blockTop(reference,source)) {
      const otherReference=target.querySelector('[data-reference-heading]');
      const start=blockTop(reference,source),otherStart=blockTop(otherReference,target);
      const range=source.scrollHeight-source.clientHeight-start;
      const fraction=range>0?Math.max(0,Math.min(1,(y-start)/range)):0;
      syncing=true;
      target.scrollTop=otherStart+fraction*Math.max(0,target.scrollHeight-target.clientHeight-otherStart);
      requestAnimationFrame(()=>syncing=false);
      return;
    }
    const top=blocks.filter(el=>blockTop(el,source)<=y+30).at(-1)||blocks[0];
    if(!top)return;
    const other=$(target.id.startsWith('original')?'original-'+top.dataset.block:'proposed-'+top.dataset.block);
    const fraction=Math.max(0,(y-blockTop(top,source))/Math.max(top.offsetHeight,1));
    syncing=true;target.scrollTop=blockTop(other,target)+fraction*other.offsetHeight;
    requestAnimationFrame(()=>syncing=false);
  }
  for(const side of ['original','proposed']) {
    const pane=$(side+'-pane'),other=$(side==='original'?'proposed-pane':'original-pane');
    pane.addEventListener('scroll',()=>{
      if(syncing||readingPosition?.restoring||(side==='original'&&!$('show-original').checked))return;
      activePane=pane;
      updateProgress();
      if(!$('sync').checked)return;
      cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>align(pane,other));
    },{passive:true});
  }
  $('sync').addEventListener('change',()=>{
    if($('sync').checked&&$('show-original').checked) {
      activePane=$('original-pane');
      align(activePane,$('proposed-pane'));
      updateProgress();
    }
  });
  $('show-original').addEventListener('change',()=>{
    cancelAnimationFrame(frame);
    readingPosition.preserveLayout(()=>window.ReadingPosition.applyOriginalVisibility(document));
    if($('show-original').checked&&$('sync').checked)align($('proposed-pane'),$('original-pane'));
    activePane=$('proposed-pane');updateProgress();
  });
  $('word-diff').addEventListener('change',()=>{
    readingPosition.preserveLayout(()=>{
      document.body.classList.toggle('words-off',!$('word-diff').checked);
      for(const b of D.blocks)if(proposals.has(b.id)||(b.proposedOnly&&b.kind==='paragraph'))for(const side of ['original','proposed'])$(side+'-'+b.id).replaceWith(renderBlock(b,side));
    });
    if($('sync').checked&&$('show-original').checked)align(activePane,activePane===$('original-pane')?$('proposed-pane'):$('original-pane'));
    requestAnimationFrame(()=>updateProgress());
  });
  window.addEventListener('resize',()=>updateProgress());
  document.addEventListener('load',()=>updateProgress(),true);
  readingPosition=window.ReadingPosition.mount({document,
    panes:[$('original-pane'),$('proposed-pane')],focusBoth,initialBlock:D.initialBlock,
    onRestore(pane){activePane=pane;updateProgress();}});
})();
