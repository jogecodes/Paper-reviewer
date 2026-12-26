#!/usr/bin/env python3
"""Behavior checks for the review model and local persistence, without paper edits."""
import hashlib
import gzip
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import re
from html import unescape
from html.parser import HTMLParser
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
assert len(data['initialProposals'])==144
p=data['initialProposals'][0]
pending_ids={
    'methodology-regularization-derivation-003',
    'methodology-search-space-bounds-summary-001',
    'methodology-regularization-derivation-006',
    'methodology-regularization-derivation-004',
    'methodology-regularization-derivation-005',
    'experimental-ctu-description-001',
    'experimental-scorer-eligibility-001',
    'experimental-optimizer-eda-001',
    'experimental-optimizer-eda-002',
    'results-legacy-optimizer-001',
}
for proposal in data['initialProposals']:
    expected_status=('provisional' if proposal['id'] in ('experimental-datasets-001','experimental-datasets-table-001','experimental-ics-description-001') else
                     'pending' if proposal['id'] in pending_ids else 'accepted')
    assert proposal['status']==expected_status
    assert proposal['originalHash']==blocks[proposal['blockId']]['sourceHash']
proposals_by_block={proposal['blockId']:proposal for proposal in data['initialProposals']}
proposed_sources='\n'.join(proposals_by_block.get(block['id'],{}).get('proposedLatex',block['latex'])
                           for block in data['blocks'] if block['source'].startswith('sections/'))
for key in ('threshold_counter_1','iqr_counter_1','shewhart_charts'):
    deletion=next(proposal for proposal in data['initialProposals'] if proposal['id']=='reference-drop-'+key)
    assert deletion['status']=='accepted' and deletion['proposedHtml']==''
    assert key not in proposed_sources
next_block=blocks[data['initialBlock']]
assert next_block['id']=='methodology-regularization-derivation-margin-change'
assert proposals_by_block[next_block['id']]['status']=='pending'
assert next_block['proposedOnly']
assert (data['blocks'].index(blocks[next(proposal['blockId'] for proposal in data['initialProposals']
                                       if proposal['id']=='methodology-objective-function-005')])
        <data['blocks'].index(next_block)
        <data['blocks'].index(blocks['methodology-objective-function-roles']))
for block in data['blocks']:
    if block['id']=='sections-4_experimental_setup-007':break
    if block['id'].startswith('methodology-regularization-derivation-'):continue
    if block['id']=='sections-3_methodology-043':continue  # kappa_min positivity merged into the bounds summary (pending)
    if block['id'] in ('methodology-objective-function-roles','methodology-objective-function-vector'):continue
    assert proposals_by_block.get(block['id'],{}).get('status',block.get('reviewStatus')) not in ('pending','needs_changes')
goals=[proposal for proposal in data['initialProposals'] if proposal['id'].startswith('experimental-goals-')]
assert len(goals)==4
assert all(proposal['status']=='accepted' for proposal in goals)
assert goals[-1]['proposedHtml']=='' and goals[-1]['proposedLatex']==''
goals_text='\n'.join(proposal['proposedLatex'] for proposal in goals)
assert 'Evaluation Goals' in goals_text and 'Calibration design.' in goals_text and 'Decision performance.' in goals_text
assert 'payoff normalization' in goals_text
datasets=proposals_by_block['sections-4_experimental_setup-007']
assert datasets['status']=='provisional'
assert all(name in datasets['proposedLatex'] for name in ('UCR','WUSTL-IIoT-2021','ICS-NAD','SWaT'))
assert 'intrusion detection' in datasets['proposedLatex']
assert 'reviewFlag' not in blocks[datasets['blockId']]
assert 'supervisor-excerpt' not in datasets['proposedHtml']
assert all(term in datasets['proposedLatex'] for term in (
    'five datasets','complete UCR benchmark for calibration-design ablations',
    'sensitivity to upstream score-level discrimination',
    'remaining datasets for comparative evaluation','ROC-AUC is reported descriptively'))
assert not any(term in datasets['proposedLatex'] for term in (
    'eligible upstream scorer','retained evaluation cases',r'\cite{perini_contamination_2023}'))
datasets_table=proposals_by_block['sections-4_experimental_setup-008']
assert datasets_table['status']=='provisional'
preprocessing=proposals_by_block['sections-4_experimental_setup-009']
assert preprocessing['status']=='accepted'
assert r'upstream scorer (80\%)' in preprocessing['proposedLatex']
assert r'AutoCUSUM (20\%)' in preprocessing['proposedLatex']
assert 'reviewFlag' not in blocks[preprocessing['blockId']]
assert 'supervisor-excerpt' not in preprocessing['proposedHtml']
assert all(term in preprocessing['proposedLatex'] for term in ('normal data','training set','calibration set','a period of normal operation','within that initial normal period','last anomalous observation'))
assert 'window' not in preprocessing['proposedLatex'].lower()
assert all(term in datasets_table['proposedLatex'] for term in (
    'UCR','WUSTL-IIoT-2021','ABB','Schneider','Siemens','SWaT',
    'Calibration-design ablations; sensitivity to upstream score-level discrimination',
    'intrusion-detection application',r'{l X X}',
    r'\cite{wu_keogh_ucr_2023}',r'\cite{zhou_ics_nad_2026}',
    r'\cite{wustl_dataset_2021}',r'\cite{swat_data}'))
assert not any(term in datasets_table['proposedLatex'] for term in (
    'per-vendor analysis','Input variables','Normal calibration / evaluation cases','Pending verification',
    'source citation pending','Evaluated cases',' & 87 & ',' & 4 & ',' & 53 & ',
    'Counts refer to retained series or attack cases.'))
assert 'MSL' not in datasets_table['proposedLatex']
assert 'MSL' in blocks[datasets_table['blockId']]['latex']
assert not any(term in goals_text for term in ('Q1','Q2','Q3','Q4','CATS','reset'))
selection_intro=blocks['methodology-pareto-search-selection-introduction']
assert 'reviewFlag' not in selection_intro and 'reviewScope' not in selection_intro
assert selection_intro['reviewStatus']=='accepted'
assert blocks['methodology-pareto-search-selection']['reviewStatus']=='accepted'
assert 'methodology-pareto-search-scaling-safeguard' not in blocks
assert blocks['methodology-pareto-search-payoff-introduction']['reviewStatus']=='accepted'
assert blocks['methodology-pareto-search-normalization']['reviewStatus']=='accepted'
assert proposals_by_block['sections-3_methodology-060']['status']=='accepted'
assert blocks['methodology-pareto-search-reference-minimizers']['reviewStatus']=='accepted'
assert blocks['methodology-pareto-search-reference-objective']['reviewStatus']=='accepted'
for b in blocks.values():
    assert b['sourceHash']==hashlib.sha256(b['latex'].encode()).hexdigest()
    assert b['html'].strip()
    assert b['line']>0
assert sum(b['kind']=='table' for b in blocks.values())==10
assert sum(b['kind']=='figure' for b in blocks.values())==4
assert sum(b['kind']=='reference' and not b.get('proposedOnly') for b in blocks.values())==77
assert sum(b['kind']=='reference' and b.get('proposedOnly',False) for b in blocks.values())==18

# The proposed optimizer is an EDA; retain superseded descriptions only in the
# original column and identify old numerical results as legacy data.
proposed_body='\n'.join(proposals_by_block.get(b['id'],{}).get('proposedLatex',b['latex'])
                        for b in data['blocks'] if b['kind']!='reference')
assert 'NSGA' not in proposed_body and 'pymoo' not in proposed_body
assert {'nsga2_paper','pymoo_citation'} <= set(data['bibliography']['removed'])
assert {'deb_payoff_2008','eda_larranaga_lozano_2002','miettinen_scalarizing_2002','edaspy_2024'} <= set(data['bibliography']['numbers'])
assert 'Legacy objective-comparison results' in proposals_by_block['sections-5_results-005']['proposedLatex']

# Real-number sets must render as R with double strokes, not as the indicator
# symbol followed by R; preserve the separate indicator notation.
spec=importlib.util.spec_from_file_location('review_builder',HERE/'build_review.py')
builder_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder_module)
assert builder_module.plain_math(r'\mathbf{x}_t\in\mathbb{R}^n')=='x_t∈ℝ^n'
assert builder_module.plain_math(r's_t\in\mathbb{R}_+')=='s_t∈ℝ_+'
assert builder_module.plain_math(r'\mathbb{I}')=='𝕀'
assert builder_module.plain_math(r'\mathcal{D}')=='𝒟'
assert builder_module.plain_math(r'\widetilde{J}_i')=='J\u0303_i'
assert builder_module.plain_math(r'\widehat{J}_i')=='J\u0302_i'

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

# Pending prose retains its section/table links under word highlighting.
section_link='<a class="cross-reference" title="section" href="#proposed-section">III-B2</a>'
table_link='<a class="cross-reference" title="table" href="#proposed-table">V</a>'
_,linked=standalone_module.marked_paragraphs('<p>Old optimizer description.</p>',
    '<p>See Section '+section_link+' and Table '+table_link+'.</p>')
assert section_link in linked and table_link in linked
assert standalone_module.TextContent(linked).text=='See Section III-B2 and Table V.'

# Replacing a list with prose must keep the new paragraphs visible while word
# highlighting remains enabled, preserving the original list for comparison.
original_list='<ol><li><strong>Ideal point:</strong> Old selection.</li><li>Knee selection.</li></ol>'
replacement_prose='<p>Because the objectives have different scales, normalize them.</p><p>Define the reference solutions.</p>'
left,right=standalone_module.marked_lists(original_list,replacement_prose)
assert left.startswith('<ol>') and left.count('<li>')==2
assert right.count('<p>')==2 and 'word-added' in right
assert standalone_module.TextContent(right).text==standalone_module.TextContent(replacement_prose).text
left,right=standalone_module.marked_lists(replacement_prose,original_list)
assert left.count('<p>')==2 and 'word-removed' in left
assert right.startswith('<ol>') and right.count('<li>')==2
assert standalone_module.TextContent(left).text==standalone_module.TextContent(replacement_prose).text

# The proposed bibliography must contain exactly the cited works, numbered in
# first-appearance order, while original citations and removed entries survive.
numbers=data['bibliography']['numbers']
references={b['referenceKey']:b for b in data['blocks'] if b['kind']=='reference'}
assert len(numbers)==48 and len(data['bibliography']['removed'])==47
assert list(numbers.values())==list(range(1,len(numbers)+1))
first_appearance=[]
for block in data['blocks']:
    if block['kind']=='reference':continue
    proposal=proposals_by_block.get(block['id'],{})
    text=proposal.get('proposedLatex',block['latex'])
    first_appearance.extend(key.strip()
                            for match in re.finditer(r'\\cite(?:p|t)?\{([^}]+)\}',text)
                            for key in match[1].split(','))
    markup=proposal.get('proposedHtml',block.get('proposedHtml',block['html']))
    for match in re.finditer(r'<span class="citation" title="([^"]*)">\[([^]]*)\]</span>',markup):
        expected=sorted({numbers[key.strip()] for key in unescape(match[1]).split(',')})
        assert [int(value) for value in match[2].split(',')]==expected
assert list(dict.fromkeys(first_appearance))==list(numbers)
assert set(references)-set(numbers)==set(data['bibliography']['removed'])
assert data['bibliography']['proposedOrder']==[references[key]['id'] for key in numbers]
bib_keys=re.findall(r'(?m)^@\w+\s*\{([^,]+),',(HERE/'bibliography-proposed.bib').read_text())
assert [key.strip() for key in bib_keys]==list(numbers)
original_numbers={key:index for index,key in enumerate(re.findall(
    r'\\bibitem(?:\[[^]]*\])?\{([^}]+)\}',(paper/'build/autocusum_tran.bbl').read_text()),start=1)}
for block in data['blocks']:
    if block.get('proposedOnly'):continue
    for match in re.finditer(r'<span class="citation" title="([^"]*)">\[([^]]*)\]</span>',block['html']):
        expected=[original_numbers[key.strip()] for key in unescape(match[1]).split(',')]
        assert [int(value) for value in match[2].split(',')]==expected

class PreviewBlocks(HTMLParser):
    def __init__(self,markup):
        super().__init__(convert_charrefs=True)
        self.blocks={};self.order=[];self.current=None;self.depth=0
        self.feed(markup)
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='div' and 'paper-block' in attrs.get('class','').split():
            assert self.current is None
            self.current=dict(attrs,text=[]);self.depth=1
        elif tag=='div' and self.current is not None:self.depth+=1
    def handle_data(self,text):
        if self.current is not None:self.current['text'].append(text)
    def handle_endtag(self,tag):
        if tag!='div' or self.current is None:return
        self.depth-=1
        if self.depth==0:
            record=self.current;record['text']=' '.join(''.join(record['text']).split())
            self.blocks[record['id']]=record;self.order.append(record['id']);self.current=None
preview=PreviewBlocks((HERE/'comparador.html').read_text())
dataset_left=preview.blocks['original-sections-4_experimental_setup-007']
dataset_right=preview.blocks['proposed-sections-4_experimental_setup-007']
assert 'approved' in dataset_left['class'].split() and 'provisional' not in dataset_left['class'].split()
assert 'provisional' in dataset_right['class'].split() and 'approved' not in dataset_right['class'].split()
assert blocks['sections-4_experimental_setup-007']['originalReviewStatus']=='accepted'
table_left=preview.blocks['original-sections-4_experimental_setup-008']
table_right=preview.blocks['proposed-sections-4_experimental_setup-008']
assert 'approved' in table_left['class'].split()
assert 'provisional' in table_right['class'].split() and 'approved' not in table_right['class'].split()
for block_id in ('experimental-ics-description',):
    assert proposals_by_block[block_id]['status']=='provisional'
    assert 'provisional' in preview.blocks['proposed-'+block_id]['class'].split()
assert 'experimental-ics-abb-scope' not in blocks
assert proposals_by_block['experimental-ics-description']['proposedHtml'].count('<p>')==1
assert 'A preliminary inspection of the ABB captures revealed that some background devices absent from the normal training data join the network during testing.' in proposals_by_block['experimental-ics-description']['proposedLatex']
assert 'We restrict testing to UDP flood episodes' in proposals_by_block['experimental-ics-description']['proposedLatex']
ctu=proposals_by_block['experimental-ctu-description']
assert ctu['status']=='pending'
assert 'changed' in preview.blocks['proposed-experimental-ctu-description']['class'].split()
assert all(term in ctu['proposedLatex'] for term in ('Seven scenarios','Neris','Virut','Sogou','Rbot','NSIS.ay','We extract network flows from the released packet captures.','not independently verified as attack-free'))
assert 'garcia_ctu13_2014' in ctu['proposedLatex']

assert blocks['sections-4_experimental_setup-008']['originalReviewStatus']=='accepted'
preprocessing_classes=set(preview.blocks['proposed-sections-4_experimental_setup-009']['class'].split())
assert 'approved' in preprocessing_classes
assert not {'supervisor-review','supervisor-inline'} & preprocessing_classes
assert 'Calibration-design ablations; sensitivity to upstream score-level discrimination' in table_right['text']
assert 'SWaT' in table_right['text'] and 'Evaluated cases' not in table_right['text']
assert 'supervisor-review' not in dataset_right['class'].split()
for block_id in ('sections-4_experimental_setup-010','sections-4_experimental_setup-011'):
    assert blocks[block_id]['originalReviewStatus']=='removed'
    left=preview.blocks['original-'+block_id];right=preview.blocks['proposed-'+block_id]
    assert 'removed' in left['class'].split() and 'changed' not in left['class'].split()
    assert left['text']==standalone_module.TextContent(blocks[block_id]['html']).text
    assert 'approved' in right['class'].split() and 'removed' not in right['class'].split()

guard=preview.blocks['proposed-methodology-pareto-search-selection-introduction']
assert 'approved' in guard['class'].split()
assert not {'supervisor-review','supervisor-inline'} & set(guard['class'].split())
assert 'data-review-label' not in guard
assert 'preliminary min–max scaling is retained' in guard['text']
assert selection_intro['proposedHtml'].count('<p>')==1
assert 'supervisor-excerpt' not in selection_intro['proposedHtml']
assert 'If an objective has zero payoff range, its preliminary min–max scaling is retained.' in guard['text']
assert '<span class="legend-supervisor" title="Consultar con Pedro y Concha">PC</span>' in (HERE/'comparador.html').read_text()
assert 'PC: 0/0</output>' in (HERE/'comparador.html').read_text()
contributions=next(p for p in data['initialProposals'] if p['id']=='intro-opening-009')
contributions_block=blocks[contributions['blockId']]
assert 'reviewFlag' not in contributions_block and 'reviewScope' not in contributions_block
assert contributions['status']=='accepted'
assert 'We evaluate AutoCUSUM across different scoring models and datasets in a single-incident monitoring setting, assessing false alarms before incident onset and detection and coherent alarm signaling during the episode.' in contributions['proposedLatex']
assert 'supervisor-excerpt' not in contributions['proposedHtml']
scope_block=preview.blocks['proposed-'+contributions['blockId']]
assert 'approved' in scope_block['class'].split()
assert not {'supervisor-review','supervisor-inline'} & set(scope_block['class'].split())
assert sum('supervisor-review' in preview.blocks[id]['class'].split()
           for id in preview.order if id.startswith('proposed-'))==0
intrusion=proposals_by_block['sections-4_experimental_setup-013']
assert intrusion['status']=='accepted'
assert 'Our evaluation focuses on this detection-to-intervention stage through individual normal-to-incident transitions, leaving post-incident recovery and rearming outside its scope.' in intrusion['proposedLatex']
assert 'reviewFlag' not in blocks[intrusion['blockId']]
assert 'supervisor-excerpt' not in intrusion['proposedHtml']
intrusion_classes=set(preview.blocks['proposed-'+intrusion['blockId']]['class'].split())
assert 'approved' in intrusion_classes
assert not {'supervisor-review','supervisor-inline'} & intrusion_classes

ucr=proposals_by_block['sections-4_experimental_setup-011']
assert ucr['status']=='accepted' and ucr['proposedHtml'].count('<p>')==1
assert '87 series' not in ucr['proposedLatex'] and 'ROC-AUC' not in ucr['proposedLatex']
shared_screening=proposals_by_block['sections-4_experimental_setup-007']
eligibility=proposals_by_block['experimental-scorer-eligibility']
assert 'reviewFlag' not in blocks[shared_screening['blockId']]
assert 'ROC-AUC is reported descriptively' in shared_screening['proposedLatex']
assert all(term in eligibility['proposedLatex'] for term in ('test labels','1,500','three training seeds','0.70',r'25\%','0.60','same retained score streams'))
block_order=list(blocks)
assert 'experimental-datasets-screening-introduction' not in blocks
assert block_order.index(shared_screening['blockId']) < block_order.index('sections-4_experimental_setup-008')
assert shared_screening['proposedHtml'].count('<p>')==1
assert block_order.index('sections-4_experimental_setup-021') < block_order.index('experimental-scorer-eligibility') < block_order.index('sections-4_experimental_setup-022')
ucr_markup=ucr['proposedHtml']
representation=re.search(r'<span class="provisional-excerpt"[^>]*>(.*?)</span>',ucr_markup,re.S)[1]
assert representation==('We represent each observation by a trailing window of 64 values, making local temporal structure explicit to the upstream scorers. '
    'A test row is labeled anomalous whenever its input window contains at least one annotated anomalous value. '
    'We choose this length as a compromise between score discrimination and input dimensionality, motivated by the limited additional average gains observed with longer windows in preliminary comparisons (see supplementary material).')
assert blocks[ucr['blockId']]['reviewFlag']=='provisional' and blocks[ucr['blockId']]['reviewScope']=='inline'
ucr_classes=set(preview.blocks['proposed-'+ucr['blockId']]['class'].split())
assert 'approved' in ucr_classes and not {'supervisor-review','provisional'} & ucr_classes
assert ucr_markup.endswith(representation+'</span></p>')
assert r'20\%' not in ucr['proposedLatex']
wustl=proposals_by_block['sections-4_experimental_setup-014']
assert r'20\%' not in wustl['proposedLatex']
assert wustl['proposedLatex'].endswith('forms the training and calibration pool.')
assert 'The UCR Time Series Anomaly Archive contains 250 univariate series' in ucr_markup
assert '<span class="supervisor-excerpt"' not in (HERE/'comparador.html').read_text()
assert '.provisional-excerpt{background:#2d263c' in (HERE/'styles.css').read_text()

assert '<script src="supervisor-nav.js"' not in (HERE/'comparador.html').read_text()
reference_text=preview.blocks['proposed-sections-3_methodology-060']['text']
assert 'over 𝒟, so that the sums used to select the reference pairs combine comparable quantities.' in reference_text
assert 'for each rescaled objective J\u0303_i' in reference_text
assert 'widetilde' not in reference_text
for block in data['blocks']:
    proposal=proposals_by_block.get(block['id'],{})
    expected=proposal.get('proposedHtml',block.get('proposedHtml',block['html']))
    visible=preview.blocks['proposed-'+block['id']]['text']
    assert visible==standalone_module.TextContent(expected).text, 'Visible proposal differs from its source: '+block['id']
for key in data['bibliography']['removed']:
    block=references[key]
    left=preview.blocks['original-'+block['id']];right=preview.blocks['proposed-'+block['id']]
    assert 'removed' in left['class'].split() and 'approved' not in left['class'].split()
    assert left['text']==standalone_module.TextContent(block['html']).text
    assert not right['text']
proposed_visible=[]
for block_id in preview.order:
    if block_id.startswith('proposed-') and blocks[block_id[len('proposed-'):]]['kind']=='reference':
        text=preview.blocks[block_id]['text']
        if text:proposed_visible.append(int(re.match(r'\[(\d+)\]',text)[1]))
assert proposed_visible==list(numbers.values())
for proposal in data['initialProposals']:
    if not proposal['proposedHtml'].strip():
        assert 'removed' in preview.blocks['original-'+proposal['blockId']]['class'].split()
assert '.paper-block.removed.original{background:' in (HERE/'styles.css').read_text()
assert '<span class="legend-removed">Eliminado</span>' in (HERE/'comparador.html').read_text()
print('Bibliography: all cited works retained, consecutive appearance order, original preserved and deletions red: passed')



# Display equations must be typeset, including the formulas nested in lists.
for block in data['blocks']:
    for field in ('html','proposedHtml'):
        if field in block:
            markup=block[field]
            assert markup.count('data-latex=')==markup.count('class="katex-display"')
            if block['kind']=='equation' and markup.strip():
                assert '<math ' in markup and '<annotation encoding="application/x-tex">' in markup
for proposal in data['initialProposals']:
    markup=proposal['proposedHtml']
    assert markup.count('data-latex=')==markup.count('class="katex-display"')
inverse=next(proposal for proposal in data['initialProposals']
             if proposal['id']=='methodology-search-space-lower-bound-inverse-001')
assert r't=1,\ldots,T.' in unescape(re.search(
    r'<annotation encoding="application/x-tex">(.*?)</annotation>',inverse['proposedHtml'],re.S)[1])
for token in ('<mfrac>','<mtable','data:font/woff2;base64,'):
    assert token in (HERE/'comparador.html').read_text()
assert 'katex-error' not in (HERE/'comparador.html').read_text()
assert 'url(fonts/' not in (HERE/'comparador.html').read_text()
assert 'src="https://' not in (HERE/'comparador.html').read_text()
assert (HERE/'vendor/katex/LICENSE').exists()
print('Display math: typeset equations, alignments, fractions, and offline fonts: passed')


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
const navigation=require('./supervisor-nav.js');
let flagged=['first','second','third'];
const jumps=[];
function button(){return {disabled:false,addEventListener(name,fn){assert.equal(name,'click');this.click=fn;}};}
const controls={previous:button(),next:button(),position:{textContent:'',attrs:{},setAttribute(k,v){this.attrs[k]=v;}}};
const pane={querySelectorAll(selector){assert.equal(selector,'.paper-block.supervisor-review');return flagged.map(id=>({dataset:{block:id}}));}};
const controller=navigation.mount(controls,pane,id=>jumps.push(id));
assert.equal(controls.position.textContent,'PC: —/3');assert.equal(controls.next.disabled,false);
for(let i=0;i<4;i++)controls.next.click();
assert.deepEqual(jumps,['first','second','third','first']);
assert.equal(controls.position.textContent,'PC: 1/3');
controls.previous.click();assert.equal(jumps.at(-1),'third');assert.equal(controls.position.textContent,'PC: 3/3');
controls.previous.click();assert.equal(jumps.at(-1),'second');assert.equal(controls.position.textContent,'PC: 2/3');
assert.match(controls.position.attrs['aria-label'],/Punto 2 de 3/);
flagged=['third'];controls.previous.click();controls.next.click();
assert.deepEqual(jumps.slice(-2),['third','third']);assert.equal(controls.position.textContent,'PC: 1/1');
flagged=[];controller.refresh();
assert.equal(controls.previous.disabled,true);assert.equal(controls.next.disabled,true);
assert.equal(controls.position.textContent,'PC: 0/0');
const jumpCount=jumps.length;controls.previous.click();controls.next.click();assert.equal(jumps.length,jumpCount);
flagged=['new','last'];controls.previous.click();
assert.equal(controls.previous.disabled,false);assert.equal(jumps.at(-1),'last');assert.equal(controls.position.textContent,'PC: 2/2');
// With no visible mark, navigate relative to the reader instead of requiring
// an existing selection. Fresh controls exercise both arrows from the dash.
for(const direction of ['next','previous'])for(const center of [-100,150,500]) {
 const buttons={previous:button(),next:button(),position:{textContent:'',setAttribute(){}}};
 const positions=[0,100,200];
 const geometryPane={getBoundingClientRect(){return {top:center-10,bottom:center+10};},
   querySelectorAll(){return positions.map((top,i)=>({dataset:{block:'mark'+i},querySelector(){return null;},getBoundingClientRect(){return {top,bottom:top+1};}}));}};
 const visits=[];navigation.mount(buttons,geometryPane,id=>visits.push(id));
 assert.equal(buttons.position.textContent,'PC: —/3');assert.equal(buttons[direction].disabled,false);
 buttons[direction].click();
 const expected=direction==='next'?(center<0?'mark0':center<200?'mark2':'mark0'):(center<0?'mark2':center<200?'mark1':'mark2');
 assert.equal(visits[0],expected);
 assert.match(buttons.position.textContent,/^PC: [1-3]\/3$/);
}
console.log('Supervisor navigation: previous/next from dash and selected index, relative position, both wraps, changed flags and empty list passed');
'''
subprocess.run(['node','-e',js],cwd=HERE,check=True)
subprocess.run(['node','test_reading_position.js'],cwd=HERE,check=True)
assert (HERE/'reading-position.js').read_text() in (HERE/'comparador.html').read_text()
assert '<script src="reading-position.js" defer></script>' in (HERE/'index.html').read_text()

spec=importlib.util.spec_from_file_location('review_server',HERE/'server.py')
server_module=importlib.util.module_from_spec(spec);spec.loader.exec_module(server_module)
with tempfile.TemporaryDirectory(prefix='autocusum_review_test_') as directory:
    directory=Path(directory)
    for name in ('review-data.json','index.html','app.js','review-model.js','supervisor-nav.js','reading-position.js','review-data.js','styles.css'):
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
        with urllib.request.urlopen(urllib.request.Request(base+preview,headers={'Accept-Encoding':'br, gzip'})) as response:
            encoded=response.read()
            assert response.headers['Content-Encoding']=='gzip'
            assert response.headers['Vary']=='Accept-Encoding'
            assert int(response.headers['Content-Length'])==len(encoded)
            assert gzip.decompress(encoded)==standalone.read_bytes()
        with urllib.request.urlopen(urllib.request.Request(base+preview,headers={'Accept-Encoding':'gzip;q=0'})) as response:
            assert 'Content-Encoding' not in response.headers
            assert response.read()==standalone.read_bytes()
        # A reader refreshing during publication must receive either complete
        # revision, never an empty file or a cut-off proposed column.
        versions=['<html><body>'+letter*1_000_000+'</body></html>' for letter in ('A','B')]
        allowed={version.encode() for version in versions}
        standalone_module.publish_html(standalone,versions[0])
        start=threading.Event()
        def publish_versions():
            start.wait()
            for number in range(12):standalone_module.publish_html(standalone,versions[number%2])
        def refresh_during_publish(_):
            start.wait()
            for number in range(8):
                with urllib.request.urlopen(base+preview) as response:
                    body=response.read()
                    assert body in allowed
                    assert len(body)==int(response.headers['Content-Length'])
                    assert hashlib.sha256(body).hexdigest()==response.headers['X-Paper-Review-SHA256']
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs=[pool.submit(publish_versions)]+[pool.submit(refresh_during_publish,i) for i in range(3)]
            start.set()
            for job in jobs:job.result()
        assert not list(directory.glob('.comparador-*.tmp'))
        assert request('/private.txt')[0]==404
        assert request('/api/review',{'proposals':[]})[0]==501
        assert not (directory/'review-state.json').exists()
    finally:
        server.shutdown();server.server_close();thread.join()
print('Standalone preview: complete concurrent updates, gzip, canonical URL, uncached file, HEAD and read-only scope passed')
