/* For screenshots of member pages: sign up a fresh account and add one item. Resolves to window.SEED.
   Extend it so every member page has something to show (the app's own main objects). */
(async function () {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function until(fn, what, ms) {
    const end = Date.now() + (ms || 30000);
    while (Date.now() < end) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(150); }
    throw new Error('timed out waiting for: ' + what);
  }
  const $ = (s) => document.querySelector(s), $$ = (s) => Array.from(document.querySelectorAll(s));
  function type(input, value) {
    input.focus(); input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true })); input.dispatchEvent(new Event('change', { bubbles: true }));
  }
  try {
    if (location.hash !== '#auth/signup') window.UI_READY = false;
    location.hash = '#auth/signup';
    await until(() => window.UI_READY && $$('.au-card input').length >= 3, 'sign-up');
    const inputs = $$('.au-card input[type=text], .au-card input[type=email], .au-card input[type=password]');
    type(inputs[0], 'Sam Rivera'); type(inputs[1], 'shots' + Date.now() + '@example.com'); type(inputs[2], 'Hb-' + Math.random().toString(36).slice(2) + '-Kq7');
    const tick = $('.au-card input[type=checkbox]'); if (tick && !tick.checked) tick.click();
    $$('.anvil-role-btn-block button').find((b) => /Create account/.test(b.textContent)).click();
    await until(() => location.hash === '#home' && window.UI_READY, 'home', 60000);
    // own sites through "Add many sites", a client page with an update, and planned work
    const button = (word) => $$('button').find((b) => b.textContent.trim().indexOf(word) === 0 && b.offsetParent);
    const go = async (hash, ready) => { window.UI_READY = false; location.hash = hash; await until(() => window.UI_READY && ready(), hash, 60000); };
    await go('#import', () => $('textarea'));
    type($('textarea'), 'https://example.com, Maple Bakery, #maple\nhttps://www.example.org, Maple Orders, #maple\nexample.net, Harbor Dental, #harbor\nhttp://10.0.0.4, Office printer\nnot an address');
    button('Read my list').click();
    await until(() => button('Add 3 sites'), 'the preview', 60000);
    window.SEED = { home: '#home' };
    button('Add 3 sites').click();
    await until(() => $$('.jy-fill').length >= 3, 'the filling-in list', 60000);
    await go('#home', () => $$('a.cn-row').length >= 3);
    await until(() => $$('a.cn-row').length >= 3, 'own sites', 60000);
    await go('#statuspage/new', () => button('Save'));
    const box = $$('.pg-set input[type=text]');
    type(box[0], 'Maple status'); type(box[1], 'maple-' + Date.now());
    const pick = $('.pg-set .sp-pick-row input[type=checkbox]'); if (pick && !pick.checked) pick.click();
    button('Save').click();
    await until(() => /^#statuspage\/(?!new)/.test(location.hash) && button('Publish update'), 'saved page', 60000);
    window.SEED.page = location.hash;
    await sleep(500);
    type($('.pg-write input[type=text]'), 'Orders are slow'); type($('.pg-write textarea'), 'We are looking into it. Next update at 15:00.');
    button('Publish update').click();
    await until(() => $('article.up'), 'the update', 60000);
    await go('#maintenance', () => button('Plan work'));
    button('Plan work').click();
    await until(() => button('Plan it'), 'the dialog');
    type($('.dlg input[type=text]'), 'Server move');
    const one = $('.dlg .sp-pick-row input[type=checkbox]'); if (one && !one.checked) one.click();
    button('Plan it').click();
    await until(() => $('.wk-row'), 'planned work', 60000);
    // the sample shop shows walked journeys and watched pages; an own site shows the "this is mine" part
    const row = (re) => $$('a.cn-row').find((a) => re.test(a.textContent)), at = (re) => row(re).getAttribute('href');
    await go('#home', () => row(/Maple Bakery/));
    const own = at(/Maple Bakery/);
    await go('#home/sample', () => row(/Pinecrest/));
    Object.assign(window.SEED, { own: own + '/journeys', set: own + '/settings', sample: at(/Northwind Coffee shop/) + '/journeys', look: at(/Pinecrest/i) + '/pages' });
    await go('#oncall', () => $('.jy-look'));
    type($('.jy-look input[type=text]'), 'Noor'); button('Add').click();
    await until(() => $$('.jy-line').length, 'the colleague', 60000);
    return window.SEED;
  } catch (e) {
    return { error: String(e && e.message || e) };
  }
})();
