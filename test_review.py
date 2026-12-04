#!/usr/bin/env python3
"""Behavior checks for the review model and local persistence, without paper edits."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request

HERE=Path(__file__).resolve().parent
data=json.loads((HERE/'review-data.json').read_text())
paper=Path(data['sourceDirectory'])
before={p:hashlib.sha256((paper/p).read_bytes()).hexdigest() for p in data['sourceFiles']}
assert before==data['sourceFiles'], 'The reading view is out of date'
blocks={b['id']:b for b in data['blocks']}
assert len(blocks)==len(data['blocks'])
assert {b['source'] for b in blocks.values() if b['source'].startswith('sections/')}=={str(p.relative_to(paper)) for p in (paper/'sections').glob('*.tex')}
assert len(data['initialProposals'])==43
p=data['initialProposals'][0]
for proposal in data['initialProposals']:
    assert proposal['status']==('pending' if (proposal['id'].startswith('methodology-search-space-overview-') or proposal['id']=='methodology-optimization-overview-001') else 'accepted')
    assert proposal['originalHash']==blocks[proposal['blockId']]['sourceHash']
proposals_by_block={proposal['blockId']:proposal for proposal in data['initialProposals']}
proposed_sources='\n'.join(proposals_by_block.get(block['id'],{}).get('proposedLatex',block['latex'])
                           for block in data['blocks'] if block['source'].startswith('sections/'))
for key in ('threshold_counter_1','iqr_counter_1','shewhart_charts'):
    deletion=next(proposal for proposal in data['initialProposals'] if proposal['id']=='reference-drop-'+key)
    assert deletion['status']=='accepted' and deletion['proposedHtml']==''
    assert key not in proposed_sources
next_block=blocks[data['initialBlock']]
assert next_block['latex'].startswith('The effectiveness of the decision module')
assert proposals_by_block[next_block['id']]['status']=='pending'
for b in blocks.values():
    assert b['sourceHash']==hashlib.sha256(b['latex'].encode()).hexdigest()
    assert b['html'].strip()
    assert b['line']>0
assert sum(b['kind']=='table' for b in blocks.values())==9
assert sum(b['kind']=='figure' for b in blocks.values())==4
assert sum(b['kind']=='reference' and not b.get('proposedOnly') for b in blocks.values())==77
assert sum(b['kind']=='reference' and b.get('proposedOnly',False) for b in blocks.values())==4

# Real-number sets must render as R with double strokes, not as the indicator
# symbol followed by R; preserve the separate indicator notation.
spec=importlib.util.spec_from_file_location('review_builder',HERE/'build_review.py')
builder_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder_module)
assert builder_module.plain_math(r'\mathbf{x}_t\in\mathbb{R}^n')=='x_t∈ℝ^n'
assert builder_module.plain_math(r's_t\in\mathbb{R}_+')=='s_t∈ℝ_+'
assert builder_module.plain_math(r'\mathbb{I}')=='𝕀'

# A single newline before a display must not hide its introducing prose.
# Cover bracket displays, equation environments, paragraph boundaries and offsets.
fixture="""First paragraph.

Introducing attention:
\\[
a=b
\\]
Introducing prediction error:
\\begin{equation}
c=d
\\end{equation}
Closing paragraph.
"""
renderer=builder_module.Renderer(paper)
renderer.parse('fixture.tex',fixture,line_offset=10)
assert [b['kind'] for b in renderer.blocks]==['paragraph','paragraph','equation','paragraph','equation','paragraph']
assert [b['latex'] for b in renderer.blocks if b['kind']=='paragraph']==[
    'First paragraph.','Introducing attention:','Introducing prediction error:','Closing paragraph.']
assert [b['line'] for b in renderer.blocks]==[11,13,14,17,18,21]
methodology=[b for b in data['blocks'] if b['source']=='sections/3_methodology.tex']
for phrase in ('In the proposed system illustrated','To obtain the anomaly scores required by Stage'):
    index=next(i for i,b in enumerate(methodology) if b['latex'].startswith(phrase))
    assert methodology[index]['kind']=='paragraph' and methodology[index+1]['kind']=='equation'

architecture=next(proposal for proposal in data['initialProposals'] if proposal['id']=='methodology-architecture-001')
assert architecture['status']=='accepted' and 'figure-provisional-label' not in architecture['proposedHtml']
assert 'PROVISIONAL' not in architecture['proposedHtml']
assert 'architecture-diagram-horizontal-provisional.png' in architecture['proposedHtml']
provisional=(paper/'Images/architecture-diagram-horizontal-provisional.png').read_bytes()
assert provisional.startswith(b'\x89PNG\r\n\x1a\n')
assert provisional!=(paper/'Images/architecture-diagram-horizontal.png').read_bytes()
assert (HERE/'assets/Images/architecture-diagram-horizontal-provisional.png').read_bytes()==provisional
assert 'PROVISIONAL' not in blocks[architecture['blockId']]['html']

# A single original paragraph can become several proposed paragraphs without
# flattening their boundaries when word highlighting is enabled.
spec=importlib.util.spec_from_file_location('standalone_builder',HERE/'make_standalone.py')
standalone_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(standalone_module)
left,right=standalone_module.marked_paragraphs('<p>Old opening.</p>',
                                             '<p>New opening.</p><p>Another study.</p>')
assert left.count('<p>')==1 and right.count('<p>')==2
assert 'word-removed' in left and 'word-added' in right
assert standalone_module.TextContent(right).text.endswith('Another study.')
applications=next(proposal for proposal in data['initialProposals'] if proposal['id']=='related-cusum-003')
assert applications['proposedHtml'].count('<p>')==1
assert 'but prescribed the size of the change to be detected and the alarm threshold' in applications['proposedLatex']
additions=[blocks['related-cusum-additional-studies']]
applications_position=data['blocks'].index(blocks[applications['blockId']])
assert data['blocks'][applications_position+1:applications_position+2]==additions
assert 'related-cusum-calibration-positioning' not in blocks
assert '; AutoCUSUM instead jointly selects' in additions[0]['latex']
for addition in additions:
    assert addition.get('proposedOnly') and addition['reviewStatus']=='accepted'
    assert addition['html'].count('<p>')==1
for key in ('gong_nn_cusum_2024','wang_tcn_ae_cusum_2026'):
    assert key in additions[0]['latex']
    reference=next(b for b in blocks.values() if b['kind']=='reference' and key in b['latex'])
    assert reference.get('proposedOnly')

js=r'''
const assert=require('node:assert/strict');
const fs=require('node:fs');
const model=require('./review-model.js');
const data=JSON.parse(fs.readFileSync('./review-data.json','utf8'));
for (const [a,b] of [['same text','same text'],['an old paragraph','a shorter paragraph'],['','new'],['gone',''],['κ > μ and c ≥ h','κ > μ and c > h']]) {
  const result=model.diffWords(a,b);
  assert.equal(result.left.map(x=>x.text).join(''),a);
  assert.equal(result.right.map(x=>x.text).join(''),b);
}
const state={proposals:structuredClone(data.initialProposals),notes:{}};
state.proposals[0].status='needs_changes';state.notes[state.proposals[0].blockId]='Revisar el texto; conservar las referencias.';
const exp=model.exportState(data,state);
assert.equal(model.validateImport(data,exp).proposals[0].status,'needs_changes');
assert.equal(exp.proposals[0].originalLatex,data.blocks.find(b=>b.id===exp.proposals[0].blockId).latex);
assert.match(exp.proposals[0].comment,/Revisar/);
assert.throws(()=>model.validateImport(data,{...exp,sourceHash:'another-version'}));
assert.throws(()=>model.validateImport(data,{...exp,proposals:[{...exp.proposals[0],originalHash:'bad'}]}));
assert.throws(()=>model.validateImport(data,{...exp,proposals:[{...exp.proposals[0],status:'automatically_applied'}]}));
assert.throws(()=>model.validateImport(data,{...exp,notes:{missing:'comment'}}));
assert(!model.editableHtml('<script>alert(1)</script>').includes('<script>'));
console.log('JS model: diff, decisions, export/import, version guards and HTML escaping passed');
'''
subprocess.run(['node','-e',js],cwd=HERE,check=True)

spec=importlib.util.spec_from_file_location('review_server',HERE/'server.py')
server_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(server_module)
with tempfile.TemporaryDirectory(prefix='autocusum_review_test_') as directory:
    directory=Path(directory)
    for name in ('review-data.json','index.html','app.js','review-model.js','review-data.js','styles.css'):
        shutil.copy2(HERE/name,directory/name)
    server=server_module.ThreadingHTTPServer(('127.0.0.1',0),server_module.make_handler(directory))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f'http://127.0.0.1:{server.server_port}'
    def request(path,body=None,headers=None):
        encoded=json.dumps(body).encode() if body is not None else None
        req=urllib.request.Request(base+path,data=encoded,headers=headers or {'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req) as response:return response.status,response.read()
        except urllib.error.HTTPError as error:return error.code,error.read()
    try:
        assert request('/')[0]==200
        assert request('/app.js')[0]==200
        status,body=request('/api/review');assert status==200
        initial=json.loads(body);assert initial['proposals'][0]['status']=='accepted'
        initial['proposals'][0]['status']='needs_changes';initial['notes'][p['blockId']]='Revisar desde la interfaz'
        assert request('/api/review',initial)[0]==200
        stored=json.loads((directory/'review-state.json').read_text())
        assert stored['proposals'][0]['status']=='needs_changes'
        assert json.loads(request('/api/review')[1])['notes'][p['blockId']]=='Revisar desde la interfaz'
        bad={**initial,'sourceHash':'another-paper'};assert request('/api/review',bad)[0]==400
        assert request('/api/review',initial,{'Content-Type':'application/json','Origin':'https://different.example'})[0]==403
        assert request('/somewhere-else',initial)[0]==404
        assert json.loads((directory/'review-state.json').read_text())==stored
    finally:
        server.shutdown();server.server_close();thread.join()
assert before=={p:hashlib.sha256((paper/p).read_bytes()).hexdigest() for p in before}
print('Source coverage, HTTP persistence, invalid writes and unchanged manuscript: passed')

with tempfile.TemporaryDirectory(prefix='autocusum_preview_test_') as directory:
    directory=Path(directory)
    standalone=directory/'comparador.html'
    standalone.write_bytes(b'<html>first proposal</html>')
    (directory/'private.txt').write_text('not part of the preview')
    server=server_module.ThreadingHTTPServer(('127.0.0.1',0),server_module.make_preview_handler(directory))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f'http://127.0.0.1:{server.server_port}'
    preview='/papers/paper-review/comparador.html?vscode-livepreview=true'
    try:
        assert request(preview)[1]==standalone.read_bytes()
        standalone.write_bytes(b'<html>newer proposal</html>')
        with urllib.request.urlopen(urllib.request.Request(base+preview,headers={'If-Modified-Since':'Wed, 01 Jan 2099 00:00:00 GMT'})) as response:
            assert response.status==200 and response.read()==standalone.read_bytes()
            assert 'no-store' in response.headers['Cache-Control']
            assert response.headers['X-Paper-Review-SHA256']==hashlib.sha256(standalone.read_bytes()).hexdigest()
        with urllib.request.urlopen(urllib.request.Request(base+preview,method='HEAD')) as response:
            assert response.read()==b'' and int(response.headers['Content-Length'])==standalone.stat().st_size
        assert request('/private.txt')[0]==404
        assert request('/api/review',{'proposals':[]})[0]==501
        assert not (directory/'review-state.json').exists()
    finally:
        server.shutdown();server.server_close();thread.join()
print('Standalone preview: canonical URL, uncached current file, HEAD and read-only scope passed')
