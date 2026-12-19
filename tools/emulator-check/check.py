#!/usr/bin/env python3
"""Group-C emulator check (2026-12-18 night), from color-sort retest2 driver.
Scenarios: starry (WebAudio signal measurement), truck (portrait-lock play
to result), ouchi (life app, silence, tabs vs banner). Debug APK, CI test
ads, no secrets. SKIP = honestly unjudged, never fake PASS."""
import json, os, re, subprocess, sys, threading, time, urllib.request
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json")))
OUT = os.environ.get("CHECK_OUT", "emulator-out"); APK = sys.argv[1]; PKG = CFG["package"]
JA = re.compile(r"[ぁ-んァ-ヶ一-龠]")
os.makedirs(OUT, exist_ok=True); results = []; T0 = time.time()
_logcat_proc = None; _monitor_stop = threading.Event()

def ts():
    return "%s +%.1fs" % (datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3] + "Z", time.time() - T0)
def stage(name):
    line = "%s  %s" % (ts(), name); print("STAGE " + line, flush=True)
    with open(os.path.join(OUT, "timeline.txt"), "a") as f: f.write(line + "\n")
def record(name, status, detail=""):
    results.append({"check": name, "status": status, "detail": str(detail)[:1500], "at": ts()})
    print("[%s] [%s] %s: %s" % (ts(), status, name, detail), flush=True)
    with open(os.path.join(OUT, "timeline.txt"), "a") as f:
        f.write("%s  [%s] %s: %s\n" % (ts(), status, name, str(detail)[:300]))
def adb(*args, timeout=120, binary=False):
    try: r = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print("adb timeout:", args, flush=True); return b"" if binary else ""
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")
def shell(cmd, timeout=60): return adb("shell", cmd, timeout=timeout).strip()
def screenshot(name):
    data = adb("exec-out", "screencap", "-p", binary=True, timeout=30)
    open(os.path.join(OUT, name), "wb").write(data)
    print("[%s] screenshot %s %d bytes" % (ts(), name, len(data)), flush=True)
def pid():
    out = shell("pidof " + PKG); return out.split()[0] if out else None

def start_logcat_stream():
    global _logcat_proc
    f = open(os.path.join(OUT, "logcat-stream.txt"), "wb")
    _logcat_proc = subprocess.Popen(["adb", "logcat", "-v", "threadtime"], stdout=f, stderr=subprocess.STDOUT)
    stage("logcat streaming started (pid %s)" % _logcat_proc.pid)
def _monitor():
    path = os.path.join(OUT, "monitor.txt")
    while not _monitor_stop.wait(20):
        t0 = time.time()
        out = shell("cat /proc/loadavg; head -2 /proc/meminfo", timeout=10)
        with open(path, "a") as f:
            f.write("=== %s (adb %.1fs%s)\n%s\n" % (ts(), time.time() - t0, "" if out else ", EMPTY/TIMEOUT", out[:1000]))

class CDP:
    def __init__(self):
        import websocket; self.ws_mod = websocket; self.seq = 0; self.ws = None; self.connect()
    def connect(self):
        deadline = time.time() + 240; last = ""
        while time.time() < deadline:
            socks = re.findall(r"@(webview_devtools_remote_\d+)", shell("cat /proc/net/unix"))
            ap = pid(); socks = sorted(set(socks), key=lambda x: 0 if ap and x.endswith("_" + ap) else 1)
            if socks:
                adb("forward", "--remove", "tcp:9222"); adb("forward", "tcp:9222", "localabstract:" + socks[0])
                try:
                    with urllib.request.urlopen("http://127.0.0.1:9222/json", timeout=5) as r:
                        pages = [p for p in json.loads(r.read()) if p.get("webSocketDebuggerUrl")]
                    pages = sorted(pages, key=lambda q: 0 if "localhost" in (q.get("url") or "") else 1)
                    if pages:
                        print("CDP page:", pages[0].get("url"), flush=True)
                        self.ws = self.ws_mod.create_connection(pages[0]["webSocketDebuggerUrl"], timeout=15, suppress_origin=True)
                        return
                except Exception as e: last = str(e)
            time.sleep(2)
        raise RuntimeError("CDP never came up (%s)" % last)
    def call(self, method, params=None):
        self.seq += 1; mid = self.seq
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid: return msg
    def ev(self, expr):
        msg = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        res = msg.get("result", {})
        if "exceptionDetails" in res: raise RuntimeError(json.dumps(res["exceptionDetails"])[:400])
        return res.get("result", {}).get("value")
    def ev_safe(self, expr, default=None):
        try: return self.ev(expr)
        except Exception as e:
            print("ev_safe err:", repr(e)[:200], flush=True)
            try:
                self.connect(); self.call("Runtime.enable")
                return self.ev(expr)
            except Exception as e2:
                print("ev_safe reconnect err:", repr(e2)[:200], flush=True); return default

def wait_for(cdp, expr, seconds, label):
    deadline = time.time() + seconds; val = None
    while time.time() < deadline:
        val = cdp.ev_safe(expr, None)
        if val: return val
        time.sleep(1.5)
    print("wait_for timed out: %s (last=%r)" % (label, val), flush=True); return None

STATE_JS = """(() => {
  const cs = getComputedStyle(document.documentElement);
  const vis = e => { const r = e.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return null;
    const s = getComputedStyle(e);
    if (s.display === 'none' || s.visibility === 'hidden' || s.opacity === '0') return null;
    return r; };
  const fixedish = e => { for (let n = e; n && n !== document.body; n = n.parentElement) {
      const p = getComputedStyle(n).position;
      if (p === 'fixed' || p === 'sticky') return p; } return ''; };
  const els = [];
  document.querySelectorAll('button,a,input,select,[role=button]').forEach(e => {
    if (e.closest('#agegate')) return;
    const r = vis(e); if (!r) return;
    if (r.bottom < 0 || r.top > innerHeight) return;
    els.push({id: e.id || '', t: (e.innerText || e.value || '').trim().slice(0, 24),
      top: Math.round(r.top), bottom: Math.round(r.bottom),
      left: Math.round(r.left), right: Math.round(r.right), pos: fixedish(e)});
  });
  const hall = document.getElementById('hall');
  const tabs = document.querySelector('nav.tabs');
  const tr = tabs ? tabs.getBoundingClientRect() : null;
  let extra = {};
  try { extra.mode = (typeof mode !== 'undefined') ? String(mode) : null; } catch(e) {}
  try { extra.phase = (typeof phase !== 'undefined') ? String(phase) : null; } catch(e) {}
  try { extra.screenMode = (typeof screenMode !== 'undefined') ? String(screenMode) : null; } catch(e) {}
  try { extra.coverMuted = (typeof coverMuted !== 'undefined') ? coverMuted : null; } catch(e) {}
  return {
    href: location.href, lang: document.documentElement.lang,
    navigatorLanguage: navigator.language, docTitle: document.title,
    innerWidth: innerWidth, innerHeight: innerHeight, devicePixelRatio: devicePixelRatio,
    ageGate: !!document.getElementById('agegate'),
    bannerVar: %s,
    hallVar: hall ? getComputedStyle(hall).getPropertyValue('--offline-banner-height').trim() : '',
    hallHidden: hall ? hall.hidden : null,
    tabsRect: tr ? {top: Math.round(tr.top), bottom: Math.round(tr.bottom), h: Math.round(tr.height)} : null,
    bannerEventH: window.__emuBannerH || 0,
    adLoaded: !!window.__emuAdLoaded, adSize: window.__emuAdSize || null,
    adFailed: window.__emuAdFailed || '',
    mizuBannerState: (window.MizuBanner && window.MizuBanner._state) ?
      {bannerH: window.MizuBanner._state.bannerH, created: window.MizuBanner._state.created,
       ready: window.MizuBanner._state.ready, enabled: window.MizuBanner._state.enabled} : null,
    h1: Array.from(document.querySelectorAll('h1,h2')).map(e => e.innerText.trim()).filter(Boolean).slice(0, 6),
    visibleText: (document.body.innerText || '').replace(/\\s+/g, ' ').slice(0, 900),
    interactive: els.slice(0, 80),
    mediaPlaying: Array.from(document.querySelectorAll('audio,video')).filter(m => !m.paused).length,
    extra: extra, bodyClass: document.body.className,
    jsErrors: window.__emuErrors || []
  };
})()""" % (("cs.getPropertyValue('%s').trim()" % CFG["bannerCssVar"]) if CFG.get("bannerCssVar") else "''")

def music(cdp):
    return cdp.ev_safe("""(async () => {
      const p = window.Capacitor && Capacitor.Plugins && Capacitor.Plugins.NativeAudio;
      if (!p) return {plugin: false};
      const out = {plugin: true};
      for (const id of %s) {
        try { const r = await p.isPlaying({assetId: id}); out[id] = !!(r && r.isPlaying); }
        catch (e) { out[id] = 'err:' + (e && e.message || e); }
      }
      return out; })()""" % json.dumps(CFG.get("bgmAssetIds", [])), {"plugin": "ev-err"})

def judge_music_native(cdp, where, seconds=25):
    deadline = time.time() + seconds; state = None
    while time.time() < deadline:
        state = music(cdp)
        playing = [k for k in CFG["bgmAssetIds"] if (state or {}).get(k) is True]
        if len(playing) == 1:
            record("music " + where, "PASS", "exactly one track: %s %s" % (playing[0], state)); return
        if len(playing) > 1:
            record("music " + where, "FAIL", "OVERLAP %d tracks: %s" % (len(playing), state)); return
        time.sleep(2)
    record("music " + where, "FAIL", "no track playing after %ss: %s" % (seconds, state))

def judge_silence(cdp, where):
    st = cdp.ev(STATE_JS)
    record("silence " + where, "PASS" if not st.get("mediaPlaying") else "FAIL",
           "mediaPlaying=%s (no BGM by design; SE only on tap)" % st.get("mediaPlaying"))

def judge_banner(cdp, where, wait_sec=75):
    got = wait_for(cdp, "!!window.__emuAdLoaded", wait_sec, "bannerAdLoaded " + where)
    st0 = cdp.ev(STATE_JS); loaded = bool(got or st0.get("adLoaded"))
    record("banner ad loaded (SDK event) " + where, "PASS" if loaded else "FAIL",
           "own listener adLoaded=%s adSize=%s adFailed=%s" % (st0.get("adLoaded"), st0.get("adSize"), st0.get("adFailed")))
    time.sleep(4); st = cdp.ev(STATE_JS)
    var_h = 0; m = re.match(r"([\d.]+)", st.get("bannerVar") or "")
    if m: var_h = float(m.group(1))
    hall_h = 0; m2 = re.match(r"([\d.]+)", st.get("hallVar") or "")
    if m2: hall_h = float(m2.group(1))
    real_h = ((st.get("adSize") or {}).get("height") or st.get("bannerEventH") or 0)
    reserve = var_h or hall_h
    if CFG.get("bannerReserveFrom") == "hall": reserve = hall_h
    record("banner real height " + where,
           "PASS" if (real_h and reserve + 1 >= real_h) else ("FAIL" if loaded else "SKIP"),
           "SDK height=%s reserve=%s (cssVar=%r hallVar=%r) innerHeight=%s tabs=%s mizuBannerState=%s" % (
               real_h, reserve, st.get("bannerVar"), st.get("hallVar"), st.get("innerHeight"),
               st.get("tabsRect"), st.get("mizuBannerState")))
    if real_h and loaded:
        top = st["innerHeight"] - real_h
        fixed = [e for e in st["interactive"] if e["pos"]]
        bad = [e for e in fixed if e["bottom"] > top + 1 and e["top"] < st["innerHeight"]]
        record("fixed UI clear of banner " + where, "PASS" if not bad else "FAIL",
               "bannerTop=%.0f overlapping=%s tabs=%s" % (top, bad, st.get("tabsRect")))
        scroll_bad = [e for e in st["interactive"] if not e["pos"] and e["bottom"] > top + 1 and e["top"] < top]
        record("scrollable UI under banner (info) " + where, "INFO", "partially-under=%s" % scroll_bad[:10])
    else:
        record("fixed UI clear of banner " + where, "SKIP", "real_h=%s loaded=%s -- screenshot only" % (real_h, loaded))
    return st

def click_sel(cdp, sel):
    return cdp.ev_safe("""(() => { const e = document.querySelector(%s); if (!e) return 'missing';
      const r = e.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) return 'zero-size';
      e.scrollIntoView({block: 'center'});
      setTimeout(() => e.click(), 0);
      return 'clicked ' + Math.round(r.width) + 'x' + Math.round(r.height) + '@' + Math.round(r.top); })()"""
      % json.dumps(sel), "ev-err")

# ---------- scenarios ----------
def scenario_starry(cdp):
    st = cdp.ev(STATE_JS); screenshot("02-cover.png")
    record("cover state", "INFO", json.dumps({k: st.get(k) for k in ("innerWidth","innerHeight","extra","visibleText")}, ensure_ascii=False)[:900])
    # WebAudio signal measurement: tap master with an AnalyserNode (extra
    # connect only; audible path master->destination untouched) and count
    # oscillator creations. Title song design: 8 bars, BEAT=.46s, per bar
    # 14 plucks (bass+5th+8 arp+~4 melody) x4 harmonics = 56 osc / 1.84s
    # = ~30 osc/s; notes counter (arp+melody) 12/bar = ~6.5/s. A doubled
    # scheduler would roughly double both rates.
    setup = cdp.ev_safe("""(() => {
      if (typeof ctx === 'undefined' || !ctx) return {err: 'no ctx'};
      if (!window.__emuAnalyser) {
        const an = ctx.createAnalyser(); an.fftSize = 2048;
        master.connect(an); window.__emuAnalyser = an;
        window.__emuOsc = 0;
        const orig = ctx.createOscillator.bind(ctx);
        ctx.createOscillator = () => { window.__emuOsc++; return orig(); };
      }
      return {state: ctx.state, t: ctx.currentTime, masterGain: master.gain.value,
        playing: window.MizuTitleMusic ? MizuTitleMusic.playing() : null,
        shouldPlay: window.MizuTitleMusic ? MizuTitleMusic.shouldPlay() : null,
        notes: window.MizuTitleMusic ? MizuTitleMusic.notes() : null,
        coverMuted: (typeof coverMuted !== 'undefined') ? coverMuted : null,
        mode: (typeof mode !== 'undefined') ? mode : null};
    })()""", {"err": "ev-err"})
    record("webaudio setup (analyser tap on master, osc counter)", "INFO", setup)
    samples = []
    for i in range(17):
        s = cdp.ev_safe("""(() => { const an = window.__emuAnalyser; if (!an) return null;
          const buf = new Float32Array(an.fftSize); an.getFloatTimeDomainData(buf);
          let sum = 0, mx = 0;
          for (const v of buf) { sum += v * v; mx = Math.max(mx, Math.abs(v)); }
          return {rms: Math.sqrt(sum / buf.length), max: mx, t: ctx.currentTime,
            state: ctx.state, notes: MizuTitleMusic.notes(), osc: window.__emuOsc,
            playing: MizuTitleMusic.playing()}; })()""", None)
        if s: samples.append(s)
        time.sleep(0.5)
    if len(samples) >= 2:
        a, b = samples[0], samples[-1]; dt = b["t"] - a["t"]
        max_rms = max(s["rms"] for s in samples); max_peak = max(s["max"] for s in samples)
        nz = sum(1 for s in samples if s["rms"] > 0.0005)
        notes_rate = (b["notes"] - a["notes"]) / dt if dt > 0 else 0
        osc_rate = (b["osc"] - a["osc"]) / dt if dt > 0 else 0
        record("title song signal (analyser RMS on master tap)",
               "PASS" if (max_rms > 0.001 and nz >= len(samples) // 2) else "FAIL",
               "samples=%d nonzeroRMS=%d maxRMS=%.5f maxPeak=%.4f ctx %s t %.2f->%.2f playing=%s" % (
                   len(samples), nz, max_rms, max_peak, b["state"], a["t"], b["t"], b["playing"]))
        record("title song single scheduler (notes/osc rate)",
               "PASS" if (4.0 <= notes_rate <= 9.0 and 18 <= osc_rate <= 45) else "FAIL",
               "notes %.1f/s (design ~6.5, double ~13), osc %.1f/s (design ~30, double ~61), notes %s->%s osc %s->%s over %.1fs" % (
                   notes_rate, osc_rate, a["notes"], b["notes"], a["osc"], b["osc"], dt))
    else:
        record("title song signal (analyser RMS on master tap)", "SKIP", "samples=%s setup=%s" % (samples, setup))
    # hall + banner
    r = click_sel(cdp, "#cover-hall"); record("click #cover-hall", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    hall = wait_for(cdp, """(() => { const h = document.getElementById('hall');
      if (!h || h.hidden) return null; const r = h.getBoundingClientRect();
      return r.height ? {h: Math.round(r.height), mode: (typeof mode !== 'undefined') ? mode : null} : null; })()""", 20, "hall visible")
    record("hall shown", "PASS" if hall else "FAIL", hall)
    st = judge_banner(cdp, "in hall")
    screenshot("03-hall-banner.png")
    record("hall state", "INFO", json.dumps({k: st.get(k) for k in ("innerWidth","innerHeight","hallVar","extra","visibleText")}, ensure_ascii=False)[:900])
    playing_hall = cdp.ev_safe("window.MizuTitleMusic ? MizuTitleMusic.playing() : null", None)
    record("title song stops in hall (by design)", "PASS" if playing_hall is False else "FAIL",
           "MizuTitleMusic.playing()=%s in hall" % playing_hall)

def scenario_truck(cdp):
    st = cdp.ev(STATE_JS); screenshot("02-title.png")
    record("orientation on title (landscape requested, portrait lock in manifest)",
           "PASS" if st["innerWidth"] < st["innerHeight"] else "FAIL",
           "inner=%sx%s extra=%s" % (st["innerWidth"], st["innerHeight"], st.get("extra")))
    judge_music_native(cdp, "on title")
    r = click_sel(cdp, "#playBtn"); record("click #playBtn", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    mp = wait_for(cdp, """(() => { const m = document.getElementById('mapScreen');
      if (!m || m.hidden) return null;
      return {tiles: m.querySelectorAll('.mbtn').length,
              current: !!m.querySelector('.mbtn.current'),
              screenMode: (typeof screenMode !== 'undefined') ? screenMode : null}; })()""", 30, "map")
    record("map shown", "PASS" if mp else "FAIL", mp)
    time.sleep(3); screenshot("03-map.png")
    st = judge_banner(cdp, "on map")
    screenshot("04-map-banner.png")
    record("map state", "INFO", json.dumps({k: st.get(k) for k in ("innerWidth","innerHeight","bannerVar","extra","visibleText")}, ensure_ascii=False)[:900])
    r = click_sel(cdp, "#mapGroups .mbtn.current")
    if not str(r).startswith("clicked"): r = click_sel(cdp, "#mapGroups .mbtn:not(.locked)")
    record("click stage tile", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    entry = wait_for(cdp, """(() => { const d = document.getElementById('stageEntry');
      return d && d.open ? {title: (document.getElementById('stageEntryTitle') || {}).innerText || ''} : null; })()""", 20, "stage entry")
    record("stage entry dialog", "PASS" if entry else "FAIL", entry)
    time.sleep(2); screenshot("05-stage-entry.png")
    r = click_sel(cdp, "#stageEntryPlay"); record("click #stageEntryPlay", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    play = wait_for(cdp, """(() => { const a = document.getElementById('app');
      if (!a || a.hidden) return null;
      return {phase: (typeof phase !== 'undefined') ? phase : null,
              cards: document.querySelectorAll('#items .card').length,
              stage: (document.getElementById('stageName') || {}).innerText || '',
              tut: !document.getElementById('tutBubble').hidden}; })()""", 30, "play load screen")
    record("play screen (load phase)", "PASS" if play else "FAIL", play)
    time.sleep(3); screenshot("06-play-load.png")
    st = cdp.ev(STATE_JS)
    record("orientation on play screen", "PASS" if st["innerWidth"] < st["innerHeight"] else "FAIL",
           "inner=%sx%s extra=%s bannerVar=%r" % (st["innerWidth"], st["innerHeight"], st.get("extra"), st.get("bannerVar")))
    judge_music_native(cdp, "on play load screen", seconds=15)
    # tutorial: use its own skip button (real user path), then load cargo
    r = click_sel(cdp, "#tutSkip"); record("click #tutSkip (if shown)", "INFO", r); time.sleep(1)
    r1 = click_sel(cdp, "#items .card"); record("load cargo card 1", "INFO", r1); time.sleep(1)
    load_state = cdp.ev_safe("""(() => ({totalW: (document.getElementById('totalW') || {}).innerText || '',
      msg: (document.getElementById('msg') || {}).innerText || '',
      forecast: (document.getElementById('tutForecast') || {}).innerText || ''}))()""", None)
    record("cargo loaded state", "INFO", load_state)
    screenshot("07-loaded.png")
    r = click_sel(cdp, "#startBtn"); record("click #startBtn (depart)", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    phases = []; shot_drive = False; deadline = time.time() + 60; final = None
    while time.time() < deadline:
        s = cdp.ev_safe("""(() => ({phase: (typeof phase !== 'undefined') ? phase : null,
          verdict: (document.getElementById('verdict') || {}).innerText || '',
          clearVerdict: (document.getElementById('clearVerdict') || {}).innerText || '',
          clearOpen: !!(document.getElementById('clearScreen') || {}).open,
          resultShown: (document.getElementById('result') || {}).style.display || ''}))()""", None)
        if s:
            if not phases or phases[-1] != s["phase"]: phases.append(s["phase"])
            if s["phase"] == "drive" and not shot_drive:
                time.sleep(1.5); screenshot("08-drive.png"); shot_drive = True
            if s["phase"] == "result": final = s; break
        time.sleep(1)
    record("drive to stop/result", "PASS" if final else "FAIL", "phases=%s final=%s" % (phases, final))
    time.sleep(3); screenshot("09-result.png")
    detail = cdp.ev_safe("""(() => ({detail: (document.getElementById('detail') || {}).innerText || '',
      clearDetail: (document.getElementById('clearDetail') || {}).innerText || ''}))()""", None)
    record("result detail", "INFO", detail)
    st = cdp.ev(STATE_JS)
    record("orientation on result", "INFO", "inner=%sx%s extra=%s" % (st["innerWidth"], st["innerHeight"], st.get("extra")))
    judge_music_native(cdp, "on result", seconds=15)

def scenario_ouchi(cdp):
    st = cdp.ev(STATE_JS); screenshot("02-home.png")
    record("home state", "INFO", json.dumps({k: st.get(k) for k in ("innerWidth","innerHeight","bannerVar","tabsRect","mizuBannerState","visibleText")}, ensure_ascii=False)[:1000])
    judge_silence(cdp, "on home")
    st = judge_banner(cdp, "on home (tabs above banner)")
    screenshot("03-home-banner.png")
    # representative transition: open first task detail sheet
    r = click_sel(cdp, "[data-action='open-task']")
    record("click first task (open-task)", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    sheet = wait_for(cdp, """(() => { const s = document.querySelector('.sheet');
      if (!s) return null; const r = s.getBoundingClientRect();
      const foot = document.querySelector('.sheet-foot');
      const fr = foot ? foot.getBoundingClientRect() : null;
      return {h: Math.round(r.height), footBottom: fr ? Math.round(fr.bottom) : null,
              innerHeight: innerHeight,
              name: (document.getElementById('f-name') || {}).value || ''}; })()""", 20, "task sheet")
    record("task detail sheet opened", "PASS" if sheet else "FAIL", sheet)
    time.sleep(2); screenshot("04-task-sheet.png")
    if sheet and sheet.get("footBottom") is not None:
        real_h = ((st.get("adSize") or {}).get("height") or st.get("bannerEventH") or 0)
        top = sheet["innerHeight"] - real_h if real_h else sheet["innerHeight"]
        record("sheet foot clear of banner", "PASS" if sheet["footBottom"] <= top + 1 else "FAIL",
               "footBottom=%s bannerTop=%.0f realH=%s" % (sheet["footBottom"], top, real_h))
    r = click_sel(cdp, "[data-action='sheet-close']"); record("close sheet", "INFO", r); time.sleep(1)
    r = click_sel(cdp, "[data-testid='tab-settings']")
    record("click settings tab", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    time.sleep(2); screenshot("05-settings.png")
    st = cdp.ev(STATE_JS)
    record("settings state", "INFO", json.dumps({k: st.get(k) for k in ("tabsRect","bannerVar","visibleText")}, ensure_ascii=False)[:900])
    judge_silence(cdp, "on settings")

LIGHT_JS = """(() => {
  const r = e => { if (!e) return null; const b = e.getBoundingClientRect();
    return {top: Math.round(b.top), bottom: Math.round(b.bottom), left: Math.round(b.left),
            right: Math.round(b.right), w: Math.round(b.width), h: Math.round(b.height)}; };
  const hall = document.getElementById('hall');
  return {innerWidth: innerWidth, innerHeight: innerHeight, dpr: devicePixelRatio,
    mode: (typeof mode !== 'undefined') ? String(mode) : null,
    hallHidden: hall ? hall.hidden : null,
    hallVar: hall ? getComputedStyle(hall).getPropertyValue('--offline-banner-height').trim() : '',
    adLoaded: !!window.__emuAdLoaded, adSize: window.__emuAdSize || null,
    adFailed: window.__emuAdFailed || '', bannerEventH: window.__emuBannerH || 0,
    adHookErr: window.__emuAdHookErr || '',
    plugins: (window.Capacitor && Capacitor.Plugins) ? Object.keys(Capacitor.Plugins) : [],
    appPlugin: !!(window.Capacitor && Capacitor.Plugins && Capacitor.Plugins.App),
    musicPlaying: window.MizuTitleMusic ? MizuTitleMusic.playing() : null,
    count: (document.getElementById('count') || {}).textContent || '',
    footerBtns: Array.from(document.querySelectorAll('.hall-footer button, .hall-cue')).map(e =>
      ({t: (e.innerText || '').trim().slice(0, 20), rect: r(e)})),
    jsErrors: window.__emuErrors || []};
})()"""

def touch_tap(cdp, x, y):
    cdp.call("Input.dispatchTouchEvent", {"type": "touchStart",
             "touchPoints": [{"x": float(x), "y": float(y), "id": 1}]})
    time.sleep(0.09)
    cdp.call("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

def scenario_starry2(cdp):
    """2026-12-19, main 3dd8eb9, 360dp. Order matters: tutorial BEFORE the
    hall (the hall first raster froze the emulator on 2026-12-18 night),
    pause->quit is the hall entrance, back button last (it may exit)."""
    st = cdp.ev_safe(LIGHT_JS, {}) or {}
    screenshot("02-cover.png")
    record("cover / plugins / size", "INFO", st)
    record("360dp width", "PASS" if st.get("innerWidth") == 360 else "INFO",
           "inner=%sx%s dpr=%s" % (st.get("innerWidth"), st.get("innerHeight"), st.get("dpr")))
    # title song signal (analyser tap, same method as 2026-12-18 night)
    setup = cdp.ev_safe("""(() => {
      if (typeof ctx === 'undefined' || !ctx) return {err: 'no ctx'};
      if (!window.__emuAnalyser) {
        const an = ctx.createAnalyser(); an.fftSize = 2048;
        master.connect(an); window.__emuAnalyser = an;
        window.__emuOsc = 0;
        const orig = ctx.createOscillator.bind(ctx);
        ctx.createOscillator = () => { window.__emuOsc++; return orig(); };
      }
      return {state: ctx.state, t: ctx.currentTime, masterGain: master.gain.value,
        playing: window.MizuTitleMusic ? MizuTitleMusic.playing() : null,
        shouldPlay: window.MizuTitleMusic ? MizuTitleMusic.shouldPlay() : null,
        notes: window.MizuTitleMusic ? MizuTitleMusic.notes() : null,
        coverMuted: (typeof coverMuted !== 'undefined') ? coverMuted : null,
        mode: (typeof mode !== 'undefined') ? mode : null};
    })()""", {"err": "ev-err"})
    record("webaudio setup", "INFO", setup)
    samples = []
    for i in range(17):
        s = cdp.ev_safe("""(() => { const an = window.__emuAnalyser; if (!an) return null;
          const buf = new Float32Array(an.fftSize); an.getFloatTimeDomainData(buf);
          let sum = 0, mx = 0;
          for (const v of buf) { sum += v * v; mx = Math.max(mx, Math.abs(v)); }
          return {rms: Math.sqrt(sum / buf.length), max: mx, t: ctx.currentTime,
            state: ctx.state, notes: MizuTitleMusic.notes(), osc: window.__emuOsc,
            playing: MizuTitleMusic.playing()}; })()""", None)
        if s: samples.append(s)
        time.sleep(0.5)
    if len(samples) >= 2:
        a, b = samples[0], samples[-1]; dt = b["t"] - a["t"]
        max_rms = max(s["rms"] for s in samples); max_peak = max(s["max"] for s in samples)
        nz = sum(1 for s in samples if s["rms"] > 0.0005)
        notes_rate = (b["notes"] - a["notes"]) / dt if dt > 0 else 0
        osc_rate = (b["osc"] - a["osc"]) / dt if dt > 0 else 0
        record("title song signal (analyser RMS)",
               "PASS" if (max_rms > 0.001 and nz >= len(samples) // 2) else "FAIL",
               "samples=%d nonzeroRMS=%d maxRMS=%.5f maxPeak=%.4f ctx %s t %.2f->%.2f playing=%s" % (
                   len(samples), nz, max_rms, max_peak, b["state"], a["t"], b["t"], b["playing"]))
        record("title song single scheduler",
               "PASS" if (4.0 <= notes_rate <= 9.0 and 18 <= osc_rate <= 45) else "FAIL",
               "notes %.1f/s (design ~6.5), osc %.1f/s (design ~30) over %.1fs" % (notes_rate, osc_rate, dt))
    else:
        record("title song signal (analyser RMS)", "SKIP", "samples=%s setup=%s" % (samples, setup))
    # stage 1 panel
    t0 = time.time()
    r = click_sel(cdp, "#cover-continue")
    record("click #cover-continue", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    panel = wait_for(cdp, """(() => { const p = document.getElementById('panel');
      const s = document.getElementById('start');
      if (!p || p.hidden || !s) return null;
      return {title: (document.getElementById('title') || {}).textContent || '',
              start: s.textContent, mode: (typeof mode !== 'undefined') ? mode : null}; })()""",
      25, "stage1 panel")
    record("stage1 panel shown", "PASS" if panel else "FAIL",
           "%.1fs %s" % (time.time() - t0, panel))
    time.sleep(2); screenshot("03-stage1-panel.png")
    pads = cdp.ev_safe("""(() => Array.from(document.querySelectorAll('.pad')).map(e => {
      const b = e.getBoundingClientRect();
      return {lane: e.dataset.lane, t: (e.innerText || '').replace(/\\s+/g, ''),
              top: Math.round(b.top), bottom: Math.round(b.bottom),
              left: Math.round(b.left), right: Math.round(b.right)}; }))()""", None)
    if pads:
        tops = sorted(set(p["top"] for p in pads))
        record("pads one row at 360dp", "PASS" if len(tops) == 1 and len(pads) == 8 else "FAIL",
               "n=%d distinctTops=%s pads=%s" % (len(pads), tops, pads))
    else:
        record("pads one row at 360dp", "SKIP", "no pads read")
    # tutorial: guide, finger, real touch taps
    r = click_sel(cdp, "#start")
    record("click #start", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    guide = wait_for(cdp, "!document.getElementById('guide').hidden", 40, "guide")
    record("tutorial guide shown", "PASS" if guide else "FAIL", "guide=%s" % bool(guide))
    if guide: screenshot("04-guide-approach.png")
    hits_done = 0
    for n in (1, 2, 3):
        fing = wait_for(cdp, """(() => { const f = document.getElementById('guide-finger');
          if (!f || f.hidden) return null;
          const lane = +f.dataset.lane;
          const fr = f.getBoundingClientRect();
          const pr = document.querySelectorAll('.pad')[lane].getBoundingClientRect();
          return {lane: lane, tipX: fr.left + 28, tipY: fr.top + 8,
                  padX: pr.left + pr.width / 2, padY: pr.top + pr.height / 2,
                  bubble: document.getElementById('guide-bubble').hidden ? '' :
                          document.getElementById('guide-bubble').textContent,
                  count: document.getElementById('count').textContent}; })()""",
          45 if n == 1 else 30, "finger note %d" % n)
        if not fing:
            record("tutorial finger note %d" % n, "SKIP" if n > 1 else "FAIL", "finger never shown")
            break
        dx = abs(fing["tipX"] - fing["padX"]); dy = abs(fing["tipY"] - fing["padY"])
        record("tutorial finger note %d fingertip==pad centre" % n,
               "PASS" if dx < 2 and dy < 2 else "FAIL",
               "dx=%.1f dy=%.1f %s" % (dx, dy, fing))
        if n == 1: screenshot("05-guide-finger-note1.png")
        before = fing["count"]
        try:
            touch_tap(cdp, fing["padX"], fing["padY"])
            tap_how = "CDP touch"
        except Exception as e:
            tap_how = "touch failed %r, DOM pointerdown" % (e,)
            cdp.ev_safe("""(() => { const p = document.querySelectorAll('.pad')[%d];
              p.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true})); return true; })()"""
              % fing["lane"])
        time.sleep(1.2)
        after = cdp.ev_safe("""(() => ({count: document.getElementById('count').textContent,
          bubble: document.getElementById('guide-bubble').hidden ? '' :
                  document.getElementById('guide-bubble').textContent,
          fingerHidden: document.getElementById('guide-finger').hidden,
          mode: (typeof mode !== 'undefined') ? mode : null}))()""", None)
        ok = bool(after and after["count"] != before)
        record("tutorial tap note %d advances" % n, "PASS" if ok else "FAIL",
               "%s count %r -> %s" % (tap_how, before, after))
        if n == 1: screenshot("06-after-note1.png")
        if not ok: break
        hits_done += 1
    # pause -> quit -> hall (timed)
    r = click_sel(cdp, ".pause")
    record("click .pause", "PASS" if str(r).startswith("clicked") else "FAIL", r)
    quit_vis = wait_for(cdp, """(() => { const q = document.getElementById('quit-run');
      return (q && !q.hidden) ? {t: q.textContent, mode: (typeof mode !== 'undefined') ? mode : null} : null; })()""",
      15, "pause quit")
    record("pause shows quit-to-hall", "PASS" if quit_vis else "FAIL", quit_vis)
    time.sleep(1); screenshot("07-pause.png")
    hall_ok = False
    if quit_vis:
        t0 = time.time()
        r = click_sel(cdp, "#quit-run")
        record("click #quit-run", "PASS" if str(r).startswith("clicked") else "FAIL", r)
        hall = wait_for(cdp, """(() => { const h = document.getElementById('hall');
          if (!h || h.hidden) return null;
          return {mode: (typeof mode !== 'undefined') ? mode : null,
                  doors: h.querySelectorAll('.hall-door').length}; })()""", 30, "hall DOM")
        dom_s = time.time() - t0
        record("hall DOM after quit", "PASS" if hall else "FAIL", "%.1fs %s" % (dom_s, hall))
        if hall:
            hall_ok = True
            raf = cdp.ev_safe("""(() => new Promise(res => { const t = performance.now();
              requestAnimationFrame(() => requestAnimationFrame(() =>
                res({doubleRafMs: Math.round(performance.now() - t)})));
              setTimeout(() => res({doubleRafMs: null, timeout: '15s'}), 15000); }))()""", None)
            record("hall first paint (double rAF)", "INFO" if raf else "SKIP",
                   "dom %.1fs raf=%s (swiftshader, not a real device)" % (dom_s, raf))
            screenshot("08-hall-early.png")
            st = cdp.ev_safe(LIGHT_JS, None)
            record("hall state early", "INFO", st)
            record("hall music continues (8d06785)",
                   "PASS" if (st or {}).get("musicPlaying") is True else
                   ("FAIL" if st else "SKIP"),
                   "MizuTitleMusic.playing()=%s" % (st or {}).get("musicPlaying"))
            # banner: test unit in CI copy; poll light, screenshot whatever happens
            deadline = time.time() + 60; st = st or {}
            while time.time() < deadline and not st.get("adLoaded"):
                time.sleep(3)
                s2 = cdp.ev_safe(LIGHT_JS, None)
                if s2: st = s2
                if st.get("adFailed"): break
            time.sleep(3); screenshot("09-hall-banner.png")
            s3 = cdp.ev_safe(LIGHT_JS, None)
            if s3: st = s3
            loaded = bool(st.get("adLoaded"))
            record("banner ad loaded (SDK event, CI test unit)",
                   "PASS" if loaded else ("FAIL" if st else "SKIP"),
                   "adLoaded=%s adSize=%s adFailed=%s bannerEventH=%s hallVar=%r" % (
                       st.get("adLoaded"), st.get("adSize"), st.get("adFailed"),
                       st.get("bannerEventH"), st.get("hallVar")))
            real_h = ((st.get("adSize") or {}).get("height") or st.get("bannerEventH") or 0)
            m = re.match(r"([\d.]+)", st.get("hallVar") or "")
            reserve = float(m.group(1)) if m else 0
            if loaded and real_h:
                top = st["innerHeight"] - real_h
                btns = [b for b in st.get("footerBtns", []) if b.get("rect")]
                bad = [b for b in btns if b["rect"]["bottom"] > top + 1]
                record("hall banner reserve + footer clear",
                       "PASS" if (reserve + 1 >= real_h and not bad) else "FAIL",
                       "SDK height=%s reserve=%s bannerTop=%.0f footer=%s overlapping=%s" % (
                           real_h, reserve, top, btns, bad))
            else:
                record("hall banner reserve + footer clear", "SKIP",
                       "loaded=%s real_h=%s reserve=%s footer=%s -- screenshot only" % (
                           loaded, real_h, reserve, st.get("footerBtns")))
    st = cdp.ev_safe(LIGHT_JS, None)
    record("js errors before back button",
           "SKIP" if st is None else ("FAIL" if st.get("jsErrors") else "PASS"),
           (st or {}).get("jsErrors") or ("none" if st else "JS unresponsive"))
    # Android back button, last: no @capacitor/app in this shell, so the
    # OS default is expected. Measure it, do not assume it.
    fg0 = shell("dumpsys activity activities | grep -E 'topResumedActivity|ResumedActivity' | head -3", timeout=30)
    pid0 = pid()
    shell("input keyevent 4", timeout=30)
    time.sleep(4)
    pid1 = pid()
    fg1 = shell("dumpsys activity activities | grep -E 'topResumedActivity|ResumedActivity' | head -3", timeout=30)
    screenshot("10-after-back.png")
    record("android back button default (no @capacitor/app)", "INFO",
           "where=%s pid %s->%s foreground before=%r after=%r" % (
               "hall" if hall_ok else "not-hall", pid0, pid1, fg0[:300], fg1[:300]))
    return bool(pid1 and PKG in (fg1 or ""))


# ---------- 2026-12-20 starry retest (main 783ef89) ----------
# DOT conditions: OS-coordinate taps are the main judgement (strict +1 per
# tap, guide gone after 3 notes, 7 notes to the end); CDP touch and
# keyboard in separate fresh sessions; one same-pad input-switch case;
# every input event logged (time, active note/lane, pointerdown/click
# detail+pointerType, HIT before/after); interstitial 3 cases via an
# in-device mock of MizuAds.showInterstitialNow driving the real
# tryOfflineInterstitial -> adapter showOfflineAd path (NOT real SDK
# delivery). Hall is never entered (first raster is heavy on swiftshader).

INSTRUMENT_JS = """(() => {
  if (window.__evInstalled) return 'already';
  window.__evInstalled = true; window.__ev = [];
  const snap = () => { try { return {hits: hits, index: index, mode: mode,
    lane: (index < notes.length ? notes[index].lane : null),
    beat: (index < notes.length ? notes[index].beat : null), at: +at.toFixed(3)}; }
    catch (e) { return {err: String(e)}; } };
  const log = (phase, e) => {
    const pad = e.target && e.target.closest ? e.target.closest('.pad') : null;
    window.__ev.push({t: Math.round(performance.now()), wall: Date.now(), phase: phase,
      type: e.type, pointerType: e.pointerType || null,
      detail: (e.detail !== undefined ? e.detail : null), key: e.key || null,
      padLane: pad ? +pad.dataset.lane : null,
      target: (e.target && (e.target.id || e.target.className || e.target.tagName) || '').toString().slice(0, 40),
      x: e.clientX !== undefined ? Math.round(e.clientX) : null,
      y: e.clientY !== undefined ? Math.round(e.clientY) : null, state: snap()});
  };
  for (const t of ['pointerdown', 'click', 'keydown']) {
    document.addEventListener(t, e => log('capture-before', e), true);
    document.addEventListener(t, e => log('bubble-after', e), false);
  }
  window.__emuErrors = window.__emuErrors || [];
  return 'installed';
})()"""

STATE2_JS = """(() => {
  const r = e => { if (!e) return null; const b = e.getBoundingClientRect();
    return {l: +b.left.toFixed(1), t: +b.top.toFixed(1), w: +b.width.toFixed(1), h: +b.height.toFixed(1)}; };
  const g = document.getElementById('guide'), f = document.getElementById('guide-finger');
  const n = (typeof notes !== 'undefined' && index < notes.length) ? notes[index] : null;
  const pad = n ? document.querySelectorAll('.pad')[n.lane] : null;
  return {mode: mode, hits: hits, index: index, study: study, guideRun: guideRun,
    at: +at.toFixed(3), beats: +beats.toFixed(3), notes: notes.length,
    note: n ? {lane: n.lane, beat: n.beat} : null,
    waiting: !!(n && mode === 'run' && at >= n.beat - 0.001),
    count: document.getElementById('count').textContent,
    innerWidth: innerWidth, innerHeight: innerHeight, dpr: devicePixelRatio,
    guideHidden: g.hidden, guideRect: r(g), fingerHidden: f.hidden, fingerRect: r(f),
    fingerLane: f.dataset.lane !== undefined ? +f.dataset.lane : null,
    bubble: document.getElementById('guide-bubble').hidden ? '' :
            document.getElementById('guide-bubble').textContent,
    padRect: r(pad),
    pads: Array.from(document.querySelectorAll('.pad')).map(e => r(e)),
    evCount: (window.__ev || []).length, jsErrors: window.__emuErrors || []};
})()"""

def _poll(cdp, pred, seconds, label, step=0.4):
    deadline = time.time() + seconds; st = None
    while time.time() < deadline:
        st = cdp.ev_safe(STATE2_JS, None)
        if st and pred(st): return st
        time.sleep(step)
    print("poll timeout %s last=%s" % (label, {k: (st or {}).get(k) for k in ('mode','hits','index','at','note','waiting')}), flush=True)
    return st

def _events_since(cdp, n):
    return cdp.ev_safe("(window.__ev || []).slice(%d)" % int(n), []) or []

def scenario_starry_retest(cdp):
    t_start = time.time()
    env = {"api": shell("getprop ro.build.version.sdk"), "release": shell("getprop ro.build.version.release"),
           "webview": shell("dumpsys package com.google.android.webview | grep -m1 versionName"),
           "wm": shell("wm size") + " / " + shell("wm density"),
           "model": shell("getprop ro.product.model"),
           "run": "%s/%s/actions/runs/%s" % (os.environ.get("GITHUB_SERVER_URL", ""),
                   os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GITHUB_RUN_ID", "")),
           "sha": os.environ.get("GITHUB_SHA", "")}
    record("device / build identity", "INFO", json.dumps(env, ensure_ascii=False))
    open(os.path.join(OUT, "env.json"), "w").write(json.dumps(env, indent=2))
    detail_log = {"env": env, "sessions": {}}
    calib = {}

    def calibrate(label):
        cdp.ev_safe("""(() => { const d = document.createElement('div'); d.id = '__calib';
          d.style.cssText = 'position:fixed;inset:0;z-index:99999;background:transparent';
          window.__calibHits = [];
          d.addEventListener('pointerdown', e => window.__calibHits.push(
            {x: e.clientX, y: e.clientY, pointerType: e.pointerType}));
          document.body.appendChild(d); return true; })()""")
        pts = [(270, 600), (810, 1800)]; got = []
        for (x, y) in pts:
            shell("input tap %d %d" % (x, y), timeout=30); time.sleep(1.2)
            got = cdp.ev_safe("window.__calibHits", []) or []
        cdp.ev_safe("document.getElementById('__calib')?.remove(); true")
        if len(got) < 2:
            record("OS tap calibration " + label, "FAIL", "overlay hits=%s" % got); return False
        (x1, y1), (x2, y2) = pts; a, b = got[0], got[1]
        sx = (x2 - x1) / (b["x"] - a["x"]); sy = (y2 - y1) / (b["y"] - a["y"])
        calib.update({"sx": sx, "sy": sy, "ox": x1 - a["x"] * sx, "oy": y1 - a["y"] * sy})
        record("OS tap calibration " + label, "PASS",
               "device %s->css %s, %s->css %s; scale x=%.3f y=%.3f offsetPx x=%.1f y=%.1f (status/insets included)"
               % (pts[0], a, pts[1], b, sx, sy, calib["ox"], calib["oy"]))
        return True

    def os_tap(css_x, css_y):
        x = round(css_x * calib["sx"] + calib["ox"]); y = round(css_y * calib["sy"] + calib["oy"])
        shell("input tap %d %d" % (x, y), timeout=30)
        return "adb input tap %d %d (css %.1f,%.1f)" % (x, y, css_x, css_y)

    KEYCODES = [29, 47, 32, 34, 38, 39, 40, 74]  # a s d f j k l ;
    KEYS = "asdfjkl;"
    def send_input(method, lane, pad):
        cx, cy = pad["l"] + pad["w"] / 2, pad["t"] + pad["h"] / 2
        if method == "os": return os_tap(cx, cy)
        if method == "cdp":
            touch_tap(cdp, cx, cy); return "CDP touch css %.1f,%.1f" % (cx, cy)
        if method == "key-adb":
            shell("input keyevent %d" % KEYCODES[lane], timeout=30)
            return "adb keyevent %d (%s)" % (KEYCODES[lane], KEYS[lane])
        if method == "key-cdp":
            for typ in ("keyDown", "keyUp"):
                cdp.call("Input.dispatchKeyEvent", {"type": typ, "key": KEYS[lane],
                         "code": "Key" + KEYS[lane].upper(), "text": KEYS[lane] if typ == "keyDown" else ""})
            return "CDP dispatchKeyEvent %s" % KEYS[lane]
        raise ValueError(method)

    def fresh(label, first=False):
        if not first:
            cdp.ev_safe("localStorage.clear(); sessionStorage.clear(); location.reload(); true")
            time.sleep(3)
            wait_for(cdp, "document.readyState === 'complete' && document.body.innerText.length > 0", 40, "reload " + label)
            time.sleep(2)
            if cdp.ev_safe("!!document.getElementById('agegate')", False):
                cdp.ev_safe("""(() => { document.getElementById('agegate-year').value = '1990';
                  const m = document.getElementById('agegate-month'), d = document.getElementById('agegate-day');
                  if (m) m.value = '1'; if (d) d.value = '1';
                  document.getElementById('agegate-confirm').click(); return true; })()""")
                wait_for(cdp, "!document.getElementById('agegate')", 15, "agegate " + label)
                time.sleep(1.5)
        record("instrument " + label, "INFO", cdp.ev_safe(INSTRUMENT_JS, "err"))
        if not calibrate(label): return False
        r = click_sel(cdp, "#cover-continue")
        panel = wait_for(cdp, """(() => { const p = document.getElementById('panel');
          return (p && !p.hidden) ? {mode: mode, title: (document.getElementById('title')||{}).textContent} : null; })()""",
          25, "panel " + label)
        record("stage1 panel " + label + " (DOM navigation only, not input under test)",
               "PASS" if panel else "FAIL", "%s %s" % (r, panel))
        if not panel: return False
        r = click_sel(cdp, "#start")
        st = _poll(cdp, lambda s: s["mode"] == "run", 20, "run " + label)
        record("stage1 run " + label, "PASS" if st and st["mode"] == "run" else "FAIL",
               "%s mode=%s study=%s guideRun=%s notes=%s beats=%s inner=%sx%s dpr=%s" % (
                   r, (st or {}).get("mode"), (st or {}).get("study"), (st or {}).get("guideRun"),
                   (st or {}).get("notes"), (st or {}).get("beats"), (st or {}).get("innerWidth"),
                   (st or {}).get("innerHeight"), (st or {}).get("dpr")))
        return bool(st and st["mode"] == "run")

    def run_notes(label, method, n_notes=7, wrong_first=False, main=False, shots=None):
        log = []; detail_log["sessions"][label] = log; ok_all = True; method_used = method
        for n in range(1, n_notes + 1):
            st = _poll(cdp, lambda s: s["waiting"] and s["index"] == n - 1, 45, "%s note %d waiting" % (label, n))
            if not st or not st["waiting"] or st["index"] != n - 1:
                record("%s note %d reaches the line and waits" % (label, n), "FAIL",
                       {k: (st or {}).get(k) for k in ("mode", "hits", "index", "at", "note", "waiting")})
                return False
            lane, pad = st["note"]["lane"], st["padRect"]
            if n <= 3:
                g, f = st["guideRect"], st["fingerRect"]
                shown = (not st["guideHidden"] and not st["fingerHidden"] and g and f and pad
                         and g["w"] > 0 and g["h"] > 0 and f["w"] > 0 and f["h"] > 0 and pad["w"] > 0 and pad["h"] > 0)
                if shown:
                    dx = abs((f["l"] + 28) - (pad["l"] + pad["w"] / 2))
                    dy = abs((f["t"] + 8) - (pad["t"] + pad["h"] / 2))
                    record("%s guide note %d fingertip==pad centre (parent+finger+pad positive)" % (label, n),
                           "PASS" if dx < 2 and dy < 2 and st["fingerLane"] == lane else "FAIL",
                           "dx=%.1f dy=%.1f fingerLane=%s lane=%s bubble=%r" % (dx, dy, st["fingerLane"], lane, st["bubble"]))
                else:
                    record("%s guide note %d shown" % (label, n), "FAIL",
                           "guideHidden=%s fingerHidden=%s guide=%s finger=%s pad=%s" % (
                               st["guideHidden"], st["fingerHidden"], g, f, pad)); ok_all = False
            if shots and n == 1: screenshot(shots + "-guide-note1.png")
            if wrong_first and n == 1:
                wl = (lane + 3) % 8; ev0 = st["evCount"]
                how = send_input("os", wl, st["pads"][wl]); time.sleep(1.6)
                s2 = cdp.ev_safe(STATE2_JS, {}) or {}
                evs = _events_since(cdp, ev0)
                record("%s wrong pad OS tap = +0 (design: miss notice, note keeps waiting)" % label,
                       "PASS" if s2.get("hits") == 0 and s2.get("index") == 0 else "FAIL",
                       "%s wrongLane=%d hits=%s index=%s events=%s" % (how, wl, s2.get("hits"), s2.get("index"),
                           json.dumps([e for e in evs if e["padLane"] is not None], ensure_ascii=False)[:700]))
                log.append({"wrong": wl, "how": how, "events": evs, "after": {k: s2.get(k) for k in ("hits", "index")}})
                st = cdp.ev_safe(STATE2_JS, st) or st; pad = st["padRect"]
            ev0 = (cdp.ev_safe(STATE2_JS, st) or st)["evCount"]; before = st["hits"]
            how = send_input(method_used, lane, pad)
            s2 = _poll(cdp, lambda s: s["hits"] != before, 6, "%s note %d advance" % (label, n), step=0.3)
            if method_used == "key-adb" and (not s2 or s2["hits"] == before):
                evs = _events_since(cdp, ev0)
                record("%s adb keyevent reached the game" % label, "SKIP",
                       "no advance; keydown events=%s -- falling back to CDP dispatchKeyEvent for the keyboard session"
                       % json.dumps([e for e in evs if e["type"] == "keydown"], ensure_ascii=False)[:400])
                method_used = "key-cdp"
                st = cdp.ev_safe(STATE2_JS, st) or st; ev0 = st["evCount"]
                how = send_input(method_used, lane, st["padRect"])
                s2 = _poll(cdp, lambda s: s["hits"] != before, 6, "%s note %d advance cdp-key" % (label, n), step=0.3)
            # settle until the next note is waiting (or done) + 1.2s, so a
            # delayed echo landing in the next window is caught, not missed
            if n < 7:
                _poll(cdp, lambda s: s["waiting"] or s["mode"] == "done", 20, "%s settle %d" % (label, n), step=0.3)
            else:
                _poll(cdp, lambda s: s["mode"] == "done", 25, "%s done" % label, step=0.4)
            time.sleep(1.2)
            s3 = cdp.ev_safe(STATE2_JS, {}) or {}
            evs = _events_since(cdp, ev0)
            pad_evs = [e for e in evs if e["padLane"] is not None or e["type"] == "keydown"]
            strict = s3.get("hits") == before + 1
            record("%s note %d strict +1" % (label, n), "PASS" if strict else "FAIL",
                   "%s lane=%d HIT %d->%s (after settle) index=%s mode=%s events=%s" % (
                       how, lane, before, s3.get("hits"), s3.get("index"), s3.get("mode"),
                       json.dumps(pad_evs, ensure_ascii=False)[:900]))
            log.append({"note": n, "lane": lane, "how": how, "before": before,
                        "after": s3.get("hits"), "index": s3.get("index"), "mode": s3.get("mode"),
                        "guideHidden": s3.get("guideHidden"), "events": evs})
            if not strict:
                ok_all = False
                if s3.get("hits", before) == before: return False
                # advanced by more than 1: keep going from the real index if possible
                if s3.get("index", n) != n:
                    record("%s session cannot continue cleanly" % label, "FAIL",
                           "expected index %d, real %s" % (n, s3.get("index"))); return False
            if n == 3:
                record("%s guide gone after 3 notes" % label,
                       "PASS" if s3.get("guideHidden") else "FAIL",
                       "guideHidden=%s fingerHidden=%s index=%s" % (s3.get("guideHidden"), s3.get("fingerHidden"), s3.get("index")))
                if shots: screenshot(shots + "-after-note3.png")
        st = cdp.ev_safe(STATE2_JS, {}) or {}
        if n_notes == 7:
            record("%s 7 notes complete" % label,
                   "PASS" if st.get("hits") == 7 and st.get("mode") == "done" else "FAIL",
                   "hits=%s mode=%s count=%r method=%s" % (st.get("hits"), st.get("mode"), st.get("count"), method_used))
            if shots: screenshot(shots + "-done.png")
        return ok_all

    # 1) OS main judgement
    screenshot("02-cover.png")
    if fresh("OS", first=True):
        run_notes("OS-tap", "os", wrong_first=True, main=True, shots="03-os")
    # 2) CDP touch, separate fresh session (not a device pass)
    if time.time() - t_start < 900 and fresh("CDP"):
        run_notes("CDP-touch", "cdp", shots="04-cdp")
    else:
        record("CDP-touch session", "SKIP", "time budget or fresh-state failure, elapsed %.0fs" % (time.time() - t_start))
    # 3) keyboard (game: window keydown 'asdfjkl;' -> play(k))
    if time.time() - t_start < 900 and fresh("KEY"):
        run_notes("keyboard", "key-adb", shots="05-key")
    else:
        record("keyboard session", "SKIP", "time budget or fresh-state failure, elapsed %.0fs" % (time.time() - t_start))
    # 4) same pad, OS tap immediately followed by CDP touch
    if time.time() - t_start < 1000 and fresh("SWITCH"):
        st = _poll(cdp, lambda s: s["waiting"] and s["index"] == 0, 45, "switch note1")
        if st and st["waiting"]:
            lane, pad, ev0 = st["note"]["lane"], st["padRect"], st["evCount"]
            how1 = send_input("os", lane, pad)
            how2 = send_input("cdp", lane, pad)  # immediately, same pad, other input path
            _poll(cdp, lambda s: s["waiting"] or s["mode"] == "done", 20, "switch settle", step=0.3)
            time.sleep(1.5)
            s3 = cdp.ev_safe(STATE2_JS, {}) or {}
            evs = _events_since(cdp, ev0)
            record("switch same pad OS tap -> immediate CDP touch stays +1",
                   "PASS" if s3.get("hits") == 1 else "FAIL",
                   "%s then %s lane=%d (next note is the same lane) HIT 0->%s index=%s events=%s" % (
                       how1, how2, lane, s3.get("hits"), s3.get("index"),
                       json.dumps([e for e in evs if e["padLane"] is not None], ensure_ascii=False)[:900]))
            detail_log["sessions"]["switch"] = [{"how": [how1, how2], "after": s3.get("hits"), "events": evs}]
            screenshot("06-switch.png")
        else:
            record("switch case", "SKIP", "note 1 never waited")
    else:
        record("switch session", "SKIP", "time budget or fresh-state failure, elapsed %.0fs" % (time.time() - t_start))

    # 5) interstitial 3 cases: in-device mock, real code path, NOT real SDK
    ad_js = """(async () => {
      const out = {hasMizuAds: !!(window.MizuAds && window.MizuAds.showInterstitialNow),
        ageBlocked: !!(window.MizuAgeGate && window.MizuAgeGate.interstitialBlocked &&
                       window.MizuAgeGate.interstitialBlocked()), cases: {}};
      if (!out.hasMizuAds) return out;
      const orig = window.MizuAds.showInterstitialNow;
      const sleep = ms => new Promise(r => setTimeout(r, ms));
      const mocks = {
        nostock: done => { if (done) done(); return false; },          // real no-stock form
        asyncfail: done => { setTimeout(() => done && done(), 300); return true; },
        shownclosed: done => { setTimeout(() => done && done(), 900); return true; }};
      let seq = 0;
      for (const name of Object.keys(mocks)) {
        seq++;
        document.querySelectorAll('dialog[open]').forEach(d => { try { d.close(); } catch (e) {} });
        windowNo = 6; study = false; guideRun = false; mode = 'done';
        hits = requiredHits(6); adBusy = false; lastMockAdMonotonic = -Infinity;
        turnAt = performance.now() + seq * 100000;
        const old = Date.now() - 120000;
        localStorage.setItem(AD_DEMO_KEY, JSON.stringify(
          {seen: [adSongIds.get(3), adSongIds.get(4)], last: old}));
        window.MizuAds.showInterstitialNow = mocks[name];
        let nav = 0; const go = () => { nav++; };
        const t0 = Date.now();
        const taken = tryOfflineInterstitial(go);
        if (!taken) go();                       // exactly the real caller form
        await sleep(1800);
        out.cases[name] = {taken: taken, nav: nav, oldLast: old, t0: t0,
          schedule: JSON.parse(localStorage.getItem(AD_DEMO_KEY) || 'null'),
          adBusy: adBusy, song: adSongIds.get(6)};
      }
      window.MizuAds.showInterstitialNow = orig;
      return out;
    })()"""
    ad = cdp.ev_safe(ad_js, None)
    detail_log["ads"] = ad
    record("interstitial mock setup (in-device mock, NOT real SDK delivery)", "INFO",
           json.dumps(ad, ensure_ascii=False)[:600] if ad else "eval failed")
    if ad and ad.get("cases"):
        c = ad["cases"]
        a = c.get("nostock", {}); s = a.get("schedule") or {}
        record("ad case A no stock (sync false): nav once, credit carried, last unchanged",
               "PASS" if a.get("nav") == 1 and len(s.get("seen", [])) == 3 and s.get("last") == a.get("oldLast") else "FAIL",
               json.dumps(a, ensure_ascii=False))
        b = c.get("asyncfail", {}); s = b.get("schedule") or {}
        carried = len(s.get("seen", [])) == 3 and s.get("last") == b.get("oldLast")
        record("ad case B accepted then async SDK failure before display: nav once",
               "PASS" if b.get("nav") == 1 else "FAIL", json.dumps(b, ensure_ascii=False))
        record("ad case B credit (criterion: no display = 1 owed carried, last not advanced)",
               "PASS" if carried else "FAIL",
               "seen=%s last=%s oldLast=%s -- %s" % (s.get("seen"), s.get("last"), b.get("oldLast"),
                   "carried" if carried else "CONSUMED without display (started=true path has no restore)"))
        d = c.get("shownclosed", {}); s = d.get("schedule") or {}
        record("ad case C shown and closed (mock): nav once, credit cleared, last stamped",
               "PASS" if d.get("nav") == 1 and len(s.get("seen", [])) == 0 and (s.get("last") or 0) >= (d.get("t0") or 0) else "FAIL",
               json.dumps(d, ensure_ascii=False) + " NOTE: B and C are indistinguishable at the showInterstitialNow(done) interface")
    else:
        record("ad cases", "SKIP", "MizuAds/showInterstitialNow unavailable in device: %s" % ad)
    screenshot("07-ad-end.png")
    st = cdp.ev_safe(STATE2_JS, None)
    record("js errors (retest)", "SKIP" if st is None else ("FAIL" if st.get("jsErrors") else "PASS"),
           (st or {}).get("jsErrors") or "none")
    detail_log["elapsed_s"] = round(time.time() - t_start, 1)
    json.dump(detail_log, open(os.path.join(OUT, "retest-detail.json"), "w"), ensure_ascii=False, indent=2)
    return True


def main():
    stage("install start")
    print(adb("install", "-r", "-t", APK, timeout=300), flush=True)
    stage("install done")
    adb("logcat", "-c")
    if CFG.get("requestLandscape"):
        shell("settings put system accelerometer_rotation 0"); shell("settings put system user_rotation 1"); time.sleep(2)
        stage("landscape rotation requested (user_rotation=1)")
    # 1080px at 480dpi = 360dp: the width the 1-row pad fix targets
    shell("wm density 480"); time.sleep(2)
    stage("wm size/density: %s / %s" % (shell("wm size"), shell("wm density")))
    import shutil
    for src, dst in (("android/app/src/main/res/mipmap-xxxhdpi/ic_launcher.png", "icon-xxxhdpi.png"),
                     ("android/app/src/main/res/mipmap-xxxhdpi/ic_launcher_foreground.png", "icon-foreground.png"),
                     ("android/app/src/main/res/drawable-port-xxxhdpi/splash.jpg", "splash-port.jpg")):
        try: shutil.copy(src, os.path.join(OUT, dst))
        except Exception as e: print("asset copy", src, repr(e), flush=True)
    open(os.path.join(OUT, "manifest.txt"), "w").write(
        shell("dumpsys package %s | grep -E 'versionName|versionCode|VIBRATE|INTERNET|targetSdk' | head -20" % PKG, timeout=60))
    start_logcat_stream()
    threading.Thread(target=_monitor, daemon=True).start()
    stage("am start")
    shell("am start -n %s/%s" % (PKG, CFG.get("activity", ".MainActivity")))
    time.sleep(1.2); screenshot("00a-splash.png")
    time.sleep(7)
    p = pid(); record("launch", "PASS" if p else "FAIL", "pid=%s" % p)
    if not p: return finish()
    screenshot("00-launch.png")
    cdp = CDP(); cdp.call("Runtime.enable")
    cdp.ev("""(() => { window.__emuErrors = window.__emuErrors || [];
      addEventListener('error', e => window.__emuErrors.push(String(e.message)));
      addEventListener('unhandledrejection',
        e => window.__emuErrors.push('rejection:' + String(e.reason && e.reason.message || e.reason)));
      document.addEventListener('mizuBannerSize', e => { window.__emuBannerH = (e.detail && e.detail.height) || 0; });
      try { const A = Capacitor.Plugins.AdMob;
        A.addListener('bannerAdLoaded', () => { window.__emuAdLoaded = true; });
        A.addListener('bannerAdSizeChanged', z => { window.__emuAdSize = z; });
        A.addListener('bannerAdFailedToLoad', e => { window.__emuAdFailed = JSON.stringify(e); });
      } catch (e) { window.__emuAdHookErr = String(e); }
      return true; })()""")
    wait_for(cdp, "document.readyState === 'complete' && document.body.innerText.length > 0", 40, "first paint")
    time.sleep(3)
    st = cdp.ev(STATE_JS); screenshot("01-first-launch.png")
    record("first launch state", "INFO", json.dumps(st, ensure_ascii=False)[:1200])
    if CFG.get("ageGate"):
        present = st.get("ageGate") or wait_for(cdp, "!!document.getElementById('agegate')", 15, "age gate")
        record("age gate on first launch", "PASS" if present else "FAIL", "present=%s" % bool(present))
        if present:
            cdp.ev_safe("""(() => { document.getElementById('agegate-year').value = '1990';
              const m = document.getElementById('agegate-month'), d = document.getElementById('agegate-day');
              if (m) m.value = '1'; if (d) d.value = '1';
              document.getElementById('agegate-confirm').click(); return true; })()""")
            gone = wait_for(cdp, "!document.getElementById('agegate')", 15, "age gate gone")
            record("age gate passable", "PASS" if gone else "FAIL", "")
    else:
        record("age gate absent (by design)", "PASS" if not st.get("ageGate") else "FAIL",
               "ageGate present=%s" % st.get("ageGate"))
    time.sleep(3)
    st = cdp.ev(STATE_JS)
    text = st.get("visibleText") or ""
    ok = str(st.get("navigatorLanguage") or "").lower().startswith("ja") and bool(JA.search(text))
    record("japanese device opens in japanese (no language tap)", "PASS" if ok else "FAIL",
           "nav=%s lang=%s title=%r text=%r" % (st.get("navigatorLanguage"), st.get("lang"), st.get("docTitle"), text[:240]))
    scen = CFG["scenario"]
    still_fg = True
    if scen == "starry-retest": still_fg = scenario_starry_retest(cdp)
    elif scen == "starry": still_fg = scenario_starry2(cdp)
    elif scen == "truck": scenario_truck(cdp)
    elif scen == "ouchi": scenario_ouchi(cdp)
    else: record("scenario", "FAIL", "unknown " + scen)
    st = cdp.ev_safe(LIGHT_JS, None) if still_fg else None
    if st is None:
        record("js errors during drive", "SKIP",
               "app not foreground after back button or JS unresponsive; see logcat console errors")
    else:
        record("js errors during drive", "FAIL" if st.get("jsErrors") else "PASS", st.get("jsErrors") or "none")
    record("process after back button", "INFO", "pid=%s foreground=%s" % (pid(), still_fg))
    open(os.path.join(OUT, "dumpsys-activity-top.txt"), "w").write(shell("dumpsys activity top", timeout=60)[:60000])
    finish()

def finish():
    try: screenshot("99-final.png")
    except Exception: pass
    _monitor_stop.set()
    log = adb("logcat", "-d", "-v", "time", timeout=30)
    open(os.path.join(OUT, "logcat.txt"), "w").write(log)
    if _logcat_proc is not None:
        _logcat_proc.terminate()
        try: _logcat_proc.wait(timeout=5)
        except Exception: _logcat_proc.kill()
    stream = ""
    sp = os.path.join(OUT, "logcat-stream.txt")
    if os.path.exists(sp): stream = open(sp, errors="replace").read()
    src = "dump"
    if len(stream) > len(log): log, src = stream, "stream"
    stage("logcat analysed from %s (%d bytes)" % (src, len(log)))
    interesting = [ln for ln in log.splitlines() if re.search(
        r"FATAL EXCEPTION|AndroidRuntime|chromium|CONSOLE|Ads|AdMob|MediaPlayer|Capacitor|ANR|am_anr", ln)]
    open(os.path.join(OUT, "logcat-interesting.txt"), "w").write("\n".join(interesting[-800:]))
    fatal = [ln for ln in log.splitlines() if "FATAL EXCEPTION" in ln]
    if not log.strip():
        record("logcat fatal", "SKIP", "logcat empty (dump and stream) - unjudged")
    else:
        record("logcat fatal", "FAIL" if fatal else "PASS", "src=%s %s" % (src, fatal[:3] or "none"))
    console_err = [ln for ln in log.splitlines() if "CONSOLE" in ln and re.search(r"error|Error|Uncaught", ln)]
    record("logcat console errors", "INFO", "%d lines: %s" % (len(console_err), console_err[:3]))
    json.dump({"config": CFG, "results": results}, open(os.path.join(OUT, "report.json"), "w"), ensure_ascii=False, indent=2)
    lines = ["# Emulator check - " + CFG["title"], ""]
    for r in results: lines.append("- **%s** %s - %s" % (r["status"], r["check"], r["detail"]))
    open(os.path.join(OUT, "report.md"), "w").write("\n".join(lines) + "\n")
    fails = [r for r in results if r["status"] == "FAIL"]
    print("\n%d checks, %d FAIL" % (len(results), len(fails)), flush=True)
    sys.exit(1 if fails else 0)

if __name__ == "__main__":
    try: main()
    except Exception as e:
        record("driver", "FAIL", repr(e)); finish()
