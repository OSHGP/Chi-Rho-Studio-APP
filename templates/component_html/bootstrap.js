"use strict";
// App-owned bridge. Package code never handles messages or sees host text.
const hostOrigin=__CRS_HOST_ORIGIN__;
const stage=document.getElementById("stage");
const pausedPositions=new WeakMap();
const colorNames={primary:"primary",secondary:"secondary",accent:"accent",background:"background",
  singleColor:"single-color",backgroundAlt:"background-alt",textPrimary:"text-primary",textSecondary:"text-secondary",
  cardBackground:"card-background",cardBorder:"card-border"};
const bounded=(value,fallback,low,high)=>Number.isFinite(Number(value))?Math.max(low,Math.min(high,Number(value))):fallback;
window.addEventListener("message",event=>{
  if(event.source!==parent || event.origin!==hostOrigin || event.data?.type!=="crs-worker-state")return;
  const state=event.data.state;
  if(!state || typeof state!=="object")return;
  for(const [key,name] of Object.entries(colorNames)) {
    const color=state.colors?.[key];
    if(typeof color!=="string" || !/^#[0-9a-f]{6}$/i.test(color))continue;
    const rgb=[1,3,5].map(at=>parseInt(color.slice(at,at+2),16)).join(",");
    stage.style.setProperty(`--crs-${name}`,color);
    stage.style.setProperty(`--crs-${name}-rgb`,rgb);
  }
  stage.style.setProperty("--crs-card-frost",String(bounded(state.frost,0.2,0,1)));
  stage.style.setProperty("--crs-card-ice-coverage",String(bounded(state.iceCoverage,0.5,0,1)));
  stage.classList.toggle("motion-off",state.animate!==true);
  stage.classList.toggle("motion-reduced",state.gentle===true);
  stage.classList.toggle("decoration-hidden",state.visible===false);
  // A constant authored duration and an app-owned playback rate preserve the
  // position of animations with different durations/delays on speed changes.
  stage.style.setProperty("--crs-motion-duration","48s");
  stage.style.setProperty("--crs-animation-play-state",state.animate===true && state.visible!==false?"running":"paused");
  stage.style.setProperty("--crs-background-intensity",String(bounded(state.intensity,1,0,1)));
  stage.style.setProperty("--crs-background-rotation",String(bounded(state.rotation,0,0,1)));
  stage.style.setProperty("--crs-background-opening-size",String(bounded(state.opening,0,0,1)));
  requestAnimationFrame(()=>{
    const timeline=state.timeline;
    const validTimeline=timeline && ["css_time_ms","css_rate","timestamp_ms"].every(key=>Number.isFinite(timeline[key]))
        && timeline.css_time_ms>=0 && timeline.css_rate>=0 && timeline.css_rate<=5;
    for(const animation of document.getAnimations()) {
        // Leave color/layout transitions alone. Only authored CSS animations
        // use this shared playhead; no package script is introduced.
        if(typeof animation.animationName!=="string")continue;
        if(state.animate!==true) {
          // Shared clock updates can arrive from another renderer. Animate off
          // holds one position instead of seeking forward on every heartbeat.
          if(!pausedPositions.has(animation)) {
            const position=validTimeline && timeline.css_rate===0 ? timeline.css_time_ms
              : (Number.isFinite(animation.currentTime) ? animation.currentTime
                : (validTimeline ? timeline.css_time_ms : 0));
            pausedPositions.set(animation,position);
          }
          animation.playbackRate=0;
          animation.currentTime=pausedPositions.get(animation);
        } else if(validTimeline) {
          pausedPositions.delete(animation);
          const rate=timeline.css_rate;
          animation.playbackRate=rate;
          animation.currentTime=timeline.css_time_ms+Math.max(0,Date.now()-timeline.timestamp_ms)*rate;
        }
      }
    parent.postMessage({type:"crs-worker-painted"},hostOrigin);
  });
});
parent.postMessage({type:"crs-worker-ready"},hostOrigin);
