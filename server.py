#!/usr/bin/env python3
"""Badger Traceability Tool - local HTTP server (stdlib only + optional requests)."""
import json, os, re, sys, threading, webbrowser
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

try:
    import requests as _req
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
CFG_FILE  = os.path.join(BASE_DIR, 'config.json')
HTML_FILE = os.path.join(BASE_DIR, 'index.html')
PORT      = 7788

DEFAULTS = {
    "sys_path":     r"c:\barcelonSpecSVN\BARCELONA_REQVIEW\trunk\Specification\documents",
    "proj_cfg":     r"c:\tool_prep\tracematrix\Configuration\projects.json",
    "tc_path":      r"c:\tool_prep\sbs-xil-tests\testcases",
    "project_code": "project3",
    "jira_url":     "",
    "jira_email":   "",
    "jira_token":   "",
    "jira_project": "REQBARSW",
    "jira_jql":     "",
    "zephyr_token": "",
    "zephyr_cycle": ""
}

# ── Config ────────────────────────────────────────────────────
def get_cfg():
    cfg = DEFAULTS.copy()
    if os.path.exists(CFG_FILE):
        try:
            with open(CFG_FILE, encoding='utf-8') as f:
                saved = json.load(f)
            key_map = {
                'sys-path':'sys_path','proj-path':'proj_cfg','tc-path':'tc_path',
                'jira-url':'jira_url','jira-email':'jira_email',
                'jira-token':'jira_token','jira-project':'jira_project',
                'jira-jql':'jira_jql','zephyr-token':'zephyr_token',
                'zephyr-cycle':'zephyr_cycle'
            }
            for k, v in saved.items():
                mapped = key_map.get(k, k)
                if mapped in cfg and v:
                    cfg[mapped] = v
        except Exception:
            pass
    return cfg

def save_cfg(data):
    with open(CFG_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)

# ── Helpers ───────────────────────────────────────────────────
_html_re = re.compile(r'<[^>]+>')

def strip_html(s):
    return _html_re.sub('', s or '').strip()

# ── SYS requirements ──────────────────────────────────────────
def _flatten(items, doc_id, proj_code, parent_hdg='', depth=0):
    out = []
    for item in items:
        pval = item.get(proj_code, 'n/a')
        hdg  = item.get('heading', '')
        txt  = item.get('text', '')
        kids = item.get('children', [])

        if pval != 'n/a':
            out.append({
                'id':              f"{doc_id}-{item['id']}",
                'raw_id':          item['id'],
                'doc_id':          doc_id,
                'heading':         hdg,
                'text':            strip_html(txt),
                'status':          item.get('status', ''),
                'safety_wp':       item.get('safetyWP', ''),
                'project_release': pval,
                'parent_heading':  parent_hdg,
                'depth':           depth,
            })

        if kids:
            out.extend(_flatten(kids, doc_id, proj_code, hdg or parent_hdg, depth + 1))
    return out

def load_sys_reqs():
    cfg       = get_cfg()
    sys_path  = cfg['sys_path']
    proj_code = cfg['project_code']

    scan_files = []
    try:
        with open(cfg['proj_cfg'], encoding='utf-8') as f:
            pcfg = json.load(f)
        for comp_data in pcfg.values():
            if not isinstance(comp_data, dict):
                continue
            for p in comp_data.get('Project', []):
                if p.get('Code') == proj_code:
                    sr = comp_data.get('SystemRequirements', [])
                    scan_files = [sr] if isinstance(sr, str) else list(sr)
                    break
            if scan_files:
                break
    except Exception as e:
        return {'requirements': [], 'errors': [str(e)], 'files': []}

    reqs, errors = [], []
    for fname in scan_files:
        fpath = os.path.join(sys_path, fname)
        if not os.path.exists(fpath):
            errors.append(f"Not found: {fpath}")
            continue
        try:
            with open(fpath, encoding='utf-8') as f:
                raw = json.load(f)
            doc_id = raw.get('id', fname.replace('.json', ''))
            reqs.extend(_flatten(raw.get('data', []), doc_id, proj_code))
        except Exception as e:
            errors.append(f"{fname}: {e}")

    return {'requirements': reqs, 'errors': errors, 'files': scan_files}

# ── Test cases ────────────────────────────────────────────────
BADGER_LABELS = {'ALL', 'BADGER', 'BADGER_CERTIFICATION', 'BADGER_SAFETY', 'BADGER_PARAM'}
_DOCSTR = re.compile(r'^"""(.*?)"""', re.DOTALL)
_REQS   = re.compile(r'Requirements?:\s*(.+?)(?=\n[A-Z][a-z]|\Z)', re.DOTALL | re.IGNORECASE)
_LABELS = re.compile(r'Labels?:\s*(.+?)(?=\n[A-Z][a-z]|\Z)', re.DOTALL | re.IGNORECASE)
_TYPE   = re.compile(r'Type:\s*(.+)', re.IGNORECASE)

def parse_tcs():
    cfg     = get_cfg()
    tc_root = cfg['tc_path']
    if not os.path.isdir(tc_root):
        return {'test_cases': [], 'errors': [f"TC path not found: {tc_root}"]}

    results, errors = [], []
    for root, dirs, files in os.walk(tc_root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(('_', '.')))
        for fname in sorted(files):
            if not fname.endswith('.py') or fname.startswith('_'):
                continue
            fpath = os.path.join(root, fname)
            try:
                with open(fpath, encoding='utf-8', errors='replace') as f:
                    src = f.read(6000)

                m = _DOCSTR.match(src)
                if not m:
                    continue
                doc = m.group(1)
                tc_id = fname[:-3]
                title = doc.strip().split('\n')[0].strip()

                req_ids, labels, tc_type = [], [], ''

                rm = _REQS.search(doc)
                if rm:
                    raw_r = rm.group(1).replace('\n', ' ').replace(',', ' ')
                    req_ids = [x.strip() for x in raw_r.split() if '-' in x and len(x) > 3]

                lm = _LABELS.search(doc)
                if lm:
                    labels = [x.strip() for x in lm.group(1).split(',') if x.strip()]

                tm = _TYPE.search(doc)
                if tm:
                    tc_type = tm.group(1).strip()

                lset      = {l.upper() for l in labels}
                is_badger = bool(lset & BADGER_LABELS)

                # SYS ids have underscore in the prefix part (e.g. SBS_Sys-188)
                # SW/JIRA ids are ALL_CAPS no underscore (e.g. REQBARSW-270)
                sys_ids = [r for r in req_ids if '_' in r.split('-')[0]]
                sw_ids  = [r for r in req_ids if '_' not in r.split('-')[0]]

                results.append({
                    'id':          tc_id,
                    'title':       title,
                    'type':        tc_type,
                    'labels':      labels,
                    'is_badger':   is_badger,
                    'req_ids':     req_ids,
                    'sys_req_ids': sys_ids,
                    'sw_req_ids':  sw_ids,
                    'category':    os.path.relpath(root, tc_root),
                })
            except Exception as e:
                errors.append(f"{fname}: {e}")

    return {'test_cases': results, 'errors': errors}

# ── JIRA ──────────────────────────────────────────────────────
_RV_TEXT = re.compile(r'#([A-Za-z0-9_]+-\d+)')   # extract SYS ID from ReqView link

def _jira_base_url(raw):
    """Strip any path from saved URL — keep only scheme+host."""
    from urllib.parse import urlparse
    p = urlparse(raw)
    return f"{p.scheme}://{p.netloc}"

def _parse_rv_link(field):
    """Extract SYS req ID from customfield_10737.
    Board API returns a plain string; individual issue API returns ADF dict.
    """
    if not field:
        return ''
    # Plain string from board API: 'reqview:open?projectId=BARSys#SBS_Sys-2107'
    if isinstance(field, str):
        m = _RV_TEXT.search(field)
        return m.group(1) if m else ''
    # ADF dict from individual issue API
    if isinstance(field, dict):
        for block in field.get('content', []):
            for item in block.get('content', []):
                txt = item.get('text', '')
                m = _RV_TEXT.search(txt)
                if m:
                    return m.group(1)
    return ''

def _parse_req_set(field):
    """Extract human-readable Requirement Set value."""
    if not field or not isinstance(field, dict):
        return ''
    val = field.get('value', '')
    child = field.get('child') or {}
    if child.get('value'):
        val += ' › ' + child['value']
    return val

def fetch_jira():
    cfg   = get_cfg()
    raw_url = cfg.get('jira_url', '').strip()
    email   = cfg.get('jira_email', '').strip()
    token   = cfg.get('jira_token', '').strip()
    proj    = cfg.get('jira_project', 'REQBARSW').strip()

    if not (raw_url and email and token):
        return {'requirements': [], 'error': 'JIRA not configured — open Settings'}

    base = _jira_base_url(raw_url)

    # Use stdlib urllib — no external dependency needed
    import urllib.request, urllib.parse, base64 as _b64
    creds = _b64.b64encode(f"{email}:{token}".encode()).decode()
    hdrs  = {"Authorization": f"Basic {creds}", "Accept": "application/json"}

    def api_get(path, params=None):
        url = base + path
        if params:
            url += '?' + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())

    FIELDS = ('summary,status,issuetype,fixVersions,labels,'
              'customfield_10737,'   # ReqView Link → SYS req ID
              'customfield_10779')   # Requirement Set

    # Find the kanban/scrum board for this project
    try:
        boards = api_get('/rest/agile/1.0/board',
                         {'projectKeyOrId': proj, 'maxResults': 10})
        board_list = boards.get('values', [])
        if not board_list:
            return {'requirements': [], 'error': f'No board found for project {proj}'}
        board_id = board_list[0]['id']
    except Exception as e:
        return {'requirements': [], 'error': f'Board lookup failed: {e}'}

    # Paginate all issues from the board
    issues, start, page = [], 0, 50
    errors = []
    try:
        while True:
            data  = api_get(f'/rest/agile/1.0/board/{board_id}/issue',
                            {'startAt': start, 'maxResults': page, 'fields': FIELDS})
            batch = data.get('issues', [])
            total = data.get('total', 0)
            for iss in batch:
                fld = iss.get('fields') or {}
                issues.append({
                    'id':        iss['key'],
                    'summary':   fld.get('summary') or '',
                    'status':    (fld.get('status') or {}).get('name', ''),
                    'type':      (fld.get('issuetype') or {}).get('name', ''),
                    'sys_ref':   _parse_rv_link(fld.get('customfield_10737')),
                    'req_set':   _parse_req_set(fld.get('customfield_10779')),
                    'versions':  [v['name'] for v in (fld.get('fixVersions') or [])],
                    'labels':    fld.get('labels') or [],
                    'jira_url':  f"{base}/browse/{iss['key']}",
                })
            start += len(batch)
            if start >= total or not batch:
                break
    except Exception as e:
        errors.append(str(e))

    return {'requirements': issues, 'total': len(issues),
            'board_id': board_id, 'errors': errors}

# ── HTTP Handler ──────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path
        routes = {
            '/api/sys-reqs':   load_sys_reqs,
            '/api/test-cases': parse_tcs,
            '/api/jira-reqs':  fetch_jira,
            '/api/config':     get_cfg,
        }
        if path in ('/', '/index.html'):
            self._serve_file(HTML_FILE, 'text/html; charset=utf-8')
        elif path in routes:
            self._json(routes[path]())
        else:
            self.send_error(404)

    def do_POST(self):
        if urlparse(self.path).path == '/api/config':
            n = int(self.headers.get('Content-Length', 0))
            save_cfg(json.loads(self.rfile.read(n)))
            self._json({'ok': True})
        else:
            self.send_error(404)

    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def _json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', len(body))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _serve_file(self, path, ctype):
        try:
            with open(path, 'rb') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', len(data))
            self.end_headers()
            self.wfile.write(data)
        except FileNotFoundError:
            self.send_error(404)

# ── Main ──────────────────────────────────────────────────────
def main():
    srv = HTTPServer(('127.0.0.1', PORT), Handler)

    def _open():
        import time; time.sleep(1.0)
        webbrowser.open(f'http://127.0.0.1:{PORT}')

    threading.Thread(target=_open, daemon=True).start()
    print(f"\n  Badger Traceability Tool")
    print(f"  http://127.0.0.1:{PORT}")
    print(f"  Press Ctrl+C to stop\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")

if __name__ == '__main__':
    main()
