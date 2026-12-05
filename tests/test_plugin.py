"""NVDA API adapter checks using real wx, with explicit NVDA API test doubles."""
import importlib.util
import importlib.machinery
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
import wx
import wx.adv
import tests


class Action:
    def __init__(self):
        self.handlers = []
    def register(self, handler):
        self.handlers.append(handler)
    def unregister(self, handler):
        self.handlers.remove(handler)


class Configuration(dict):
    def __init__(self):
        super().__init__(drishya={})
        self.spec = {}


class Prompt:
    def __init__(self, parent, message, title, buttons=()):
        self.message, self.title = message, title
        self.buttons = {}
    def addButton(self, code, label, **kwargs):
        self.buttons[code] = (label, kwargs)
        return self
    def Show(self):
        pass
    def Raise(self):
        pass
    def Destroy(self):
        pass


class PluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = wx.App.Get() or wx.App(False)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.frame = wx.Frame(None, title="NVDA API test")
        self.frame.prePopup = lambda: None
        self.frame.postPopup = lambda: None
        self.tray = wx.adv.TaskBarIcon()
        self.tray.toolsMenu = wx.Menu()
        self.addCleanup(self.tray.Destroy)
        self.frame.sysTrayIcon = self.tray
        self.api = types.ModuleType("api")
        self.api.getFocusObject = lambda: types.SimpleNamespace(location=(100, 200, 300, 400))
        self.api.getNavigatorObject = lambda: types.SimpleNamespace(location=(20, 40, 60, 80))
        self.api.copyToClip = lambda text: True
        self.messages = []
        self.action = Action()
        self.locked = False
        self.arguments = types.SimpleNamespace(secure=False, configPath=self.temp.name)
        modules = {
            "api": self.api,
            "addonHandler": types.SimpleNamespace(initTranslation=lambda: None),
            "config": types.SimpleNamespace(conf=Configuration()),
            "globalVars": types.SimpleNamespace(appArgs=self.arguments),
            "globalPluginHandler": types.SimpleNamespace(GlobalPlugin=type("Base", (), {"terminate": lambda self: None})),
            "gui": types.SimpleNamespace(mainFrame=self.frame),
            "gui.message": types.SimpleNamespace(MessageDialog=Prompt, ReturnCode=types.SimpleNamespace(YES=wx.ID_YES, NO=wx.ID_NO)),
            "scriptHandler": types.SimpleNamespace(script=lambda **kwargs: lambda fn: fn),
            "ui": types.SimpleNamespace(message=self.messages.append),
            "utils.security": types.SimpleNamespace(post_sessionLockStateChanged=self.action,
                                                      isRunningOnSecureDesktop=lambda: False),
            "winAPI.sessionTracking": types.SimpleNamespace(isLockScreenModeActive=lambda: self.locked),
        }
        self.patcher = patch.dict(sys.modules, modules)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        path = tests.ROOT / "addon/globalPlugins/drishya/__init__.py"
        loader = importlib.machinery.SourceFileLoader("drishya.test_entry", str(path))
        spec = importlib.util.spec_from_loader("drishya.test_entry", loader, is_package=False)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.module = module
        self.plugin = module.GlobalPlugin()
        self.addCleanup(self.frame.Destroy)
        self.addCleanup(self.plugin.terminate)

    def test_targets_are_saved_before_popup_changes_focus(self):
        captured = object()
        self.module.capture_snapshot = lambda: captured
        observed = []
        self.plugin._open_menu = lambda snapshot, focus, nav, error=None: observed.append((snapshot, focus, nav))
        pending = []
        with patch.object(wx, "CallAfter", side_effect=lambda function, *args: pending.append((function, args))):
            self.plugin.script_drishyaMenu(None)
        self.assertEqual(observed, [], "PopupMenu must not run inside NVDA's script pump")
        self.api.getFocusObject = lambda: types.SimpleNamespace(location=(999, 999, 20, 20))
        pending[0][0](*pending[0][1])
        self.assertIs(observed[0][0], captured)
        self.assertEqual(observed[0][1].x, 100)
        self.assertEqual(observed[0][2].x, 20)

    def test_tray_tools_item_opens_settings(self):
        item_id = self.plugin.toolsItem.GetId()
        event = wx.CommandEvent(wx.EVT_MENU.typeId, item_id)
        event.SetEventObject(self.tray.toolsMenu)
        pending = []
        with patch.object(wx, "CallAfter", side_effect=pending.append):
            self.assertTrue(self.tray.ProcessEvent(event))
        self.assertIsNone(self.plugin.settingsDialog)
        with patch.object(self.plugin, "_show_dialog"):
            pending.pop()()
        self.assertEqual(self.plugin.settingsDialog.read_options(), self.plugin.options())

        self.plugin.terminate()
        self.assertIsNone(self.tray.toolsMenu.FindItemById(item_id))
        self.assertFalse(self.tray.ProcessEvent(event))

    def test_direct_gestures_capture_the_selected_target_without_a_menu(self):
        from drishya.geometry import Rect

        original_objects = {
            "getForegroundObject": Rect(700, 600, 500, 400),
            "getFocusObject": Rect(100, 200, 300, 400),
            "getNavigatorObject": Rect(20, 40, 60, 80),
        }
        locations = {getter: (rect.x, rect.y, rect.width, rect.height)
                     for getter, rect in original_objects.items()}
        for getter in locations:
            setattr(self.api, getter, lambda getter=getter: types.SimpleNamespace(location=locations.get(getter)))
        snapshot = types.SimpleNamespace(desktop=Rect(0, 0, 1920, 1080))
        self.module.capture_snapshot = lambda: snapshot
        self.plugin._open_menu = lambda *args: self.fail("A direct gesture opened the menu")
        scripts = (
            ("script_describeScreen", snapshot.desktop, "Entire screen"),
            ("script_describeWindow", original_objects["getForegroundObject"], "Current window"),
            ("script_describeFocus", original_objects["getFocusObject"], "Current focus"),
            ("script_describeNavigator", original_objects["getNavigatorObject"], "Navigator object"),
        )
        for name, target, title in scripts:
            with self.subTest(script=name):
                observed, pending = [], []
                self.plugin._describe_target = lambda *args: observed.append(args)
                with patch.object(wx, "CallAfter", side_effect=lambda callback, *args: pending.append((callback, args))):
                    getattr(self.plugin, name)(None)
                self.assertEqual(observed, [])
                with patch.dict(locations, clear=True):
                    callback, args = pending.pop()
                    callback(*args)
                self.assertEqual(observed, [(snapshot, target, title)])

    def test_queued_direct_capture_stops_when_the_desktop_locks(self):
        pending = []
        with patch.object(wx, "CallAfter", side_effect=lambda callback, *args: pending.append((callback, args))):
            self.plugin.script_describeScreen(None)
        self.locked = True
        self.module.capture_snapshot = lambda: self.fail("Captured locked desktop")
        callback, args = pending.pop()
        callback(*args)
        self.assertIn("locked", self.messages[-1].lower())

    def test_capture_error_does_not_hide_settings_menu(self):
        def fail():
            raise ValueError("Screen Curtain is enabled")
        self.module.capture_snapshot = fail
        observed, pending = [], []
        self.plugin._open_menu = lambda *args: observed.append(args)
        with patch.object(wx, "CallAfter", side_effect=lambda function, *args: pending.append((function, args))):
            self.plugin.script_drishyaMenu(None)
        pending[0][0](*pending[0][1])
        self.assertIsNone(observed[0][0])
        self.assertIn("Screen Curtain", observed[0][3])

    def test_missing_model_prompts_without_starting_download(self):
        self.plugin._runtime_installed = lambda: False
        self.plugin._offer_download()
        self.assertIsNotNone(self.plugin.downloadDialog)
        self.assertIn("offline vision model", self.plugin.downloadDialog.message.lower())
        self.assertIn("951 MB", self.plugin.downloadDialog.message)
        self.assertFalse(self.plugin.setupController.busy)

    def test_offer_download_skipped_while_download_is_running(self):
        self.plugin._runtime_installed = lambda: False
        self.plugin.setupController.busy = True
        self.plugin._offer_download(force=True)
        self.assertIsNone(self.plugin.downloadDialog)

    def test_installed_model_does_not_prompt(self):
        self.plugin._runtime_installed = lambda: True
        self.plugin._offer_download()
        self.assertIsNone(self.plugin.downloadDialog)

    def test_later_is_remembered_but_description_can_request_setup(self):
        self.plugin._runtime_installed = lambda: False
        self.plugin._offer_download()
        self.plugin._download_answer(False)
        self.plugin._offer_download()
        self.assertIsNone(self.plugin.downloadDialog)
        self.plugin._offer_download(force=True)
        self.assertIsNotNone(self.plugin.downloadDialog)

    def test_lock_blocks_capture(self):
        self.locked = True
        self.module.capture_snapshot = lambda: self.fail("Captured locked desktop")
        self.plugin.script_drishyaMenu(None)
        self.assertIn("locked", self.messages[-1].lower())

    def test_termination_unregisters_and_cancels(self):
        self.assertEqual(len(self.action.handlers), 1)
        self.plugin.terminate()
        self.assertEqual(self.action.handlers, [])
        self.assertFalse(self.plugin.controller.alive)

    def test_lock_discards_cached_description(self):
        self.plugin.lastResult = object()
        with patch.object(wx, "CallAfter", side_effect=lambda callback: callback()):
            self.plugin._session_changed(isNowLocked=True)
        self.assertIsNone(self.plugin.lastResult)

    def test_closing_settings_keeps_download_running_in_background(self):
        with patch.object(self.plugin, "_show_dialog"):
            self.plugin._show_settings()
        self.plugin.setupController.busy = True
        self.plugin._setupPercent = 35
        self.plugin._close_settings()
        self.assertIsNone(self.plugin.settingsDialog)
        self.assertTrue(self.plugin.setupController.busy)
        self.assertIn("background", self.messages[-1].lower())

    def test_reopening_settings_during_download_restores_progress_and_focus(self):
        self.plugin.setupController.busy = True
        self.plugin._setupPercent = 42
        self.plugin._setupStatus = "Downloading offline model… 42%"
        with patch.object(self.plugin, "_show_dialog"):
            self.plugin._show_settings()
        dialog = self.plugin.settingsDialog
        self.assertTrue(dialog._setting_up)
        self.assertEqual(dialog.progress.GetValue(), 42)
        self.assertIn("42%", dialog.status.GetLabel())
        self.assertIn("Cancel", dialog.setupButton.GetLabel())
        self.assertFalse(dialog.saveButton.IsEnabled())

    def test_menu_stays_accessible_while_downloading_without_capturing(self):
        self.plugin.setupController.busy = True
        self.plugin._setupPercent = 50
        self.module.capture_snapshot = lambda: self.fail("Captured screen during download")
        observed, pending = [], []
        self.plugin._open_menu = lambda *args: observed.append(args)
        with patch.object(wx, "CallAfter", side_effect=lambda fn, *args: pending.append((fn, args))):
            self.plugin.script_drishyaMenu(None)
        self.assertEqual(len(pending), 1)
        pending[0][0](*pending[0][1])
        self.assertEqual(observed, [(None, None, None, None, True)])

    def test_cancelled_setup_replaces_closed_engine(self):
        previous = self.plugin.engine
        previous.close()
        with patch.object(self.plugin, "_show_dialog"):
            self.plugin._show_settings()
        self.plugin.setupController.busy = True
        self.plugin._setup(self.plugin.settingsDialog)
        self.assertFalse(self.plugin.setupController.busy)
        self.assertIsNot(self.plugin.engine, previous)
        self.assertFalse(self.plugin.engine._shutdown.is_set())
        self.assertIn("cancelled", self.messages[-1].lower())
