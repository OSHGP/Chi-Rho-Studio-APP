"use strict";
let canvas, ctx, timer = null, visible = true, frameCount = 0, timeline = null;
  const spriteSize = 320;
  let seed = 14893;
  function random() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  const clamp = (n, low, high) => Math.max(low, Math.min(high, n));
  function setting(style, key, fallback) {
    const value = Number.parseFloat(style.getPropertyValue(key));
    return Number.isFinite(value) ? clamp(value, 0, 1) : fallback;
  }
  function cloudBand(lightBackground = false) {
    const sprite = new OffscreenCanvas(spriteSize, spriteSize);
    const paint = sprite.getContext("2d");
    if (!paint) return sprite;
    const center = spriteSize / 2;
    const phase = random() * Math.PI * 2;
    // Overlapping broad puffs and an offset shaded underside make a wall of
    // clouds rather than independent dots. Everything is generated once.
    const puffs = [];
    for (let i = 0; i < 32; i++) {
      const angle = i / 32 * Math.PI * 2;
      const distance = 99 + Math.sin(angle * 3 + phase) * 22 + Math.sin(angle * 7 - phase) * 13;
      puffs.push({x: center + Math.cos(angle) * distance,
        y: center + Math.sin(angle) * distance,
        radius: 15 + random() * 26});
    }
    // On pale backgrounds, paint the soft underside after the bright puffs
    // so overlapping highlights cannot erase all of its definition.
    for (const shaded of (lightBackground ? [false, true] : [true, false])) {
      for (const puff of puffs) {
        const x = puff.x, y = puff.y + (shaded ? (lightBackground ? 14 : 8) : -3);
        const radius = puff.radius * (shaded ? (lightBackground ? 1.16 : 1.05) : 1);
        const gradient = paint.createRadialGradient(x - radius * .12, y - radius * .22, 0, x, y, radius);
        if (shaded) {
          gradient.addColorStop(0, lightBackground ? "rgba(92,112,136,.42)" : "rgba(122,144,168,.24)");
          gradient.addColorStop(.6, lightBackground ? "rgba(125,145,166,.18)" : "rgba(159,176,193,.08)");
          gradient.addColorStop(1, "rgba(177,193,209,0)");
        } else {
          gradient.addColorStop(0, "rgba(248,248,246,.80)");
          gradient.addColorStop(.40, "rgba(239,242,244,.55)");
          gradient.addColorStop(.78, "rgba(221,231,240,.12)");
          gradient.addColorStop(1, "rgba(208,221,235,0)");
        }
        paint.fillStyle = gradient;
        paint.beginPath(); paint.arc(x, y, radius, 0, Math.PI * 2); paint.fill();
      }
    }
    return sprite;
  }
  let sprites = Array.from({length: 8}, () => cloudBand(false));
  let cachedLightBackground = false;
  const rings = Array.from({length: 12}, (_, index) => ({
    phase: index / 12, spin: random() * Math.PI * 2,
    squash: .92 + random() * .10, sprite: index % sprites.length,
  }));
  let width = 1, height = 1, duration = 53.5, rotation = 0, opening = .65;
  let moving = false, gentle = false, disposed = false;
  let frame = 0, last = null, clock = 0, spin = 0;
  let holeMask = null;
  function rebuildMask() {
    const radius = Math.min(width, height) * .5 * opening;
    // Clear hole plus feathered boundary. The center is never lit or filled.
    holeMask = ctx.createRadialGradient(width / 2, height / 2, Math.max(0, radius - Math.min(width, height) * .035),
      width / 2, height / 2, Math.max(1, radius + Math.min(width, height) * .04));
    holeMask.addColorStop(0, "rgba(0,0,0,1)");
    holeMask.addColorStop(1, "rgba(0,0,0,0)");
  }
  function draw() {
    ctx.clearRect(0, 0, width, height);
    // Sort a fixed-size view from far to near; no accumulating particles.
    const visible = rings.map(ring => ({ring, z: (ring.phase - clock % 1 + 1) % 1}));
    visible.sort((a, b) => b.z - a.z);
    const shortest = Math.min(width, height);
    const holeRadius = shortest * .5 * opening;
    const farRadius = holeRadius * .95 + shortest * .075;
    const outerRadius = Math.hypot(width, height) * .70;
    for (const {ring, z} of visible) {
      const near = 1 - z;
      const radius = farRadius + (outerRadius - farRadius) * Math.pow(near, .80);
      const fadeIn = clamp(near / .13, 0, 1);
      const fadeOut = clamp(z / .10, 0, 1);
      // The cached band centerline lies 99px from its center.
      const diameter = radius * spriteSize / 99;
      ctx.save();
      ctx.globalAlpha = (.13 + near * .20) * fadeIn * fadeOut;
      ctx.translate(width / 2, height / 2);
      ctx.rotate(ring.spin + spin);
      ctx.scale(1, ring.squash);
      ctx.drawImage(sprites[ring.sprite], -diameter / 2, -diameter / 2, diameter, diameter);
      ctx.restore();
    }
    if (opening > 0) {
      ctx.save(); ctx.globalCompositeOperation = "destination-out";
      ctx.fillStyle = holeMask; ctx.fillRect(0, 0, width, height); ctx.restore();
    }
  }

function stop() { if (timer !== null) clearTimeout(timer); timer = null; last = null; }
function sampleTimeline() {
  if (!timeline) return false;
  const elapsed = Math.max(0, (Date.now() - timeline.timestamp_ms) / 1000);
  clock = timeline.phase + elapsed * timeline.phase_rate;
  spin = timeline.spin + elapsed * timeline.spin_rate;
  return true;
}
function tick() {
  timer = null;
  if (!moving || !visible || disposed) return;
  const now = performance.now();
  const dt = last === null ? 0 : Math.min((now - last) / 1000, .12);
  last = now;
  if (!sampleTimeline()) {
    clock += dt / (duration * 4);
    spin += dt * rotation * .045 * (gentle ? .45 : 1);
  }
  draw(); frameCount++;
  timer = setTimeout(tick, 50);
}
function update(state) {
  stop();
  timeline = state.timeline || null;
  sampleTimeline();
  width = Math.max(1, Math.min(1280, Number(state.width) || 1280));
  height = Math.max(1, Math.min(960, Number(state.height) || 720));
  if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
  const rgb = /^#[a-f0-9]{6}$/i.test(state.colors?.background || "") ? state.colors.background.slice(1).match(/../g).map(value=>parseInt(value,16)) : [5,8,12];
  const light = rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722 > 175;
  if (light !== cachedLightBackground) {
    cachedLightBackground = light; seed = 14893;
    sprites = Array.from({length: 8}, () => cloudBand(light));
  }
  duration = 61 - clamp(Number(state.speed) || 15, 1, 100) * .5;
  rotation = clamp(Number(state.rotation) || 0, 0, 1);
  opening = clamp(Number(state.opening) || 0, 0, 1);
  gentle = Boolean(state.gentle); if (gentle) duration *= 2.8;
  visible = Boolean(state.visible); moving = Boolean(state.animate);
  rebuildMask(); draw();
  if (moving && visible) tick();
}
onmessage = event => {
  const message = event.data;
  if (!message || typeof message !== "object") return;
  if (message.type === "init" && !canvas) {
    canvas = message.canvas; ctx = canvas.getContext("2d");
    if (!ctx) { postMessage({type:"error", message:"Canvas 2D unavailable"}); return; }
    update(message.state); postMessage({type:"ready"});
    setInterval(() => { postMessage({type:"frames", frames:frameCount}); frameCount = 0; }, 1000);
  } else if (message.type === "state" && canvas) update(message.state);
};
