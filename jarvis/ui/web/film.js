// How the hologram is filmed: real metal (PBR), particles that are simulated on
// the graphics chip, vapour that light travels through (ray marched), and an
// anamorphic lens. holo.html decides what is shown; this file how it looks.
//
// LEVELS runs from the full picture down to what weak built-in graphics can draw.
import * as THREE from "three";

export const LEVELS = [
  { name: "full",   ratio: 2,    samples: 4, dust: 128, vapour: 3, steps: 26, lens: true },
  { name: "high",   ratio: 1.25, samples: 4, dust: 96,  vapour: 4, steps: 20, lens: true },
  { name: "medium", ratio: 1,    samples: 4, dust: 80,  vapour: 5, steps: 14, lens: true },
  { name: "light",  ratio: 1,    samples: 2, dust: 64,  vapour: 0, steps: 0,  lens: true },
  { name: "plain",  ratio: 1,    samples: 2, dust: 48,  vapour: 0, steps: 0,  lens: false },
];

// ---------------------------------------------------------------- full-screen passes
const flat = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
const sheet = new THREE.Mesh(new THREE.BufferGeometry()
  .setAttribute("position", new THREE.Float32BufferAttribute([-1, -1, 0, 3, -1, 0, -1, 3, 0], 3))
  .setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 2, 0, 0, 2], 2)));
sheet.frustumCulled = false;
const stage = new THREE.Scene(); stage.add(sheet);
const FLAT_VERTEX = "varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }";
const pass = (uniforms, fragmentShader) => new THREE.ShaderMaterial({
  uniforms, fragmentShader, vertexShader: FLAT_VERTEX, depthTest: false, depthWrite: false });
function draw(renderer, material, target) {
  sheet.material = material; renderer.setRenderTarget(target); renderer.render(stage, flat);
}
const plate = (w, h, more = {}) => new THREE.WebGLRenderTarget(Math.max(2, w | 0), Math.max(2, h | 0),
  { format: THREE.RGBFormat, type: THREE.UnsignedInt101111Type, depthBuffer: false, ...more });   // bright colours in 4 bytes

// ---------------------------------------------------------------- metal and glass
// The room that the metal mirrors: a dark one with a few warm soft lights.
function room(renderer) {
  const s = new THREE.Scene(), box = new THREE.BoxGeometry(1, 1, 1);
  const wall = new THREE.Mesh(box, new THREE.MeshBasicMaterial({ color: 0x0d0a08, side: THREE.BackSide }));
  wall.scale.setScalar(20); s.add(wall);
  for (const [colour, power, x, y, z, w, h, d] of [
    [0xffe2b8, 14, 0, 9, 2, 9, .2, 2.2], [0xffc27a, 9, -9, 2, 3, .2, 7, 1.2], [0xfff2de, 8, 9, 1, -1, .2, 8, .8],
    [0xe08a3c, 5, 2, -9, 3, 8, .2, 1.5], [0xffedd2, 6, 0, 2, 9, 5, .5, .2]]) {
    const m = new THREE.Mesh(box, new THREE.MeshBasicMaterial({ color: new THREE.Color(colour).multiplyScalar(power) }));
    m.position.set(x, y, z); m.scale.set(w, h, d); s.add(m);
  }
  const maker = new THREE.PMREMGenerator(renderer), map = maker.fromScene(s, .02).texture;
  maker.dispose(); s.traverse(o => o.material?.dispose()); box.dispose();
  return map;
}
// Fine turning marks, as a lathe leaves them
function brushed() {
  const c = document.createElement("canvas"); c.width = 4; c.height = 256;
  const g = c.getContext("2d");
  for (let y = 0; y < 256; y++) { const v = 150 + Math.random() * 90 | 0; g.fillStyle = `rgb(${v},${v},${v})`; g.fillRect(0, y, 4, 1); }
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 4; return t;
}
// A piece of a hollow ball between two latitudes, with rounded edges: the edge
// is what catches the light and makes it look machined.
function piece(R, thick, lat0, lat1, from, to) {
  const mid = (lat0 + lat1) / 2, half = (lat1 - lat0) / 2 * R, edge = Math.min(thick, half) * .38, profile = [];
  for (const [sx, sy, a0] of [[1, 1, 0], [-1, 1, 1], [-1, -1, 2], [1, -1, 3]])
    for (let k = 0; k <= 4; k++) {
      const a = (a0 + k / 4) * Math.PI / 2;
      profile.push([sx * (half - edge) + Math.cos(a) * edge, sy * (thick / 2 - edge) + Math.sin(a) * edge]);
    }
  const closed = to - from > 6.28, n = Math.ceil((to - from) * 22), rows = [];
  if (!closed) for (const [off, k] of [[0, 0], [0, .8], [.35, .95]]) rows.push([from + off * edge / R, k]);
  for (let i = 0; i <= n; i++) {
    const inset = closed ? 0 : edge / R; rows.push([from + inset + (to - from - 2 * inset) * i / n, 1]);
  }
  if (!closed) for (const [off, k] of [[.35, .95], [0, .8], [0, 0]]) rows.push([to - off * edge / R, k]);
  const pos = [], uv = [], index = [], P = profile.length;
  for (const [phi, k] of rows) for (let j = 0; j <= P; j++) {
    const [u, v] = profile[j % P], lat = mid + u * k / R, r = R + v * k;
    pos.push(Math.cos(lat) * Math.cos(phi) * r, Math.sin(lat) * r, Math.cos(lat) * Math.sin(phi) * r);
    uv.push(phi * R * 2, (u + v) * 3);
  }
  for (let i = 0; i < rows.length - 1; i++) for (let j = 0; j < P; j++) {
    const a = i * (P + 1) + j, b = a + P + 1; index.push(a, a + 1, b, b, a + 1, b + 1);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(index); g.computeVertexNormals(); return g;
}
export function metals() {
  const marks = brushed();
  const make = (color, roughness, more) => new THREE.MeshPhysicalMaterial({
    color, metalness: 1, roughness, roughnessMap: marks, side: THREE.DoubleSide, ...more });
  return { gold: make(0xc8924f, .42, { anisotropy: .6 }),
           steel: make(0x6d655d, .5, { anisotropy: .4, clearcoat: .35, clearcoatRoughness: .3 }),
           model: new THREE.MeshPhysicalMaterial({ color: 0xb08a60, metalness: 1, roughness: .46, clearcoat: .25,
                                                   clearcoatRoughness: .25, side: THREE.DoubleSide }) };
}
// The heart: a white-hot bead in glass, inside three thin broken bands that turn
export function heart({ gold, steel }, glow) {
  const g = new THREE.Group(), deg = Math.PI / 180, shells = [];
  const shell = (axis, speed, ...pieces) => {
    const s = new THREE.Group(); s.rotation.set(...axis); const turning = new THREE.Group(); s.add(turning);
    for (const [material, ...shape] of pieces) turning.add(new THREE.Mesh(piece(...shape), material));
    turning.userData.speed = speed; shells.push(turning); g.add(s);
  };
  const around = (material, count, gap, R, thick, lat0, lat1) => Array.from({ length: count }, (_, i) => {
    const w = Math.PI * 2 / count; return [material, R, thick, lat0 * deg, lat1 * deg, i * w + gap / 2, (i + 1) * w - gap / 2]; });
  shell([.5, 0, .35], .22, ...around(gold, 3, .3, .36, .016, 24, 32), ...around(gold, 3, .3, .36, .016, -32, -24));
  shell([-.75, 0, .2], -.34, ...around(steel, 5, .3, .3, .016, -5, 5));
  shell([.15, 0, -.95], .5, [gold, .41, .008, -1.2 * deg, 1.2 * deg, 0, Math.PI * 2]);
  const bead = new THREE.Mesh(new THREE.SphereGeometry(.085, 32, 16), new THREE.MeshBasicMaterial());
  const glass = new THREE.Mesh(new THREE.SphereGeometry(.2, 48, 24), new THREE.MeshPhysicalMaterial({
    color: 0x000000, roughness: .06, clearcoat: 1, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
  const lamp = new THREE.PointLight(0xffffff, 1, 6, 2);
  g.add(bead, glass, lamp);
  g.userData.tick = (dt, voice) => {
    for (const s of shells) s.rotation.y += s.userData.speed * dt * (1 + voice * 3);
    bead.material.color.copy(glow.value).multiplyScalar(4 + voice * 9);
    lamp.color.copy(glow.value); lamp.intensity = 1.6 + voice * 6;
  };
  return g;
}

// ---------------------------------------------------------------- his mind
// As in the films: a dense ball of light in layers, each turning its own way.
// Broken arcs, rulers of fine marks, lines like a circuit's that turn at right
// angles, rows like writing, spokes to the heart. Light runs along all of them.
export function lattice({ glow, clock, voice }) {
  let state = 11; const rand = () => (state = (state * 16807) % 2147483647) / 2147483647;
  const between = (a, b) => a + (b - a) * rand(), TURN = Math.PI * 2;
  const pos = [], along = [], look = [], spin = [];
  let R = 1, axis = null, speed = 0; const lean = new THREE.Quaternion(), v = new THREE.Vector3();
  const at = (lat, lon, r = R) => [Math.cos(lat) * Math.cos(lon) * r, Math.sin(lat) * r, Math.cos(lat) * Math.sin(lon) * r];
  const line = (p, q, a, b, seed, power) => {
    pos.push(...v.fromArray(p).applyQuaternion(lean).toArray(), ...v.fromArray(q).applyQuaternion(lean).toArray()); along.push(a, b); look.push(seed, power, seed, power); spin.push(...axis, speed, ...axis, speed);
  };
  const arc = (lat, from, to, power, r = R) => {
    const n = Math.max(1, Math.ceil(Math.abs(to - from) * 14)), s = rand();
    for (let i = 0; i < n; i++) line(at(lat, from + (to - from) * i / n, r), at(lat, from + (to - from) * (i + 1) / n, r), i / n, (i + 1) / n, s, power);
  };
  for (const [radius, arcs, rulers, traces, rows, rate] of [
    [.5, 26, 3, 14, 6, .3], [.64, 30, 4, 20, 12, -.22], [.78, 34, 5, 26, 18, .17], [.9, 38, 5, 34, 24, -.13],
    [1.01, 40, 6, 40, 30, .1], [1.1, 34, 6, 30, 22, -.075], [1.19, 18, 4, 12, 8, .05]]) {
    R = radius; speed = rate;
    axis = new THREE.Vector3(between(-1, 1), between(.3, 1), between(-1, 1)).normalize().toArray();
    lean.set(between(-1, 1), between(-1, 1), between(-1, 1), between(-1, 1)).normalize();
    const lat = () => Math.asin(between(-.96, .96)), edge = radius > 1.15 ? .6 : 1;
    for (let i = 0; i < arcs * 1.5; i++) {                                  // broken arcs, some of them doubled
      const l = lat(), a = rand() * TURN, long = between(.3, 1) ** 2 * 4.6, power = between(.25, 1) * edge;
      arc(l, a, a + long, power); if (rand() < .35) arc(l + .022 / R, a + .1, a + long * between(.3, .9), power * .7);
    }
    for (let i = 0; i < rulers * 1.4; i++) {                                // fine marks beside an arc
      const l = lat(), a = rand() * TURN, long = between(.6, 2.6), n = Math.round(long * Math.cos(l) * R / .017), s = rand();
      for (let k = 0; k < n; k++) {
        const lon = a + long * k / n, tall = (k % 10 === 0 ? .055 : k % 5 === 0 ? .036 : .02) / R;
        line(at(l, lon), at(l + tall, lon), k / n, k / n, s, (k % 10 === 0 ? 1 : .55) * edge);
      }
    }
    for (let i = 0; i < traces * 1.6; i++) {                                // a circuit's lines, ending in a node
      let l = lat() * .85, o = rand() * TURN, way = rand() < .5; const s = rand(), n = 3 + rand() * 5 | 0;
      for (let k = 0; k < n; k++, way = !way) {
        const step = between(.05, .26) * (rand() < .5 ? -1 : 1), l2 = way ? l : Math.max(-1.3, Math.min(1.3, l + step)), o2 = way ? o + step / Math.max(.3, Math.cos(l)) : o;
        const mid = [(l + l2) / 2, (o + o2) / 2];
        line(at(l, o), at(...mid), k / n, (k + .5) / n, s, .85 * edge); line(at(...mid), at(l2, o2), (k + .5) / n, (k + 1) / n, s, .85 * edge);
        l = l2; o = o2;
      }
      const d = .011 / R, e = d / Math.max(.3, Math.cos(l)), box = [[-d, -e], [d, -e], [d, e], [-d, e], [-d, -e]];
      for (let k = 0; k < 4; k++) line(at(l + box[k][0], o + box[k][1]), at(l + box[k + 1][0], o + box[k + 1][1]), .5, .5, s, 1.8 * edge);
    }
    for (let i = 0; i < rows; i++) {                                  // rows of dashes, like writing
      const l = lat() * .8, a = rand() * TURN, s = rand(), lines = 2 + rand() * 4 | 0;
      for (let k = 0; k < lines; k++) for (let x = 0; x < .2;) {
        const w = between(.008, .035); if (rand() < .8) line(at(l - k * .02 / R, a + x / R), at(l - k * .02 / R, a + (x + w) / R), x * 5, x * 5, s, .8 * edge);
        x += w + .01;
      }
    }
  }
  axis = [0, 1, 0]; speed = .09;                                      // spokes between the heart and the layers
  for (let i = 0; i < 110; i++) {
    const l = Math.asin(between(-1, 1)), o = rand() * TURN, from = between(.22, .5), to = from + between(.1, .5), s = rand();
    for (let k = 0; k < 4; k++) line(at(l, o, from + (to - from) * k / 4), at(l, o, from + (to - from) * (k + 1) / 4), k / 4, (k + 1) / 4, s, .5);
  }
  const g = new THREE.BufferGeometry();
  for (const [name, values, size] of [["position", pos, 3], ["along", along, 1], ["look", look, 2], ["spin", spin, 4]])
    g.setAttribute(name, new THREE.Float32BufferAttribute(values, size));
  const ball = new THREE.LineSegments(g, new THREE.ShaderMaterial({ uniforms: { glow, clock, voice }, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: `attribute float along; attribute vec2 look; attribute vec4 spin; uniform float clock, voice; varying float vA, vHot;
      void main(){ float a = clock * spin.w, c = cos(a), s = sin(a), r = length(position); vec3 k = spin.xyz;
        vec3 q = position * c + cross(k, position) * s + k * dot(k, position) * (1. - c), n = q / r;
        float wave = sin(n.y * 4. + clock * .8) * cos(n.x * 3. - clock * .6 + r * 3.);
        q *= 1. + voice * (.05 + .17 * wave) * r; vec4 p = modelViewMatrix * vec4(q, 1.);
        float run = fract(along - clock * (.09 + look.x * .16) - look.x * 7.); vHot = pow(run, 10.);
        float beat = .72 + .28 * sin(clock * (.5 + look.x * 1.7) + look.x * 40.);               // parts of him think, others rest
        vA = look.y * (.13 * beat + vHot * (.75 + voice * 1.6) + voice * .16) * mix(.22, 1.2, smoothstep(9.1, 6.9, -p.z));
        gl_Position = projectionMatrix * p; }`,
    fragmentShader: `uniform vec3 glow; varying float vA, vHot;
      void main(){ gl_FragColor = vec4(mix(glow, vec3(1., .9, .72), vHot * .8) * vA, 1.);
        #include <colorspace_fragment>
      }` }));
  ball.frustumCulled = false; return ball;
}

// ---------------------------------------------------------------- particles
// Place and speed of each one live in two textures; every frame the chip works
// out the next pair. They ride a flow without sources or sinks (so they never
// bunch up), circle the heart, are thrown out by his voice and pushed by a hand.
const HASH = `vec3 hash(vec2 p){ vec3 q = fract(vec3(p.xyx) * vec3(.1031, .1030, .0973)); q += dot(q, q.yxz + 33.33); return fract((q.xxy + q.yzz) * q.zyx); }
  vec3 ball(vec3 h){ float z = h.x * 2. - 1., a = h.y * 6.2832, q = sqrt(1. - z * z); return vec3(cos(a) * q, z, sin(a) * q); }`;
export class Dust {
  constructor(side, { glow, clock, voice }) {
    this.side = side; this.fresh = true; this.on = 0;
    this.pairs = [0, 1].map(() => new THREE.WebGLRenderTarget(side, side, { count: 2, type: THREE.FloatType, depthBuffer: false,
      minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter }));
    this.push = [0, 1, 2].map(() => new THREE.Vector4());
    this.sim = new THREE.ShaderMaterial({ glslVersion: THREE.GLSL3, depthTest: false, depthWrite: false,
      uniforms: { place: { value: null }, speed: { value: null }, dt: { value: 0 }, fresh: { value: 1 }, clock, voice, push: { value: this.push } },
      vertexShader: "void main(){ gl_Position = vec4(position.xy, 0., 1.); }",
      fragmentShader: `precision highp float; uniform sampler2D place, speed; uniform float dt, fresh, clock, voice; uniform vec4 push[3];
        layout(location = 0) out vec4 outPlace; layout(location = 1) out vec4 outSpeed; ${HASH}
        void main(){ ivec2 at = ivec2(gl_FragCoord.xy); vec3 h = hash(gl_FragCoord.xy); vec4 p = texelFetch(place, at, 0); vec3 v = texelFetch(speed, at, 0).xyz;
          if (fresh > .5) { p = vec4(ball(h) * (.95 + h.z * h.z * .8), fract(h.z * 7.3)); v = vec3(0.); }
          p.w -= dt / (5. + 9. * h.z);
          if (p.w <= 0.) { vec3 n = hash(gl_FragCoord.xy + fract(clock) * 311.); p = vec4(ball(n) * .84, 1.); v = ball(n) * .25; }
          float r = max(length(p.xyz), 1e-3); vec3 n = p.xyz / r, q = p.xyz * 2.3 + vec3(0., clock * .12, h.z * .6);
          vec3 flow = vec3(sin(q.z) + cos(q.y), sin(q.x) + cos(q.z), sin(q.y) + cos(q.x)) * .16;
          flow += cross(normalize(vec3(.25, 1., .15)), n) * (.34 / (.5 + r)) * (h.y > .2 ? 1. : -1.);
          float want = mix(.98, 1.75, h.z * h.z * h.z) * (1. + voice * .3);
          vec3 a = (flow - v) * 1.7 + n * (want - r) * .9 + n * voice * (1. + 3. * h.y);
          a += n * smoothstep(.95, .75, r) * 5.;                         // keeps out of the metal
          for (int i = 0; i < 3; i++) { vec3 d = p.xyz - push[i].xyz; float l = length(d) + 1e-3; a += d / l * push[i].w * exp(-l * l * 5.); }
          v += a * dt; float s = length(v); v *= min(1., 3.5 / max(s, 1e-3)); p.xyz += v * dt;
          outPlace = p; outSpeed = vec4(v, 1.); }` });
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(side * side * 3), 3));
    this.look = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { place: { value: null }, speed: { value: null }, side: { value: side }, tall: { value: 1000 }, glow, clock },
      vertexShader: `uniform sampler2D place, speed; uniform float side, tall, clock; varying float vA, vHot; ${HASH}
        void main(){ ivec2 at = ivec2(gl_VertexID % int(side), gl_VertexID / int(side)); vec4 p = texelFetch(place, at, 0); vec3 h = hash(vec2(at) + .5);
          vec4 m = modelViewMatrix * vec4(p.xyz, 1.); gl_Position = projectionMatrix * m;
          float fine = (.5 + h.x * h.x * 1.6) * tall / 1000. * 13. / -m.z, near = max(0., m.z + 6.7);      // out of focus when close
          float size = max(1.2, fine) + near * near * h.y * tall / 1000. * 9.;
          vA = (.2 + .8 * h.y) * smoothstep(0., .12, p.w) * smoothstep(1., .85, p.w) * (.7 + .3 * sin(clock * (1. + h.z * 3.) + h.x * 40.));
          vA *= min(1., fine * fine / (size * size) * 1.6); vHot = clamp(length(texelFetch(speed, at, 0).xyz) * .9, 0., 1.);
          gl_PointSize = min(size * 1.7, 64.); }`,
      // an anamorphic lens draws points out of focus as upright ovals
      fragmentShader: `uniform vec3 glow; varying float vA, vHot;
        void main(){ vec2 d = (gl_PointCoord - .5) * vec2(3.1, 2.); float r = length(d); if (r > 1.) discard;
          gl_FragColor = vec4(mix(glow, vec3(1., .9, .72), .25 + vHot * .6) * vA * smoothstep(1., .3, r) * (.75 + vHot * 1.4), 1.);
          #include <colorspace_fragment>
        }` });
    this.points = new THREE.Points(g, this.look); this.points.frustumCulled = false;
  }
  tick(renderer, dt) {
    const from = this.pairs[this.on], to = this.pairs[this.on ^= 1], u = this.sim.uniforms;
    u.place.value = from.textures[0]; u.speed.value = from.textures[1]; u.dt.value = Math.min(dt, .04); u.fresh.value = this.fresh ? 1 : 0;
    draw(renderer, this.sim, to); this.fresh = false;
    this.look.uniforms.place.value = to.textures[0]; this.look.uniforms.speed.value = to.textures[1];
  }
  dispose() { this.pairs.forEach(t => t.dispose()); this.sim.dispose(); this.look.dispose(); this.points.geometry.dispose(); this.points.removeFromParent(); }
}

// ---------------------------------------------------------------- vapour
// Noise in a cube that repeats, worked out once
function cloudTexture(n = 48) {
  const out = new Uint8Array(n * n * n), layers = [[4, .55], [8, .3], [16, .15]].map(([cells, weight]) =>
    ({ cells, weight, v: Float32Array.from({ length: cells ** 3 }, Math.random) }));
  const ease = t => t * t * (3 - 2 * t);
  for (const { cells, weight, v } of layers) {
    const step = Array.from({ length: n }, (_, i) => { const f = i / n * cells, a = f | 0; return [a, (a + 1) % cells, ease(f - a)]; });
    for (let z = 0, i = 0; z < n; z++) for (let y = 0; y < n; y++) for (let x = 0; x < n; x++, i++) {
      const [x0, x1, fx] = step[x], [y0, y1, fy] = step[y], [z0, z1, fz] = step[z];
      const row = (yy, zz) => { const o = (zz * cells + yy) * cells; return v[o + x0] + (v[o + x1] - v[o + x0]) * fx; };
      const a = row(y0, z0) + (row(y1, z0) - row(y0, z0)) * fy, b = row(y0, z1) + (row(y1, z1) - row(y0, z1)) * fy;
      out[i] += (a + (b - a) * fz) * weight * 255;
    }
  }
  const t = new THREE.Data3DTexture(out, n, n, n);
  t.format = THREE.RedFormat; t.minFilter = t.magFilter = THREE.LinearFilter; t.unpackAlignment = 1;
  t.wrapS = t.wrapT = t.wrapR = THREE.RepeatWrapping; t.needsUpdate = true; return t;
}

// ---------------------------------------------------------------- the camera
export class Film {
  constructor(renderer, scene, camera, { glow, clock, voice }) {
    Object.assign(this, { renderer, scene, camera, level: LEVELS[0], plates: [] });
    scene.environment = room(renderer);
    const key = new THREE.DirectionalLight(0xffe0b4, .9), rim = new THREE.DirectionalLight(0xffb070, .5);
    key.position.set(-3, 4, 5); rim.position.set(4, -1, -3); scene.add(key, rim);
    this.fog = pass({ cloud: { value: cloudTexture() }, unproject: { value: new THREE.Matrix4() }, eye: { value: new THREE.Vector3() },
                      middle: { value: new THREE.Vector3() }, size: { value: 1 }, solid: { value: .7 }, steps: { value: 20 }, thick: { value: 1 }, glow, clock, voice },
      `precision highp sampler3D; uniform sampler3D cloud; uniform mat4 unproject; uniform vec3 eye, middle, glow; uniform float size, solid, thick, clock, voice; uniform int steps; varying vec2 vUv;
       float density(vec3 p){ float r = length(p), a = clock * .1 + 1.1 / (.45 + r); mat2 m = mat2(cos(a), sin(a), -sin(a), cos(a)); p.xz = m * p.xz;
         vec3 rise = vec3(0., clock * .035, 0.);
         float n = texture(cloud, p * vec3(.3, .42, .3) - rise).r * .6, f = texture(cloud, p * vec3(.85, 1.25, .85) - rise * 2.3).r;
         n += (1. - abs(f * 2. - 1.)) * .4;                                       // folded noise: wisps, not blobs
         return smoothstep(.56 - voice * .06, .82, n) * smoothstep(2.25, .9, r) * 1.5; }
       void main(){ vec4 far = unproject * vec4(vUv * 2. - 1., 1., 1.); vec3 o = (eye - middle) / size, d = normalize(far.xyz / far.w - eye);
         float b = dot(o, d), c = dot(o, o), k = b * b - c + 5.06; gl_FragColor = vec4(0.); if (k <= 0.) return;
         float t = max(0., -b - sqrt(k)), end = -b + sqrt(k), s = b * b - c + solid * solid; if (s > 0. && solid > 0.) end = min(end, -b - sqrt(s));
         float dt = (end - t) / float(steps); if (dt <= 0.) return;
         t += dt * fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(.06711056, .00583715))));      // hides the steps
         vec3 light = vec3(0.); float clear = 1.;
         for (int i = 0; i < steps; i++) { vec3 p = o + d * t; float here = density(p) * thick;
           if (here > .004) { float r2 = dot(p, p), shade = density(p * .62);                         // what lies between here and the heart
             vec3 lit = glow * vec3(1.2, .82, .72) * (.75 + voice * 1.5) / (.2 + r2 * 1.5) * exp(-shade * 1.7) + glow * .035;
             float stop = exp(-here * 1.5 * dt); light += clear * lit * (1. - stop); clear *= stop; if (clear < .03) break; }
           t += dt; }
         gl_FragColor = vec4(light, (1. - clear) * .55); }`);
    // the finished vapour stands in the scene behind the panels, so they stay readable
    this.veil = new THREE.Mesh(sheet.geometry, new THREE.ShaderMaterial({ uniforms: { map: { value: null }, texel: { value: new THREE.Vector2() }, deep: { value: 0 } },
      vertexShader: "uniform float deep; varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, deep, 1.); }",
      fragmentShader: `uniform sampler2D map; uniform vec2 texel; varying vec2 vUv; void main(){ vec4 c = texture2D(map, vUv) * .25;
        for (int i = 0; i < 4; i++) { vec2 o = vec2(i < 2 ? -1. : 1., i % 2 == 0 ? -1. : 1.); c += (texture2D(map, vUv + o * texel * .75) + texture2D(map, vUv + o.yx * texel * vec2(-1.5, 1.5))) * .09375; }
        gl_FragColor = c; }`,
      transparent: true, depthWrite: false, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor }));
    this.veil.frustumCulled = false; this.veil.renderOrder = -10; scene.add(this.veil);

    const map = () => ({ map: { value: null }, texel: { value: new THREE.Vector2() } });
    // only what is brighter than white paper reaches the lens effects: text never smears
    this.bright = pass(map(), `uniform sampler2D map; uniform vec2 texel; varying vec2 vUv;
      vec3 one(vec2 o){ vec3 c = min(texture2D(map, vUv + o * texel).rgb, 24.); float m = max(c.r, max(c.g, c.b)); c *= smoothstep(.95, 1.7, m); return c / (1. + m * .25); }
      void main(){ gl_FragColor = vec4((one(vec2(-1., -1.)) + one(vec2(1., -1.)) + one(vec2(-1., 1.)) + one(vec2(1., 1.))) * .25, 1.); }`);
    this.narrow = pass(map(), `uniform sampler2D map; uniform vec2 texel; varying vec2 vUv; void main(){
      gl_FragColor = vec4((texture2D(map, vUv + vec2(texel.x * .6, 0.)).rgb + texture2D(map, vUv - vec2(texel.x * .6, 0.)).rgb) * .34
                        + (texture2D(map, vUv + vec2(texel.x * 2.4, 0.)).rgb + texture2D(map, vUv - vec2(texel.x * 2.4, 0.)).rgb) * .16, 1.); }`);
    this.widen = pass({ ...map(), wide: { value: null } }, `uniform sampler2D map, wide; uniform vec2 texel; varying vec2 vUv; void main(){
      vec3 w = texture2D(wide, vUv).rgb * .5 + (texture2D(wide, vUv + vec2(texel.x, 0.)).rgb + texture2D(wide, vUv - vec2(texel.x, 0.)).rgb) * .25;
      gl_FragColor = vec4(texture2D(map, vUv).rgb * .38 + w * .9, 1.); }`);
    this.blur = pass({ ...map(), way: { value: new THREE.Vector2() } }, `uniform sampler2D map; uniform vec2 texel, way; varying vec2 vUv; void main(){
      vec2 s = texel * way; vec3 c = texture2D(map, vUv).rgb * .227;
      c += (texture2D(map, vUv + s * 1.385).rgb + texture2D(map, vUv - s * 1.385).rgb) * .316;
      c += (texture2D(map, vUv + s * 3.231).rgb + texture2D(map, vUv - s * 3.231).rgb) * .0703; gl_FragColor = vec4(c, 1.); }`);
    this.print = pass({ map: { value: null }, streak: { value: null }, bloom: { value: null }, lens: { value: 1 }, clock, still: { value: 0 } },
      `uniform sampler2D map, streak, bloom; uniform float lens, clock, still; varying vec2 vUv;
       void main(){ vec2 c = vUv - .5; float edge = dot(c, c); vec3 col;
         vec2 split = c * smoothstep(.12, .5, edge) * .006 * lens;                 // colours part, near the corners only
         col = vec3(texture2D(map, vUv + split).r, texture2D(map, vUv).g, texture2D(map, vUv - split).b);
         if (lens > .5) col += texture2D(streak, vUv).rgb * vec3(1., .74, .46) * .95 + texture2D(bloom, vUv).rgb * .5;
         col *= 1. - smoothstep(.16, .62, edge) * .38 * lens;
         float m = max(col.r, max(col.g, col.b));                                  // film: whites roll off, the rest is left alone
         if (m > .72) { float k = .72 + .28 * (1. - exp(-(m - .72) / .28)); col = mix(col * (k / m), vec3(k), smoothstep(1., 7., m) * .7); }
         col = mix(col * 12.92, 1.055 * pow(max(col, 0.), vec3(1. / 2.4)) - .055, step(.0031308, col));
         float grain = fract(sin(dot(gl_FragCoord.xy + fract(clock * (1. - still)) * 97., vec2(12.9898, 78.233))) * 43758.5453) - .5;
         gl_FragColor = vec4(col + grain * (lens > .5 ? .014 : .004), 1.); }`);
  }

  /** Make the plates for a level and the canvas size as it is now. */
  use(level) {
    this.level = level; this.plates.forEach(p => p.dispose()); this.plates = [];
    const size = this.renderer.getDrawingBufferSize(new THREE.Vector2()), { x: w, y: h } = size;
    const make = (...a) => { const p = plate(...a); this.plates.push(p); return p; };
    this.negative = make(w, h, { depthBuffer: true, samples: level.samples });
    this.smoke = level.vapour ? make(w / level.vapour, h / level.vapour, { format: THREE.RGBAFormat, type: THREE.HalfFloatType }) : null;
    this.veil.visible = !!this.smoke; this.fog.uniforms.steps.value = level.steps;
    if (level.lens) {
      this.spots = make(w / 4, h / 4); this.oval = [make(w / 8, h / 8), make(w / 8, h / 8)];
      this.down = [8, 16, 32, 64].map(k => make(w / k, h / 4)); this.up = [8, 16, 32].map(k => make(w / k, h / 4));
    }
  }

  #lens(material, from, to) {
    material.uniforms.map.value = from.texture; material.uniforms.texel.value.set(1 / from.width, 1 / from.height); draw(this.renderer, material, to);
  }

  /** One picture. `around`: the object the vapour hangs about; `solid`: how far
   *  from its middle the metal begins (0 when there is none to hide behind). */
  shoot(around, solid, thick) {
    const { renderer, scene, camera, level } = this, f = this.fog.uniforms;
    if (this.smoke) {
      camera.updateMatrixWorld(); f.eye.value.copy(camera.position);
      f.unproject.value.multiplyMatrices(camera.matrixWorld, camera.projectionMatrixInverse);
      around.getWorldPosition(f.middle.value); f.size.value = around.getWorldScale(new THREE.Vector3()).x; f.solid.value = solid; f.thick.value = thick;
      draw(renderer, this.fog, this.smoke);
      const v = this.veil.material.uniforms; v.map.value = this.smoke.texture; v.deep.value = solid ? -1 : .9999;     // a model stands in front of it
      v.texel.value.set(1 / this.smoke.width, 1 / this.smoke.height);
    }
    renderer.setRenderTarget(this.negative); renderer.render(scene, camera);
    const p = this.print.uniforms; p.map.value = this.negative.texture; p.lens.value = level.lens ? 1 : 0;
    if (level.lens) {
      this.#lens(this.bright, this.negative, this.spots);
      const { down, up } = this;
      down.forEach((to, i) => this.#lens(this.narrow, i ? down[i - 1] : this.spots, to));
      for (let i = 2; i >= 0; i--) { this.widen.uniforms.wide.value = (i === 2 ? down[3] : up[i + 1]).texture; this.#lens(this.widen, down[i], up[i]); }
      this.blur.uniforms.way.value.set(1, 0); this.#lens(this.blur, this.spots, this.oval[0]);
      this.blur.uniforms.way.value.set(0, 1.8); this.#lens(this.blur, this.oval[0], this.oval[1]);
      p.streak.value = up[0].texture; p.bloom.value = this.oval[1].texture;
    }
    draw(renderer, this.print, null);
  }
}
