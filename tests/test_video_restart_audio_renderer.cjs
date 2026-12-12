const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../templates/standard_renderer/index.html'), 'utf8');
const transport = source.slice(source.indexOf('function syncAnnouncementPlayback(state)'), source.indexOf('function emergencyStopAnnouncementMedia'));
const revision = source.slice(source.indexOf('function applyEmbeddedRevision(state)'), source.indexOf('function postEmbeddedReady(requestId)'));
const audio = source.slice(source.indexOf('function effectiveAnnouncementVideoVolumePercent(state)'), source.indexOf('function applyOutputHtmlAudioPolicy(state)'));
function fixture(role = 'output', active = true, native = false) {
  const timers = [], plays = [], delays = [];
  const video = {dataset: {source: '/clip.mp4'}, readyState: 4, duration: 29,
    currentTime: 29, paused: true, muted: true, volume: 0,
    pause() { this.paused = true; },
    play() { plays.push({muted: this.muted, volume: this.volume}); this.paused = false; return Promise.resolve(); }};
  const c = {role, nativeVideoOutput: native, embeddedOutput: true, embeddedRendererActive: active,
    announcementVideo: video, announcementStartTimer: null, announcementStartTimerRevision: -1,
    lastAnnouncementPlaybackRevision: 1, currentState: null,
    isAnnouncementVideoState: s => s?.content_type === 'announcement' && s.video_url === '/clip.mp4',
    announcementTargetTime: s => s.announcement_playback_position, estimatedServerNow: () => 100,
    reportAnnouncementMetadata() {}, reportAnnouncementEnded() {}, clearTimeout() {},
    syncOutputHtmlAudio() {}, renderDomSignature: () => 'non-text', lastRenderedDomSignature: 'non-text',
    render() { throw new Error('Transport-only restart must not reload the scene'); },
    applyStateClasses() {}, applyContinuousScrollState: () => 0, viewport: {scrollTop: 0}, lastRevision: 0,
    setTimeout: (cb, delay) => { timers.push(cb); delays.push(delay); return timers.length; }};
  vm.createContext(c); vm.runInContext(audio + transport + revision, c);
  return {c, video, timers, plays, delays};
}
const restart = {content_type: 'announcement', video_url: '/clip.mp4', video_output_volume: 55,
  announcement_playback_revision: 2, announcement_playback_state: 'playing',
  announcement_playback_position: 0, announcement_playback_updated_at: 99};
const f = fixture(); f.c.applyEmbeddedRevision(restart);
assert.equal(f.video.currentTime, 0); assert.equal(f.video.paused, false);
assert.deepEqual(f.plays[0], {muted: false, volume: .55});
// Repeated restart of the same source must refresh audio even without a DOM rebuild.
f.video.currentTime = 29; f.video.paused = true; f.video.muted = true; f.video.volume = 0;
f.c.applyEmbeddedRevision({...restart, announcement_playback_revision: 3});
assert.deepEqual(f.plays[1], {muted: false, volume: .55});
f.c.syncAnnouncementPlayback({...restart, video_muted: true}); assert.equal(f.video.muted, true);
f.c.syncAnnouncementPlayback({...restart, video_output_volume: 100});
assert.equal(f.video.muted, false); assert.equal(f.video.volume, 1);
f.c.syncAnnouncementPlayback({...restart, video_muted: true}); assert.equal(f.video.muted, true);
f.c.syncAnnouncementPlayback({...restart, announcement_playback_state: 'paused'}); assert.equal(f.video.paused, true);
f.c.syncAnnouncementPlayback(restart); assert.deepEqual(f.plays.at(-1), {muted: false, volume: .55});
for (const role of ['preview', 'settings-preview']) {
  const p = fixture(role); p.c.syncAnnouncementPlayback(restart); assert.equal(p.video.muted, true);
}
const hidden = fixture('output', false); hidden.c.syncAnnouncementPlayback(restart);
assert.equal(hidden.video.muted, true);
hidden.c.embeddedRendererActive = true; hidden.c.syncAnnouncementPlayback(restart);
assert.equal(hidden.video.muted, false);
const p = fixture('presentation'); p.c.syncAnnouncementPlayback(restart);
assert.deepEqual(p.plays[0], {muted: false, volume: .55});
const n = fixture('presentation', true, true); n.c.syncAnnouncementPlayback(restart);
assert.equal(n.plays.length, 0); assert.equal(n.video.muted, true);
const wait = fixture(); const scheduled = {...restart, announcement_playback_updated_at: 101};
wait.c.currentState = scheduled; wait.c.syncAnnouncementPlayback(scheduled);
assert.equal(wait.plays.length, 0); assert.equal(wait.video.paused, true);
// Browser timers may fire just before a fractional shared-start deadline.
// Embedded OBS gets no new state revision to rescue a stranded paused video.
wait.c.estimatedServerNow = () => 100.9999; wait.timers[0]();
assert.equal(wait.plays.length, 0);
assert.equal(wait.timers.length, 2, 'An early timer must schedule another wake-up');
assert.equal(wait.delays[1], 1, 'The remaining fractional millisecond rounds upward');
wait.c.estimatedServerNow = () => 101.0001; wait.timers[1]();
assert.deepEqual(wait.plays[0], {muted: false, volume: .55});
assert.equal(wait.c.announcementStartTimer, null);
assert.equal(wait.c.announcementStartTimerRevision, -1);
// Reproduce the same edge on Pause/Play and a subsequent Restart revision.
for (const revision of [3, 4]) {
  wait.video.paused = true;
  const state = {...scheduled, announcement_playback_revision: revision, announcement_playback_updated_at: 102};
  wait.c.currentState = state; wait.c.estimatedServerNow = () => 101;
  const first = wait.timers.length; wait.c.applyEmbeddedRevision(state);
  wait.c.estimatedServerNow = () => 101.9999; wait.timers[first]();
  assert.equal(wait.timers.length, first + 2);
  const before = wait.plays.length;
  wait.c.estimatedServerNow = () => 102.0001; wait.timers[first + 1]();
  assert.equal(wait.plays.length, before + 1);
  assert.deepEqual(wait.plays.at(-1), {muted: false, volume: .55});
}
console.log('PASS: ended-video Restart, repeated Restart, early shared-start timer retry, Quick Volume/Mute, hidden layers, Preview silence and Presentation audio policy.');
