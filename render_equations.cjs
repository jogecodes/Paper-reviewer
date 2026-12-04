// Build-time rendering: the standalone preview needs no browser math scripts.
'use strict';
const fs=require('node:fs');
const katex=require('./vendor/katex/katex.min.js');
const expressions=JSON.parse(fs.readFileSync(0,'utf8'));
const output=expressions.map(source=>{
  let tex=source.trim();
  if(tex.startsWith('\\[')&&tex.endsWith('\\]'))tex=tex.slice(2,-2);
  const environment=tex.match(/^\\begin\{(equation\*?|displaymath|align\*?)\}/);
  if(environment) {
    const name=environment[1];
    tex=tex.slice(environment[0].length).replace(new RegExp('\\\\end\\{'+name.replace('*','\\*')+'\\}\\s*$'),'');
    if(name.startsWith('align'))tex='\\begin{aligned}'+tex+'\\end{aligned}';
  }
  tex=tex.replace(/\\label\{[^}]*\}/g,'').replace(/\\nonumber\b/g,'');
  return katex.renderToString(tex,{displayMode:true,throwOnError:true,strict:'error',trust:false,output:'htmlAndMathml'});
});
process.stdout.write(JSON.stringify(output));
