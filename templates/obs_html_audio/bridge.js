/* Trusted OBS audio policy receiver. Authored iframe sandbox remains opaque. */
(() => {
  "use strict";
  const script = document.currentScript;
  const parentOrigin = new URL(script.src, location.href).origin;
  const sourcePath = location.pathname.replace(/^\/obs-html-audio\//, "/user-assets/");
  const media = new WeakMap();
  const webMixers = new WeakMap();
  const activeMixers = new Set();
  let volume = 0;
  let muted = true;

  // Opt-in OBS diagnostics. Do not include URLs, filenames or authored text.
  const debug = new URLSearchParams(location.search).get("html_audio_debug") === "1";
  const debugEvents = [];
  const debugStarted = performance.now();
  const rounded = value => Number.isFinite(value) ? Math.round(value * 100) / 100 : null;
  function reportAudio(event = "sample", errorName = "") {
    if (!debug) return;
    if (event !== "sample") {
      debugEvents.push({ms: Math.round(performance.now() - debugStarted), event,
                        error: String(errorName || "").slice(0, 80)});
      if (debugEvents.length > 12) debugEvents.shift();
    }
    const report = {
      ageMs: Math.round(performance.now() - debugStarted),
      policy: {volume, muted},
      media: Array.from(document.querySelectorAll("audio,video")).slice(0, 8).map(node => ({
        kind: node.tagName, paused: node.paused, ended: node.ended,
        time: rounded(node.currentTime), ready: node.readyState, network: node.networkState,
        volume: rounded(node.volume), muted: node.muted, error: node.error?.code || 0,
        baseVolume: rounded(media.get(node)?.baseVolume), baseMuted: media.get(node)?.baseMuted
      })),
      mixers: Array.from(activeMixers).slice(0, 8).map(gain => ({
        state: gain.context.state, time: rounded(gain.context.currentTime),
        gain: rounded(gain.gain.value)
      })),
      events: debugEvents.slice()
    };
    window.parent.postMessage({type: "chi-rho-output-audio-debug", report}, parentOrigin);
  }
  if (debug) {
    const play = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function(...args) {
      reportAudio("play-call");
      let result;
      try { result = play.apply(this, args); }
      catch (error) { reportAudio("play-throw", error?.name); throw error; }
      if (result && typeof result.then === "function") {
        result.then(() => reportAudio("play-resolved"),
                    error => reportAudio("play-rejected", error?.name));
      }
      return result;
    };
    for (const event of ["play", "playing", "pause", "ended", "waiting", "stalled", "error", "loadedmetadata"]) {
      document.addEventListener(event, () => reportAudio(event), true);
    }
    setInterval(() => reportAudio(), 1000);
  }

  // This hidden document supplies OBS audio only. Its authored timers are
  // independent of the canonical CEF page, so they must not own media transport.
  let canonical = null;
  let canonicalReceived = 0;
  let writingTime = false;
  const nativePlay = HTMLMediaElement.prototype.play;
  const nativePause = HTMLMediaElement.prototype.pause;
  const timeProperty = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, "currentTime");
  HTMLMediaElement.prototype.play = function() { return Promise.resolve(); };
  HTMLMediaElement.prototype.pause = function() {};
  if (timeProperty?.configurable && timeProperty.set) {
    Object.defineProperty(HTMLMediaElement.prototype, "currentTime", {...timeProperty,
      set(value) { if (writingTime) timeProperty.set.call(this, value); }});
  }
  function validMediaState(value) {
    return value && Number.isFinite(value.age) && value.age >= 0 && value.age < 2
      && Array.isArray(value.media) && value.media.length <= 8
      && value.media.every((m, index) => m && m.index === index
        && ["AUDIO", "VIDEO"].includes(m.kind) && typeof m.id === "string" && m.id.length <= 128
        && ["paused", "ended", "muted", "loop"].every(k => typeof m[k] === "boolean")
        && ["time", "volume", "rate", "ready"].every(k => Number.isFinite(m[k]))
        && m.time >= 0 && m.time <= 604800 && m.volume >= 0 && m.volume <= 1
        && m.rate >= .0625 && m.rate <= 16 && m.ready >= 0 && m.ready <= 4
        && (m.duration === null || Number.isFinite(m.duration) && m.duration >= 0 && m.duration <= 604800));
  }
  function applyMedia() {
    const fresh = canonical && performance.now() - canonicalReceived < 1000;
    const nodes = Array.from(document.querySelectorAll("audio,video"));
    for (let index = 0; index < nodes.length; index++) {
      const node = nodes[index];
      let entry = media.get(node);
      if (!entry) {
        entry = {writtenVolume: node.volume, writtenMuted: node.muted,
                 pending: false, nextPlayAt: 0};
        media.set(node, entry);
      }
      const sample = fresh ? canonical.media[index] : null;
      const matched = sample && sample.kind === node.tagName
        && sample.id === String(node.id || "").slice(0, 128);
      const playing = matched && !sample.paused && !sample.ended && sample.ready >= 2;
      entry.baseVolume = matched ? sample.volume : 0;
      entry.baseMuted = !matched || sample.muted;
      entry.writtenVolume = Math.max(0, Math.min(1, entry.baseVolume * volume));
      entry.writtenMuted = Boolean(entry.baseMuted || muted);
      // Assign desired values before setters dispatch volumechange events.
      if (node.volume !== entry.writtenVolume) node.volume = entry.writtenVolume;
      if (node.muted !== entry.writtenMuted) node.muted = entry.writtenMuted;
      if (!matched) { nativePause.call(node); continue; }
      node.loop = false;
      node.playbackRate = sample.rate;
      let target = sample.time;
      if (playing) target += (canonical.age + (performance.now() - canonicalReceived) / 1000) * sample.rate;
      if (sample.duration > 0) target = sample.loop ? target % sample.duration : Math.min(target, sample.duration);
      let aligned = node.readyState >= 1;
      if (aligned && Math.abs(node.currentTime - target) > (playing ? .25 : .04)) {
        try {
          writingTime = true;
          node.currentTime = target;
        } catch (_error) { aligned = false; }
        finally { writingTime = false; }
      }
      aligned = aligned && !node.seeking;
      if (!playing || !aligned) { nativePause.call(node); continue; }
      if (node.paused && !entry.pending && performance.now() >= entry.nextPlayAt) {
        entry.pending = true;
        entry.nextPlayAt = performance.now() + 1000;
        try {
          const result = nativePlay.call(node);
          Promise.resolve(result).then(() => {
            entry.pending = false;
            // A late autoplay resolution must not outlive a Stop/queue take.
            const latest = canonical?.media[index];
            if (!latest || latest.kind !== node.tagName || latest.id !== String(node.id || "").slice(0, 128)
                || performance.now() - canonicalReceived >= 1000 || latest.ready < 2
                || latest.paused || latest.ended) nativePause.call(node);
          }, () => { entry.pending = false; });
        } catch (_error) { entry.pending = false; }
      }
    }
  }

  function applyMixer(gain) {
    const value = muted ? 0 : volume;
    const now = gain.context.currentTime;
    gain.gain.cancelScheduledValues(now);
    if (!value) gain.gain.setValueAtTime(0, now);
    else gain.gain.setTargetAtTime(value, now, 0.02);
  }

  // Capture WebAudio destination connections too, rather than controlling only
  // <audio>/<video>. Normal node/AudioParam connections retain their behavior.
  if (typeof AudioNode !== "undefined" && typeof AudioDestinationNode !== "undefined") {
    const connect = AudioNode.prototype.connect;
    const disconnect = AudioNode.prototype.disconnect;
    function mixer(context) {
      let gain = webMixers.get(context);
      if (!gain) {
        gain = context.createGain();
        gain.gain.value = 0;
        connect.call(gain, context.destination);
        webMixers.set(context, gain);
        activeMixers.add(gain);
        context.addEventListener("statechange", () => {
          if (context.state === "closed") activeMixers.delete(gain);
        });
        applyMixer(gain);
      }
      return gain;
    }
    AudioNode.prototype.connect = function(destination, ...args) {
      if (destination instanceof AudioDestinationNode && destination.context === this.context) {
        connect.call(this, mixer(this.context), ...args);
        return destination;
      }
      return connect.call(this, destination, ...args);
    };
    AudioNode.prototype.disconnect = function(destination, ...args) {
      if (destination instanceof AudioDestinationNode && webMixers.has(this.context)) {
        return disconnect.call(this, webMixers.get(this.context), ...args);
      }
      return arguments.length ? disconnect.call(this, destination, ...args) : disconnect.call(this);
    };
  }

  window.addEventListener("message", event => {
    const data = event.data;
    if (event.source !== window.parent || event.origin !== parentOrigin
        || !data || data.type !== "chi-rho-output-audio-policy"
        || typeof data.volume !== "number" || !Number.isFinite(data.volume)
        || typeof data.muted !== "boolean" || typeof data.source !== "string") return;
    let requested;
    try { requested = new URL(data.source, parentOrigin).pathname; } catch (_error) { return; }
    if (requested !== sourcePath) return;
    const nextVolume = Math.max(0, Math.min(1, data.volume));
    const changed = nextVolume !== volume || data.muted !== muted;
    volume = nextVolume;
    muted = data.muted;
    canonical = validMediaState(data.mediaState) ? data.mediaState : null;
    canonicalReceived = performance.now();
    applyMedia();
    if (changed) for (const gain of activeMixers) applyMixer(gain);
    reportAudio(changed ? "policy-change" : "sample");
  });
  const observer = new MutationObserver(applyMedia);
  observer.observe(document, {childList: true, subtree: true});
  document.addEventListener("volumechange", applyMedia, true);
  document.addEventListener("play", applyMedia, true);
  document.addEventListener("loadedmetadata", applyMedia, true);
  document.addEventListener("seeked", applyMedia, true);
  setInterval(applyMedia, 100);
  applyMedia();
  reportAudio("bridge-ready");
  window.parent.postMessage({type: "chi-rho-output-audio-ready"}, parentOrigin);
})();
