// Optional Chromium regression for the Original-column toggle.
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const root=__dirname;
const preview=process.env.PREVIEW_URL||'http://127.0.0.1:3000/papers/paper-review/comparador.html?vscode-livepreview=true';
(async()=>{
  const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
  try {
    for(const mode of ['standalone','dynamic','file']) {
      const page=await browser.newPage({viewport:{width:1440,height:1000}});
      const errors=[];page.on('pageerror',error=>errors.push(error.message));
      if(mode==='dynamic')await page.route('http://paper-review.local/**',async route=>{
        const name=new URL(route.request().url()).pathname.slice(1)||'index.html';
        const target=path.join(root,name);
        if(!fs.existsSync(target)||!fs.statSync(target).isFile())return route.fulfill({status:404,body:''});
        const types={'.html':'text/html','.js':'application/javascript','.css':'text/css','.json':'application/json','.png':'image/png','.woff2':'font/woff2'};
        await route.fulfill({status:200,body:fs.readFileSync(target),contentType:types[path.extname(target)]||'application/octet-stream'});
      });
      const url=mode==='dynamic'?'http://paper-review.local/':mode==='file'?pathToFileURL(path.join(root,'comparador.html')).href:preview;
      const settle=()=>page.evaluate(async()=>{
        await document.fonts.ready;
        for(let i=0;i<5;i++)await new Promise(resolve=>requestAnimationFrame(resolve));
      });
      const anchor=side=>page.evaluate(side=>{
        const pane=document.getElementById(side+'-pane');
        const top=el=>el.getBoundingClientRect().top-pane.getBoundingClientRect().top+pane.scrollTop;
        const blocks=[...pane.querySelectorAll('.paper-block')].filter(el=>el.offsetHeight>0);
        const block=blocks.filter(el=>top(el)<=pane.scrollTop+1).at(-1)||blocks[0];
        return {block:block?.dataset.block,fraction:(pane.scrollTop-top(block))/block.offsetHeight};
      },side);
      const close=(before,after,message)=>{
        assert.equal(after.block,before.block,message+' (paragraph)');
        assert(Math.abs(after.fraction-before.fraction)<.03,message+' (within paragraph)');
      };
      await page.goto(url,{waitUntil:'load'});await settle();
      assert.deepEqual(errors,[]);
      assert(await page.locator('#show-original').isChecked());
      await page.locator('#sync').uncheck();
      await page.evaluate(()=>{
        document.getElementById('original-sections-2_related_work-001').scrollIntoView();
        const pane=document.getElementById('proposed-pane'),block=document.getElementById('proposed-experimental-ics-description');
        pane.scrollTop+=block.getBoundingClientRect().top-pane.getBoundingClientRect().top+block.offsetHeight*.3;
      });await settle();
      const original=await anchor('original'),before=await anchor('proposed');
      const oldWidth=await page.locator('#proposed-paper').evaluate(el=>el.getBoundingClientRect().width);
      await page.locator('#show-original').uncheck();await settle();
      assert(!(await page.locator('#original-pane').isVisible()));
      assert(!(await page.locator('.original-label').isVisible()));
      assert(await page.locator('#sync').isDisabled());
      const sizes=await page.evaluate(()=>Object.fromEntries(['.comparison','#proposed-pane','#proposed-paper'].map(selector=>[selector,document.querySelector(selector).getBoundingClientRect().width])));
      assert(Math.abs(sizes['.comparison']-sizes['#proposed-pane'])<2,'proposed pane fills comparison');
      assert(sizes['#proposed-paper']>oldWidth+100,'paper expands beyond its original width');
      close(before,await anchor('proposed'),'hide preserves reading position');
      const hidden=await anchor('proposed');
      await page.locator('#word-diff').uncheck();await settle();
      close(hidden,await anchor('proposed'),'word marks preserve position while original hidden');
      await page.reload({waitUntil:'load'});await settle();
      assert(!(await page.locator('#show-original').isChecked()));
      assert(await page.locator('#sync').isDisabled());
      close(hidden,await anchor('proposed'),'refresh restores hidden layout and reading position');
      await page.locator('#show-original').check();await settle();
      assert(await page.locator('#original-pane').isVisible());
      assert(!(await page.locator('#sync').isDisabled()));
      close(original,await anchor('original'),'show restores independent original position');
      close(before,await anchor('proposed'),'show restores proposal position after reflow');
      await page.locator('#sync').check();await settle();
      await page.locator('#show-original').uncheck();await settle();
      await page.evaluate(()=>{const pane=document.getElementById('proposed-pane');pane.scrollTop+=1000;});await settle();
      const scrolled=await anchor('proposed');
      const progress=await page.locator('#scroll-progress').textContent();
      assert(/\d+%/.test(progress));
      await page.locator('#show-original').check();await settle();
      close(scrolled,await anchor('proposed'),'show with synchronization preserves proposal');
      const paired=await anchor('original');
      assert.equal(paired.block,scrolled.block,'show synchronizes from visible proposal');
      await page.setViewportSize({width:600,height:800});await settle();
      await page.locator('#show-original').uncheck();await settle();
      const mobile=await page.evaluate(()=>({main:document.querySelector('.comparison').getBoundingClientRect().width,pane:document.getElementById('proposed-pane').getBoundingClientRect().width,overflow:document.documentElement.scrollWidth>innerWidth}));
      assert.equal(mobile.main,mobile.pane);assert(!mobile.overflow);
      assert.deepEqual(errors,[]);
      console.log(mode+': hide/show, full width, independent positions, refresh, sync, word marks and narrow viewport passed');
      await page.close();
    }
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
