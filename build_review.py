#!/usr/bin/env python3
"""Build a local, approximate HTML reading view of the actual LaTeX manuscript.

Only writes to the tool directory. Does not edit the paper or apply decisions.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAPER = HERE.parent / 'AutoCUSUM_review'


def uncomment(s):
    return '\n'.join(re.split(r'(?<!\\)%', line, maxsplit=1)[0] for line in s.splitlines())


def group(s, pos):
    while pos < len(s) and s[pos].isspace(): pos += 1
    if pos >= len(s) or s[pos] != '{': return '', pos
    start, depth = pos + 1, 1
    pos += 1
    while pos < len(s):
        if s[pos] == '\\': pos += 2; continue
        if s[pos] == '{': depth += 1
        if s[pos] == '}':
            depth -= 1
            if not depth: return s[start:pos], pos + 1
        pos += 1
    raise ValueError('Unbalanced LaTeX group')


SYMBOLS = dict(kappa='κ', sigma='σ', mu='μ', delta='δ', alpha='α', lambda_='λ',
               theta='θ', rho='ρ', pi='π', tau='τ', mathbb='𝕀', leq='≤', geq='≥',
               approx='≈', equiv='≡', coloneqq='≔', infty='∞', times='×', cdot='·',
               sum='∑', forall='∀', exists='∃', implies='⇒', iff='⇔', in_='∈',
               dots='…', ldots='…', cdots='⋯', pm='±', to='→', mapsto='↦', downarrow='↓',
               uparrow='↑', ell='ℓ', top='⊤', otimes='⊗', Pi='Π', textwidth='',
               linewidth='', quad=' ', qquad=' ', nonumber='', centering='',
               hfill='', mid='|', vert='|', lVert='‖', rVert='‖', underbrace='')
SYMBOLS['lambda'] = SYMBOLS.pop('lambda_')
SYMBOLS['in'] = SYMBOLS.pop('in_')
SCRIPT_CAPITALS = str.maketrans('ABCDEFGHIJKLMNOPQRSTUVWXYZ',
                              '𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵')
MATH_ACCENTS = {'tilde': '\u0303', 'hat': '\u0302', 'bar': '\u0304'}


def plain_math(s):
    s = re.sub(r'\\(?:label|tag)\{[^}]*\}', '', s)
    s = re.sub(r'\\(?:begin|end)\{[^}]+\}', '', s)
    s = re.sub(r'\\(?:left|right)\b', '', s)
    for _ in range(5):
        s = re.sub(r'\\frac\{([^{}]*)\}\{([^{}]*)\}', r'(\1)/(\2)', s)
        s = re.sub(r'\\sqrt\{([^{}]*)\}', r'√(\1)', s)
        s = re.sub(r'\\mathcal\{([^{}]*)\}', lambda m: m[1].translate(SCRIPT_CAPITALS), s)
        s = re.sub(r'\\(?:wide)?(tilde|hat|bar)\{([^{}]*)\}',
                   lambda m: plain_math(m[2]) + MATH_ACCENTS[m[1]], s)
        s = re.sub(r'\\(?:text|mathrm|mathbf|operatorname)\{([^{}]*)\}', r'\1', s)
        s = re.sub(r'\\mathbb\{I\}', '𝕀', s)
        s = re.sub(r'\\mathbb\{R\}', 'ℝ', s)
    s = re.sub(r'\\([A-Za-z]+)', lambda m: SYMBOLS.get(m[1], m[1]), s)
    s = s.replace('\\\\', '\n').replace('\\{', '{').replace('\\}', '}')
    s = re.sub(r'\\[,;! ]', ' ', s)
    s = s.replace('&', ' ').replace('{', '').replace('}', '')
    return re.sub(r'[ \t]+', ' ', s).strip()


def equation_markup(tex):
    return '<div class="equation" data-latex="'+html.escape(tex,quote=True)+'">'+html.escape(plain_math(tex))+'</div>'

DERIVATION_LABELS=('eq:cusum_excursion_score_bound',
                   'eq:alarm_margin_parameter_sensitivity','eq:alarm_margin_reduction_bound',
                   'eq:calibration_objectives')


def number_derivation_equations(blocks,proposals):
    """Preview-only numbers for new derivation equations: the paper's aux cannot
    number them, so count numbered display equations in the proposed column.
    The LaTeX sources keep no \\tag; the compiled paper numbers them itself."""
    by_block={proposal['blockId']:proposal for proposal in proposals}
    pattern=re.compile(r'<div class="equation" data-latex="([^"]*)">')
    numbers={};count=0
    for block in blocks:
        if block.get('originalOnly'):continue
        proposal=by_block.get(block['id'])
        markup=proposal['proposedHtml'] if proposal else block.get('proposedHtml',block['html'])
        for match in pattern.finditer(markup):
            latex=html.unescape(match[1])
            if re.search(r'\\(?:nonumber|notag)\b',latex):continue
            count+=1
            label=re.search(r'\\label\{([^}]*)\}',latex)
            if label and label[1] in DERIVATION_LABELS:numbers[label[1]]=str(count)
    if set(numbers)!=set(DERIVATION_LABELS):raise ValueError('Derivation equations not found for numbering')
    items=[(item,field) for item in blocks for field in ('html','proposedHtml') if field in item]
    items+=[(proposal,'proposedHtml') for proposal in proposals]
    for key,number in numbers.items():
        for item,field in items:
            item[field]=item[field].replace(html.escape('\\label{'+key+'}',quote=True),
                                            html.escape('\\label{'+key+'}\\tag{'+number+'}',quote=True))
            item[field]=item[field].replace('<span class="cross-reference" title="'+key+'">(?)</span>',
                                            '<span class="cross-reference" title="'+key+'">('+number+')</span>')
    return numbers


def render_block_equations(blocks,proposals):
    """Render display math once at build time, including equations inside lists."""
    pattern=re.compile(r'<div class="equation" data-latex="([^"]*)">.*?</div>',re.S)
    fields=[(block,field) for block in blocks for field in ('html','proposedHtml') if field in block]
    fields.extend((proposal,'proposedHtml') for proposal in proposals)
    expressions={html.unescape(match[1]):None for item,field in fields for match in pattern.finditer(item[field])}
    result=subprocess.run(['node',str(HERE/'render_equations.cjs')],input=json.dumps(list(expressions)),
                          text=True,capture_output=True,check=True)
    rendered=json.loads(result.stdout)
    if len(rendered)!=len(expressions):
        raise ValueError('Incomplete block-equation rendering')
    expressions=dict(zip(expressions,rendered))
    for item,field in fields:
        item[field]=pattern.sub(lambda match:'<div class="equation" data-latex="'+match[1]+'">'+
                               expressions[html.unescape(match[1])]+'</div>',item[field])



class Renderer:
    def __init__(self, paper):
        self.paper = paper
        self.citations = {}
        self.refs = {}
        aux = paper / 'build/autocusum_tran.aux'
        if aux.exists():
            self.refs = dict(re.findall(r'\\newlabel\{([^}]+)\}\{\{([^}]*)\}',aux.read_text()))
        bbl = paper / 'build/autocusum_tran.bbl'
        if bbl.exists():
            for key in re.findall(r'\\bibitem(?:\[[^]]*\])?\{([^}]+)\}', bbl.read_text()):
                self.citations.setdefault(key, len(self.citations) + 1)
        self.blocks = []
        self.counters = {}
        self.outline = []

    def inline(self, text):
        out, i = [], 0
        while i < len(text):
            display=re.match(r'\\begin\{(equation\*?|align\*?|displaymath)\}',text[i:])
            if display:
                closing=r'\end{'+display[1]+'}'
                end=text.find(closing,i+len(display[0]))
                if end<0:raise ValueError('Unclosed display equation inside text')
                end+=len(closing)
                out.append(equation_markup(text[i:end]));i=end;continue
            if text.startswith(r'\[',i):
                end=text.find(r'\]',i+2)
                if end<0:raise ValueError('Unclosed bracket display inside text')
                out.append(equation_markup(text[i+2:end]));i=end+2;continue
            if text.startswith('$$', i):
                end = text.find('$$', i + 2)
                if end >= 0:
                    out.append('<span class="math-inline">'+html.escape(plain_math(text[i+2:end]))+'</span>'); i=end+2; continue
            if text[i] == '$' and (i == 0 or text[i-1] != '\\'):
                end = i + 1
                while end < len(text) and (text[end] != '$' or text[end-1]=='\\'): end += 1
                if end < len(text):
                    out.append('<span class="math-inline">'+html.escape(plain_math(text[i+1:end]))+'</span>'); i=end+1; continue
            if text.startswith('\\(', i):
                end=text.find('\\)',i+2)
                if end>=0:
                    out.append('<span class="math-inline">'+html.escape(plain_math(text[i+2:end]))+'</span>');i=end+2;continue
            if text.startswith('\\\\', i): out.append('<br>');i+=2;continue
            if text[i] == '\\':
                m=re.match(r'\\([A-Za-z]+)\*?',text[i:])
                if not m:
                    if i+1<len(text): out.append(html.escape(text[i+1]));i+=2;continue
                else:
                    cmd=m[1];i+=len(m[0])
                    if cmd in ('label','vspace','hspace','rule'):
                        _,i=group(text,i);continue
                    if cmd in ('cite','citep','citet'):
                        value,i=group(text,i)
                        keys=[k.strip() for k in value.split(',')]
                        numbers=[]
                        for key in keys:
                            self.citations.setdefault(key,len(self.citations)+1);numbers.append(str(self.citations[key]))
                        out.append('<span class="citation" title="'+html.escape(value,quote=True)+'">['+', '.join(numbers)+']</span>');continue
                    if cmd in ('ref','eqref'):
                        value,i=group(text,i)
                        label=self.refs.get(value,value)
                        out.append('<span class="cross-reference" title="'+html.escape(value,quote=True)+'">'+html.escape(('('+label+')') if cmd=='eqref' else label)+'</span>');continue
                    if cmd=='IEEEPARstart':
                        a,i=group(text,i);b,i=group(text,i);out.append(self.inline(a+b));continue
                    if cmd in ('textbf','textit','emph','textsc','texttt','textrm','textnormal','mathrm','mathbf','mathcal','mbox','underline'):
                        value,i=group(text,i)
                        tag={'textbf':'strong','textit':'em','emph':'em','texttt':'code','underline':'u'}.get(cmd,'span')
                        cls=' class="small-caps"' if cmd=='textsc' else ''
                        out.append('<'+tag+cls+'>'+self.inline(value)+'</'+tag+'>');continue
                    if cmd in ('multicolumn','multirow'):
                        _,i=group(text,i);_,i=group(text,i);value,i=group(text,i);out.append(self.inline(value));continue
                    if cmd in ('begin','end'):
                        _,i=group(text,i);continue
                    if cmd in ('centering','toprule','midrule','bottomrule','hline','nonumber','small','footnotesize','normalsize','noindent'):
                        continue
                    if cmd in SYMBOLS: out.append(html.escape(SYMBOLS[cmd]));continue
                    # Preserve readable text for unknown inline commands.
                    if i<len(text) and text[i]=='{':
                        value,i=group(text,i);out.append(self.inline(value));continue
                    out.append(html.escape(cmd));continue
            char=text[i]
            if char=='{':
                value,i=group(text,i);out.append(self.inline(value));continue
            if char=='}': i+=1;continue
            out.append(html.escape(' ' if char=='~' else char));i+=1
        return ''.join(out).replace('---','—').replace('--','–').replace('``','“').replace("''",'”')

    def add(self, kind, raw, source, line, content, **extra):
        self.counters[source]=self.counters.get(source,0)+1
        prefix=re.sub(r'[^A-Za-z0-9_-]+','-',str(Path(source).with_suffix('')))
        block_id=prefix+'-'+str(self.counters[source]).zfill(3)
        block=dict(id=block_id,kind=kind,latex=raw,html=content,source=source,line=line,
                   sourceHash=hashlib.sha256(raw.encode()).hexdigest(),**extra)
        self.blocks.append(block)
        if kind=='heading': self.outline.append(dict(id=block_id,title=re.sub('<[^>]+>','',content),level=extra.get('level',2)))
        return block

    def environment(self, name, raw):
        inner=re.sub(r'^\\begin\{'+re.escape(name)+r'\}(?:\[[^]]*\])?', '',raw).strip()
        inner=re.sub(r'\\end\{'+re.escape(name)+r'\}\s*$', '',inner)
        if name.startswith('figure'):
            pictures=[]
            for path in re.findall(r'\\includegraphics(?:\[[^]]*\])?\{([^}]+)\}',inner):
                source=(self.paper/path).resolve()
                if not source.is_relative_to(self.paper.resolve()): raise ValueError('Image outside paper')
                if source.exists():
                    target=HERE/'assets'/Path(path);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
                    pictures.append('<img loading="lazy" src="assets/'+html.escape(path,quote=True)+'" alt="Figura del manuscrito">')
            cap=re.search(r'\\caption\s*\{',inner)
            caption=self.inline(group(inner,cap.end()-1)[0]) if cap else ''
            return '<figure><div class="paper-images">'+''.join(pictures)+'</div><figcaption>'+caption+'</figcaption></figure>'
        if name.startswith('table'):
            tab=re.search(r'\\begin\{(tabularx|tabular)\}',inner)
            table=''
            if tab:
                pos=tab.end()
                if tab[1]=='tabularx': _,pos=group(inner,pos)
                _,pos=group(inner,pos)
                end=inner.find('\\end{'+tab[1]+'}',pos)
                body=inner[pos:end]
                body=re.sub(r'\\(?:toprule|midrule|bottomrule|hline)\b','',body)
                body=re.sub(r'\\cmidrule(?:\([^)]*\))?\{[^}]*\}','',body)
                rows=[]
                for row in re.split(r'\\\\(?:\[[^]]*\])?',body):
                    if not row.strip(): continue
                    cells=[];current=[];depth=0;j=0
                    while j<len(row):
                        if row[j]=='\\' and j+1<len(row) and row[j+1]=='&': current.extend(('\\','&'));j+=2;continue
                        if row[j]=='{':depth+=1
                        if row[j]=='}':depth-=1
                        if row[j]=='&' and depth==0:cells.append(''.join(current));current=[]
                        else:current.append(row[j])
                        j+=1
                    cells.append(''.join(current))
                    rendered=[]
                    for cell in cells:
                        span=re.search(r'\\multicolumn\{(\d+)\}',cell)
                        rendered.append('<td'+(' colspan="'+span[1]+'"' if span else '')+'>'+self.inline(cell.strip())+'</td>')
                    rows.append('<tr>'+''.join(rendered)+'</tr>')
                table='<div class="table-scroll"><table class="manuscript-table"><tbody>'+''.join(rows)+'</tbody></table></div>'
            cap=re.search(r'\\caption\s*\{',inner)
            caption=self.inline(group(inner,cap.end()-1)[0]) if cap else ''
            return '<figure>'+table+'<figcaption>'+caption+'</figcaption></figure>'
        if name in ('equation','equation*','align','align*','displaymath'):
            return equation_markup(inner)
        if name in ('itemize','enumerate'):
            tag='ol' if name=='enumerate' else 'ul'
            items=re.split(r'\\item\b',inner)[1:]
            return '<'+tag+'>'+''.join('<li>'+self.inline(x.strip())+'</li>' for x in items)+'</'+tag+'>'
        return '<p>'+self.inline(inner)+'</p>'

    def parse(self, source, text=None, line_offset=0):
        text=uncomment((self.paper/source).read_text() if text is None else text)
        token=re.compile(r'\\(section|subsection|subsubsection)\*?\s*\{|\\begin\{([^}]+)\}|\\\[')
        pos=0

        def paragraphs(fragment, start):
            # A fragment can end with one newline immediately before an equation.
            # Accept that trailing whitespace as well as blank-line separators.
            for m in re.finditer(r'\S(?:.*?\S)?(?=[ \t]*(?:\n\s*\n|\s*\Z))',fragment,re.S):
                raw=m[0].strip()
                raw=re.sub(r'\\label\{[^}]*\}', '', raw).strip()
                if not raw:continue
                output=self.inline(raw)
                if re.sub(r'<[^>]+>','',output).strip():
                    self.add('paragraph',raw,source,line_offset+text[:start+m.start()].count('\n')+1,'<p>'+output+'</p>')

        while pos<len(text):
            found=token.search(text,pos)
            if not found: paragraphs(text[pos:],pos);break
            paragraphs(text[pos:found.start()],pos)
            line=line_offset+text[:found.start()].count('\n')+1
            if found[1]:
                value,end=group(text,found.end()-1)
                level={'section':2,'subsection':3,'subsubsection':4}[found[1]]
                self.add('heading',text[found.start():end],source,line,self.inline(value),level=level)
                pos=end
            elif found[2]:
                env=found[2]
                pattern=re.compile(r'\\(begin|end)\{'+re.escape(env)+r'\}')
                depth=1;end=found.end()
                for m in pattern.finditer(text,found.end()):
                    depth += 1 if m[1]=='begin' else -1
                    if depth==0:end=m.end();break
                if depth:raise ValueError('Unclosed environment '+env+' in '+source)
                raw=text[found.start():end]
                kind='figure' if env.startswith('figure') else 'table' if env.startswith('table') else 'list' if env in ('itemize','enumerate') else 'equation'
                self.add(kind,raw,source,line,self.environment(env,raw));pos=end
            else:
                end=text.find('\\]',found.end())
                if end<0:raise ValueError('Unclosed display equation')
                raw=text[found.start():end+2]
                self.add('equation',raw,source,line,equation_markup(text[found.end():end]))
                pos=end+2


def prepare_bibliography(renderer, proposals):
    """Keep the original intact; prune and number the proposed references."""
    by_block={proposal['blockId']:proposal for proposal in proposals}
    references={block['referenceKey']:block for block in renderer.blocks
                if block['kind']=='reference'}
    numbers={}
    for block in renderer.blocks:
        if block['kind']=='reference':
            continue
        text=by_block.get(block['id'],{}).get('proposedLatex',block['latex'])
        for citation in re.finditer(r'\\cite(?:p|t)?\{([^}]+)\}',uncomment(text)):
            for key in citation[1].split(','):
                key=key.strip()
                if key not in references:
                    raise ValueError('Missing proposed reference: '+key)
                numbers.setdefault(key,len(numbers)+1)
    for key,block in references.items():
        if key in numbers:
            if block['id'] in by_block and not by_block[block['id']]['proposedLatex'].strip():
                raise ValueError('A removed reference is still cited: '+key)
            continue
        if block['id'] not in by_block:
            proposal=dict(id='reference-drop-'+key,blockId=block['id'],
                          originalHash=block['sourceHash'],proposedLatex='',proposedHtml='',
                          reason='Limpieza bibliográfica autorizada por Jorge: esta referencia ya no se cita en el texto propuesto. Retirarla de su bibliografía y conservar el texto y número originales en rojo en la columna original. Renumerar las referencias conservadas por primera aparición; no modificar la fuente original del manuscrito.',
                          status='accepted',comment='',updatedAt=0)
            proposals.append(proposal)
            by_block[block['id']]=proposal
    def renumber(markup):
        def replace(match):
            keys=html.unescape(match[2]).split(',')
            values=sorted({numbers[key.strip()] for key in keys})
            return match[1]+'['+', '.join(map(str,values))+']</span>'
        return re.sub(r'(<span class="citation" title="([^"]*)">).*?</span>',replace,markup)
    for block in renderer.blocks:
        proposal=by_block.get(block['id'])
        markup=proposal['proposedHtml'] if proposal else block['html']
        if block['kind']=='reference':
            key=block['referenceKey']
            if key in numbers:
                markup=re.sub(r'(<p class="reference"><span>)\[[^]]*\]',
                              lambda match:match[1]+'['+str(numbers[key])+']',markup,count=1)
        else:
            markup=renumber(markup)
        if proposal:
            proposal['proposedHtml']=markup
        else:
            block['proposedHtml']=markup
    entries={}
    for path in (renderer.paper/'refs.bib',HERE/'proposed-references.bib',HERE/'cusum-related-references.bib'):
        source=path.read_text()
        for match in re.finditer(r'(?m)^@\w+\s*\{',source):
            content,end=group(source,match.end()-1)
            key=content.split(',',1)[0].strip()
            if key in entries:
                raise ValueError('Duplicate bibliography entry: '+key)
            entries[key]=source[match.start():end]
    missing=set(numbers)-entries.keys()
    if missing:
        raise ValueError('Missing BibTeX entries: '+', '.join(sorted(missing)))
    (HERE/'bibliography-proposed.bib').write_text(
        '% Generated from the current proposed paper; ordered by first citation.\n\n'+
        '\n\n'.join(entries[key] for key in numbers)+'\n')
    heading=next(block for block in renderer.blocks
                 if block['kind']=='heading' and block['latex']=='References')
    return dict(numbers=numbers,proposedOrder=[references[key]['id'] for key in numbers],
                removed=[key for key in references if key not in numbers],heading=heading['id'])


def build(paper):
    renderer=Renderer(paper)
    main=(paper/'autocusum_tran.tex').read_text()
    title_match=re.search(r'\\title\s*\{',main)
    title=group(main,title_match.end()-1)[0]
    ab=re.search(r'\\begin\{abstract\}(.*?)\\end\{abstract\}',main,re.S)
    renderer.add('heading',r'\section*{Abstract}','autocusum_tran.tex',main[:ab.start()].count('\n')+1,'Abstract',level=2)
    renderer.parse('autocusum_tran.tex',ab[1],main[:ab.start(1)].count('\n'))
    keywords=re.search(r'\\begin\{IEEEkeywords\}(.*?)\\end\{IEEEkeywords\}',main,re.S)
    if keywords:
        renderer.add('paragraph',keywords[1].strip(),'autocusum_tran.tex',main[:keywords.start(1)].count('\n')+1,
                     '<p><strong>Keywords — </strong>'+renderer.inline(keywords[1].strip())+'</p>')
    sections=re.findall(r'\\subfile\{([^}]+)\}',uncomment(main))
    for sec in sections:
        renderer.parse(sec if sec.endswith('.tex') else sec+'.tex')
    bbl=paper/'build/autocusum_tran.bbl'
    if bbl.exists():
        renderer.add('heading','References','build/autocusum_tran.bbl',1,'References',level=2)
        entries=re.split(r'\\bibitem(?:\[[^]]*\])?\{([^}]+)\}',bbl.read_text())
        for i in range(1,len(entries)-1,2):
            key,body=entries[i:i+2]
            body=body.split('\\end{thebibliography}')[0]
            body=re.sub(r'\\(?:newblock|relax)\b',' ',body)
            body=re.sub(r'\\BIB[A-Za-z]+(?:\[[^]]*\])?', '',body)
            body=re.sub(r'\\providecommand.*?(?=\n|$)','',body)
            number=renderer.citations.get(key,'?')
            renderer.add('reference',body,'build/autocusum_tran.bbl',1,
                         '<p class="reference"><span>['+str(number)+']</span> '+renderer.inline(body)+'</p>',referenceKey=key)
    source_files=['autocusum_tran.tex']+[s if s.endswith('.tex') else s+'.tex' for s in sections]
    manifest={name:hashlib.sha256((paper/name).read_bytes()).hexdigest() for name in source_files}
    source_hash=hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
    opening_blocks=[b for b in renderer.blocks if b['source']=='sections/1_introduction.tex' and b['kind']=='paragraph'][:6]
    opening=opening_blocks[0]
    # Keep the previously displayed Xu/Bostrom number while adding a general AD survey.
    renderer.citations.setdefault('xu_bostrom_2026',len(renderer.citations)+1)
    operational_source=(HERE/'operational-paragraph.tex').read_text().strip()
    operational_text,closing_text=re.split(r'\n\s*\n',operational_source,maxsplit=1)
    proposal_texts=[
        ('A widely adopted approach to anomaly detection involves learning a model of normal behavior and assigning '
         'each observation a real-valued anomaly score---a scalar that quantifies deviation from the learned norm '
         r'\cite{ruff_review_2021}. Turning these scores into actionable alarms requires a decision rule. '
         'This step does not need anomaly labels per se. For example, MERLIN and discord discovery using matrix '
         'profiles can identify anomalous subsequences retrospectively from the complete observed sequence, '
         r'without requiring a target alarm rate \cite{merlin_example,matrix_example}.'),
        ('Streaming operation, however, imposes an additional constraint: each alarm decision must be made using '
         'only the observations available at that time. Procedures that rely on the complete sequence therefore '
         'cannot be applied. The decision rule must instead be calibrated from a finite historical sample. '
         'Statistical approaches such as peaks over threshold (POT) estimate alarm thresholds from an unlabeled '
         r'sample but require the user to specify a target alarm rate \cite{pot_example}. This parameter encodes '
         'an a priori target for alarm frequency, whether justified by operational requirements, calibrated '
         'empirically, or selected heuristically. '
         r'Its streaming extensions, namely SPOT and DSPOT \cite{pot_example}, update the tail model online '
         'but still require a user-specified target alarm rate. '
         'More generally, published works often select decision parameters using labeled anomalies, aiming to '
         r'maximize test-set performance \cite{xu_bostrom_2026}.'),
        ('Even when the scoring model is trained without labels, tuning the subsequent decision rule using labeled '
         'anomalies reintroduces supervision into the detection pipeline. Because these examples may not '
         r'represent future incidents \cite{ruff_review_2021}, adjusting the rule to their score magnitudes '
         'and temporal patterns can weaken robustness to unseen anomalies. '+operational_text),
        '',
        ('The temporal structure of anomaly scores motivates a sequential approach to alarm generation. Rather than '
         'basing each alarm solely on an individual score, we introduce a second-stage rule that accumulates '
         'evidence across observations, allowing sustained departures from normal behavior to contribute jointly '
         'to the decision.'),
        ('We propose treating the anomaly score stream as a stochastic process and monitoring it for significant '
         'shifts using a '
         'cumulative sum (CUSUM) chart, a classical method from statistical process control '
         r'\cite{cusumseminal}. Instead of thresholding individual, noisy scores, CUSUM maintains a running statistic '
         'that increases when scores exceed a reference level and decreases toward zero when they fall below '
         'it, allowing small but persistent score increases to accumulate into detectable evidence '
         r'\cite{cusumpersistent}. These properties motivate three practical benefits:')]
    # The introduction, including the contribution and roadmap, is approved.
    proposals=[dict(id='intro-opening-'+str(i).zfill(3),blockId=block['id'],originalHash=block['sourceHash'],
                   proposedLatex=text,proposedHtml='<p>'+renderer.inline(text)+'</p>' if text else '',
                   reason=('Introducción de CUSUM aprobada: perspectiva del proceso estocástico, vigilancia de cambios significativos y contraste con puntuaciones individuales y ruidosas. Se retira la frase sobre memoria temporal para no repetir la viñeta de consolidación de episodios y se adopta «, allowing».' if i==6 else
                           'Formulación secuencial aprobada. Se retiran la suposición general sobre calidad de puntuadores y el ejemplo del transformer; ambos pasajes y su posible destino se conservan en las notas de redacción.' if i==5 else
                           'Texto autorizado para el visor: MERLIN y matrix profiles retrospectivos; restricción causal de streaming; objetivo a priori de frecuencia de alarmas en POT, SPOT y DSPOT; selección supervisada de parámetros; reto de calibración con normalidad sin asumir conocimiento previo de las anomalías; presentación de calibración automática de una regla secuencial sin tasa objetivo elegida por el usuario. Se retiran la crítica de la muestra finita, la cita long_running_streams [7] y la suposición general de que los puntuadores ya discriminan adecuadamente.'
                           if text else 'Retirada autorizada del párrafo «An open gap remains»: repite la motivación y contiene afirmaciones generales sobre inexistencia de métodos, costes y confianza. Se mantiene intacto el manuscrito original.'),
                   status='accepted',comment='',updatedAt=0)
               for i,(block,text) in enumerate(zip(opening_blocks,proposal_texts),1)]
    benefits=next(block for block in renderer.blocks
                  if block['source']=='sections/1_introduction.tex' and block['kind']=='list'
                  and r'\textbf{Robustness to noise:}' in block['latex'])
    benefits['reviewStatus']='accepted'
    calibration=renderer.blocks[renderer.blocks.index(benefits)+1]
    if calibration['kind']!='paragraph' or not calibration['latex'].startswith('However, applying a CUSUM chart'):
        raise ValueError('Missing calibration transition after the CUSUM benefits')
    calibration['reviewStatus']='accepted'
    for number,block,filename,reason in (
        (7,benefits,'cusum-benefits.tex',
         'Propuesta aprobada: tolerancia posible a fluctuaciones, contraste con umbral puntual, efecto de filtrado, sensibilidad a cambios sostenidos y consolidación posible de episodios. Se retiran las garantías generales y las citas que no las sustentan; se reutilizan Page y Hundman.'),
        (8,calibration,'cusum-calibration.tex',
         'Propuesta aprobada: recuperar la transición «However… We therefore…», vincular los beneficios a la elección del valor de referencia y del límite de decisión, y presentar su calibración no supervisada con normalidad para streaming. La distinción sobre no exigir una tasa objetivo se reserva para las contribuciones.')):
        text=(HERE/filename).read_text().strip()
        markup=renderer.environment('itemize',text) if block['kind']=='list' else '<p>'+renderer.inline(text)+'</p>'
        proposals.append(dict(id='intro-opening-'+str(number).zfill(3),blockId=block['id'],
                              originalHash=block['sourceHash'],proposedLatex=text,proposedHtml=markup,
                              reason=reason,status='accepted',comment='',updatedAt=0))
    contributions_position=next(i for i,block in enumerate(renderer.blocks)
                                if block['source']=='sections/1_introduction.tex' and block['kind']=='heading'
                                and 'Contributions and Paper Structure' in block['html'])
    contribution_blocks=[]
    for block in renderer.blocks[contributions_position+1:]:
        if block['kind']=='heading':break
        if block['kind']=='paragraph':contribution_blocks.append(block)
    if len(contribution_blocks)!=2:raise ValueError('Expected two paragraphs in Contributions and Paper Structure')
    for number,block,filename,reason in (
        (9,contribution_blocks[0],'contributions.tex',
         'El 14 de diciembre Jorge confirma que PC ha aprobado la frase de evaluación single-incident de Contribuciones y solicita verde. Retirar solo su marca cyan y flag de navegación; conservar texto exacto y el resto del párrafo aprobado. Los pasajes relacionados de preparación de datos y motivación de intrusiones siguen cyan hasta aprobación específica. No aplicar al manuscrito.'),
        (10,contribution_blocks[1],'paper-structure.tex',
         'Itinerario del artículo aprobado por Jorge: versión concisa, con mención del procedimiento de calibración y todas las referencias a secciones.')):
        text=(HERE/filename).read_text().strip()
        markup='<p>'+renderer.inline(text)+'</p>'
        proposals.append(dict(id='intro-opening-'+str(number).zfill(3),blockId=block['id'],
                              originalHash=block['sourceHash'],proposedLatex=text,
                              proposedHtml=markup,
                              reason=reason,status='accepted',comment='',updatedAt=0))
    modeling_position=next(i for i,block in enumerate(renderer.blocks)
                           if block['source']=='sections/2_related_work.tex' and block['kind']=='heading'
                           and 'The Modeling Paradigms for Streaming Anomaly Detection' in block['html'])
    modeling_blocks=[]
    for block in renderer.blocks[modeling_position+1:]:
        if block['kind']=='heading':break
        if block['kind']=='paragraph':modeling_blocks.append(block)
    if len(modeling_blocks)!=4:raise ValueError('Expected four paragraphs in the modeling-paradigms subsection')
    modeling_texts=re.split(r'\n\s*\n',(HERE/'modeling-paradigms.tex').read_text().strip())
    if len(modeling_texts)!=3:raise ValueError('Expected three proposed modeling-paradigms paragraphs')
    modeling_reasons=[
        'Párrafo aprobado por Jorge: objetivo de AD, posible sesgo hacia patrones conocidos y escasez de etiquetas, con transición «This concern, together with…». Ejemplos concretos: likelihood [24], separación de vecinos [25], sparsity local relativa [26], y reconstrucción y forecasting por discrepancias entre outputs y valores observados [28]. Se retiran «Several modeling families…», negative log-likelihood y la mención explícita de autoencoders [27]. Mantener «can» y «zero-day» entre comillas, sin prometer robustez universal.',
        'Propuesta aprobada por Jorge: conservar la apertura sobre capacidad no lineal (Darban [28]) y explicar recurrentes mediante estado oculto y transformers mediante self-attention [28,31]. Desde la perspectiva de AutoCUSUM, el puntuador entrenado es un componente previo; la calibración opera sobre sus scores sin modificarlo. Los detalles arquitectónicos y el número de modelos se reservan para la descripción experimental.',
        'Propuesta aprobada por Jorge: retirar la descripción generalizada de encoder-decoder enmascarado; no representa todos los transformers y no es necesaria para presentar una regla de decisión sobre scores.',
        'Propuesta aprobada por Jorge: cerrar el apartado con la diferencia entre ranking (AUROC [28]) y una regla operativa, y el problema del F1 con umbral optimizado retrospectivamente en test [78]. Trasladar la discusión de validación etiquetada al siguiente subapartado y reservar la comparación con scores fijos para el protocolo experimental. No afirmar que AUROC sea la métrica más prevalente.']
    for number,(block,text,reason) in enumerate(zip(modeling_blocks,
            [modeling_texts[0],modeling_texts[1],'',modeling_texts[2]],modeling_reasons),1):
        proposals.append(dict(id='related-modeling-'+str(number).zfill(3),blockId=block['id'],
                              originalHash=block['sourceHash'],proposedLatex=text,
                              proposedHtml='<p>'+renderer.inline(text)+'</p>' if text else '',
                              reason=reason,status='accepted',comment='',updatedAt=0))
    thresholding_position=next(i for i,block in enumerate(renderer.blocks)
                               if block['source']=='sections/2_related_work.tex' and block['kind']=='heading'
                               and 'Unsupervised Thresholding for Anomaly Scores' in block['html'])
    thresholding_blocks=[]
    for block in renderer.blocks[thresholding_position+1:]:
        if block['kind']=='heading':break
        if block['kind']=='paragraph':thresholding_blocks.append(block)
    if len(thresholding_blocks)!=3:raise ValueError('Expected three paragraphs in the thresholding subsection')
    thresholding_drafts=[
        ('thresholding-opening.tex',
         'Propuesta aprobada por Jorge: apertura sobre calibrar reglas de decisión cuando no hay etiquetas de anomalía; SD/MAD/IQR con Yang [39] tras su descripción y percentiles con Ruff [79]. Los multiplicadores y percentiles pueden fijarse a priori sin ajuste empírico, pero dejan el comportamiento de alarma dependiente de preferencias operativas del usuario. Mantener la distinción con los posibles supuestos estadísticos, como Gaussianidad, y la cobertura limitada de extremos normales en una muestra histórica [10]. No afirmar que toda regla sea gaussiana, que elegir sin etiquetas reintroduzca supervisión o que AutoCUSUM elimine la incertidumbre de calibración.'),
        ('thresholding-evt.tex',
         'Propuesta aprobada por Jorge: formulación acordada del riesgo como probabilidad nominal que define el límite final y su cota de extremos [10], sin repetir «nominal». Compromiso entre aproximación EVT y número de excesos [42], diagnósticos gráficos con interpretación visual subjetiva [43], cuantiles empíricos [10] y selección automática con goodness-of-fit [45]. Estas técnicas no eligen el riesgo. Las extensiones actualizan el modelo online; SPOT supone estacionariedad y DSPOT resta una media local móvil para cambios de nivel. Cierre acordado: ninguna elimina la dependencia de un riesgo prescrito y un umbral inicial de ajuste. La cota es nominal bajo el modelo, no una garantía incondicional de frecuencia observada; no confundir riesgo con prevalencia de anomalías ni POT con la necesidad de observar el flujo futuro completo.'),
        ('thresholding-operating-point.tex',
         'Propuesta aprobada por Jorge: distinguir la estimación de estadísticas de la selección del punto operativo. Recuperar [47] para requisitos operativos y conocimiento del dominio, que dejan al usuario la cuantificación previa del comportamiento de alarma. Contraponer el ajuste con validación etiquetada y su posible sesgo hacia anomalías conocidas. Presentar AutoCUSUM como calibración automática de parámetros desde normalidad bajo un criterio fijo, sin etiquetas ni tasa objetivo del usuario. Retirar «arbitrary» y la implicación de ausencia total de elecciones de diseño; no afirmar que estas vías agoten la literatura ni que el criterio se derive de primeros principios.')]
    for number,(block,(filename,reason)) in enumerate(zip(thresholding_blocks,thresholding_drafts),1):
        text=(HERE/filename).read_text().strip()
        proposals.append(dict(id='related-thresholding-'+str(number).zfill(3),blockId=block['id'],
                              originalHash=block['sourceHash'],proposedLatex=text,
                              proposedHtml='<p>'+renderer.inline(text)+'</p>',
                              reason=reason,status='accepted',comment='',updatedAt=0))
    cusum_position=next(i for i,block in enumerate(renderer.blocks)
                        if block['source']=='sections/2_related_work.tex' and block['kind']=='heading'
                        and 'CUSUM for Change and Anomaly Detection' in block['html'])
    cusum_opening=renderer.blocks[cusum_position+1]
    if cusum_opening['kind']!='paragraph' or not cusum_opening['latex'].startswith('CUSUM '):
        raise ValueError('Missing opening paragraph in the CUSUM related-work subsection')
    text=(HERE/'cusum-related-opening.tex').read_text().strip()
    proposals.append(dict(id='related-cusum-001',blockId=cusum_opening['id'],
                          originalHash=cusum_opening['sourceHash'],proposedLatex=text,
                          proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Propuesta aprobada por Jorge: conservar el origen SPC [18] y presentar tres comportamientos: excursiones breves moderadas que pueden disiparse, excursiones suficientemente grandes que pueden producir alarma inmediata y desviaciones menores persistentes por encima de la referencia que pueden acumularse [49]. Cierre aprobado «When appropriately calibrated…»: filtrado temporal condicional y sensibilidad a desviaciones abruptas y persistentes. No reducir la motivación a pequeños cambios de media ni prometer robustez universal al ruido. Mantener retiradas la comparación con Shewhart [48] y la afirmación de intuición visual por cambios de pendiente.',
                          status='accepted',comment='',updatedAt=0))
    cusum_parameters=renderer.blocks[cusum_position+2]
    if cusum_parameters['kind']!='paragraph' or not cusum_parameters['latex'].startswith('In its standard formulation, a CUSUM chart'):
        raise ValueError('Missing CUSUM parameter-selection paragraph')
    text=(HERE/'cusum-related-parameters.tex').read_text().strip()
    proposals.append(dict(id='related-cusum-002',blockId=cusum_parameters['id'],
                          originalHash=cusum_parameters['sourceHash'],proposedLatex=text,
                          proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Propuesta aprobada por Jorge: conservar la definición de kappa y h [49], definir ARL [50] sin «under specified process conditions», e introducir ARL_0 y ARL_1 para normalidad y anomalía. Incorporar literalmente el cierre aprobado: evaluar ARL_1 requiere ejemplos etiquetados o supuestos a priori sobre el comportamiento anómalo, en contraste con el objetivo específico de calibrar desde normalidad sin etiquetas ni target shift del usuario. Mantener el orden «labeled examples or a priori assumptions». No presentar las hipótesis de cambio como supervisión por sí mismas ni ARL_1 como demora universal para cualquier anomalía.',
                          status='accepted',comment='',updatedAt=0))
    cusum_applications=renderer.blocks[cusum_position+3]
    if cusum_applications['kind']!='paragraph' or not cusum_applications['latex'].startswith('Because CUSUM'):
        raise ValueError('Missing CUSUM applications paragraph')
    cusum_applications_source=(HERE/'cusum-related-applications.tex').read_text()
    cusum_applications_paragraphs=re.split(r'\n\s*\n',cusum_applications_source.strip())
    if len(cusum_applications_paragraphs)!=2:
        raise ValueError('Expected two CUSUM applications paragraphs')
    text=cusum_applications_paragraphs[0]
    proposals.append(dict(id='related-cusum-003',blockId=cusum_applications['id'],
                          originalHash=cusum_applications['sourceHash'],proposedLatex=text,
                          proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Párrafo aprobado por Jorge: conservar aplicaciones [49,51,52], el argumento del post-processing y los precedentes Goh [53] y Wu [54]. Sustituir literalmente el cierre de Wu por «but prescribed the size of the change to be detected and the alarm threshold, without explaining how either value was determined». No atribuir selección visual ni calibración con etiquetas. Marcar solo este primer párrafo en verde en ambas columnas, sin comparación de palabras; el original permanece intacto. Los dos párrafos nuevos sobre Gong/Wang y AutoCUSUM quedan pendientes en amarillo como añadidos independientes.',
                          status='accepted',comment='',updatedAt=0))
    insertion_position=renderer.blocks.index(cusum_applications)+1
    text=cusum_applications_paragraphs[1]
    line=cusum_applications_source[:cusum_applications_source.index(text)].count('\n')+1
    addition=renderer.add('paragraph',text,'../paper-review/cusum-related-applications.tex',line,
                          '<p>'+renderer.inline(text)+'</p>',
                          proposedOnly=True,reviewStatus='accepted')
    addition['id']='related-cusum-additional-studies'
    renderer.blocks.remove(addition)
    renderer.blocks.insert(insertion_position,addition)
    methodology_position=next(i for i,block in enumerate(renderer.blocks)
                              if block['source']=='sections/3_methodology.tex'
                              and block['kind']=='heading' and block.get('level')==2)
    methodology_opening=renderer.blocks[methodology_position+1]
    if methodology_opening['kind']!='paragraph':
        raise ValueError('Missing methodology opening paragraph')
    text=(HERE/'methodology-overview.tex').read_text().strip()
    proposals.append(dict(id='methodology-overview-001',blockId=methodology_opening['id'],
                          originalHash=methodology_opening['sourceHash'],proposedLatex=text,
                          proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Apertura aprobada por Jorge: presentar la figura y las dos etapas con scores escalares, y usar «an automatically calibrated CUSUM chart» en lugar de destacar aquí que es unilateral. Nombrar kappa/h y separar calibración conjunta con una muestra finita normal de operación con parámetros fijos. Mantener el modelo puntuador genérico; la formulación unilateral se explicará después. Marcar en verde en ambas columnas, sin comparación de palabras.',
                          status='accepted',comment='',updatedAt=0))
    architecture=renderer.blocks[methodology_position+2]
    if architecture['kind']!='figure' or 'fig:architecture' not in architecture['latex']:
        raise ValueError('Missing methodology architecture figure')
    text=(HERE/'methodology-architecture.tex').read_text().strip()
    figure_html=renderer.environment('figure*',text)
    proposals.append(dict(id='methodology-architecture-001',blockId=architecture['id'],
                          originalHash=architecture['sourceHash'],proposedLatex=text,
                          proposedHtml=figure_html,
                          reason='Caption aprobada por Jorge: Stage 1 genera scores y Stage 2 produce etiquetas binarias mediante CUSUM calibrado automáticamente por AutoCUSUM. A petición de Jorge, PROVISIONAL forma ahora parte de los píxeles de la copia PNG, mediante la herramienta integrada de edición de imágenes, y se retira el rótulo separado de HTML y LaTeX. Mantener intacta la imagen original de comparación. El rediseño genérico de Stage 1 sigue como TODO hasta conocer resultados y puntuadores definitivos; esta representación provisional permanece verde.',
                          status='accepted',comment='',updatedAt=0))
    score_generation_position=next(i for i,block in enumerate(renderer.blocks)
                                   if block['source']=='sections/3_methodology.tex'
                                   and block['kind']=='heading'
                                   and 'Stage 1: Anomaly Score Generation' in block['html'])
    score_interface=renderer.blocks[score_generation_position+1]
    if score_interface['kind']!='paragraph' or not score_interface['latex'].startswith('The scoring block'):
        raise ValueError('Missing scoring interface paragraph')
    text=(HERE/'methodology-score-interface.tex').read_text().strip()
    proposals.append(dict(id='methodology-score-interface-001',blockId=score_interface['id'],
                          originalHash=score_interface['sourceHash'],proposedLatex=text,
                          proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Párrafo aprobado por Jorge: conservar entrenamiento en normalidad, «condenses», x_t en R^n, secuencia de scores indexada desde 1, dominio R_+ por preferencia explícita, causalidad y orientación del score. Retirar la última oración sobre suministro de valores a AutoCUSUM y modelo fijo porque reitera la arquitectura. No usar «we assume» ni «without loss of generality». Marcar verde en ambas columnas, sin comparación de palabras; avanzar a las ventanas temporales.',
                          status='accepted',comment='',updatedAt=0))
    score_windows=renderer.blocks[score_generation_position+2]
    if score_windows['kind']!='paragraph' or not score_windows['latex'].startswith('For parallelizable scoring models'):
        raise ValueError('Missing sliding-window scoring paragraph')
    text=(HERE/'methodology-score-windows.tex').read_text().strip()
    proposals.append(dict(id='methodology-score-windows-001',blockId=score_windows['id'],
                          originalHash=score_windows['sourceHash'],proposedLatex=text,
                          proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Párrafo aprobado por Jorge: abrir con dos mecanismos comunes de contexto temporal, actualizar un estado recurrente y usar ventanas explícitas, sin afirmar predominancia ni exhaustividad. Retirar la cláusula de combinación y la reiteración de causalidad, ya descrita antes. Unir la ventana trailing ordenada de longitud w (símbolo revisado por Jorge) y la asociación de s_t con la observación más reciente en una sola oración: el puntuador transforma la ventana en el score de esa observación. No fijar una arquitectura ni modificar puntuadores. Precisar el tratamiento inicial y la alineación de los scores al cerrar el protocolo experimental.',
                          status='accepted',comment='',updatedAt=0))
    # Keep the inherited attention description visible but provisionally placed.
    transformer_description=next(block for block in renderer.blocks
                                 if block['source']=='sections/3_methodology.tex'
                                 and block['kind']=='paragraph'
                                 and block['latex'].startswith('In the proposed system illustrated'))
    transformer_position=renderer.blocks.index(transformer_description)
    attention_blocks=renderer.blocks[transformer_position:transformer_position+3]
    if ([block['kind'] for block in attention_blocks]!=['paragraph','equation','paragraph']
            or not attention_blocks[-1]['latex'].startswith('where the softmax')):
        raise ValueError('Missing transformer attention description')
    for block in attention_blocks:
        block['reviewStatus']='provisional'
    forecasting_blocks=renderer.blocks[transformer_position+3:transformer_position+6]
    if ([block['kind'] for block in forecasting_blocks]!=['paragraph','equation','paragraph']
            or not forecasting_blocks[0]['latex'].startswith('To obtain the anomaly scores')
            or not forecasting_blocks[-1]['latex'].startswith('The model is trained')):
        raise ValueError('Missing forecasting score description')
    forecasting_text=(HERE/'methodology-score-forecasting.tex').read_text().strip().split('\n\n')
    if len(forecasting_text)!=2:
        raise ValueError('Expected forecasting introduction and equation')
    # The former closing paragraph is proposed for deletion after moving training above.
    forecasting_text.append('')
    for number,(block,text) in enumerate(zip(forecasting_blocks,forecasting_text),start=1):
        markup=('' if not text else renderer.environment('equation',text) if block['kind']=='equation'
                else '<p>'+renderer.inline(text)+'</p>')
        proposals.append(dict(id='methodology-score-forecasting-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason='Pasaje aprobado por Jorge en verde: usar el predictor causal f_theta(x_<t), introducir theta y la historia, cubrir ventanas de longitud w y contexto recurrente sin desarrollar la ecuación de estado. Cambiar m por w también en el párrafo aprobado anterior, por petición explícita. Por petición de Jorge, integrar «Each model is trained to minimize the mean squared error (MSE) of its predictions on normal sequences» en el párrafo introductorio y usar después «During monitoring, the anomaly score is the very same MSE between the predicted and observed values». Eliminar el cierre separado: la ecuación ya define el uso de MSE como score y antes se ha explicado la orientación de los valores. Corrección MSE aprobada explícitamente por Jorge: definir el score como (1/n)||x_t-f_theta(x_<t)||_2^2 y recuperar que se minimiza mean squared prediction error en entrenamiento y se usa la misma cantidad durante monitoring. Se aplica también la corrección puntual MSE al manuscrito v2 para concordar con la implementación; Jorge aprueba ahora la reformulación completa para el visor, incluida la eliminación del cierre; no se aplican esas otras revisiones al manuscrito. No cambiar implementaciones, familias definitivas ni warm-up.',
                              status='accepted',comment='',updatedAt=0))
    stage2_position=next(i for i,block in enumerate(renderer.blocks)
                         if block['source']=='sections/3_methodology.tex'
                         and block['kind']=='heading' and 'Stage 2:' in block['latex'])
    stage2_opening=renderer.blocks[stage2_position+1]
    if stage2_opening['kind']!='paragraph' or not stage2_opening['latex'].startswith('Stage~2,'):
        raise ValueError('Missing Stage 2 opening paragraph')
    text=(HERE/'methodology-stage2-overview.tex').read_text().strip()
    proposals.append(dict(id='methodology-stage2-overview-001',blockId=stage2_opening['id'],
                          originalHash=stage2_opening['sourceHash'],proposedLatex=text,
                          proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Párrafo aprobado por Jorge en verde: abrir con la transformación de la secuencia ordenada de scores en etiquetas binarias y el significado de 0/1. Por petición de Jorge, conservar el énfasis en la contribución con la frase «The automatic joint calibration of the CUSUM parameters constitutes the core methodological contribution of this work», atribuyendo la novedad a la calibración y no al chart clásico. Nombrar kappa/h y su calibración conjunta con scores normales previa a monitoring, con parámetros fijos durante operación. No introducir resets ni desarrollar todavía la recurrencia u objetivos de optimización. Marcar verde en ambas columnas, sin comparación de palabras; avanzar a la transformación CUSUM.',
                          status='accepted',comment='',updatedAt=0))
    recurrence_position=next(i for i,block in enumerate(renderer.blocks)
                             if block['source']=='sections/3_methodology.tex'
                             and block['kind']=='paragraph'
                             and block['latex'].startswith('In our setting, normal behavior'))
    recurrence_blocks=renderer.blocks[recurrence_position:recurrence_position+3]
    if [block['kind'] for block in recurrence_blocks]!=['paragraph','equation','paragraph']:
        raise ValueError('Missing CUSUM recurrence passage')
    recurrence_text=(HERE/'methodology-cusum-recurrence.tex').read_text().strip().split('\n\n')
    if len(recurrence_text)!=3:
        raise ValueError('Expected CUSUM introduction, equation and explanation')
    for number,(block,text) in enumerate(zip(recurrence_blocks,recurrence_text),start=1):
        markup=(renderer.environment('equation',text) if block['kind']=='equation'
                else '<p>'+renderer.inline(text)+'</p>')
        proposals.append(dict(id='methodology-cusum-recurrence-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason=('Corrección de coherencia aprobada por Jorge en verde: usar C>h y admitir h>=0, conforme al código original de calibración y despliegue y a los experimentos. Jorge confirma el cambio después de ver la comparación antes/después. Conservar el resto del párrafo aprobado, la introducción y la ecuación de recurrencia. No modificar el texto ni los experimentos en esta aprobación.' if number==3 else 'Revisión solicitada por Jorge: retirar la frase sobre disipación del efecto de un spike de esta sección, pues el filtrado ya se explica en la introducción. Recuperar el flujo directo definición de kappa, secuencia C, límite h y regla binaria. Jorge aprueba de nuevo el párrafo de kappa en verde; conservar introducción y ecuación de recurrencia verdes. No modificar fuentes del manuscrito ni implementaciones.'),
                              status='accepted',comment='',updatedAt=0))
    decision_blocks=renderer.blocks[recurrence_position+3:recurrence_position+5]
    if ([block['kind'] for block in decision_blocks]!=['paragraph','equation']
            or not decision_blocks[0]['latex'].startswith('The resulting accumulation sequence')):
        raise ValueError('Missing CUSUM decision-limit paragraph and equation')
    for number,block in enumerate(decision_blocks,start=1):
        text='' if block['kind']=='paragraph' else block['latex']
        markup='' if not text else renderer.environment('equation',text)
        proposals.append(dict(id='methodology-cusum-decision-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason=('Corrección de coherencia aprobada por Jorge en verde: la etiqueta positiva se define por C>h, como en calibración, despliegue y experimentos. Jorge confirma esta ecuación tras revisar la comparación antes/después. Conservar la fórmula y no modificar la recurrencia ni los experimentos.' if number==2 else 'Fusión aprobada por Jorge en verde: trasladar el contenido del párrafo sobre C y h al cierre que define kappa, después de la recurrencia, y eliminar el bloque separado para no duplicarlo. La corrección posterior de C>h se recoge en el párrafo fusionado y en la ecuación; conservar esta eliminación aprobada.'),
                              status='accepted',comment='',updatedAt=0))
    episodes=renderer.blocks[recurrence_position+5]
    if episodes['kind']!='paragraph' or not episodes['latex'].startswith('After an anomalous episode'):
        raise ValueError('Missing post-decision alarm-episode paragraph')
    text=(HERE/'methodology-cusum-episodes.tex').read_text().strip()
    proposals.append(dict(id='methodology-cusum-episodes-001',blockId=episodes['id'],
                          originalHash=episodes['sourceHash'],proposedLatex=text,
                          proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Corrección de coherencia aprobada por Jorge en verde: usar above en lugar de at or above para concordar con la regla estricta C>h. Jorge confirma el párrafo después de revisar la comparación antes/después. Conservar la definición aprobada de episodio como tramo contiguo de etiquetas positivas y la consolidación como posibilidad, sin garantizar un episodio por incidente. No reintroducir maximal, la frase sobre spikes, resets ni otros contenidos retirados. No modificar la redacción en esta aprobación.',
                          status='accepted',comment='',updatedAt=0))
    optimization_position=next(i for i,block in enumerate(renderer.blocks)
                               if block['source']=='sections/3_methodology.tex'
                               and block['kind']=='heading'
                               and 'Optimization Algorithm' in block['latex'])
    optimization_opening=renderer.blocks[optimization_position+1]
    if (optimization_opening['kind']!='paragraph'
            or not optimization_opening['latex'].startswith('The effectiveness of the decision module')):
        raise ValueError('Missing optimization opening paragraph')
    text=(HERE/'methodology-optimization-overview.tex').read_text().strip()
    proposals.append(dict(id='methodology-optimization-overview-001',
                          blockId=optimization_opening['id'],originalHash=optimization_opening['sourceHash'],
                          proposedLatex=text,proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Definición aprobada por Jorge en verde: conservar S y C(kappa) sin marcadores adicionales y declarar explícitamente el alcance normal de S durante toda la calibración. Mantener selección conjunta kappa/h y optimización restringida con objetivos calculados sobre esos scores. Conservar fuentes del manuscrito.',
                          status='accepted',comment='',updatedAt=0))
    nondegeneracy=renderer.blocks[optimization_position+2]
    if nondegeneracy['kind']!='paragraph' or not nondegeneracy['latex'].startswith('Supervised calibration'):
        raise ValueError('Missing optimization non-degeneracy paragraph')
    text=(HERE/'methodology-optimization-nondegeneracy.tex').read_text().strip()
    proposals.append(dict(id='methodology-optimization-nondegeneracy-001',
                          blockId=nondegeneracy['id'],originalHash=nondegeneracy['sourceHash'],
                          proposedLatex=text,proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Fusión aprobada por Jorge en verde: conservar el argumento de no degeneración y To operationalize this idea. Usar la frase acordada por Jorge: «AutoCUSUM instead aims to limit false alarms while preserving as much information as possible from the original anomaly score stream, relying exclusively on normal data for calibration». La exclusividad de los datos normales se refiere explícitamente a calibración. Mantener aims como formulación del objetivo, sin presentar una garantía alcanzada ni fijar aquí una medida de información. Aprobar ambos bloques en verde y avanzar a Component 1; no modificar fuentes del manuscrito.',
                          status='accepted',comment='',updatedAt=0))
    optimization_roadmap=renderer.blocks[optimization_position+3]
    if (optimization_roadmap['kind']!='paragraph'
            or not optimization_roadmap['latex'].startswith(r'\textsc{AutoCUSUM} therefore formalizes')):
        raise ValueError('Missing optimization roadmap paragraph')
    text=(HERE/'methodology-optimization-roadmap.tex').read_text().strip()
    proposals.append(dict(id='methodology-optimization-roadmap-001',
                          blockId=optimization_roadmap['id'],originalHash=optimization_roadmap['sourceHash'],
                          proposedLatex=text,proposedHtml=('<p>'+renderer.inline(text)+'</p>' if text else ''),
                          reason='Eliminación aprobada por Jorge en verde del bloque separado: su contenido de tres componentes se conserva al final del párrafo anterior, introducido por To operationalize this idea. El roadmap introduce los tres componentes y precede a Component 1. Mostrar la aprobación en verde; no duplicar el texto ni modificar fuentes del manuscrito.',
                          status='accepted',comment='',updatedAt=0))
    search_space_position=next(i for i,block in enumerate(renderer.blocks)
                               if block['source']=='sections/3_methodology.tex'
                               and block['kind']=='heading'
                               and 'Component 1: Parameter Search Space' in block['latex'])
    search_space_blocks=renderer.blocks[search_space_position+1:search_space_position+4]
    if ([block['kind'] for block in search_space_blocks]!=['paragraph','equation','paragraph']
            or not search_space_blocks[0]['latex'].startswith('Let $S =')):
        raise ValueError('Missing parameter search-space opening')
    search_space_text=(HERE/'methodology-search-space-overview.tex').read_text().strip().split('\n\n')
    if len(search_space_text)!=3:
        raise ValueError('Expected search-space introduction, sequence and explanation')
    for number,(block,text) in enumerate(zip(search_space_blocks,search_space_text),start=1):
        if block['kind']=='equation':
            if not (text.startswith(r'\[') and text.endswith(r'\]')):
                raise ValueError('Expected unnumbered accumulated-sequence display')
            markup=equation_markup(text[2:-2])
        else:
            markup='<p>'+renderer.inline(text)+'</p>'
        proposals.append(dict(id='methodology-search-space-overview-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason=('Párrafo aprobado por Jorge en verde: terminar aquí la explicación de la recurrencia y de c_0(kappa)=0. Conservar el salto antes de The AutoCUSUM optimization procedure begins y mantener esa oración unida a la introducción del límite superior en el bloque siguiente. No modificar la fuente del manuscrito.' if number==3 else 'Apertura de Component 1 aprobada por Jorge en verde: reutilizar S y escribir C(kappa) como tupla ordenada. Conservar fuentes del manuscrito.'),
                              status='accepted',comment='',updatedAt=0))
    upper_bound_blocks=renderer.blocks[search_space_position+4:search_space_position+9]
    if ([block['kind'] for block in upper_bound_blocks]!=['paragraph','equation','paragraph','equation','paragraph']
            or not upper_bound_blocks[0]['latex'].startswith('We define the upper bound')
            or not upper_bound_blocks[2]['latex'].startswith('For any')
            or not upper_bound_blocks[4]['latex'].startswith('This formally confirms')):
        raise ValueError('Missing reference-value upper-bound argument')
    upper_bound_text=(HERE/'methodology-search-space-upper-bound.tex').read_text().strip().split('\n\n')
    if len(upper_bound_text)!=5:
        raise ValueError('Expected upper-bound introduction, equation, argument, empirical entropy and interpretation')
    for number,(block,text) in enumerate(zip(upper_bound_blocks,upper_bound_text),start=1):
        if not text:
            markup=''
        elif block['kind']=='equation':
            if not (text.startswith(r'\[') and text.endswith(r'\]')):
                raise ValueError('Expected unnumbered upper-bound display')
            markup=equation_markup(text[2:-2])
        else:
            markup='<p>'+renderer.inline(text)+'</p>'
        proposals.append(dict(id='methodology-search-space-upper-bound-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason='Pasaje aprobado por Jorge en verde: comenzar el párrafo introductorio con The AutoCUSUM optimization procedure begins, después de un salto tras c_0(kappa)=0. Mantener el anuncio del espacio de búsqueda unido a la introducción del límite superior, sin duplicar ninguna oración. Definir kappa_max por el máximo de S y justificar directamente que es el menor reference value que anula toda la secuencia acumulada en calibración. Conservar ambas direcciones del argumento y excluir kappa >= kappa_max del espacio no degenerado. Restaurar por acuerdo con Jorge la interpretación informacional: usar explícitamente the Shannon entropy of the empirical distribution of accumulated values, concentrada en cero, y la ecuación breve H_emp[C(kappa_max)]=-1 log 1=0. Conservar la oración sobre larger values y distinguir este argumento discreto del proxy de entropía diferencial gaussiana que se revisará después. Interpretar el colapso sobre los datos de calibración, sin prometer detección futura ni denominarlo una cota universal de teoría de la información. Conservar la conclusión preferida This formally confirms… sobre la variabilidad de S. No modificar la fuente del manuscrito; mostrar el conjunto en verde en ambas columnas.',
                              status='accepted',comment='',updatedAt=0))
        if number==3:
            proposals[-1].update(status='accepted',reason='Aprobación explícita de Jorge del 2026-12-10 de los pasajes amarillos anteriores a Experimental Setup: conservar el borde kappa_max y el punto (kappa_max,0) para las referencias lexicográficas. Excluir solo valores estrictamente mayores; conservar el argumento de colapso y su interpretación entrópica. Manuscrito intacto.')
    lower_bound_opening=renderer.blocks[search_space_position+9]
    if (lower_bound_opening['kind']!='paragraph'
            or not lower_bound_opening['latex'].startswith('The only information-destructive operation')):
        raise ValueError('Missing lower-bound information-preservation opening')
    text=(HERE/'methodology-search-space-lower-bound-opening.tex').read_text().strip()
    proposals.append(dict(id='methodology-search-space-lower-bound-opening-001',
                          blockId=lower_bound_opening['id'],originalHash=lower_bound_opening['sourceHash'],
                          proposedLatex=text,proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Párrafo aprobado por Jorge en verde: continuar el argumento informacional en sentido inverso para identificar kappa_min por la ausencia de clipping en la calibración. Situar given kappa en la oración sobre reconstrucción e invertibilidad: conocer el parámetro es necesario para recuperar S y no una condición adicional para que el clipping pueda descartar información. La recuperación exacta corresponde al régimen lineal sin clipping. Omitir el reclamo no demostrado de aumento monótono de la información preservada o de la entropía al bajar kappa. Conservar la redacción aprobada con In such a regime y given kappa en la oración sobre invertibilidad. Revisar la ecuación de inversión a continuación, sin aprobar todavía el resto de la derivación. No modificar fuentes del manuscrito.',
                          status='accepted',comment='',updatedAt=0))
    lower_bound_inverse=renderer.blocks[search_space_position+10]
    if (lower_bound_inverse['kind']!='equation'
            or r'\label{eq:reversed_cusum}' not in lower_bound_inverse['latex']):
        raise ValueError('Missing score-reconstruction equation')
    text=(HERE/'methodology-search-space-lower-bound-inverse.tex').read_text().strip()
    proposals.append(dict(id='methodology-search-space-lower-bound-inverse-001',
                          blockId=lower_bound_inverse['id'],originalHash=lower_bound_inverse['sourceHash'],
                          proposedLatex=text,proposedHtml=renderer.environment('equation',text),
                          reason='Ecuación aprobada por Jorge en verde: conservar la recurrencia lineal y la inversión exacta dados kappa y c_0=0. Sustituir el alcance infinito forall t>0 por t=1,...,T, referido a la secuencia finita de calibración que define kappa_min. Jorge acepta el alcance finito y pide avanzar a la definición formal. Mantener el resto de la derivación pendiente de revisión; fuentes del manuscrito intactas.',
                          status='accepted',comment='',updatedAt=0))
    lower_bound_definition_blocks=renderer.blocks[search_space_position+11:search_space_position+13]
    if ([block['kind'] for block in lower_bound_definition_blocks]!=['paragraph','equation']
            or not lower_bound_definition_blocks[0]['latex'].startswith('We therefore define')):
        raise ValueError('Missing lower-bound definition and clipping condition')
    definition_text=(HERE/'methodology-search-space-lower-bound-definition.tex').read_text().strip().split('\n\n')
    if len(definition_text)!=2:
        raise ValueError('Expected lower-bound definition and finite clipping condition')
    for number,(block,text) in enumerate(zip(lower_bound_definition_blocks,definition_text),start=1):
        if block['kind']=='equation':
            if not (text.startswith(r'\[') and text.endswith(r'\]')):
                raise ValueError('Expected display of finite clipping condition')
            markup=equation_markup(text[2:-2])
        else:
            markup='<p>'+renderer.inline(text)+'</p>'
        proposals.append(dict(id='methodology-search-space-lower-bound-definition-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason='Definición y condición aprobadas por Jorge en verde: definir kappa_min con la redacción acordada: the CUSUM recursion remains linear throughout the normal calibration sequence. La equivalencia con ausencia de clipping ya se explicó antes y no se repite aquí. Conservar que reducir kappa por debajo de ese límite no mejora la recuperación de S, sin equiparar el comportamiento de detección ni afirmar monotonicidad de la entropía. Introducir la derivación mediante el inicio de clipping para referencias mayores; acotar el índice existencial a t en 1,...,T. No modificar ni aprobar el resto de la derivación ni las fuentes del manuscrito.',
                              status='accepted',comment='',updatedAt=0))
    lower_bound_unrolling_blocks=renderer.blocks[search_space_position+13:search_space_position+15]
    if ([block['kind'] for block in lower_bound_unrolling_blocks]!=['paragraph','equation']
            or not lower_bound_unrolling_blocks[0]['latex'].startswith('Let $i$ denote')
            or r'\label{eq:mink_unrolling}' not in lower_bound_unrolling_blocks[1]['latex']):
        raise ValueError('Missing first-clipping-event paragraph and unrolling')
    unrolling_text=(HERE/'methodology-search-space-lower-bound-unrolling.tex').read_text().strip().split('\n\n')
    if len(unrolling_text)!=2:
        raise ValueError('Expected first-clipping-event paragraph and derivation')
    for number,(block,text) in enumerate(zip(lower_bound_unrolling_blocks,unrolling_text),start=1):
        markup=renderer.environment('equation',text) if block['kind']=='equation' else '<p>'+renderer.inline(text)+'</p>'
        proposals.append(dict(id='methodology-search-space-lower-bound-unrolling-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason='Párrafo y ecuación aprobados por Jorge en verde: conservar el unrolling detallado del original con sustitución por c_(i-2), puntos suspensivos y paso a la suma de incrementos y la media parcial. Por petición de Jorge, retirar la explicación separada de i=1 y el paso explícito con c_0 en la ecuación. Por petición posterior de Jorge, retirar también For i>=2, considerado obvio, y comenzar la transición directamente con Starting from c_0=0 and recursively unrolling these updates, we obtain. Conservar la condición inicial ya indicada en el párrafo. Conservar también All preceding updates then follow y omitir las explicaciones adicionales ya retiradas por Jorge. No modificar fuentes del manuscrito.',
                              status='accepted',comment='',updatedAt=0))
    lower_bound_formula_blocks=renderer.blocks[search_space_position+15:search_space_position+17]
    if ([block['kind'] for block in lower_bound_formula_blocks]!=['paragraph','equation']
            or not lower_bound_formula_blocks[0]['latex'].startswith('Equivalently, clipping occurs')
            or r'\label{eq:mink_formula}' not in lower_bound_formula_blocks[1]['latex']):
        raise ValueError('Missing prefix-average argument and lower-bound formula')
    formula_source_text=(HERE/'methodology-search-space-lower-bound-formula.tex').read_text().strip()
    formula_end=formula_source_text.index(r'\end{equation}')+len(r'\end{equation}')
    # 26 Dec: sentence continuing the paragraph after the kappa_min formula
    # (positivity of kappa_min), approved by Jorge.
    positivity_text=formula_source_text[formula_end:].strip()
    formula_text=formula_source_text[:formula_end].split('\n\n')
    if len(formula_text)!=2:
        raise ValueError('Expected prefix-average explanation and lower-bound formula')
    for number,(block,text) in enumerate(zip(lower_bound_formula_blocks,formula_text),start=1):
        markup=renderer.environment('equation',text) if block['kind']=='equation' else '<p>'+renderer.inline(text)+'</p>'
        proposals.append(dict(id='methodology-search-space-lower-bound-formula-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason='Párrafo y fórmula aprobados por Jorge en verde: hacer explícito que clipping equivale a superar la media de al menos un tramo inicial de la calibración, mientras que ausencia de clipping exige no superar ninguna de esas medias. El mayor reference value que satisface todas las desigualdades es el mínimo de las medias parciales. Conservar literalmente la ecuación original de kappa_min, sin cambios matemáticos ni de LaTeX. No modificar la fuente del manuscrito ni aprobar la síntesis posterior de los límites.',
                              status='accepted',comment='',updatedAt=0))
    if positivity_text:
        positivity_line=formula_source_text[:formula_end].count('\n')+2
        positivity=renderer.add('paragraph',positivity_text,'../paper-review/methodology-search-space-lower-bound-formula.tex',positivity_line,
                                '<p>'+renderer.inline(positivity_text)+'</p>',proposedOnly=True,reviewStatus='accepted')
        positivity['id']='methodology-search-space-lower-bound-positivity'
        renderer.blocks.remove(positivity)
        renderer.blocks.insert(renderer.blocks.index(lower_bound_formula_blocks[1])+1,positivity)
    bounds_summary=renderer.blocks[search_space_position+17+bool(positivity_text)]
    if bounds_summary['kind']!='paragraph' or not bounds_summary['latex'].startswith('Summarizing the above'):
        raise ValueError('Missing reference-value bounds summary')
    text=(HERE/'methodology-search-space-bounds-summary.tex').read_text().strip()
    proposals.append(dict(id='methodology-search-space-bounds-summary-001',
                          blockId=bounds_summary['id'],originalHash=bounds_summary['sourceHash'],
                          proposedLatex=text,proposedHtml='<p>'+renderer.inline(text)+'</p>',
                          reason='Aprobado por Jorge (26-12): la frase sobre kappa_min > 0 abre esta síntesis, que ahora empieza The two bounds kappa_min and kappa_max. Síntesis aprobada antes por Jorge en verde: distinguir los regímenes de colapso, recuperación exacta e interior con clipping sobre la calibración normal. Retirar all reference values outside are equivalent, porque compartir recuperabilidad no implica producir los mismos C ni alarmas. Presentar el interior como región para explorar el balance de preservación y filtrado, sin afirmar garantías sobre datos futuros ni fijar aquí la inclusión o exclusión de extremos: la rejilla del estudio incluye ambos y debe alinearse con el protocolo final. No modificar fuentes del manuscrito.',
                          status='accepted',comment='',updatedAt=0))
    decision_limit_blocks=renderer.blocks[search_space_position+18+bool(positivity_text):search_space_position+21+bool(positivity_text)]
    if ([block['kind'] for block in decision_limit_blocks]!=['paragraph','equation','paragraph']
            or not decision_limit_blocks[0]['latex'].startswith('Each such choice')
            or r'\label{eq:hmax}' not in decision_limit_blocks[1]['latex']):
        raise ValueError('Missing decision-limit bounds passage')
    decision_limit_text=(HERE/'methodology-search-space-decision-limit.tex').read_text().strip().split('\n\n')
    if len(decision_limit_text)!=4:
        raise ValueError('Expected decision-limit introduction, upper bound, interpretation and domain')
    for number,(block,text) in enumerate(zip(decision_limit_blocks,decision_limit_text[:3]),start=1):
        markup=renderer.environment('equation',text) if block['kind']=='equation' else '<p>'+renderer.inline(text)+'</p>'
        proposals.append(dict(id='methodology-search-space-decision-limit-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason=('Aprobación explícita de Jorge del 2026-12-10 de los pasajes amarillos anteriores a Experimental Setup: conservar la notación D al final de Component 1, el cierre y la cota condicional. No modificar el manuscrito.' if number==3 else
                                      'Párrafo introductorio y ecuación aprobados explícitamente por Jorge en verde: conservar Each such choice of kappa, The logical lower bound is h_min=0 y definir h_max(kappa)=max_t c_t(kappa) sobre la calibración normal. Conservar la redacción y la cota condicional sin cambios; registrar la aprobación en ambas columnas, sin aplicar propuestas a las fuentes del manuscrito ni aprobar Component 2.'),
                              status='accepted',comment='',updatedAt=0))
    domain_equation=decision_limit_text[3]
    domain_source=(HERE/'methodology-search-space-decision-limit.tex').read_text()
    domain_line=domain_source[:domain_source.rfind(r'\begin{equation}')].count('\n')+1
    domain=renderer.add('equation',domain_equation,'../paper-review/methodology-search-space-decision-limit.tex',
                        domain_line,renderer.environment('equation',domain_equation),
                        proposedOnly=True,reviewStatus='accepted')
    domain['id']='methodology-search-space-domain'
    renderer.blocks.remove(domain)
    renderer.blocks.insert(renderer.blocks.index(decision_limit_blocks[-1])+1,domain)
    objective_position=next(i for i,block in enumerate(renderer.blocks)
                            if block['source']=='sections/3_methodology.tex'
                            and block['kind']=='heading' and 'Component 2:' in block['latex'])
    objective_end=next(i for i in range(objective_position+1,len(renderer.blocks))
                       if renderer.blocks[i]['kind']=='heading')
    objective_blocks=renderer.blocks[objective_position+1:objective_end]
    if [block['kind'] for block in objective_blocks]!=[
            'paragraph','list','table','paragraph','paragraph','list','paragraph','list','paragraph','table']:
        raise ValueError('Missing complete objective-function subsection')
    objective_source='../paper-review/methodology-objective-function.tex'
    objective_draft=Renderer(paper)
    objective_draft.citations=renderer.citations
    objective_draft.refs=renderer.refs
    objective_draft.parse(objective_source,(HERE/'methodology-objective-function.tex').read_text())
    draft=objective_draft.blocks
    if [block['kind'] for block in draft]!=[
            'heading','paragraph','list','table','paragraph','equation','paragraph','paragraph',
            'table','paragraph','equation']:
        raise ValueError('Expected false-alarm introduction, displayed definitions, indicator explanation, sensitivity rationale, summary table and vector')
    replacements={0:draft[1],1:draft[2],2:draft[3],4:draft[7]}
    for number,block in enumerate(objective_blocks):
        replacement=replacements.get(number)
        proposals.append(dict(id='methodology-objective-function-'+str(number+1).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=replacement['latex'] if replacement else '',
                              proposedHtml=replacement['html'] if replacement else '',
                              reason=('Párrafo completo aprobado explícitamente por Jorge en verde: definir el margen de alarma m_t=c_t-h mediante la acumulación adicional o el excedente, usar la regla m_t>0 y vincular las reducciones del margen a la sensibilidad. Conservar exactamente el texto aprobado; mostrar a continuación la derivación por recurrencia como propuesta amarilla, antes de la tabla de objetivos. Mantener las fuentes del manuscrito y los resultados.' if number==4 else
                                      'Retirada explícita aprobada por Jorge: eliminar por completo el párrafo original que empieza Table I summarizes the monotone effect. Mostrarlo íntegramente en rojo en el original, sin palabras compartidas con otro párrafo propuesto y sin contraparte en la columna propuesta. El resto de Component 2 queda igualmente aprobado, sin aplicar la propuesta a las fuentes del manuscrito.' if number==3 else
                                      'Aprobación explícita de todo Component 2 por Jorge: conservar O_FA antes de O_DS, las definiciones de J_max y J_alarm y la explicación del indicador antes de la tabla, la regularización como proxy de sensibilidad y el vector fijo entre puntuadores y datasets. Mostrar el texto retenido en verde y las retiradas originales en rojo. Las fuentes del manuscrito permanecen intactas.'),
                              status='accepted',comment='',updatedAt=0))
    false_alarm_insertion=renderer.blocks.index(objective_blocks[4])
    for offset,(block,block_id) in enumerate((
            (draft[4],'methodology-objective-function-false-alarm-introduction'),
            (draft[5],'methodology-objective-function-false-alarm-definitions'),
            (draft[6],'methodology-objective-function-indicator'))):
        addition=renderer.add(block['kind'],block['latex'],objective_source,block['line'],block['html'],
                              proposedOnly=True,reviewStatus='accepted')
        addition['id']=block_id
        renderer.blocks.remove(addition)
        renderer.blocks.insert(false_alarm_insertion+offset,addition)
    objective_insertion=renderer.blocks.index(objective_blocks[4])+1
    for offset,(block,block_id) in enumerate((
            (draft[8],'methodology-objective-function-roles'),
            (draft[9],'methodology-objective-function-vector-introduction'),
            (draft[10],'methodology-objective-function-vector'))):
        addition=renderer.add(block['kind'],block['latex'],objective_source,block['line'],block['html'],
                              proposedOnly=True,reviewStatus=('pending' if block_id in (
                                  'methodology-objective-function-roles','methodology-objective-function-vector') else 'accepted'))
        addition['id']=block_id
        renderer.blocks.remove(addition)
        renderer.blocks.insert(objective_insertion+offset,addition)
    regularization_source='../paper-review/methodology-regularization-derivation.tex'
    regularization_draft=Renderer(paper)
    regularization_draft.citations=renderer.citations
    regularization_draft.refs={**renderer.refs,**{key:'?' for key in DERIVATION_LABELS}}
    # The aux label of this section nests an IEEE \\mbox; use its plain number.
    aux_text=(paper/'build/autocusum_tran.aux').read_text()
    label_marker=r'\newlabel{sec:optimization_procedure}'
    outer,_=group(aux_text,aux_text.index(label_marker)+len(label_marker))
    regularization_draft.refs['sec:optimization_procedure']=re.sub(r'\\mbox\s*\{([^}]*)\}',r'\1',group(outer,0)[0])
    regularization_draft.parse(regularization_source,(HERE/'methodology-regularization-derivation.tex').read_text())
    regularization_blocks=regularization_draft.blocks
    if [block['kind'] for block in regularization_blocks]!=[
            'paragraph','equation','paragraph','equation','paragraph',
            'equation','paragraph','equation','paragraph',
            'equation','paragraph','paragraph']:
        raise ValueError('Expected the excursion derivation and uniform sensitivity bound, followed by the pending integration introduction, margin bound and interpretation')
    regularization_position=objective_insertion
    # Jorge approved through the uniform sensitivity bound using Q_t^(1).
    # The integration explanation, integrated bound and interpretation remain pending.
    for offset,(addition,suffix) in enumerate(zip(regularization_blocks[:5],(
            'excursion','excursion-accumulation','deductions-introduction',
            'excursion-score-bound','excursion-score-definition'))):
        addition.update(id='methodology-regularization-derivation-'+suffix,
                        proposedOnly=True,reviewStatus='accepted')
        renderer.blocks.insert(regularization_position+offset,addition)
    regularization_position+=5
    for offset,(addition,(suffix,number)) in enumerate(zip(regularization_blocks[5:],(
            ('margin',None),('parameter-effects',1),('sensitivity',2),
            ('margin-change',3),
            ('bound',4),('bound-explanation',6),('interpretation',5)))):
        # 23 Dec: Jorge merged the inequality reference into the margin-change
        # paragraph, which now argues Q_t^(2) <= Q_t^(1) for any kappa_2 >= kappa_1
        # without nonnegative scores; it and the bound for kappa >= kappa_1 reopen yellow.
        # 23 Dec: the parameter-effects lead-in now introduces the derivatives
        # (reopened); integration and interpretation rewritten, all pending.
        # 26 Dec: Jorge approves through the explanation of the integrated bound.
        # 26 Dec: the interpretation is approved through the definition of J_kappa
        # and J_h; its remaining sentences stay pending inside the same paragraph.
        review_status='accepted'
        if suffix=='interpretation':
            start=addition['html'].index('This logarithmic bound is tighter')
            end=addition['html'].rindex('</p>')
            addition['html']=(addition['html'][:start]+'<span class="pending-excerpt" title="En revisión">'
                              +addition['html'][start:end]+'</span>'+addition['html'][end:])
        addition.update(id='methodology-regularization-derivation-'+suffix,
                        proposedOnly=True,reviewStatus=review_status)
        renderer.blocks.insert(regularization_position+offset,addition)
        if number is None:
            continue
        proposals.append(dict(id='methodology-regularization-derivation-'+str(number).zfill(3),
                              blockId=addition['id'],originalHash=addition['sourceHash'],
                              proposedLatex=addition['latex'],proposedHtml=addition['html'],
                              reason=('Reabierto en amarillo (23-12): Jorge une la referencia a la desigualdad con la explicación de la derivada; la excursión de referencia usa t_0^(1), se compara con cualquier kappa_2 >= kappa_1 (t_0^(2) >= t_0^(1)) y Q_t^(2) <= Q_t^(1) se justifica sin suponer scores no negativos; la cota vale para kappa >= kappa_1. Sin \\tag en la fuente y solo etiquetas referenciadas. No modificar el manuscrito ni los resultados.' if suffix=='margin-change' else
                                      'Aprobación explícita de Jorge: marcar en verde la derivación hasta la cota uniforme de sensibilidad con Q_t^(1), incluida la explicación de la derivada como pérdida de margen por unidad de kappa y la excursión de referencia. Mantener en amarillo la continuación sobre integración, la cota integrada y la normalización. No modificar el manuscrito ni los resultados.' if review_status=='accepted' else
                                      'Continuación en revisión: explicar la integración de la cota uniforme ya aprobada, presentar la cota logarítmica entre dos valores de kappa y justificar los objetivos normalizados por separado. Mantener en amarillo esta continuación y conservar intactos el manuscrito y los resultados.'),
                              status=review_status,comment='',updatedAt=0))
    renderer.blocks[objective_position]['reviewStatus']='accepted'
    pareto_position=next(i for i,block in enumerate(renderer.blocks)
                         if block['source']=='sections/3_methodology.tex'
                         and block['kind']=='heading' and 'Component 3:' in block['latex'])
    pareto_end=next(i for i in range(pareto_position+1,len(renderer.blocks))
                    if renderer.blocks[i]['kind']=='heading')
    pareto_blocks=renderer.blocks[pareto_position+1:pareto_end]
    if [block['kind'] for block in pareto_blocks]!=['paragraph','list']:
        raise ValueError('Missing Pareto-search introduction and selection-rule list')
    pareto_source='../paper-review/methodology-pareto-search.tex'
    pareto_draft=Renderer(paper)
    pareto_draft.citations=renderer.citations
    pareto_draft.refs=renderer.refs
    pareto_draft.parse(pareto_source,(HERE/'methodology-pareto-search.tex').read_text())
    pareto_draft_blocks=pareto_draft.blocks
    if [block['kind'] for block in pareto_draft_blocks]!=[
            'heading','paragraph','paragraph','equation','paragraph','list','paragraph','paragraph',
            'equation','paragraph','equation','paragraph']:
        raise ValueError('Expected equal-weight scalarization, payoff normalization and parameter selection')
    heading=renderer.blocks[pareto_position]
    proposals.append(dict(id='methodology-calibration-search-heading',blockId=heading['id'],
                          originalHash=heading['sourceHash'],proposedLatex=pareto_draft_blocks[0]['latex'],
                          proposedHtml=pareto_draft_blocks[0]['html'],
                          reason='Aprobación explícita de Jorge del 2026-12-10: marcar en verde el título Component 3: Optimization and Selection junto con el párrafo introductorio. El resto del componente sigue en revisión y las fuentes del manuscrito permanecen intactas.',
                          status='accepted',comment='',updatedAt=0))
    for number,(block,replacement) in enumerate(zip(pareto_blocks,pareto_draft_blocks[1:3]),start=1):
        proposals.append(dict(id='methodology-pareto-search-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=replacement['latex'],proposedHtml=replacement['html'],
                              reason=('Redacción aprobada por Jorge del 2026-12-10: la apertura presenta los cuatro pares de referencia to establish the normalization scales y permanece verde. El término payoff table y su cita se introducen después, en la explicación de normalización final. La construcción lexicográfica y EDA se explican después. No aplicar al manuscrito.' if number==1 else
                                      'Aprobación explícita de Jorge del 2026-12-10: marcar en verde el párrafo de construcción lexicográfica, incluido el motivo del reescalado min–max preliminar para combinar cantidades comparables. Texto y fuentes del manuscrito intactos.'),
                              status='accepted',comment='',updatedAt=0))
    pareto_insertion=renderer.blocks.index(pareto_blocks[-1])+1
    for offset,(block,block_id) in enumerate(zip(pareto_draft_blocks[3:],(
            'methodology-pareto-search-reference-objective',
            'methodology-pareto-search-reference-minimizers',
            'methodology-pareto-search-reference-cases',
            'methodology-pareto-search-reference-procedures',
            'methodology-pareto-search-payoff-introduction',
            'methodology-pareto-search-normalization',
            'methodology-pareto-search-selection-introduction',
            'methodology-pareto-search-selection',
            'methodology-pareto-search-ties'))):
        # 26 Dec: the reference-case list now names J_kappa and J_h (reopened).
        addition=renderer.add(block['kind'],block['latex'],pareto_source,block['line'],block['html'],
                              proposedOnly=True,reviewStatus=('pending' if block_id=='methodology-pareto-search-reference-cases' else 'accepted'))
        addition['id']=block_id
        renderer.blocks.remove(addition)
        renderer.blocks.insert(pareto_insertion+offset,addition)
    renderer.blocks[pareto_position]['reviewStatus']='accepted'
    goals_source='../paper-review/experimental-goals.tex'
    goals_draft=Renderer(paper)
    goals_draft.citations=renderer.citations
    goals_draft.refs=renderer.refs
    goals_draft.parse(goals_source,(HERE/'experimental-goals.tex').read_text())
    goals_blocks=[next(block for block in renderer.blocks
                       if block['id']=='sections-4_experimental_setup-'+str(i).zfill(3))
                  for i in range(2,6)]
    if ([block['kind'] for block in goals_blocks]!=['heading','paragraph','list','paragraph']
            or [block['kind'] for block in goals_draft.blocks]!=['heading','paragraph','list']):
        raise ValueError('Expected approved evaluation goals without the removed closing paragraph')
    for number,(block,replacement) in enumerate(zip(goals_blocks,goals_draft.blocks),start=1):
        proposals.append(dict(id='experimental-goals-'+str(number).zfill(3),
                              blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=replacement['latex'],proposedHtml=replacement['html'],
                              reason='Aprobación explícita de Jorge: marcar en verde el título Evaluation Goals, la introducción concisa y los dos análisis. Conservar simpler and richer alternatives, the latter including additional terms y la comparación con CUSUM calibrado con etiquetas como referencia empírica, no cota teórica. Introducir intrusion detection después, en datasets. No aplicar al manuscrito.',
                              status='accepted',comment='',updatedAt=0))
    goals_closing=goals_blocks[-1]
    proposals.append(dict(id='experimental-goals-004',blockId=goals_closing['id'],
                          originalHash=goals_closing['sourceHash'],proposedLatex='',proposedHtml='',
                          reason='Retirada explícitamente aprobada por Jorge: eliminar todo el párrafo de cierre de Evaluation Goals. Conservar la discusión de métricas y scores fijos para el protocolo y la declaración exploratoria/post hoc para el diseño de ablación. Mostrar el original retirado en rojo; no modificar la fuente del manuscrito.',
                          status='accepted',comment='',updatedAt=0))
    datasets_opening=next(block for block in renderer.blocks
                          if block['id']=='sections-4_experimental_setup-007')
    datasets_opening['originalReviewStatus']='accepted'
    datasets_text=(HERE/'experimental-datasets-overview.tex').read_text()
    datasets_text='\n'.join(line for line in datasets_text.splitlines()
                            if not line.lstrip().startswith('%')).strip()
    datasets_markup='<p>'+renderer.inline(datasets_text)+'</p>'
    proposals.append(dict(id='experimental-datasets-001',blockId=datasets_opening['id'],
                          originalHash=datasets_opening['sourceHash'],proposedLatex=datasets_text,
                          proposedHtml=datasets_markup,
                          reason='Jorge solicita el nuevo texto en el preview: cuatro datasets, UCR completo para ablaciones y sensibilidad a discriminación upstream, WUSTL/ICS-NAD/SWaT para comparación. Retirar el argumento de screening, su cita Perini y el cyan PC obsoleto; ROC-AUC solo descriptivo. Tabla sin recuentos. Mantener propuesta provisional lavanda y original verde; no aplicar al manuscrito.',
                          status='provisional',comment='',updatedAt=0))
    # The old screening protocol below is still yellow and awaits separate
    # paragraph-level replacement under the author's no-AUC-gate decision.
    for block_id,proposal_id,filename,target_id in (
        ('experimental-scorer-eligibility','experimental-scorer-eligibility-001',
         'experimental-scorer-eligibility.tex','sections-4_experimental_setup-022'),):
        text='\n'.join(line for line in (HERE/filename).read_text().splitlines()
                       if not line.lstrip().startswith('%')).strip()
        addition=renderer.add('paragraph',text,'../paper-review/'+filename,1,
                              '<p>'+renderer.inline(text)+'</p>',proposedOnly=True,reviewStatus='pending')
        addition['id']=block_id
        renderer.blocks.remove(addition)
        target=next(block for block in renderer.blocks if block['id']==target_id)
        renderer.blocks.insert(renderer.blocks.index(target),addition)
        proposals.append(dict(id=proposal_id,blockId=block_id,originalHash=addition['sourceHash'],
                              proposedLatex=text,proposedHtml=addition['html'],
                              reason='Reorganización propuesta por Jorge: explicar el screening común a todos los datasets antes de la tabla Evaluated cases, y reservar los criterios exactos para el protocolo tras modelos y semillas. Los recuentos son casos representados por al menos un scorer elegible, no números de modelos o streams. Retirar la explicación exclusiva UCR y su recuento repetido. Nuevos párrafos amarillos; tabla previamente aprobada, cyan y fuentes originales intactos.',
                              status='pending',comment='',updatedAt=0))
    datasets_table=next(block for block in renderer.blocks
                        if block['id']=='sections-4_experimental_setup-008')
    # Jorge approved the table in both columns, preserving original content.
    datasets_table['originalReviewStatus']='accepted'
    datasets_table_renderer=Renderer(paper)
    datasets_table_renderer.citations=renderer.citations
    datasets_table_renderer.refs=renderer.refs
    datasets_table_renderer.parse('../paper-review/experimental-datasets-table.tex',
                                  (HERE/'experimental-datasets-table.tex').read_text())
    if len(datasets_table_renderer.blocks)!=1 or datasets_table_renderer.blocks[0]['kind']!='table':
        raise ValueError('Expected a single dataset table')
    table_replacement=datasets_table_renderer.blocks[0]
    proposals.append(dict(id='experimental-datasets-table-001',blockId=datasets_table['id'],
                          originalHash=datasets_table['sourceHash'],
                          proposedLatex=table_replacement['latex'],proposedHtml=table_replacement['html'],
                          reason='Jorge solicita el preview de la tabla de tres columnas: dataset/referencia, dominio/señal y rol experimental. Añadir SWaT con la referencia swat_data existente; UCR completo solo para ablaciones/sensibilidad y WUSTL/ICS-NAD/SWaT para comparación. Retirar Evaluated cases y la nota de recuentos. Mantener lavanda provisional en propuesta y original verde; no afirmar confirmación retrospectivamente intacta ni aplicar al manuscrito.',
                          status='provisional',comment='',updatedAt=0))
    preprocessing=next(block for block in renderer.blocks
                       if block['id']=='sections-4_experimental_setup-009')
    preprocessing_text='\n'.join(line for line in (HERE/'experimental-datasets-preprocessing.tex').read_text().splitlines()
                                  if not line.lstrip().startswith('%')).strip()
    preprocessing_markup='<p>'+renderer.inline(preprocessing_text)+'</p>'
    proposals.append(dict(id='experimental-datasets-preprocessing-001',blockId=preprocessing['id'],
                          originalHash=preprocessing['sourceHash'],proposedLatex=preprocessing_text,
                          proposedHtml=preprocessing_markup,
                          reason='Jorge aprueba indicar aquí una sola vez el reparto normal 80% training / 20% calibration, retirando repeticiones de UCR y WUSTL. No generalizar final 20% a todas las construcciones: ABB divide por porciones normales. Mantener el resto y el alcance single-incident aprobado PC en verde. No aplicar al manuscrito.',
                          status='accepted',comment='',updatedAt=0))
    for block_id,proposal_id,filename in (
        ('sections-4_experimental_setup-010','experimental-ucr-heading-001','experimental-ucr-heading.tex'),
        ('sections-4_experimental_setup-011','experimental-ucr-description-001','experimental-ucr-description.tex')):
        block=next(item for item in renderer.blocks if item['id']==block_id)
        block['originalReviewStatus']='removed'
        text='\n'.join(line for line in (HERE/filename).read_text().splitlines()
                       if not line.lstrip().startswith('%')).strip()
        markup=('<h3>'+renderer.inline(re.fullmatch(r'\\subsubsection\{(.*)\}',text)[1])+'</h3>'
                if block['kind']=='heading' else
                ''.join('<p>'+renderer.inline(part)+'</p>' for part in re.split(r'\n\s*\n',text)))
        if proposal_id=='experimental-ucr-description-001':
            block['reviewFlag']='provisional'
            block['reviewScope']='inline'
            block['reviewQuestion']='Provisional: representación de 64 valores, alineación de etiquetas y justificación empírica pendientes de comparación suplementaria alineada. No equivale a aprobación PC.'
            representation=text[text.index('We represent each observation'):]
            excerpt=renderer.inline(representation)
            if markup.count(excerpt)!=1:raise ValueError('Expected one provisional UCR representation passage')
            markup=markup.replace(excerpt,'<span class="provisional-excerpt" title="Provisional: representación UCR y comparación suplementaria">'+excerpt+'</span>',1)
        proposals.append(dict(id=proposal_id,blockId=block_id,originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason='Jorge aprueba el texto UCR conciso: apertura y calibración verde; exactamente las tres frases de representación trailing-window, alineación de etiquetas y compromiso dimensionalidad/discriminación provisional lavanda. Mantener el párrafo unido. La justificación empírica y la referencia al suplemento quedan provisionales hasta la comparación alineada; no afirmar saturación universal ni resultados suplementarios terminados. Retirar el cyan PC obsoleto sin dar por resuelta la elección de representación. Originales retirados en rojo; no aplicar al manuscrito.',
                              status='accepted',comment='',updatedAt=0))
    for block_id,proposal_id,filename in (
        ('sections-4_experimental_setup-012','experimental-intrusion-heading-001','experimental-intrusion-heading.tex'),
        ('sections-4_experimental_setup-013','experimental-intrusion-motivation-001','experimental-intrusion-motivation.tex'),
        ('sections-4_experimental_setup-014','experimental-wustl-description-001','experimental-wustl-description.tex')):
        block=next(item for item in renderer.blocks if item['id']==block_id)
        if filename:
            text='\n'.join(line for line in (HERE/filename).read_text().splitlines()
                           if not line.lstrip().startswith('%')).strip()
            markup=('<h3>'+renderer.inline(re.fullmatch(r'\\subsubsection\{(.*)\}',text)[1])+'</h3>'
                    if block['kind']=='heading' else '<p>'+renderer.inline(text)+'</p>')
        else:
            text=markup=''
        block['originalReviewStatus']='removed'
        proposals.append(dict(id=proposal_id,blockId=block_id,originalHash=block['sourceHash'],
                              proposedLatex=text,proposedHtml=markup,
                              reason='Jorge aprueba encabezado y motivación de Intrusion Detection Datasets, y el 14 de diciembre aprueba el párrafo WUSTL exacto con cita tras el nombre: verde. Confirma además aprobación PC de la frase detection-to-intervention: conservarla íntegra en verde y retirar su cyan/flag. Conservar attack-free period y longitud normal igual al primer bloque como elección de construcción, sin inventar justificación estadística del 1:1. Utilidad downstream como motivación, no resultado medido. Receta WUSTL verificada; originales sustituidos en rojo. No afirmar cronología train-before-test ni aplicar al manuscrito.',
                              status='accepted',comment='',updatedAt=0))
    # ICS-NAD is parked provisional at Jorge's explicit request.
    ics_text=(HERE/'experimental-ics-description.tex').read_text().strip()
    ics_block=renderer.add('paragraph',ics_text,'../paper-review/experimental-ics-description.tex',1,
                           '<p>'+renderer.inline(ics_text)+'</p>',proposedOnly=True,reviewStatus='provisional')
    ics_block['id']='experimental-ics-description'
    renderer.blocks.remove(ics_block)
    implementation=next(block for block in renderer.blocks
                        if block['id']=='sections-4_experimental_setup-015')
    renderer.blocks.insert(renderer.blocks.index(implementation),ics_block)
    proposals.append(dict(id='experimental-ics-description-001',blockId=ics_block['id'],
                          originalHash=ics_block['sourceHash'],proposedLatex=ics_text,
                          proposedHtml=ics_block['html'],status='provisional',comment='',updatedAt=0,
                          reason='Jorge solicita todo ICS-NAD provisional lavanda, incluida la descripción principal y la nota ABB ya provisional: receta packet-level LONG y evaluación UDP. Jorge retira la frase redundante sobre no reutilizar filas. Jorge pide reformular tras verificar el diseño original y abb_nodev: 19 tests UDP por fabricante, otros floods excluidos por dominancia de ataques; background ICMP/SYN/TCP para training. Código y metadata nodev verificados: filtra source MAC ausente en training con atacante exento, 19 tests y 4326 ataques conservados. Scores/evaluación nodev no verificados. Conservar procedencia exploratoria; todo sigue provisional. No aprobar ni aplicar al manuscrito.'))
    ctu_text=(HERE/'experimental-ctu-description.tex').read_text().strip()
    ctu_block=renderer.add('paragraph',ctu_text,'../paper-review/experimental-ctu-description.tex',1,
                           '<p>'+renderer.inline(ctu_text)+'</p>',proposedOnly=True,reviewStatus='pending')
    ctu_block['id']='experimental-ctu-description'
    renderer.blocks.remove(ctu_block)
    renderer.blocks.insert(renderer.blocks.index(implementation),ctu_block)
    proposals.append(dict(id='experimental-ctu-description-001',blockId=ctu_block['id'],
                          originalHash=ctu_block['sourceHash'],proposedLatex=ctu_text,
                          proposedHtml=ctu_block['html'],status='pending',comment='',updatedAt=0,
                          reason='Jorge solicita un párrafo CTU-13-TS. Amarillo: adaptación propia de CTU-13, flows en orden de emisión, siete escenarios de test y cinco familias; labels por VM infectada/onset y background no verificado. Receta/split locales y fuente primaria García et al. 2014 comprobados. Inventario/tabla provisionales actualizados para consistencia. No aplicar al manuscrito ni ejecutar experimentos.'))
    hardware=next(block for block in renderer.blocks
                  if block['id']=='sections-4_experimental_setup-016')
    hardware_text=(HERE/'experimental-hardware.tex').read_text().strip()
    proposals.append(dict(id='experimental-hardware-001',blockId=hardware['id'],
                          originalHash=hardware['sourceHash'],proposedLatex=hardware_text,
                          proposedHtml='<p>'+renderer.inline(hardware_text)+'</p>',
                          status='accepted',comment='',updatedAt=0,
                          reason='Jorge aprueba el primer párrafo de Implementation Details: Python, dos Intel Xeon Gold 6538Y+, 256 GB de RAM y cuatro NVIDIA L4. Topología de CPU, memoria y GPUs comprobadas localmente. Aprobado en el visor; no aplicar al manuscrito.'))
    scorers=next(block for block in renderer.blocks
                 if block['id']=='sections-4_experimental_setup-017')
    scorers_text=(HERE/'experimental-temporal-scorers.tex').read_text().strip()
    proposals.append(dict(id='experimental-temporal-scorers-001',blockId=scorers['id'],
                          originalHash=scorers['sourceHash'],proposedLatex=scorers_text,
                          proposedHtml='<p>'+renderer.inline(scorers_text)+'</p>',
                          status='accepted',comment='',updatedAt=0,
                          reason='Jorge aprueba el texto final y pide llevarlo al visor: seis scorers temporales, Transformer en la misma lista, todos en PyTorch y predicción de la siguiente observación, con early stopping integrado en la misma frase. Retirar de este párrafo la comparación con streams comunes y reservar su versión concisa para Evaluation Protocol. Trees y AE excluidos de los experimentos reportados; revisar agregados históricos de ocho familias. Jorge integra spanning recurrent, convolutional, and attention-based architectures en la primera frase y solicita introducir la tabla al final: Table ref tab:scoring_models summarizes their main characteristics. Jorge aprueba explícitamente green up to the table: párrafo y tabla en verde, hardware verde. Siguiente revisión: párrafo del optimizador; no aprobarlo por anticipado. No aplicar al manuscrito.'))
    scorer_table=next(block for block in renderer.blocks
                      if block['id']=='sections-4_experimental_setup-018')
    scorer_table_text=(HERE/'experimental-scoring-models-table.tex').read_text().strip()
    scorer_table_renderer=Renderer(paper)
    scorer_table_renderer.citations=renderer.citations
    scorer_table_renderer.refs=renderer.refs
    scorer_table_renderer.parse('../paper-review/experimental-scoring-models-table.tex',scorer_table_text)
    if len(scorer_table_renderer.blocks)!=1 or scorer_table_renderer.blocks[0]['kind']!='table':
        raise ValueError('Expected one six-scorer architecture table')
    proposals.append(dict(id='experimental-scoring-models-table-001',blockId=scorer_table['id'],
                          originalHash=scorer_table['sourceHash'],proposedLatex=scorer_table_text,
                          proposedHtml=scorer_table_renderer.blocks[0]['html'],
                          status='accepted',comment='',updatedAt=0,
                          reason='Jorge solicita rehacer la tabla con citas correctas para GRU, LSTM, RWKV, TCN, xLSTM y Transformer, sin separar Transformer. Fuentes originales verificadas: Cho 2014, Hochreiter/Schmidhuber 1997, Peng 2023, Bai 2018, Beck 2024 y Vaswani 2017 (attention existente). Características contrastadas con rnn_main.py y transformer_main.py: RWKV-v4 y xLSTM/sLSTM son adaptaciones locales, no implementaciones oficiales exactas. Jorge solicita retirar la segunda frase explicativa del caption. Jorge aprueba explícitamente green up to the table: tabla y párrafo anterior en verde, junto al hardware. El párrafo del optimizador sigue pendiente. Sin valores de configuración inferidos de defaults. No aplicar al manuscrito.'))
    # Jorge's final EDA settings and lex anchors remain pending paper proposals;
    # legacy result values must not be presented as measurements of this method.
    for block_id,proposal_id in (
            ('sections-4_experimental_setup-019','experimental-optimizer-eda-001'),
            ('sections-4_experimental_setup-020','experimental-optimizer-eda-002'),
            ('sections-5_results-005','results-legacy-optimizer-001')):
        block=next(item for item in renderer.blocks if item['id']==block_id)
        if proposal_id=='experimental-optimizer-eda-001':
            replacement=(HERE/'experimental-optimizer.tex').read_text().strip()
        elif proposal_id=='experimental-optimizer-eda-002':
            replacement=(r'\begin{table}[t]\centering\caption{Practical EDA configuration for the final compromise search. The evaluation budget excludes preliminary scaling and reference construction.}'
                         r'\label{tab:eda_params}\begin{tabular}{ll}\toprule '
                         r'\textbf{Setting} & \textbf{Value} \\ \midrule '
                         r'Implementation & EDAspy 1.1.4 UMDAc \\ Population size & 40 \\ '
                         r'Iterations & 125 \\ Final-search evaluations & 5,000 \\ '
                         r'Standard-deviation floor & 0.5 \\ White-noise parameter & 0.5 \\ '
                         r'Selected fraction & 0.5 \\ Inactivity limit & 125 iterations \\ '
                         r'Boundary handling & Clip to $[0,1]^2$ \\ '
                         r'Random seeds & $1000s+4$, $s=0,\ldots,4$ \\ '
                         r'\bottomrule\end{tabular}\end{table}')
        else:
            replacement=re.sub(r'\\caption\{.*?\}\s*\\label',
                               lambda match:r'\caption{Legacy objective-comparison results, pending replacement by the final EDA evaluation. These values belong to the earlier experimental protocol.}\label',
                               block['latex'],count=1,flags=re.S)
        replacement_renderer=Renderer(paper)
        replacement_renderer.citations=renderer.citations
        replacement_renderer.refs=dict(renderer.refs)
        if proposal_id=='experimental-optimizer-eda-001':
            # The original aux label contains a nested IEEE \mbox and the
            # generic legacy reader truncates it. Resolve only this new pointer.
            aux_text=(paper/'build/autocusum_tran.aux').read_text()
            label_marker=r'\newlabel{sec:optimization_procedure}'
            outer,_=group(aux_text,aux_text.index(label_marker)+len(label_marker))
            label,_=group(outer,0)
            replacement_renderer.refs['sec:optimization_procedure']=re.sub(r'\\mbox\s*\{([^}]*)\}',r'\1',label)
            replacement_renderer.refs['tab:eda_params']=renderer.refs['tab:nsga_params']
        replacement_renderer.parse('../paper-review/optimizer-transition',replacement)
        if len(replacement_renderer.blocks)!=1:raise ValueError('Expected one optimizer-transition block')
        if proposal_id=='experimental-optimizer-eda-001':
            markup=replacement_renderer.blocks[0]['html']
            for key,target in (('sec:optimization_procedure','sections-3_methodology-058'),
                               ('tab:eda_params','sections-4_experimental_setup-020')):
                pattern=r'<span class="cross-reference" title="'+re.escape(key)+r'">(.*?)</span>'
                markup=re.sub(pattern,lambda match:'<a class="cross-reference" title="'+key+'" href="#proposed-'+target+'">'+match[1]+'</a>',markup)
            replacement_renderer.blocks[0]['html']=markup
        proposals.append(dict(id=proposal_id,blockId=block['id'],originalHash=block['sourceHash'],
                              proposedLatex=replacement,proposedHtml=replacement_renderer.blocks[0]['html'],
                              reason='Handover final de Jorge del 2026-12-10: referencias lexicográficas sin coeficiente y una búsqueda final EDAspy 1.1.4 UMDAc con defaults, 40 por 125, semillas 1000s+4. Distinguir presupuestos y coste de referencias y declararlo post hoc. Las tablas principales del estudio ya se regeneraron; sincronizar el manuscrito mediante revisión, sin mezclar diagnósticos de rejilla. Regla final unificada implementada: menor kappa y después menor h entre costes exactamente iguales, sin tolerancia; comprobada con empates construidos. M y las tablas principales no cambian. Ablación reevaluada tras 588 selecciones distintas: M conserva rango 16/448. Mantener estos cambios en amarillo y conservar el original.',
                              status='pending',comment='',updatedAt=0))
    for key in ('threshold_counter_1','iqr_counter_1','shewhart_charts'):
        number=renderer.citations[key]
        reference=next(block for block in renderer.blocks if block['kind']=='reference'
                       and '<span>['+str(number)+']</span>' in block['html'])
        proposals.append(dict(id='reference-drop-'+key,blockId=reference['id'],
                              originalHash=reference['sourceHash'],proposedLatex='',proposedHtml='',
                              reason=('Retirada aprobada por Jorge: se elimina la comparación con Shewhart, única mención y cita [48] en el artículo. Conservar la referencia en el original de comparación y renumerar al aplicar las revisiones.' if key=='shewhart_charts' else
                                      'Retirada aprobada por Jorge para reducir la bibliografía: la propuesta ya no cita esta referencia y Yang respalda las reglas estadísticas descritas. Conservar el original de comparación y renumerar al aplicar las revisiones.'),
                              status='accepted',comment='',updatedAt=0))
    closing_line=operational_source[:operational_source.index(closing_text)].count('\n')+1
    closing=renderer.add('paragraph',closing_text,'../paper-review/operational-paragraph.tex',closing_line,
                         '<p>'+renderer.inline(closing_text)+'</p>',
                         proposedOnly=True,reviewStatus='accepted')
    # Preserve the existing viewer fragment when moving this closing paragraph.
    closing['id']='intro-operational-deployment'
    renderer.blocks.remove(closing)
    closing_position=next(i for i,block in enumerate(renderer.blocks)
                          if block['source']=='sections/1_introduction.tex' and block['kind']=='heading'
                          and 'Sequential Evidence Accumulation' in block['html'])
    renderer.blocks.insert(closing_position,closing)
    bib_text=(paper/'refs.bib').read_text()
    new_reference=re.search(r'(?ms)^@article\{xu_bostrom_2026,.*?^\}',bib_text)
    if not new_reference:raise ValueError('Missing Xu and Bostrom bibliography entry')
    number=renderer.citations['xu_bostrom_2026']
    renderer.add('reference',new_reference[0],'refs.bib',bib_text[:new_reference.start()].count('\n')+1,
                 '<p class="reference"><span>['+str(number)+']</span> N. Xu and H. Boström, '
                 '“Addressing Methodological Challenges in Time Series Anomaly Detection,” '
                 '<em>Machine Learning</em>, vol. 115, Art. no. 247, 2026. '
                 '<a href="https://doi.org/10.1007/s10994-026-07183-y">doi: 10.1007/s10994-026-07183-y</a>.</p>',
                 proposedOnly=True,referenceKey='xu_bostrom_2026')
    general_references=(HERE/'proposed-references.bib').read_text()
    general_reference=re.search(r'(?ms)^@article\{ruff_review_2021,.*?^\}',general_references)[0]
    number=renderer.citations['ruff_review_2021']
    renderer.add('reference',general_reference,'../paper-review/proposed-references.bib',1,
                 '<p class="reference"><span>['+str(number)+']</span> L. Ruff et al., '
                 '“A Unifying Review of Deep and Shallow Anomaly Detection,” '
                 '<em>Proceedings of the IEEE</em>, 2021. '
                 '<a href="https://doi.org/10.1109/JPROC.2021.3052449">doi: 10.1109/JPROC.2021.3052449</a>.</p>',
                 proposedOnly=True,referenceKey='ruff_review_2021')
    for key,description in (
        ('wu_keogh_ucr_2023',
         'R. Wu and E. Keogh, “Current Time Series Anomaly Detection Benchmarks are Flawed and are Creating the Illusion of Progress,” '
         '<em>IEEE Transactions on Knowledge and Data Engineering</em>, vol. 35, no. 3, pp. 2421–2429, 2023. '
         '<a href="https://doi.org/10.1109/TKDE.2021.3112126">doi: 10.1109/TKDE.2021.3112126</a>.'),
        ('wustl_dataset_2021',
         'M. Zolanvari, M. A. Teixeira, L. Gupta, K. M. Khan, and R. Jain, '
         '“WUSTL-IIoT-2021 Dataset for IIoT Cybersecurity Research,” Washington University in St. Louis, October 2021. '
         '<a href="https://www.cse.wustl.edu/~jain/iiot2/">Official dataset release</a>.'),
        ('zhou_ics_nad_2026',
         'X. Zhou et al., “A dataset collected in real-world industrial control systems for network attack detection,” '
         '<em>Scientific Data</em>, vol. 13, Art. no. 399, 2026. '
         '<a href="https://doi.org/10.1038/s41597-026-06738-x">doi: 10.1038/s41597-026-06738-x</a>. '
         '<a href="https://doi.org/10.57760/sciencedb.25938">Dataset release</a>.'),
        ('garcia_ctu13_2014',
         'S. García, M. Grill, J. Stiborek, and A. Zunino, '
         '“An empirical comparison of botnet detection methods,” '
         '<em>Computers &amp; Security</em>, vol. 45, pp. 100–123, 2014. '
         '<a href="https://doi.org/10.1016/j.cose.2014.05.011">doi: 10.1016/j.cose.2014.05.011</a>. '
         '<a href="https://www.stratosphereips.org/datasets-ctu13/">Official dataset release</a>.'),
        ('nist_ot_security_2023',
         'K. Stouffer et al., <em>Guide to Operational Technology (OT) Security</em>, '
         'National Institute of Standards and Technology, NIST SP 800-82 Rev. 3, September 2023. '
         '<a href="https://doi.org/10.6028/NIST.SP.800-82r3">doi: 10.6028/NIST.SP.800-82r3</a>.'),
        ('deb_payoff_2008',
         'K. Deb, K. Miettinen, and S. Chaudhuri, '
         '“Estimating Nadir Objective Vector: Hybrid of Evolutionary and Local Search,” '
         'Helsinki School of Economics, Helsinki, HSE Working Papers W-440, 2008. '
         '<a href="https://epub.lib.aalto.fi/pdf/wp/w440.pdf">Full text</a>.'),
        ('eda_larranaga_lozano_2002',
         'P. Larrañaga and J. A. Lozano, Eds., '
         '<em>Estimation of Distribution Algorithms: A New Tool for Evolutionary Computation</em>. '
         'Springer, 2002. '
         '<a href="https://doi.org/10.1007/978-1-4615-1539-5">doi: 10.1007/978-1-4615-1539-5</a>.'),
        ('miettinen_scalarizing_2002',
         'K. Miettinen and M. M. Mäkelä, “On Scalarizing Functions in Multiobjective Optimization,” '
         '<em>OR Spectrum</em>, vol. 24, no. 2, pp. 193–213, 2002. '
         '<a href="https://doi.org/10.1007/s00291-001-0092-9">doi: 10.1007/s00291-001-0092-9</a>.'),
        ('edaspy_2024',
         'V. P. Soloviev, P. Larrañaga, and C. Bielza, '
         '“EDAspy: An Extensible Python Package for Estimation of Distribution Algorithms,” '
         '<em>Neurocomputing</em>, vol. 598, Art. no. 128043, 2024. '
         '<a href="https://doi.org/10.1016/j.neucom.2024.128043">doi: 10.1016/j.neucom.2024.128043</a>.')):
        entry=re.search(r'(?ms)^@\w+\{'+re.escape(key)+r',.*?^\}',general_references)
        if not entry:raise ValueError('Missing proposed bibliography entry: '+key)
        number=renderer.citations[key]
        renderer.add('reference',entry[0],'../paper-review/proposed-references.bib',
                     general_references[:entry.start()].count('\n')+1,
                     '<p class="reference"><span>['+str(number)+']</span> '+description+'</p>',
                     proposedOnly=True,referenceKey=key)
    for key,description in (
        ('cho_gru_2014',
         'K. Cho et al., “Learning Phrase Representations using RNN Encoder–Decoder for Statistical Machine Translation,” '
         'in <em>Proceedings of EMNLP</em>, pp. 1724–1734, 2014. '
         '<a href="https://aclanthology.org/D14-1179/">doi: 10.3115/v1/D14-1179</a>.'),
        ('hochreiter_lstm_1997',
         'S. Hochreiter and J. Schmidhuber, “Long Short-Term Memory,” '
         '<em>Neural Computation</em>, vol. 9, no. 8, pp. 1735–1780, 1997. '
         '<a href="https://doi.org/10.1162/neco.1997.9.8.1735">doi: 10.1162/neco.1997.9.8.1735</a>.'),
        ('peng_rwkv_2023',
         'B. Peng et al., “RWKV: Reinventing RNNs for the Transformer Era,” '
         'in <em>Findings of EMNLP</em>, pp. 14048–14077, 2023. '
         '<a href="https://aclanthology.org/2023.findings-emnlp.936/">doi: 10.18653/v1/2023.findings-emnlp.936</a>.'),
        ('bai_tcn_2018',
         'S. Bai, J. Z. Kolter, and V. Koltun, “An Empirical Evaluation of Generic Convolutional and Recurrent Networks for Sequence Modeling,” '
         '<em>arXiv preprint arXiv:1803.01271</em>, 2018. '
         '<a href="https://arxiv.org/abs/1803.01271">arXiv:1803.01271</a>.'),
        ('beck_xlstm_2024',
         'M. Beck et al., “xLSTM: Extended Long Short-Term Memory,” '
         'in <em>Advances in Neural Information Processing Systems</em>, vol. 37, 2024. '
         '<a href="https://papers.nips.cc/paper/2024/hash/c2ce2f2701c10a2b2f2ea0bfa43cfaa3-Abstract-Conference.html">doi: 10.52202/079017-3417</a>.')):
        entry=re.search(r'(?ms)^@\w+\{'+re.escape(key)+r',.*?^\}',general_references)
        if not entry:raise ValueError('Missing temporal-scorer bibliography entry: '+key)
        number=renderer.citations[key]
        renderer.add('reference',entry[0],'../paper-review/proposed-references.bib',
                     general_references[:entry.start()].count('\n')+1,
                     '<p class="reference"><span>['+str(number)+']</span> '+description+'</p>',
                     proposedOnly=True,referenceKey=key)
    cusum_references=(HERE/'cusum-related-references.bib').read_text()
    for key,description in (
        ('gong_nn_cusum_2024',
         'T. Gong, J. Lee, X. Cheng, and Y. Xie, '
         '“Neural network-based CUSUM for online change-point detection,” '
         '<em>arXiv:2210.17312</em>, version 6, 2024. '
         '<a href="https://arxiv.org/abs/2210.17312v6">arXiv:2210.17312v6</a>.'),
        ('wang_tcn_ae_cusum_2026',
         'C. Wang, W. Xin, J. Li, X. Zheng, Y. Zhao, and Z. He, '
         '“TCN-AE with CUSUM Control Chart for Online Anomaly Detection in Hydraulic Support Pressure Data,” '
         '<em>Mathematics</em>, vol. 14, no. 13, Art. no. 2285, 2026. '
         '<a href="https://doi.org/10.3390/math14132285">doi: 10.3390/math14132285</a>.')):
        entry=re.search(r'(?ms)^@\w+\{'+re.escape(key)+r',.*?^\}',cusum_references)
        if not entry:raise ValueError('Missing proposed CUSUM bibliography entry: '+key)
        number=renderer.citations[key]
        renderer.add('reference',entry[0],'../paper-review/cusum-related-references.bib',
                     cusum_references[:entry.start()].count('\n')+1,
                     '<p class="reference"><span>['+str(number)+']</span> '+description+'</p>',
                     proposedOnly=True,referenceKey=key)
    bibliography=prepare_bibliography(renderer,proposals)
    number_derivation_equations(renderer.blocks,proposals)
    render_block_equations(renderer.blocks,proposals)
    review_statuses={proposal['blockId']:proposal['status'] for proposal in proposals}
    review_content={proposal['blockId']:proposal['proposedHtml'] for proposal in proposals}
    # Keep focus on the latest approved paragraph when no active edits remain.
    # Provisional material stays parked until explicitly revisited.
    initial_block=next((block['id'] for block in renderer.blocks
                        if review_statuses.get(block['id'],block.get('reviewStatus')) in ('pending','needs_changes')
                        and review_content.get(block['id'],block['html']).strip()),
                       search_space_blocks[0]['id'])
    # Continue at the next pending Component 3 block after approved paragraphs,
    # retaining earlier pending decisions without moving the reading position.
    for block in renderer.blocks[renderer.blocks.index(heading)+1:]:
        if block['kind']=='heading':break
        if review_statuses.get(block['id'],block.get('reviewStatus')) in ('pending','needs_changes'):
            initial_block=block['id']
            break
    # Jorge has returned to the lexicographic-reference paragraph.
    reference_focus=next(proposal for proposal in proposals
                         if proposal['id']=='methodology-pareto-search-002')
    if reference_focus['status'] in ('pending','needs_changes'):
        initial_block=reference_focus['blockId']
    goals_focus=next((proposal for proposal in proposals
                      if proposal['id'].startswith('experimental-goals-')
                      and proposal['status'] in ('pending','needs_changes')),None)
    if goals_focus:
        initial_block=goals_focus['blockId']
    datasets_focus=next((proposal for proposal in proposals if proposal['id'] in ('experimental-datasets-preprocessing-001','experimental-ucr-description-001','experimental-intrusion-motivation-001','experimental-wustl-description-001') and proposal['status'] in ('pending','needs_changes')),None)
    if not goals_focus and datasets_focus:
        initial_block=datasets_focus['blockId']
    elif not goals_focus:
        # ICS-NAD is provisional; continue with CTU. Saved reading positions win.
        initial_block='experimental-ctu-description'
    regularization_focus=next((proposal for proposal in proposals
                               if proposal['id'].startswith('methodology-regularization-derivation-')
                               and proposal['status'] in ('pending','needs_changes')),None)
    if regularization_focus:
        initial_block=regularization_focus['blockId']
    else:
        initial_block='methodology-regularization-derivation-interpretation'
    data=dict(version=1,paperId='AutoCUSUM_v2',sourceHash=source_hash,sourceDirectory=str(paper),sourceFiles=manifest,
              title=renderer.inline(title),authors='Jorge Casajús-Setién · Pedro Larrañaga · Concha Bielza',
              blocks=renderer.blocks,outline=renderer.outline,
              initialProposals=proposals,bibliography=bibliography,
              initialBlock=initial_block)
    json_text=json.dumps(data,ensure_ascii=False)
    (HERE/'review-data.json').write_text(json_text+'\n')
    (HERE/'review-data.js').write_text('window.REVIEW_DATA = '+json_text.replace('</','<\\/')+';\n')
    print(json.dumps(dict(blocks=len(renderer.blocks),sections=len(renderer.outline),sourceHash=source_hash,
                          openingBlock=opening['id'],counts={k:sum(b['kind']==k for b in renderer.blocks) for k in sorted({b['kind'] for b in renderer.blocks})}),indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--paper',type=Path,default=PAPER)
    build(parser.parse_args().paper.resolve())
