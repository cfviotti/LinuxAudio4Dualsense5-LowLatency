"""Nonexclusive Steam coexistence observations; synthetic tests only so far.

No CLI, no authorization to start a physical trial. Internal PID/FD information
is returned to the caller in memory only and must never be persisted or logged.
"""
import os
from pathlib import Path
import stat
import threading

LIMITS=('Observational and nonexclusive: matching Steam descriptor is not proof of writes or of absence of other writes. '
        'Kernel writers, inaccessible/hidden processes, races, FD reuse and controller state remain unknown.')

def identity(pid):
    """Metadata token; PID alone is insufficient against process reuse."""
    raw=(pid/'stat').read_text()
    end=raw.rfind(')')
    if end<0: raise ValueError('invalid process stat')
    fields=raw[end+1:].split()
    start=int(fields[19])  # field 22; field 3 is index zero after comm.
    exe=(pid/'exe').stat()
    comm=(pid/'comm').read_text().strip().casefold()
    if start<=0 or not comm: raise ValueError('invalid process identity')
    return {'pid':int(pid.name),'start':start,'exe_dev':exe.st_dev,'exe_ino':exe.st_ino,'comm':comm}

def capture(device,proc=Path('/proc')):
    """Collect visible matching FDs and unknown process count, no report reads."""
    try:
        dev=Path(device).stat()
        if not stat.S_ISCHR(dev.st_mode): return {'status':'unknown'}
        pids=[p for p in proc.iterdir() if p.name.isdecimal()]
    except OSError: return {'status':'unknown'}
    holders=[]; unseen=set(); unstable_matching=False
    for pid in pids:
        try: fds=list((pid/'fd').iterdir())
        except FileNotFoundError: continue
        except OSError: unseen.add(pid.name);continue
        for fd in fds:
            matched=False
            try:
                info=fd.stat()
                if not stat.S_ISCHR(info.st_mode) or info.st_rdev!=dev.st_rdev: continue
                matched=True
                token=identity(pid)
                def descriptor_flags():
                    rows=(pid/'fdinfo'/fd.name).read_text().splitlines()
                    flags=[r.split(':',1)[1].strip() for r in rows if r.startswith('flags:')]
                    if len(flags)!=1: raise ValueError('missing descriptor flags')
                    return int(flags[0],8)
                bits=descriptor_flags()
                second=fd.stat(); token2=identity(pid); bits2=descriptor_flags()
                if (info.st_dev,info.st_ino,info.st_mode,info.st_rdev)!=(second.st_dev,second.st_ino,second.st_mode,second.st_rdev) or token!=token2 or bits!=bits2:
                    raise ValueError('descriptor or process changed during observation')
                if bits & getattr(os,'O_PATH',0): raise ValueError('O_PATH is not a normal handle')
                token.update(fd=int(fd.name),access=bits & os.O_ACCMODE)
                holders.append(token)
            except FileNotFoundError:
                if matched: unstable_matching=True
            except (OSError,ValueError,IndexError):
                if matched: unstable_matching=True
                else: unseen.add(pid.name)
    return {'status':'observed','holders':holders,'uninspectable_processes':len(unseen),
            'unstable_matching_fd':unstable_matching}

def evaluate(observation,expected_steam,expected_own=None):
    """Compare only with separately established process+FD tokens.

    expected_own, when present, must be established by a trusted supervisor
    for its still-running child; it is not currently wired into live capture.
    """
    def valid(token):
        return (isinstance(token,dict) and set(token)=={'pid','start','exe_dev','exe_ino','comm','fd','access'}
                and all(type(token[k]) is int and token[k]>=0 for k in ('pid','start','exe_dev','exe_ino','fd','access'))
                and token['pid']>0 and token['start']>0 and token['exe_ino']>0
                and isinstance(token['comm'],str) and bool(token['comm']))
    failure={'allow_observation':False,'status':'unknown_or_changed','limits':LIMITS}
    if not valid(expected_steam) or expected_steam['comm'] not in ('steam','steamwebhelper') or expected_steam['access']!=os.O_RDWR:
        return failure
    if expected_own is not None and (not valid(expected_own) or expected_own==expected_steam): return failure
    if not isinstance(observation,dict) or observation.get('status')!='observed': return failure
    holders=observation.get('holders'); unseen=observation.get('uninspectable_processes')
    if observation.get('unstable_matching_fd') is not False:
        return failure
    if not isinstance(holders,list) or not all(valid(h) for h in holders) or type(unseen) is not int or unseen<0:
        return failure
    expected=[expected_steam]+([expected_own] if expected_own is not None else [])
    # Exact list multiplicity: no additional matching FD, including O_RDONLY.
    if len(holders)!=len(expected) or any(holders.count(h)!=1 for h in expected): return failure
    return {'allow_observation':True,'status':'nonexclusive_steam_observed',
            'visible_matching_fds':len(holders),'uninspectable_processes':unseen,
            'own_candidate_present':expected_own is not None,'limits':LIMITS}

def bounded_call(function,timeout=2):
    """Bound waiting; an underlying timed-out daemon thread may continue."""
    values=[]
    def invoke():
        try: values.append((True,function()))
        except Exception: values.append((False,None))
    try:
        worker=threading.Thread(target=invoke,daemon=True)
        worker.start();worker.join(timeout=timeout)
    except Exception:
        return False,None
    return (False,None) if worker.is_alive() or not values else values[0]

def monitor(collect,expected_steam,expected_own,stop_event,cancel,stop_owned,interval=.2,operation_timeout=2):
    """On a sampled loss/change, request cancellation and stop only owned work."""
    while not stop_event.wait(interval):
        okay,observation=bounded_call(collect,operation_timeout)
        try: decision=evaluate(observation,expected_steam,expected_own) if okay else {'allow_observation':False}
        except Exception: decision={'allow_observation':False}
        if not decision.get('allow_observation'):
            cancel.set()
            stopped,ack=bounded_call(stop_owned,operation_timeout)
            if not stopped or ack is not True: return 'owned_stop_unverified'
            return 'observed_change_or_unknown'
    return 'stopped'
