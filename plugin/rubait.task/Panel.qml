import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Capture panel: one line in, Enter saves via `tq add` (argv array,
// the line as a single argument — tq splits it shell-style) and the
// panel stays open with the inbox list updated, so captures are
// visibly confirmed and rapid-fire capture never loses context.
// Shows active + next with ancestry/purpose so capture never loses
// context. All task text renders PlainText (untrusted input).
Panel {
  id: root
  moduleName: "rubait.task"
  ipcTarget: "rubait.task"
  manageIpc: false

  property var anchorItem: null
  property var hostWidget: null
  readonly property var barIdentity: hostWidget || root
  readonly property string tqPath: hostWidget ? hostWidget.tqPath
    : (Quickshell.env("HOME") || "") + "/.local/bin/tq"
  readonly property var statusData: hostWidget ? hostWidget.statusData : null
  readonly property var activeTask: statusData && statusData.active && statusData.active.length > 0
    ? statusData.active[0] : null
  readonly property var nextTask: statusData ? statusData.next : null

  property string feedback: ""
  property string captureParentUuid: ""
  property string captureParentLabel: ""
  property string captureParentKind: ""
  property bool busy: false
  property bool closeOnSuccess: false

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function ancestryText(task) {
    if (!task || !task.ancestry) return ""
    var parts = []
    for (var i = task.ancestry.length - 1; i >= 0; i--) {
      var a = task.ancestry[i]
      var kind = a.kind === "proj" ? "project" : a.kind
      parts.push(kind + ": " + a.description)
    }
    return parts.join(" <- ")
  }

  function purposeText(task) {
    if (!task || !task.ancestry) return ""
    for (var i = task.ancestry.length - 1; i >= 0; i--)
      if (task.ancestry[i].purpose) return task.ancestry[i].purpose
    return ""
  }

  function open() {
    feedback = ""
    captureParentUuid = ""
    captureParentLabel = ""
    captureParentKind = ""
    if (hostWidget) hostWidget.refreshStatus()
    root.controller.show()
    Qt.callLater(function() {
      var f = panel.loadedContent ? panel.loadedContent.captureField : null
      if (f) { f.text = ""; f.forceActiveFocus() }
    })
  }

  function close() { root.controller.hide() }

  function toggle() {
    if (root.opened) root.close()
    else root.open()
  }

  function switchPanel(direction) {
    if (root.bar && typeof root.bar.switchPanelFrom === "function")
      return root.bar.switchPanelFrom(root.barIdentity, direction)
    return false
  }

  function runTq(args, closeAfter) {
    if (busy) return
    busy = true
    closeOnSuccess = closeAfter
    feedback = ""
    actionProc.command = [root.tqPath].concat(args)
    actionProc.running = true
  }

  function setCaptureParent(task) {
    captureParentUuid = task.uuid
    captureParentLabel = task.short_id + " " + task.description
    captureParentKind = task.kind
    feedback = ""
    var f = panel.loadedContent ? panel.loadedContent.captureField : null
    if (f) f.forceActiveFocus()
  }

  function capture() {
    var f = panel.loadedContent ? panel.loadedContent.captureField : null
    if (!f) return
    var line = f.text.trim()
    if (!line) { root.close(); return }
    if (root.captureParentUuid) {
      if (!/^[pti]:/.test(line) && line.charAt(0) !== ">"
          && !/^[pti]@/.test(line) && line.charAt(0) !== "@")
        line = (root.captureParentKind === "idea" ? "p: " : "t: ") + line
      runTq(["add", line, "--parent", root.captureParentUuid], false)
    } else {
      runTq(["add", line], false)
    }
  }

  Process {
    id: actionProc
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var out = String(text || "").trim()
        if (out) root.feedback = out.split("\n")[0]
      }
    }
    stderr: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var err = String(text || "").trim()
        if (err) root.feedback = err
      }
    }
    onExited: function(exitCode) {
      root.busy = false
      if (root.hostWidget) root.hostWidget.refreshStatus()
      if (exitCode === 0) {
        var f = panel.loadedContent ? panel.loadedContent.captureField : null
        if (f) { f.text = ""; f.forceActiveFocus() }
      }
      if (exitCode === 0 && root.closeOnSuccess) root.close()
      else if (exitCode !== 0 && !root.feedback)
        root.feedback = strings.t("error") + " (" + exitCode + ")"
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: root.anchorItem
    owner: root.barIdentity
    bar: root.bar
    open: root.opened
    centerOnBar: false
    focusTarget: panel.loadedContent
    contentWidth: panel.fittedContentWidth(Style.space(520))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight)

    content: PanelKeyCatcher {
      id: keyCatcher
      property alias captureField: captureField
      implicitHeight: column.implicitHeight
      anchors.fill: parent
      blocked: true
      onCloseRequested: root.close()
      onTabRequested: function(direction) { root.switchPanel(direction) }

      Column {
        id: column
        width: parent.width
        spacing: Style.space(10)

        TextField {
          id: captureField
          width: parent.width
          placeholderText: strings.t("placeholder")
          foreground: root.bar ? root.bar.foreground : Commons.Color.foreground
          font.family: root.bar ? root.bar.fontFamily : Style.font.family
          enabled: !root.busy
          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
              root.capture()
              event.accepted = true
            } else if (event.key === Qt.Key_Escape) {
              if (root.captureParentUuid) {
                root.captureParentUuid = ""
                root.captureParentLabel = ""
                root.captureParentKind = ""
              } else {
                root.close()
              }
              event.accepted = true
            }
          }
        }

        Text {
          textFormat: Text.PlainText
          width: parent.width
          wrapMode: Text.Wrap
          text: root.feedback || (root.captureParentUuid
            ? strings.t("addingUnder") + " " + root.captureParentLabel +
              " (" + (root.captureParentKind === "idea" ? "p:" : "t:") + " default)" +
              " — " + strings.t("escClears")
            : strings.t("hint"))
          color: Qt.darker(root.bar ? root.bar.foreground : Commons.Color.foreground, 1.4)
          font.family: root.bar ? root.bar.fontFamily : Style.font.family
          font.pixelSize: Style.font.bodySmall
        }

        PanelSeparator {}

        Text {
          textFormat: Text.PlainText
          width: parent.width
          wrapMode: Text.Wrap
          visible: root.activeTask !== null
          text: root.activeTask
            ? strings.t("active") + ": " + root.ancestryText(root.activeTask) +
              (root.purposeText(root.activeTask) ? "\n  " + root.purposeText(root.activeTask) : "")
            : ""
          color: root.bar ? root.bar.foreground : Commons.Color.foreground
          font.family: root.bar ? root.bar.fontFamily : Style.font.family
          font.pixelSize: Style.font.body
        }

        Text {
          textFormat: Text.PlainText
          width: parent.width
          wrapMode: Text.Wrap
          text: root.nextTask
            ? strings.t("next") + ": " + root.ancestryText(root.nextTask) +
              (root.purposeText(root.nextTask) ? "\n  " + root.purposeText(root.nextTask) : "")
            : strings.t("none")
          color: root.bar ? root.bar.foreground : Commons.Color.foreground
          font.family: root.bar ? root.bar.fontFamily : Style.font.family
          font.pixelSize: Style.font.body
        }

        Column {
          width: parent.width
          spacing: Style.space(4)
          visible: root.statusData && root.statusData.recent_ideas
            && root.statusData.recent_ideas.length > 0

          Text {
            textFormat: Text.PlainText
            text: root.statusData ? "Inbox (" + root.statusData.counts.ideas + ")" : ""
            color: Qt.darker(root.bar ? root.bar.foreground : Commons.Color.foreground, 1.25)
            font.family: root.bar ? root.bar.fontFamily : Style.font.family
            font.pixelSize: Style.font.bodySmall
            font.bold: true
          }

          Repeater {
            model: root.statusData ? root.statusData.recent_ideas : []

            Row {
              required property var modelData
              width: parent.width
              spacing: Style.space(6)

              Text {
                textFormat: Text.PlainText
                text: "? " + modelData.short_id + " " + modelData.description
                width: parent.width - Style.space(280)
                elide: Text.ElideRight
                anchors.verticalCenter: parent.verticalCenter
                color: root.bar ? root.bar.foreground : Commons.Color.foreground
                font.family: root.bar ? root.bar.fontFamily : Style.font.family
                font.pixelSize: Style.font.bodySmall
              }

              Button {
                text: "+"
                bordered: true
                enabled: !root.busy
                onClicked: root.setCaptureParent(modelData)
              }

              Button {
                text: "→ " + strings.t("project")
                bordered: true
                enabled: !root.busy
                onClicked: root.runTq(["promote", modelData.uuid, "--to", "proj"], false)
              }

              Button {
                text: "→ " + strings.t("task")
                bordered: true
                enabled: !root.busy
                onClicked: root.runTq(["promote", modelData.uuid, "--to", "task"], false)
              }

              Button {
                text: "✕"
                bordered: true
                enabled: !root.busy
                onClicked: root.runTq(["delete", modelData.uuid], false)
              }
            }
          }
        }

        Column {
          width: parent.width
          spacing: Style.space(4)
          visible: root.statusData && root.statusData.projects
            && root.statusData.projects.length > 0

          Text {
            textFormat: Text.PlainText
            text: strings.t("projects")
            color: Qt.darker(root.bar ? root.bar.foreground : Commons.Color.foreground, 1.25)
            font.family: root.bar ? root.bar.fontFamily : Style.font.family
            font.pixelSize: Style.font.bodySmall
            font.bold: true
          }

          Repeater {
            model: root.statusData ? root.statusData.projects : []

            Row {
              required property var modelData
              width: parent.width
              spacing: Style.space(6)

              Text {
                textFormat: Text.PlainText
                text: "# " + modelData.short_id + " " + modelData.description +
                  " (" + modelData.open_children + ")"
                width: parent.width - Style.space(150)
                elide: Text.ElideRight
                anchors.verticalCenter: parent.verticalCenter
                color: root.bar ? root.bar.foreground : Commons.Color.foreground
                font.family: root.bar ? root.bar.fontFamily : Style.font.family
                font.pixelSize: Style.font.bodySmall
              }

              Button {
                text: "+ " + strings.t("task")
                bordered: true
                enabled: !root.busy
                onClicked: root.setCaptureParent(modelData)
              }

              Button {
                text: "→ " + strings.t("task")
                visible: modelData.parent_kind !== "idea"
                bordered: true
                enabled: !root.busy
                onClicked: root.runTq(["promote", modelData.uuid, "--to", "task"], false)
              }
            }
          }
        }

        Column {
          width: parent.width
          spacing: Style.space(4)
          visible: root.statusData && root.statusData.tasks
            && root.statusData.tasks.length > 0

          Text {
            textFormat: Text.PlainText
            text: strings.t("tasks")
            color: Qt.darker(root.bar ? root.bar.foreground : Commons.Color.foreground, 1.25)
            font.family: root.bar ? root.bar.fontFamily : Style.font.family
            font.pixelSize: Style.font.bodySmall
            font.bold: true
          }

          Repeater {
            model: root.statusData ? root.statusData.tasks : []

            Row {
              required property var modelData
              width: parent.width
              spacing: Style.space(6)

              Text {
                textFormat: Text.PlainText
                text: "- " + modelData.short_id + " " + modelData.description
                width: parent.width - Style.space(140)
                elide: Text.ElideRight
                anchors.verticalCenter: parent.verticalCenter
                color: root.bar ? root.bar.foreground : Commons.Color.foreground
                font.family: root.bar ? root.bar.fontFamily : Style.font.family
                font.pixelSize: Style.font.bodySmall
              }

              Button {
                text: "+ " + strings.t("subtask")
                bordered: true
                enabled: !root.busy
                onClicked: root.setCaptureParent(modelData)
              }

              Button {
                text: "▶"
                bordered: true
                enabled: !root.busy
                onClicked: root.runTq(["start", modelData.uuid], true)
              }
            }
          }
        }

        Row {
          spacing: Style.space(8)

          Button {
            text: strings.t("startNext")
            bordered: true
            visible: root.nextTask !== null
            enabled: !root.busy
            onClicked: root.runTq(["start", root.nextTask.uuid], true)
          }

          Button {
            text: strings.t("doneActive")
            bordered: true
            visible: root.activeTask !== null
            enabled: !root.busy
            onClicked: root.runTq(["done", root.activeTask.uuid], false)
          }

          Button {
            text: strings.t("stopActive")
            bordered: true
            visible: root.activeTask !== null
            enabled: !root.busy
            onClicked: root.runTq(["stop", root.activeTask.uuid], false)
          }
        }
      }
    }
  }
}
