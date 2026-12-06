#!/usr/bin/env python3
"""TEST ONLY. Bounded, non-grabbing Edge event observer with a pipe handshake.

No real-device trial is established by this fixture's synthetic checks alone.
A successful one-pair outcome does not prove which actor caused the key event.
"""
import argparse
import array
import errno
import fcntl
import json
import os
from pathlib import Path
import platform
import selectors
import secrets
import stat
import time

from evdev import _input, ecodes

EV_SYN, EV_KEY = ecodes.EV_SYN, ecodes.EV_KEY
SYN_DROPPED, BTN_MODE, BTN_SOUTH = ecodes.SYN_DROPPED, ecodes.BTN_MODE, ecodes.BTN_SOUTH
# x86_64 Linux _IOW('E', 0xa0, int): selects an evdev *client* clock.
EVIOCSCLOCKID_X86_64 = 0x400445A0
MAX_EVENTS, MAX_BATCHES, MAX_CONTROL_BYTES = 4096, 64, 64
STAMP_MARGIN_NS = 1000  # input_event timeval precision; not physical latency error
SETTLE_NS = 50_000_000  # bounded late-delivery grace, not a guarantee
EXPECTED_ID = (5, 0x054c, 0x0df2, 'DualSense Edge Wireless Controller')

class Inconclusive(Exception):
    pass

def reject(reason):
    raise Inconclusive(reason)

def candidates(root=Path('/sys/class/input')):
    found=[]
    for item in sorted(root.glob('event*')):
        try:
            base=item/'device'
            ids=tuple(int((base/'id'/key).read_text().strip(),16) for key in ('bustype','vendor','product'))
            if ids==(5,0x054c,0x0df2) and (base/'name').read_text().strip()==EXPECTED_ID[3]: found.append(item.name)
        except (OSError,ValueError):
            continue
    return found

def open_readonly(path):
    flags=os.O_RDONLY|os.O_NONBLOCK|getattr(os,'O_CLOEXEC',0)|getattr(os,'O_NOFOLLOW',0)
    fd=os.open(path,flags)
    try:
        actual=fcntl.fcntl(fd,fcntl.F_GETFL)
        if actual & os.O_ACCMODE != os.O_RDONLY or not (actual & os.O_NONBLOCK):
            raise OSError(errno.EPERM,'unexpected descriptor flags')
        return fd
    except BaseException:
        os.close(fd)
        raise

def stat_identity(st):
    return st.st_dev,st.st_ino,st.st_rdev

class LinuxDevice:
    """Read-only fd. Identifiers obtained for matching stay in process memory."""
    def __init__(self):
        if platform.system()!='Linux' or platform.machine() not in ('x86_64','amd64'):
            reject('unsupported_platform')
        names=candidates()
        if len(names)!=1: reject('device_selection')
        self.name=names[0]
        self.path=Path('/dev/input')/self.name
        self.sysdev=Path('/sys/class/input')/self.name/'device'
        self.sys_path=os.path.realpath(self.sysdev)
        self.fd=open_readonly(self.path)
        try:
            opened=os.fstat(self.fd)
            if not stat.S_ISCHR(opened.st_mode) or stat_identity(os.stat(self.path))!=stat_identity(opened):
                reject('device_identity')
            self.identity=stat_identity(opened)
            self.info=_input.ioctl_devinfo(self.fd)
            if tuple(self.info[:3])+(self.info[4],)!=EXPECTED_ID: reject('device_identity')
            caps=_input.ioctl_capabilities(self.fd).get(EV_KEY,[])
            if BTN_MODE not in caps or BTN_SOUTH not in caps: reject('device_capabilities')
            # This changes only the observer's evdev client clock, not the
            # controller; a queued SYN_DROPPED is treated as inconclusive.
            fcntl.ioctl(self.fd,EVIOCSCLOCKID_X86_64,array.array('i',[time.CLOCK_MONOTONIC]),True)
        except BaseException:
            os.close(self.fd); self.fd=-1
            raise
    def stable(self):
        return (self.fd >= 0 and candidates()==[self.name] and
                stat_identity(os.fstat(self.fd))==self.identity and
                stat_identity(os.stat(self.path))==self.identity and
                os.path.realpath(self.sysdev)==self.sys_path and
                _input.ioctl_devinfo(self.fd)==self.info)
    def home_down(self):
        return BTN_MODE in _input.ioctl_EVIOCG_bits(self.fd,EV_KEY)
    def read_batch(self):
        return _input.device_read_many(self.fd)
    def close(self):
        if self.fd>=0:
            fd,self.fd=self.fd,-1
            os.close(fd)

def channel_check(fd, read):
    st=os.fstat(fd)
    flags=fcntl.fcntl(fd,fcntl.F_GETFL)
    mode=flags & os.O_ACCMODE
    if not stat.S_ISFIFO(st.st_mode) or not flags & os.O_NONBLOCK or mode != (os.O_RDONLY if read else os.O_WRONLY):
        reject('invalid_handshake_channel')

def status_write(fd, data):
    try: channel_check(fd,False)
    except OSError: reject('status_unavailable')
    payload=(json.dumps(data,separators=(',',':'),sort_keys=True)+'\n').encode('ascii')
    if len(payload)>512: reject('status_overflow')
    try:
        if os.write(fd,payload)!=len(payload): reject('status_unavailable')
    except OSError:
        reject('status_unavailable')

def session(device, control_fd, status_fd, mode='press', duration=3.0, arm_timeout=10.0, *, verify_channels=True):
    """Close device on all exits. Only pipe status + Home counts are emitted."""
    outcome={'phase':'result','outcome':'inconclusive','reason':'not_started',
             'presses':0,'releases':0,'repeats':0,'first_event_ns':None,'last_event_ns':None}
    state='preparing'
    down=False
    previous_stamp=None
    floor_ns=None
    deadline_ns=None
    total_events=0
    control_data=b''
    selector=None

    def emit(data): status_write(status_fd,data)
    def identity():
        try:
            if not device.stable(): reject('device_identity_changed')
        except OSError:
            reject('device_removed')
    def active():
        try:
            if device.home_down(): reject('home_currently_down')
        except OSError:
            reject('device_removed')
    def consume():
        nonlocal down, previous_stamp, total_events
        for _ in range(MAX_BATCHES):
            try:
                records=device.read_batch()
            except BlockingIOError:
                return
            except InterruptedError:
                continue
            except OSError:
                reject('device_removed')
            if not records: reject('device_removed')
            for record in records:
                total_events+=1
                if total_events>MAX_EVENTS: reject('event_limit')
                if len(record)!=5: reject('malformed_event')
                sec,usec,kind,code,value=record
                if kind==EV_SYN and code==SYN_DROPPED: reject('sync_lost')
                if kind!=EV_KEY or code!=BTN_MODE: continue
                if state!='armed': reject('home_before_armed')
                if (type(sec) is not int or type(usec) is not int or sec<0 or not 0<=usec<1_000_000):
                    reject('home_timestamp_invalid')
                stamp=sec*1_000_000_000+usec*1000
                if stamp<=floor_ns+STAMP_MARGIN_NS: reject('home_before_armed')
                if stamp>deadline_ns: reject('home_after_deadline')
                if previous_stamp is not None and stamp<previous_stamp: reject('home_timestamp_order')
                previous_stamp=stamp
                if outcome['first_event_ns'] is None: outcome['first_event_ns']=stamp
                outcome['last_event_ns']=stamp
                if value==1:
                    if down: reject('home_sequence')
                    down=True;outcome['presses']+=1
                elif value==0:
                    if not down: reject('home_sequence')
                    down=False;outcome['releases']+=1
                elif value==2:
                    if not down: reject('home_sequence')
                    outcome['repeats']+=1
                else:
                    reject('home_value')
        # Never call a continuous/oversubscribed stream clean merely because
        # the per-drain bound was reached.
        reject('drain_limit')
    try:
        if mode not in ('idle','press') or not 0.1<=duration<=30 or not 0.1<=arm_timeout<=30:
            reject('invalid_parameters')
        if verify_channels:
            channel_check(control_fd,True);channel_check(status_fd,False)
        selector=selectors.DefaultSelector()
        selector.register(device.fd,selectors.EVENT_READ,'device')
        selector.register(control_fd,selectors.EVENT_READ,'control')
        # EVIOCGKEY may flush queued EV_KEY records on this client. Take the
        # only snapshot before READY, then never query active state again.
        identity();active();consume()
        state='waiting'
        # A fresh per-session nonce prevents a stale pre-written ARM from
        # being accepted as a response to this session's READY.
        token=secrets.token_hex(16)
        emit({'phase':'ready','token':token})
        ready_deadline=time.monotonic_ns()+int(arm_timeout*1_000_000_000)
        while state=='waiting':
            identity()
            remain=(ready_deadline-time.monotonic_ns())/1_000_000_000
            if remain<=0: reject('arm_timeout')
            events=selector.select(min(remain,0.1))
            # Drain device first, even when ARM and an early event are ready.
            if any(k.data=='device' for k,_ in events): consume()
            if any(k.data=='control' for k,_ in events):
                try: chunk=os.read(control_fd,MAX_CONTROL_BYTES+1)
                except BlockingIOError: continue
                except OSError: reject('control_unavailable')
                if not chunk: reject('control_closed')
                control_data+=chunk
                if len(control_data)>MAX_CONTROL_BYTES: reject('control_invalid')
                if b'\n' in control_data:
                    if control_data!=('ARM '+token+'\n').encode('ascii'): reject('control_invalid')
                    identity();consume()
                    # Events concurrently arriving before/while this marker is
                    # sent are rejected by their selected monotonic timestamp.
                    floor_ns=time.monotonic_ns()
                    deadline_ns=floor_ns+int(duration*1_000_000_000)
                    state='armed'
                    emit({'phase':'armed','start_ns':floor_ns,'deadline_ns':deadline_ns})
        while True:
            identity()
            remain=(deadline_ns-time.monotonic_ns())/1_000_000_000
            if remain<=0: break
            events=selector.select(min(remain,0.1))
            if any(k.data=='device' for k,_ in events): consume()
            if any(k.data=='control' for k,_ in events):
                try: chunk=os.read(control_fd,MAX_CONTROL_BYTES+1)
                except BlockingIOError: chunk=None
                except OSError: reject('control_unavailable')
                if chunk is not None: reject('control_closed' if not chunk else 'unexpected_control')
        # A bounded grace permits already-generated records to arrive late.
        # A Home timestamp after the armed deadline is still inconclusive.
        settle_deadline=deadline_ns+SETTLE_NS
        while True:
            identity()
            remain=(settle_deadline-time.monotonic_ns())/1_000_000_000
            if remain<=0: break
            events=selector.select(min(remain,0.05))
            if any(k.data=='device' for k,_ in events): consume()
            if any(k.data=='control' for k,_ in events):
                try: chunk=os.read(control_fd,MAX_CONTROL_BYTES+1)
                except BlockingIOError: chunk=None
                except OSError: reject('control_unavailable')
                if chunk is not None: reject('control_closed' if not chunk else 'unexpected_control')
        # Never issue EVIOCGKEY here: it may silently flush queued EV_KEYs.
        identity();consume()
        if down: reject('incomplete_home_sequence')
        if mode=='idle':
            if outcome['presses'] or outcome['releases'] or outcome['repeats']: reject('home_during_idle')
            outcome.update(outcome='no_home_observed',reason='completed')
        else:
            if (outcome['presses'],outcome['releases'],outcome['repeats'])!=(1,1,0): reject('expected_one_pair')
            outcome.update(outcome='home_pair_observed',reason='completed')
    except Inconclusive as exc:
        outcome.update(outcome='inconclusive',reason=str(exc))
    except (OSError,ValueError,OverflowError,KeyError):
        outcome.update(outcome='inconclusive',reason='observation_error')
    finally:
        try:
            if selector is not None: selector.close()
        except OSError:
            outcome.update(outcome='inconclusive',reason='cleanup_failed')
        try:
            device.close()
        except OSError:
            outcome.update(outcome='inconclusive',reason='cleanup_failed')
        try:
            emit(outcome)
        except Inconclusive:
            outcome.update(outcome='inconclusive',reason='status_unavailable')
    return outcome

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control-fd',type=int,required=True)
    parser.add_argument('--status-fd',type=int,required=True)
    parser.add_argument('--mode',choices=('idle','press'),required=True)
    parser.add_argument('--duration',type=float,default=3.0)
    parser.add_argument('--arm-timeout',type=float,default=10.0)
    args=parser.parse_args()
    if args.control_fd == args.status_fd or not 0.5<=args.duration<=30 or not 0.5<=args.arm_timeout<=30:
        return 2
    try:
        channel_check(args.control_fd,True);channel_check(args.status_fd,False)
        device=LinuxDevice()
    except (OSError,ValueError,Inconclusive):
        try: status_write(args.status_fd,{'phase':'result','outcome':'inconclusive','reason':'device_or_channel_unavailable','presses':0,'releases':0,'repeats':0})
        except Inconclusive: pass
        return 1
    outcome=session(device,args.control_fd,args.status_fd,args.mode,args.duration,args.arm_timeout)
    return 0 if outcome['outcome'] in ('no_home_observed','home_pair_observed') else 1

if __name__=='__main__': raise SystemExit(main())
