#!/usr/bin/env python3
"""Create one offline HTML file with the paper, images, styles and scripts."""
import base64
from difflib import SequenceMatcher
import hashlib
import html
from html.parser import HTMLParser
import json
import mimetypes
import os
from pathlib import Path
import re
import tempfile
from itertools import zip_longest

HERE=Path(__file__).resolve().parent


def publish_html(destination, page):
    """Publish a complete file in one rename, so refreshes never read a partial write."""
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=destination.parent,
                                         prefix='.comparador-',suffix='.tmp',delete=False) as handle:
            temporary=Path(handle.name)
            handle.write(page)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(destination.stat().st_mode & 0o777 if destination.exists() else 0o644)
        temporary.replace(destination)
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)


class TextContent(HTMLParser):
    def __init__(self, markup):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.feed(markup)

    def handle_data(self, data):
        self.parts.append(data)

    @property
    def text(self):
        return re.sub(r'\s+', ' ', ''.join(self.parts)).strip()


def marked_paragraphs(left, right, tag='p'):
    if tag=='p':
        paragraphs=[re.findall(r'<p\b[^>]*>.*?</p>',markup,re.S) for markup in (left,right)]
        if max(map(len,paragraphs))>1:
            pairs=[marked_paragraphs(*pair) for pair in zip_longest(*paragraphs,fillvalue='')]
            return tuple(''.join(pair[side] for pair in pairs) for side in (0,1))
    tokens=[re.findall(r'\s+|[^\s]+',TextContent(value).text) for value in (left,right)]
    output=[[],[]]
    for kind,i,j,k,l in SequenceMatcher(None,*tokens,autojunk=False).get_opcodes():
        for side,chunk in enumerate((tokens[0][i:j],tokens[1][k:l])):
            text=html.escape(''.join(chunk))
            if text and kind!='equal':
                text='<mark class="word-'+('removed' if side==0 else 'added')+'">'+text+'</mark>'
            output[side].append(text)
    rendered=[(('<'+tag+'>'+''.join(parts)+'</'+tag+'>' if tag else ''.join(parts))
               if any(parts) else '') for parts in output]
    # Keep short, uniquely occurring section/table links clickable while their
    # surrounding text carries word-difference marks.
    for side,source in enumerate((left,right)):
        for link in re.findall(r'<a\b[^>]*class="cross-reference"[^>]*>.*?</a>',source,re.S):
            label=html.escape(TextContent(link).text)
            if label and rendered[side].count(label)==1:
                rendered[side]=rendered[side].replace(label,link,1)
    return tuple(rendered)


def marked_lists(left, right):
    """Compare flat list items individually, keeping their bold labels and list layout."""
    lists=[re.findall(r'<li>(.*?)</li>',markup,re.S) for markup in (left,right)]
    # A proposal can change a list into paragraphs (or the reverse). Highlight
    # each side in its own structure rather than discarding the non-list side.
    if lists[0] and not lists[1] and right.strip():
        return marked_lists(left,'')[0],marked_paragraphs('',right)[1]
    if lists[1] and not lists[0] and left.strip():
        return marked_paragraphs(left,'')[0],marked_lists('',right)[1]
    output=[[],[]]
    for pair in zip_longest(*lists,fillvalue=''):
        labels,bodies=[],[]
        for item in pair:
            label=re.match(r'\s*<strong>(.*?)</strong>(.*)',item,re.S)
            labels.append(label[1] if label else '')
            bodies.append(label[2] if label else item)
        titles=marked_paragraphs(*labels,tag='')
        text=marked_paragraphs(*bodies,tag='')
        for side in (0,1):
            if not pair[side]:continue
            title='<strong>'+titles[side]+'</strong> ' if titles[side] else ''
            output[side].append('<li>'+title+text[side]+'</li>')
    return tuple('<'+('ol' if re.match(r'\s*<ol\b',markup) else 'ul')+'>'+''.join(items)+
                 '</'+('ol' if re.match(r'\s*<ol\b',markup) else 'ul')+'>'
                 for markup,items in zip((left,right),output))


def build():
    data=json.loads((HERE/'review-data.json').read_text())
    def inline_images(markup):
        def replace(match):
            path=(HERE/match[1]).resolve()
            if not path.is_relative_to(HERE):raise ValueError('Asset outside tool directory')
            mime=mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
            encoded=base64.b64encode(path.read_bytes()).decode('ascii')
            return 'src="data:'+mime+';base64,'+encoded+'"'
        return re.sub(r'src="(assets/[^"<>]+)"',replace,markup)
    for block in data['blocks']:
        block['html']=inline_images(block['html'])
        if 'proposedHtml' in block:block['proposedHtml']=inline_images(block['proposedHtml'])
    for proposal in data['initialProposals']:
        if 'proposedHtml' in proposal:proposal['proposedHtml']=inline_images(proposal['proposedHtml'])
    proposals={proposal['blockId']:proposal for proposal in data['initialProposals']}
    differences={block['id']:(marked_lists if block['kind']=='list' else marked_paragraphs)(
                                  block['html'],proposals[block['id']]['proposedHtml'])
                 for block in data['blocks'] if block['id'] in proposals and block['kind'] in ('paragraph','list')
                 and proposals[block['id']].get('status')!='accepted'}

    def paper_html(side):
        parts=['<header class="paper-header"><h1>'+data['title']+'</h1><p>'+html.escape(data['authors'])+'</p></header>']
        ordered=data['blocks']
        if side=='proposed':
            order={block_id:index for index,block_id in enumerate(data['bibliography']['proposedOrder'])}
            ordered=[block for block in ordered if block['kind']!='reference']+sorted(
                (block for block in ordered if block['kind']=='reference'),
                key=lambda block:order.get(block['id'],len(order)))
        for block in ordered:
            proposal=proposals.get(block['id'])
            review_status=proposal.get('status') if proposal else block.get('reviewStatus')
            if side=='original':review_status=block.get('originalReviewStatus',review_status)
            content=block.get('proposedHtml',block['html']) if side=='proposed' else block['html']
            if block.get('proposedOnly') and side=='original':content=''
            elif block.get('proposedOnly') and block['kind']=='paragraph' and review_status!='accepted' and block.get('reviewFlag')!='supervisor':
                content='<p><mark class="word-added">'+html.escape(TextContent(content).text)+'</mark></p>'
            if (block['id'] in differences
                    and not (side=='original' and review_status in ('accepted','removed'))
                    and not (side=='proposed' and block.get('reviewScope')=='inline' and block.get('reviewFlag')=='supervisor')):
                content=differences[block['id']][0 if side=='original' else 1]
            elif proposal and side=='proposed':
                content=proposal['proposedHtml']
            if block['kind']=='heading' and content.strip():
                tag='h'+str(block['level'])
                if proposal and side=='proposed':
                    content=html.escape(TextContent(content).text)
                content='<'+tag+'>'+content+'</'+tag+'>'
            removed=side=='original' and (review_status=='removed' or (proposal is not None and not proposal['proposedHtml'].strip()))
            classes='paper-block '+side+(' removed' if removed else ' approved' if review_status=='accepted' else ' provisional' if review_status=='provisional' else ' changed' if review_status in ('pending','needs_changes') else '')
            if block.get('reviewFlag')=='supervisor':
                classes+=' supervisor-review'
                if block.get('reviewScope')=='inline':classes+=' supervisor-inline'
            block_id=html.escape(block['id'],quote=True)
            reference_heading=' data-reference-heading="true"' if block['id']==data['bibliography']['heading'] else ''
            review_note=(' data-review-label="Consultar: PC" title="'+html.escape(block.get('reviewQuestion',''),quote=True)+'"') if block.get('reviewFlag')=='supervisor' else ''
            parts.append('<div id="'+side+'-'+block_id+'" data-block="'+block_id+'"'+reference_heading+review_note+' class="'+classes+'">'+content+'</div>')
        return ''.join(parts)

    page=(HERE/'index.html').read_text()
    css=(HERE/'styles.css').read_text()
    math_css=(HERE/'vendor/katex/katex.min.css').read_text()
    def embedded_font(match):
        font=re.search(r'url\((fonts/[^)]+\.woff2)\)',match[1])
        if not font:raise ValueError('Missing WOFF2 math font')
        encoded=base64.b64encode((HERE/'vendor/katex'/font[1]).read_bytes()).decode('ascii')
        return 'src:url(data:font/woff2;base64,'+encoded+') format("woff2")'
    math_css=re.sub(r'src:([^;}]+)',embedded_font,math_css)
    page=page.replace('<link rel="stylesheet" href="vendor/katex/katex.min.css">','<style>\n'+math_css+'\n</style>')
    page=page.replace('<link rel="stylesheet" href="styles.css">','<style>\n'+css+'\n</style>')
    page=re.sub(r'\s*<script src="(?:review-data|review-model|supervisor-nav|reading-position|app)\.js" defer></script>','',page)
    supervisor_count=sum(block.get('reviewFlag')=='supervisor' for block in data['blocks'])
    page=page.replace('PC: —/0</output>','PC: '+('—' if supervisor_count else '0')+'/'+str(supervisor_count)+'</output>')
    for side in ('original','proposed'):
        page=page.replace('<article id="'+side+'-paper" class="paper"></article>',
                          '<article id="'+side+'-paper" class="paper">'+paper_html(side)+'</article>')
    page=page.replace('<body','<body data-initial-block="'+html.escape(data['initialBlock'],quote=True)+'"',1)
    page=page.replace('<noscript>Activa JavaScript para ver los papers.</noscript>',
                      '<noscript><style>.controls{display:none}</style></noscript>')
    script=(HERE/'supervisor-nav.js').read_text()+'\n'+(HERE/'reading-position.js').read_text()+'\n'+(HERE/'offline.js').read_text()
    if '</script' in script.lower():raise ValueError('Unescaped script closing tag')
    page=page.replace('</body>','\n<script>\n'+script+'\n</script>\n</body>')
    revision=hashlib.sha256(page.encode()).hexdigest()[:8]
    page=page.replace('</title>',' · '+revision+'</title>',1)
    destination=HERE/'comparador.html'
    # Update one standalone file rather than accumulating revision snapshots.
    publish_html(destination,page)
    print('Standalone HTML:',destination,'('+str(destination.stat().st_size)+' bytes)')


if __name__=='__main__':build()
