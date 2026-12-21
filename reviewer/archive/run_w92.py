"""Run a frozen driver with the weekly-limit stop line at W 0.92 instead of 0.78 (owner decision, 29 Oct 2026).
The frozen files do not change; the stop line changes in memory only.
    python3 run_w92.py attr  [args]   -> attr-judge/newset3_attr.py
    python3 run_w92.py l3v3  [args]   -> mas-exec/l3v3.py
    python3 run_w92.py v3run [args]   -> mas-exec/fresh_run_v3.py (l3.3 go/no-go and paired run)"""
import os, runpy, sys
W = 0.92
V3 = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + '/'
kind, args = sys.argv[1], sys.argv[2:]
if kind == 'attr':
    path = V3 + 'attr-judge/newset3_attr.py'
    old = 'W_STOP, H_STOP = 0.78, 0.55'
    src = open(path).read()
    assert src.count(old) == 1
    os.chdir(os.path.dirname(path)); sys.path.insert(0, os.path.dirname(path)); sys.argv = [path] + args
    exec(compile(src.replace(old, f'W_STOP, H_STOP = {W}, 0.55'), path, 'exec'), {'__name__': '__main__', '__file__': path})
elif kind == 'l3v3':
    d = V3 + 'mas-exec'
    os.chdir(d); sys.path.insert(0, d); sys.argv = [d + '/l3v3.py'] + args
    import l3_run
    assert l3_run.W_STOP == 0.78
    l3_run.W_STOP = W
    runpy.run_path(d + '/l3v3.py', run_name='__main__')
elif kind == 'v3run':
    d = V3 + 'mas-exec'
    path = d + '/fresh_run_v3.py'
    old = 'W_STOP = 0.78 '
    src = open(path).read()
    assert src.count(old) == 1
    os.chdir(d); sys.path.insert(0, d); sys.argv = [path] + args
    exec(compile(src.replace(old, f'W_STOP = {W} '), path, 'exec'), {'__name__': '__main__', '__file__': path})
