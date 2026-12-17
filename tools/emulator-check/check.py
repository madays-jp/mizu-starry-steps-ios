#!/usr/bin/env python3
"""Group-D emulator check, adapted from the proven golf base (2026-12-17).
Config-driven: age gate type, steps, banner position/reserve, BGM ids.
Debug APK only; CI test ads; no secrets."""
import json, os, re, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json")))
OUT = os.environ.get("CHECK_OUT", "emulator-out"); APK = sys.argv[1]; PKG = CFG["package"]
os.makedirs(OUT, exist_ok=True); results = []

def record(name, status, detail=""):
    results.append({"check": name, "status": status, "detail": str(detail)[:1400]})
    print(f"[{status}] {name}: {detail}", flush=True)
def adb(*a, timeout=120, binary=False):
    r = subprocess.run(["adb", *a], capture_output=True, timeout=timeout)
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")
def shell(c, timeout=60): return adb("shell", c, timeout=timeout).strip()
def shot(name):
    d = adb("exec-out", "screencap", "-p", binary=True)
    open(os.path.join(OUT, name), "wb").write(d); print("shot", name, len(d), flush=True)
def pid():
    o = shell(f"pidof {PKG}"); return o.split()[0] if o else None

class CDP:
    def __init__(self):
        import websocket; self.m = websocket; self.seq = 0; self.connect()
    def connect(self):
        dl = time.time() + 180; last = ""
        while time.time() < dl:
            socks = re.findall(r"@(webview_devtools_remote_\d+)", shell("cat /proc/net/unix"))
            ap = pid()
            socks = [x for x in set(socks) if not ap or x.endswith("_"+ap)]  # only this app, not a frozen system WebView
            for sock in socks:
                adb("forward", "--remove", "tcp:9222"); adb("forward", "tcp:9222", f"localabstract:{sock}")
                try:
                    with urllib.request.urlopen("http://127.0.0.1:9222/json", timeout=5) as r: pages = json.loads(r.read())
                    pages = [p for p in pages if p.get("webSocketDebuggerUrl")]
                    if pages:
                        print("CDP", pages[0].get("url"), flush=True)
                        self.ws = self.m.create_connection(pages[0]["webSocketDebuggerUrl"], timeout=60, suppress_origin=True); return
                except Exception as e: last = str(e)
            time.sleep(2)
        raise RuntimeError(f"CDP never came up ({last})")
    def call(self, method, params=None):
        self.seq += 1; mid = self.seq
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid: return msg
    def ev(self, expr):
        try:
            msg = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        except Exception as e:
            print("CDP lost, reconnecting:", e, flush=True); time.sleep(5); self.connect()
            msg = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        res = msg.get("result", {})
        if "exceptionDetails" in res: raise RuntimeError(json.dumps(res["exceptionDetails"])[:400])
        return res.get("result", {}).get("value")

def wait_for(cdp, expr, sec, label):
    dl = time.time() + sec; val = None
    while time.time() < dl:
        try: val = cdp.ev(expr)
        except Exception as e: val = f"err:{e}"
        if val: return val
        time.sleep(1.5)
    print(f"timeout {label} last={val!r}", flush=True); return None

STATE_JS = """(() => {
 const vis=e=>{if(!e)return false;const r=e.getBoundingClientRect(),s=getComputedStyle(e);
   return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'&&+s.opacity>0;};
 const els=[...document.querySelectorAll('button,a,input,select,[role=button]')].filter(vis).map(e=>{
   const r=e.getBoundingClientRect();let fixed=false,n=e;
   while(n&&n!==document.body){const p=getComputedStyle(n).position;if(p==='fixed'){fixed=true;break;}n=n.parentElement;}
   return {id:e.id||'',cls:(e.className||'').toString().slice(0,40),t:(e.innerText||e.value||'').trim().slice(0,30),
     top:Math.round(r.top),bottom:Math.round(r.bottom),left:Math.round(r.left),right:Math.round(r.right),
     h:Math.round(r.height),fixed:fixed,disabled:!!e.disabled};})
   .filter(e=>e.bottom>0&&e.top<innerHeight);
 const vars={}; const cs=getComputedStyle(document.documentElement);
 for(const v of ['--mizu-banner-h','--sky-banner-h','--tsubo-banner-h','--offline-banner-height','--banner-h','--db-banner-h']) vars[v]=cs.getPropertyValue(v).trim();
 const hall=document.getElementById('hall'); if(hall) vars['hall:--offline-banner-height']=getComputedStyle(hall).getPropertyValue('--offline-banner-height').trim();
 let extra={};
 try{extra.boatBanner=window.__banner?window.__banner.state():null;}catch(e){}
 try{extra.tsuboAds=window.__tsuboAds?{height:__tsuboAds.height,view:__tsuboAds.view,vis:__tsuboAds.bannerVisible}:null;}catch(e){}
 try{extra.mizuBannerH=window.MizuBanner?window.MizuBanner.height:null;}catch(e){}
 try{extra.gameState=(typeof state!=='undefined'&&typeof state==='string')?state:null;}catch(e){extra.gameState=null;}
 try{extra.mode=(typeof mode!=='undefined')?String(mode):null;}catch(e){}
 try{extra.ctx=(typeof ctx!=='undefined'&&ctx)?{state:ctx.state,t:ctx.currentTime}:null;}catch(e){}
 try{extra.coverMuted=(typeof coverMuted!=='undefined')?coverMuted:null;}catch(e){}
 return {href:location.href,lang:document.documentElement.lang,navigatorLanguage:navigator.language,
  docTitle:document.title,innerWidth:innerWidth,innerHeight:innerHeight,dpr:devicePixelRatio,
  ageCommon:!!document.getElementById('agegate'),ageBoat:!!document.getElementById('mizuAgeGateYear'),
  bodyClass:document.body.className,vars:vars,extra:extra,
  text:(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,500),
  els:els.slice(0,60),bannerEvents:window.__emuBanner||[],jsErrors:window.__emuErrors||[]};
})()"""

def music(cdp):
    return cdp.ev("""(async () => { const p=window.Capacitor&&Capacitor.Plugins&&Capacitor.Plugins.NativeAudio;
      if(!p) return {plugin:false}; const out={plugin:true};
      for(const id of %s){ try{const r=await p.isPlaying({assetId:id}); out[id]=!!(r&&r.isPlaying);}
        catch(e){out[id]='err:'+(e&&e.message||e);} } return out; })()""" % json.dumps(CFG.get("bgmAssetIds", [])))

def judge_music(cdp, where, sec=18):
    if CFG.get("webaudio"):
        st = cdp.ev(STATE_JS); ex = st.get("extra", {})
        c = ex.get("ctx")
        # WebAudio: a running context whose clock advances is evidence, not proof of audible loop
        if c and c.get("state") == "running":
            time.sleep(2); st2 = cdp.ev(STATE_JS); c2 = (st2.get("extra", {}) or {}).get("ctx") or {}
            record(f"music {where} (WebAudio)", "INFO",
                   f"ctx running, clock {c.get('t')}->{c2.get('t')}, mode={ex.get('mode')} coverMuted={ex.get('coverMuted')} (audible loop not machine-proven)")
        else:
            record(f"music {where} (WebAudio)", "UNDECIDED", f"ctx={c} mode={ex.get('mode')} coverMuted={ex.get('coverMuted')}")
        return
    if not CFG.get("bgmAssetIds"): record(f"music {where}", "UNDECIDED", "no asset ids"); return
    dl = time.time() + sec; state = None
    while time.time() < dl:
        state = music(cdp); playing = [k for k in CFG["bgmAssetIds"] if (state or {}).get(k) is True]
        if len(playing) == 1: record(f"music {where}", "PASS", f"exactly one: {playing[0]} {state}"); return
        if len(playing) > 1: record(f"music {where}", "FAIL", f"OVERLAP {state}"); return
        time.sleep(2)
    record(f"music {where}", "FAIL", f"no track after {sec}s: {state}")

def px(v):
    m = re.match(r"([\d.]+)", str(v or "")); return float(m.group(1)) if m else 0.0

def judge_banner(cdp, step):
    name = step["name"]
    # wait for SDK loaded event (logcat) or JS banner event
    loaded = False; dl = time.time() + step.get("bannerWait", 60)
    while time.time() < dl:
        try: log = adb("logcat", "-d", "-t", "800", timeout=20)
        except Exception: log = ""
        ev = []
        try: ev = cdp.ev("window.__emuBanner||[]") or []
        except Exception: pass
        if "bannerAdLoaded" in log or any(e.get("e") in ("bannerAdLoaded", "bannerAdSizeChanged") for e in ev if isinstance(e, dict)):
            loaded = True; break
        time.sleep(3)
    time.sleep(4)
    st = cdp.ev(STATE_JS)
    ev = st.get("bannerEvents", [])
    real = 0
    for e in ev:
        if isinstance(e, dict) and e.get("height"): real = max(real, float(e["height"]))
    b = CFG.get("banner", {})
    reserve = b.get("fixedPx", 0)
    if b.get("cssVar"): reserve = px((st.get("vars") or {}).get(b["cssVar"]))
    label = b.get("labelPx", 0)
    record(f"banner loaded {name}", "PASS" if loaded else "FAIL", f"events={ev} vars={st.get('vars')} extra={st.get('extra')}")
    if real:
        need = real + label
        record(f"banner reserve {name}", "PASS" if reserve + 1 >= need else "FAIL",
               f"real SDK height={real} label={label} need>={need} reserve={reserve} innerHeight={st.get('innerHeight')}")
    else:
        record(f"banner reserve {name}", "UNDECIDED" if loaded else "FAIL",
               f"no SDK size event captured; reserve={reserve} vars={st.get('vars')}")
    # overlap: fixed interactives intersecting banner zone = FAIL; scroll content = INFO
    h = (real + label) if real else reserve
    if h and loaded:
        ih = st["innerHeight"]
        zone = (0, h) if b.get("position") == "top" else (ih - h, ih)
        inter = [e for e in st.get("els", []) if e["bottom"] > zone[0] + 1 and e["top"] < zone[1] - 1]
        fixed = [e for e in inter if e.get("fixed")]
        record(f"banner overlap fixed {name}", "FAIL" if fixed else "PASS", f"zone={zone} fixed={fixed[:8]}")
        record(f"banner overlap all {name}", "INFO", f"zone={zone} els={inter[:12]}")
    return st

def click(cdp, sel, if_visible=False):
    return cdp.ev("""(() => { const e=document.querySelector(%s); if(!e) return 'missing';
      const r=e.getBoundingClientRect(),s=getComputedStyle(e);
      const vis=r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden';
      if(%s && !vis) return 'hidden'; if(e.disabled) return 'disabled';
      e.scrollIntoView({block:'center'}); e.click(); return 'clicked vis='+vis; })()"""
      % (json.dumps(sel), "true" if if_visible else "false"))

def main():
    print(adb("install", "-r", "-t", APK, timeout=300), flush=True)
    adb("logcat", "-c"); shell(f"am start -n {PKG}/{CFG.get('activity','.MainActivity')}")
    time.sleep(4); p = pid(); record("launch", "PASS" if p else "FAIL", f"pid={p}")
    if not p: return finish()
    shot("00-launch.png")
    cdp = CDP(); cdp.call("Runtime.enable")
    cdp.ev("""(() => { window.__emuErrors=window.__emuErrors||[]; window.__emuBanner=window.__emuBanner||[];
      addEventListener('error',e=>window.__emuErrors.push(String(e.message)+' @'+(e.filename||'')+':'+(e.lineno||'')));
      addEventListener('unhandledrejection',e=>window.__emuErrors.push('rejection:'+String(e.reason&&e.reason.message||e.reason)));
      document.addEventListener('mizuBannerSize',e=>window.__emuBanner.push({e:'mizuBannerSize',height:e.detail&&e.detail.height}));
      try{const A=window.Capacitor&&Capacitor.Plugins&&Capacitor.Plugins.AdMob;
        if(A&&A.addListener){for(const n of ['bannerAdSizeChanged','bannerAdLoaded','bannerAdFailedToLoad'])
          A.addListener(n,d=>window.__emuBanner.push({e:n,height:d&&d.height,width:d&&d.width,code:d&&d.code,msg:d&&d.message}));}
      }catch(e){window.__emuBanner.push({e:'listener-err',msg:String(e)});}
      return true; })()""")
    time.sleep(3)
    st = cdp.ev(STATE_JS); shot("01-first-launch.png")
    record("first launch state", "INFO", json.dumps({k: st.get(k) for k in ("lang","navigatorLanguage","docTitle","innerWidth","innerHeight","dpr","ageCommon","ageBoat","bodyClass","vars","extra","text")}, ensure_ascii=False))
    ja_text = bool(re.search(r"[ぁ-んァ-ヶ一-龠]", (st.get("text") or "") + (st.get("docTitle") or "")))
    first_ja = str(st.get("navigatorLanguage") or "").lower().startswith("ja") and st.get("lang") == "ja" and ja_text
    record("japanese device opens in japanese", "PASS" if first_ja else "FAIL",
           f"nav={st.get('navigatorLanguage')} lang={st.get('lang')} title={st.get('docTitle')!r} text={(st.get('text') or '')[:160]!r}")
    ag = CFG.get("ageGate", "common")
    if ag == "none":
        record("age gate", "INFO", f"none by design; common={st.get('ageCommon')} boat={st.get('ageBoat')}")
    elif ag == "boat":
        present = wait_for(cdp, "!!document.getElementById('mizuAgeGateYear')", 15, "boat gate")
        record("age gate on first launch", "PASS" if present else "FAIL", "mizuAgeGateYear")
        if present:
            r = cdp.ev("""(() => { const s=document.getElementById('mizuAgeGateYear'); s.value='1990';
              s.dispatchEvent(new Event('change',{bubbles:true}));
              let n=s; while(n && !n.querySelector('button')) n=n.parentElement;
              const b=n?n.querySelector('button'):null; if(b)b.click(); return b?b.textContent:'no button'; })()""")
            gone = wait_for(cdp, "!document.getElementById('mizuAgeGateYear')", 12, "boat gate gone")
            record("age gate passable", "PASS" if gone else "FAIL", f"confirm={r}")
    else:
        present = st.get("ageCommon") or wait_for(cdp, "!!document.getElementById('agegate')", 15, "gate")
        record("age gate on first launch", "PASS" if present else "FAIL", "")
        if present:
            cdp.ev("""(() => { document.getElementById('agegate-year').value='1990';
              const m=document.getElementById('agegate-month'),d=document.getElementById('agegate-day');
              if(m)m.value='1'; if(d)d.value='1';
              document.getElementById('agegate-confirm').click(); return true; })()""")
            gone = wait_for(cdp, "!document.getElementById('agegate')", 12, "gate gone")
            record("age gate passable", "PASS" if gone else "FAIL", "")
    time.sleep(2)
    for i, step in enumerate(CFG.get("steps", []), 2):
        if step.get("waitEnabled"):
            ok = wait_for(cdp, "(() => {const e=document.querySelector(%s); return !!e && !e.disabled;})()" % json.dumps(step["waitEnabled"]),
                          step.get("waitEnabledSec", 60), "enabled " + step["waitEnabled"])
            record(f"waitEnabled {step['name']}", "PASS" if ok else "UNDECIDED", f"{step['waitEnabled']} enabled={bool(ok)} (tiles/network may gate this)")
        for c in step.get("clicks", []):
            r = click(cdp, c[0], c[2] if len(c) > 2 else False)
            record(f"click {step['name']}", "INFO", f"{c[0]} -> {r}")
            time.sleep(c[1] if len(c) > 1 else 1)
        if step.get("click"):
            r = click(cdp, step["click"], step.get("ifVisible", False))
            record(f"click {step['name']}", "INFO" if step.get("ifVisible") else ("PASS" if str(r).startswith("clicked") else "FAIL"),
                   f"{step['click']} -> {r}")
        time.sleep(step.get("wait", 3))
        if step.get("banner"):
            st = judge_banner(cdp, step)
        else:
            st = cdp.ev(STATE_JS)
            if step.get("banner") is False:
                record(f"banner state {step['name']}", "INFO", f"vars={st.get('vars')} events={st.get('bannerEvents')} body={st.get('bodyClass')}")
        shot(step.get("shot", f"{i:02d}-{step['name']}.png"))
        record(f"state {step['name']}", "INFO", json.dumps({k: st.get(k) for k in ("lang","innerHeight","bodyClass","vars","extra","text","jsErrors")}, ensure_ascii=False))
        if step.get("music"): judge_music(cdp, step["name"])
    st = cdp.ev(STATE_JS)
    errs = st.get("jsErrors") or []
    record("js errors during drive", "FAIL" if errs else "PASS", errs[:10] or "none")
    record("still alive", "PASS" if pid() else "FAIL", f"pid={pid()}")
    open(os.path.join(OUT, "dumpsys-activity-top.txt"), "w").write(shell("dumpsys activity top", timeout=60)[:120000])
    finish()

def finish():
    try: log = adb("logcat", "-d", "-v", "time", "-t", "6000", timeout=60)
    except Exception as e: log = f"logcat unavailable: {e}"
    open(os.path.join(OUT, "logcat.txt"), "w").write(log)
    interesting = [ln for ln in log.splitlines() if re.search(r"FATAL EXCEPTION|AndroidRuntime|chromium.*(ERROR|CONSOLE)|Ads|AdMob|MediaPlayer|Capacitor|esri|arcgisonline", ln, re.I)]
    open(os.path.join(OUT, "logcat-interesting.txt"), "w").write("\n".join(interesting[-500:]))
    fatal = [ln for ln in log.splitlines() if "FATAL EXCEPTION" in ln]
    record("logcat fatal", "FAIL" if fatal else "PASS", fatal[:3] or "none")
    console_err = [ln for ln in log.splitlines() if "CONSOLE" in ln and re.search(r"error|Error|Uncaught", ln)]
    record("logcat console errors", "INFO", f"{len(console_err)}: {console_err[:5]}")
    tile = [ln for ln in log.splitlines() if re.search(r"arcgisonline|esri", ln, re.I)]
    if tile: record("tile network lines", "INFO", f"{len(tile)}: {tile[:5]}")
    json.dump({"config": CFG, "results": results}, open(os.path.join(OUT, "report.json"), "w"), ensure_ascii=False, indent=2)
    lines = [f"# Emulator check — {CFG['title']}", ""] + [f"- **{r['status']}** {r['check']} — {r['detail']}" for r in results]
    open(os.path.join(OUT, "report.md"), "w").write("\n".join(lines) + "\n")
    fails = [r for r in results if r["status"] == "FAIL"]
    print(f"\n{len(results)} checks, {len(fails)} FAIL", flush=True)
    sys.exit(1 if fails else 0)

if __name__ == "__main__":
    try: main()
    except Exception as e:
        record("driver", "FAIL", repr(e)); finish()
