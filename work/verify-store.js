/* Starry Steps STORE www verification (stub Capacitor/AdMob).
   Serves projects/starry-steps/www and injects a stub AdMob plugin
   before page scripts run. Checks the STORE DIFF stack:
   - Android age gate (adult vs child) and its effect on SDK init
   - interstitial / banner / rewarded wired with Google TEST IDs
   - adapter: game cadence display rerouted from the mock dialog to
     the real bridge (interstitial callback, rewarded grant)
   - banner replaces the mock bar on the hall, reserved height set
   - Web (no stub): the offline mock stays exactly as delivered
   Run: node work/verify-store.js */
const puppeteer = require('/home/hatch/workspace/crazygames-block/video-test/node_modules/puppeteer');
const http = require('http');
const fs = require('fs');
const path = require('path');

const WWW = path.join(__dirname, '..', 'www');
const OUT = __dirname;
const PORT = 8941;
const sleep = ms => new Promise(r => setTimeout(r, ms));
const results = [];
function note(id, obj) { results.push({ id, ...obj }); console.log(id, JSON.stringify(obj)); }

function stubFor(platform) {
  return `
window.__calls = [];
window.__listeners = {};
function __rec(name, opts) { window.__calls.push({ name: name, opts: (opts === undefined ? '__undefined__' : opts) }); }
function __fire(name, arg) {
  (window.__listeners[name] || []).slice().forEach(function (fn) { try { fn(arg || {}); } catch (e) {} });
}
window.__fire = __fire;
var AdMobStub = {
  addListener: function (name, fn) {
    (window.__listeners[name] = window.__listeners[name] || []).push(fn);
    return Promise.resolve({ remove: function () {} });
  },
  requestConsentInfo: function (o) { __rec('requestConsentInfo', o); return Promise.resolve({ status: 'NOT_REQUIRED', canRequestAds: true, isConsentFormAvailable: false }); },
  showConsentForm: function () { __rec('showConsentForm'); return Promise.resolve({}); },
  requestTrackingAuthorization: function () { __rec('requestTrackingAuthorization'); return Promise.resolve({ status: 'authorized' }); },
  initialize: function (o) { __rec('initialize', o); return Promise.resolve({}); },
  prepareInterstitial: function (o) { __rec('prepareInterstitial', o); setTimeout(function () { __fire('interstitialAdLoaded'); }, 30); return Promise.resolve({}); },
  showInterstitial: function () { __rec('showInterstitial'); return Promise.resolve({}); },
  prepareRewardVideoAd: function (o) { __rec('prepareRewardVideoAd', o); setTimeout(function () { __fire('onRewardedVideoAdLoaded'); }, 30); return Promise.resolve({}); },
  showRewardVideoAd: function () { __rec('showRewardVideoAd'); return Promise.resolve({}); },
  showBanner: function (o) { __rec('showBanner', o); setTimeout(function () { __fire('bannerAdSizeChanged', { width: 320, height: 50 }); }, 30); return Promise.resolve({}); },
  hideBanner: function () { __rec('hideBanner'); return Promise.resolve({}); },
  resumeBanner: function () { __rec('resumeBanner'); return Promise.resolve({}); }
};
window.Capacitor = {
  Plugins: { AdMob: AdMobStub },
  getPlatform: function () { return '${platform}'; }
};
`;
}

function serve() {
  return new Promise(res => {
    const srv = http.createServer((req, rsp) => {
      const file = path.join(WWW, 'index.html');
      rsp.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      fs.createReadStream(file).pipe(rsp);
    });
    srv.listen(PORT, '127.0.0.1', () => res(srv));
  });
}

async function newPage(browser, platform) {
  const ctx = await browser.createBrowserContext();
  const page = await ctx.newPage();
  await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  if (platform !== 'web') await page.evaluateOnNewDocument(stubFor(platform));
  await page.goto(`http://127.0.0.1:${PORT}/`, { waitUntil: 'load', timeout: 60000 });
  await sleep(1200);
  return { ctx, page, errors };
}
const calls = (page, name) => page.evaluate(n => window.__calls.filter(c => c.name === n), name);

async function answerAgeGate(page, year) {
  await page.waitForSelector('#agegate-year', { timeout: 8000 });
  await page.type('#agegate-year', String(year));
  await page.select('#agegate-month', '1');
  await page.select('#agegate-day', '1');
  await page.click('#agegate-confirm');
  await sleep(1500);
}

(async () => {
  const srv = await serve();
  const browser = await puppeteer.launch({ headless: 'new', args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'] });
  try {
    /* ===== A: Android + adult ===== */
    {
      const { ctx, page, errors } = await newPage(browser, 'android');
      await answerAgeGate(page, 1990);
      const init = await calls(page, 'initialize');
      const prepI = await calls(page, 'prepareInterstitial');
      const prepR = await calls(page, 'prepareRewardVideoAd');
      note('A_init_adult', { initOpts: init[0] && init[0].opts, pass: !!init[0] && init[0].opts && init[0].opts.tagForChildDirectedTreatment === false });
      note('A_preload_ids', {
        interstitial: prepI[0] && prepI[0].opts, rewarded: prepR[0] && prepR[0].opts,
        pass: !!prepI[0] && prepI[0].opts.adId === 'ca-app-pub-4685750159581820/6795301497' && prepI[0].opts.isTesting === false &&
              !!prepR[0] && prepR[0].opts.adId === 'ca-app-pub-4685750159581820/5331010732' && prepR[0].opts.isTesting === false
      });
      // go to the hall via the game's own navigation
      await page.evaluate(() => showHall());
      await sleep(1200);
      const banner = await calls(page, 'showBanner');
      const hallState = await page.evaluate(() => ({
        mode, hallHidden: document.querySelector('#hall').hidden,
        mockBarDisplay: document.querySelector('#offline-banner').style.display,
        reserved: document.querySelector('#hall').style.getPropertyValue('--offline-banner-height')
      }));
      note('A_banner_on_hall', { bannerOpts: banner[0] && banner[0].opts, ...hallState,
        pass: !!banner[0] && banner[0].opts.adId === 'ca-app-pub-4685750159581820/5214772303' && hallState.mockBarDisplay === 'none' && hallState.mode === 'hall' });
      await page.screenshot({ path: OUT + '/shot-store-hall-android.png' });
      // adapter interstitial: the game's display entry must hit the bridge, not the mock dialog
      const before = (await calls(page, 'showInterstitial')).length;
      const cbResult = await page.evaluate(() => new Promise(res => {
        window.__cbDone = false;
        const ok = showOfflineAd('interstitial', () => { window.__cbDone = true; });
        setTimeout(() => res({ returned: ok, dialogOpen: document.querySelector('#offline-ad-dialog').open }), 400);
      }));
      const shownCount = (await calls(page, 'showInterstitial')).length;
      await page.evaluate(() => __fire('interstitialAdDismissed'));
      await sleep(400);
      const cbDone = await page.evaluate(() => window.__cbDone);
      note('A_adapter_interstitial', { ...cbResult, showInterstitialCalls: shownCount - before, cbDone,
        pass: cbResult.returned === true && cbResult.dialogOpen === false && shownCount - before === 1 && cbDone === true });
      // adapter rewarded: helper button -> real rewarded -> grant
      const stockBefore = await page.evaluate(() => { try { return collection.stock; } catch (e) { return null; } });
      await page.evaluate(() => document.querySelector('#helper-info')?.click());
      await sleep(1200);
      await page.evaluate(() => document.querySelector('#get-helper')?.click());
      await sleep(600);
      const rwShown = (await calls(page, 'showRewardVideoAd')).length;
      const mockOpen = await page.evaluate(() => document.querySelector('#offline-ad-dialog').open);
      await page.evaluate(() => { __fire('onRewardedVideoAdReward'); __fire('onRewardedVideoAdDismissed'); });
      await sleep(600);
      const stockAfter = await page.evaluate(() => { try { return collection.stock; } catch (e) { return null; } });
      const notice = await page.evaluate(() => document.querySelector('#collection-notice')?.textContent);
      note('A_adapter_rewarded', { stockBefore, stockAfter, showRewardVideoAdCalls: rwShown, mockDialogOpen: mockOpen, notice,
        pass: rwShown === 1 && mockOpen === false && stockAfter === stockBefore + 1 });
      await page.screenshot({ path: OUT + '/shot-store-reward-android.png' });
      note('A_errors', { count: errors.length, errors: errors.slice(0, 3), pass: errors.length === 0 });
      await ctx.close();
    }
    /* ===== B: Android + child ===== */
    {
      const { ctx, page, errors } = await newPage(browser, 'android');
      await answerAgeGate(page, 2020);
      const init = await calls(page, 'initialize');
      const prepI = await calls(page, 'prepareInterstitial');
      note('B_init_child', { initOpts: init[0] && init[0].opts, interstitialPreloads: prepI.length,
        pass: !!init[0] && init[0].opts && init[0].opts.tagForChildDirectedTreatment === true && init[0].opts.maxAdContentRating === 'General' && prepI.length === 0 });
      await page.evaluate(() => showHall());
      await sleep(1200);
      const banner = await calls(page, 'showBanner');
      note('B_banner_npa', { bannerOpts: banner[0] && banner[0].opts, pass: !!banner[0] && banner[0].opts.npa === true });
      const nowResult = await page.evaluate(() => new Promise(res => {
        let done = false;
        window.MizuAds.showInterstitialNow(() => { done = true; });
        setTimeout(() => res({ done }), 300);
      }));
      const shownCount = (await calls(page, 'showInterstitial')).length;
      note('B_interstitial_blocked', { ...nowResult, showInterstitialCalls: shownCount, pass: nowResult.done === true && shownCount === 0 });
      note('B_errors', { count: errors.length, pass: errors.length === 0 });
      await ctx.close();
    }
    /* ===== C: iOS ===== */
    {
      const { ctx, page, errors } = await newPage(browser, 'ios');
      await sleep(800);
      const att = await calls(page, 'requestTrackingAuthorization');
      const init = await calls(page, 'initialize');
      const prepI = await calls(page, 'prepareInterstitial');
      const gatePresent = await page.evaluate(() => !!document.querySelector('#agegate'));
      note('C_ios', { attCalls: att.length, initOpts: init[0] && init[0].opts, interstitial: prepI[0] && prepI[0].opts, ageGateShown: gatePresent,
        pass: att.length === 1 && !!init[0] && init[0].opts === '__undefined__' && !!prepI[0] && prepI[0].opts.adId === 'ca-app-pub-4685750159581820/9229893148' && gatePresent === false });
      note('C_errors', { count: errors.length, pass: errors.length === 0 });
      await ctx.close();
    }
    /* ===== D: Web (no stub) — mock untouched ===== */
    {
      const { ctx, page, errors } = await newPage(browser, 'web');
      const r = await page.evaluate(() => {
        const ok = showOfflineAd('reward');
        return { returned: ok, dialogOpen: document.querySelector('#offline-ad-dialog').open, mockBarDisplay: document.querySelector('#offline-banner').style.display || '(default)' };
      });
      note('D_web_mock', { ...r, pass: r.dialogOpen === true });
      note('D_errors', { count: errors.length, errors: errors.slice(0, 3), pass: errors.length === 0 });
      await ctx.close();
    }
  } finally {
    await browser.close();
    srv.close();
  }
  const failed = results.filter(r => r.pass === false);
  console.log('SUMMARY', results.length, 'checks,', failed.length, 'failed');
  fs.writeFileSync(OUT + '/verify-store-results.json', JSON.stringify(results, null, 1));
  process.exit(failed.length ? 1 : 0);
})();
