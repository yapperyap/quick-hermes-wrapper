"""Actual Wayland click-through tests on a private virtual KWin only."""
import os, subprocess, sys, time, unittest
from unittest.mock import patch
from pathlib import Path
import gi
gi.require_version('Gtk','4.0');gi.require_version('Gdk','4.0');gi.require_version('Gtk4LayerShell','1.0')
from gi.repository import Gdk, Gtk, GLib, Gio, Gtk4LayerShell as Layer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from overlay import ANSWER_FONT_SIZE, OverlayWindow, GUTTER
from math_render import render_text

def pump(seconds=.3):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  while GLib.MainContext.default().iteration(False):pass
  time.sleep(.005)

@unittest.skipUnless(os.environ.get('WAYLAND_DISPLAY')=='overlay-test','Requires private compositor')
class WaylandInputTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  Gtk.init();cls.app=Gtk.Application(application_id='com.github.ScreenOverlayPrivateTest',flags=Gio.ApplicationFlags.NON_UNIQUE);cls.app.register(None)
  cls.under_app=Gtk.Application(application_id='com.github.OverlayTestUnderlay',flags=Gio.ApplicationFlags.NON_UNIQUE);cls.under_app.register(None)
 def setUp(self):
  self.clicks=0;self.under=Gtk.ApplicationWindow(application=self.under_app)
  self.under.set_decorated(False);self.under.maximize()
  content=Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
  self.button=Gtk.Button(label='UNDERLAY CLICK TARGET');self.button.set_size_request(600,190);self.button.set_vexpand(True)
  self.button.connect('clicked',self.clicked);content.append(self.button)
  self.entry=Gtk.Entry();content.append(self.entry);content.reorder_child_after(self.entry,None);self.under.set_child(content)
  self.under.present();pump(.5)
  # Each test gets its own chat store so saved history cannot leak between tests.
  import tempfile;self.state_dir=tempfile.TemporaryDirectory()
  self.state_patch=patch('overlay.GLib.get_user_state_dir',return_value=self.state_dir.name);self.state_patch.start()
  self.config_patch=patch('overlay.GLib.get_user_config_dir',return_value=self.state_dir.name+'/config');self.config_patch.start()
  self.hermes_patch=patch('overlay.list_hermes_sessions',return_value=[]);self.hermes_patch.start()
  self.over=OverlayWindow(self.app,'Click-through regression')
 def clicked(self,*_):self.clicks+=1
 def inject(self,*args):
  p=subprocess.Popen([os.environ['OVERLAY_FAKE_INPUT'],*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  end=time.monotonic()+5
  while p.poll() is None and time.monotonic()<end:pump(.01)
  if p.poll() is None:p.kill();self.fail('Private input helper timed out')
  output,error=p.communicate();self.assertEqual(p.returncode,0,error.decode());pump(.3)
 def tearDown(self):
  for window in (self.over.preferences_window,self.over.keybindings_window):
   if window is not None:window.destroy()
  if self.over._settings_save:GLib.source_remove(self.over._settings_save);self.over._settings_save=0
  if self.over.prompt:self.over.prompt.destroy_shield();self.over.prompt.destroy()
  self.over.destroy();self.under.destroy();pump(.1)
  self.hermes_patch.stop();self.config_patch.stop()
  self.state_patch.stop();self.state_dir.cleanup()
 def test_pointer_click_reaches_underlying_button_while_overlay_is_visible(self):
  self.inject('click','80','738');self.assertEqual(self.clicks,1,'Private input harness must work before overlay')
  self.over.show_overlay();pump(.5);self.inject('click','80','738')
  self.assertTrue(Layer.get_anchor(self.over,Layer.Edge.BOTTOM))
  self.assertFalse(Layer.get_anchor(self.over,Layer.Edge.TOP))
  self.assertEqual(self.clicks,2,'Visible overlay intercepted a real pointer click')
 def test_show_does_not_activate_or_take_keyboard_focus(self):
  self.entry.grab_focus();pump(.2);self.inject('key','30');self.assertEqual(self.entry.get_text(),'a')
  self.over.show_overlay();pump(.5);self.inject('key','30')
  self.assertEqual(self.entry.get_text(),'aa','Overlay stole keyboard input')
  self.assertEqual(Layer.get_keyboard_mode(self.over),Layer.KeyboardMode.NONE)
  self.assertFalse(self.over.get_focusable(),'Overlay must not be keyboard-focusable')
 def test_math_update_reaches_visible_render_surface(self):
  self.over.update_text(r'Fraction: $\frac{123}{456}$')
  self.over.show_overlay();end=time.monotonic()+12
  while time.monotonic()<end:
   state=self.over.get_state()
   if not state['rendering']:break
   pump(.03)
  self.assertIsNone(state['render_error'])
  plain = render_text('Fraction: 123/456',ANSWER_FONT_SIZE,state['max_width']-GUTTER,True)
  self.assertGreater(state['render_height'],plain.get_height())
  self.assertAlmostEqual(self.over.get_child().get_opacity(),.32,delta=1/255)
  self.inject('click','80','738');self.assertEqual(self.clicks,1)
 def test_show_never_requests_activation(self):
  from unittest.mock import patch
  with patch.object(self.over,'present',side_effect=AssertionError('Overlay must never request activation')):
   self.over.show_overlay();pump(.2)
 def test_hide_show_resize_keeps_pointer_passthrough(self):
  self.over.show_overlay();pump(.3);self.over.hide_overlay();pump(.2);self.over.update_text('New content\nSecond line');self.over.show_overlay();pump(.3)
  self.inject('click','80','738');self.assertEqual(self.clicks,1)

 def test_composer_takes_keys_but_not_clicks_and_escape_restores_focus(self):
  self.entry.grab_focus();self.inject('key','30');self.assertEqual(self.entry.get_text(),'a')
  self.over.toggle_prompt();pump(.3)
  self.assertTrue(self.over.get_state()['prompt_open'])
  self.assertLessEqual(self.over.prompt.get_height(),38)
  self.assertTrue(Layer.get_anchor(self.over.prompt,Layer.Edge.BOTTOM))
  self.inject('key','30');self.assertEqual(self.over.prompt.entry.get_text(),'a')
  self.inject('key','1');self.assertFalse(self.over.get_state()['prompt_open'])
  self.inject('key','30');self.assertEqual(self.entry.get_text(),'aa')
  self.over.toggle_prompt();pump(.3)
  self.inject('click','80','738');self.assertEqual(self.clicks,1)

 def test_enter_sends_typed_question_and_renders_answer(self):
  self.over.toggle_prompt();pump(.3);self.over.prompt.entry.set_text('Solve 3x+2=11. Show your work and give an Answer: line.')
  # The live check can be pointed at a provider that is not rate-limited.
  self.over.prompt.provider=os.environ.get('OVERLAY_TEST_PROVIDER','')
  self.over.prompt.model=os.environ.get('OVERLAY_TEST_MODEL','')
  self.inject('key','28');self.assertFalse(self.over.get_state()['prompt_open'])
  self.assertTrue(self.over.get_visible())
  deadline=time.monotonic()+60
  while (self.over.get_state()['query_running'] or self.over.get_state()['rendering']) and time.monotonic()<deadline:pump(.05)
  state=self.over.get_state()
  self.assertFalse(state['query_running'])
  self.assertIsNone(state['render_error'])
  self.assertIn('Answer:',state['text'])
  self.assertGreater(state['render_height'],render_text('Answer: x = 3',ANSWER_FONT_SIZE,state['max_width']-GUTTER,True).get_height())
  self.inject('click','80','738');self.assertEqual(self.clicks,1)

 def test_kde_global_key_combinations_reach_overlay(self):
  import register_kde_shortcuts
  register = getattr(register_kde_shortcuts, 'register_shortcuts', None)
  self.assertIsNotNone(register, 'There is no live KDE shortcut registration')
  connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
  keys = register(connection, self.over)
  try:
   self.assertEqual(set(keys.active), {'prompt','prompt-clean','show','hide','preferences','quit'})
   self.assertEqual(keys.keys['quit'],0)
   self.inject('meta','36');self.assertTrue(self.over.get_visible(), 'Meta+J did not show overlay')
   self.inject('meta-shift','48');self.assertFalse(self.over.get_visible(), 'Meta+Shift+B did not dismiss the answer')
   self.assertFalse(self.over.get_state()['prompt_open'], 'Dismissing the answer must not open the composer')
   self.inject('meta-shift','48');self.assertTrue(self.over.get_state()['prompt_open'], 'Meta+Shift+B did not open prompt')
   self.inject('meta-shift','48');self.assertFalse(self.over.get_state()['prompt_open'], 'Meta+Shift+B did not close prompt')
   self.inject('meta-shift','48');self.assertTrue(self.over.get_state()['prompt_open'])
   self.inject('meta','37');self.assertFalse(self.over.get_state()['prompt_open'], 'Meta+K did not close prompt')
   self.assertFalse(self.over.get_visible(), 'Meta+K did not hide overlay')
   # Seed a chat turn so "no history shown" is a real check.
   chat=self.over.sessions().active()['id']
   self.over.sessions().record_turn(chat,'Seed question','h-seed','Seed answer')
   self.inject('meta-shift','48');self.assertTrue(self.over.get_visible(), 'Meta+Shift+B did not show chat history')
   self.assertEqual(self.over.text,'› Seed question\nSeed answer')
   self.inject('meta-shift','48');self.assertFalse(self.over.get_state()['prompt_open'])
   self.inject('ctrl-meta-shift','48');self.assertTrue(self.over.get_state()['prompt_open'], 'Ctrl+Meta+Shift+B did not open prompt')
   self.assertFalse(self.over.get_visible(), 'Ctrl+Meta+Shift+B must not show chat history')
   self.inject('ctrl-meta-shift','48');self.assertFalse(self.over.get_state()['prompt_open'], 'Ctrl+Meta+Shift+B did not close prompt')
  finally:
   self.over.sessions().delete(self.over.sessions().active_id)
   keys.close()

 def click_control(self, widget, window):
  ok, bounds=widget.compute_bounds(window);self.assertTrue(ok)
  self.inject('click',str(12+bounds.get_x()+bounds.get_width()/2),str(768-12-window.get_height()+bounds.get_y()+bounds.get_height()/2))

 def test_dropdown_selections_reach_hermes_cli_and_back_restores_draft(self):
  import tempfile
  self.over.toggle_prompt();pump(.3)
  self.over.prompt.entry.set_text('Sample question')
  self.inject('key','60')  # F2 is no longer assigned by the app
  self.assertFalse(self.over.get_state()['choosing_route'])
  fixture={'default_provider':'fixture-default','providers':[
      {'id':'fixture-default','name':'Fixture Default','models':['default-model']},
      {'id':'fixture-provider','name':'Fixture Provider','models':['basic','fixture/model:tag']}]}
  with patch('overlay.load_catalog', return_value=fixture, create=True):
   self.assertTrue(hasattr(self.over.prompt,'settings_button'),'The composer has no gear button')
   self.click_control(self.over.prompt.settings_button,self.over.prompt)
   pump(.3)
  self.assertTrue(self.over.get_state()['choosing_route'])
  prompt=self.over.prompt
  self.assertIsInstance(prompt.provider_picker,Gtk.DropDown)
  self.assertIsInstance(prompt.model_picker,Gtk.DropDown)
  self.click_control(prompt.provider_picker,prompt)
  self.inject('key','107');self.inject('key','28')  # End then Enter in native popup
  self.assertEqual(prompt.provider_picker.get_selected(),2)
  self.click_control(prompt.model_picker,prompt)
  self.inject('key','107');self.inject('key','28')
  self.assertEqual(prompt.model_picker.get_selected_item().get_string(),'fixture/model:tag')
  self.click_control(prompt.back_button,prompt)
  self.assertFalse(self.over.get_state()['choosing_route'])
  self.assertTrue(self.over.get_state()['prompt_open'])
  self.assertEqual(prompt.entry.get_text(),'Sample question')
  with tempfile.TemporaryDirectory() as tmp:
   fake = Path(tmp) / 'hermes-fixture'
   fake.write_text("""#!/usr/bin/python3
import json,sys
prompt=sys.stdin.read()
assert '--provider=fixture-provider' in sys.argv and '--model=fixture/model:tag' in sys.argv
assert prompt.endswith('Sample question') and 'only if the user explicitly asks' in prompt
print(json.dumps({'type':'result','exit_code':0,'text':'Answer: verified route'}))
""")
   fake.chmod(0o700)
   with patch.dict(os.environ, SCREEN_OVERLAY_HERMES=str(fake)):
    self.inject('key','28')
    deadline=time.monotonic()+5
    while self.over.get_state()['query_running'] and time.monotonic()<deadline:pump(.05)
   # The composer opened in history mode, so the answer appears as a chat turn.
   self.assertEqual(self.over.get_state()['text'],'› Sample question\nAnswer: verified route')

 def test_answer_view_is_capped_and_scrolls_without_blocking_content_clicks(self):
  # Reproduce the old 8192px limit with fewer than 10000 characters.
  self.over.update_text('\n'.join(f'Step {i:03d}: x = {i}' for i in range(480)))
  self.over.show_overlay();pump(.7)
  self.assertIsNone(self.over.get_state()['render_error'])
  self.assertLessEqual(self.over.get_width(),1024*20//100)
  self.assertLessEqual(self.over.get_height(),768*30//100)
  self.assertGreater(self.over.get_state()['render_height'],8192)
  self.inject('click','80','738');self.assertEqual(self.clicks,1)
  gutter_x=str(12+self.over.get_width()-5)
  self.inject('scroll',gutter_x,'700','90');self.assertGreater(self.over.get_state()['scroll_offset'],0)
  self.inject('scroll',gutter_x,'700','50000')
  self.assertEqual(self.over.get_state()['scroll_offset'],self.over.get_state()['render_height']-self.over.get_height())
  self.inject('scroll',gutter_x,'700','-50000');self.assertEqual(self.over.get_state()['scroll_offset'],0)
  self.over.update_text('Short answer');pump(.5)
  self.assertLess(self.over.get_height(),70)
  self.assertLess(self.over.get_width(),1024*20//100)
  self.assertEqual(self.over.get_state()['scroll_offset'],0)

 def test_shortcut_reattaches_to_its_own_existing_kde_binding(self):
  from register_kde_shortcuts import ACTIONS, COMPONENT, FRIENDLY, ShortcutRegistration, register_shortcuts
  connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
  previous = ShortcutRegistration(connection, self.over)
  # Seed a KDE action without a receiver, as after an unclean service restart.
  name, label, _, key, _ = ACTIONS[0]
  action = [COMPONENT, name, FRIENDLY, label]
  previous.call('doRegister','(as)',(action,))
  previous.call('setShortcutKeys','(asa(ai)u)',(action,[([key,0,0,0],)],6))
  keys = register_shortcuts(connection, self.over)
  try:
   self.entry.grab_focus();self.inject('key','30');self.assertEqual(self.entry.get_text(),'a')
   self.inject('meta-shift','48');self.assertTrue(self.over.get_state()['prompt_open'])
   self.inject('meta-shift','48');self.assertFalse(self.over.get_state()['prompt_open'])
  finally:
   keys.close()

 def test_escape_dismisses_passive_answer_but_is_not_grabbed_while_hidden(self):
  from register_kde_shortcuts import register_shortcuts
  keys = register_shortcuts(Gio.bus_get_sync(Gio.BusType.SESSION, None), self.over)
  seen = []
  controls = Gtk.EventControllerKey()
  controls.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
  controls.connect('key-pressed',lambda _c, key, _code, _state: (seen.append(key),False)[1])
  self.under.add_controller(controls)
  try:
   self.entry.grab_focus()
   self.inject('key','1');self.assertEqual(seen.count(Gdk.KEY_Escape),1)
   self.over.show_overlay();pump(.3)
   self.inject('key','30');self.assertEqual(self.entry.get_text(),'a')
   self.inject('key','1');self.assertFalse(self.over.get_visible())
   self.assertEqual(seen.count(Gdk.KEY_Escape),1)
   self.inject('key','1');self.assertEqual(seen.count(Gdk.KEY_Escape),2)
  finally:
   keys.close()

 def test_escape_closes_settings_instead_of_returning_to_draft(self):
  self.over.toggle_prompt();pump(.3)
  with patch('overlay.load_catalog',return_value={'default_provider':'','providers':[]}):
   self.click_control(self.over.prompt.settings_button,self.over.prompt)
  self.assertTrue(self.over.get_state()['choosing_route'])
  self.inject('key','1');self.assertFalse(self.over.get_state()['prompt_open'])

 def test_theme_defaults_to_light_and_back_unmaps_settings(self):
  import tempfile
  with tempfile.TemporaryDirectory() as tmp, patch('overlay.GLib.get_user_config_dir',return_value=tmp):
   self.over.toggle_prompt();pump(.3)
   prompt=self.over.prompt
   self.assertTrue(prompt.has_css_class('overlay-light'))
   with patch('overlay.load_catalog',return_value={'default_provider':'','providers':[]}):
    self.click_control(prompt.settings_button,prompt)
   prompt.theme_picker.set_selected(1)
   self.click_control(prompt.back_button,prompt)
   self.assertTrue(prompt.has_css_class('overlay-dark'))
   self.assertFalse(prompt.back_button.get_mapped())
   self.assertTrue(prompt.settings_button.get_mapped())
   prompt.destroy();self.over.prompt=None
   self.over.toggle_prompt();pump(.3)
   self.assertTrue(self.over.prompt.has_css_class('overlay-dark'))

 def test_query_history_arrows_and_persistence(self):
  import json, stat, tempfile
  with tempfile.TemporaryDirectory() as tmp, patch('overlay.GLib.get_user_state_dir',return_value=tmp):
   for question in ('First question','Second question'):
    self.over.toggle_prompt();pump(.2)
    self.over.prompt.entry.set_text(question)
    with patch('overlay.ask',return_value=('A fixture answer','')):
     self.inject('key','28')
    self.assertFalse(self.over.get_state()['query_running'])
    self.over.hide_overlay();pump(.2)
   self.over.prompt.destroy();self.over.prompt=None
   self.over.toggle_prompt();pump(.3)
   entry=self.over.prompt.entry
   entry.set_text('Unsent draft')
   for key, expected in [('103','Second question'),('103','First question'),('103','First question'),
                         ('108','Second question'),('108','Unsent draft'),('108','Unsent draft')]:
    self.inject('key',key)
    self.assertEqual(entry.get_text(),expected)
   saved=Path(tmp)/'hermes-overlay'/'query-history.json'
   self.assertEqual(json.loads(saved.read_text()),['First question','Second question'])
   self.assertEqual(stat.S_IMODE(saved.stat().st_mode),0o600)

 def wait_query(self):
  deadline=time.monotonic()+5
  while self.over.get_state()['query_running'] and time.monotonic()<deadline:pump(.05)
  self.assertFalse(self.over.get_state()['query_running'])

 def test_chats_resume_by_default_and_new_chat_button_starts_fresh(self):
  import tempfile
  calls=[]
  def fake_ask(question, provider, model, resume):
   calls.append((question,resume))
   return 'ok', f'hermes-{len(calls)}' if not resume else resume
  with tempfile.TemporaryDirectory() as tmp, \
       patch('overlay.GLib.get_user_state_dir',return_value=tmp), \
       patch('overlay.ask',side_effect=fake_ask), \
       patch('overlay.load_catalog',return_value={'default_provider':'','providers':[]}):
   self.over._sessions=None
   def send(text):
    self.over.toggle_prompt();pump(.2)
    self.over.prompt.entry.set_text(text);self.inject('key','28');self.wait_query()
    self.over.hide_overlay();pump(.2)
   send('First chat question')
   send('Follow-up')
   self.assertEqual(calls,[('First chat question',''),('Follow-up','hermes-1')])
   # Restarting the app resumes the last chat by default.
   self.over.prompt.destroy();self.over.prompt=None;self.over._sessions=None
   send('After restart')
   self.assertEqual(calls[-1],('After restart','hermes-1'))
   # The chat-plus button lives in settings and starts without earlier context.
   self.over.toggle_prompt();pump(.2)
   prompt=self.over.prompt
   self.click_control(prompt.settings_button,prompt);pump(.2)
   self.assertTrue(prompt.new_chat_button.get_mapped())
   self.assertFalse(prompt.question_page.get_mapped())
   self.click_control(prompt.new_chat_button,prompt);pump(.2)
   self.assertFalse(self.over.get_state()['choosing_route'])
   self.inject('key','30');self.assertEqual(prompt.entry.get_text(),'a')
   prompt.entry.set_text('Fresh topic');self.inject('key','28');self.wait_query()
   self.assertEqual(calls[-1],('Fresh topic',''))
   self.over.hide_overlay();pump(.2)
   # Switch back to the first chat from the dropdown.
   self.over.toggle_prompt();pump(.2)
   self.click_control(prompt.settings_button,prompt);pump(.2)
   titles=[prompt.session_picker.get_model().get_string(i) for i in range(prompt.session_picker.get_model().get_n_items())]
   self.assertEqual(titles,['Fresh topic','First chat question'])
   self.click_control(prompt.session_picker,prompt)
   self.inject('key','108');self.inject('key','28')
   self.click_control(prompt.back_button,prompt);pump(.2)
   self.assertIn('First chat question',prompt.entry.get_placeholder_text())
   prompt.entry.set_text('Back to first');self.inject('key','28');self.wait_query()
   self.assertEqual(calls[-1],('Back to first','hermes-1'))
   self.over._sessions=None

 def test_history_by_default_clean_mode_rename_and_delete(self):
  import tempfile
  calls=[]
  def fake_ask(question, provider, model, resume):
   calls.append((question,resume))
   return 'Answer to '+question, resume or f'h-{len(calls)}'
  with tempfile.TemporaryDirectory() as tmp, \
       patch('overlay.GLib.get_user_state_dir',return_value=tmp), \
       patch('overlay.ask',side_effect=fake_ask), \
       patch('overlay.load_catalog',return_value={'default_provider':'','providers':[]}):
   self.over._sessions=None
   def send(text, opener):
    opener();pump(.2)
    self.over.prompt.entry.set_text(text);self.inject('key','28');self.wait_query()
   send('Q1',self.over.toggle_prompt)
   self.assertEqual(self.over.text,'› Q1\nAnswer to Q1')
   self.over.hide_overlay();pump(.2)
   # Reopening shows the chat's history instead of an empty screen.
   self.over.toggle_prompt();pump(.2)
   self.assertTrue(self.over.get_state()['prompt_open']);self.assertTrue(self.over.get_visible())
   self.assertEqual(self.over.text,'› Q1\nAnswer to Q1')
   self.over.prompt.entry.set_text('Q2');self.inject('key','28');self.wait_query()
   self.assertEqual(self.over.text,'› Q1\nAnswer to Q1\n\n› Q2\nAnswer to Q2')
   self.over.hide_overlay();pump(.2)
   # Clean mode: no earlier turns on screen, but the same Hermes chat continues.
   self.over.toggle_prompt_clean();pump(.2)
   self.assertTrue(self.over.get_state()['prompt_open']);self.assertFalse(self.over.get_visible())
   self.over.prompt.entry.set_text('Q3');self.inject('key','28');self.wait_query()
   self.assertEqual(calls[-1],('Q3','h-1'))
   self.assertEqual(self.over.text,'Answer to Q3')
   self.over.hide_overlay();pump(.2)
   self.over.toggle_prompt();pump(.2)
   self.assertTrue(self.over.text.endswith('› Q3\nAnswer to Q3'))
   prompt=self.over.prompt
   # Rename: Escape cancels only the rename, Enter saves.
   self.click_control(prompt.settings_button,prompt);pump(.2)
   self.click_control(prompt.rename_button,prompt);pump(.2)
   self.assertTrue(prompt.rename_entry.get_mapped());self.assertFalse(prompt.session_picker.get_mapped())
   self.inject('key','1');pump(.1)
   self.assertTrue(self.over.get_state()['prompt_open']);self.assertTrue(prompt.session_picker.get_mapped())
   self.click_control(prompt.rename_button,prompt);pump(.2)
   prompt.rename_entry.set_text('Physics homework');self.inject('key','28');pump(.2)
   self.assertTrue(prompt.session_picker.get_mapped())
   self.assertEqual(prompt.session_picker.get_selected_item().get_string(),'Physics homework')
   self.click_control(prompt.back_button,prompt);pump(.2)
   self.assertIn('Physics homework',prompt.entry.get_placeholder_text())
   # Delete needs a second click; then the next chat (and its history) takes over.
   self.click_control(prompt.settings_button,prompt);pump(.2)
   self.click_control(prompt.new_chat_button,prompt);pump(.2)
   self.assertFalse(self.over.get_visible(),'A new chat must not show old history')
   prompt.entry.set_text('Throwaway');self.inject('key','28');self.wait_query()
   self.over.hide_overlay();pump(.2)
   self.over.toggle_prompt();pump(.2)
   self.click_control(prompt.settings_button,prompt);pump(.2)
   self.assertEqual(prompt.session_picker.get_model().get_n_items(),2)
   self.click_control(prompt.delete_button,prompt);pump(.2)
   self.assertEqual(prompt.session_picker.get_model().get_n_items(),2,'First click must only ask to confirm')
   self.click_control(prompt.delete_button,prompt);pump(.2)
   self.assertEqual(prompt.session_picker.get_model().get_n_items(),1)
   self.assertEqual(prompt.session_picker.get_selected_item().get_string(),'Physics homework')
   self.assertTrue(self.over.get_visible())
   self.assertTrue(self.over.text.startswith('› Q1\nAnswer to Q1'))
   self.over._sessions=None

 # ----- preferences, keybindings, dragging, Hermes sessions, quit -----------------------------
 def open_settings(self, catalog=None):
  with patch('overlay.load_catalog',return_value=catalog or {'default_provider':'','providers':[]}):
   if not self.over.get_state()['prompt_open']:
    self.over.hide_overlay();self.over.toggle_prompt();pump(.3)
   prompt=self.over.prompt
   self.click_control(prompt.settings_button,prompt);pump(.5)
  self.assertTrue(self.over.get_state()['choosing_route'])
  return prompt

 def popup_point(self, widget, prompt):
  """Screen point of a widget inside a dropdown's popup (a separate surface above the bar)."""
  popover=widget.get_ancestor(Gtk.Popover);surface=popover.get_surface()
  sx,sy=popover.get_surface_transform();ok,b=widget.compute_bounds(popover);self.assertTrue(ok)
  return (12+surface.get_position_x()+sx+b.get_x()+b.get_width()/2,
          768-12-prompt.get_height()+surface.get_position_y()+sy+b.get_y()+b.get_height()/2)

 def test_dropdown_lists_scroll_sideways_for_long_names(self):
  from overlay import _descendants
  long='a-provider-with-a-really-long-descriptive-name-that-does-not-fit-in-the-list-'
  fixture={'default_provider':'p0','providers':[
      {'id':f'p{i}','name':f'{long}{i}','models':[f'vendor/{long}model-{i}']} for i in range(3)]}
  prompt=self.open_settings(fixture)
  for picker in (prompt.provider_picker,prompt.model_picker):
   self.click_control(picker,prompt);pump(.5)
   scrolled=next(w for w in _descendants(picker) if isinstance(w,Gtk.ScrolledWindow))
   self.assertTrue(scrolled.get_mapped(),'the dropdown list did not open')
   adj=scrolled.get_hadjustment()
   self.assertGreater(adj.get_upper(),adj.get_page_size()+20,'the open list must be wider than its view')
   x,y=self.popup_point(scrolled,prompt)
   self.inject('hscroll',str(x),str(y),'40','1');pump(.2)
   self.assertGreater(adj.get_value(),0,'a sideways wheel/touchpad scroll did not move the list')
   scrolled.get_ancestor(Gtk.Popover).popdown();pump(.3)
  self.assertTrue(self.over.get_state()['choosing_route'])

 def test_keybindings_window_records_custom_shortcut_and_resets(self):
  from register_kde_shortcuts import register_shortcuts, CTRL, ALT, META, SHIFT, load_overrides
  keys=register_shortcuts(Gio.bus_get_sync(Gio.BusType.SESSION,None),self.over);self.over.shortcuts=keys
  try:
   prompt=self.open_settings()
   self.assertEqual(prompt.keys_button.get_label(),'K')
   self.click_control(prompt.keys_button,prompt);pump(.8)
   win=self.over.keybindings_window
   self.assertIsNotNone(win,'K did not open the keybindings window');self.assertTrue(win.get_visible())
   self.assertFalse(self.over.get_state()['prompt_open'],'the bar must let the window have the keyboard')
   self.assertEqual(win.record_buttons['prompt'].get_label(),'Meta+Shift+B')
   # Record Ctrl+Alt+H for "Ask Hermes" with real key presses.
   win.record_buttons['prompt'].emit('clicked');pump(.2)
   self.assertEqual(win.record_buttons['prompt'].get_label(),'Press keys…')
   self.inject('chord','29','56','35');pump(.3)
   self.assertEqual(keys.keys['prompt'],CTRL|ALT|ord('H'),win.status.get_label())
   self.assertEqual(win.record_buttons['prompt'].get_label(),'Ctrl+Alt+H')
   self.assertEqual(load_overrides(),{'prompt':CTRL|ALT|ord('H')})
   # Global shortcuts are paused while recording: Meta+J is recorded, it does not show the answer.
   self.over.update_text('Answer');self.over.hide_overlay();pump(.2)
   win.record_buttons['prompt-clean'].emit('clicked');pump(.2)
   self.inject('meta','36');pump(.3)
   self.assertFalse(self.over.get_visible(),'Meta+J reached the overlay while recording')
   self.assertIn('Show last answer',win.status.get_label())
   self.assertEqual(keys.keys['prompt-clean'],CTRL|META|SHIFT|ord('B'),'a taken key must not be assigned')
   win.close();pump(.3)
   # The new key works globally; the old one is free.
   self.inject('chord','29','56','35');self.assertTrue(self.over.get_state()['prompt_open'],'Ctrl+Alt+H did not open the bar')
   self.over.hide_overlay();pump(.2)
   self.inject('meta-shift','48');self.assertFalse(self.over.get_state()['prompt_open'],'the old key still works')
   # Revert to the default.
   win=self.over.open_keybindings();pump(.5)
   win.reset_buttons['prompt'].emit('clicked');pump(.2)
   self.assertEqual(keys.keys['prompt'],META|SHIFT|ord('B'))
   self.assertEqual(load_overrides(),{})
   win.close();pump(.3)
   self.inject('meta-shift','48');self.assertTrue(self.over.get_state()['prompt_open'],'the default key did not come back')
   self.over.hide_overlay();pump(.2)
  finally:
   self.over.shortcuts=None;keys.close()

 def test_preferences_escape_with_visible_history(self):
  from register_kde_shortcuts import register_shortcuts
  keys=register_shortcuts(Gio.bus_get_sync(Gio.BusType.SESSION,None),self.over)
  self.addCleanup(keys.close)
  prompt=self.open_settings()
  self.over.show_overlay();pump(.4)
  self.click_control(prompt.preferences_button,prompt);pump(.6)
  win=self.over.preferences_window
  self.assertTrue(win.get_visible())
  self.inject('key','1')
  self.assertFalse(win.get_visible(),'Escape left preferences open')
  self.assertFalse(self.over.get_visible())
  self.assertNotIn('preferences',self.over.get_state()['windows'])
  reopened=self.over.open_preferences();pump(.4)
  self.assertEqual(reopened.get_application(),self.app)
  self.assertTrue(reopened.get_mapped())
  self.inject('key','1')
  self.assertFalse(reopened.get_visible())

 def test_preferences_window_applies_sizes_and_offsets_live(self):
  import json
  prompt=self.open_settings()
  self.over.update_text('\n'.join(f'Line {i}' for i in range(200)));self.over.show_overlay();pump(.6)
  small_height=self.over.get_state()['render_height']
  self.click_control(prompt.preferences_button,prompt);pump(.8)
  win=self.over.preferences_window
  self.assertIsNotNone(win,'the preferences button did not open preferences');self.assertTrue(win.get_visible())
  for key,value in (('font_size',20),('scrollbar_width',30),('width_percent',40),('height_percent',50),
                    ('offset_x',300),('offset_y',60)):
   win.controls[key].set_value(value)
  pump(.8)
  state=self.over.get_state()
  self.assertEqual((state['max_width'],state['max_height']),(1024*40//100,768*50//100))
  self.assertEqual(state['answer_margins'],[300,60])
  self.assertGreater(state['render_height'],small_height,'a larger text size must render taller')
  # Content stays click-through at the old spot; the wider scroll strip works at the new spot.
  self.inject('click','80','738');self.assertEqual(self.clicks,1)
  self.inject('scroll',str(300+self.over.get_width()-12),str(768-60-20),'90')
  self.assertGreater(self.over.get_state()['scroll_offset'],0)
  saved=json.loads((Path(self.state_dir.name)/'config'/'hermes-overlay'/'appearance.json').read_text())
  self.assertEqual((saved['font_size'],saved['offset_x'],saved['scrollbar_width']),(20,300,30))
  win.reset_button.emit('clicked');pump(.5)
  from overlay_settings import DEFAULTS
  self.assertEqual(self.over.settings,DEFAULTS)
  self.assertEqual(self.over.get_state()['answer_margins'],[12,12])
  win.close();pump(.2)

 def test_keep_prompt_open_after_sending_keeps_typing_and_clicks(self):
  self.over.update_settings(keep_prompt_open=True)
  with patch('overlay.ask',return_value=('Kept answer','h-keep')):
   self.over.toggle_prompt();pump(.3);prompt=self.over.prompt
   prompt.entry.set_text('First');self.inject('key','28');self.wait_query();pump(.3)
  state=self.over.get_state()
  self.assertTrue(state['prompt_open'],'the bar closed after sending');self.assertTrue(state['visible'])
  self.assertEqual(self.over.text,'› First\nKept answer')
  self.inject('key','30');self.assertEqual(prompt.entry.get_text(),'a','typing did not continue in the bar')
  # The whole bar accepts clicks now; the rest of the screen still reaches other windows.
  self.click_control(prompt.entry,prompt);self.assertEqual(self.clicks,0,'a click on the bar went through it')
  self.inject('click','700','300');self.assertEqual(self.clicks,1)

 def test_drag_grip_moves_bar_and_answer(self):
  self.over.update_settings(draggable=True)
  self.over.update_text('Dragged answer');self.over.toggle_prompt();pump(.4)
  prompt=self.over.prompt
  ok,b=prompt.grip.compute_bounds(prompt);self.assertTrue(ok and prompt.grip.get_mapped(),'no grip on the bar')
  x0=12+b.get_x()+b.get_width()/2;y0=768-12-prompt.get_height()+b.get_y()+b.get_height()/2
  self.inject('drag',str(x0),str(y0),str(x0+200),str(y0-150),'12');pump(.5)
  settings=self.over.settings
  self.assertAlmostEqual(settings['offset_x'],212,delta=3);self.assertAlmostEqual(settings['offset_y'],162,delta=3)
  self.assertEqual(Layer.get_margin(prompt,Layer.Edge.LEFT),settings['offset_x'])
  self.assertEqual(self.over.get_state()['answer_margins'][0],settings['offset_x'])
  self.assertGreater(self.over.get_state()['answer_margins'][1],settings['offset_y'])
  # Where the bar used to be is click-through again.
  self.inject('click','80','738');self.assertEqual(self.clicks,1)

 def test_hermes_sessions_in_chat_picker_continue_that_session(self):
  calls=[]
  def fake_ask(question, provider, model, resume):
   calls.append((question,resume));return 'Follow-up answer', resume or 'new'
  sessions=[{'id':'h-physics','title':'Physics revision','updated':time.time()-7200,'messages':4},
            {'id':'h-other','title':'Unrelated','updated':time.time()-9000,'messages':2}]
  with patch('overlay.list_hermes_sessions',return_value=sessions), \
       patch('overlay.hermes_session_turns',return_value=[('What is F=ma?','Newton’s second law')]), \
       patch('overlay.ask',side_effect=fake_ask):
   prompt=self.open_settings();pump(.4)
   names=[prompt.session_picker.get_model().get_string(i) for i in range(prompt.session_picker.get_model().get_n_items())]
   self.assertIn('Hermes: Physics revision  ·  2h ago',names)
   self.click_control(prompt.session_picker,prompt);pump(.4)
   for code in ('25','35','21','31'):   # type "phys" to search
    self.inject('key',code)
   self.inject('key','108');self.inject('key','28');pump(.4)
   self.assertEqual(self.over.sessions().active()['hermes_session_id'],'h-physics')
   self.assertEqual(self.over.text,'› What is F=ma?\nNewton’s second law')
   self.click_control(prompt.back_button,prompt);pump(.2)
   self.assertIn('Physics revision',prompt.entry.get_placeholder_text())
   prompt.entry.set_text('And momentum?');self.inject('key','28');self.wait_query()
   self.assertEqual(calls[-1],('And momentum?','h-physics'))

 def test_quit_button_asks_twice(self):
  prompt=self.open_settings()
  with patch.object(self.over,'quit_app') as quit_app:
   self.click_control(prompt.quit_button,prompt);pump(.2)
   quit_app.assert_not_called();self.assertTrue(prompt.quit_button.has_css_class('overlay-danger'))
   self.click_control(prompt.quit_button,prompt);pump(.2)
   quit_app.assert_called_once()

if __name__=='__main__':unittest.main()
