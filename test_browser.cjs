// Optional real-browser regression: PLAYWRIGHT_MODULE may point to a local
// Playwright installation. Set its browser/runtime paths in the environment.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const data=JSON.parse(fs.readFileSync(__dirname+'/review-data.json','utf8'));
const url=process.env.PREVIEW_URL||'http://127.0.0.1:3000/papers/paper-review/comparador.html?vscode-livepreview=true';
(async()=>{
  const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
  try {
    const page=await browser.newPage({viewport:{width:1440,height:1000}});
    const errors=[];page.on('pageerror',error=>errors.push(error.message));
    async function settled() {
      await page.evaluate(async()=>{
        await document.fonts.ready;
        await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      });
    }
    async function complete(response) {
      assert.equal(response.status(),200);
      assert.equal(response.headers()['content-encoding'],'gzip');
      await settled();
      const state=await page.evaluate(()=>['original','proposed'].map(side=>{
        const pane=document.getElementById(side+'-pane');
        return {count:pane.querySelectorAll('.paper-block').length,
          setup:!!pane.querySelector('[data-block="sections-4_experimental_setup-001"]'),
          results:!!pane.querySelector('[data-block="sections-5_results-001"]'),
          references:!!pane.querySelector('[data-reference-heading]'),
          top:pane.scrollTop};
      }));
      for(const pane of state) {
        assert.equal(pane.count,data.blocks.length);
        assert(pane.setup&&pane.results&&pane.references,'both documents must continue beyond Methodology');
      }
      assert.deepEqual(errors,[]);
      return state;
    }
    await complete(await page.goto(url,{waitUntil:'load'}));
    const consultationBlocks=data.blocks.filter(block=>block.reviewFlag==='supervisor');
    if(consultationBlocks.length) {
      assert.match(await page.locator('#supervisor-position').textContent(),new RegExp('^PC: (—|[1-'+consultationBlocks.length+'])/'+consultationBlocks.length+'$'));
      assert.equal(await page.locator('#supervisor-previous').textContent(),'↑');
      assert.equal(await page.locator('#supervisor-next').textContent(),'↓');
      // Both arrows must work directly from the dash. Exercise a gap between
      // excerpts when the current paper has one, otherwise start above them all.
      await page.setViewportSize({width:1440,height:450});
      async function betweenMarks() {
        const gap=await page.evaluate(()=>{
          const pane=document.getElementById('proposed-pane'),viewport=pane.getBoundingClientRect();
          const boxes=[...pane.querySelectorAll('.paper-block.supervisor-review')].map(block=>({id:block.dataset.block,
            box:(block.querySelector('.supervisor-excerpt')||block).getBoundingClientRect()}));
          for(let i=1;i<boxes.length;i++) {
            const before=boxes[i-1],after=boxes[i];
            if(after.box.top-before.box.bottom>pane.clientHeight+30) {
              pane.scrollTop+=(after.box.top+before.box.bottom)/2-(viewport.top+viewport.bottom)/2;
              return {previous:i,next:i+1};
            }
          }
          pane.scrollTop=0;
          return {previous:boxes.length,next:1};
        });
        await settled();
        assert.equal(await page.locator('#supervisor-position').textContent(),'PC: —/'+consultationBlocks.length);
        return gap;
      }
      for(const direction of ['next','previous']) {
        const gap=await betweenMarks();
        assert.equal(await page.locator('#supervisor-'+direction).isEnabled(),true);
        await page.locator('#supervisor-'+direction).click();await settled();
        assert.equal(await page.locator('#supervisor-position').textContent(),'PC: '+gap[direction]+'/'+consultationBlocks.length);
        const excerptVisible=await page.evaluate(index=>{
          const pane=document.getElementById('proposed-pane'),viewport=pane.getBoundingClientRect();
          const block=[...pane.querySelectorAll('.paper-block.supervisor-review')][index-1];
          const box=block.querySelector('.supervisor-excerpt').getBoundingClientRect();
          return box.top<viewport.bottom&&box.bottom>viewport.top;
        },gap[direction]);
        assert(excerptVisible,'the cyan text itself must be visible after a PC jump');
      }
      await page.setViewportSize({width:1440,height:1000});await settled();
      await page.evaluate(id=>document.querySelector('#proposed-'+id+' .supervisor-excerpt').scrollIntoView({block:'center'}),consultationBlocks.at(-1).id);
      await settled();
      assert.equal(await page.locator('#supervisor-position').textContent(),'PC: '+consultationBlocks.length+'/'+consultationBlocks.length);
      for(const [index,block] of consultationBlocks.entries()) {
        await page.locator('#supervisor-next').click();await settled();
        assert.equal(await page.locator('#supervisor-position').textContent(),'PC: '+(index+1)+'/'+consultationBlocks.length);
        const visible=await page.evaluate(id=>{
          const block=document.getElementById('proposed-'+id),pane=document.getElementById('proposed-pane');
          const box=block.getBoundingClientRect(),viewport=pane.getBoundingClientRect();
          return {visible:box.top<viewport.bottom&&box.bottom>viewport.top,
            cyan:!!block.querySelector('.supervisor-excerpt')};
        },block.id);
        assert(visible.visible&&visible.cyan,'PC navigation must reach each cyan excerpt');
      }
      await page.locator('#supervisor-next').click();await settled();
      assert.equal(await page.locator('#supervisor-position').textContent(),'PC: 1/'+consultationBlocks.length);
      await page.locator('#sync').uncheck();
      for(let i=consultationBlocks.length-1;i>=0;i--) {
        await page.locator('#supervisor-previous').click();await settled();
        assert.equal(await page.locator('#supervisor-position').textContent(),'PC: '+(i+1)+'/'+consultationBlocks.length);
        const centered=await page.evaluate(id=>['original','proposed'].map(side=>{
          const block=document.getElementById(side+'-'+id),pane=document.getElementById(side+'-pane');
          const box=block.getBoundingClientRect(),viewport=pane.getBoundingClientRect();
          return box.top<viewport.bottom&&box.bottom>viewport.top;
        }),consultationBlocks[i].id);
        assert(centered.every(Boolean),'previous PC mark must be visible in both documents even with sync off');
      }
      await complete(await page.reload({waitUntil:'load'}));
      assert.equal(await page.locator('#supervisor-position').textContent(),'PC: 1/'+consultationBlocks.length);
      await page.evaluate(id=>document.querySelector('#proposed-'+id+' .supervisor-excerpt').scrollIntoView({block:'center'}),consultationBlocks.at(-1).id);
      await settled();
      assert.equal(await page.locator('#supervisor-position').textContent(),'PC: '+consultationBlocks.length+'/'+consultationBlocks.length);
    } else {
      assert.equal(await page.locator('#supervisor-position').textContent(),'PC: 0/0');
      assert(await page.locator('#supervisor-previous').isDisabled());
      assert(await page.locator('#supervisor-next').isDisabled());
    }
    const ucr=page.locator('#proposed-sections-4_experimental_setup-011');
    assert(await ucr.evaluate(el=>el.classList.contains('approved')));
    const provisional=ucr.locator('.provisional-excerpt');
    assert.equal(await provisional.count(),1);
    assert.match(await provisional.textContent(),/^We represent each observation by a trailing window of 64 values/);
    const colors=await provisional.evaluate(el=>({excerpt:getComputedStyle(el).backgroundColor,parent:getComputedStyle(el.closest('.paper-block')).backgroundColor}));
    assert.notEqual(colors.excerpt,colors.parent,'provisional text must have a different background from the approved paragraph');
    await page.locator('#sync').uncheck();
    await page.evaluate(()=>{
      document.getElementById('original-sections-2_related_work-001').scrollIntoView();
      document.getElementById('proposed-sections-4_experimental_setup-008').scrollIntoView();
    });
    await settled();
    let positions=await page.evaluate(()=>['original-pane','proposed-pane'].map(id=>document.getElementById(id).scrollTop));
    for(let i=0;i<8;i++) {
      const state=await complete(await page.reload({waitUntil:'load'}));
      for(let side=0;side<2;side++)assert(Math.abs(state[side].top-positions[side])<2,'refresh must preserve each reading position');
      assert.equal(await page.locator('#sync').isChecked(),false);
    }
    // Exercise a slower tunnel and verify that the end of the proposed paper
    // is reachable, not merely present in a partially rendered DOM.
    const session=await page.context().newCDPSession(page);
    await session.send('Network.enable');
    await session.send('Network.emulateNetworkConditions',{
      offline:false,latency:80,downloadThroughput:1024*1024,uploadThroughput:1024*1024
    });
    await complete(await page.reload({waitUntil:'load'}));
    await page.evaluate(()=>{
      const pane=document.getElementById('proposed-pane');pane.scrollTop=pane.scrollHeight;
    });
    await settled();
    const end=await page.evaluate(()=>{
      const pane=document.getElementById('proposed-pane');
      const blocks=[...pane.querySelectorAll('.paper-block')].filter(block=>block.offsetHeight>0);
      const last=blocks.at(-1),box=last.getBoundingClientRect(),viewport=pane.getBoundingClientRect();
      return {atBottom:pane.scrollHeight-pane.clientHeight-pane.scrollTop<2,
        lastVisible:box.top<viewport.bottom&&box.bottom>viewport.top};
    });
    assert(end.atBottom&&end.lastVisible);
    assert.deepEqual(errors,[]);
    console.log('Chromium: complete columns on 10 loads, independent scroll restoration, gzip, slow transfer and document end passed');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
