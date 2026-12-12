from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from chi_rho_studio.state import OutputState
state=OutputState()
initial=state.snapshot()
assert 'service_quick_volume_offset' not in initial
assert 'service_quick_muted' not in initial
state.set_live_media_audio(volume=80,muted=True)
changed=state.snapshot()
assert changed['video_output_volume']==80 and changed['video_muted']
assert changed['revision']==initial['revision']+1
assert changed['content_revision']==initial['content_revision']
assert changed['announcement_playback_revision']==initial['announcement_playback_revision']
state.set_live_media_audio(volume=80,muted=True)
assert state.snapshot()['revision']==changed['revision']
state.set_live_media_audio(volume=500,muted=False)
assert state.snapshot()['video_output_volume']==100
state.set_live_media_audio(volume=-500)
assert state.snapshot()['video_output_volume']==0
clone=state.clone();clone.set_live_media_audio(volume=55)
assert clone.snapshot()['video_output_volume']==55
assert state.snapshot()['video_output_volume']==0
item=dict(type='announcement',media_kind='video',video_url='/clip.mp4',video_output_volume=35,video_muted=True)
state.show(item);state.set_live_media_audio(volume=60,muted=False)
assert item['video_output_volume']==35 and item['video_muted']
state.show(item)
assert state.snapshot()['video_output_volume']==35 and state.snapshot()['video_muted']
print('PASS: live audio state, idempotence, clone isolation and saved Take initialization')
