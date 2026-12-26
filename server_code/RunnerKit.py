"""RunnerKit: the ready browser script for a journey our robot can't walk (pages built by JavaScript).

It is plain Playwright, runs on the customer's own machine (GitHub Actions, a server, a laptop) and reports every step to
/_/api/hb?t=jr_... The address is read from the environment (VITALRPA_REPORT), so the script itself holds no secret and can be
committed. It also takes a picture of the pages watched for changes (PageWatch), and says how the home page answered: the
"second place" of the false alarm guard.
"""
import json
import re

from . import common as C
from . import Probe, Proof, Walker

CRON = {60: "17 * * * *", 180: "17 */3 * * *", 360: "17 */6 * * *", 720: "17 */12 * * *", 1440: "17 5 * * *"}


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:40] or "journey"


def _js_words(rx):
    """The walker's own list of paying and ordering words, for a JavaScript regular expression."""
    return rx.replace(r"\w*", r"[\p{L}]*").replace(r"\b", "")


def script(j, pages):
    site = j["site"]
    steps = []
    for st in j["steps"] or []:
        steps.append({"do": st["do"], "fields": Walker.pairs(st["what"])} if st["do"] == "fill" else {"do": st["do"], "what": st.get("what") or ""})
    data = {"name": j["name"], "home": Proof.home_of(site), "hosts": sorted(Proof.host_pair(Probe.host_of(site["url"])) | Proof.allowed_hosts(j["owner"])),
            "mayOrder": bool(j["allow_order"]), "steps": steps, "pictures": [{"page": p.get_id(), "url": p["url"]} for p in pages[:10]]}
    text = json.dumps(data, indent=2, ensure_ascii=False).replace("\u2028", " ").replace("\u2029", " ")
    return (SCRIPT.replace("%%NAME%%", C.text(j["name"], 60).replace("*/", "")).replace("%%FILE%%", slug(j["name"]) + ".mjs").replace("%%DATA%%", text)
            .replace("%%STRONG%%", json.dumps(_js_words(Walker.STRONG))).replace("%%WEAK%%", json.dumps(_js_words(Walker.WEAK))))


def secret_name(j):
    return "VITALRPA_" + slug(j["name"]).replace("-", "_").upper()


def workflow(j):
    name = slug(j["name"])
    return WORKFLOW.replace("%%SLUG%%", name).replace("%%CRON%%", CRON.get(j["every_min"], CRON[60])).replace("%%SECRET%%", secret_name(j))


WORKFLOW = """# .github/workflows/vitalrpa-%%SLUG%%.yml
name: VitalRPA %%SLUG%%
on:
  schedule:
    - cron: "%%CRON%%"   # GitHub may start it later than this
  workflow_dispatch:       # a "Run workflow" button
permissions:
  contents: read
jobs:
  walk:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: 22
      - run: npm install --no-save playwright@1 && npx playwright install --with-deps chromium
      - run: node vitalrpa/%%SLUG%%.mjs
        env:
          VITALRPA_REPORT: ${{ secrets.%%SECRET%% }}
          VITALRPA_PLACE: GitHub Actions
"""

SCRIPT = r"""// vitalrpa/%%FILE%%   The journey "%%NAME%%", walked in a real browser on your own machine.
// Needs Node 20 or newer:  npm install playwright && npx playwright install chromium
// Run it:                  VITALRPA_REPORT="the address from VitalRPA" node %%FILE%%
// It reports each step to VitalRPA. It stops before paying or ordering unless mayOrder is true, and never fills in card fields.
// A value that starts with $ (like $SHOP_PASSWORD) is read from the environment, so no password has to be written here.
import { chromium } from 'playwright';

const J = %%DATA%%;

const REPORT = process.env.VITALRPA_REPORT;
if (!/^https?:\/\//.test(REPORT || '')) { console.error('Set VITALRPA_REPORT to the address shown in VitalRPA.'); process.exit(2); }
const word = (list) => new RegExp('(^|[^\\p{L}\\p{N}])(' + list + ')(?![\\p{L}\\p{N}])', 'iu');
const STRONG = word(%%STRONG%%), WEAK = word(%%WEAK%%);
class Stop extends Error { constructor(state, note) { super(note); this.state = state; } }
const fail = (note) => { throw new Stop('failed', note); };
const secret = (v) => (/^\$[A-Z0-9_]+$/.test(v) ? process.env[v.slice(1)] ?? fail('The environment has no ' + v) : v);

const browser = await chromium.launch({ channel: process.env.VITALRPA_CHANNEL || undefined });
const probe = await browser.newPage();
const agent = (await probe.evaluate(() => navigator.userAgent)) + ' VitalRPA-Browser/1.0';
await probe.close();
const context = await browser.newContext({ userAgent: agent, viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
context.setDefaultTimeout(15000);
const page = await context.newPage();
const started = Date.now();

// ---------------------------------------------------------------- finding things the way a person does
async function firstSeen(locators, what, ms = 10000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    for (const l of locators) {
      const n = Math.min(await l.count(), 8);
      for (let i = 0; i < n; i++) if (await l.nth(i).isVisible().catch(() => false)) return l.nth(i);
    }
    await page.waitForTimeout(250);
  }
  return fail(what);
}
const quoted = (s) => JSON.stringify(s);
async function onOurSite() {
  const host = new URL(page.url()).hostname;
  if (host && !J.hosts.includes(host)) throw new Stop('stopped', 'The journey left your site for ' + host + ', so it stopped there.');
}
async function settle() { await page.waitForLoadState('domcontentloaded').catch(() => {}); await page.waitForLoadState('networkidle', { timeout: 6000 }).catch(() => {}); await onOurSite(); }

const DO = {
  async open(s) {
    const r = await page.goto(new URL(s.what || '/', J.home).href, { waitUntil: 'domcontentloaded', timeout: 30000 });
    if (r && r.status() >= 400) fail('The page answered HTTP ' + r.status());
    await settle();
    return 'Opened' + (r ? ', HTTP ' + r.status() : '');
  },
  async follow(s) {
    const a = await firstSeen([page.getByRole('link', { name: s.what, exact: true }), page.getByRole('link', { name: s.what }), page.getByText(s.what, { exact: true })], 'There is no link "' + s.what + '" on the page');
    if (!J.mayOrder && STRONG.test((await a.innerText().catch(() => '')) || s.what)) throw new Stop('stopped', 'The link "' + s.what + '" would order or pay for real, so the script stopped here as told.');
    await a.click(); await settle();
    return 'Followed to ' + new URL(page.url()).pathname;
  },
  async fill(s) {
    for (const [name, raw] of s.fields) {
      const value = secret(raw), q = quoted(name);
      const f = await firstSeen([page.getByLabel(name, { exact: true }), page.getByLabel(name), page.getByPlaceholder(name), page.locator('[name=' + q + ']'), page.locator('[id=' + q + ']')], 'There is no field "' + name + '" on the page');
      const kind = await f.evaluate((e) => ({ tag: e.tagName, type: e.type, card: /^cc-/.test(e.autocomplete || '') }));
      if (kind.card) throw new Stop('stopped', 'The field "' + name + '" is for a payment card, so the script stopped here.');
      if (kind.tag === 'SELECT') await f.selectOption({ label: value }).catch(() => f.selectOption(value));
      else if (kind.type === 'checkbox' || kind.type === 'radio') await f.setChecked(!/^(no|off|false|0)$/i.test(value));
      else await f.fill(value);
    }
    return 'Filled in ' + s.fields.length + ' field' + (s.fields.length === 1 ? '' : 's');
  },
  async press(s) {
    const b = await firstSeen(s.what ? [page.getByRole('button', { name: s.what, exact: true }), page.getByRole('button', { name: s.what }), page.locator('input[type=submit][value=' + quoted(s.what) + ']'), page.getByRole('link', { name: s.what })]
      : [page.locator('form button[type=submit], form input[type=submit], form button:not([type])')], s.what ? 'There is no button "' + s.what + '" on the page' : 'There is no form on the page');
    const text = ((await b.innerText().catch(() => '')) || (await b.getAttribute('value')) || s.what || '').trim();
    const card = await b.evaluate((e) => !!(e.form || e.closest('form'))?.querySelector('[autocomplete^="cc-"], iframe[src*="stripe"], iframe[name*="card" i]'));
    if (card) throw new Stop('stopped', 'This form asks for a payment card, so the script never sends it.');
    if (!J.mayOrder && (STRONG.test(text) || WEAK.test(text))) throw new Stop('stopped', 'The button "' + text + '" would order or pay for real, so the script stopped here as told.');
    await b.click(); await settle();
    return 'Pressed "' + text + '"';
  },
  async expect(s) { await firstSeen([page.getByText(s.what)], 'The text "' + s.what + '" is not on the page'); return 'The text is there'; },
  async absent(s) {
    await page.waitForTimeout(800);
    if (await page.getByText(s.what).first().isVisible().catch(() => false)) fail('The page shows "' + s.what + '"');
    return 'The text is not there, as it should be';
  },
};

// ---------------------------------------------------------------- the walk
const report = { steps: [], place: process.env.VITALRPA_PLACE || '', pictures: [] };
try {
  const t = Date.now(), r = await fetch(J.home, { headers: { 'User-Agent': agent }, signal: AbortSignal.timeout(15000) });
  await r.arrayBuffer();
  report.home = { code: r.status, ms: Date.now() - t };
} catch (e) { report.home = { code: null, ms: null }; }
let over = false;
for (const s of J.steps) {
  if (over) { report.steps.push({ state: 'skipped' }); continue; }
  const t = Date.now();
  let row;
  try {
    if (page.url() === 'about:blank' && s.do !== 'open') await DO.open({ what: '/' });
    row = { state: 'ok', note: await DO[s.do](s) };
  } catch (e) {
    over = true;
    row = { state: e.state || 'failed', note: String(e.message || e).split('\n')[0].slice(0, 280) };
  }
  let path = ''; try { path = new URL(page.url()).pathname; } catch (e) {}
  report.steps.push({ ...row, ms: Date.now() - t, path });
  console.log(row.state.padEnd(8), s.do, s.what || (s.fields || []).map((f) => f[0]).join(', '), '-', row.note);
}
report.ms = Date.now() - started;

// ---------------------------------------------------------------- pictures of the pages you watch for changes
const COLS = 32, CELL = 40, TALL = 2400;
async function cells(lab, jpeg) {     // the picture as a coarse grid of colours, plus a small copy to look at
  return lab.evaluate(async ([src, COLS, CELL]) => {
    const img = new Image(); img.src = src; await img.decode();
    const draw = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; const x = c.getContext('2d'); x.imageSmoothingQuality = 'high'; x.drawImage(img, 0, 0, w, h); return [c, x]; };
    const rows = Math.max(1, Math.round(img.height / CELL)), [, x] = draw(COLS * 4, rows * 4), d = x.getImageData(0, 0, COLS * 4, rows * 4).data, out = [];
    for (let r = 0; r < rows; r++) for (let c = 0; c < COLS; c++) for (let k = 0; k < 3; k++) {
      let sum = 0; for (let y = 0; y < 4; y++) for (let z = 0; z < 4; z++) sum += d[((r * 4 + y) * COLS * 4 + c * 4 + z) * 4 + k];
      out.push(Math.round(sum / 16));
    }
    return { rows, grid: btoa(String.fromCharCode(...out)), small: draw(640, Math.round(img.height / 2))[0].toDataURL('image/jpeg', 0.6) };
  }, ['data:image/jpeg;base64,' + jpeg.toString('base64'), COLS, CELL]);
}
if (J.pictures.length) {
  const lab = await browser.newPage();
  for (const p of J.pictures) {
    try {
      const v = await context.newPage();
      await v.goto(p.url, { waitUntil: 'load', timeout: 30000 });
      await v.waitForLoadState('networkidle', { timeout: 6000 }).catch(() => {});
      const tall = Math.min(TALL, await v.evaluate(() => Math.max(document.body.scrollHeight, 400)));
      const shoot = () => v.screenshot({ type: 'jpeg', quality: 70, fullPage: true, animations: 'disabled', clip: { x: 0, y: 0, width: 1280, height: tall } });
      const one = await cells(lab, await shoot());
      await v.waitForTimeout(1500);
      const two = await cells(lab, await shoot());
      const a = atob(one.grid), b = atob(two.grid), busy = [];     // what moves by itself: carousels, clocks, videos
      for (let i = 0; i < a.length && i < b.length; i += 3) if ([0, 1, 2].some((k) => Math.abs(a.charCodeAt(i + k) - b.charCodeAt(i + k)) > 12)) busy.push(i / 3);
      report.pictures.push({ page: p.page, rows: two.rows, grid: two.grid, busy, jpeg: two.small.split(',')[1] });
      await v.close();
    } catch (e) { console.log('no picture of', p.url, '-', String(e.message || e).split('\n')[0]); }
  }
}
await browser.close();

const res = await fetch(REPORT, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(report) });
console.log('VitalRPA:', res.status, (await res.text()).trim());
process.exit(res.ok ? 0 : 1);
"""
