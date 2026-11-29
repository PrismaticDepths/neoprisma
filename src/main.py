"""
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

import os, sys, logging

if getattr(sys, "frozen", False):
	BASE = sys._MEIPASS
else:
	BASE = os.path.dirname(__file__)
SRC = os.path.join(BASE, "src")
if SRC not in sys.path:
	sys.path.insert(0, SRC)

from upstreampatches import pynput_313
pynput_313()

def crash(headline="Neoprisma encountered an error and has to crash.",detail="Entrypoint hook triggered.",error_msg="",infotext="",exit_code=1):
	from PyQt6.QtWidgets import (
		QApplication,
		QMessageBox
	)
	import traceback,time,platform
	app = QApplication.instance()
	if app is None: app = QApplication(sys.argv)
	box = QMessageBox()
	box.setIcon(QMessageBox.Icon.Critical)
	box.setText(headline)
	if infotext == "": 
		box.setInformativeText(f"Please report this issue to the developers!\n\nYou can press \"Show Details...\" to see the full crash report. Include the entire crash log if you file a bug report.\nPressing \"Abort\" or closing the crash dialog will terminate this process.")
	else: box.setInformativeText(infotext)
	box.setDetailedText(f"""--- Crash Summary ---
Report generated in file: `{__name__}`
Crash headline: {headline}
Shorthand crash detail: {detail}
Neoprisma version: Not available
Time of crash: {time.asctime(time.localtime())}
Platform: {platform.platform()}
Exit code: {exit_code}
--- Traceback ---
{error_msg if error_msg != "" else traceback.format_exc()}""")
	box.addButton(QMessageBox.StandardButton.Abort)
	box.setStyleSheet("""QWidget {
		background-color: #303030;
		color: #DEDEDE;
		font-size: 13px;
	}

	QPushButton {
		background-color: #535353;
		border: 0px solid #000000;
		border-radius: 6px;
		padding: 4px 8px;
		color: #E0E0E0;
	}

	QPushButton:hover {
		background-color: #404046;
		border: 1px solid #444444;
		color: #FFFFFF;
	}
	QLineEdit, QTextEdit, QPlainTextEdit {
		background-color: #1A1A1A;
		font-family: 'Courier New', monospace;
		font-size: 10pt;
		border: 1px solid #2A2A2A;
		border-radius: 1px;
		text-align: left;
		padding: 5px;
		color: #FFFFFF;
	}""")
	box.setWindowTitle("Neoprisma Crash Info")
	print(error_msg if error_msg != "" else traceback.format_exc())
	box.exec()
	sys.exit(exit_code)
	
def exception_hook(exctype, value, tb):
	import traceback
	error_msg = "".join(traceback.format_exception(exctype, value, tb))
	crash(error_msg=error_msg)
sys.excepthook = exception_hook

try:
	if sys.platform == "win32":
		from PyQt6.QtNetwork import QLocalSocket, QLocalServer
		from PyQt6.QtCore import QSharedMemory

		shared_mem = QSharedMemory("neoprisma_single_instance_ipc")
		if not shared_mem.create(1):
			probe = QLocalSocket()
			probe.connectToServer("neoprisma_single_instance_ipc")
			if probe.waitForConnected(500):
				probe.write(b"SHOW_HOMEPAGE")
				probe.flush()
				probe.waitForBytesWritten(500)
				probe.waitForReadyRead(500)  # Keep alive until server reads it
			sys.exit(0)
except Exception:
	pass

try: # initialize loggging
	if sys.stdout.isatty():
		logging.basicConfig(
			stream=sys.stdout,
			level=logging.DEBUG,
			format="[%(asctime)s] %(levelname)s : %(message)s",
			datefmt='%H:%M:%S',
			force=True
		)
		print("""
		☀︎ Neoprisma Copyright (C) 2026 PrismaticDepths <\x1b[94m\x1b]8;;mailto://prismaticdepths@gmail.com\x1b\\prismaticdepths@gmail.com\x1b]8;;\x1b\\\x1b[0m>
		☀︎ Licensed under GNU GPL v3; see \x1b[94m\x1b]8;;https://www.gnu.org/licenses\x1b\\gnu.org/licenses\x1b]8;;\x1b\\\x1b[0m
		☀︎ Project Homepage: \x1b[94m\x1b]8;;https://github.com/PrismaticDepths/neoprisma\x1b\\github.com/PrismaticDepths/neoprisma\x1b]8;;\x1b\\\x1b[0m
		""") # note the tabs & newlines above!! don't remove
	else:
		raise Exception

except Exception:
		if sys.platform == "darwin":
			logs = os.path.expanduser("~/Library/logs")
		elif sys.platform == "win32":
			logs = os.path.join(os.environ.get("LOCALAPPDATA"), "neoprisma")
		else:
			logs = os.path.expanduser("~/.config/neoprisma/logs") # fallback
		os.makedirs(logs, exist_ok=True)
		logging.basicConfig(
			filename=os.path.join(logs,"neoprisma.log"),
			filemode='w',  # 'w' overwrites the file; 'a' appends (default)
			level=logging.DEBUG,
			format='[%(asctime)s] %(levelname)s : %(message)s',
			datefmt='%H:%M:%S',
			force=True
		)


SUPPORTED_PLATFORMS = ["darwin","win32"]
if sys.platform.lower().strip() not in SUPPORTED_PLATFORMS: 
	logging.critical(f"Unsupported platform! Expected {SUPPORTED_PLATFORMS}; got {sys.platform.lower().strip()}")
	crash("Unsupported platform!","No support for user's platform.","--Intentional--","Neoprisma does not support your operating system/platform.\n\nYou can help expand Neoprisma's support by contributing code for your platform.",0)


if sys.platform == "darwin":
	import platform_universal
elif sys.platform == "win32":
	import platform_universal