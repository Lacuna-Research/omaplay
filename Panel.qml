import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.Mpris
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "Commands.js" as Commands

// A Spotify icon in the bar that opens one line to type into. "/next",
// "/vol 40" and the other player commands go straight to the Spotify app over
// MPRIS; anything else is a search, and bin/omaspot plays the best match
// through the Web API. Summon it with: omarchy-shell lacuna.omaspot toggle
Panel {
  id: root
  moduleName: "lacuna.omaspot"
  ipcTarget: "lacuna.omaspot"

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  readonly property string helperPath: decodeURIComponent(Qt.resolvedUrl("bin/omaspot").toString().replace(/^file:\/\//, ""))

  readonly property var spotify: {
    var players = Mpris.players ? Mpris.players.values : []
    for (var i = 0; i < players.length; i++) {
      var p = players[i]
      if (p && (String(p.dbusName).indexOf("org.mpris.MediaPlayer2.spotify") === 0 || p.identity === "Spotify")) return p
    }
    return null
  }
  readonly property string nowPlaying: spotify && spotify.trackTitle
    ? (spotify.trackArtist ? strings.t("nowPlaying").arg(spotify.trackTitle).arg(spotify.trackArtist) : spotify.trackTitle)
    : ""

  // The line under the field: what a command said, or what is playing.
  property string message: ""
  property bool messageIsError: false
  property bool busy: false
  property int selectedIndex: 0
  // Volume to come back to after /mute.
  property real volumeBeforeMute: 0.5

  property int jobSerial: 0
  property var loginJob: null

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  onOpenedChanged: {
    if (!opened) return
    message = ""
    messageIsError = false
    selectedIndex = 0
    if (panel.loadedContent) panel.loadedContent.field.selectAll()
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

  function submit(text) {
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
    runHelper(parsed.args)
  }

  function runPlayer(name, value) {
    var p = root.spotify
    if (!p) { say(strings.t("error.notRunning"), true); return }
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
      if (name === "mute" && p.volume > 0) { root.volumeBeforeMute = p.volume; p.volume = 0 }
      else if (name === "mute" || name === "unmute") p.volume = root.volumeBeforeMute > 0 ? root.volumeBeforeMute : 0.5
      else if (name === "vol") p.volume = Commands.clampVolume(p.volume, value)
    }
    done()
  }

  function runHelper(args) {
    // A new sign-in replaces one still waiting on the browser.
    if (args[0] === "login" && root.loginJob) root.loginJob.running = false
    root.jobSerial++
    var job = helperJob.createObject(root, { args: args, serial: root.jobSerial })
    if (args[0] === "login") root.loginJob = job
    root.busy = true
    say(strings.t(args[0] === "login" ? "status.signingIn" : "status.working"), false)
  }

  function helperFinished(job, output) {
    if (job === root.loginJob) root.loginJob = null
    // Only the latest request speaks; an older one finishing late stays quiet.
    if (job.serial !== root.jobSerial) return
    root.busy = false
    var result = null
    try { result = JSON.parse(String(output || "").trim()) } catch (e) {}
    if (!result || typeof result !== "object") { report(strings.t("error.helper"), true); return }
    if (!result.ok) { report(errorText(result), true); return }

    var command = job.args[0]
    if (command === "play" || command === "repeat") { done(); return }
    if (command === "logout") { report(strings.t("status.signedOut"), false); return }
    if (command === "login") { report(strings.t("status.signedIn"), false); return }
    if (command === "status") {
      if (!result.signedIn) report(strings.t(result.clientId ? "status.notSignedIn" : "error.client_id"), false)
      else report(strings.tn("status.daysLeft", result.daysLeft).arg(Commons.I18n.formatNumber(result.daysLeft)), false)
    }
  }

  function errorText(result) {
    var key = "error." + String(result.error || "")
    var text = strings.t(key)
    if (text !== key) return text
    return strings.t("error.other").arg(String(result.detail || result.error || "").slice(0, 300))
  }

  // In the panel if it is open; a notification if it was closed meanwhile.
  function report(text, isError) {
    if (root.opened) say(text, isError)
    else if (isError) Quickshell.execDetached(["notify-send", "Omaspot", text])
  }

  Component {
    id: helperJob

    Process {
      id: job
      property var args: []
      property int serial: 0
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
    tooltipText: root.nowPlaying !== "" ? root.nowPlaying : "Omaspot"
    onPressed: function(buttonCode) {
      if (buttonCode === Qt.MiddleButton && root.spotify) root.spotify.togglePlaying()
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
    contentWidth: panel.fittedContentWidth(Style.space(380))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight)

    content: FocusScope {
      id: scope
      property alias field: field
      readonly property var options: Commands.complete(field.text)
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
          placeholderText: strings.t("placeholder")
          foreground: Commons.Color.popups.text
          onTextChanged: root.selectedIndex = 0
          Keys.onEscapePressed: root.close()
          Keys.onReturnPressed: root.submit(text)
          Keys.onEnterPressed: root.submit(text)
          Keys.onTabPressed: function(event) {
            if (scope.options.length > 0) {
              var c = scope.options[Util.clamp(root.selectedIndex, 0, scope.options.length - 1)]
              text = "/" + c.name + (c.arg === "none" ? "" : " ")
            }
            event.accepted = true
          }
          Keys.onUpPressed: if (scope.options.length > 0) root.selectedIndex = (root.selectedIndex - 1 + scope.options.length) % scope.options.length
          Keys.onDownPressed: if (scope.options.length > 0) root.selectedIndex = (root.selectedIndex + 1) % scope.options.length
          // Alt and Super chords are shortcuts, never text.
          Keys.onPressed: function(event) {
            if (event.modifiers & (Qt.AltModifier | Qt.MetaModifier)) event.accepted = true
          }
        }

        Column {
          width: parent.width
          visible: scope.options.length > 0

          Repeater {
            model: scope.options

            Rectangle {
              id: row
              required property var modelData
              required property int index
              readonly property bool selected: index === root.selectedIndex
              width: parent.width
              height: rowText.implicitHeight + Style.space(8)
              radius: Style.space(4)
              color: selected ? Qt.rgba(Commons.Color.accent.r, Commons.Color.accent.g, Commons.Color.accent.b, 0.18) : "transparent"

              Row {
                id: rowText
                anchors.verticalCenter: parent.verticalCenter
                x: Style.space(6)
                spacing: Style.space(8)

                Text {
                  id: name
                  textFormat: Text.PlainText
                  text: "/" + row.modelData.name + (row.modelData.hint !== "" ? " " + row.modelData.hint : "")
                  color: row.selected ? Commons.Color.accent : Commons.Color.popups.text
                  font.family: Style.font.family
                  font.pixelSize: Style.font.bodySmall
                }
                Text {
                  textFormat: Text.PlainText
                  text: strings.t("command." + row.modelData.name)
                  color: Qt.darker(Commons.Color.popups.text, 1.6)
                  font.family: Style.font.family
                  font.pixelSize: Style.font.bodySmall
                }
              }

              MouseArea {
                anchors.fill: parent
                onClicked: {
                  root.selectedIndex = row.index
                  root.submit(field.text)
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
          text: root.message !== "" ? root.message : root.nowPlaying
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
