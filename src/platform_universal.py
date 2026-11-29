# region license
""" # License
Neoprisma Copyright (C) 2026 PrismaticDepths <prismaticdepths@gmail.com>

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>
""" 
# endregion
# region resource paths

import os, sys, logging
MACOS = sys.platform=="darwin" # Is user on MacOS?
WIN32 = sys.platform=="win32" # Is user on Windows?
logging.debug(f"MACOS: {MACOS}, WIN32: {WIN32}")

if getattr(sys, "frozen", False):
	EXEPATH = os.path.dirname(os.path.dirname(os.path.dirname(sys.executable))) if MACOS else os.path.dirname(sys.executable)
	BASE = sys._MEIPASS
else:
	EXEPATH = ""
	BASE = os.path.dirname(__file__)

SRC = os.path.join(BASE, "src")
if SRC not in sys.path: sys.path.insert(0, SRC)

# endregion

from utils import resource_path, notice, crash

if MACOS: # Hotpatch for SOMETHING (not sure what) (maybe pynput??)
	import objc, CoreFoundation
	objc.registerCFSignature("CFStringRef", b"^{__CFString=}", CoreFoundation.CFStringGetTypeID(), "NSString")

try: import version
except Exception: crash(headline="Missing version file! Please reinstall Neoprisma.")
else: __version__ = version.__version__

def exception_hook(exctype, value, tb):
	import traceback
	error_msg = "".join(traceback.format_exception(exctype, value, tb))
	crash(error_msg=error_msg)

sys.excepthook = exception_hook

# region imports

import pynput
import requests
import copy
import traceback
import time
from threading import Thread
from PyQt6.QtNetwork import QLocalServer
from PyQt6.QtGui import QAction, QIcon, QPixmap, QDesktopServices
from PyQt6.QtCore import QObject, pyqtSignal, QTimer, Qt, QEvent, QPoint, QThread, QUrl
from PyQt6.QtWidgets import (
	QApplication,
	QSystemTrayIcon,
	QFrame,
	QMenu, 
	QFileDialog, 
	QMessageBox, 
	QWidget, 
	QLabel,
	QCheckBox,
	QDoubleSpinBox,
	QPushButton,
	QVBoxLayout,
	QHBoxLayout,
	QMenuBar,
	QScrollArea,
	QToolTip,
)

if MACOS: # Grab macos-only utils
	from utils import (
		MACOS_fetch_keyboard_layout,
		MACOS_is_trusted_ListenEvent,
		MACOS_is_trusted_Accessibility,
	)

try: import playback, recorder
except Exception: crash("Failed to start Neoprisma!","Fatal error while importing components of the app in seperate Python modules/files.",exit_code=70)
import globalconfwizard
from globalconfwizard import CNVKeyset,CNVString,CNVType,CNVBoolean,CNVInteger,CNVFloat#,CNVPoint2D
from constants import *



# endregion
########################
# region extensions

if version.ext["scripting"]:
	import ext_scripting_macos
	logging.info(f"Added extension: {ext_scripting_macos.__file__}")
if version.ext["overlay"]:
	import ext.overlay_universal
	logging.info(f"Added extension: {ext.overlay_universal.__file__}")

# endregion
########################
# region config defaults

CN_CONFIGURATION_DEFAULTS = { # Configuration defaults & descriptions/categories
	"DOC":CNVString("NEOPRISMA CONFIGURATION DATA"),
	"VERSION":CNVInteger(2),
	"KEYBIND_TOGGLE_RECORD":CNVKeyset(set([59,98])),
	"KEYBIND_TOGGLE_AUTOCLICK":CNVKeyset(set([59,100])),
	"KEYBIND_TOGGLE_PLAYBACK":CNVKeyset(set([59,101])),
	"RELEASE_CHANNEL":CNVString("stable"),
	"SHOW_HOMESCREEN_ON_STARTUP":CNVBoolean(True,description="Toggles whether the homescreen window with all the options should appear when the app is opened",category="General"),
	"ABORT_PLAYBACK_ON_INPUT":CNVBoolean(False,description="Stops playback immediately upon any\nuser generated (authentic) keyboard input.",category="Playback"),
	"HIDE_APP_ICON":CNVBoolean(True,description="If no UI elements (like this settings window) are open,\nhides the app icon from the dock and excludes from the command-tab switcher. [MacOS only]",category="General"),
	"USE_MOUSE_WARPING":CNVBoolean(False,description="Move the mouse instantly without emitting mouse movement events.\nCan fix issues with some video games, may cause issues with others.",category="Playback"),
	"DELAY_BEFORE_PLAYBACK":CNVFloat(0,description="After playback is triggered, wait the specified number of seconds\nbefore actually starting playback.",smin=0,smax=60,category="Playback"),
	"COMPENSATE_AUTOCLICKER_DRIFT":CNVBoolean(True,description="Intelligently adjusts autoclicker delay to compensate for drift and overhead added by the OS.\nIncreases CPS, but also raises CPU usage.",category="Autoclicking"),
	#"LOCK_AUTOCLICK_TO_POINT":CNVBoolean(False,"Sets whether to autoclick at a specific point on-screen.",category="Autoclicking"),
	#"AUTOCLICK_TARGET":CNVPoint2D([0,0],description="Specifies where to click if Lock Autoclick To Point is enabled.",category="Autoclicking"),
	"HOOK_KEYPRESS_EVENTS":CNVBoolean(True,description="Allows userscripts to log keypresses and receive keypress data. Also uses more CPU.",category="Scripts"),
	"HOOK_MOUSE_EVENTS":CNVBoolean(True,description="Allows userscripts to l og mouse movement and clicks and receive mouse data. Also uses more CPU.",category="Scripts"),
	"LIMIT_PLAYBACK_LOOPS":CNVBoolean(False,description="Controls whether to apply a limit to the amount of times playback will loop.",category="Playback"),
	"MAX_PLAYBACK_LOOPS":CNVInteger(1,description="Sets the limit for how many times playback can loop.",category="Playback",smin=1,smax=1000000),

}

if WIN32:
	CN_CONFIGURATION_DEFAULTS["KEYBIND_TOGGLE_RECORD"] = CNVKeyset(set([91,219]))
	CN_CONFIGURATION_DEFAULTS["KEYBIND_TOGGLE_AUTOCLICK"] = CNVKeyset(set([91,220]))
	CN_CONFIGURATION_DEFAULTS["KEYBIND_TOGGLE_PLAYBACK"] = CNVKeyset(set([91,221]))

# endregion
########################
# region small helper functions & classes

def latest(): # fetch the latest release's version
	url = f"https://api.github.com/repos/prismaticdepths/neoprisma/releases/latest"
	try:
		resp = requests.get(url, timeout=5)
		resp.raise_for_status()
		data = resp.json()
		tag = data.get("tag_name")
		if tag:
			return tag
		return "0.0.0"
	except requests.RequestException:
		return "0.0.0"

def version_dif(inp): # calculate whether the current version is higher than the given one

	current = __version__.split(".")
	latest = inp.split(".")
	for i in range(3):
		if int(latest[i]) > int(current[i]): 
			return True, inp
		elif int(latest[i]) < int(current[i]):
			return False, inp
	return False, inp

def run_updater(): # curl and run the standard stable neoprisma installer
	if MACOS:
		import tempfile, os, subprocess
		command = f"#!/bin/zsh\ncurl -fsSL https://raw.githubusercontent.com/PrismaticDepths/neoprisma/stable/install.sh | $SHELL {'-s -- -i '+os.path.dirname(EXEPATH) if EXEPATH != '' else ''}; open -a neoprisma"
		with tempfile.NamedTemporaryFile(suffix=".command",delete=False,mode="w") as f:
			f.write(command)
			tmpath=f.name
		os.chmod(tmpath, 0o755) # Make the temporary file executable
		subprocess.Popen(["open", tmpath])

	elif WIN32:
		import tempfile, os, subprocess
		install_dir = os.path.dirname(EXEPATH) if EXEPATH != "" else os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")
		target_exe = os.path.join(install_dir, "neoprisma", "neoprisma.exe")
		ps_script = f"""$ErrorActionPreference = 'Continue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Start-Sleep -Seconds 1

$installDir = '{install_dir.replace("'", "''")}'
$targetExe = '{target_exe.replace("'", "''")}'

$remoteScript = Invoke-RestMethod -Uri 'https://raw.githubusercontent.com/PrismaticDepths/neoprisma/stable/install.ps1' -UseBasicParsing
& ([scriptblock]::Create($remoteScript)) -i $installDir

if (Test-Path -LiteralPath $targetExe) {{
	Set-Location $env:TEMP
	Start-Process -FilePath $targetExe -WorkingDirectory (Split-Path -LiteralPath $targetExe)
}}

Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
"""
		with tempfile.NamedTemporaryFile(suffix=".ps1", delete=False, mode="w", encoding="utf-8-sig") as f:
			f.write(ps_script)
			tmpath = f.name
		temp_dir = tempfile.gettempdir()
		subprocess.Popen(
			["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", tmpath],
			cwd=temp_dir,
			creationflags=subprocess.CREATE_NEW_CONSOLE
		)
	else:
		notice("Installer: Not implemented for target platform.")

class Emitter(QObject): error = pyqtSignal(str)
# endregion
########################

# region Main
class Main(QObject):

	def __init__(self):
		super().__init__()
		
		
		self.app = QApplication.instance() # In case there's an instance already, use it
		if self.app is None: self.app = QApplication(sys.argv) # Otherwise, make one

		self.app.setStyleSheet(MASTER_STYLESHEET)
		self.app.setQuitOnLastWindowClosed(False)

		
		if MACOS: # Check for permissions early so that the rest of the app can use them
			self.is_trusted_Accessibility = MACOS_is_trusted_Accessibility(); self.is_untrusted_Accessibility = not self.is_trusted_Accessibility
			self.is_trusted_ListenEvent = MACOS_is_trusted_ListenEvent(); self.is_untrusted_ListenEvent = not self.is_trusted_ListenEvent
		else: # If not on macos, just set everything to true
			self.is_trusted_Accessibility = True; self.is_untrusted_Accessibility = not self.is_trusted_Accessibility
			self.is_trusted_ListenEvent = True; self.is_untrusted_ListenEvent = not self.is_trusted_ListenEvent

		logging.debug(f"is_trusted_Accessibility: {self.is_trusted_Accessibility}\nis_trusted_ListenEvent: {self.is_trusted_ListenEvent}")
		
		logging.warning("Starting input devices!") # Start listeners and mouse simulator
		QTimer.singleShot(0,self.init_input_devices) # MacOS will sigkill the program out of security concerns if windows are opened before this

		privillege_notifications = []

		if MACOS: # Privillege notifications are only for MacOS, so completely ignore them elsewhere even though they'd be automatically true by default
			if self.is_untrusted_Accessibility: privillege_notifications.append(["Control your mouse & keyboard (<a href='x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility'>Accessibility</a>)"])
			if self.is_untrusted_ListenEvent: privillege_notifications.append(["Monitor keyboard input (<a href='x-apple.systempreferences:com.apple.preference.security?Privacy_ListenEvent'>Input Monitoring</a>)"])


		# Popups are blocking. 
		# It's convienent to have them at the top of the file, but it will throw an error since it blocks config initialization. 
		# So, I've just put them in this function. It's called right after config init.
		def startup_popups(): 
			if WIN32:
				notice( headline = "Windows support is WIP!", infotext = f"""Neoprisma is primarily for MacOS.<br>Beware that some features may be buggy or missing on Windows.<br>Please report any bugs to help improve support!!<br>TODO: Scripting, VK cross-compatibility, QOL<br>""")
			if MACOS and len(privillege_notifications) > 0:
				notice(
					headline = "Neoprisma is missing permissions!",
					infotext = f"""
					Neoprisma <u>requires</u> your permission to:<br>
					<br>
					{"<br>".join(f"{group[0]}" for group in privillege_notifications)}<br>
					<br>
					<i>*You can click the blue links to open their respective settings panels.</i><br>
					--- Please grant each of the above permissions, and then restart the app completely.""")

		
		if MACOS: # Try to force the "about" pane to appear on the left of the system menu bar
			try:
				import AppKit
				AppKit.NSApp.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
				self.app.setApplicationName("neoprisma")
				self.menu_bar = QMenuBar(None) 
				self.about_action = QAction("About Neoprisma", None)
				self.about_action.setMenuRole(QAction.MenuRole.AboutRole)
				self.about_action.triggered.connect(
					lambda: AppKit.NSApp.orderFrontStandardAboutPanel_(None)
				)
				self.dummy_menu = self.menu_bar.addMenu("App")
				self.dummy_menu.addAction(self.about_action)
			except Exception: pass

		self.arr = bytearray(b"<NEOPRISMA>\x02") # Load an empty recording
		self.compiled_arr:list[playback.EventPacket] = [] # This is also an empty recording

		self.state_recording = False
		self.state_playback = False
		self.state_autoclicker = False
		self.timestamp_multiplier = 1 # Playback speed modifier
		self.recording_hotkey = False
		self.hotkey_record_buffer = set()
		self.hotkey_lookup = {}
		self.hotkey_edit_label = "" 
		self.windows_open=0 # Updated whenever a window is opened/closed, used for the app icon hiding logic
		self.cps = (1/100) # Autoclicker target clicks per second, in (1/CPS). So, the default here is 100 clicks per second.
		self.keysdown = set() # For hotkey activation logic
		self.hotkeys = {
			"KEYBIND_TOGGLE_RECORD": set(),
			"KEYBIND_TOGGLE_PLAYBACK": set(),
			"KEYBIND_TOGGLE_AUTOCLICK": set()
		}

		# region configuration helper call 
		self.__helper_load_configurations__() # Load configurations
		# endregion

		self.rebuild_hotkey_lookup()

		startup_popups() # Show popups defined earlier

		self.update_available, self.latest_version = version_dif(latest())

		self.error_emitter = Emitter()
		self.error_emitter.error.connect(lambda msg: QMessageBox.critical(None,"neoprisma: an error occured",msg,QMessageBox.StandardButton.Ok))

		if version.ext["scripting"]: 
			self.script_ext=ext_scripting_macos.Runner() # TODO: Need to port scripting for cross-platform
		if version.ext["overlay"]:
			self.overlay_ext=ext.overlay_universal.Runner()

		# region tray icons setup

		# Load tray icons
		self.icon_static = QIcon(resource_path("assets/neoprisma-static.png"))
		self.icon_rec = QIcon(resource_path("assets/neoprisma-rec.png"))
		self.icon_play = QIcon(resource_path("assets/neoprisma-play.png"))
		self.icon_auto = QIcon(resource_path("assets/neoprisma-ac.png"))

		self.tray = QSystemTrayIcon()
		self.tray.setIcon(self.icon_static)
		self.tray.setVisible(True)
		self.tray.activated.connect(self.tray_activated)




		self.menu = QMenu() # Menu for when you click the tray icon
		self.filemenu = QMenu("File") # Submenu in the tray icon menu

		
		self.toggle_rec_widget = QAction("Toggle Recording") # Items for the tray menu
		self.toggle_rec_widget.triggered.connect(self.toggle_recording)
		self.toggle_play_widget = QAction("Toggle Playback")
		self.toggle_play_widget.triggered.connect(self.toggle_playback)
		self.toggle_auto_widget = QAction("Toggle Autoclicker")
		self.toggle_auto_widget.triggered.connect(self.toggle_autoclicker)
		self.load_widget = QAction("Load Recording")
		self.load_widget.triggered.connect(self.load)
		self.save_widget = QAction("Save Recording")
		self.save_widget.triggered.connect(self.save)
		if version.ext["scripting"]: self.script_execute_widget = QAction("Execute Script")
		if version.ext["scripting"]: self.script_execute_widget.triggered.connect(self.script_ext.load)
		self.conf_widget = QAction("Settings")
		self.conf_widget.triggered.connect(self.settingsw_popup)
		self.homepage_widget = QAction("Homescreen")
		self.homepage_widget.triggered.connect(self.homew_popup)
		if version.ext["scripting"]: self.scrextaction = QAction("Scripts")
		if version.ext["scripting"]: self.scrextaction.triggered.connect(self.scriptext_popup)
		self.quitaction = QAction("Quit")
		self.quitaction.triggered.connect(self.shutdown)
		m=[self.load_widget,self.save_widget]
		if version.ext["scripting"]: m.append(self.script_execute_widget)
		self.filemenu.addActions(m)
		self.menu.addMenu(self.filemenu)
		m=[self.toggle_rec_widget,self.toggle_play_widget,self.conf_widget]
		if version.ext["scripting"]: m.append(self.scrextaction)
		m.append(self.quitaction)
		self.menu.addActions(m)

		# endregion

		# region ui setup helper calls
		self.__helper_setup_settings__()
		self.__helper_setup_homepage__()
		# endregion
		

		if version.ext["scripting"]: self.script_ext.mainw.closeEvent = self.anyw_close
		if version.ext["scripting"]: self.script_ext.logw.closeEvent = self.anyw_close
		if version.ext["scripting"]: self.script_ext.logw_scroll.closeEvent = self.anyw_close
		if version.ext["scripting"]: self.script_ext.log_btn.released.connect(self.anyw_open)

		self.tray.setContextMenu(self.menu)

		self.ipc_server = QLocalServer(self)
		# Clean up leftover Unix socket file on macOS if a prior instance crashed
		QLocalServer.removeServer("neoprisma_single_instance_ipc")
		self.ipc_server.listen("neoprisma_single_instance_ipc")
		self.ipc_server.newConnection.connect(self.multiinstance_callback)

		self.auto_thread = None # Thread to be used by the autoclicker
		
		if MACOS: # Throw keyboard layout notice
			try:
				USER_KB_LAYOUT = MACOS_fetch_keyboard_layout()
				if USER_KB_LAYOUT.strip() != "U.S.": 
					logging.warning("Active keyboard layout is non-standard (not 'U.S.')")
					notice("Non-standard keyboard layout detected!","You are using a keyboard layout other than the default U.S. QWERTY layout.\n\nThis causes a mismatch between keycodes and the keys they represent. Some parts of this app may fail. (blame Apple)")
			except FileNotFoundError: pass

		if not self.conf_data["HIDE_APP_ICON"].real_value: self.anyw_open() # Open the app icon if HIDE_APP_ICON is disabled.
		
		if self.update_available: QTimer.singleShot(0,self.prompt_update) # Finally, open the update prompt if there's an update available.
		if self.conf_data["SHOW_HOMESCREEN_ON_STARTUP"].real_value: QTimer.singleShot(0,self.homew_popup)

	# region __init__ helpers

	def __helper_load_configurations__(self):
		self.conf_data=copy.deepcopy(CN_CONFIGURATION_DEFAULTS)
		if os.path.exists(os.path.expanduser("~/.neoprisma")):
			try:
				conf_data=globalconfwizard.unpack(os.path.expanduser("~/.neoprisma")) # Try unpacking the config
			except RuntimeError as e: # Handle cases where the file might be outdated and need migration
				if str(e).strip().startswith("NO_VERSION"):
					logging.warning("globalconfwizard returned 'NO_VERSION' (outdated configuration formatting)")

					conf_data=copy.deepcopy(CN_CONFIGURATION_DEFAULTS) # Since we don't have the real unpacked version, grab the default values

					with open(os.path.expanduser("~/.neoprisma"),"r") as cfile: # Legacy unpack function
						for line in cfile.readlines():
							key=line.split("%")[0].strip().upper()
							val=line.split("%")[1].strip()
							conf_data[key].set_value_from_packed(val)

					for key,value in conf_data.items(): # Inefficiently copy the values with the same mechanism normally used
						self.conf_data[key]=value
					globalconfwizard.pack(os.path.expanduser("~/.neoprisma"),self.conf_data) # Write the migrated configuration file

				elif str(e).strip().startswith("LOW_VERSION"):
					logging.warning("globalconfwizard returned 'LOW_VERSION' (outdated configuration formatting)")
					pass # migrate to updated version, if there were a new one now
			except Exception as e: # Handle exceptions not intentionally raised
				logging.critical("Uncaught exception while reading configuration")
				QMessageBox.warning(None,"Error","Your configuration file appears to be corrupted; please delete hidden file '~/.neoprisma' to reset configurations. Neoprisma will now crash.")
				raise # Exit "gracefully" and show crash details
			else: # part of the try catch logic, not an if-then-else statement
				for key,value in conf_data.items(): # If everything goes right, load the configurations
					self.conf_data[key]=value 
					self.conf_data[key].description=CN_CONFIGURATION_DEFAULTS[key].description
					self.conf_data[key].category=CN_CONFIGURATION_DEFAULTS[key].category
		else: # Generate new configurations if no file is found
			logging.warning("Configuration file not found; generating a new one")
			self.conf_data=copy.deepcopy(CN_CONFIGURATION_DEFAULTS)
			globalconfwizard.pack(os.path.expanduser("~/.neoprisma"),self.conf_data)

		for key in self.conf_data.keys():
			if key.startswith("KEYBIND"):
				self.hotkeys[key] = self.conf_data[key].get_value()

	def __helper_setup_settings__(self):
		self.settingsw = QWidget() # Settings window
		
		self.settingsw_layout = QVBoxLayout()
		self.settingsw.setLayout(self.settingsw_layout)
		self.settingsw.setWindowTitle("Settings")

		self.settingsw_scroll = QScrollArea()
		self.settingsw_scroll.setWidgetResizable(True)
		self.settingsw_scroll.setWidget(self.settingsw)
		self.settingsw_scroll.setBaseSize(300,500)
		self.settingsw_scroll.setWindowTitle("Settings")

		# Hotkey settings
		self.settingsw_label_hkheader = QLabel("Hotkeys",self.settingsw) 
		self.settingsw_label_hkheader.setStyleSheet("font-weight: bold; color: white;")
		self.settingsw_label_hkheader.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.settingsw_layout.addWidget(self.settingsw_label_hkheader)
		self.settingsw_label = QLabel("Hotkeys are disabled while this window is active.",self.settingsw)
		self.settingsw_label.setStyleSheet("color: gray;")
		self.settingsw_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.settingsw_layout.addWidget(self.settingsw_label)
		self.settingsw_layout.addSpacing(10)
		self.settingsw_hk_layout = QVBoxLayout()
		self.settingsw_hk_rec_layout = QHBoxLayout()
		self.settingsw_hk_rec = QPushButton("Edit RECORD hotkey",self.settingsw)
		self.settingsw_hk_rec_disp = QLabel(" + ".join([self.vk_to_name(i) for i in self.hotkeys["KEYBIND_TOGGLE_RECORD"]]))
		self.settingsw_hk_rec_disp.setAlignment(Qt.AlignmentFlag.AlignRight)
		self.settingsw_hk_rec_layout.addWidget(self.settingsw_hk_rec)
		self.settingsw_hk_rec_layout.addWidget(self.settingsw_hk_rec_disp)
		self.settingsw_hk_play_layout = QHBoxLayout()
		self.settingsw_hk_play = QPushButton("Edit PLAYBACK hotkey",self.settingsw)
		self.settingsw_hk_play_disp = QLabel(" + ".join([self.vk_to_name(i) for i in self.hotkeys["KEYBIND_TOGGLE_PLAYBACK"]]))
		self.settingsw_hk_play_disp.setAlignment(Qt.AlignmentFlag.AlignRight)
		self.settingsw_hk_play_layout.addWidget(self.settingsw_hk_play)
		self.settingsw_hk_play_layout.addWidget(self.settingsw_hk_play_disp)
		self.settingsw_hk_auto_layout = QHBoxLayout()
		self.settingsw_hk_auto = QPushButton("Edit AUTOCLICK hotkey",self.settingsw)
		self.settingsw_hk_auto_disp = QLabel(" + ".join([self.vk_to_name(i) for i in self.hotkeys["KEYBIND_TOGGLE_AUTOCLICK"]]))
		self.settingsw_hk_auto_disp.setAlignment(Qt.AlignmentFlag.AlignRight)
		self.settingsw_hk_auto_layout.addWidget(self.settingsw_hk_auto)
		self.settingsw_hk_auto_layout.addWidget(self.settingsw_hk_auto_disp)
		self.settingsw_hk_rec.setCursor(Qt.CursorShape.PointingHandCursor)
		self.settingsw_hk_play.setCursor(Qt.CursorShape.PointingHandCursor)
		self.settingsw_hk_auto.setCursor(Qt.CursorShape.PointingHandCursor)
		self.settingsw_hk_rec.clicked.connect(lambda: self.set_hk("KEYBIND_TOGGLE_RECORD"))
		self.settingsw_hk_play.clicked.connect(lambda: self.set_hk("KEYBIND_TOGGLE_PLAYBACK"))
		self.settingsw_hk_auto.clicked.connect(lambda: self.set_hk("KEYBIND_TOGGLE_AUTOCLICK"))
		self.settingsw_hk_layout.addLayout(self.settingsw_hk_rec_layout)
		self.settingsw_hk_layout.addLayout(self.settingsw_hk_play_layout)
		self.settingsw_hk_layout.addLayout(self.settingsw_hk_auto_layout)
		self.settingsw_hk_layout.setSpacing(2)
		self.settingsw_hk_layout.setContentsMargins(0, 0, 0, 0)
		self.settingsw_layout.addLayout(self.settingsw_hk_layout)

		# Speed adjust settings
		self.settingsw_layout.addSpacing(10)
		self.settingsw_label_speedheader = QLabel("Speed Adjust",self.settingsw)
		self.settingsw_label_speedheader.setStyleSheet("font-weight: bold; color: white;")
		self.settingsw_label_speedheader.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.settingsw_layout.addWidget(self.settingsw_label_speedheader)
		self.settingsw_layout.addSpacing(10)
		self.settingsw_speededit = QWidget()
		self.settingsw_speededit_layout = QHBoxLayout()
		self.settingsw_speededit.setLayout(self.settingsw_speededit_layout)
		self.settingsw_speededit_input = QDoubleSpinBox()
		self.settingsw_speededit_input.setRange(0.01,100)
		self.settingsw_speededit_input.setValue(1)
		self.settingsw_speededit_input.valueChanged.connect(self.upd_speed)
		self.settingsw_speededit_label = QLabel("Playback Speed Multiplier",self.settingsw_speededit)
		self.settingsw_speededit_layout.addWidget(self.settingsw_speededit_label)
		self.settingsw_speededit_layout.addWidget(self.settingsw_speededit_input,alignment=Qt.AlignmentFlag.AlignRight)
		self.settingsw_speededit_layout.setContentsMargins(0, 0, 0, 0)
		self.settingsw_cpsedit = QWidget()
		self.settingsw_cpsedit_layout = QHBoxLayout()
		self.settingsw_cpsedit.setLayout(self.settingsw_cpsedit_layout)
		self.settingsw_cpsedit_input = QDoubleSpinBox()
		self.settingsw_cpsedit_input.setRange(0.01,2200)
		self.settingsw_cpsedit_input.setValue(100)
		self.settingsw_cpsedit_input.valueChanged.connect(self.upd_cps)
		self.settingsw_cpsedit_label = QLabel("Autoclick Target Clicks/Second",self.settingsw_cpsedit)
		self.settingsw_cpsedit_layout.addWidget(self.settingsw_cpsedit_label)
		self.settingsw_cpsedit_layout.addWidget(self.settingsw_cpsedit_input,alignment=Qt.AlignmentFlag.AlignRight)
		self.settingsw_cpsedit_layout.setContentsMargins(0, 0, 0, 0)
		self.settingsw_layout.addWidget(self.settingsw_cpsedit)
		self.settingsw_layout.addWidget(self.settingsw_speededit)

		def add_conf_bool(key,value):
				tmp=QWidget()
				tmplayout=QHBoxLayout()
				tmp.setLayout(tmplayout)
				nice_label = key.strip().replace("_"," ").title()
				tmp1=QLabel(nice_label,tmp)
				tmp1.setAlignment(Qt.AlignmentFlag.AlignLeft)
				tmp2=QCheckBox()
				tmp2.setChecked(value.real_value)
				tmp2.checkStateChanged.connect(lambda t: self.conf_data[key].set_value(False if t==Qt.CheckState.Unchecked else True))
				tmplayout.addWidget(tmp1)
				if self.conf_data[key].description != "":
					tmp3 = QPushButton("?",tmp)
					tmp3.setObjectName("info-popup")
					tmp3.setFixedSize(16, 16)
					tmp3.setCursor(Qt.CursorShape.PointingHandCursor)
					def show_info():
						pos = tmp3.mapToGlobal(QPoint(0, -5))
						QToolTip.showText(pos, self.conf_data[key].description, tmp3)
					tmp3.clicked.connect(show_info)
					tmplayout.addWidget(tmp3,alignment=Qt.AlignmentFlag.AlignLeft)

				tmplayout.addWidget(tmp2,alignment=Qt.AlignmentFlag.AlignRight)
				tmplayout.setContentsMargins(0, 0, 0, 0)
				return tmp

		def add_conf_num(key,value):
				tmp=QWidget()
				tmplayout=QHBoxLayout()
				tmp.setLayout(tmplayout)
				nice_label = key.strip().replace("_"," ").title()
				tmp1=QLabel(nice_label,tmp)
				tmp1.setAlignment(Qt.AlignmentFlag.AlignLeft)
				tmp2=QDoubleSpinBox()
				tmp2.setMinimum(0)
				tmp2.setValue(value.real_value)
				tmp2.valueChanged.connect(lambda t: self.conf_data[key].set_value(int(t) if self.conf_data[key].name=="int" else float(t)))
				if self.conf_data[key].name=="int": tmp2.setSingleStep(1)
				if self.conf_data[key].smin: tmp2.setMinimum(self.conf_data[key].smin)
				if self.conf_data[key].smax: tmp2.setMaximum(self.conf_data[key].smax)
				tmplayout.addWidget(tmp1)
				if self.conf_data[key].description != "":
					tmp3 = QPushButton("?",tmp)
					tmp3.setObjectName("info-popup")
					tmp3.setFixedSize(16, 16)
					tmp3.setCursor(Qt.CursorShape.PointingHandCursor)
					def show_info():
						pos = tmp3.mapToGlobal(QPoint(0, -5))
						QToolTip.showText(pos, self.conf_data[key].description, tmp3)
					tmp3.clicked.connect(show_info)
					tmplayout.addWidget(tmp3,alignment=Qt.AlignmentFlag.AlignLeft)

				tmplayout.addWidget(tmp2,alignment=Qt.AlignmentFlag.AlignRight)
				tmplayout.setContentsMargins(0, 0, 0, 0)
				return tmp

		def add_conf_point(key,value):
			tmp=QWidget()
			tmplayout=QHBoxLayout()
			tmp.setLayout(tmplayout)
			nice_label = key.strip().replace("_"," ").title()
			tmp1=QLabel(nice_label,tmp)
			tmp1.setAlignment(Qt.AlignmentFlag.AlignLeft)
			tmp2=QDoubleSpinBox()
			tmp2.setMinimum(0)
			tmp2.setValue(value.real_value)
			tmp2.valueChanged.connect(lambda t: self.conf_data[key].set_value(int(t) if self.conf_data[key].name=="int" else float(t)))
			if self.conf_data[key].name=="int": tmp2.setSingleStep(1)
			if self.conf_data[key].smin: tmp2.setMinimum(self.conf_data[key].smin)
			if self.conf_data[key].smax: tmp2.setMaximum(self.conf_data[key].smax)
			tmplayout.addWidget(tmp1)
			if self.conf_data[key].dewscription != "":
				tmp3 = QPushButton("?",tmp)
				tmp3.setObjectName("info-popup")
				tmp3.setFixedSize(16, 16)
				tmp3.setCursor(Qt.CursorShape.PointingHandCursor)
				def show_info():
					pos = tmp3.mapToGlobal(QPoint(0, -5))
					QToolTip.showText(pos, self.conf_data[key].description, tmp3)
				tmp3.clicked.connect(show_info)
				tmplayout.addWidget(tmp3,alignment=Qt.AlignmentFlag.AlignLeft)

			tmplayout.addWidget(tmp2,alignment=Qt.AlignmentFlag.AlignRight)
			tmplayout.setContentsMargins(0, 0, 0, 0)
			return tmp
		
		headers = set()
		headers_dictionary = {}

		for key,value in self.conf_data.items():
			if value.name == "keyset": continue
			headers.add(value.category)
			if value.category not in headers_dictionary.keys():
				headers_dictionary[value.category] = []
			headers_dictionary[value.category].append(key)
		
		def add_header(cat):
			self.settingsw_layout.addSpacing(10)
			cat_label = QLabel(cat,self.settingsw)
			cat_label.setStyleSheet("font-weight: bold; color: white;")
			cat_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
			self.settingsw_layout.addWidget(cat_label)
			self.settingsw_layout.addSpacing(10)

			cat_layout = QVBoxLayout()
			cat_layout.setContentsMargins(0, 0, 0, 0)
			cat_layout.setSpacing(1)
			return cat_layout
		
		for cat in headers:
			cat_layout = add_header(cat)
			for key in headers_dictionary[cat]:
				value = self.conf_data[key]
				if key=="VERSION": continue
				if value.name == "bool":
					cat_layout.addWidget(add_conf_bool(key,value))
				if value.name in ["int","float"]:
					cat_layout.addWidget(add_conf_num(key,value))
			self.settingsw_layout.addLayout(cat_layout)

		self.settingsw_layout.setSpacing(4)
		self.settingsw_hk_layout.setContentsMargins(0, 0, 0, 0)
		self.settingsw_layout.addSpacing(15)

		self.settingsw_save = QPushButton("Save configurations",self.settingsw)
		self.settingsw_save.setCursor(Qt.CursorShape.PointingHandCursor)
		self.settingsw_save.clicked.connect(self.save_configurations)
		self.settingsw_layout.addWidget(self.settingsw_save)

		self.settingsw_layout.addSpacing(8)

		self.settingsw.closeEvent = self.anyw_close
		self.settingsw_scroll.closeEvent = self.anyw_close

	def __helper_setup_homepage__(self):

		self.homew = QWidget() # Home window
		
		self.homew_layout = QVBoxLayout()
		self.homew.setLayout(self.homew_layout)
		self.homew.setWindowTitle("neoprisma")
		self.homew.closeEvent = self.anyw_close

		self.homew_upper_layout = QHBoxLayout()

		self.homew_big_icon_label = QLabel()
		self.homew_icon_big = QPixmap(resource_path("assets/appicon Exports/appicon-macOS-Dark-1024x1024@1x.png")).scaled(100, 100, Qt.AspectRatioMode.KeepAspectRatio)
		self.homew_big_icon_label.setPixmap(self.homew_icon_big)
		self.homew_upper_layout.addWidget(self.homew_big_icon_label)
		self.homew_upper_layout.addSpacing(8)

		self.homew_right_layout = QVBoxLayout()
		self.homew_right_title = QLabel(f"<h3>Neoprisma</h3>")
		self.homew_right_descr = QLabel(f"Version {version.__version__} for {version.platform} ")#<i>Open-source automation utility for Windows & Mac</i>")
		#self.homew_right_thanks = QLabel("Authored by @PrismaticDepths, with help from @xybytz")
		self.homew_right_license = QLabel("<h5>Licensed under GNU GPL v3</h5>")#; see <a href='https://www.gnu.org/licenses/gpl-3.0.html'>gnu.org/licenses</a></h5>")
		#self.homew_right_thanks.setOpenExternalLinks(True)

		self.homew_right_layout.addWidget(self.homew_right_title)
		self.homew_right_layout.addWidget(self.homew_right_descr)
		#self.homew_right_layout.addWidget(self.homew_right_thanks)
		self.homew_right_layout.addWidget(self.homew_right_license)

		self.homew_upper_layout.addLayout(self.homew_right_layout)
		self.homew_layout.addLayout(self.homew_upper_layout)
		self.homew_layout.addWidget(QFrame(frameShape=QFrame.Shape.HLine))

		self.homew_lower_layout = QHBoxLayout()
		self.homew_lower_button_license = QPushButton("License \u2197\uFE0E")
		self.homew_lower_button_license.setToolTip("Opens link in external browser")
		self.homew_lower_button_license.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://www.gnu.org/licenses/gpl-3.0.html")))
		self.homew_lower_button_github = QPushButton("Github \u2197\uFE0E")
		self.homew_lower_button_github.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://github.com/PrismaticDepths/neoprisma")))
		self.homew_lower_button_github.setToolTip("Opens link in external browser")
		self.homew_lower_button_quit = QPushButton("Quit")
		self.homew_lower_button_quit.clicked.connect(self.shutdown)

		self.homew_lower_layout.addWidget(self.homew_lower_button_license)
		self.homew_lower_layout.addWidget(self.homew_lower_button_github)
		self.homew_lower_layout.addWidget(self.homew_lower_button_quit)

		self.homew_layout.addLayout(self.homew_lower_layout)

		self.homew_list_load = QPushButton("Load Recording"); self.homew_list_load.clicked.connect(self.load)
		self.homew_list_save = QPushButton("Save Recording"); self.homew_list_save.clicked.connect(self.save)
		if version.ext.get("scripting"): 
			self.homew_list_exec = QPushButton("Execute Script"); self.homew_list_exec.clicked.connect(self.script_ext.load)
		self.homew_list_tgr = QPushButton("Toggle Record"); self.homew_list_tgr.clicked.connect(self.toggle_recording)
		self.homew_list_tgp = QPushButton("Toggle Playback"); self.homew_list_tgp.clicked.connect(self.toggle_playback)
		self.homew_list_settings = QPushButton("Settings"); self.homew_list_settings.clicked.connect(self.settingsw_popup)
		if version.ext.get("scripting"): 
			self.homew_list_scr = QPushButton("Scripts"); self.homew_list_scr.clicked.connect(self.scriptext_popup)
		self.homew_list_quit = QPushButton("Close this window"); self.homew_list_quit.clicked.connect(self.homew.close)

		self.homew_layout.addWidget(self.homew_list_load)
		self.homew_layout.addWidget(self.homew_list_save)
		if version.ext.get("scripting"): self.homew_layout.addWidget(self.homew_list_exec)
		self.homew_layout.addWidget(self.homew_list_tgr)
		self.homew_layout.addWidget(self.homew_list_tgp)
		self.homew_layout.addWidget(self.homew_list_settings)
		if version.ext.get("scripting"): self.homew_layout.addWidget(self.homew_list_scr)
		self.homew_layout.addWidget(self.homew_list_quit)
		

	# endregion

	# region misc. functions

	def tray_activated(self, reason):

		if WIN32 and reason == QSystemTrayIcon.ActivationReason.Trigger:
			self.homew_popup()

	def shutdown(self):
		logging.info("Quitting...")
		self.app.quit()

	def rebuild_hotkey_lookup(self):
		self.hotkey_lookup.clear()
		self.hotkey_lookup[frozenset(self.hotkeys["KEYBIND_TOGGLE_RECORD"])] = self.toggle_recording
		self.hotkey_lookup[frozenset(self.hotkeys["KEYBIND_TOGGLE_PLAYBACK"])] = self.toggle_playback
		self.hotkey_lookup[frozenset(self.hotkeys["KEYBIND_TOGGLE_AUTOCLICK"])] = self.toggle_autoclicker

	def prompt_update(self):

		#QMessageBox.information(None,"Update available!",f"A new version of Neoprisma is available.\n\nYou currently have version {__version__}, and a newer version {self.latest_version} is now available for download.\n\nVisit the project's GitHub repository for more information.",QMessageBox.StandardButton.Ok)
		win=QWidget()

		win.setWindowTitle(f"Installer ({__version__} -> {self.latest_version})")
		winl = QVBoxLayout()
		footl = QHBoxLayout()
		win.setLayout(winl)
		
		header_label = QLabel(f"A new version of Neoprisma is available!\n")
		version_label = QLabel(f"Currently installed: {__version__}\nLatest version: {self.latest_version}")
		footer_label = QLabel(f"<a href='https://github.com/PrismaticDepths/neoprisma/releases/tag/{self.latest_version}'>View Release</a>  ❖  <a href='https://github.com/PrismaticDepths/neoprisma/compare/{__version__}...{self.latest_version}'>Full Changelog</a>")
		footer_label.setOpenExternalLinks(True)
		header_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
		version_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
		footer_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
		dismiss_button = QPushButton("Dismiss")
		update_button = QPushButton("Update")
		winl.addWidget(header_label)
		winl.addWidget(version_label)
		winl.addWidget(footer_label)
		dismiss_button.setCursor(Qt.CursorShape.PointingHandCursor)
		update_button.setCursor(Qt.CursorShape.PointingHandCursor)
		footl.addWidget(update_button)
		footl.addWidget(dismiss_button)
		winl.addLayout(footl)

		def close_window():
			win.close()
			win.destroy()
		def update():
			win.close()
			win.destroy()
			run_updater()
			self.shutdown()

		dismiss_button.clicked.connect(close_window)
		update_button.clicked.connect(update)

		win.closeEvent = self.anyw_close

		

		self.anyw_open()
		win.show()
		win.activateWindow()
		win.raise_()

	def settingsw_popup(self):
		if not self.settingsw.isVisible(): self.anyw_open()
		self.settingsw_scroll.show()
		self.settingsw.show()
		self.settingsw.activateWindow()
		self.settingsw.raise_()
		self.settingsw_scroll.raise_()

	def homew_popup(self):
		if not self.homew.isVisible(): self.anyw_open()
		self.homew.show()
		self.homew.activateWindow()
		self.homew.raise_()

	def scriptext_popup(self):
		if not self.script_ext.mainw.isVisible(): self.anyw_open()
		self.script_ext.mainw.show()
		self.script_ext.mainw.raise_()

	def anyw_open(self):

		
		if sys.platform == "darwin": # Show app icon on MacOS
			import AppKit
			AppKit.NSApp.setActivationPolicy_(AppKit.NSApplicationActivationPolicyRegular)
		self.windows_open+=1

	def anyw_close(self, event:QEvent):
		
		self.windows_open-=1
		if not self.conf_data["HIDE_APP_ICON"].real_value:
			event.accept()
			return
		else:
			if self.windows_open<=0:
				if sys.platform == "darwin": # Hide app icon on MacOS
					import AppKit
					AppKit.NSApp.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
			event.accept()

	def upd_speed(self,x): # Update playback speed multiplier
		if x == 0: return
		self.timestamp_multiplier=1/x

	def upd_cps(self,x): # Update target clicks/second
		if x == 0: return
		self.cps = (1/x)

	def save_configurations(self):
		globalconfwizard.pack(os.path.expanduser("~/.neoprisma"),self.conf_data)

	def set_hk(self,hk):
		if self.recording_hotkey and self.hotkey_edit_label != hk: return
		self.recording_hotkey = not self.recording_hotkey
		if self.recording_hotkey:
			self.hotkey_record_buffer = set()
			self.hotkey_edit_label = hk
			if hk == "KEYBIND_TOGGLE_RECORD":
				self.settingsw_hk_rec.setText("[Click to stop listening...]")
				self.settingsw_hk_rec_disp.setText("")
			elif hk == "KEYBIND_TOGGLE_PLAYBACK":
				self.settingsw_hk_play.setText("[Click to stop listening...]")
				self.settingsw_hk_play_disp.setText("")
			elif hk == "KEYBIND_TOGGLE_AUTOCLICK":
				self.settingsw_hk_auto.setText("[Click to stop listening...]")
				self.settingsw_hk_auto_disp.setText("")
		else:
			if hk == "KEYBIND_TOGGLE_RECORD":
				self.settingsw_hk_rec.setText("Edit RECORD hotkey")
			elif hk == "KEYBIND_TOGGLE_PLAYBACK":
				self.settingsw_hk_play.setText("Edit PLAYBACK hotkey")
			elif hk == "KEYBIND_TOGGLE_AUTOCLICK":
				self.settingsw_hk_auto.setText("Edit AUTOCLICK hotkey")
			if len(self.hotkey_record_buffer) > 0:
				self.hotkeys[hk] = copy.deepcopy(self.hotkey_record_buffer)
				self.rebuild_hotkey_lookup()
				if hk == "KEYBIND_TOGGLE_RECORD": self.recorder.update_hk(self.hotkeys[hk])
				if hk.startswith("KEYBIND"): 
					self.conf_data[hk].set_value(self.hotkeys[hk])

	def vk_to_name(self,vk): # Helper to convert a virtual key code to a character name so it can be displayed
		try:
			key_obj = pynput.keyboard.KeyCode.from_vk(vk)
			if MACOS:
				if vk == 49: return MACOS_VK_MAP[vk]
				if key_obj in pynput.keyboard.Key:
					return pynput.keyboard.Key(key_obj).name
				else:	
					return MACOS_VK_MAP[vk]
			elif WIN32:
				if vk == 91: return 'win'
				for special_key in pynput.keyboard.Key:
					if hasattr(special_key.value, 'vk') and special_key.value.vk == vk:
						return special_key.name
				if hasattr(key_obj, 'char') and key_obj.char: 
					return key_obj.char
				import ctypes
				char_code = ctypes.windll.user32.MapVirtualKeyW(vk, 2)
				if char_code > 0:
					return chr(char_code)
				raise RuntimeError # Trigger the catch; not really much of an actual error
		except Exception:
			logging.warning(f"Could not map vk {vk}")
			return f"⍰<{vk}>"

	def multiinstance_callback(self):
		socket = self.ipc_server.nextPendingConnection()
		if socket:
			if socket.waitForReadyRead(250):
				data = bytes(socket.readAll())
				if data == b"SHOW_HOMEPAGE":
					self.homew_popup()
			socket.write(b"OK")
			socket.flush()
			socket.waitForBytesWritten(200)
			socket.disconnectFromServer()
	# endregion
	# region input handlers

	def listener_hotkeysv2_handlekeypress(self,key:pynput.keyboard.Key|pynput.keyboard.KeyCode,injected=False): # this is a very long name
		# Injected: Whether the event is authentic or software generated. We can detect our own key events with this. Pynput 1.8.0+
		try:
			if (injected==True) or (key is None): return False

			vk = key.vk if isinstance(key,pynput.keyboard.KeyCode) else key.value.vk
			self.keysdown.add(vk)

			if self.state_playback and self.conf_data["ABORT_PLAYBACK_ON_INPUT"].real_value: 
				self.toggle_playback()
				return False

			if self.recording_hotkey and len(self.hotkey_record_buffer) < MAX_HOTKEY_LEN:
				self.hotkey_record_buffer.add(vk)
				text = " + ".join([self.vk_to_name(i) for i in self.hotkey_record_buffer])
				if self.hotkey_edit_label == "KEYBIND_TOGGLE_RECORD":
					self.settingsw_hk_rec_disp.setText(text)
				elif self.hotkey_edit_label == "KEYBIND_TOGGLE_PLAYBACK":
					self.settingsw_hk_play_disp.setText(text)
				elif self.hotkey_edit_label == "KEYBIND_TOGGLE_AUTOCLICK":
					self.settingsw_hk_auto_disp.setText(text)
				return False
			
			if (len(self.keysdown) > MAX_HOTKEY_LEN) or (self.settingsw.isActiveWindow()): return False

			trigger = self.hotkey_lookup.get(frozenset(self.keysdown))
			if trigger: 
				trigger()
				return True
			if self.conf_data["HOOK_KEYPRESS_EVENTS"].real_value and version.ext["scripting"]: self.script_ext.kit._signal_keystatus(vk,True)

		except Exception:
			self.error_emitter.error.emit(traceback.format_exc())

	def listener_hotkeysv2_handlekeyrelease(self,key:pynput.keyboard.Key|pynput.keyboard.KeyCode,injected=False): # this is a very long name too
		if injected==True: return
		vk = key.vk if isinstance(key,pynput.keyboard.KeyCode) else key.value.vk
		self.keysdown.discard(vk)
		if self.conf_data["HOOK_KEYPRESS_EVENTS"].real_value and version.ext["scripting"]: 
			self.script_ext.kit._signal_keystatus(vk,False)

	def init_input_devices(self): # Start listeners, recorder singleton, and mouse simulator
		try:
			self.keyboard_listener = pynput.keyboard.Listener(
				on_press=self.master_on_press,
				on_release=self.master_on_release,
				suppress=False,
			)
			self.mouse_listener = pynput.mouse.Listener(
				on_move=self.master_on_move,
				on_click=self.master_on_click,
				on_scroll=self.master_on_scroll,
			)
			self.recorder=recorder.OneShotRecorder()
			
			self.m_simulator = pynput.mouse.Controller()
			
			self.keyboard_listener.start()
			self.keyboard_listener.wait()
			self.mouse_listener.start()
			self.mouse_listener.wait()
		except Exception:
			self.anyw_open()
			crash(headline="An error occured while initializing recording/playback infastructure.",detail="Could not initialize input devices.")

	def master_on_press(self,key:pynput.keyboard.Key|pynput.keyboard.KeyCode,injected=False):
		t=time.perf_counter_ns()-self.recorder.starting_time # The single most important thing is that recordings get accurate timing. Hence we do this first, EVERY TIME, even if the recorder is not active.
		if injected==True or self.is_untrusted_ListenEvent: return # Everything can be skipped if it's injected to begin with.
		triggered_hotkey = self.listener_hotkeysv2_handlekeypress(key,injected)
		if triggered_hotkey: return # This will prevent a hotkey activation from getting logged into the recorder
		if self.recorder.running: self.recorder.captured_key_press(key,t,injected)

	def master_on_release(self,key:pynput.keyboard.Key|pynput.keyboard.KeyCode,injected=False):
		t=time.perf_counter_ns()-self.recorder.starting_time # Same as before.
		if injected==True or self.is_untrusted_ListenEvent: return # Everything can be skipped if it's injected to begin with.
		self.listener_hotkeysv2_handlekeyrelease(key,injected)
		if self.recorder.running:  self.recorder.captured_key_release(key,t,injected)

	def master_on_move(self,x,y,injected=False):
		t=time.perf_counter_ns()-self.recorder.starting_time # Same as before.
		if injected==True or self.is_untrusted_Accessibility: return # Everything can be skipped if it's injected to begin with.
		if self.recorder.running: self.recorder.captured_mouse_move(x,y,t)
		if self.conf_data["HOOK_MOUSE_EVENTS"].real_value and version.ext["scripting"]: self.script_ext.kit._signal_mousemovement(x,y)

	def master_on_click(self,x,y,button,pressed,injected=False):
		t=time.perf_counter_ns()-self.recorder.starting_time # Same as before.
		if injected==True  or self.is_untrusted_Accessibility: return # Everything can be skipped if it's injected to begin with.
		if self.recorder.running: self.recorder.captured_mouse_click(x,y,button,pressed,t)
		if self.conf_data["HOOK_MOUSE_EVENTS"].real_value and version.ext["scripting"]: self.script_ext.kit._signal_mousestatus(button,pressed,x,y)

	def master_on_scroll(self,x,y,dx,dy,injected=False):
		t=time.perf_counter_ns()-self.recorder.starting_time # Same as before.
		if injected==True or self.is_untrusted_Accessibility: return # Everything can be skipped if it's injected to begin with.
		if self.recorder.running: self.recorder.captured_mouse_scroll(x,y,dx,dy,t)
		if self.conf_data["HOOK_MOUSE_EVENTS"].real_value and version.ext["scripting"]: self.script_ext.kit._signal_mousescroll(x,y,dx,dy)

	# endregion
	# region state toggles
		
	def toggle_recording(self): # Callback for when the record hotkey is triggered
		try:
			if self.state_playback or self.state_autoclicker: return
			if self.state_recording:
				self.recorder.stop()
			self.arr = copy.deepcopy(self.recorder.buffer)
			if self.state_recording:
				self.tray.setIcon(self.icon_static)
				self.state_recording = False
			else: 
				self.state_recording = True
				self.recorder.start()
				self.tray.setIcon(self.icon_rec)
		except Exception:
			self.error_emitter.error.emit(traceback.format_exc())

	def toggle_playback(self): # Callback for when the playback hotkey is triggered
		try:
			if self.state_recording or self.state_autoclicker: return
			if self.state_playback:
				self.tray.setIcon(self.icon_static)
				playback.abortPlayback()
				self.state_playback = False
			else:
				self.tray.setIcon(self.icon_play)
				self.state_playback = True
				playback.resetAbortPlayback()
				def inner():
					try:
						self.compiled_arr = playback.CompileEventArray(self.arr)[0]
						if len(self.compiled_arr) == 0: 
							self.tray.setIcon(self.icon_static)
							playback.abortPlayback()
							self.state_playback = False
							return
					except RuntimeError as e:
						self.error_emitter.error.emit(str(e))
						self.tray.setIcon(self.icon_static)
						playback.abortPlayback()
						self.state_playback = False
					except Exception as e:
						self.error_emitter.error.emit(traceback.format_exc())
						self.tray.setIcon(self.icon_static)
						playback.abortPlayback()
						self.state_playback = False
					time.sleep(self.conf_data["DELAY_BEFORE_PLAYBACK"].real_value)
					if not self.state_playback: return
					count = 0
					while self.state_playback:
						try:
							#print(self.compiled_arr)
							if (count >= self.conf_data["MAX_PLAYBACK_LOOPS"].real_value) and self.conf_data["LIMIT_PLAYBACK_LOOPS"].real_value:
								self.tray.setIcon(self.icon_static)
								self.state_playback = False
								break
							playback.PlayEventList(self.compiled_arr,self.timestamp_multiplier,self.conf_data["USE_MOUSE_WARPING"].real_value)
							count+=1
						except Exception as e:
							self.error_emitter.error.emit(traceback.format_exc())
							self.tray.setIcon(self.icon_static)
							playback.abortPlayback()
							self.state_playback = False
							break
				t = Thread(target=inner)
				t.start()
		except Exception:
			self.error_emitter.error.emit(traceback.format_exc())

	def toggle_autoclicker(self): # Callback for when the autoclick hotkey is triggered
		try:
			if self.state_recording or self.state_playback: return
			if self.state_autoclicker:
				self.tray.setIcon(self.icon_static)
				self.state_autoclicker = False
			else:
				self.tray.setIcon(self.icon_auto)
				self.state_autoclicker = True
				self.auto_thread = Thread(target=self._INNER_toggle_autoclicker_intelligent if self.conf_data["COMPENSATE_AUTOCLICKER_DRIFT"].real_value else self._INNER_toggle_autoclicker_simple )
				self.auto_thread.start()
				
		except Exception:
			self.error_emitter.error.emit(traceback.format_exc())

	# endregion
	# region autoclicker functions
	
	def _INNER_toggle_autoclicker_simple(self): # Simple autoclick logic
		while self.state_autoclicker:
			playback.mouseButtonStatus(1,True)
			time.sleep(0)
			playback.mouseButtonStatus(1,False)
			time.sleep(self.cps)

	def _INNER_toggle_autoclicker_intelligent(self): # Intelligent autoclick logic that adjusts the delay it waits for to achieve the target (because intended delay != actual delay)
		
		passed_target = False
		added_delay = 0
		total = 0
		counter = 0
		multiplier=1

		t=time.time()
		while self.state_autoclicker:
			counter+=1
			last_timestamp = time.time()
			playback.mouseButtonStatus(1,True)
			time.sleep(0)
			playback.mouseButtonStatus(1,False)
			time.sleep(max(0,(self.cps)*multiplier))
			t=time.time()
			total+=(t-last_timestamp)
			#added_delay = min(0,(self.cps*multiplier)-(t-last_timestamp))
			if total/counter > self.cps: 
				multiplier-=0.001
				if not passed_target: passed_target = True
			elif (total/counter)+0.001 < self.cps:
				multiplier+=0.001
				if not passed_target: multiplier+=0.999
			#print("New added delay:",added_delay,"Resulting delay:",self.cps+added_delay,"Average actual delay:",total/counter,"mult:",multiplier)

	# endregion
	# region save/load funcs

	def load(self): # Load a recording

		try:
			file, _ = QFileDialog.getOpenFileName(None,"Select a recording to load","",filter="Recordings (*.neop);;All Files (*)")
			if file == "": return
			else:
				with open(file,"rb") as fstream:
					dat = bytearray(fstream.read())
					try:
						playback.CompileEventArray(dat)
					except RuntimeError as e:
						self.error_emitter.error.emit(str(e))
					else: 
						self.arr = bytearray(dat)
					   
		except Exception:
			self.error_emitter.error.emit(traceback.format_exc())

	def save(self): # Save a recording

		try:
			file, _ = QFileDialog.getSaveFileName(None,"Select a location to save your recording","",filter="Recordings (*.neop)")
			if file == "": return
			else:
				with open(file,"wb") as fstream:
					fstream.write(self.arr)
		except Exception:
			self.error_emitter.error.emit(traceback.format_exc())

	# endregion
# endregion

try:
	m = Main()
except Exception:
	crash(headline="Failed to start Neoprisma!",detail="Uncaught exception in `Main` class initialization.",exit_code=70)

sys.exit(m.app.exec()) # Start the app.