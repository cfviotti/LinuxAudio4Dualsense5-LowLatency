"""Bounded-memory PCM feeder and sanitized held-start evidence."""
import wave

def pump(player,fixture,cancel,loss,state):
    try:
        with wave.open(str(fixture),'rb') as stream:
            while True:
                if cancel.is_set() or loss.is_set():raise InterruptedError('cancelled')
                chunk=stream.readframes(4096)
                if not chunk:break
                if player.stdin.write(chunk)!=len(chunk):raise OSError('short pipe write')
        if cancel.is_set() or loss.is_set():raise InterruptedError('cancelled')
        player.stdin.close()
        state['feeder_finished']=True
    except Exception:
        state['feeder_failed']=True
        try:player.stdin.close()
        except Exception:pass

def clean(value):
    import math
    unknown={'status':'unknown'}
    if not isinstance(value,dict):return unknown
    if value.get('status')!='verified_before_feed':
        if value.get('verified_before_feed') is not True:return unknown
        if value.get('feeder_finished') is not True or value.get('feeder_failed') is not False:return unknown
    elapsed=value.get('feed_started_seconds')
    if type(elapsed) not in (int,float) or not math.isfinite(elapsed) or not 0<=elapsed<=10:return unknown
    return {'status':'verified_before_feed','feed_started_seconds':elapsed}
