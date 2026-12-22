import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.Mpris
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Commands.js" as Commands

// A Spotify icon in the bar that opens one line to type into. "/next",
// "/vol 40" and the other player commands go to Spotify Soloist, the headless
// player, through `soloist ctl`, or to the Spotify app over MPRIS when that is
// what is playing. Anything else is a search, and bin/omaplay plays the best
// match, on Soloist first. Summon it with: omarchy-shell lacuna.omaplay toggle
Panel {
  id: root
  moduleName: "lacuna.omaplay"
  ipcTarget: "lacuna.omaplay"

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  readonly property string helperPath: decodeURIComponent(Qt.resolvedUrl("bin/omaplay").toString().replace(/^file:\/\//, ""))

  // ---- the Spotify app, over MPRIS --------------------------------------------

  readonly property var spotify: {
    var players = Mpris.players ? Mpris.players.values : []
    for (var i = 0; i < players.length; i++) {
      var p = players[i]
      if (p && (String(p.dbusName).indexOf("org.mpris.MediaPlayer2.spotify") === 0 || p.identity === "Spotify")) return p
    }
    return null
  }
  // Volume to come back to after /mute, on the app (0-1) and on Soloist (0-100).
  property real appVolumeBeforeMute: 0.5
  property int soloistVolumeBeforeMute: 50

  // ---- Soloist, as `soloist ctl trace` reports it ------------------------------

  // Set by `omaplay soloist status`; empty while Soloist isn't installed.
  property string soloistBinary: ""
  property real soloistExpires: 0
  property bool soloistRunning: false
  property bool soloistLoggedIn: false
  property bool soloistActive: false
  property string soloistStatus: "idle"
  property string soloistTitle: ""
  property string soloistArtist: ""
  property int soloistVolume: 0
  property bool soloistShuffle: false
  property string soloistRepeat: "off"
  property int traceDelay: 2000

  // Who a player command goes to: Soloist while it is the active device, else
  // the app if it is open, else whatever device is playing, through the Web
  // API ("remote"). With nothing playing, remote play starts Soloist.
  readonly property string target: soloistLoggedIn && soloistActive ? "soloist" : (spotify ? "app" : "remote")

  // What a remote device plays, read through the Web API when the panel opens.
  property string remoteNow: ""

  readonly property string nowPlaying: {
    if (target === "remote") return remoteNow
    var title = target === "soloist" ? soloistTitle : (spotify ? spotify.trackTitle || "" : "")
    var artist = target === "soloist" ? soloistArtist : (spotify ? spotify.trackArtist || "" : "")
    if (title === "") return ""
    return artist !== "" ? strings.t("nowPlaying").arg(title).arg(artist) : title
  }

  // ---- casting ----------------------------------------------------------------

  // [{ id, name, code, type, active }] from `omaplay devices`; the picker is
  // open while it holds any. The field filters it.
  property var castDevices: []
  readonly property bool picking: castDevices.length > 0

  function deviceGlyph(type) {
    var glyphs = {
      Computer: "\u{F0379}", Smartphone: "\u{F011C}", Tablet: "\u{F04F6}", TV: "\u{F0502}",
      AVR: "\u{F0030}", STB: "\u{F0502}", CastVideo: "\u{F0118}", CastAudio: "\u{F0118}",
      Automobile: "\u{F010B}", GameConsole: "\u{F0297}"
    }
    return glyphs[type] || "\u{F04C3}"
  }

  function deviceName(device) {
    return device.name !== "" ? device.name : strings.t("cast.unnamed").arg(device.code)
  }

  function showDevices(devices, filter) {
    var list = Array.isArray(devices) ? devices : []
    if (list.length === 0) { say(strings.t("cast.none"), true); return }
    var matches = Commands.filterDevices(list, filter)
    // "/cast living room" with one match casts straight away.
    if (filter !== "" && matches.length === 1) { castTo(matches[0]); return }
    say("", false)
    root.castDevices = list
    root.selectedIndex = 0
    if (panel.loadedContent) panel.loadedContent.field.text = filter
  }

  function stopPicking() {
    root.castDevices = []
    root.selectedIndex = 0
    if (panel.loadedContent) panel.loadedContent.field.text = ""
  }

  function castTo(device) {
    root.castDevices = []
    // A failed cast must not leave the filter behind, where Return would search for it.
    if (panel.loadedContent) panel.loadedContent.field.text = ""
    runHelper(["cast", device.id])
  }

  // ---- browsing the library ---------------------------------------------------

  // Levels from `omaplay library` and `omaplay open`, deepest last; each is
  // { title, context, items, filter, selected }, the last two kept so going
  // back finds the row it left. Items are { kind, id, name, by, uri }.
  property var browseStack: []
  readonly property bool browsing: browseStack.length > 0
  readonly property var browseLevel: browsing ? browseStack[browseStack.length - 1] : null
  property string browseFilter: ""
  readonly property int maxRows: 10

  function itemGlyph(kind) {
    var glyphs = { liked: "\u{F02D1}", playlist: "\u{F0CB8}", album: "\u{F0025}", artist: "\u{F0803}", track: "\u{F075A}" }
    return glyphs[kind] || "\u{F075A}"
  }

  function enterLevel(title, context, items, filter) {
    var list = Array.isArray(items) ? items : []
    if (list.length === 0) { say(strings.t("browse.empty"), true); return }
    var stack = root.browseStack.slice()
    if (stack.length > 0) {
      stack[stack.length - 1].filter = panel.loadedContent ? panel.loadedContent.field.text : ""
      stack[stack.length - 1].selected = root.selectedIndex
    }
    stack.push({ title: title, context: context, items: list, filter: "", selected: 0 })
    root.browseStack = stack
    say("", false)
    if (panel.loadedContent) panel.loadedContent.field.text = filter
    root.selectedIndex = 0
  }

  // Backspace on an empty filter: up one level, or out of the library.
  function leaveLevel() {
    var stack = root.browseStack.slice(0, -1)
    root.browseStack = stack
    say("", false)
    var parent = stack.length > 0 ? stack[stack.length - 1] : null
    if (panel.loadedContent) panel.loadedContent.field.text = parent ? parent.filter : ""
    root.selectedIndex = parent ? parent.selected : 0
  }

  // Enter opens the item; Shift+Enter, or Enter on a song, plays it.
  // Opening shows the copy saved last time at once, if there is one.
  function chooseItem(item, playNow) {
    if (item.kind === "track") runHelper(["start", root.browseLevel.context, item.uri])
    else if (playNow) runHelper(["start", item.uri])
    else runHelper(["open", item.kind, item.id, "--cached"], false, item.kind === "liked" ? strings.t("browse.liked") : item.name)
  }

  function libraryItems(items) {
    var liked = strings.t("browse.liked")
    return (Array.isArray(items) ? items : []).map(function(i) {
      return i.kind === "liked" ? Object.assign({}, i, { name: liked }) : i
    })
  }

  // A background load finished: put its items in the level showing context
  // ("" for the library), keeping the filter and the selected row.
  function refreshLevel(context, items) {
    if (!Array.isArray(items)) return
    var stack = root.browseStack.slice()
    var at = -1
    for (var i = 0; i < stack.length; i++) if (stack[i].context === context) at = i
    if (at < 0) return
    var current = at === stack.length - 1 && panel.loadedContent
    var filter = current ? panel.loadedContent.field.text : ""
    var before = current ? Commands.filterItems(stack[at].items, filter) : []
    var selected = before.length > 0 ? before[Util.clamp(root.selectedIndex, 0, before.length - 1)].uri : ""
    stack[at] = Object.assign({}, stack[at], { items: items })
    root.browseStack = stack
    if (!current) return
    var after = Commands.filterItems(items, filter)
    var found = after.findIndex(function(item) { return item.uri === selected })
    root.selectedIndex = found >= 0 ? found : Util.clamp(root.selectedIndex, 0, Math.max(0, after.length - 1))
  }

  function entityName(entity) {
    var d = entity && entity.decorations
    return d && d.identity && d.identity.name ? String(d.identity.name).slice(0, 300) : ""
  }

  function entityCreators(entity) {
    var creators = entity && entity.decorations && entity.decorations.creators
    if (!Array.isArray(creators)) return ""
    return creators.slice(0, 10).map(function(c) { return entityName(c && c.entity) })
      .filter(function(name) { return name !== "" }).join(", ").slice(0, 300)
  }

  function applyItem(item) {
    soloistTitle = entityName(item)
    soloistArtist = entityCreators(item)
  }

  function applyOptions(options) {
    if (!options) return
    soloistShuffle = options.shuffle === true
    if (["off", "context", "track"].indexOf(options.repeat) >= 0) soloistRepeat = options.repeat
  }

  // One line of `soloist ctl trace`: "<unix ms> <event json>".
  function traceLine(line) {
    var space = line.indexOf(" ")
    if (space < 0) return
    var event = null
    try { event = JSON.parse(line.slice(space + 1)) } catch (e) { return }
    if (!event || typeof event.type !== "string") return
    root.traceDelay = 2000
    if (event.type === "auth_state") {
      soloistLoggedIn = event.logged_in === true
      soloistActive = event.is_active === true
    } else if (event.type === "playback_state") {
      soloistStatus = String(event.status || "idle")
      applyItem(event.item)
      if (typeof event.volume === "number") soloistVolume = Util.clamp(Math.round(event.volume), 0, 100)
      soloistActive = event.is_active === true
      applyOptions(event.options)
    } else if (event.type === "track_changed") applyItem(event.item)
    else if (event.type === "playback_changed") soloistStatus = String(event.status || "idle")
    else if (event.type === "volume_changed" && typeof event.volume === "number") soloistVolume = Util.clamp(Math.round(event.volume), 0, 100)
    else if (event.type === "device_changed") soloistActive = event.is_active === true
    else if (event.type === "options_changed") applyOptions(event.options)
  }

  function resetSoloist() {
    soloistLoggedIn = false
    soloistActive = false
    soloistStatus = "idle"
    soloistTitle = ""
    soloistArtist = ""
  }

  // Runs only while Soloist is installed. It ends when Soloist stops; after a
  // wait that doubles up to a minute, Omaplay looks for soloist on PATH again,
  // since the user may have moved or replaced it, and starts it from there.
  Process {
    id: trace
    command: [root.soloistBinary, "ctl", "trace"]
    running: root.soloistBinary !== ""
    stdout: SplitParser { onRead: function(line) { root.traceLine(line) } }
    onRunningChanged: {
      if (running) return
      root.resetSoloist()
      if (root.soloistBinary === "") return
      traceRetry.interval = root.traceDelay
      traceRetry.restart()
      root.traceDelay = Math.min(root.traceDelay * 2, 60000)
    }
  }

  Timer {
    id: traceRetry
    onTriggered: root.runHelper(["soloist", "status"], true)
  }

  function applySoloistStatus(result) {
    root.soloistBinary = result.installed ? String(result.binary || "") : ""
    root.soloistExpires = Number(result.expires) || 0
    root.soloistRunning = result.running === true
    if (root.soloistBinary !== "" && !trace.running) trace.running = true
  }

  // Whole days until Spotify retires the installed build; -1 without one.
  function soloistDaysLeft() {
    if (root.soloistExpires <= 0) return -1
    return Math.floor((root.soloistExpires * 1000 - Date.now()) / 86400000)
  }

  Component.onCompleted: {
    runHelper(["soloist", "status"], true)
    runHelper(["status"], true)
  }

  // ---- the setup guide ----------------------------------------------------------

  // From `omaplay status`.
  property bool clientIdSaved: false
  property bool signedIn: false
  // The guide stays where it was while the panel closes and opens again,
  // as it does for the browser sign-in, until Esc or its last page.
  property bool welcoming: false
  property bool welcomeOffered: false
  property int welcomePage: 0
  readonly property var welcomeSteps: Commands.welcomeSteps(welcomeState())
  readonly property var welcomeStep: welcomeSteps[Util.clamp(welcomePage, 0, welcomeSteps.length - 1)]
  readonly property string soloistPage: "https://developer.spotify.com/personal/documentation/soloist/reference/downloads-and-updates"
  // Unpacks the soloist program from the build Spotify's page downloads.
  readonly property string soloistInstall: "mkdir -p ~/.local/bin && tar -xzf ~/Downloads/soloist_release_*.tar.gz -C ~/.local/bin soloist"

  function welcomeState() {
    return {
      clientId: root.clientIdSaved, signedIn: root.signedIn,
      soloist: root.soloistBinary !== "", soloistReady: root.soloistRunning && root.soloistLoggedIn
    }
  }

  function welcomeIndex(id) {
    return root.welcomeSteps.findIndex(function(step) { return step.id === id })
  }

  function applyStatus(result) {
    root.clientIdSaved = result.clientId === true
    root.signedIn = result.signedIn === true
    // The first time Omaplay is opened without an app of its own, the guide opens.
    if (!root.clientIdSaved && !root.welcomeOffered) startWelcome()
  }

  function startWelcome() {
    root.welcomeOffered = true
    root.castDevices = []
    root.browseStack = []
    root.welcomePage = Commands.welcomeStart(welcomeState())
    root.welcoming = true
    say("", false)
    if (panel.loadedContent) panel.loadedContent.field.text = ""
  }

  function endWelcome() {
    root.welcoming = false
    say("", false)
    if (panel.loadedContent) panel.loadedContent.field.text = ""
  }

  function welcomeMove(step) {
    var page = root.welcomePage + step
    if (page < 0 || page >= root.welcomeSteps.length) return
    root.welcomePage = page
    say("", false)
    if (panel.loadedContent) panel.loadedContent.field.text = ""
  }

  // What Enter does on each page: the step itself, or on to the next page
  // once it is done.
  function welcomeHint() {
    var step = root.welcomeStep
    if (step.id === "done") return strings.t("welcome.enter.finish")
    // Set up and running, but not paired yet: the page says how to pair.
    if (step.done || step.id === "intro" || (step.id === "key" && root.soloistRunning)) return strings.t("welcome.enter.next")
    if (step.id === "app") return strings.t("welcome.enter.dashboard")
    if (step.id === "signin") return strings.t("welcome.enter.signin")
    if (step.id === "soloist") return strings.t("welcome.enter.download")
    return strings.t("welcome.enter.setup")
  }

  function welcomeEnter(text) {
    var step = root.welcomeStep
    var typed = String(text || "").trim()
    if (step.id === "done") { endWelcome(); return }
    // A pasted Client ID saves it and signs in at once.
    if (step.id === "app" && typed !== "") {
      root.welcomePage++
      runHelper(["login", typed.toLowerCase()])
      return
    }
    if (step.done || step.id === "intro" || (step.id === "key" && root.soloistRunning)) { welcomeMove(1); return }
    if (step.id === "app") runHelper(["login"])
    else if (step.id === "signin") {
      if (!root.clientIdSaved) { welcomeMove(-1); return }
      runHelper(["login"])
    } else if (step.id === "soloist") {
      Quickshell.execDetached(["xdg-open", root.soloistPage])
      Quickshell.execDetached(["wl-copy", root.soloistInstall])
      say(strings.t("welcome.copied"), false)
    } else if (step.id === "key") {
      if (root.soloistBinary === "") { welcomeMove(-1); return }
      setupSoloist()
    }
  }

  function setupSoloist() {
    // The launcher runs its argument through bash, so quote the path for it.
    var quoted = "'" + root.helperPath.replace(/'/g, "'\\''") + "'"
    Quickshell.execDetached(["omarchy-launch-floating-terminal-with-presentation", quoted + " soloist setup"])
    if (panel.loadedContent) panel.loadedContent.field.text = ""
    root.close()
  }

  // ---- the panel line ---------------------------------------------------------

  // The line under the field: what a command said, or what is playing.
  property string message: ""
  property bool messageIsError: false
  property bool busy: false
  property int selectedIndex: 0

  property string castFilter: ""
  // Lines typed this session; historyIndex is the one shown, -1 while typing.
  property var history: []
  property int historyIndex: -1
  property bool recalling: false
  property int jobSerial: 0
  // Counts openings, so a result that arrives after the panel closed or
  // opened again can tell it is out of date.
  property int openSerial: 0
  property var loginJob: null

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  onOpenedChanged: {
    if (!opened) { root.castDevices = []; root.browseStack = []; return }
    root.openSerial++
    // The guide's steps may have been done meanwhile, in the browser or a terminal.
    if (root.welcoming) {
      runHelper(["status"], true)
      runHelper(["soloist", "status"], true)
    }
    if (root.target === "remote") runHelper(["now"], true)
    message = ""
    messageIsError = false
    selectedIndex = 0
    if (panel.loadedContent) panel.loadedContent.field.selectAll()
    // Setup runs in a terminal, so look again for a Soloist it installed.
    if (root.soloistBinary === "" && !root.welcoming) runHelper(["soloist", "status"], true)
    var days = soloistDaysLeft()
    if (days >= 0 && days <= 14) say(strings.tn("warn.soloistExpiring", days).arg(Commons.I18n.formatNumber(days)), false)
    else if (root.soloistExpires > 0 && days < 0) say(strings.t("warn.soloistExpired"), true)
  }

  function say(text, isError) {
    message = text
    messageIsError = isError === true
  }

  function done() {
    if (panel.loadedContent) panel.loadedContent.field.text = ""
    root.close()
  }

  // ---- running a line -------------------------------------------------------

  function recall(step) {
    var r = Commands.recall(root.history, root.historyIndex, step)
    root.recalling = true
    root.historyIndex = r.index
    panel.loadedContent.field.text = r.text
    panel.loadedContent.field.cursorPosition = r.text.length
    root.recalling = false
  }

  function submit(text) {
    root.history = Commands.remember(root.history, text)
    root.historyIndex = -1
    var options = Commands.complete(text)
    var parsed = Commands.parse(text)
    // "/pa" with the list open means the highlighted command.
    if (options.length > 0 && parsed.kind === "error" && parsed.key === "error.unknownCommand") {
      var command = options[Util.clamp(selectedIndex, 0, options.length - 1)]
      if (command.arg !== "none") {
        panel.loadedContent.field.text = "/" + command.name + " "
        return
      }
      parsed = Commands.parse("/" + command.name)
    }
    if (parsed.kind === "none") return
    if (parsed.kind === "error") { say(strings.t(parsed.key).arg(parsed.arg), true); return }
    if (parsed.kind === "player") { runPlayer(parsed.name, parsed.value); return }
    if (parsed.kind === "browse") {
      root.browseFilter = parsed.filter
      runHelper(["library", "--cached"])
      return
    }
    if (parsed.kind === "cast") {
      root.castFilter = parsed.filter
      runHelper(["devices"])
      return
    }
    if (parsed.kind === "setup") { setupSoloist(); return }
    if (parsed.kind === "welcome") { startWelcome(); return }
    runHelper(parsed.args)
  }

  function runPlayer(name, value) {
    if (root.target === "soloist") runOnSoloist(name, value)
    else if (root.target === "app") runOnApp(name, value)
    else runOnRemote(name, value)
  }

  function runOnRemote(name, value) {
    if (name === "repeat") { runHelper(value === "cycle" ? ["repeat"] : ["repeat", value]); return }
    var args = [name]
    if (name === "vol") args = ["volume", value.absolute !== undefined ? String(value.absolute) : (value.relative < 0 ? "" : "+") + value.relative]
    else if (name === "shuffle") args = ["shuffle", value === "toggle" ? "toggle" : (value ? "on" : "off")]
    runHelper(["player"].concat(args))
  }

  function runOnSoloist(name, value) {
    var args = null
    if (name === "play" || name === "pause" || name === "next" || name === "prev") args = [name]
    else if (name === "toggle") args = [root.soloistStatus === "playing" ? "pause" : "play"]
    else if (name === "shuffle") args = ["shuffle", (value === "toggle" ? !root.soloistShuffle : value) ? "on" : "off"]
    else if (name === "repeat") args = ["repeat", value === "cycle" ? Commands.nextRepeat(root.soloistRepeat) : value]
    else if (name === "vol") args = ["volume", String(Math.round(Commands.clampVolume(root.soloistVolume / 100, value) * 100))]
    else if (name === "mute" && root.soloistVolume > 0) {
      root.soloistVolumeBeforeMute = root.soloistVolume
      args = ["volume", "0"]
    } else args = ["volume", String(root.soloistVolumeBeforeMute > 0 ? root.soloistVolumeBeforeMute : 50)]
    runHelper(["soloist", "ctl"].concat(args))
  }

  function runOnApp(name, value) {
    var p = root.spotify
    // The app ignores MPRIS loop changes, so repeat goes through the Web API.
    if (name === "repeat") { runHelper(value === "cycle" ? ["repeat"] : ["repeat", value]); return }
    if (name === "play") p.play()
    else if (name === "pause") p.pause()
    else if (name === "toggle") p.togglePlaying()
    else if (name === "next") p.next()
    else if (name === "prev") p.previous()
    else if (name === "shuffle") {
      if (!p.shuffleSupported) { say(strings.t("error.unsupported"), true); return }
      p.shuffle = value === "toggle" ? !p.shuffle : value
    } else {
      if (!p.volumeSupported) { say(strings.t("error.unsupported"), true); return }
      if (name === "mute" && p.volume > 0) { root.appVolumeBeforeMute = p.volume; p.volume = 0 }
      else if (name === "mute" || name === "unmute") p.volume = root.appVolumeBeforeMute > 0 ? root.appVolumeBeforeMute : 0.5
      else if (name === "vol") p.volume = Commands.clampVolume(p.volume, value)
    }
    done()
  }

  // quiet: a background check that neither shows "working" nor reports.
  function runHelper(args, quiet, title) {
    // A new sign-in replaces one still waiting on the browser.
    if (args[0] === "login" && root.loginJob) root.loginJob.running = false
    if (quiet === true) {
      helperJob.createObject(root, { args: args, serial: -1, openedAs: root.openSerial })
      return
    }
    root.jobSerial++
    var job = helperJob.createObject(root, { args: args, serial: root.jobSerial, openedAs: root.openSerial, title: title || "" })
    if (args[0] === "login") root.loginJob = job
    root.busy = true
    say(strings.t(args[0] === "login" ? "status.signingIn" : "status.working"), false)
  }

  function helperFinished(job, output) {
    if (job === root.loginJob) root.loginJob = null
    var result = null
    try { result = JSON.parse(String(output || "").trim()) } catch (e) {}
    if (job.serial === -1) {
      if (result && result.ok && job.args[0] === "soloist") applySoloistStatus(result)
      if (result && result.ok && job.args[0] === "status") applyStatus(result)
      if (result && result.ok && job.args[0] === "library") refreshLevel("", libraryItems(result.items))
      if (result && result.ok && job.args[0] === "open") refreshLevel(String(result.context || ""), result.items)
      if (result && result.ok && job.args[0] === "now") {
        var line = result.title ? (result.by ? strings.t("nowPlaying").arg(result.title).arg(result.by) : result.title) : ""
        root.remoteNow = line !== "" && result.device ? strings.t("nowPlayingOn").arg(line).arg(result.device) : line
      }
      return
    }
    // Only the latest request speaks; an older one finishing late stays quiet.
    if (job.serial !== root.jobSerial) return
    root.busy = false
    if (!result || typeof result !== "object") { report(strings.t("error.helper"), true); return }
    if (!result.ok) {
      // A mistyped Client ID: back to the page that asks for it.
      if (root.welcoming && job.args[0] === "login" && result.error === "bad_client_id") root.welcomePage = welcomeIndex("app")
      report(errorText(result), true)
      return
    }

    var command = job.args[0]
    // Signing in finishes in the browser, often with the panel closed.
    if (command === "login" && result.dashboard) {
      // The guide's page already says what to do on the dashboard.
      if (!root.welcoming) report(strings.t("status.makeApp"), false)
      else say("", false)
      return
    }
    if (command === "login") {
      root.clientIdSaved = true
      root.signedIn = true
      if (root.welcoming) root.welcomePage = Commands.welcomeStart(welcomeState())
      report(strings.t("status.signedIn"), false, true)
      return
    }
    // The panel closed or opened again since this started: closing it or
    // showing a list now would land on what the user is doing next.
    if (!root.opened || job.openedAs !== root.openSerial) return
    if ((command === "play" || command === "start") && result.unavailable !== undefined) {
      done()
      report(strings.t("status.castUnavailable").arg(String(result.unavailable)), false, true)
      return
    }
    if (command === "play" || command === "start" || command === "repeat" || command === "player" || command === "cast") { done(); return }
    var cached = job.args.indexOf("--cached") >= 0
    // The saved copy shows at once while Spotify is asked again quietly;
    // with none saved yet, the panel waits for Spotify.
    if (command === "library" && cached && !Array.isArray(result.items)) { runHelper(["library"]); return }
    if (command === "library") {
      enterLevel("", "", libraryItems(result.items), root.browseFilter)
      if (cached) runHelper(["library"], true)
      return
    }
    if (command === "open" && cached && !Array.isArray(result.items)) {
      runHelper(job.args.slice(0, 3), false, job.title)
      return
    }
    if (command === "open") {
      enterLevel(job.title, String(result.context || ""), result.items, "")
      if (cached && !result.fresh) runHelper(job.args.slice(0, 3), true)
      return
    }
    if (command === "like") {
      var liked = result.by ? strings.t("nowPlaying").arg(result.title).arg(result.by) : result.title
      if (panel.loadedContent) panel.loadedContent.field.text = ""
      report(strings.t("status.liked").arg(liked), false)
      return
    }
    if (command === "queue") {
      var queued = result.by ? strings.t("nowPlaying").arg(result.title).arg(result.by) : result.title
      if (panel.loadedContent) panel.loadedContent.field.text = ""
      report(strings.t("status.queued").arg(queued), false)
      return
    }
    if (command === "devices") { showDevices(result.devices, root.castFilter); return }
    if (command === "logout") { report(strings.t("status.signedOut"), false); return }
    if (command === "status") {
      applyStatus(result)
      if (!result.signedIn) report(strings.t(result.clientId ? "status.notSignedIn" : "error.client_id"), false)
      else report(strings.tn("status.daysLeft", result.daysLeft).arg(Commons.I18n.formatNumber(result.daysLeft)), false)
      return
    }
    if (command === "soloist" && job.args[1] === "ctl") { done(); return }
    if (command === "soloist" && result.download) {
      report(strings.t("status.soloistDownload").arg(String(result.binary || "")), false)
      return
    }
    if (command === "soloist") {
      applySoloistStatus(result)
      report(soloistText(result), false)
    }
  }

  function soloistText(result) {
    if (!result.installed) return strings.t("status.soloistMissing")
    if (!result.running) return strings.t(soloistDaysLeft() < 0 ? "warn.soloistExpired" : "status.soloistStopped")
    if (!root.soloistLoggedIn) return strings.t("status.soloistUnpaired").arg(result.version)
    var days = Math.max(0, soloistDaysLeft())
    return strings.tn("status.soloistReady", days).arg(Commons.I18n.formatNumber(days)).arg(result.version)
  }

  function errorText(result) {
    var key = "error." + String(result.error || "")
    var detail = String(result.detail || result.error || "").slice(0, 300)
    var text = strings.t(key)
    if (text === key) return strings.t("error.other").arg(detail)
    return text.indexOf("%1") >= 0 ? text.arg(detail) : text
  }

  // In the panel if it is open; a notification if it was closed meanwhile.
  // notifyClosed: also tell the user when the panel is closed, as errors do.
  function report(text, isError, notifyClosed) {
    if (root.opened) say(text, isError)
    else if (isError || notifyClosed === true) Quickshell.execDetached(["notify-send", "Omaplay", markupFree(text)])
  }

  // Notification daemons read Pango markup; text from Spotify or Soloist is not markup.
  function markupFree(text) {
    return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
  }

  Component {
    id: helperJob

    Process {
      id: job
      property var args: []
      property int serial: 0
      property int openedAs: 0
      property string title: ""
      property bool exited: false
      property bool streamed: false

      function finishIfDone() {
        if (exited && streamed) job.destroy()
      }

      command: [root.helperPath].concat(args)
      running: true
      stdout: StdioCollector {
        waitForEnd: true
        onStreamFinished: {
          root.helperFinished(job, text)
          job.streamed = true
          job.finishIfDone()
        }
      }
      onExited: {
        job.exited = true
        job.finishIfDone()
      }
    }
  }

  // ---- bar icon -------------------------------------------------------------

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\u{F04C7}"
    tooltipText: root.nowPlaying !== "" ? root.nowPlaying : "Omaplay"
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.MiddleButton) root.runPlayer("toggle", null)
      else root.toggle()
    }
  }

  // ---- panel ----------------------------------------------------------------

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: panel.loadedContent
    contentWidth: panel.fittedContentWidth(Style.space(root.welcoming ? 460 : 380))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight)

    content: FocusScope {
      id: scope
      property alias field: field
      readonly property var options: Commands.complete(field.text)
      readonly property var devices: root.picking ? Commands.filterDevices(root.castDevices, field.text) : []
      readonly property var items: root.browsing ? Commands.filterItems(root.browseLevel.items, field.text) : []
      // One list: devices while picking where to cast, the library while
      // browsing, else command completions. Each row is { lead, label, detail, accent }.
      readonly property var rows: root.welcoming ? [] : root.browsing
        ? items.map(function(i) {
            return { lead: root.itemGlyph(i.kind), label: i.name, detail: i.by, accent: false }
          })
        : root.picking
        ? devices.map(function(d) {
            return { lead: root.deviceGlyph(d.type), label: root.deviceName(d),
                     detail: d.active ? strings.t("cast.playing") : "", accent: d.active }
          })
        : options.map(function(c) {
            return { lead: "", label: "/" + c.name + (c.hint !== "" ? " " + c.hint : ""),
                     detail: strings.t("command." + c.name), accent: false }
          })

      // Only maxRows show at a time, scrolled to keep the selected one in view.
      readonly property int firstRow: Commands.windowStart(rows.length, root.selectedIndex, root.maxRows)
      readonly property var shownRows: rows.slice(firstRow, firstRow + root.maxRows)

      function choose(playNow) {
        if (root.browsing) {
          if (items.length > 0) root.chooseItem(items[Util.clamp(root.selectedIndex, 0, items.length - 1)], playNow === true)
        } else if (root.picking) {
          if (devices.length > 0) root.castTo(devices[Util.clamp(root.selectedIndex, 0, devices.length - 1)])
        } else if (root.welcoming) root.welcomeEnter(field.text)
        else root.submit(field.text)
      }

      function move(step) {
        if (rows.length > 0) root.selectedIndex = (root.selectedIndex + step + rows.length) % rows.length
      }
      implicitHeight: column.implicitHeight
      anchors.fill: parent

      Column {
        id: column
        width: parent.width
        spacing: Style.spacing.md

        TextField {
          id: field
          width: parent.width
          focus: true
          // In the guide, the field holds the page's title; only the app's
          // page takes typing, for its Client ID.
          readOnly: root.welcoming && root.welcomeStep.id !== "app"
          placeholderText: root.welcoming
            ? strings.t(root.welcomeStep.id === "app" ? "welcome.app.placeholder" : "welcome." + (root.welcomeStep.id === "done" ? "finish" : root.welcomeStep.id) + ".title")
            : root.browsing ? (root.browseLevel.title || strings.t("browse.placeholder"))
            : strings.t(root.picking ? "cast.placeholder" : "placeholder")
          foreground: Commons.Color.popups.text
          onTextChanged: {
            root.selectedIndex = 0
            if (!root.recalling) root.historyIndex = -1
          }
          // Escape leaves the guide or the device list first, then the panel.
          Keys.onEscapePressed: {
            if (root.welcoming) root.endWelcome()
            else if (root.picking) root.stopPicking()
            else root.close()
          }
          Keys.onReturnPressed: function(event) { scope.choose((event.modifiers & Qt.ShiftModifier) !== 0) }
          Keys.onEnterPressed: function(event) { scope.choose((event.modifiers & Qt.ShiftModifier) !== 0) }
          Keys.onTabPressed: function(event) {
            if (root.welcoming) root.welcomeMove(1)
            else if (!root.picking && !root.browsing && scope.options.length > 0) {
              var c = scope.options[Util.clamp(root.selectedIndex, 0, scope.options.length - 1)]
              text = "/" + c.name + (c.arg === "none" ? "" : " ")
            }
            event.accepted = true
          }
          // On an empty line, or while going through them, Up and Down recall
          // earlier lines; otherwise they move through the list.
          Keys.onUpPressed: {
            if (root.welcoming) return
            if (!root.picking && !root.browsing && (text === "" || root.historyIndex >= 0)) root.recall(-1)
            else scope.move(-1)
          }
          Keys.onDownPressed: {
            if (root.welcoming) return
            if (!root.picking && !root.browsing && root.historyIndex >= 0) root.recall(1)
            else scope.move(1)
          }
          // Alt and Super chords are shortcuts, never text.
          Keys.onPressed: function(event) {
            if (event.modifiers & (Qt.AltModifier | Qt.MetaModifier)) event.accepted = true
            // In the guide, Left and Right turn the page, in reading order;
            // with a Client ID typed they move the cursor in it instead.
            else if (root.welcoming && text === "" && (event.key === Qt.Key_Left || event.key === Qt.Key_Right)) {
              root.welcomeMove(Util.readingKey(event) === Qt.Key_Right ? 1 : -1)
              event.accepted = true
            }
            else if (event.key === Qt.Key_Backspace && root.browsing && text === "") {
              root.leaveLevel()
              event.accepted = true
            }
          }
        }

        // The guide's page: where it is, what this step is for, and the keys.
        Column {
          width: parent.width
          visible: root.welcoming
          spacing: Style.spacing.sm

          Row {
            spacing: Style.space(8)
            visible: root.welcomeStep.id !== "intro" && root.welcomeStep.id !== "done"
            Text {
              textFormat: Text.PlainText
              text: strings.t("welcome.step").arg(Commons.I18n.formatNumber(root.welcomePage))
                .arg(Commons.I18n.formatNumber(root.welcomeSteps.length - 2))
              color: Qt.darker(Commons.Color.popups.text, 1.6)
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
            }
            Text {
              visible: root.welcomeStep.done
              textFormat: Text.PlainText
              text: "\u{F012C} " + strings.t("welcome.done")
              color: Commons.Color.accent
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
            }
          }

          Text {
            width: parent.width
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            lineHeight: 1.15
            text: strings.t("welcome." + (root.welcomeStep.id === "done" ? "finish" : root.welcomeStep.id) + ".body")
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
          }

          // The command that unpacks Soloist, to run in a terminal.
          Rectangle {
            visible: root.welcomeStep.id === "soloist"
            width: parent.width
            height: command.implicitHeight + Style.space(12)
            radius: Style.space(4)
            color: Qt.rgba(Commons.Color.popups.text.r, Commons.Color.popups.text.g, Commons.Color.popups.text.b, 0.06)
            Text {
              id: command
              anchors.verticalCenter: parent.verticalCenter
              x: Style.space(8)
              width: parent.width - Style.space(16)
              textFormat: Text.PlainText
              wrapMode: Text.WrapAnywhere
              text: root.soloistInstall
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
            }
          }

          Text {
            width: parent.width
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            text: root.welcomeHint() + "   " + strings.t("welcome.keys")
            color: Qt.darker(Commons.Color.popups.text, 1.6)
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
          }
        }

        Column {
          width: parent.width
          visible: scope.rows.length > 0

          Repeater {
            model: scope.shownRows

            Rectangle {
              id: row
              required property var modelData
              required property int index
              readonly property bool selected: index + scope.firstRow === root.selectedIndex
              width: parent.width
              height: rowText.implicitHeight + Style.space(8)
              radius: Style.space(4)
              color: selected ? Qt.rgba(Commons.Color.accent.r, Commons.Color.accent.g, Commons.Color.accent.b, 0.18) : "transparent"

              Row {
                id: rowText
                anchors.verticalCenter: parent.verticalCenter
                x: Style.space(6)
                width: parent.width - Style.space(12)
                spacing: Style.space(8)

                Text {
                  id: lead
                  visible: row.modelData.lead !== ""
                  textFormat: Text.PlainText
                  text: row.modelData.lead
                  color: row.selected || row.modelData.accent ? Commons.Color.accent : Commons.Color.popups.text
                  font.family: Style.font.family
                  font.pixelSize: Style.font.bodySmall
                }
                // Long names cut off with an ellipsis, leaving room for the detail.
                Text {
                  id: name
                  width: Math.min(implicitWidth, rowText.width * 0.65)
                  elide: Text.ElideRight
                  textFormat: Text.PlainText
                  text: row.modelData.label
                  color: row.selected ? Commons.Color.accent : Commons.Color.popups.text
                  font.family: Style.font.family
                  font.pixelSize: Style.font.bodySmall
                }
                Text {
                  width: Math.max(0, rowText.width - name.width - (lead.visible ? lead.implicitWidth + rowText.spacing : 0) - rowText.spacing)
                  elide: Text.ElideRight
                  textFormat: Text.PlainText
                  text: row.modelData.detail
                  color: row.modelData.accent ? Commons.Color.accent : Qt.darker(Commons.Color.popups.text, 1.6)
                  font.family: Style.font.family
                  font.pixelSize: Style.font.bodySmall
                }
              }

              MouseArea {
                anchors.fill: parent
                onClicked: {
                  root.selectedIndex = row.index + scope.firstRow
                  scope.choose()
                  field.forceActiveFocus()
                }
              }
            }
          }
        }

        Text {
          width: parent.width
          visible: text !== ""
          textFormat: Text.PlainText
          wrapMode: Text.Wrap
          text: root.message !== "" ? root.message : (root.welcoming ? "" : root.nowPlaying)
          color: root.messageIsError ? Commons.Color.urgent
            : (root.message !== "" ? Commons.Color.popups.text : Qt.darker(Commons.Color.popups.text, 1.6))
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
          opacity: root.busy ? 0.7 : 1
        }
      }
    }
  }
}
