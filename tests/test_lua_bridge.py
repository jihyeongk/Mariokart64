"""Exercise the actual Lua bridge with a small emulator/file-protocol double.

Set BIZHAWK_LUA_DLL to BizHawk's dll/lua54.dll to run these tests on Windows.
"""
import ctypes
import os
from pathlib import Path
import unittest


@unittest.skipUnless(os.environ.get('BIZHAWK_LUA_DLL'), 'Set BIZHAWK_LUA_DLL for Lua integration tests')
class LuaBridgeTests(unittest.TestCase):
    def execute(self, code):
        lua = ctypes.CDLL(os.environ['BIZHAWK_LUA_DLL'])
        lua.luaL_newstate.restype = ctypes.c_void_p
        lua.luaL_openlibs.argtypes = [ctypes.c_void_p]
        lua.luaL_loadbufferx.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                      ctypes.c_char_p, ctypes.c_char_p]
        lua.lua_pcallk.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_ssize_t, ctypes.c_void_p]
        lua.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        lua.lua_tolstring.restype = ctypes.c_char_p
        lua.lua_close.argtypes = [ctypes.c_void_p]
        state = lua.luaL_newstate()
        try:
            lua.luaL_openlibs(state)
            data = code.encode('utf-8')
            status = lua.luaL_loadbufferx(state, data, len(data), b'test', None)
            if not status:
                status = lua.lua_pcallk(state, 0, 0, 0, 0, None)
            self.assertEqual(status, 0, lua.lua_tolstring(state, -1, None))
        finally:
            lua.lua_close(state)

    def test_mute_restore_and_game_handoff(self):
        script = (Path(__file__).resolve().parents[1]/'bizhawk/live.lua').read_text(encoding='utf-8')
        for mode, expected, paused in [('finish','RESUMED',False), ('boundary','RESUMED',False),
                                       ('stop','STOPPED',True), ('stale','STOPPED',True),
                                       ('unconfirmed','STOPPED',True), ('error','ERROR',True),
                                       ('timeout','TIMEOUT',True), ('exit','ERROR',True)]:
            for initial in (True, False):
                with self.subTest(mode=mode, initial=initial):
                    self.execute('local mode = %r\nlocal initial = %s\n' % (mode, str(initial).lower()) + r'''
local files, settings = {}, {DisplayMessages=initial}
local paused, muted = true, false
local exit_callback
if mode == 'timeout' then
    local ticks = 0
    os.time = function() ticks=ticks+20; return ticks end
end
io.open = function(path, mode)
    local name = path:match('([^/]+)$')
    if mode == 'r' and files[name] == nil then return nil end
    return {read=function() return files[name] end,
            write=function(_, text) files[name]=text; return true end,
            close=function() return true end}
end
local telemetry = {track=function() return '{}' end, observe=function() return '{}' end,
                   race_over=function() return mode ~= 'unconfirmed' end}
dofile = function(path) assert(path == './telemetry.lua'); return telemetry end
client = {pause=function() paused=true end, unpause=function() paused=false end,
          getconfig=function() return settings end,
          displaymessages=function(value) settings.DisplayMessages=value end,
          screenshot=function()
              assert(settings.DisplayMessages == false, 'Screenshot notification not muted')
              muted=true
              if mode == 'error' then error('Screenshot failure') end
          end}
joypad = {setanalog=function() end}
savestate = {save=function() return true end}
event = {onexit=function(cb) exit_callback=cb end, onloadstate=function() end}
console = {log=function() end}
emu = {framecount=function() return 100 end, yield=function()
    if not files['request.txt'] then
        files['request.txt'] = mode == 'boundary' and 'abc 0\n' or 'abc 1\n'
    elseif mode == 'exit' then
        exit_callback()
        assert(settings.DisplayMessages == initial, 'Exit did not restore notifications')
        error('HARNESS_DONE')
    elseif not files['stop.txt'] and mode ~= 'error' and mode ~= 'timeout' then
        files['stop.txt'] = mode == 'stop' and 'stop\n'
            or (mode == 'stale' and 'old resume\n' or 'abc resume\n')
    else
        error('HARNESS_DONE')
    end
end}
''' + '\nlocal ok, err = pcall(assert(load([====[' + script + ']====], "main")))\n' +
                    "assert(not ok and tostring(err):find('HARNESS_DONE'), tostring(err))\n" +
                    "assert(files['status.txt']:find(' " + expected + " '), files['status.txt'])\n" +
                    'assert(paused == ' + str(paused).lower() + ')\n' +
                    'assert(muted and settings.DisplayMessages == initial)\n' +
                    'exit_callback(); assert(settings.DisplayMessages == initial)\n')


if __name__ == '__main__':
    unittest.main()
