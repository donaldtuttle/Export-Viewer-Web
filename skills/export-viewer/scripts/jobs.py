"""Run a list of jobs with several workers, inside the computer's free memory, and survive crashes."""
from collections import Counter, deque
import json
import os
from pathlib import Path
import threading

class Rejected(ValueError):
    """The request itself is wrong, so trying again cannot help."""

def strict(text):
    """Read JSON that a person or a job relies on. A name given twice would silently hide one of its values."""
    def once(pairs):
        found = dict(pairs)
        if len(found)<len(pairs):
            names = [k for k,_ in pairs]
            raise ValueError('The JSON gives '+', '.join(sorted({k for k in names if names.count(k)>1}))+' twice in one place')
        return found
    return json.loads(text,object_pairs_hook=once)

def read_log(path):
    """Yield the entries of a log with one JSON object per line. Skip lines that a crash cut short or damaged."""
    for line in path.read_bytes().split(b'\n'):
        try:
            entry = strict(line.decode('utf-8'))
        except ValueError:
            continue
        if isinstance(entry,dict):
            yield entry

def hidden(path):
    """Return an unused hidden name beside a file, for the time it is being written. Someone else's file is never taken."""
    path, n = Path(path), 0
    free = path.with_name('.'+path.name)
    while os.path.lexists(free):
        n += 1
        free = path.with_name(f'.{path.stem}-{n}{path.suffix}')
    return free

def put(path, data):
    """Replace a file in one step, so a stop never leaves half of it."""
    part = hidden(path)
    with part.open('xb') as f:
        f.write(data.encode() if isinstance(data,str) else data)
    part.replace(path)

def loops(seconds, clip, include_end=False):
    """True if this much of a clip ends where it began: any whole number of passes without the extra end pose."""
    passes = round(seconds/clip) if clip else 0
    return passes>0 and abs(seconds-passes*clip)<1e-6*seconds and not include_end

def sample_times(count, fps, seconds, clip=0, include_end=False):
    """Return the time in the clips that each frame of a sequence shows. Rendering and every check share this rule.

    An included end pose lies just before the clip length, because a looping clip is back at its first pose there.
    """
    end = clip*(1-1e-6) if clip and seconds==clip else seconds
    return [end if include_end and i==count-1 else i/fps for i in range(count)]

def memory():
    """Return (free, total) bytes, or None without psutil."""
    try:
        import psutil
    except ImportError:
        return None
    m = psutil.virtual_memory()
    return m.available, m.total

def worker_limit(text):
    """Turn --workers into the most that may run. Free memory can keep the real number lower."""
    if text=='auto':
        return min(4,os.cpu_count() or 1) if memory() else 1
    if not str(text).isdigit() or not 1<=int(text)<=64:
        raise ValueError('Use --workers auto or a number from 1 to 64')
    return int(text)

def run_jobs(jobs, session, limit=1, attempts=3, all_or_nothing=True, say=lambda text: None):
    """Do every job. Return {job: reason} for those that failed each attempt.

    session() is a context manager that yields a function for one job, for example an open page.
    One session starts alone. Its first job shows how much memory a session takes, and another
    starts only while that much is free. A crashed session gives its job back and is not
    replaced while others run, so a computer that is short of memory slows down and finishes.
    """
    todo, tries, failed, change = deque(jobs), Counter(), {}, threading.Condition()
    now = dict(running=0,started=0,proven=0,limit=limit,streak=0,stop=None)

    def take():
        with change:
            return todo.popleft() if todo and not now['stop'] else None

    def work():
        proven, job = False, None
        while True:
            closing = False
            try:
                with session() as do:
                    while True:
                        job = take()
                        if job is None:
                            closing = True
                            break
                        do(job)
                        with change:
                            now['proven'] += not proven
                            now['streak'], proven, job = 0, True, None
                            change.notify_all()
            except Exception as exc:   # anything a browser, driver or disk can throw
                with change:
                    if not closing:
                        now['streak'] += 1
                        if job is not None:
                            tries[job] += 1
                            if tries[job]<attempts and not isinstance(exc,Rejected):
                                todo.appendleft(job)
                            else:
                                failed[job] = str(exc)
                        if isinstance(exc,Rejected) or now['streak']>=attempts+limit or failed and all_or_nothing:
                            now['stop'] = now['stop'] or exc
                        job = None
                        now['limit'] = max(1,min(now['limit'],now['running']-1))
                        say(f'A worker stopped: {(str(exc).splitlines() or [type(exc).__name__])[0][:200]}')
                    if not closing and not now['stop'] and now['running']==1:
                        continue   # The last worker opens a new session.
            with change:
                now['running'] -= 1
                now['proven'] += not proven   # Never wait for a worker that is gone.
                change.notify_all()
            return

    def start():
        now['running'] += 1
        now['started'] += 1
        threading.Thread(target=work,daemon=True).start()

    first, cost = memory(), 0
    try:
        with change:
            while now['running'] or todo and not now['stop']:
                if not now['running']:
                    start()   # the first worker, or one for a job that came back after the others had left
                change.wait(.5)
                free = memory()
                if free and now['started']==1:
                    cost = max(cost,first[0]-free[0])
                settled = now['proven']>=now['started'] and now['running']<now['limit'] and todo and not now['stop']
                if settled and (not free or free[0]-1.2*cost>.1*free[1]):
                    start()
    except KeyboardInterrupt:
        with change:
            now['stop'] = now['stop'] or KeyboardInterrupt()
            change.wait_for(lambda: not now['running'],60)   # Let each worker finish its job.
        raise
    if now['stop']:
        raise now['stop'] if isinstance(now['stop'],ValueError) else ValueError(str(now['stop']))
    return failed
