'use strict';
(() => {
  const q = id => document.getElementById(id);
  let ctx, active = false, timer, nextAudio, beatIndex = 0, period = 416.666667, nodes = new Set(), roundComplete = false, startedAt = null;
  const rounds = {};
  async function json(path, opts) { const r = await fetch(path, opts), v = await r.json(); if (!r.ok) throw Error(v.error || 'Request failed'); return v; }
  async function offset() { let best; for (let i=0; i<7; i++) { const a=performance.now(), v=await json('/clock'), b=performance.now(), rtt=b-a; if (!best || rtt<best.rtt) best={rtt,offset:(a+b)/2-v.server_ms}; } return best; }
  function schedule() {
    while (active && nextAudio < ctx.currentTime + 1.2) {
      const t=nextAudio, o=ctx.createOscillator(), g=ctx.createGain();
      const accented=beatIndex % 4 === 0; o.type='sine'; o.frequency.setValueAtTime(accented?1050:780,t); o.frequency.exponentialRampToValueAtTime(accented?850:630,t+.018);
      const peak=Number(q('volume').value)*(accented?1:.72); g.gain.setValueAtTime(.0001,t); g.gain.exponentialRampToValueAtTime(peak,t+.0015); g.gain.exponentialRampToValueAtTime(.0001,t+.085);
      o.connect(g).connect(ctx.destination); nodes.add(o); o.onended=()=>{ nodes.delete(o); o.disconnect(); g.disconnect(); }; o.start(t); o.stop(t+.09); nextAudio += period / 1000; beatIndex++;
    }
  }
  async function stop() {
    if (!active) return; active=false; clearInterval(timer); for (const o of nodes) try { o.stop(); } catch (_) {} nodes.clear();
    try { await json('/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'}); } catch (_) {}
    q('start').disabled=false; q('stop').disabled=true; q('route').disabled=false; q('status').textContent='Stopped. Choose the next output when ready.';
  }
  async function poll() {
    if (!active) return; schedule();
    try { const s=await json('/status');
      if (s.state==='waiting') { q('status').textContent='Metronome on. Tap Cross / X to warm up.'; q('count').textContent=`Warm-up: ${s.warmup || 0} / 4 presses. Your fifth press starts measurement.`; return; }
      if (s.state==='running') { if (startedAt===null) startedAt=performance.now(); q('status').textContent='Keep tapping in time with the clicks.'; q('count').textContent=`${s.taps} presses detected.`; q('bar').style.width=Math.min(100,(performance.now()-startedAt)/300)+'%'; return; }
      if ((s.state==='complete'||s.state==='inconclusive') && !roundComplete) {
        roundComplete=true; q('status').textContent=s.state==='complete'?'Measurement complete. The metronome is still playing; press Stop.':'Inconclusive: '+s.reason+'. Press Stop.';
        q('bar').style.width='100%'; q('count').textContent=`${s.tap_count} measured taps; ${s.duplicate_taps} duplicate presses excluded.`;
        q('result').textContent=s.median_phase_ms===null?'No usable taps.':`Median tap phase ${s.median_phase_ms>=0?'+':''}${s.median_phase_ms} ms; spread (IQR) ${s.iqr_ms} ms. ${s.boundary_warning?'Near wrap boundary: ambiguous.':''}`;
        if (s.state==='complete'&&s.tap_count>=5&&!s.boundary_warning) rounds[s.route_label]=s;
        if (rounds.edge&&rounds.speakers) { let d=rounds.edge.median_phase_ms-rounds.speakers.median_phase_ms; d=((d+period/2)%period+period)%period-period/2; q('comparison').textContent=`Edge minus speakers: ${d>=0?'+':''}${d.toFixed(1)} ms in these taps. Approximate comparison only; wrapping at ±208 ms can reverse the apparent sign.`; }
      }
    } catch (_) { q('status').textContent='Could not read test status. Press Stop and retry.'; }
  }
  async function start() {
    if(active)return; q('start').disabled=true; q('route').disabled=true; let armed=false;
    try { ctx ||= new AudioContext({latencyHint:'interactive'}); await ctx.resume(); if(ctx.state!=='running') throw Error('Audio did not start.'); const clock=await offset(); if(clock.rtt>100)throw Error('Clock exchange was too slow; retry.');
      const plan=await json('/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({route:q('route').value,clock_rtt_ms:clock.rtt})}); armed=true;
      period=plan.period_ms; const firstPerf=plan.t0_server_ms+clock.offset; nextAudio=ctx.currentTime+(firstPerf-performance.now())/1000; if(nextAudio<ctx.currentTime+.2) throw Error('Scheduling was late; retry.');
      active=true; beatIndex=0; roundComplete=false; startedAt=null; q('bar').style.width='0%'; q('count').textContent='No taps yet.'; q('result').textContent='Waiting for the first tap.'; q('status').textContent='Metronome starting…'; q('stop').disabled=false; schedule(); timer=setInterval(poll,200);
    } catch(e) { if(armed) try{await json('/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});}catch(_){} q('status').textContent=e.message||'Could not start.'; q('start').disabled=false; q('route').disabled=false; }
  }
  q('start').addEventListener('click',start); q('stop').addEventListener('click',stop); document.addEventListener('visibilitychange',()=>{if(document.hidden&&active)stop();});
  for(const kind of ['keydown','keyup']) document.addEventListener(kind,e=>{ if(!active)return; if(e.code==='Escape'&&kind==='keydown'){e.preventDefault();stop();return;} if(['Space','Enter','NumpadEnter','ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.code)){e.preventDefault();e.stopImmediatePropagation();}},true);
})();
