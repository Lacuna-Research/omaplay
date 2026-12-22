// What a line typed into Omaplay means. Pure, so node can test it:
// node --test tests/
//
// A line that starts with "/" is a command; anything else is a search to play.
// parse() returns one of:
//   { kind: "none" }                          nothing typed
//   { kind: "player", name, value }           runs on Soloist or the Spotify app
//   { kind: "helper", args }                  runs bin/omaplay with args
//   { kind: "setup" }                         opens Soloist's setup in a terminal
//   { kind: "cast", filter }                  lists devices to move playback to
//   { kind: "browse", filter }                lists the library to open or play
//   { kind: "welcome" }                       opens the setup guide
//   { kind: "error", key, arg }               key names an i18n message

var MAX_QUERY = 200

// name: the command; aliases: other names for it; arg: "none", "optional" or
// "required"; hint: what the argument looks like, shown in the list.
var COMMANDS = [
  { name: "play", aliases: [], arg: "none", hint: "" },
  { name: "pause", aliases: [], arg: "none", hint: "" },
  { name: "toggle", aliases: [], arg: "none", hint: "" },
  { name: "next", aliases: ["skip", "n"], arg: "none", hint: "" },
  { name: "prev", aliases: ["previous", "back", "b"], arg: "none", hint: "" },
  { name: "mute", aliases: [], arg: "none", hint: "" },
  { name: "unmute", aliases: [], arg: "none", hint: "" },
  { name: "vol", aliases: ["volume", "v"], arg: "required", hint: "0-100 | +10 | -10" },
  { name: "shuffle", aliases: [], arg: "optional", hint: "on | off" },
  { name: "repeat", aliases: [], arg: "optional", hint: "off | all | track" },
  { name: "track", aliases: ["song"], arg: "required", hint: "…" },
  { name: "album", aliases: [], arg: "required", hint: "…" },
  { name: "artist", aliases: [], arg: "required", hint: "…" },
  { name: "playlist", aliases: [], arg: "required", hint: "…" },
  { name: "queue", aliases: ["q", "add"], arg: "required", hint: "…" },
  { name: "like", aliases: [], arg: "none", hint: "" },
  { name: "browse", aliases: ["library", "lib"], arg: "optional", hint: "…" },
  { name: "login", aliases: [], arg: "optional", hint: "client ID" },
  { name: "logout", aliases: [], arg: "none", hint: "" },
  { name: "cast", aliases: ["devices"], arg: "optional", hint: "device" },
  { name: "account", aliases: ["status"], arg: "none", hint: "" },
  { name: "soloist", aliases: [], arg: "optional", hint: "setup | update" },
  { name: "welcome", aliases: ["help"], arg: "none", hint: "" }
]

var SEARCH_TYPES = { track: true, album: true, artist: true, playlist: true }
// Spotify's names for repeat modes.
var REPEAT_MODES = { off: "off", all: "context", context: "context", track: "track", one: "track" }

function find(word) {
  var w = String(word).toLowerCase()
  for (var i = 0; i < COMMANDS.length; i++) {
    var c = COMMANDS[i]
    if (c.name === w || c.aliases.indexOf(w) >= 0) return c
  }
  return null
}

function squash(text) {
  return String(text).replace(/\s+/g, " ").trim()
}

// "40" sets the volume, "+10" and "-10" move it; percent of full.
function parseVolume(arg) {
  var m = /^([+-]?)(\d{1,3})%?$/.exec(arg)
  if (!m) return null
  var n = parseInt(m[2], 10)
  if (m[1] === "") return n <= 100 ? { absolute: n } : null
  return { relative: m[1] === "-" ? -n : n }
}

function parse(text) {
  var line = squash(text)
  if (line === "") return { kind: "none" }
  if (line.charAt(0) !== "/") return { kind: "helper", args: ["play", line.slice(0, MAX_QUERY)] }

  var space = line.indexOf(" ")
  var word = space < 0 ? line.slice(1) : line.slice(1, space)
  var arg = space < 0 ? "" : line.slice(space + 1)
  var command = find(word)
  if (!command) return { kind: "error", key: "error.unknownCommand", arg: "/" + word }
  if (command.arg === "none" && arg !== "") return { kind: "error", key: "error.noArgument", arg: "/" + command.name }
  if (command.arg === "required" && arg === "") {
    return { kind: "error", key: command.name === "vol" ? "error.badVolume" : "error.needsArgument", arg: "/" + command.name }
  }

  var name = command.name
  if (SEARCH_TYPES[name]) return { kind: "helper", args: ["play", "--type", name, arg.slice(0, MAX_QUERY)] }
  if (name === "login") {
    if (arg !== "" && !/^[0-9a-f]{32}$/i.test(arg)) return { kind: "error", key: "error.badClientId", arg: "" }
    return { kind: "helper", args: arg === "" ? ["login"] : ["login", arg.toLowerCase()] }
  }
  if (name === "queue") return { kind: "helper", args: ["queue", arg.slice(0, MAX_QUERY)] }
  if (name === "logout") return { kind: "helper", args: ["logout"] }
  if (name === "like") return { kind: "helper", args: ["like"] }
  if (name === "account") return { kind: "helper", args: ["status"] }
  if (name === "vol") {
    var volume = parseVolume(arg)
    if (!volume) return { kind: "error", key: "error.badVolume", arg: arg }
    return { kind: "player", name: "vol", value: volume }
  }
  if (name === "shuffle") {
    var a = arg.toLowerCase()
    if (a === "") return { kind: "player", name: "shuffle", value: "toggle" }
    if (a === "on" || a === "off") return { kind: "player", name: "shuffle", value: a === "on" }
    return { kind: "error", key: "error.badChoice", arg: "on | off" }
  }
  if (name === "repeat") {
    if (arg === "") return { kind: "player", name: "repeat", value: "cycle" }
    var mode = REPEAT_MODES[arg.toLowerCase()]
    if (!mode) return { kind: "error", key: "error.badChoice", arg: "off | all | track" }
    return { kind: "player", name: "repeat", value: mode }
  }
  if (name === "cast") return { kind: "cast", filter: arg }
  if (name === "browse") return { kind: "browse", filter: arg }
  if (name === "welcome") return { kind: "welcome" }
  if (name === "soloist") {
    var action = arg.toLowerCase()
    if (action === "") return { kind: "helper", args: ["soloist", "status"] }
    if (action === "setup") return { kind: "setup" }
    if (action === "update") return { kind: "helper", args: ["soloist", "update"] }
    return { kind: "error", key: "error.badChoice", arg: "setup | update" }
  }
  return { kind: "player", name: name, value: null }
}

// The commands a half-typed "/word" could become, best first: names that
// start with it, then names whose alias does. Empty once an argument starts.
function complete(text) {
  var line = String(text).replace(/^\s+/, "")
  if (line.charAt(0) !== "/" || /\s/.test(line)) return []
  var word = line.slice(1).toLowerCase()
  var byName = []
  var byAlias = []
  for (var i = 0; i < COMMANDS.length; i++) {
    var c = COMMANDS[i]
    if (c.name.indexOf(word) === 0) byName.push(c)
    else if (c.aliases.some(function(alias) { return alias.indexOf(word) === 0 })) byAlias.push(c)
  }
  return byName.concat(byAlias)
}

// What Tab turns the line into: the first completion, with a space if it takes
// an argument, so typing can carry straight on.
function completeLine(text) {
  var options = complete(text)
  if (options.length === 0) return text
  return "/" + options[0].name + (options[0].arg === "none" ? "" : " ")
}

// The devices whose name, or code for an unnamed one, contains the text.
function filterDevices(devices, text) {
  var wanted = squash(text).toLowerCase()
  return devices.filter(function(d) {
    return wanted === "" || String(d.name || "").toLowerCase().indexOf(wanted) >= 0
      || String(d.code || "").toLowerCase().indexOf(wanted) >= 0
  })
}

// The library rows whose name or artist holds every word typed.
function filterItems(items, text) {
  var wanted = squash(text).toLowerCase().split(" ").filter(function(w) { return w !== "" })
  return items.filter(function(item) {
    var haystack = (String(item.name || "") + " " + String(item.by || "")).toLowerCase()
    return wanted.every(function(w) { return haystack.indexOf(w) >= 0 })
  })
}

// The first of size rows to show from count, so the selected one stays in view.
function windowStart(count, selected, size) {
  return Math.max(0, Math.min(selected - Math.floor(size / 2), count - size))
}

// Repeat steps off, all, track, as Spotify's own button does.
// Lines typed before, oldest first, for Up and Down on the field.
var MAX_HISTORY = 30

function remember(history, line) {
  var text = squash(line)
  if (text === "") return history
  var kept = history.filter(function(h) { return h !== text })
  kept.push(text)
  return kept.slice(-MAX_HISTORY)
}

// index: the entry shown, or -1 for the line being typed. step: -1 is Up
// (older), 1 is Down (newer). Down past the newest goes back to an empty line.
function recall(history, index, step) {
  if (history.length === 0 || (index < 0 && step > 0)) return { index: -1, text: "" }
  var next = index < 0 ? history.length - 1 : Math.max(0, index + step)
  if (next >= history.length) return { index: -1, text: "" }
  return { index: next, text: history[next] }
}

function nextRepeat(current) {
  if (current === "off") return "context"
  if (current === "context") return "track"
  return "off"
}

function clampVolume(current, change) {
  var percent = change.absolute !== undefined ? change.absolute : Math.round(current * 100) + change.relative
  return Math.max(0, Math.min(100, percent)) / 100
}

// The setup guide's pages, in order, each done or not from what is set up:
// state is { clientId, signedIn, soloist, soloistReady }, all booleans.
// Soloist's two steps can be skipped; the first and last pages are never done.
function welcomeSteps(state) {
  var s = state || {}
  return [
    { id: "intro", done: false },
    { id: "app", done: s.clientId === true },
    { id: "signin", done: s.signedIn === true },
    { id: "soloist", done: s.soloist === true },
    { id: "key", done: s.soloistReady === true },
    { id: "done", done: false }
  ]
}

// Where the guide opens: the welcome page when nothing is set up yet, else the
// first step still to do, else the last page.
function welcomeStart(state) {
  var steps = welcomeSteps(state)
  var started = steps.some(function(step) { return step.done })
  if (!started) return 0
  for (var i = 1; i < steps.length - 1; i++) if (!steps[i].done) return i
  return steps.length - 1
}

if (typeof module !== "undefined") {
  module.exports = {
    COMMANDS: COMMANDS,
    parse: parse,
    complete: complete,
    completeLine: completeLine,
    nextRepeat: nextRepeat,
    remember: remember,
    recall: recall,
    filterDevices: filterDevices,
    filterItems: filterItems,
    windowStart: windowStart,
    welcomeSteps: welcomeSteps,
    welcomeStart: welcomeStart,
    clampVolume: clampVolume
  }
}
