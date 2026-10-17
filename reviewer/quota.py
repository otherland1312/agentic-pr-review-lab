"""Quota reading from stored transcripts (VALREC-DECISION F8; read only, no model call, no network).
The Claude CLI writes `rate_limit_event` lines into every transcript: seven_day utilization (W), five_hour utilization (H),
status and resetsAt. This script reads the newest event, or the first and last event in a time window.
    python3 quota.py            -> W, H, status, resets (newest event in transcripts/)
    python3 quota.py --json     -> the same as JSON"""
import glob, json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)) + '/'
TDIR = HERE + 'transcripts/'


def events(path):
    out = []
    try:
        for l in open(path, errors='replace'):
            if '"rate_limit_event"' not in l:
                continue
            try:
                e = json.loads(l)
            except Exception:
                continue
            r = e.get('rate_limit_info') or {}
            w = r.get('unifiedWindows') or {}
            out.append({'status': r.get('status'), 'W': (w.get('seven_day') or {}).get('utilization'),
                        'H': (w.get('five_hour') or {}).get('utilization'), 'H_resetsAt': (w.get('five_hour') or {}).get('resetsAt'),
                        'W_resetsAt': (w.get('seven_day') or {}).get('resetsAt'), 'file': os.path.basename(path)})
    except OSError:
        pass
    return out


def files(t0=None, t1=None, tdir=TDIR):
    fs = [(os.path.getmtime(f), f) for f in glob.glob(tdir + '*.jsonl')]
    return [f for m, f in sorted(fs) if (t0 is None or m >= t0) and (t1 is None or m <= t1 + 5)]


def newest(tdir=TDIR):
    for f in reversed(files(tdir=tdir)):
        ev = events(f)
        if ev:
            return {**ev[-1], 'mtime': os.path.getmtime(f)}
    return None


def window(t0, t1, tdir=TDIR):
    """First and last rate_limit_event of transcripts written in [t0, t1]; any status other than 'allowed'."""
    ev = [e for f in files(t0, t1, tdir) for e in events(f)]
    if not ev:
        return None
    return {'first': ev[0], 'last': ev[-1], 'n': len(ev), 'not_allowed': sum(e['status'] != 'allowed' for e in ev)}


if __name__ == '__main__':
    n = newest()
    if '--json' in sys.argv:
        print(json.dumps(n))
    elif not n:
        print('no rate_limit_event found')
    else:
        f = lambda t: time.strftime('%a %d %b %H:%M', time.localtime(t)) if t else '?'
        print(f"W {n['W']:.2f}  H {n['H']:.2f}  status {n['status']}  5h reset {f(n['H_resetsAt'])}  week reset {f(n['W_resetsAt'])}  "
              f"(from {n['file']}, written {f(n['mtime'])})")
