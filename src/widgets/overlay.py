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

import os, sys
if getattr(sys, "frozen", False):
	EXEPATH = os.path.dirname(os.path.dirname(os.path.dirname(sys.executable)))
	BASE = sys._MEIPASS
else:  
	EXEPATH = ""
	BASE = os.path.dirname(__file__)

SRC = os.path.join(BASE, "src")
if SRC not in sys.path:
	sys.path.insert(0, SRC)

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QWidget

class OverlayWidget(QWidget):

	def __init__(self,ax,ay,aw,ah):
		super().__init__(
			parent=None,
			flags=Qt.WindowType.FramelessWindowHint | 
			Qt.WindowType.WindowStaysOnTopHint |
			Qt.WindowType.WindowTransparentForInput |
			Qt.WindowType.BypassGraphicsProxyWidget
		)

		self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
		self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

		self.setGeometry(ax,ay,aw,ah)