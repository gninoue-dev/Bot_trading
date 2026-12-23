// La pieuvre et les devises. Chaque pièce monte ou descend selon la force de sa devise.
// Au balayage, les 8 tentacules touchent les pièces. Ensuite, chaque position ouverte est tenue par deux tentacules.
import * as T from "./three.module.min.js";

const PIECES = { EUR: "€", USD: "$", GBP: "£", JPY: "¥", CHF: "Fr", CAD: "C$", AUD: "A$", NZD: "NZ$",
  XAU: "Or", XAG: "Ag", OIL: "Oil", SPX: "500", NDX: "100", BTC: "₿", ETH: "Ξ", SOL: "◎", XRP: "XRP" };
const TEINTES = { XAU: 0xf0b440, XAG: 0xb9c7cc, OIL: 0x54626a, SPX: 0x4f8fc0, NDX: 0x4f8fc0, BTC: 0xf08a3c, ETH: 0x8f9be0, SOL: 0x9a7be0, XRP: 0x8aa7b5 };
const GAIN = 0x6fe0a8, PERTE = 0xff8c79, FOND = 0x073238;
const calme = matchMedia("(prefers-reduced-motion: reduce)");

// Les deux pièces d'un actif, quel que soit le nom donné par le courtier (EURUSDm, GOLD, USTEC…)
export function pieces(s) {
  s = s.toUpperCase();
  for (const [motif, p] of [[/^(XAU|GOLD)/, "XAU"], [/^(XAG|SILVER)/, "XAG"], [/OIL|^WTI|^BRENT/, "OIL"], [/500|^SPX/, "SPX"], [/NAS|USTEC|US100|NDX/, "NDX"]])
    if (motif.test(s)) return p === "XAU" || p === "XAG" ? [p, "USD"] : [p];
  return [s.slice(0, 3), s.slice(3, 6)].filter(c => PIECES[c]);
}

function etiquette() {
  const c = document.createElement("canvas"); c.width = 256; c.height = 64;
  const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace;
  const s = new T.Sprite(new T.SpriteMaterial({ map: t, transparent: true, depthWrite: false }));
  s.scale.set(1.9, .475, 1);
  s.ecrire = (texte, couleur) => {
    if (s.dit === texte + couleur) return; s.dit = texte + couleur;
    const g = c.getContext("2d"); g.clearRect(0, 0, 256, 64); g.font = "600 34px Instrument, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
    g.lineWidth = 7; g.strokeStyle = "#062a2f"; g.strokeText(texte, 128, 32); g.fillStyle = couleur; g.fillText(texte, 128, 32); t.needsUpdate = true;
  };
  return s;
}

function piece(code) {
  const teinte = TEINTES[code] ?? 0xe6d3a1;
  const c = document.createElement("canvas"); c.width = c.height = 256; const g = c.getContext("2d");
  const css = "#" + teinte.toString(16).padStart(6, "0");
  g.fillStyle = css; g.fillRect(0, 0, 256, 256); g.strokeStyle = "#0008"; g.lineWidth = 6; g.beginPath(); g.arc(128, 128, 108, 0, 7); g.stroke();
  const mot = PIECES[code]; g.fillStyle = "#10262a"; g.textAlign = "center"; g.textBaseline = "middle";
  g.font = `600 ${mot.length > 2 ? 78 : mot.length > 1 ? 104 : 150}px Instrument, sans-serif`; g.fillText(mot, 128, 134);
  const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 4;
  const metal = o => new T.MeshStandardMaterial({ roughness: .42, metalness: .1, ...o });
  const face = metal({ map: t });
  const m = new T.Mesh(new T.CylinderGeometry(.62, .62, .16, 40), [metal({ color: teinte }), face, face]);
  m.geometry.rotateY(Math.PI / 2); m.geometry.rotateX(Math.PI / 2);   // la face regarde vers +z
  return m;
}

// Tube souple dont la forme est recalculée à chaque image
class Tentacule {
  constructor(i, matiere) {
    this.i = i; this.a = (i + .5) / 8 * Math.PI * 2; this.N = 34; this.R = 9;
    const n = (this.N + 1) * (this.R + 1), index = [];
    for (let s = 0; s < this.N; s++) for (let r = 0; r < this.R; r++) { const p = s * (this.R + 1) + r, q = p + this.R + 1; index.push(p, q, p + 1, q, q + 1, p + 1); }
    this.g = new T.BufferGeometry(); this.g.setIndex(index);
    this.pos = new Float32Array(n * 3); this.nor = new Float32Array(n * 3); this.col = new Float32Array(n * 3);
    this.g.setAttribute("position", new T.BufferAttribute(this.pos, 3)); this.g.setAttribute("normal", new T.BufferAttribute(this.nor, 3)); this.g.setAttribute("color", new T.BufferAttribute(this.col, 3));
    this.mesh = new T.Mesh(this.g, matiere); this.mesh.frustumCulled = false;
    this.bout = new T.Vector3(Math.cos(this.a) * 3, -.8, Math.sin(this.a) * 3); this.teinte = new T.Color(0xd89a2c); this.but = null;
  }
  maj(t, dt, couleur) {
    const { a, N, R } = this, P = Tentacule.p;
    const vise = this.but ?? P[4].set(Math.cos(a + Math.sin(t * .3 + this.i) * .18) * 3, -.75 + Math.sin(t * .8 + this.i * 2) * .25, Math.sin(a + Math.sin(t * .3 + this.i) * .18) * 3);
    this.bout.lerp(vise, 1 - Math.exp(-dt * 5));
    this.teinte.lerp(couleur, 1 - Math.exp(-dt * 4));
    const loin = Math.hypot(this.bout.x, this.bout.z);
    P[0].set(Math.cos(a) * .55, .35, Math.sin(a) * .55);
    P[1].set(Math.cos(a) * 1.9, -.9, Math.sin(a) * 1.9);
    P[2].copy(this.bout).multiplyScalar(this.but ? .72 : .85); P[2].y = this.but ? -.7 : -1.1;
    P[3].copy(this.bout);
    const C = Tentacule.c, D = Tentacule.d, U = Tentacule.u, V = Tentacule.v, haut = Tentacule.haut;
    let k = 0;
    for (let s = 0; s <= N; s++) {
      const u = s / N, w = 1 - u, b0 = w * w * w, b1 = 3 * w * w * u, b2 = 3 * w * u * u, b3 = u * u * u;
      C.set(0, 0, 0).addScaledVector(P[0], b0).addScaledVector(P[1], b1).addScaledVector(P[2], b2).addScaledVector(P[3], b3);
      const onde = Math.sin(u * 7 - t * 1.8 + this.i) * .16 * Math.sin(u * Math.PI) * Math.min(1.4, loin / 4);
      C.x += -Math.sin(a) * onde; C.z += Math.cos(a) * onde; C.y += onde * .5;
      D.set(0, 0, 0).addScaledVector(P[1], w * w).addScaledVector(P[0], -w * w).addScaledVector(P[2], 2 * w * u).addScaledVector(P[1], -2 * w * u).addScaledVector(P[3], u * u).addScaledVector(P[2], -u * u).normalize();
      U.crossVectors(D, haut).normalize(); V.crossVectors(U, D);
      const r = .3 * Math.pow(w, .8) + .045, vif = Math.max(0, u * 1.6 - .6);
      for (let j = 0; j <= R; j++, k += 3) {
        const o = j / R * Math.PI * 2, x = Math.cos(o), y = Math.sin(o), ventouse = y < -.5 && s % 2 ? .78 : 1;
        const nx = U.x * x + V.x * y, ny = U.y * x + V.y * y, nz = U.z * x + V.z * y;
        this.pos[k] = C.x + nx * r * ventouse; this.pos[k + 1] = C.y + ny * r * ventouse; this.pos[k + 2] = C.z + nz * r * ventouse;
        this.nor[k] = nx; this.nor[k + 1] = ny; this.nor[k + 2] = nz;
        const clair = y < -.4 ? 1.35 : 1, base = Tentacule.or;
        this.col[k] = (base.r + (this.teinte.r - base.r) * vif) * clair; this.col[k + 1] = (base.g + (this.teinte.g - base.g) * vif) * clair; this.col[k + 2] = (base.b + (this.teinte.b - base.b) * vif) * clair;
      }
    }
    for (const n of ["position", "normal", "color"]) this.g.attributes[n].needsUpdate = true;
  }
}
Tentacule.p = Array.from({ length: 5 }, () => new T.Vector3());
for (const n of ["c", "d", "u", "v"]) Tentacule[n] = new T.Vector3();
Tentacule.haut = new T.Vector3(0, 1, 0); Tentacule.or = new T.Color(0xd89a2c);

export function creerScene(toile, choisir) {
  const rendu = new T.WebGLRenderer({ canvas: toile, antialias: true });
  const scene = new T.Scene(); scene.background = new T.Color(FOND); scene.fog = new T.Fog(FOND, 15, 32);
  const camera = new T.PerspectiveCamera(42, 1, .1, 60);
  scene.add(new T.HemisphereLight(0xcdf3ec, 0x0a3f46, 2.1));
  const soleil = new T.DirectionalLight(0xfff0cf, 2.6); soleil.position.set(4, 9, 7); scene.add(soleil);

  // Corps : une sphère étirée vers l'arrière, tachetée
  const pieuvre = new T.Group(); scene.add(pieuvre);
  const peau = new T.MeshStandardMaterial({ vertexColors: true, roughness: .5 });
  const forme = new T.SphereGeometry(1, 48, 36), p = forme.attributes.position, taches = new Float32Array(p.count * 3), or = new T.Color(0xd89a2c), brun = new T.Color(0xa65f1a), q = new T.Color();
  for (let i = 0; i < p.count; i++) {
    let x = p.getX(i), y = p.getY(i), z = p.getZ(i); const h = Math.max(0, y);
    q.copy(or).lerp(brun, Math.max(0, Math.sin(x * 9) * Math.sin(y * 8 + 1) * Math.sin(z * 9)) * .9); taches.set([q.r, q.g, q.b], i * 3);
    p.setXYZ(i, x * (1 + h * .18) * (y < 0 ? .86 : 1), y * (y > 0 ? 1.55 : .75), z * (1 + h * .12) - h * h * .75);
  }
  forme.setAttribute("color", new T.BufferAttribute(taches, 3)); forme.computeVertexNormals();
  const corps = new T.Mesh(forme, peau); corps.position.y = .95; pieuvre.add(corps);
  const yeux = [-1, 1].map(c => {
    const o = new T.Group(); o.position.set(c * .62, 1.02, .72);
    o.add(new T.Mesh(new T.SphereGeometry(.27, 24, 18), new T.MeshStandardMaterial({ color: 0xfff6dc, roughness: .2 })));
    const n = new T.Mesh(new T.SphereGeometry(.13, 18, 14), new T.MeshStandardMaterial({ color: 0x10262a, roughness: .1 })); n.scale.set(1.5, .95, .5); n.position.z = .225; o.add(n);
    pieuvre.add(o); return o;
  });
  const bras = Array.from({ length: 8 }, (_, i) => new Tentacule(i, peau)); bras.forEach(b => scene.add(b.mesh));

  // Pièces : les 8 devises tout près, le reste autour. La ligne sous une pièce mène à son niveau zéro.
  const monde = {}, codes = Object.keys(PIECES);
  codes.forEach((code, i) => {
    const proche = i < 8, n = proche ? 8 : codes.length - 8, a = ((proche ? i : i - 8) + (proche ? .5 : .2)) / n * Math.PI * 2, r = proche ? 4.7 : 6.8;
    const o = new T.Group(); o.position.set(Math.cos(a) * r, 0, Math.sin(a) * r); o.visible = false;
    const m = piece(code); m.userData.code = code; const nom = etiquette(); o.add(m, nom);
    const tige = new T.Mesh(new T.CylinderGeometry(.018, .018, 1, 6), new T.MeshBasicMaterial({ color: 0x3d8188 })); o.add(tige);
    const socle = new T.Mesh(new T.RingGeometry(.3, .36, 32), new T.MeshBasicMaterial({ color: 0x3d8188, side: T.DoubleSide })); socle.rotation.x = -Math.PI / 2; socle.position.y = -1.3; o.add(socle);
    scene.add(o); monde[code] = { o, m, nom, tige, but: 0, h: 0, i };
  });
  // Plancton
  const pl = new Float32Array(360); for (let i = 0; i < 360; i += 3) { pl[i] = (Math.random() - .5) * 26; pl[i + 1] = Math.random() * 9 - 2; pl[i + 2] = (Math.random() - .5) * 26; }
  const plancton = new T.Points(new T.BufferGeometry().setAttribute("position", new T.BufferAttribute(pl, 3)), new T.PointsMaterial({ color: 0x8fd0c8, size: .045 })); scene.add(plancton);

  const liens = [];   // un arc par position, entre ses deux pièces
  let etat = { phase: "repos", positions: [] }, choix = null, tour = .35, haut = .46, tire = null;
  const cible = b => { const v = monde[b]; return v?.o.visible ? v : null; };
  const presents = () => codes.filter(c => monde[c].o.visible);

  function maj(e) {
    etat = e;
    const f = { ...e.forces }, vus = new Set(Object.keys(e.forces ?? {}));
    for (const [s, a] of Object.entries(e.actifs ?? {})) for (const c of pieces(s)) { vus.add(c); if (!(c in (e.forces ?? {}))) f[c] = a.var_5j; }
    for (const code of codes) {
      const v = monde[code]; v.o.visible = vus.has(code); if (!v.o.visible) continue;
      const x = f[code] ?? 0; v.but = Math.max(-1, Math.min(2.2, x * .75));
      v.nom.ecrire(`${code === "SPX" ? "US500" : code === "NDX" ? "NAS100" : code} ${x > 0 ? "+" : ""}${x.toFixed(1)} %`, x >= 0 ? "#6fe0a8" : "#ff8c79");
    }
    while (liens.length) { const l = liens.pop(); scene.remove(l); l.geometry.dispose(); l.material.dispose(); }
    e.positions?.slice(0, 4).forEach(po => {
      const c = pieces(po.symbole); if (c.length < 2 || !cible(c[0]) || !cible(c[1])) return;
      const l = new T.Mesh(new T.BufferGeometry(), new T.MeshBasicMaterial({ color: po.profit >= 0 ? GAIN : PERTE })); l.userData.c = c; liens.push(l); scene.add(l);
    });
    if (calme.matches) image(performance.now());
  }

  function tenir(t) {   // qui tient quoi
    bras.forEach(b => { b.but = null; b.vif = Tentacule.or; });
    if (etat.phase === "balayage") {
      const l = presents(); if (!l.length) return;
      bras.forEach((b, i) => { const v = monde[l[(Math.floor(t * 1.4 + i * .37) * 5 + i * 3) % l.length]]; b.but = v.pointe; });
      return;
    }
    const libres = new Set(bras);
    etat.positions?.slice(0, 4).forEach(po => {
      const teinte = po.profit >= 0 ? vert : rouge;
      for (const c of pieces(po.symbole).slice(0, 2)) {
        const v = cible(c); if (!v) continue;
        const angle = Math.atan2(v.o.position.z, v.o.position.x), ecart = b => Math.abs(Math.atan2(Math.sin(b.a - angle), Math.cos(b.a - angle)));
        const b = [...libres].sort((x, y) => ecart(x) - ecart(y))[0]; if (!b) return;
        libres.delete(b); b.but = v.pointe; b.vif = teinte;
      }
    });
    if (choix && cible(choix)) { const v = monde[choix], b = [...libres].sort((x, y) => x.bout.distanceTo(v.pointe) - y.bout.distanceTo(v.pointe))[0]; if (b && !bras.some(x => x.but === v.pointe)) b.but = v.pointe; }
  }
  const vert = new T.Color(GAIN), rouge = new T.Color(PERTE);
  for (const v of Object.values(monde)) v.pointe = new T.Vector3();

  let avant = performance.now();
  const milieu = new T.Vector3(), regard = new T.Vector3();
  function image(ms) {
    const fixe = calme.matches, dt = fixe ? 10 : Math.min(.05, (ms - avant) / 1000), t = fixe ? 0 : ms / 1000; avant = ms;
    if (!tire && !fixe) tour += dt * .035;
    const large = toile.clientWidth / Math.max(1, toile.clientHeight), d = large < .9 ? 24 : large < 1.25 ? 20 : 16.5;
    camera.position.set(Math.sin(tour) * Math.cos(haut) * d, Math.sin(haut) * d + .6, Math.cos(tour) * Math.cos(haut) * d); camera.lookAt(0, -.3, 0); scene.fog.near = d; scene.fog.far = d + 17;
    pieuvre.rotation.y = Math.atan2(Math.sin(tour - pieuvre.rotation.y), Math.cos(tour - pieuvre.rotation.y)) * (1 - Math.exp(-dt * 1.5)) + pieuvre.rotation.y;
    for (const v of Object.values(monde)) {
      if (!v.o.visible) continue;
      v.h += (v.but - v.h) * (1 - Math.exp(-dt * 3)); const y = v.h + .6 + Math.sin(t + v.i) * .05;
      v.m.position.y = y; v.nom.position.y = y + .95; v.m.rotation.y = tour + Math.sin(t * .6 + v.i) * .35; v.m.scale.setScalar(v.o === monde[choix]?.o ? 1.25 : 1);
      v.tige.scale.y = y + 1.3; v.tige.position.y = (y - 1.3) / 2;
      v.pointe.copy(v.o.position).multiplyScalar(1 - .5 / v.o.position.length()); v.pointe.y = y - .25;
    }
    tenir(t); bras.forEach(b => b.maj(t, dt, b.vif));
    const pense = etat.phase === "réflexion", souffle = 1 + Math.sin(t * (pense ? 5 : 1.6)) * (pense ? .055 : .02);
    corps.scale.set(souffle, 2 - souffle, souffle);
    const vise = bras.find(b => b.but); yeux.forEach(o => { if (vise) { o.lookAt(regard.copy(vise.bout)); o.rotation.y = Math.max(-.6, Math.min(.6, o.rotation.y)); o.rotation.x = Math.max(-.45, Math.min(.1, o.rotation.x)); o.rotation.z = 0; } else o.rotation.set(-.35, Math.sin(t * .5) * .3, 0); });
    for (const l of liens) {
      const [A, B] = l.userData.c.map(c => monde[c].m.getWorldPosition(new T.Vector3())); milieu.copy(A).add(B).multiplyScalar(.5); milieu.y += 1.2 + A.distanceTo(B) * .28;
      if (l.dernier === undefined || Math.abs(l.dernier - A.y - B.y) > .01) { l.geometry.dispose(); l.geometry = new T.TubeGeometry(new T.QuadraticBezierCurve3(A, milieu.clone(), B), 40, .045, 6); l.dernier = A.y + B.y; }
    }
    plancton.rotation.y = t * .01;
    rendu.render(scene, camera);
  }
  const taille = () => { rendu.setPixelRatio(Math.min(devicePixelRatio, 2)); rendu.setSize(toile.clientWidth, toile.clientHeight, false); camera.aspect = toile.clientWidth / Math.max(1, toile.clientHeight); camera.updateProjectionMatrix(); image(performance.now()); };
  new ResizeObserver(taille).observe(toile);
  const boucle = ms => { if (!calme.matches && !document.hidden) image(ms); requestAnimationFrame(boucle); }; requestAnimationFrame(boucle);

  toile.addEventListener("pointerdown", e => { tire = { x: e.clientX, y: e.clientY, tour, haut, bouge: 0 }; toile.setPointerCapture(e.pointerId); });
  toile.addEventListener("pointermove", e => { if (!tire) return; const dx = e.clientX - tire.x, dy = e.clientY - tire.y; tire.bouge = Math.max(tire.bouge, Math.hypot(dx, dy)); tour = tire.tour - dx * .008; haut = Math.max(.15, Math.min(1.2, tire.haut + dy * .006)); if (calme.matches) image(0); });
  toile.addEventListener("pointerup", e => {
    const clic = tire && tire.bouge < 6; tire = null; if (!clic) return;
    const r = toile.getBoundingClientRect(), rayon = new T.Raycaster(); rayon.setFromCamera(new T.Vector2((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2), camera);
    choisir(rayon.intersectObjects(presents().map(c => monde[c].m))[0]?.object.userData.code ?? null);
  });
  toile.addEventListener("pointercancel", () => { tire = null; });
  return { maj, choisir(c) { choix = c; if (calme.matches) image(0); } };
}
