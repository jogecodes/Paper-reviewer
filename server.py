#!/usr/bin/env python3
"""Optional local server: saves review decisions, never edits LaTeX files."""
import argparse
import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent


def make_preview_handler(directory):
    """Serve only the canonical standalone viewer, always from the current file."""
    destination=Path(directory).resolve()/'comparador.html'

    class PreviewHandler(BaseHTTPRequestHandler):
        def end_headers(self):
            self.send_header('Cache-Control','no-store, no-cache, must-revalidate, max-age=0')
            super().end_headers()

        def serve_preview(self,head=False):
            if urlparse(self.path).path not in ('/','/papers/paper-review/comparador.html'):
                self.send_error(404);return
            try:
                body=destination.read_bytes()
            except OSError:
                self.send_error(404,'Build comparador.html before opening the preview');return
            self.send_response(200)
            digest=hashlib.sha256(body).hexdigest()
            # Keep the standalone HTML self-contained, but send fewer bytes
            # through remote-editor tunnels when the browser accepts gzip.
            accepts_gzip=False
            for item in self.headers.get('Accept-Encoding','').lower().split(','):
                encoding,*params=item.strip().split(';')
                if encoding!='gzip':continue
                try:
                    quality=next((float(p.strip()[2:]) for p in params if p.strip().startswith('q=')),1.0)
                except ValueError:quality=0
                accepts_gzip=quality>0
            if accepts_gzip:
                body=gzip.compress(body,compresslevel=5,mtime=0)
                self.send_header('Content-Encoding','gzip')
            self.send_header('Vary','Accept-Encoding')
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.send_header('X-Paper-Review-SHA256',digest)
            self.end_headers()
            if not head:self.wfile.write(body)

        def do_GET(self):self.serve_preview()
        def do_HEAD(self):self.serve_preview(head=True)

    return PreviewHandler


def make_handler(directory):
    directory=Path(directory).resolve()
    data=json.loads((directory/'review-data.json').read_text())
    blocks={b['id']:b for b in data['blocks']}
    lock=Lock()

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self,*args,**kwargs): super().__init__(*args,directory=str(directory),**kwargs)

        def send_json(self,value,status=200):
            body=json.dumps(value,ensure_ascii=False).encode()
            self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)))
            self.end_headers();self.wfile.write(body)

        def do_GET(self):
            if urlparse(self.path).path=='/api/review':
                path=directory/'review-state.json'
                with lock:
                    state=json.loads(path.read_text()) if path.exists() else dict(version=1,paperId=data['paperId'],sourceHash=data['sourceHash'],proposals=data['initialProposals'],notes={})
                self.send_json(state);return
            super().do_GET()

        def do_POST(self):
            if urlparse(self.path).path!='/api/review': self.send_json({'error':'Not found'},404);return
            origin=self.headers.get('Origin')
            if origin and urlparse(origin).netloc!=self.headers.get('Host'):
                self.send_json({'error':'Origin mismatch'},403);return
            try:
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=2_000_000:raise ValueError('Invalid body size')
                state=json.loads(self.rfile.read(size))
                if state.get('version')!=1 or state.get('paperId')!=data['paperId'] or state.get('sourceHash')!=data['sourceHash']:
                    raise ValueError('Paper version mismatch')
                proposals=state.get('proposals');notes=state.get('notes',{})
                if not isinstance(proposals,list) or len(proposals)>len(blocks):raise ValueError('Invalid proposals')
                seen=set()
                for p in proposals:
                    b=blocks.get(p.get('blockId'))
                    if not b or p.get('originalHash')!=b['sourceHash'] or p['blockId'] in seen:raise ValueError('Block mismatch')
                    if p.get('status') not in ('pending','accepted','rejected','needs_changes','provisional'):raise ValueError('Invalid decision')
                    if not isinstance(p.get('proposedLatex'),str) or len(p['proposedLatex'])>50000 or not isinstance(p.get('reason'),str):raise ValueError('Invalid proposal text')
                    seen.add(p['blockId'])
                if not isinstance(notes,dict) or any(k not in blocks or not isinstance(v,str) or len(v)>50000 for k,v in notes.items()):raise ValueError('Invalid notes')
                with lock:
                    tmp=directory/'review-state.json.tmp'
                    tmp.write_text(json.dumps(state,indent=2,ensure_ascii=False)+'\n')
                    tmp.replace(directory/'review-state.json')
                self.send_json({'saved':True,'file':'review-state.json'})
            except (ValueError,TypeError,KeyError,AttributeError) as error:
                self.send_json({'error':str(error)},400)

    return Handler


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int)
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--directory',type=Path,default=HERE)
    parser.add_argument('--preview-only',action='store_true',help='Serve only comparador.html at the established preview URL, with caching disabled')
    args=parser.parse_args()
    port=args.port if args.port is not None else (3000 if args.preview_only else 8765)
    handler=make_preview_handler(args.directory) if args.preview_only else make_handler(args.directory)
    server=ThreadingHTTPServer((args.host,port),handler)
    suffix='/papers/paper-review/comparador.html?vscode-livepreview=true' if args.preview_only else ''
    print(f'Paper review: http://{args.host}:{server.server_port}{suffix}',flush=True)
    if not args.preview_only:print(f'Decisiones: {args.directory.resolve() / "review-state.json"}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
