"""Experimental validity gate for aggregate analyzer JSON lines, not sound quality."""
import json
import math

def number(x): return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def summary(value,duration):
    if not isinstance(value,dict): raise ValueError('missing interval summary')
    count=value.get('count'); total=value.get('total_flagged_s'); spans=value.get('first_intervals_s')
    if isinstance(count,bool) or not isinstance(count,int) or count < 0 or not number(total) or not 0<=total<=duration+.01:
        raise ValueError('invalid interval totals')
    if not isinstance(spans,list) or len(spans)>5 or len(spans)>count: raise ValueError('invalid interval list')
    last=0
    for span in spans:
        if not isinstance(span,list) or len(span)!=2 or not all(number(x) for x in span): raise ValueError('invalid interval')
        lo,hi=span
        if not 0<=lo<=hi<=duration+.01 or lo<last: raise ValueError('interval out of bounds')
        last=hi

def validate_channel(row,duration):
    lag=row.get('relative_lag_ms')
    if not isinstance(lag,dict) or not all(number(lag.get(k)) and abs(lag[k])<=700 for k in ('min','median','p95','max')):
        raise ValueError('missing or invalid lag')
    if not lag['min']<=lag['median']<=lag['p95']<=lag['max']: raise ValueError('lag order')
    for key in ('uncertain','near_silent','low_similarity','experimental_short_low_energy','experimental_short_low_similarity'):
        summary(row.get(key),duration)
    for key in ('quiet_reference_pieces_not_assessed','short_quiet_reference_pieces_not_assessed'):
        v=row.get(key)
        if isinstance(v,bool) or not isinstance(v,int) or v<0: raise ValueError('invalid quiet count')
    if not number(row.get('uncertainty_boundary_padding_ms')) or not 0<=row['uncertainty_boundary_padding_ms']<=1000:
        raise ValueError('invalid uncertainty padding')
    partition=row.get('alignment_partition')
    if not isinstance(partition,dict): raise ValueError('missing partition')
    for key in ('near_silent','low_similarity','short_low_energy','short_low_similarity'):
        entry=partition.get(key)
        if not isinstance(entry,dict): raise ValueError('missing partition flag')
        summary(entry.get('outside_reported_unmatched'),duration)
        summary(entry.get('inside_or_near_unmatched'),duration)

def assess(data):
    if not isinstance(data,bytes) or len(data)>65536:
        return {'valid':False,'reason':'oversize_or_invalid_output'}
    try:
        rows=[json.loads(line) for line in data.decode('utf-8').splitlines() if line.strip()]
        if not all(isinstance(row,dict) for row in rows): raise ValueError('non-object row')
        levels=[x for x in rows if 'channel_rms' in x and 'channel_peak' in x]
        if len(levels)!=1 or len(levels[0]['channel_rms'])!=4 or len(levels[0]['channel_peak'])!=4:
            raise ValueError('missing levels')
        level=levels[0]
        if level['frames'] < 48000*8: raise ValueError('insufficient frames')
        for rms,peak in zip(level['channel_rms'],level['channel_peak']):
            if not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in (rms,peak)):
                raise ValueError('invalid levels')
            if rms < .001 or peak >= .98: raise ValueError('low signal or clipping')
        pairs={}
        for row in rows:
            if row.get('mic') in (1,2) and row.get('reference') in (1,2) and 'coverage' in row:
                a,b=row['coverage'],row['correlation']
                if not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in (a,b)):
                    raise ValueError('invalid correlations')
                if not (0 <= a <= 1 and 0 <= b <= 1): raise ValueError('correlation out of bounds')
                key=(row['mic'],row['reference'])
                if key in pairs: raise ValueError('duplicate pair')
                pairs[key]=row
        selected={m:max((pairs[(m,r)] for r in (1,2) if (m,r) in pairs),
                        key=lambda x:x['coverage']*x['correlation']) for m in (1,2)}
        if len({v['reference'] for v in selected.values()}) != 2:
            raise ValueError('ambiguous channel mapping')
        selected_controls={}
        for m,v in selected.items():
            if v['coverage'] < .6 or v['correlation'] < .3: raise ValueError('weak correlation or coverage')
            validate_channel(v,level['frames']/48000)
            controls=[x for x in rows if x.get('synthetic_negative_control_mic')==m and x.get('reference')==v['reference']]
            if len(controls)!=1 or controls[0].get('flag_overlaps_expected') is not True:
                raise ValueError('synthetic negative control not established')
            selected_controls[m]=controls[0]
        return {'valid':True,'channels':selected,'levels':level,'controls':selected_controls,
                'limits':'Analyzable under exploratory thresholds only; not calibrated detection, quality or proof of uninterrupted audio.'}
    except (ValueError,TypeError,KeyError,UnicodeDecodeError,StopIteration,json.JSONDecodeError):
        return {'valid':False,'reason':'missing_or_unusable_channel_evidence'}
