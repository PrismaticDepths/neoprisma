Neoprisma.Mouse.onMouseScroll.connect(function(x,y,dx,dy)
	
	Neoprisma.Mouse.moveMouseAbsolute(math.floor(x),50)
	Neoprisma.Clock.sleep(1)
	Neoprisma.Mouse.moveMouseAbsolute(math.floor(x),60)
end)