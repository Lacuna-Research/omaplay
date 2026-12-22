// Run: node --test tests/
const test = require("node:test")
const assert = require("node:assert/strict")
const C = require("../Commands.js")

test("plain text is a search to play, whitespace squashed", () => {
  assert.deepEqual(C.parse("  Alice in Chains   unplugged "), { kind: "helper", args: ["play", "Alice in Chains unplugged"] })
})

test("empty and blank lines do nothing", () => {
  assert.deepEqual(C.parse(""), { kind: "none" })
  assert.deepEqual(C.parse("   "), { kind: "none" })
})

test("search text is cut to 200 characters", () => {
  assert.equal(C.parse("a".repeat(500)).args[1].length, 200)
})

test("player commands and their aliases", () => {
  assert.deepEqual(C.parse("/next"), { kind: "player", name: "next", value: null })
  assert.deepEqual(C.parse("/SKIP"), { kind: "player", name: "next", value: null })
  assert.deepEqual(C.parse("/back"), { kind: "player", name: "prev", value: null })
  assert.deepEqual(C.parse("/mute"), { kind: "player", name: "mute", value: null })
})

test("typed search commands carry their type", () => {
  assert.deepEqual(C.parse("/album dirt"), { kind: "helper", args: ["play", "--type", "album", "dirt"] })
  assert.deepEqual(C.parse("/song would?"), { kind: "helper", args: ["play", "--type", "track", "would?"] })
})

test("a search command without words asks for them", () => {
  assert.deepEqual(C.parse("/album"), { kind: "error", key: "error.needsArgument", arg: "/album" })
})

test("a plain command given words is refused", () => {
  assert.deepEqual(C.parse("/next song"), { kind: "error", key: "error.noArgument", arg: "/next" })
})

test("unknown commands are named back", () => {
  assert.deepEqual(C.parse("/dance now"), { kind: "error", key: "error.unknownCommand", arg: "/dance" })
})

test("volume: absolute, relative, and bad values", () => {
  assert.deepEqual(C.parse("/vol 40").value, { absolute: 40 })
  assert.deepEqual(C.parse("/vol 40%").value, { absolute: 40 })
  assert.deepEqual(C.parse("/vol +15").value, { relative: 15 })
  assert.deepEqual(C.parse("/v -5").value, { relative: -5 })
  assert.equal(C.parse("/vol 140").key, "error.badVolume")
  assert.equal(C.parse("/vol loud").key, "error.badVolume")
})

test("clampVolume keeps 0 to 100 percent", () => {
  assert.equal(C.clampVolume(0.5, { absolute: 40 }), 0.4)
  assert.equal(C.clampVolume(0.95, { relative: 10 }), 1)
  assert.equal(C.clampVolume(0.03, { relative: -10 }), 0)
  assert.equal(C.clampVolume(0.5, { relative: 15 }), 0.65)
})

test("shuffle toggles or takes on/off", () => {
  assert.equal(C.parse("/shuffle").value, "toggle")
  assert.equal(C.parse("/shuffle on").value, true)
  assert.equal(C.parse("/shuffle OFF").value, false)
  assert.equal(C.parse("/shuffle maybe").key, "error.badChoice")
})

test("repeat cycles or takes a mode in Spotify's names", () => {
  assert.deepEqual(C.parse("/repeat"), { kind: "player", name: "repeat", value: "cycle" })
  assert.equal(C.parse("/repeat all").value, "context")
  assert.equal(C.parse("/repeat Track").value, "track")
  assert.equal(C.parse("/repeat off").value, "off")
  assert.equal(C.parse("/repeat sometimes").key, "error.badChoice")
})

test("nextRepeat steps off, all, track", () => {
  assert.equal(C.nextRepeat("off"), "context")
  assert.equal(C.nextRepeat("context"), "track")
  assert.equal(C.nextRepeat("track"), "off")
  assert.equal(C.nextRepeat(undefined), "off")
})

test("/soloist shows status, sets up in a terminal, or updates", () => {
  assert.deepEqual(C.parse("/soloist"), { kind: "helper", args: ["soloist", "status"] })
  assert.deepEqual(C.parse("/soloist setup"), { kind: "setup" })
  assert.deepEqual(C.parse("/soloist Update"), { kind: "helper", args: ["soloist", "update"] })
  assert.equal(C.parse("/soloist delete").key, "error.badChoice")
})

test("login takes an optional 32-hex client ID", () => {
  assert.deepEqual(C.parse("/login").args, ["login"])
  assert.deepEqual(C.parse("/login 0123456789ABCDEF0123456789abcdef").args, ["login", "0123456789abcdef0123456789abcdef"])
  assert.equal(C.parse("/login nope").key, "error.badClientId")
})

test("account and logout run the helper", () => {
  assert.deepEqual(C.parse("/account").args, ["status"])
  assert.deepEqual(C.parse("/logout").args, ["logout"])
})

test("completion lists names first, then aliases", () => {
  assert.deepEqual(C.complete("/p").map(c => c.name), ["play", "pause", "prev", "playlist"])
  assert.deepEqual(C.complete("/sk").map(c => c.name), ["next"])
  assert.deepEqual(C.complete("/").length, C.COMMANDS.length)
})

test("completion stops once an argument starts, and ignores searches", () => {
  assert.deepEqual(C.complete("/album dirt"), [])
  assert.deepEqual(C.complete("alice"), [])
})

test("Tab completes to the first match, with a space when it takes words", () => {
  assert.equal(C.completeLine("/al"), "/album ")
  assert.equal(C.completeLine("/ne"), "/next")
  assert.equal(C.completeLine("/zzz"), "/zzz")
})

test("/cast lists devices, optionally filtered", () => {
  assert.deepEqual(C.parse("/cast"), { kind: "cast", filter: "" })
  assert.deepEqual(C.parse("/cast living room"), { kind: "cast", filter: "living room" })
  assert.deepEqual(C.parse("/devices"), { kind: "cast", filter: "" })
})

test("filterDevices matches names and unnamed codes, case ignored", () => {
  const devices = [
    { id: "a", name: "", code: "4cf8" },
    { id: "b", name: "Living Room", code: "" },
    { id: "c", name: "lennarchy Soloist", code: "" }
  ]
  assert.deepEqual(C.filterDevices(devices, "").map(d => d.id), ["a", "b", "c"])
  assert.deepEqual(C.filterDevices(devices, "LIVING").map(d => d.id), ["b"])
  assert.deepEqual(C.filterDevices(devices, "4cf").map(d => d.id), ["a"])
  assert.deepEqual(C.filterDevices(devices, "  so  ").map(d => d.id), ["c"])
  assert.deepEqual(C.filterDevices(devices, "kitchen"), [])
})

test("/vol with nothing after it explains the volume, not a search", () => {
  assert.deepEqual(C.parse("/vol"), { kind: "error", key: "error.badVolume", arg: "/vol" })
  assert.deepEqual(C.parse("/album"), { kind: "error", key: "error.needsArgument", arg: "/album" })
})

test("/queue searches for a song to add", () => {
  assert.deepEqual(C.parse("/queue black hole sun"), { kind: "helper", args: ["queue", "black hole sun"] })
  assert.deepEqual(C.parse("/q  rooster "), { kind: "helper", args: ["queue", "rooster"] })
  assert.equal(C.parse("/queue").kind, "error")
})

test("remember keeps the newest copy of a line, up to the limit", () => {
  let h = []
  for (const line of ["/next", "nirvana", "  ", "/next"]) h = C.remember(h, line)
  assert.deepEqual(h, ["nirvana", "/next"])
  for (let i = 0; i < 40; i++) h = C.remember(h, "line " + i)
  assert.equal(h.length, 30)
  assert.equal(h[29], "line 39")
})

test("recall walks back with Up and forward with Down to an empty line", () => {
  const h = ["a", "b", "c"]
  let r = C.recall(h, -1, -1)
  assert.deepEqual(r, { index: 2, text: "c" })
  r = C.recall(h, r.index, -1)
  assert.deepEqual(r, { index: 1, text: "b" })
  assert.deepEqual(C.recall(h, 0, -1), { index: 0, text: "a" })
  assert.deepEqual(C.recall(h, 2, 1), { index: -1, text: "" })
  assert.deepEqual(C.recall(h, -1, 1), { index: -1, text: "" })
  assert.deepEqual(C.recall([], -1, -1), { index: -1, text: "" })
})

test("/browse opens the library, optionally filtered", () => {
  assert.deepEqual(C.parse("/browse"), { kind: "browse", filter: "" })
  assert.deepEqual(C.parse("/library alice"), { kind: "browse", filter: "alice" })
  assert.deepEqual(C.parse("/lib"), { kind: "browse", filter: "" })
})

test("filterItems needs every word in the name or the artist, case ignored", () => {
  const items = [
    { name: "Unplugged", by: "Alice In Chains" },
    { name: "Dirt", by: "Alice In Chains" },
    { name: "Road Trip", by: "cody" }
  ]
  assert.equal(C.filterItems(items, "").length, 3)
  assert.deepEqual(C.filterItems(items, "alice unplug").map(i => i.name), ["Unplugged"])
  assert.deepEqual(C.filterItems(items, "  CHAINS ").map(i => i.name), ["Unplugged", "Dirt"])
  assert.deepEqual(C.filterItems(items, "dirt road"), [])
})

test("windowStart keeps the selected row inside a window of rows", () => {
  assert.equal(C.windowStart(5, 3, 10), 0)
  assert.equal(C.windowStart(100, 0, 10), 0)
  assert.equal(C.windowStart(100, 50, 10), 45)
  assert.equal(C.windowStart(100, 99, 10), 90)
})

test("/welcome and /help open the setup guide", () => {
  assert.deepEqual(C.parse("/welcome"), { kind: "welcome" })
  assert.deepEqual(C.parse("/help"), { kind: "welcome" })
})

test("the setup guide marks each step done from what is set up", () => {
  const steps = C.welcomeSteps({ clientId: true, signedIn: false, soloist: true, soloistReady: false })
  assert.deepEqual(steps.map(s => s.id), ["intro", "app", "signin", "soloist", "key", "done"])
  assert.deepEqual(steps.map(s => s.done), [false, true, false, true, false, false])
})

test("the setup guide opens at the first step not done", () => {
  const at = state => C.welcomeSteps(state)[C.welcomeStart(state)].id
  assert.equal(at({}), "intro")
  assert.equal(at({ clientId: true }), "signin")
  assert.equal(at({ clientId: true, signedIn: true }), "soloist")
  assert.equal(at({ clientId: true, signedIn: true, soloist: true }), "key")
  assert.equal(at({ clientId: true, signedIn: true, soloist: true, soloistReady: true }), "done")
})

test("/like saves the song playing", () => {
  assert.deepEqual(C.parse("/like"), { kind: "helper", args: ["like"] })
})
