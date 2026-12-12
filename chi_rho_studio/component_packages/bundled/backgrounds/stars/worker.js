"use strict";
let canvas,ctx,context,visible=true,timeline=null,intensity=.5;
let colors={background:'#05080c',backgroundAlt:'#101820',primary:'#547899'};
  let seed = 92717;
  function random() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  }
  const stars = Array.from({length: 160}, (_, index) => ({
    x: random(), y: random(), size: 1.2 + random() * 3.4,
    alpha: .32 + random() * .64, depth: .45 + random() * .7,
    phase: random() * Math.PI * 2, period: 5 + random() * 8,
    flare: index % 9 === 0, bright: index % 23 === 0,
  }));
  let width = 1, height = 1, timer = null, last = null;
  let clock = 0, disposed = false, moving = false, gentle = false;
  let duration = 43.5, direction = "right_to_left", paletteKey = "", sprites = [], flareIntensity = .6;

  function sprite(color, flare, bright) {
    const image = new OffscreenCanvas(64, 64);
    image.width = image.height = 64;
    const paint = image.getContext("2d");
    // Keep the halo close to a small, crisp core instead of filling the
    // sprite with a soft disc. Selected stars have much longer flare arms.
    const glow = paint.createRadialGradient(32, 32, 0, 32, 32, 10);
    glow.addColorStop(0, color);
    glow.addColorStop(.08, color);
    glow.addColorStop(1, "transparent");
    paint.globalAlpha = bright ? .45 : .22;
    paint.fillStyle = glow;
    paint.fillRect(0, 0, 64, 64);
    paint.fillStyle = color;
    if (flare) {
      // Tapered rays retain a sharp cross at presentation sizes.
      // Cached sprites keep these additional strokes out of the frame loop.
      for (let distance = 1; distance <= 28; distance++) {
        paint.globalAlpha = flareIntensity * .98 * Math.pow(1 - distance / 29, 1.1);
        paint.fillRect(32 - distance, 31, 1, 2);
        paint.fillRect(32 + distance, 31, 1, 2);
        if (distance <= 21) {
          paint.globalAlpha = flareIntensity * .95 * Math.pow(1 - distance / 22, 1.1);
          paint.fillRect(31, 32 - distance, 2, 1);
          paint.fillRect(31, 32 + distance, 2, 1);
        }
      }
    }
    paint.globalAlpha = 1;
    paint.fillStyle = flare ? "#ffffff" : color;
    paint.beginPath(); paint.arc(32, 32, bright ? 2.2 : 1.6, 0, Math.PI * 2); paint.fill();
    return image;
  }

  function draw() {
    context.clearRect(0, 0, width, height);
    const background=ctx.createLinearGradient(0,0,0,height);
    background.addColorStop(0,colors.background);background.addColorStop(1,colors.backgroundAlt);
    ctx.fillStyle=background;ctx.fillRect(0,0,width,height);
    const glow=ctx.createRadialGradient(width*.5,height*.24,0,width*.5,height*.24,Math.max(width,height)*.55);
    glow.addColorStop(0,colors.primary);glow.addColorStop(1,'transparent');
    ctx.globalAlpha=.14;ctx.fillStyle=glow;ctx.fillRect(0,0,width,height);ctx.globalAlpha=1;
    stars.forEach((star, index) => {
      if (gentle && index % 2) return;
      const pulse = moving ? .86 + .14 * Math.sin(clock * Math.PI * 2 / star.period + star.phase) : 1;
      const distance=clock / 48 * star.depth;
      const horizontal=direction==='left_to_right'?distance:direction==='right_to_left'?-distance:0;
      const vertical=direction==='up_to_down'?distance:direction==='down_to_up'?-distance:0;
      const x=((star.x+horizontal)%1+1)%1*width, y=((star.y+vertical)%1+1)%1*height;
      const size = star.size * (4 + flareIntensity * (star.bright ? 8 : star.flare ? 5 : 0));
      // Flared stars stay visibly brighter than the small background points;
      // the scene's Intensity and Gentle Motion still control the whole field.
      context.globalAlpha = (star.flare || star.bright)
        ? (star.alpha + flareIntensity * (Math.min(1, star.alpha * 1.7 + .25) - star.alpha)) * pulse
        : star.alpha * pulse;
      context.globalAlpha *= gentle ? (.14+intensity*.48) : (.18+intensity*.72);
      const image = sprites[star.bright ? 2 : star.flare ? 1 : 0];
      // Draw wrap copies only while a glow touches an edge. This avoids a
      // visible pop at the seam and requires no transformed-field overscan.
      const xs = [x], ys = [y];
      if (x < size / 2) xs.push(x + width);
      if (x > width - size / 2) xs.push(x - width);
      if (y < size / 2) ys.push(y + height);
      if (y > height - size / 2) ys.push(y - height);
      xs.forEach(px => ys.forEach(py => context.drawImage(image, px - size / 2, py - size / 2, size, size)));
    });
    context.globalAlpha = 1;
  }


function stop(){if(timer!==null)clearTimeout(timer);timer=null;last=null;}
function sampleTimeline(){
  if(!timeline)return false;
  clock=(timeline.css_time_ms+Math.max(0,Date.now()-timeline.timestamp_ms)*timeline.css_rate)/1000;
  return true;
}
function tick(){
  timer=null;
  if(disposed||!moving||!visible)return;
  const now=performance.now();
  if(!sampleTimeline() && last!==null)clock+=Math.min(.12,(now-last)/1000)*48/duration;
  last=now;draw();timer=setTimeout(tick,33);
}
const bounded=(value,fallback,low,high)=>Number.isFinite(Number(value))?Math.max(low,Math.min(high,Number(value))):fallback;
function update(state){
  stop();
  timeline=state.timeline && ['css_time_ms','css_rate','timestamp_ms'].every(key=>Number.isFinite(state.timeline[key]))
    && state.timeline.css_time_ms>=0 && state.timeline.css_rate>=0 && state.timeline.css_rate<=5 ? state.timeline:null;
  // Authoritative stopped playhead holds steady even through heartbeats.
  sampleTimeline();
  width=Math.round(bounded(state.width,1280,1,1280));height=Math.round(bounded(state.height,720,1,960));
  if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height;}
  for(const key of ['background','backgroundAlt','primary'])if(/^#[0-9a-f]{6}$/i.test(state.colors?.[key]||''))colors[key]=state.colors[key];
  const text=/^#[0-9a-f]{6}$/i.test(state.colors?.textPrimary||'')?state.colors.textPrimary:'#ffffff';
  const accent=/^#[0-9a-f]{6}$/i.test(state.colors?.accentSecondary||'')?state.colors.accentSecondary:text;
  flareIntensity=bounded(state.flareIntensity,.6,0,1);intensity=bounded(state.intensity,.5,0,1);
  const nextKey=text+'|'+accent+'|'+flareIntensity;
  if(nextKey!==paletteKey){paletteKey=nextKey;sprites=[sprite(text,false,false),sprite(accent,flareIntensity>0,false),sprite(accent,flareIntensity>0,true)];}
  direction=['left_to_right','right_to_left','up_to_down','down_to_up'].includes(state.direction)?state.direction:'right_to_left';
  gentle=state.gentle===true;moving=state.animate===true;visible=state.visible===true;
  duration=(61-bounded(state.speed,15,1,100)*.5)*(gentle?2.8:1);
  draw();if(moving&&visible)tick();
}
onmessage=event=>{
  const message=event.data;if(!message||typeof message!=='object')return;
  if(message.type==='init'&&!canvas){
    canvas=message.canvas;ctx=context=canvas.getContext('2d');
    if(!ctx){postMessage({type:'error',message:'Canvas 2D unavailable'});return;}
    update(message.state||{});postMessage({type:'ready'});
  }else if(message.type==='state'&&canvas)update(message.state||{});
};
