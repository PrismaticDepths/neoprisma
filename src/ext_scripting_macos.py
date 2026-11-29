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

from typing import Any
import os, sys,time, uuid, enum,math,functools, logging, threading

if getattr(sys, "frozen", False):
	EXEPATH = os.path.dirname(os.path.dirname(os.path.dirname(sys.executable)))
	BASE = sys._MEIPASS
else:  
	EXEPATH = ""
	BASE = os.path.dirname(__file__)

SRC = os.path.join(BASE, "src")
if SRC not in sys.path:
	sys.path.insert(0, SRC)

import playback

try:
	from lupa import lua54 as lupa
except ModuleNotFoundError or ImportError:
	raise ImportError("`lupa` or `lupa.lua54` library was not found in the runtime. You may be running a development build of Neoprisma; see the project's homepage for download information. [ https://github.com/PrismaticDepths/neoprisma ]")

from pathlib import Path
from PyQt6.QtGui import QAction,QIcon
from PyQt6.QtCore import QObject,pyqtSignal, QTimer, Qt, QThreadPool,QThread
from PyQt6.QtWidgets import (
	QApplication,
	QSystemTrayIcon,
	QMenu, 
	QFileDialog, 
	QMessageBox, 
	QWidget, 
	QLabel,
	QDial,
	QCheckBox,
	QComboBox,
	QTextEdit,
	QDoubleSpinBox,
	QSlider,
	QPushButton,
	QVBoxLayout,
	QHBoxLayout,
	QScrollArea,
	QMenuBar,
	QListWidget,
	QListWidgetItem,
)

from constants import *
MAX_CONCURRENT_CALLBACKS = 8

class ScriptStatusEnums(enum.Enum):

	RUNNING = 0
	SLEEPING = 1
	INTERRUPTED = 2

STATUSENUM_TO_STR = {ScriptStatusEnums.RUNNING:"running",ScriptStatusEnums.SLEEPING:"sleeping",ScriptStatusEnums.INTERRUPTED:"interrupted"}

class LuaSignal:
	def __init__(self,terminationhelper):
		self._handlers = {}
		terminationhelper.single_script.connect(self.terminate_single_script)
		terminationhelper.all_scripts.connect(self.terminate_all_scripts)

	def terminate_single_script(self, script):
		with script.lua_lock:
			if script in self._handlers:
				del self._handlers[script]

	def terminate_all_scripts(self):
		for script in list(self._handlers.keys()):
			with script.lua_lock:
				self._handlers.pop(script, None)

	def connect(self, func, script):
		if not callable(func):
			raise TypeError("connect() requires a function.")
	
		print("connect: got script ", script)
		script.num_hooks += 1

		if script not in self._handlers: self._handlers[script] = []
		self._handlers[script].append(func)
		# Using a safer way to disconnect in case the handler was already removed
		return {"Disconnect": lambda: self._handlers[script].remove(func) if func in self._handlers[script] else None}

	def fire(self, *args):
		for script,handler in list(self._handlers.items()):
			if script.terminate:
				continue
			for func in handler:
				if not script.concurrency_semaphore.acquire(blocking=False):
					script.warn_func('Too many callbacks, dropping event...',script)
					continue
				QThreadPool.globalInstance().start(lambda h=func, a=args, s=script: self._execute_handler(h, a,s ))

	def _execute_handler(self, handler, args, script):
		with script.lua_lock:
			if script.terminate:
				script.concurrency_semaphore.release()
				return
			script.active_callbacks += 1
			script.status = ScriptStatusEnums.RUNNING

		step = None
		try:
			with script.lua_lock:
				step = script.runtime.globals()["_new_co"](handler)

			step_args = args
			while not script.terminate:
				with script.lua_lock:
					if script.terminate:
						break
					is_suspended, delay = step(*step_args)
				step_args = ()

				if not is_suspended:
					break

				wait_time = max(0.0, float(delay)) if isinstance(delay, (int, float)) else 0.0
				if script.terminate_event.wait(wait_time):
					break
		except Exception as e:
			if not script.terminate:
				script.error_func(e, script)
		finally:
			with script.lua_lock:
				step = None
				handler = None
				script.active_callbacks -= 1
				if script.active_callbacks <= 0 and script.status != ScriptStatusEnums.INTERRUPTED:
					script.status = ScriptStatusEnums.SLEEPING
				script.last_wake = time.time()
			script.concurrency_semaphore.release()

	

class LUA_Keyboard:
	def __init__(self,playback,termhelper):
		self.onKeyPress = LuaSignal(termhelper) # args: vk
		self.onKeyRelease = LuaSignal(termhelper) # args: vk
		self.keyStatus = playback.keyStatus # args: vk, bool
class LUA_Mouse:
	def __init__(self,playback,termhelper):
		self.onMouseDown = LuaSignal(termhelper) # args: button,x,y
		self.onMouseUp = LuaSignal(termhelper) # args: button,x,y
		self.onMouseMove = LuaSignal(termhelper) # args: x,y
		self.onMouseScroll = LuaSignal(termhelper) # args: x,y,dx,dy

		self.moveMouseAbsolute = playback.moveMouseAbsolute
		self.warpMouseAbsolute = playback.warpMouseAbsolute
		self.dragMouseAbsolute = playback.mouseDragAbsolute
		self.mouseButtonStatus = playback.mouseButtonStatus
		self.mouseScroll = playback.mouseScroll # args: x,y,dx,dy

class LUA_Clock:
	def __init__(self):
		
		self.time = time.time

class LUA_Neoprisma:
	def __init__(self,playback,termhelper):
		import enums_vk_macos
		self.Keyboard = LUA_Keyboard(playback,termhelper)
		self.Mouse = LUA_Mouse(playback,termhelper)
		self.Clock = LUA_Clock()
		self.Keys = enums_vk_macos # I lied, not every user-accessible scripting api class has LUA_ in the name.

UUID_INJECT_TYPES = (
	LuaSignal
)
UUID_INJECT_METHODS = {
	"LuaSignal": ["connect"],
	"Runner": ["warn","error","info"],
}
	
class _LUA_UUID_INJECTION_PROXY:

	def __init__(self,target,uuid4):
		object.__setattr__(self,"_target",target) # bypass getattribute to avoid loops
		object.__setattr__(self,"_uuid4",uuid4) # bypass getattribute to avoid loops but it's cooler when you do it twice

	def __getattribute__(self, name: str) -> Any:
		
		target = object.__getattribute__(self,"_target") # bypass getattribute to avoid loops but third time's the charm
		uuid4 = object.__getattribute__(self,"_uuid4") # bypass getattribute to avoid loops but we all know the fourth time is the coolest

		attr = getattr(target,name)
		class_name = target.__class__.__name__

		if callable(attr) and not (isinstance(attr, type)):
			
			can_inject_type = isinstance(attr,UUID_INJECT_TYPES)
			can_inject_method = class_name in UUID_INJECT_METHODS and name in UUID_INJECT_METHODS[class_name]

			print(can_inject_type,can_inject_method)

			if can_inject_type or can_inject_method:

				@functools.wraps(attr)
				def new_call(*args,**kwargs):
					unwrapped_args = [arg._target if isinstance(arg, _LUA_UUID_INJECTION_PROXY) else arg for arg in args]
					return attr(*unwrapped_args,uuid4,**kwargs)
				return new_call
			
			@functools.wraps(attr)
			def std_call(*args,**kwargs):
				unwrapped_args = [arg._target if isinstance(arg, _LUA_UUID_INJECTION_PROXY) else arg for arg in args]
				return _LUA_UUID_INJECTION_PROXY.wrap(attr(*unwrapped_args,**kwargs),uuid4)
			return std_call
		
		return _LUA_UUID_INJECTION_PROXY.wrap(attr,uuid4)
	
	@classmethod
	def wrap(cls, value, uuid4):
		if value is None or isinstance(value, (str, int, float, bool, cls)):
			return value
		return cls(value,uuid4)
	
def _LUA_UUID_INJECTION_STANDALONE_WRAPPER(target,value):

	@functools.wraps(target)
	def new_call(*args,**kwargs):
		unwrapped_args = [ object.__getattribute__(arg,"_target") if arg.__class__.__name__ == "_LUA_UUID_INJECTION_PROXY" else arg for arg in args]
		return target(*unwrapped_args,value,**kwargs)
	return new_call

class NeoprismaScriptingToolkit:

	def __init__(self,playback,termhelper):
		import copy
		self.playback = playback
		self.LUA_Neoprisma = LUA_Neoprisma(self.playback,termhelper)
		self.extras={}
		self.extras["Neoprisma"] = self.LUA_Neoprisma

	def _signal_keystatus(self,vk,status):
		self.LUA_Neoprisma.Keyboard.onKeyPress.fire(vk) if status else self.LUA_Neoprisma.Keyboard.onKeyRelease.fire(vk)
	def _signal_mousestatus(self,button,pressed,x,y):
		self.LUA_Neoprisma.Mouse.onMouseDown.fire(button,x,y) if pressed else self.LUA_Neoprisma.Mouse.onMouseUp.fire(button,x,y)
	def _signal_mousemovement(self,x,y):
		self.LUA_Neoprisma.Mouse.onMouseMove.fire(x,y) 
	def _signal_mousescroll(self,x,y,dx,dy):
		self.LUA_Neoprisma.Mouse.onMouseScroll.fire(x,y,dx,dy) 

def create_runtime(extras=None, instruction_hook=None, blocking_sleep=time.sleep):
	def attribute_filter(obj, attr_name, is_setting):
		if isinstance(attr_name, str) and (attr_name.startswith('_') or attr_name.endswith('_')):
			raise AttributeError("Access to private/internal attributes is denied.")
		return attr_name
	
	runtime = lupa.LuaRuntime(
		register_builtins=False,
		register_eval=False,
		attribute_filter=attribute_filter,
		max_memory=1000000
	)

	lua_globals = runtime.globals()
	lua_globals["_error"] = lua_globals["error"]
	lua_globals["_warn"] = lua_globals["warn"]

	setup = runtime.eval("""
	function(blocking_sleep, py_hook, py_neoprisma, py_time)
		local create  = coroutine.create
		local resume  = coroutine.resume
		local yield   = coroutine.yield
		local running = coroutine.running
		local status  = coroutine.status
		local sethook = debug.sethook

		local hook_fn = nil
		if py_hook then
			local check_term = python.as_function(py_hook)
			hook_fn = function()
				if check_term() then
					_error("Script terminated by runner.", 0)
				end
			end
			sethook(hook_fn, '', 10)
		end

		local py_sleep = python.as_function(blocking_sleep)
		local function sleep(seconds)
			local co, is_main = running()
			if co and not is_main then
				yield(seconds)
			else
				py_sleep(seconds)
			end
		end

		local function make_stepper(func)
			local co = create(func)
			if hook_fn then
				sethook(co, hook_fn, '', 10)
			end
			return function(...)
				local ok, val = resume(co, ...)
				if not ok then
					_error(val, 0)
				end
				return status(co) == "suspended", val
			end
		end

		if py_neoprisma then
			Neoprisma = {
				Keyboard = py_neoprisma.Keyboard,
				Mouse = py_neoprisma.Mouse,
				Keys = py_neoprisma.Keys,
				Clock = {
					time = python.as_function(py_time),
					sleep = sleep
				}
			}
		end

		return make_stepper
	end
	""")

	if extras is not None:
		for key, value in extras.items():
			if key != "Neoprisma":
				lua_globals[key] = value

	py_neoprisma = extras.get("Neoprisma") if extras else None
	lua_globals["_new_co"] = setup(blocking_sleep, instruction_hook, py_neoprisma, time.time)

	unsafe_globals = ["os", "io", "package", "debug", "require", "module", "error", "warn"]
	for name in unsafe_globals:
		lua_globals[name] = None

	lua_globals["math"] = lua_globals.math
	lua_globals["string"] = lua_globals.string
	lua_globals["table"] = lua_globals.table
	lua_globals["print"] = print

	return runtime

class ScriptStatus(QWidget):
	def __init__(self,name,status,num_hooks,start):
		super().__init__()

		self.name=name
		self.status=status
		self.num_hooks = num_hooks
		self.start = start
		self.terminate = False

		self.last_wake = time.time()

		self.status_layout = QHBoxLayout(self)

		self.status_layout2 = QVBoxLayout()
		self.status_layout2.setContentsMargins(0,0,0,0)
		self.status_layout2.setSpacing(2)

		self.script_name=QLabel(self.name)
		
		self.status_long = QLabel("") #f"{self.status} ({str(self.num_hooks)+" hooks registered" if self.status=="sleeping" else f"{str(int(time.time()-start)//60).rjust(2,"0")}:{str(int(time.time()-start) % 60).rjust(2,"0")} elapsed" if self.status=="running" else "error" if self.status=="interrupted" else ""})")
		self.status_long.setObjectName("script-status-long")

		self.status_layout2.addWidget(self.script_name)
		self.status_layout2.addWidget(self.status_long)
		
		self.status_button = QPushButton("")
		self.status_button.setFixedSize(16,16)

		self.status_button.enterEvent = lambda event: self.status_button.setText("X")
		self.status_button.leaveEvent = lambda event: self.status_button.setText("")

		def tmp():
			self.terminate=True
		self.status_button.released.connect(tmp)

		self.status_layout.addLayout(self.status_layout2)
		self.status_layout.addWidget(self.status_button)

		self.update_ui(status,num_hooks)

	def update_ui(self,status,num_hooks=0,last_wake=0):
		assert status in [ScriptStatusEnums.RUNNING,ScriptStatusEnums.SLEEPING,ScriptStatusEnums.INTERRUPTED]
		self.status, self.num_hooks, self.last_wake = status, num_hooks, last_wake

		if self.status == ScriptStatusEnums.RUNNING:
			m,s = divmod(int(time.time() - self.start), 60)
			text = f"{m:02d}:{s:02d} elapsed"
			obj_name = "status-green"
		elif self.status == ScriptStatusEnums.SLEEPING:
			tmp=int(time.time() - self.last_wake)
			if tmp < 30:
				text = f"last woken {str(tmp)}s ago ({str(self.num_hooks)} hooks active)"
			else: 
				text = f"sleeping ({str(self.num_hooks)} hooks active)"
			obj_name = "status-yellow"
		elif self.status == ScriptStatusEnums.INTERRUPTED:
			text = f"error! (check logs)"
			obj_name = "status-red"
	
		self.status_long.setText(text)
		self.status_button.setObjectName(obj_name); self.status_button.setStyle(self.status_button.style())

	def set_name(self,name):
		self.name = name
		self.script_name.setText(self.name)

class Script:

	def __init__(self,text,name,error_func,warn_func):
		self.uuid = uuid.uuid4()
		self.num_hooks = 0
		self.text = text
		self.name = name
		self.status = ScriptStatusEnums.SLEEPING
		self.last_wake = time.time()
		self.started = int(time.time())
		import copy
		self.error_func = copy.copy(error_func)
		self.warn_func = copy.copy(warn_func)
		self.terminate=False
		self.terminate_event = threading.Event()
		self.runtime=None

		self.lua_lock = threading.Lock()
		self.active_callbacks = 0
		self.concurrency_semaphore = threading.Semaphore(MAX_CONCURRENT_CALLBACKS)

	def execute(self, runtime):
		self.status = ScriptStatusEnums.RUNNING
		try:
			with self.lua_lock:
				runtime.execute(self.text, self.uuid)
		except Exception as e:
			if not self.terminate:
				self.error_func(e, self)
			self.status = ScriptStatusEnums.INTERRUPTED
			return False
		else:
			return True

def clear_layout(layout):
	if layout is None: return
	while layout.count():
		item = layout.takeAt(0)
		widget = item.widget()
		if widget is not None:
			widget.deleteLater(); continue
		sub_layout = item.layout()
		if sub_layout is not None:
			clear_layout(sub_layout)
			sub_layout.deleteLater()

class RefreshWorker(QObject):
	signal = pyqtSignal()
class LogWorker(QObject):
	warn = pyqtSignal(str)
	info = pyqtSignal(str)
	error = pyqtSignal(str)
class ScriptTerminationWorker(QObject):
	single_script = pyqtSignal(object)
	all_scripts = pyqtSignal()

terminationhelper = ScriptTerminationWorker()

class Runner(QObject):

	def __init__(self):
		super().__init__()
		self.mainw = QWidget()
		self.mainw.setBaseSize(500,750)
		self.mainw_layout = QVBoxLayout()
		self.mainw.setLayout(self.mainw_layout)
		self.mainw.setWindowTitle("Script Dashboard")
		self.script_view = QVBoxLayout()
		self.script_view.setAlignment(Qt.AlignmentFlag.AlignTop)
		self.script_scroll_content = QWidget(); self.script_scroll_content.setLayout(self.script_view)
		self.script_scroll = QScrollArea(); self.script_scroll.setWidget(self.script_scroll_content); self.script_scroll.setWidgetResizable(True)
		self.logw = QWidget()
		self.logw.setBaseSize(500,750)
		self.logw_layout = QVBoxLayout()
		self.logw.setLayout(self.logw_layout)
		self.logw.setWindowTitle("Script Log")
		
		#self.logw_scroll_content = QWidget(); self.logw_scroll_content.setLayout(self.logw_layout)
		self.logw_scroll = QScrollArea(); self.logw_scroll.setWidget(self.logw); self.logw_scroll.setWidgetResizable(True)
		self.logw_scroll.setWindowTitle("Script Log")
		self.logw.setStyleSheet("""QLabel, QWidget {
		background-color: #1A1A1A;
		font-family: 'Courier New', monospace;
		font-size: 11pt;
		border: 1px solid #2A2A2A;
		border-radius: 1px;
		text-align: left;
		padding: 0px;
		color: #FFFFFF; } """)
		self.logw_layout.setContentsMargins(0,0,0,0)
		self.logw_layout.setSpacing(0)
		self.logw_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
		def autoscroll():
			scroll_bar=self.logw_scroll.verticalScrollBar()
			scroll_bar.setValue(scroll_bar.maximum())
		self.logw_scroll.verticalScrollBar().rangeChanged.connect(autoscroll)

		# Set up bottom 4 buttons 
		self.bottom_layout_outer = QVBoxLayout()
		self.bottom_layout_up = QHBoxLayout()
		self.bottom_layout_down = QHBoxLayout()
		self.bottom_layout_outer.setContentsMargins(0,0,0,0)
		self.bottom_layout_up.setContentsMargins(0,0,0,0)
		self.bottom_layout_down.setContentsMargins(0,0,0,0)
		self.bottom_layout_outer.setSpacing(4)
		self.bottom_layout_outer.addLayout(self.bottom_layout_up)
		self.bottom_layout_outer.addLayout(self.bottom_layout_down)

		self.execute_btn = QPushButton("Run New")
		self.execute_btn.released.connect(self.load)
		self.log_btn = QPushButton("Open Log")
		self.log_btn.released.connect(self.show_log)

		self.bottom_layout_up.addWidget(self.execute_btn)
		self.bottom_layout_up.addWidget(self.log_btn)

		self.terminate_all_btn = QPushButton("Terminate All")
		self.terminate_all_btn.released.connect(self.terminate_all)
		self.exit_btn = QPushButton("Exit")
		self.exit_btn.released.connect(self.mainw.close)
		self.bottom_layout_down.addWidget(self.terminate_all_btn)
		self.bottom_layout_down.addWidget(self.exit_btn)

 
		# Add header
 
		running_label = QLabel("Script Monitor")
		running_label.setStyleSheet("font-weight: bold; color: white;")
		running_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
		self.mainw_layout.addWidget(running_label)
 
		self.mainw_layout.addSpacing(10)
 
		self.mainw_layout.addWidget(self.script_scroll)

		self.mainw_layout.addLayout(self.bottom_layout_outer)
  
		self.refreshworker = RefreshWorker()
		self.refreshworker.signal.connect(self.refresh)
		self.logworker = LogWorker()
		self.logworker.info.connect(self._info)
		self.logworker.warn.connect(self._warn)
		self.logworker.error.connect(self._error)

		import playback
		self.kit = NeoprismaScriptingToolkit(playback,terminationhelper)
		self.script_pool = {}
		self.status_uis = {}
		self.logcontents = []

		self.system_message_script = Script("print()","Neoprisma",self.error,self.warn)
		self.system_message_script.uuid = "0000000"
		self.info("Script output/errors will show here.",self.system_message_script)
		self.refreshtimer = QTimer(self)
		self.refreshtimer.setInterval(500)
		self.refreshtimer.timeout.connect(self.refresh)
		self.refreshtimer.start()
		

	def show_log(self):
		self.logw_scroll.show()
		self.logw.show()
		self.logw.raise_()
		self.logw_scroll.raise_()

	def refresh(self):
		if len(self.status_uis)+len(self.script_pool) == 0: return

		keys = list(self.status_uis.keys())
		terminate = []
		for script_uuid in keys:
			if script_uuid not in self.script_pool:
				widget = self.status_uis.pop(script_uuid)
				self.script_view.removeWidget(widget)
				widget.deleteLater()
		for key, value in self.script_pool.items():
			if key in self.status_uis:
				self.status_uis[key].update_ui(value.status,value.num_hooks,value.last_wake)
				if self.status_uis[key].terminate: terminate.append(value)
		for v in terminate: self.terminate_single(v)


		#clear_layout(self.script_view)
		#self.status_uis.clear()
		#print(self.script_pool)
		#print(self.status_uis)
		#for key,value in self.script_pool.items():
		#	stat = ScriptStatus(value.name,value.status,0,value.started)
		#	self.status_uis[value.uuid] = stat
		#	self.script_view.addLayout(stat.status_layout2)

	def terminate_all(self):
		self.warn("Terminating all scripts!",self.system_message_script)
		for script in self.script_pool.values(): 
			script.terminate = True
			script.terminate_event.set()
		terminationhelper.all_scripts.emit()
		self.script_pool.clear()
	def terminate_single(self,script):
		self.warn(f"Terminating script {script.name} with UUID {script.uuid}",self.system_message_script)
		script.terminate = True
		script.terminate_event.set()
		terminationhelper.single_script.emit(script)
		self.script_pool.pop(script.uuid, None)

	def run(self,script:Script): #name,text):
		self.script_pool[script.uuid] = script
		stat_widget = ScriptStatus(script.name,script.status,0,script.started)
		self.status_uis[script.uuid] = stat_widget
		self.script_view.addWidget(stat_widget)

		self.info("Starting to run!",script)
		
		extras = self.kit.extras.copy()
		extras["Neoprisma"] = _LUA_UUID_INJECTION_PROXY(extras["Neoprisma"],script)
		extras["info"] = _LUA_UUID_INJECTION_STANDALONE_WRAPPER(self.info,script)
		extras["warn"] = _LUA_UUID_INJECTION_STANDALONE_WRAPPER(self.warn,script)
		extras["error"] = _LUA_UUID_INJECTION_STANDALONE_WRAPPER(self.error,script)

		def hook(*args):
			return script.terminate

		def top_level_sleep(seconds):
			wait_time = max(0.0, float(seconds)) if isinstance(seconds, (int, float)) else 0.0
			script.lua_lock.release()
			try:
				script.terminate_event.wait(wait_time)
			finally:
				script.lua_lock.acquire()

		runtime = create_runtime(extras, instruction_hook=hook, blocking_sleep=top_level_sleep)
		script.runtime = runtime

		def inner():
			success = script.execute(runtime)
			if success:
				with script.lua_lock:
					if script.num_hooks == 0:
						self.script_pool.pop(script.uuid, None)
					elif script.active_callbacks <= 0:
						script.status = ScriptStatusEnums.SLEEPING
		QThreadPool.globalInstance().start(inner)
		
	def hide(self):
		self.mainw.close()
		
	def _info(self,text:str):
		import time
		logging.info(f"{text}")
		self.logcontents.append(QLabel(text))
		self.logw_layout.addWidget(self.logcontents[-1])
	def _warn(self,text:str):
		import time
		logging.warning(f"\x1b[33;20m{text}\x1b[0m")
		self.logcontents.append(QLabel(text))
		self.logcontents[-1].setStyleSheet("""QLabel, QWidget {
		background-color: #1A1A1A;
		font-family: 'Courier New', monospace;
		font-size: 11pt;
		border: 1px solid #2A2A2A;
		border-radius: 1px;
		text-align: left;
		padding: 0px;
		color: #FFFF00; } """)
		self.logw_layout.addWidget(self.logcontents[-1])
	def _error(self,text:str):
		import time
		logging.error(f"\x1b[31;20m{text}\x1b[0m")
		self.logcontents.append(QLabel(text))
		self.logcontents[-1].setStyleSheet("""QLabel, QWidget {
		background-color: #1A1A1A;
		font-family: 'Courier New', monospace;
		font-size: 11pt;
		border: 1px solid #2A2A2A;
		border-radius: 1px;
		text-align: left;
		padding: 0px;
		color: #FF0000; } """)
		self.logw_layout.addWidget(self.logcontents[-1])

	def info(self,text:str,script:Script):
		stamp = f"[{time.strftime("%H:%M:%S")}] ({str(script.uuid)[:7]}...) {script.name}: {text}"
		self.logworker.info.emit(stamp)
	def warn(self,text:str,script:Script):
		stamp = f"[{time.strftime("%H:%M:%S")}] ({str(script.uuid)[:7]}...) {script.name}: {text}"
		self.logworker.warn.emit(stamp)
	def error(self,text:str,script:Script):
		stamp = f"[{time.strftime("%H:%M:%S")}] ({str(script.uuid)[:7]}...) {script.name}: {text}"
		self.logworker.error.emit(stamp)

	def load(self):

		try:
			file, _ = QFileDialog.getOpenFileName(None,"Select a script to load","",filter="Lua Scripts (*.lua);;All Files (*)")
			with open(file,"r") as fstream:
				dat = fstream.read()
				box = QMessageBox()
				box.setIcon(QMessageBox.Icon.Information)
				box.setText("Do you want to run this script?")
				box.setInformativeText("Make sure this script is safe!!!!\nNeoprisma does its best to sandbox scripts, but malicious code execution is a possibility.\nClick \"Show Details...\" to see the code you are about to run.")
				box.setDetailedText(dat)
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
				box.addButton(QMessageBox.StandardButton.Yes).released.connect(lambda: self.run(Script(dat,Path(file).name,self.error,self.warn)))
				box.addButton(QMessageBox.StandardButton.No)
				box.exec()
		except:
			pass

	def save(self):

		try:
			file, _ = QFileDialog.getSaveFileName(None,"Select a location to save your script",filter="Lua Scripts (*.lua)")
			if file == "": return
			else:
				with open(file,"w") as fstream:
					fstream.write(self.input_box.toPlainText())
		except:
			pass

