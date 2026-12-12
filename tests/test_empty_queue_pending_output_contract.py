"""Pending output changes belong to retained live content, not an empty Idle queue."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from test_clear_queue_idle_contract import host, ns as reset_methods
SOURCE=Path(__file__).resolve().parents[1]/'chi_rho_studio/main_window.py'
tree=ast.parse(SOURCE.read_text())
names={'_refresh_output_settings_pending_state'}
nodes=[n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name in names]
ns={};exec(compile(ast.Module(body=nodes,type_ignores=[]),str(SOURCE),'exec'),ns)
class PendingTests(unittest.TestCase):
 def test_empty_idle_applies_settings_and_clears_obsolete_content(self):
  h=Mock();h.queue=[];h.state.snapshot.return_value={'idle':True}
  ns['_refresh_output_settings_pending_state'](h)
  h._apply_output_settings.assert_called_once();h._set_output_content_pending.assert_called_once_with(False)
  h._current_output_settings_signature.assert_not_called()
 def test_retained_content_defers_changes_even_while_idle(self):
  h=Mock();h.queue=[{'type':'hymn'}];h.state.snapshot.return_value={'idle':True}
  h._output_settings_signature_for_live.side_effect=lambda value:value
  h._applied_output_settings_signature='old';h._current_output_settings_signature.return_value='new'
  ns['_refresh_output_settings_pending_state'](h)
  h._set_output_settings_pending.assert_called_once_with(True);h._apply_output_settings.assert_not_called()
 def test_empty_queue_live_function_output_remains_deferred(self):
  h=Mock();h.queue=[];h.state.snapshot.return_value={'idle':False}
  h._output_settings_signature_for_live.side_effect=lambda value:value
  h._applied_output_settings_signature='old';h._current_output_settings_signature.return_value='new'
  ns['_refresh_output_settings_pending_state'](h)
  h._set_output_settings_pending.assert_called_once_with(True);h._apply_output_settings.assert_not_called()
 def test_restoring_settings_clears_notice_for_retained_content(self):
  h=Mock();h.queue=[{}];h.state.snapshot.return_value={'idle':False}
  h._output_settings_signature_for_live.side_effect=lambda value:value
  h._applied_output_settings_signature='same';h._current_output_settings_signature.return_value='same'
  ns['_refresh_output_settings_pending_state'](h)
  h._set_output_settings_pending.assert_called_once_with(False)
 def test_clear_or_remove_last_shared_reset_clears_pending_content(self):
  h=host({'content_type':'hymn'},[])
  reset_methods['_reset_live_outputs_to_idle'](h)
  h._apply_output_settings.assert_called_once();h._set_output_content_pending.assert_called_once_with(False)
if __name__=='__main__':unittest.main()
