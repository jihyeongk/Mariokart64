-- Run this instead of bridge.lua. It pauses between model decisions.
-- BizHawk runs a string named "main" with the script directory as its cwd.
-- Standard Lua file loading also works when an @filename is available.
local source = debug.getinfo(1, "S").source
local script_dir = "./"
if source:sub(1, 1) == "@" then
    script_dir = source:sub(2):gsub("\\", "/"):match("^(.*[/])") or "./"
end
local root = script_dir .. "../runtime/live/"
local telemetry = dofile(script_dir .. "telemetry.lua")
local function read(name)
    local f = io.open(root .. name, "r")
    if not f then return nil end
    local s = f:read("*a"); f:close(); return s
end
local function write(name, value)
    local f = assert(io.open(root .. name, "w"), "Create runtime/live first")
    assert(f:write(value)); assert(f:close())
end
local function release()
    joypad.setanalog({["X Axis"]="", ["Y Axis"]=""}, 2)
end
local function status(run, seq, state, frame)
    write("status.txt", string.format("%s %d %s %d\nEND\n", run, seq, state, frame or emu.framecount()))
end
local last_request = read("request.txt")
local instance = tostring(os.time()) .. "_" .. tostring(emu.framecount())
local closed = false
local previous_messages = nil
local function restore_messages()
    if previous_messages ~= nil then
        client.displaymessages(previous_messages)
        previous_messages = nil
    end
end
local function cleanup()
    if closed then return end
    closed = true
    release(); client.pause()
    restore_messages()
    write("ready.txt", "STOPPED " .. instance .. "\n")
end
event.onexit(cleanup, "MK64 live cleanup")
local state_loaded = false
event.onloadstate(function() state_loaded = true end, "MK64 live state discontinuity")
release(); client.pause()
write("ready.txt", "READY " .. instance .. "\n")
console.log("LIVE READY: P2 model controller. Game paused. Stop bridge.lua before use.")

local function actions_for(run, seq)
    local text = read("response.txt")
    if not text then return nil end
    local lines = {}
    for line in text:gmatch("[^\r\n]+") do lines[#lines+1] = line end
    if #lines ~= 8 or lines[1] ~= run .. " " .. seq or lines[8] ~= "END" then return nil end
    local actions = {}
    for i=1,6 do
        local x,y,a,b,z,r = lines[i+1]:match("^(%-?%d+) (%-?%d+) ([01]) ([01]) ([01]) ([01])$")
        if not x then return nil end
        x,y = tonumber(x),tonumber(y)
        if math.abs(x)>127 or math.abs(y)>127 then return nil end
        actions[i] = {x=x,y=y,A=a=="1",B=b=="1",Z=z=="1",R=r=="1"}
    end
    return actions
end
local function run_trial(run, blocks, start_state)
    previous_messages = client.getconfig().DisplayMessages
    client.displaymessages(false)
    state_loaded = false
    client.pause(); release()
    if start_state then
        assert(savestate.save(root .. run .. "_before_restore.State", true), "Could not preserve current state")
        assert(savestate.load(root .. start_state, true), "Could not restore trial start")
        client.pause(); release()
        emu.yield()
        state_loaded = false
    end
    assert(savestate.save(root .. run .. "_start.State", true), "Could not save trial start")
    local track_ok, track = pcall(telemetry.track, run)
    write("track.json", track_ok and track or '{"schema":1,"unavailable":true}')
    local base_frame = emu.framecount()
    for seq=0,blocks do
        if state_loaded then status(run, seq, "STATE_LOADED"); return end
        if read("stop.txt") then status(run, seq, "STOPPED"); return end
        client.pause(); release()
        client.screenshot(root .. "observation.png")
        local telemetry_ok, observation = pcall(telemetry.observe, run, seq)
        write("telemetry.json", telemetry_ok and observation or '{"schema":1,"unavailable":true}')
        -- Publish only after the image is complete; it stays unchanged until the reply.
        status(run, seq, seq==blocks and "DONE" or "OBS", emu.framecount())
        if seq==blocks then return end
        local deadline = os.time()+10
        local actions = actions_for(run, seq)
        while not actions do
            local stop = read("stop.txt")
            if stop then
                -- Only the current run may hand a completed race back to the game.
                if stop == run .. " resume\n" and telemetry.race_over() then
                    return true
                end
                status(run, seq, "STOPPED"); return
            end
            if state_loaded then status(run, seq, "STATE_LOADED"); return end
            if os.time()>=deadline then status(run, seq, "TIMEOUT"); return end
            emu.yield()
            actions = actions_for(run, seq)
        end
        local before = emu.framecount()
        client.unpause()
        for i=1,6 do
            if read("stop.txt") or state_loaded then
                client.pause(); release(); status(run, seq, "STOPPED"); return
            end
            local a = actions[i]
            joypad.set({A=a.A,B=a.B,Z=a.Z,R=a.R,L=false,Start=false,
                        ["A Up"]=false,["A Down"]=false,["A Left"]=false,["A Right"]=false,
                        ["DPad U"]=false,["DPad D"]=false,["DPad L"]=false,["DPad R"]=false,
                        ["C Up"]=false,["C Down"]=false,["C Left"]=false,["C Right"]=false},2)
            joypad.setanalog({["X Axis"]=a.x,["Y Axis"]=a.y},2)
            emu.frameadvance()
        end
        client.pause(); release()
        if emu.framecount() ~= before+6 or emu.framecount() ~= base_frame+(seq+1)*6 then
            status(run, seq, "FRAME_MISMATCH"); return
        end
    end
end
local completed_run = nil
while true do
    local request = read("request.txt")
    if request and request ~= last_request then
        last_request = request
        local run, blocks = request:match("^(%x+) (%d+)\n$")
        local start_state = nil
        if not run then
            run, blocks, start_state = request:match("^(%x+) (%d+) (%x+_start%.State)\n$")
        end
        blocks = tonumber(blocks)
        if run and blocks and blocks<=3000 then
            completed_run = nil
            local ok, err = pcall(run_trial,run,blocks,start_state)
            release(); client.pause()
            restore_messages()
            if ok and err == true then
                client.unpause()
                status(run,0,"RESUMED")
            elseif ok then
                completed_run = run
            end
            if not ok then
                status(run,0,"ERROR")
                console.log("LIVE ERROR: " .. tostring(err))
            else
                console.log("LIVE trial ended: " .. run)
            end
        end
    end
    -- A finish may coincide exactly with the requested final (DONE) observation.
    if completed_run and read("stop.txt") == completed_run .. " resume\n" then
        local ok, ended = pcall(telemetry.race_over)
        if ok and ended and not state_loaded then
            release(); client.unpause()
            status(completed_run,0,"RESUMED")
        end
        completed_run = nil
    end
    emu.yield()
end
