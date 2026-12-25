/* VitalRPA's server room (New Dawn): the sites a person watches as blades in the servers they really run on, with a robot
   on patrol. Drawn with ND.stage (nd-stage.js); Python wraps it in Components/ServerRoom.

     VRROOM.show(el, json, onPick)   draw, or update in place when the same sites come back with new states
     VRROOM.focus(el, rackKey)       bring a server to the middle and send the robot there
     VRROOM.where(el)                {blade id: [x, y]} on screen (tests)

   json = { racks: [{ key, name, shared, sites: [{ id, name, status, ms, code, cells, note, warn, href }] }] }
   status: up slow down retrying maintenance blocked paused pending. warn: "" or a short text ("certificate: 6 days").
   The same data is drawn as plain HTML first (.nd-still), which stays when there is no WebGL.
   Sites alone on their server share one "On their own" cabinet, so fifty servers don't become fifty cabinets. */
(function () {
  if (window.VRROOM) return;
  var SLOTS = 8, W = 2.5, H = 0.36, GAP = 0.05, D = 1.25, STEP = 3.85, STAND = 1.92;   // STAND: where the robot stops, in the gap to the right of a cabinet
  var WORD = { up: 'up', slow: 'slow', down: 'down', retrying: 'second look', maintenance: 'planned work', blocked: 'robots blocked', paused: 'paused', pending: 'first visit soon' };
  var LED = { up: 0x2bd38a, slow: 0xf0a92e, down: 0xff4b4b, retrying: 0xf0a92e, maintenance: 0x5c9dff, blocked: 0xf0a92e, paused: 0x55606e, pending: 0x5c9dff };

  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function bad(s) { return s.status === 'down' || s.status === 'retrying'; }
  function rank(s) { return { down: 0, retrying: 1, slow: 2, blocked: 3, maintenance: 4 }[s.status] == null ? 9 : { down: 0, retrying: 1, slow: 2, blocked: 3, maintenance: 4 }[s.status]; }

  /* Racks from the server -> cabinets: single-site servers together, long racks split. */
  function cabinets(data) {
    var out = [], alone = [];
    (data.racks || []).forEach(function (r) {
      if (r.sites.length === 1 && data.racks.length > 1) { alone.push(Object.assign({ from: r.name }, r.sites[0])); return; }
      for (var i = 0; i < r.sites.length; i += SLOTS) out.push({ key: r.key, keys: [r.key], name: r.name + (i ? ' (' + (i / SLOTS + 1) + ')' : ''), shared: r.shared, sites: r.sites.slice(i, i + SLOTS) });
    });
    for (var j = 0; j < alone.length; j += SLOTS) {
      out.push({ key: 'alone' + (j || ''), name: alone.length === 1 ? alone[0].from : 'On their own' + (j ? ' (' + (j / SLOTS + 1) + ')' : ''), shared: false, sites: alone.slice(j, j + SLOTS),
        keys: data.racks.filter(function (r) { return r.sites.length === 1; }).map(function (r) { return r.key; }) });
    }
    return out;
  }
  function shape(cabs) { return cabs.map(function (c) { return c.key + ':' + c.name + ':' + c.sites.map(function (s) { return s.id + s.name; }).join(','); }).join('|'); }

  function still(cabs) {
    return '<div class="nd-still vrr-still" aria-hidden="true">' + cabs.slice(0, 4).map(function (c) {
      return '<div class="vrr-cab"><b>' + esc(c.name) + '</b>' + c.sites.map(function (s) {
        return '<span class="vrr-blade"><i class="vr-led s-' + esc(s.status) + '"></i>' + esc(s.name) + '</span>'; }).join('') + '</div>';
    }).join('') + '</div>';
  }

  function show(el, json, onPick) {
    var data = typeof json === 'string' ? JSON.parse(json) : json, cabs = cabinets(data), R = el.__room;
    if (R && R.handle && el.__nd === R.handle && R.shape === shape(cabs)) { R.cabs = cabs; R.onPick = onPick || R.onPick; if (R.apply) R.apply(); R.handle.redraw(); return; }
    if (el.__nd) el.__nd.dispose();
    R = el.__room = { cabs: cabs, shape: shape(cabs), onPick: onPick, focus: null };
    el.classList.remove('nd-on');
    el.innerHTML = still(cabs) + '<div class="vrr-tip" aria-hidden="true" hidden></div>';
    if (!cabs.length || !window.ND) return;
    R.handle = ND.stage(el, { fov: 30, camera: [0, 3, 14], look: [0, 1.6, 0], build: function (ctx) { return build(ctx, R, el); } });
  }

  function rounded(T, w, h, d, r, seg) {
    var s = new T.Shape(), x = -w / 2, y = -h / 2;
    s.moveTo(x + r, y); s.lineTo(x + w - r, y); s.quadraticCurveTo(x + w, y, x + w, y + r); s.lineTo(x + w, y + h - r); s.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    s.lineTo(x + r, y + h); s.quadraticCurveTo(x, y + h, x, y + h - r); s.lineTo(x, y + r); s.quadraticCurveTo(x, y, x + r, y);
    var b = Math.min(r * 0.6, 0.04), g = new T.ExtrudeGeometry(s, { depth: d - 2 * b, bevelEnabled: true, bevelSize: b, bevelThickness: b, bevelSegments: 2, curveSegments: seg || 5 });
    g.translate(0, 0, -d / 2 + b);
    return g;
  }

  function build(ctx, R, el) {
    var T = ctx.THREE, scene = ctx.scene, cam = ctx.camera, rd = ctx.renderer;
    var root = new T.Group(); scene.add(root);
    var dark = function () { return ctx.color('--c-bg', '#fff').getHSL({}).l < 0.4; };
    rd.shadowMap.enabled = true; rd.shadowMap.type = T.PCFSoftShadowMap;
    rd.toneMapping = T.ACESFilmicToneMapping;

    // a small photo studio for the reflections: two softboxes and a floor
    var studio = new T.Scene(), box = new T.BoxGeometry(1, 1, 1);
    function softbox(x, y, z, sx, sy, sz, v) { var m = new T.Mesh(box, new T.MeshBasicMaterial({ color: new T.Color(v, v, v) })); m.position.set(x, y, z); m.scale.set(sx, sy, sz); studio.add(m); }
    studio.background = new T.Color(0.32, 0.35, 0.4);
    softbox(-6, 5, 5, 4, 5, 0.2, 5); softbox(7, 4, 3, 0.2, 5, 5, 2.4); softbox(0, 9, 0, 9, 0.2, 6, 3); softbox(0, -5, 0, 20, 0.2, 20, 0.22);
    var pm = new T.PMREMGenerator(rd), env = pm.fromScene(studio, 0.03); pm.dispose(); scene.environment = env.texture;

    var hemi = new T.HemisphereLight(0xffffff, 0x8794a8, 0.5); scene.add(hemi);
    var key = new T.DirectionalLight(0xffffff, 2.1); key.position.set(-5, 9, 9); key.castShadow = true;
    key.shadow.mapSize.set(ctx.small ? 1024 : 2048, ctx.small ? 1024 : 2048); key.shadow.radius = 5; key.shadow.bias = -0.0006; key.shadow.normalBias = 0.02;
    scene.add(key); scene.add(key.target);
    var rim = new T.DirectionalLight(0x9cc4ff, 0.9); rim.position.set(6, 5, -6); scene.add(rim);

    var n = R.cabs.length, slots = Math.max(5, Math.max.apply(null, R.cabs.map(function (c) { return c.sites.length; })));
    var tall = slots * (H + GAP) + 0.42, mat = {}, faces = [], blades = [], beacons = [], tmp = new T.Object3D();
    var X = function (i) { return (i - (n - 1) / 2) * STEP; };

    mat.shell = new T.MeshStandardMaterial({ roughness: 0.42, metalness: 0.25 });
    mat.inside = new T.MeshStandardMaterial({ color: 0x0d1218, roughness: 0.9 });
    mat.blank = new T.MeshStandardMaterial({ color: 0x2a3442, roughness: 0.55, metalness: 0.45 });
    mat.blade = new T.MeshStandardMaterial({ color: 0x333f50, roughness: 0.4, metalness: 0.55 });
    mat.foot = new T.MeshStandardMaterial({ color: 0x1a212b, roughness: 0.7 });
    mat.tag = new T.MeshStandardMaterial({ color: 0xffb938, roughness: 0.35, metalness: 0.2, emissive: 0x7a4a00, emissiveIntensity: 0.35 });
    mat.steel = new T.MeshStandardMaterial({ color: 0xc9d2dc, roughness: 0.25, metalness: 0.9 });

    var floor = new T.Mesh(new T.PlaneGeometry(n * STEP + 30, 24), new T.ShadowMaterial({ opacity: 0.2 }));
    floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; root.add(floor);

    // cabinets: one merged look, drawn as instances
    var gSide = rounded(T, 0.12, tall, D, 0.05), gTop = rounded(T, W + 0.3, 0.16, D + 0.06, 0.06), gBack = new T.BoxGeometry(W + 0.1, tall - 0.1, 0.06);
    var side = new T.InstancedMesh(gSide, mat.shell, n * 2), top = new T.InstancedMesh(gTop, mat.shell, n * 2), back = new T.InstancedMesh(gBack, mat.inside, n),
      foot = new T.InstancedMesh(new T.CylinderGeometry(0.07, 0.09, 0.12, 14), mat.foot, n * 4);
    function put(mesh, i, x, y, z) { tmp.position.set(x, y, z); tmp.rotation.set(0, 0, 0); tmp.scale.set(1, 1, 1); tmp.updateMatrix(); mesh.setMatrixAt(i, tmp.matrix); }
    var base = 0.12, blanks = [];
    for (var i = 0; i < n; i++) {
      var x = X(i);
      put(side, i * 2, x - W / 2 - 0.09, base + tall / 2, 0); put(side, i * 2 + 1, x + W / 2 + 0.09, base + tall / 2, 0);
      put(top, i * 2, x, base + tall + 0.02, 0); put(top, i * 2 + 1, x, base + 0.05, 0); put(back, i, x, base + tall / 2, -D / 2 + 0.06);
      [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(function (c, k) { put(foot, i * 4 + k, x + c[0] * W * 0.42, 0.06, c[1] * D * 0.36); });
      for (var b = R.cabs[i].sites.length; b < slots; b++) blanks.push([x, slotY(b)]);
    }
    function slotY(b) { return base + tall - 0.2 - (b + 0.5) * (H + GAP); }
    [side, top, back, foot].forEach(function (m) { m.castShadow = m.receiveShadow = true; root.add(m); });
    if (blanks.length) {
      var plate = new T.InstancedMesh(rounded(T, W, H, 0.08, 0.03), mat.blank, blanks.length), vent = new T.InstancedMesh(new T.BoxGeometry(0.05, H * 0.5, 0.02), mat.inside, blanks.length * 18);
      blanks.forEach(function (p, k) { put(plate, k, p[0], p[1], D / 2 - 0.16); for (var v = 0; v < 18; v++) put(vent, k * 18 + v, p[0] + (v - 8.5) * 0.12, p[1], D / 2 - 0.115); });
      root.add(plate); root.add(vent);
    }

    // blades: one instanced body, a drawn face each, instanced lights
    var all = []; R.cabs.forEach(function (c, i) { c.sites.forEach(function (s, b) { all.push({ cab: i, slot: b }); }); });
    var body = new T.InstancedMesh(rounded(T, W, H, D - 0.3, 0.035), mat.blade, all.length), leds = new T.InstancedMesh(new T.SphereGeometry(0.058, 18, 12), new T.MeshBasicMaterial({ toneMapped: false }), all.length),
      rims = new T.InstancedMesh(new T.TorusGeometry(0.078, 0.016, 8, 22), mat.steel, all.length);
    body.castShadow = body.receiveShadow = true; [body, leds, rims].forEach(function (m) { m.frustumCulled = false; root.add(m); });
    var gFace = new T.PlaneGeometry(W - 0.05, H - 0.04), gLock = rounded(T, 0.17, 0.14, 0.07, 0.03), gBow = new T.TorusGeometry(0.05, 0.016, 8, 18, Math.PI);
    all.forEach(function (a, k) {
      var cv = document.createElement('canvas'); cv.width = 768; cv.height = 104;
      var tx = new T.CanvasTexture(cv); tx.colorSpace = T.SRGBColorSpace; tx.anisotropy = 8;
      var f = new T.Mesh(gFace, new T.MeshStandardMaterial({ map: tx, roughness: 0.5, metalness: 0.1, emissiveMap: tx, emissive: 0xffffff, emissiveIntensity: 0.35 }));
      f.userData = { k: k }; ctx.pickables.push(f); root.add(f); faces.push(f);
      var lock = new T.Group(), l1 = new T.Mesh(gLock, mat.tag), l2 = new T.Mesh(gBow, mat.steel);
      l2.position.y = 0.07; lock.add(l1, l2); lock.scale.setScalar(1.35); lock.visible = false; l1.castShadow = true; root.add(lock);
      blades.push({ a: a, out: 0, face: f, cv: cv, tx: tx, lock: lock, x: X(a.cab), y: slotY(a.slot) });
    });

    // a name plate and a beacon light on every cabinet
    var gPlate = new T.PlaneGeometry(W + 0.1, 0.3);
    var cones = [];
    R.cabs.forEach(function (c, i) {
      var cv = document.createElement('canvas'); cv.width = 768; cv.height = 88;
      var tx = new T.CanvasTexture(cv); tx.colorSpace = T.SRGBColorSpace; tx.anisotropy = 8;
      var p = new T.Mesh(gPlate, new T.MeshBasicMaterial({ map: tx, transparent: true, toneMapped: false }));
      p.position.set(X(i), base + tall + 0.33, D / 2 - 0.1); root.add(p);
      var g = new T.Group(), dome = new T.Mesh(new T.SphereGeometry(0.13, 22, 12, 0, 7, 0, Math.PI / 2), new T.MeshStandardMaterial({ color: 0x9aa5b1, roughness: 0.2, transparent: true, opacity: 0.92 })), collar = new T.Mesh(new T.CylinderGeometry(0.16, 0.17, 0.06, 24), mat.foot);
      dome.position.y = 0.03; g.add(collar, dome); g.position.set(X(i) + W / 2 - 0.12, base + tall + 0.13, -0.1); root.add(g);
      beacons.push({ plate: p, cv: cv, tx: tx, dome: dome });
      cones.push(cone(X(i) - W / 2 + 0.35)); cones[i].visible = false; root.add(cones[i]);
    });
    function cone(x) {
      var g = new T.Group(), o = new T.MeshStandardMaterial({ color: 0xff7a2f, roughness: 0.5 }), w = new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.5 });
      var foot = new T.Mesh(rounded(T, 0.42, 0.42, 0.05, 0.06), o), c1 = new T.Mesh(new T.CylinderGeometry(0.035, 0.15, 0.46, 24), o), c2 = new T.Mesh(new T.CylinderGeometry(0.075, 0.107, 0.12, 24), w);
      foot.rotation.x = -Math.PI / 2; foot.position.y = 0.03; c1.position.y = 0.28; c2.position.y = 0.31; g.add(foot, c1, c2);
      g.children.forEach(function (m) { m.castShadow = true; }); g.position.set(x, 0, D / 2 + 0.42); return g;
    }

    var bot = robot(); root.add(bot.g);

    function robot() {
      var g = new T.Group(), white = new T.MeshStandardMaterial({ color: 0xf4f7fb, roughness: 0.28, metalness: 0.05 }), ink = new T.MeshStandardMaterial({ color: 0x111820, roughness: 0.18, metalness: 0.3 }),
        blue = new T.MeshStandardMaterial({ color: 0x0a5ce6, roughness: 0.35, metalness: 0.1 }), glow = new T.MeshBasicMaterial({ color: 0x2bd38a, toneMapped: false }), rubber = new T.MeshStandardMaterial({ color: 0x20262e, roughness: 0.85 });
      function m(geo, material, x, y, z, parent) { var q = new T.Mesh(geo, material); q.position.set(x, y, z); q.castShadow = true; (parent || g).add(q); return q; }
      var trunk = new T.Group(); g.add(trunk);
      var pts = [[0, 0], [0.24, 0], [0.33, 0.06], [0.37, 0.2], [0.36, 0.42], [0.29, 0.6], [0.16, 0.68], [0, 0.7]].map(function (p) { return new T.Vector2(p[0], p[1]); });
      m(new T.LatheGeometry(new T.SplineCurve(pts).getPoints(28), 40), white, 0, 0.3, 0, trunk);
      m(new T.TorusGeometry(0.355, 0.028, 12, 44), blue, 0, 0.44, 0, trunk).rotation.x = Math.PI / 2;
      var wheels = [-1, 1].map(function (s) { var w = m(new T.TorusGeometry(0.17, 0.075, 14, 30), rubber, s * 0.3, 0.245, 0); w.rotation.y = Math.PI / 2; m(new T.CylinderGeometry(0.1, 0.1, 0.11, 24), blue, s * 0.3, 0.245, 0).rotation.z = Math.PI / 2; return w; });
      m(new T.SphereGeometry(0.1, 18, 12), rubber, 0, 0.1, -0.24);
      // the pulse on its chest
      var ecg = new T.CatmullRomCurve3([[-.17, 0], [-.09, 0], [-.055, .05], [-.01, -.07], [.04, .1], [.075, 0], [.17, 0]].map(function (p) { return new T.Vector3(p[0], p[1], 0.36 - Math.abs(p[0]) * 0.25); }), false, 'catmullrom', 0.05);
      m(new T.TubeGeometry(ecg, 60, 0.012, 8), glow, 0, 0.66, 0, trunk).castShadow = false;
      var head = new T.Group(); head.position.y = 1.16; g.add(head);
      m(new T.CylinderGeometry(0.08, 0.13, 0.24, 20), ink, 0, -0.16, 0, head);
      m(rounded(T, 0.62, 0.42, 0.44, 0.17, 10), white, 0, 0.13, 0, head);
      m(rounded(T, 0.5, 0.27, 0.06, 0.12, 10), ink, 0, 0.13, 0.215, head);
      var eyes = [-0.11, 0.11].map(function (x) { var e = m(new T.CapsuleGeometry(0.032, 0.05, 6, 14), glow, x, 0.14, 0.25, head); e.castShadow = false; return e; });
      m(new T.CylinderGeometry(0.012, 0.012, 0.16, 8), ink, 0.16, 0.42, 0, head);
      var tip = m(new T.SphereGeometry(0.04, 16, 12), new T.MeshBasicMaterial({ color: 0x2bd38a, toneMapped: false }), 0.16, 0.52, 0, head);
      [-1, 1].forEach(function (s) { m(new T.CylinderGeometry(0.075, 0.075, 0.05, 24), blue, s * 0.325, 0.13, 0, head).rotation.z = Math.PI / 2; });
      var arms = [-1, 1].map(function (s) { var a = new T.Group(); a.position.set(s * 0.37, 0.8, 0); g.add(a); m(new T.SphereGeometry(0.075, 18, 12), blue, 0, 0, 0, a); m(new T.CapsuleGeometry(0.048, 0.24, 6, 16), white, 0, -0.17, 0, a); m(new T.SphereGeometry(0.062, 16, 12), ink, 0, -0.35, 0, a); return a; });
      // a flat fan of light from the eyes: what it is reading right now
      var fan = new T.Mesh(new T.BufferGeometry(), new T.MeshBasicMaterial({ color: 0x2bd38a, transparent: true, opacity: 0.16, side: T.DoubleSide, depthWrite: false, toneMapped: false }));
      fan.geometry.setAttribute('position', new T.BufferAttribute(new Float32Array(9), 3)); fan.frustumCulled = false; root.add(fan);
      g.scale.setScalar(1.12);
      return { g: g, head: head, trunk: trunk, wheels: wheels, eyes: eyes, tip: tip, arms: arms, fan: fan, x: X(0), at: 0, wait: 1.2, to: 0, look: 0, face: 0 };
    }

    // ---- what changes: states, names, colours
    function face(bl, s) {
      var c = bl.cv.getContext('2d'), w = bl.cv.width, h = bl.cv.height, off = s.status === 'paused';
      c.fillStyle = off ? '#232c38' : bad(s) && s.status === 'down' ? '#4a1a20' : s.status === 'maintenance' ? '#1b2f4d' : '#1c2531'; c.fillRect(0, 0, w, h);
      c.textBaseline = 'middle'; c.font = '600 44px "IBM Plex Sans", system-ui, sans-serif'; c.fillStyle = off ? '#98a3b0' : '#f2f6fa';
      var right = s.status === 'up' ? (s.ms ? (s.ms >= 1000 ? (s.ms / 1000).toFixed(1) + ' s' : s.ms + ' ms') : 'up') : s.status === 'down' && s.code ? String(s.code) : WORD[s.status] || s.status;
      c.font = '500 34px "IBM Plex Mono", monospace'; var rw = c.measureText(right).width;
      c.fillStyle = s.status === 'down' ? '#ff9c9c' : /slow|retry|block/.test(s.status) ? '#ffcf7a' : off ? '#98a3b0' : s.status === 'maintenance' ? '#a9cbff' : '#8fe6bd'; c.textAlign = 'right'; c.fillText(right, w - 20, 40);
      c.textAlign = 'left'; c.font = '600 42px "IBM Plex Sans", system-ui, sans-serif'; c.fillStyle = off ? '#98a3b0' : '#f2f6fa';
      var name = s.name, room = w - 96 - rw - 44; while (name.length > 3 && c.measureText(name).width > room) name = name.slice(0, -2).trim() + '\u2026';
      c.fillText(name, 96, 40);
      var cells = s.cells || [], cw = (w - 96 - 20) / 24;
      for (var i = 0; i < 24; i++) { c.fillStyle = { up: '#279c69', slow: '#f0a92e', down: '#ff5757' }[cells[i]] || '#354152'; c.fillRect(96 + i * cw, 76, cw - 4, 13); }
      bl.tx.needsUpdate = true;
    }
    function apply() {
      var night = dark(), col = new T.Color();
      mat.shell.color.set(night ? 0x5b6878 : 0xe3e9f0); floor.material.opacity = night ? 0.45 : 0.2; rd.toneMappingExposure = night ? 0.86 : 1.02;
      all.forEach(function (a, k) {
        var s = R.cabs[a.cab].sites[a.slot], bl = blades[k]; bl.s = s; bl.want = s.status === 'down' ? 0.34 : s.status === 'retrying' ? 0.16 : 0;
        face(bl, s); leds.setColorAt(k, col.setHex(LED[s.status] || LED.up)); bl.lock.visible = !!s.warn;
      });
      leds.instanceColor.needsUpdate = true;
      R.cabs.forEach(function (c, i) {
        var b = beacons[i], g = b.cv.getContext('2d'), d = c.sites.filter(function (s) { return s.status === 'down'; }).length;
        b.down = c.shared && d >= 2; b.some = d > 0;
        g.clearRect(0, 0, 768, 88); g.textAlign = 'left'; g.textBaseline = 'middle'; g.fillStyle = '#' + ctx.color('--c-ink', '#14181f').getHexString();
        g.font = '600 52px "IBM Plex Sans", system-ui, sans-serif'; var t = c.name; while (t.length > 3 && g.measureText(t).width > 640) t = t.slice(0, -2).trim() + '\u2026';
        g.fillText(t, 10, 46); b.tx.needsUpdate = true;
        b.dome.material.color.set(b.some ? 0xff4b4b : 0x7f8b99); b.dome.material.emissive.set(b.some ? 0xff2020 : 0); 
        cones[i].visible = c.sites.some(function (s) { return s.status === 'maintenance'; });
      });
      var trouble = worst(); if (trouble !== R.trouble) { R.trouble = trouble; if (trouble >= 0) { bot.to = trouble; bot.wait = 0; } }
      place(ctx.still ? 1 : 0);
    }
    function worst() {
      var best = -1, r = 3; R.cabs.forEach(function (c, i) { var v = Math.min.apply(null, c.sites.map(rank)); if (v < r) { r = v; best = i; } }); return best;
    }
    function place(jump) {
      blades.forEach(function (b, k) {
        if (jump) b.out = b.want;
        var z = D / 2 - 0.16 + b.out;
        put(body, k, b.x, b.y, z - (D - 0.3) / 2); b.face.position.set(b.x, b.y, z + 0.006);
        put(leds, k, b.x - W / 2 + 0.17, b.y, z + 0.02); put(rims, k, b.x - W / 2 + 0.17, b.y, z + 0.012);
        b.lock.position.set(b.x + W / 2 + 0.1, b.y - 0.05, z + 0.2);
      });
      body.instanceMatrix.needsUpdate = leds.instanceMatrix.needsUpdate = rims.instanceMatrix.needsUpdate = true;
    }

    // ---- the camera shows up to four cabinets (two on a phone) and follows the robot along longer aisles
    var view = { x: 0, w: 1, z: 14 };
    function frameUp(w, h) {
      var show = Math.min(n, w < 520 ? 1.2 : w < 640 ? 2.6 : w < 900 ? 3 : 4), wide = show * STEP - 0.1, high = tall + 1.05, asp = w / h, t = Math.tan(cam.fov * Math.PI / 360);
      view.z = Math.max(high / 2 / t, wide / 2 / t / asp) + D; view.w = wide; view.n = show; aim(1);
    }
    function aim(jump) {
      var edge = Math.max(0, (n * STEP - view.w + 0.3) / 2), want = Math.max(-edge, Math.min(edge, (R.focus != null ? X(R.focus) : bot.x - STAND) + 0.35));
      view.x += (want - view.x) * (jump ? 1 : 0.045);
      cam.position.set(view.x - view.z * 0.15, tall * 0.5 + view.z * 0.17, view.z * 0.985); cam.lookAt(view.x, tall * 0.5 + 0.12, 0);
      key.target.position.set(view.x, 1, 0); key.position.set(view.x + 4, 9, 9);
      var s = view.w / 2 + 3, c = key.shadow.camera; if (c.right !== s) { c.left = -s; c.right = s; c.top = tall + 2; c.bottom = -4; c.far = 30; c.updateProjectionMatrix(); }
    }

    function patrol(t, dt) {
      var b = bot, goal = X(b.to) + STAND, dx = goal - b.x, z = D / 2 + 0.5, v = 0;
      if (Math.abs(dx) > 0.03) { v = Math.max(-1.5, Math.min(1.5, dx * 2.2)); b.x += v * dt; b.arrive = t; }
      else {
        if (b.wait > 0) b.wait -= dt;
        else {
          var c = R.cabs[b.at = b.to]; b.n = (b.n || 0) + 1;
          b.to = R.focus != null ? R.focus : R.trouble >= 0 && b.n % 2 ? R.trouble : (b.next = ((b.next == null ? b.at : b.next) + 1) % n);
          b.wait = c && R.trouble === b.to ? 6 : 3.4;
        }
      }
      var cab = R.cabs[b.to] || R.cabs[0], list = blades.filter(function (q) { return q.a.cab === b.to; });
      var target = list.filter(function (q) { return bad(q.s); })[0] || list[Math.floor((t - (b.arrive || 0)) / 0.8) % list.length];
      var moving = Math.abs(v) > 0.05, turn = moving ? Math.sign(v) * 1.2 : -0.8;      // drives sideways, then half turns to the rack so you still see its face
      var d = turn - b.face; b.face += d * Math.min(1, dt * 5); b.g.rotation.y = b.face;
      b.g.position.set(b.x, moving ? Math.abs(Math.sin(t * 9)) * 0.012 : 0, z);
      b.trunk.rotation.x = v * 0.02; b.wheels.forEach(function (w) { w.rotation.x += v * dt * 5; });
      var lift = target && !moving ? Math.max(-0.35, Math.min(0.5, (target.y - 1.3) * 0.42)) : 0; b.look += (lift - b.look) * Math.min(1, dt * 6); b.head.rotation.x = -b.look * 0.5; b.head.rotation.z = b.look * 0.25; var hy = moving ? 0 : -0.55; b.head.rotation.y += (hy - b.head.rotation.y) * Math.min(1, dt * 5);
      b.head.position.y = 1.16 + Math.sin(t * 2.1) * 0.008;
      var bl = (t % 4.3) < 0.13 ? 0.12 : 1; b.eyes.forEach(function (e) { e.scale.y = bl; });
      var hurt = cab.sites.some(function (s) { return s.status === 'down'; });
      b.tip.material.color.setHex(hurt ? 0xff4b4b : 0x2bd38a);
      var raise = !moving && hurt ? 2.3 : 0.12; b.arms.forEach(function (a, i) { var want = i ? raise : 0.12; a.rotation.x += ((moving ? Math.sin(t * 7 + i * 3) * 0.2 : -want) - a.rotation.x) * Math.min(1, dt * 5); a.rotation.z = i ? 0.12 : -0.12; });
      b.fan.visible = !moving && !!target && Math.abs(d) < 0.25;
      if (b.fan.visible) {
        var p = b.fan.geometry.attributes.position, zf = target.face.position.z + 0.02; b.head.updateWorldMatrix(true, false);
        var from = new T.Vector3(0, 0.14, 0.27).applyMatrix4(b.head.matrixWorld);
        p.setXYZ(0, from.x, from.y, from.z); p.setXYZ(1, target.x - W / 2 + 0.08, target.y, zf); p.setXYZ(2, target.x + W / 2 - 0.08, target.y, zf); p.needsUpdate = true;
        b.fan.material.color.setHex(LED[target.s.status] || LED.up);
      }
    }

    // hover: the site's name and state in words (a click opens it; the list below the scene holds the same links)
    var tip = el.querySelector('.vrr-tip'), ray = new T.Raycaster();
    function hover(e) {
      if (e.pointerType === 'touch') return;
      var b = rd.domElement.getBoundingClientRect(); ray.setFromCamera(new T.Vector2((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2), cam);
      var hit = ray.intersectObjects(faces)[0]; el.style.cursor = hit && R.onPick ? 'pointer' : ''; tip.hidden = !hit;
      if (!hit) return;
      var s = blades[hit.object.userData.k].s;
      tip.textContent = s.name + ': ' + (WORD[s.status] || s.status) + (s.note ? ', ' + s.note : '') + (s.warn ? '. ' + s.warn : '');
      tip.style.left = Math.max(8, Math.min(b.width - tip.offsetWidth - 8, e.clientX - b.left - tip.offsetWidth / 2)) + 'px'; tip.style.top = Math.max(4, e.clientY - b.top - tip.offsetHeight - 14) + 'px';
    }
    function leave() { tip.hidden = true; }
    el.addEventListener('pointermove', hover); el.addEventListener('pointerleave', leave);
    var themed = new MutationObserver(function () { apply(); if (R.handle) R.handle.redraw(); }); themed.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    var mq = matchMedia('(prefers-color-scheme: dark)'), onMq = function () { apply(); if (R.handle) R.handle.redraw(); }; mq.addEventListener('change', onMq);

    R.trouble = -1; R.apply = apply; R.goto = function (i) { R.focus = i; if (i != null) { bot.to = i; bot.wait = 3; } if (ctx.still) { settle(); aim(1); R.handle.redraw(); } };
    apply(); place(1);
    function settle() { bot.x = X(bot.to) + STAND; bot.face = -0.8; patrol(1, 1); }
    bot.x = X(Math.max(0, bot.to)) + STAND; bot.face = -0.8; if (ctx.still) settle();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(function () { if (el.__room === R && el.__nd) { apply(); R.handle.redraw(); } });
    R.where = function () { var o = {}; blades.forEach(function (b) { var p = b.face.position.clone().project(cam); o[b.s.id] = [(p.x + 1) / 2 * el.clientWidth, (1 - p.y) / 2 * el.clientHeight]; }); return o; };

    return {
      resize: frameUp,
      frame: function (t, dt) {
        if (!ctx.still) {
          var moved = false; blades.forEach(function (b) { var d = b.want - b.out; if (Math.abs(d) > 0.002) { b.out += d * Math.min(1, dt * 5); moved = true; } }); if (moved) place(0);
          patrol(t, dt); aim(0);
          beacons.forEach(function (b) { b.dome.material.emissiveIntensity = b.some ? (b.down ? 0.9 + 0.7 * Math.sin(t * 5) : 0.8) : 0; });
        }
      },
      pick: function (o) { var b = blades[o.userData.k]; if (b && R.onPick) R.onPick(b.s.id); },
      dispose: function () { themed.disconnect(); mq.removeEventListener('change', onMq); el.removeEventListener('pointermove', hover); el.removeEventListener('pointerleave', leave); env.dispose(); R.apply = null; }
    };
  }

  window.VRROOM = {
    show: show,
    focus: function (el, rackKey) { var R = el.__room; if (!R || !R.goto) return; var i = R.cabs.findIndex(function (c) { return c.keys && c.keys.indexOf(rackKey) >= 0; }); R.goto(i < 0 ? null : i); },
    where: function (el) { return el.__room && el.__room.where ? el.__room.where() : {}; }
  };

  // times for forms: <input type="datetime-local"> works in the visitor's own time zone
  var VR = window.VR = window.VR || {};
  VR.tz = function () { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (e) { return ''; } };
  VR.toIso = function (local) { var d = new Date(local); return local && !isNaN(d) ? d.toISOString() : ''; };
  VR.toLocal = function (iso) { var d = iso ? new Date(iso) : new Date(Date.now() + 36e5); if (!iso) d.setMinutes(0, 0, 0); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16); };
  VR.localTime = function (iso) { return iso ? new Date(iso).toLocaleString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''; };
})();
