import QtQuick
import QtQuick.Controls as QQC
import Quickshell.Io as Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "kel.plugin-compatibility"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property bool panelOpen: false
  property bool restoringConfirmation: false
  property int selectedIndex: 0
  property int selectedSnapshotIndex: 0
  property var plugins: []
  property string statusMessage: ""
  property string errorCode: ""
  property string lastAction: ""
  property string omarchyVersion: "unknown"
  readonly property bool opened: panelOpen
  readonly property bool popoutSwitchClosing: panel.popoutSwitchClosing
  readonly property bool busy: listProcess.running || actionProcess.running || copyProcess.running
  readonly property string helperPath: decodeURIComponent(Qt.resolvedUrl("bin/plugin_manager.py").toString()
    .replace(/^file:\/\//, ""))
  readonly property var selectedPlugin: selectedIndex >= 0 && selectedIndex < plugins.length
    ? plugins[selectedIndex] : null
  readonly property var selectedSnapshot: selectedPlugin && Array.isArray(selectedPlugin.snapshots)
      && selectedSnapshotIndex >= 0 && selectedSnapshotIndex < selectedPlugin.snapshots.length
    ? selectedPlugin.snapshots[selectedSnapshotIndex] : null
  readonly property string diagnosticText: [
    "Plugin Compatibility Manager diagnostic",
    "Omarchy: " + omarchyVersion,
    "Plugin ID: " + (selectedPlugin ? selectedPlugin.id : "none"),
    "Action: " + lastAction,
    "Error code: " + errorCode
  ].join("\n")

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function open() {
    restoringConfirmation = false
    panelOpen = true
    refresh()
  }
  function errorMessage(code) {
    var labels = {
      unsupported_repository: "errorUnsupportedRepository",
      github_http_403: "errorRateLimited",
      github_http_404: "errorRepositoryMissing",
      github_request_failed: "errorNetwork",
      command_timeout: "errorTimeout",
      plugin_has_local_changes: "errorDirty",
      custom_git_filters_unsupported: "errorFilters",
      plugin_symlinks_unsupported: "errorSymlinks",
      plugin_tree_too_large: "errorTreeSize",
      not_git_managed: "errorNotGitManaged",
      snapshot_limit_reached: "errorSnapshotLimit",
      snapshot_write_failed: "errorSnapshotWrite",
      restore_failed: "errorRestore"
    }
    return labels[code] ? strings.t(labels[code]) : strings.t("error").arg(code)
  }
  function close() {
    restoringConfirmation = false
    panelOpen = false
  }
  function toggle() {
    if (panelOpen) close()
    else open()
  }
  function closeForPopoutSwitch() {
    restoringConfirmation = false
    panelOpen = false
  }
  function moveSelection(delta) {
    if (!plugins.length) return
    selectedIndex = Math.max(0, Math.min(plugins.length - 1, selectedIndex + delta))
    selectedSnapshotIndex = 0
  }
  function moveSnapshot(delta) {
    if (!selectedPlugin || !Array.isArray(selectedPlugin.snapshots) || !selectedPlugin.snapshots.length) return
    selectedSnapshotIndex = Math.max(0, Math.min(selectedPlugin.snapshots.length - 1,
      selectedSnapshotIndex + delta))
  }
  function validPluginId(value) {
    return typeof value === "string" && /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(value)
      && value.indexOf("..") === -1
  }
  function invoke(args, actionName) {
    if (busy) return
    errorCode = ""
    statusMessage = ""
    lastAction = actionName
    actionProcess.command = ["python3", helperPath].concat(args)
    actionProcess.running = true
  }
  function refresh() {
    if (!busy) listProcess.running = true
  }
  function checkSelected() {
    if (!selectedPlugin || !validPluginId(selectedPlugin.id)) return
    invoke(["check", selectedPlugin.id], "check")
  }
  function snapshotSelected() {
    if (!selectedPlugin || !validPluginId(selectedPlugin.id)) return
    invoke(["snapshot", selectedPlugin.id], "snapshot")
  }
  function askRestore() {
    if (selectedPlugin && selectedSnapshot) restoringConfirmation = true
  }
  function cancelRestore() {
    restoringConfirmation = false
  }
  function confirmRestore() {
    if (!selectedPlugin || !selectedSnapshot || !validPluginId(selectedPlugin.id)
        || !/^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}(?:-[0-9]{1,4})?$/.test(selectedSnapshot.id)) return
    restoringConfirmation = false
    invoke(["restore", selectedPlugin.id, selectedSnapshot.id], "restore")
  }
  function parseFailure(text) {
    try {
      var value = JSON.parse(text)
      return value && typeof value.error === "string" && /^[a-z0-9_]{1,64}$/.test(value.error)
        ? value.error : "action_failed"
    } catch (error) {
      return "action_failed"
    }
  }
  function loadInventory(text) {
    try {
      var value = JSON.parse(text)
      if (!value || !Array.isArray(value.plugins) || value.plugins.length > 300)
        throw new Error("invalid_inventory")
      plugins = value.plugins
      selectedIndex = Math.max(0, Math.min(selectedIndex, plugins.length - 1))
      selectedSnapshotIndex = 0
    } catch (error) {
      errorCode = "invalid_inventory"
    }
  }
  function finishAction(code, output, errors) {
    if (code !== 0) {
      errorCode = parseFailure(errors)
      return
    }
    try {
      var value = JSON.parse(output)
      if (lastAction === "check") {
        if (value.status === "up_to_date") statusMessage = strings.t("upToDate")
        else if (value.status === "newer_upstream")
          statusMessage = strings.t("behind").arg(String(value.upstream_commit || strings.t("unknown")))
        else if (value.status === "upstream_behind")
          statusMessage = strings.t("upstreamBehind").arg(String(value.upstream_commit || strings.t("unknown")))
        else if (value.status === "diverged") statusMessage = strings.t("diverged")
        else statusMessage = strings.t("checkUnknown")
        if (value.summary && value.summary !== "Change summary unavailable.")
          statusMessage += "\n" + strings.t("summary").arg(String(value.summary))
        else statusMessage += "\n" + strings.t("summaryUnavailable")
      } else if (lastAction === "snapshot") {
        statusMessage = strings.t("snapshotComplete").arg(String(value.id || "unknown"))
      } else if (lastAction === "restore") {
        statusMessage = strings.t("restoreComplete").arg(String(value.id || "unknown"))
      }
      refresh()
    } catch (error) {
      errorCode = "invalid_helper_response"
    }
  }
  function copyDiagnostics() {
    if (busy) return
    copyProcess.running = true
  }
  function diagnosticCopyResult(code) {
    statusMessage = code === 0 ? strings.t("copied") : strings.t("copyFailed")
  }

  Component.onCompleted: versionProcess.running = true

  Io.Process {
    id: versionProcess
    command: ["omarchy", "version"]
    stdout: Io.StdioCollector { id: versionOutput; waitForEnd: true }
    onExited: function(code) {
      var value = String(versionOutput.text || "").trim()
      if (code === 0 && /^[0-9A-Za-z.+_-]{1,64}$/.test(value)) root.omarchyVersion = value
    }
  }
  Io.Process {
    id: listProcess
    command: ["python3", root.helperPath, "list"]
    stdout: Io.StdioCollector { id: listOutput; waitForEnd: true }
    stderr: Io.StdioCollector { id: listErrors; waitForEnd: true }
    onExited: function(code) {
      if (code === 0) root.loadInventory(listOutput.text)
      else root.errorCode = root.parseFailure(listErrors.text)
    }
  }
  Io.Process {
    id: actionProcess
    stdout: Io.StdioCollector { id: actionOutput; waitForEnd: true }
    stderr: Io.StdioCollector { id: actionErrors; waitForEnd: true }
    onExited: function(code) {
      Qt.callLater(function() { root.finishAction(code, actionOutput.text, actionErrors.text) })
    }
  }
  Io.Process {
    id: copyProcess
    command: ["wl-copy"]
    stdinEnabled: true
    onStarted: {
      copyProcess.write(root.diagnosticText)
      copyProcess.stdinEnabled = false
    }
    onExited: function(code) { root.diagnosticCopyResult(code) }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰐱"
    tooltipText: strings.t("open")
    active: root.errorCode !== ""
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.LeftButton) root.toggle()
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.panelOpen
    focusTarget: keyCatcher
    contentWidth: panel.fittedContentWidth(Style.space(540))
    contentHeight: panel.fittedContentHeight(content.implicitHeight, Style.space(860))

    PanelKeyCatcher {
      id: keyCatcher
      anchors.fill: parent
      onMoveRequested: function(dx, dy) {
        if (dy) root.moveSelection(dy)
        else root.moveSnapshot(dx)
      }
      onActivateRequested: root.checkSelected()
      onTextKey: function(value) {
        if (value.toLowerCase() === "c") root.checkSelected()
        else if (value.toLowerCase() === "s") root.snapshotSelected()
        else if (value.toLowerCase() === "r") root.askRestore()
        else if (value.toLowerCase() === "y" && root.restoringConfirmation) root.confirmRestore()
        else if (value.toLowerCase() === "n" && root.restoringConfirmation) root.cancelRestore()
      }
      onCloseRequested: {
        if (root.restoringConfirmation) root.cancelRestore()
        else root.close()
      }

      Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: content.implicitHeight
        clip: true

        Column {
        id: content
        width: parent.width
        spacing: Style.space(10)
        LayoutMirroring.enabled: Commons.I18n.rightToLeft
        LayoutMirroring.childrenInherit: true

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("title")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.subtitle
          font.bold: true
          wrapMode: Text.WordWrap
        }

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("selection").arg(root.plugins.length ? root.selectedIndex + 1 : 0)
            .arg(root.plugins.length)
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
        }

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("help")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
        }

        Text {
          width: parent.width
          visible: root.busy || root.plugins.length === 0
          textFormat: Text.PlainText
          text: root.busy ? strings.t("loading") : strings.t("empty")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.body
        }

        Text {
          width: parent.width
          visible: root.errorCode !== ""
          textFormat: Text.PlainText
          text: root.errorMessage(root.errorCode)
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.body
          wrapMode: Text.WordWrap
        }

        ListView {
          id: pluginList
          width: parent.width
          height: Math.min(contentHeight, Style.space(220))
          visible: root.plugins.length > 0
          model: root.plugins
          currentIndex: root.plugins.length ? root.selectedIndex : -1
          highlightRangeMode: ListView.ApplyRange
          preferredHighlightBegin: 0
          preferredHighlightEnd: height
          clip: true
          spacing: Style.space(2)
          delegate: Rectangle {
            required property int index
            required property var modelData
            width: ListView.view.width
            height: pluginRow.implicitHeight + Style.space(8)
            radius: Style.cornerRadius
            color: index === root.selectedIndex
              ? Commons.Color.popups.border : "transparent"
            Column {
              id: pluginRow
              anchors.fill: parent
              anchors.margins: Style.space(4)
              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: String(modelData.name || strings.t("unknown"))
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.body
                elide: Text.ElideRight
              }
              Text {
                width: parent.width
                textFormat: Text.PlainText
                text: String(modelData.id || strings.t("unknown")) + " · "
                  + (modelData.enabled ? strings.t("enabled") : strings.t("disabled"))
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.caption
                elide: Text.ElideRight
              }
            }
            MouseArea {
              anchors.fill: parent
              onClicked: {
                root.selectedIndex = index
                root.selectedSnapshotIndex = 0
              }
            }
          }
        }

        Rectangle {
          width: parent.width
          visible: !!root.selectedPlugin
          height: pluginDetails.implicitHeight + Style.space(16)
          radius: Style.cornerRadius
          color: Commons.Color.popups.background
          border.color: Commons.Color.popups.border

          Column {
            id: pluginDetails
            anchors.fill: parent
            anchors.margins: Style.space(8)
            spacing: Style.space(4)

            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.selectedPlugin ? String(root.selectedPlugin.name || strings.t("unknown")) : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.body
              font.bold: true
              wrapMode: Text.Wrap
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.selectedPlugin ? String(root.selectedPlugin.id || strings.t("unknown")) : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.selectedPlugin
                ? strings.t("provenance").arg(String(root.selectedPlugin.repository || strings.t("unknown")))
                : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.selectedPlugin ? strings.t("version").arg(String(root.selectedPlugin.version)) : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.selectedPlugin
                ? strings.t("revision").arg(String(root.selectedPlugin.commit)) : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.selectedPlugin
                ? strings.t("compatibility").arg(String(root.selectedPlugin.compatibility)) : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
              wrapMode: Text.Wrap
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.selectedPlugin
                ? strings.t("updated").arg(String(root.selectedPlugin.last_update)) : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.selectedPlugin
                ? strings.t("commitDate").arg(String(root.selectedPlugin.commit_date)) : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
            }
            Text {
              width: parent.width
              textFormat: Text.PlainText
              text: root.selectedPlugin
                ? strings.t("checked").arg(String(root.selectedPlugin.last_check)) : ""
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
            }
          }
        }

        Row {
          width: parent.width
          spacing: Style.space(6)
          QQC.Button {
            text: strings.t("check")
            enabled: !root.busy && !!root.selectedPlugin
            onClicked: root.checkSelected()
          }
          QQC.Button {
            text: strings.t("snapshot")
            enabled: !root.busy && !!root.selectedPlugin
            onClicked: root.snapshotSelected()
          }
        }

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("checkOnly")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
        }

        Text {
          width: parent.width
          textFormat: Text.PlainText
          text: strings.t("updateLimit")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
        }

        Text {
          width: parent.width
          visible: root.selectedPlugin && root.selectedPlugin.check_supported !== true
          textFormat: Text.PlainText
          text: strings.t("notGithub")
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
        }

        Column {
          width: parent.width
          spacing: Style.space(4)
          Text {
            width: parent.width
            textFormat: Text.PlainText
            text: strings.t("noSnapshots")
            visible: !root.selectedPlugin || !root.selectedPlugin.snapshots
              || root.selectedPlugin.snapshots.length === 0
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
          }
          Repeater {
            model: root.selectedPlugin && Array.isArray(root.selectedPlugin.snapshots)
              ? root.selectedPlugin.snapshots : []
            delegate: Rectangle {
              required property int index
              required property var modelData
              width: parent.width
              height: snapshotLabel.implicitHeight + Style.space(8)
              radius: Style.cornerRadius
              color: index === root.selectedSnapshotIndex
                ? Commons.Color.popups.border : "transparent"
              Text {
                id: snapshotLabel
                anchors.fill: parent
                anchors.margins: Style.space(4)
                textFormat: Text.PlainText
                text: strings.t("snapshotLabel").arg(String(modelData.created_at))
                  .arg(String(modelData.commit))
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
                elide: Text.ElideRight
              }
              MouseArea {
                anchors.fill: parent
                onClicked: root.selectedSnapshotIndex = index
              }
            }
          }
        }

        Row {
          width: parent.width
          spacing: Style.space(6)
          QQC.Button {
            text: strings.t("restore")
            enabled: !root.busy && !!root.selectedSnapshot && !root.restoringConfirmation
            onClicked: root.askRestore()
          }
          QQC.Button {
            text: strings.t("copyDiagnostics")
            enabled: !root.busy && root.errorCode !== ""
            onClicked: root.copyDiagnostics()
          }
        }

        Column {
          width: parent.width
          visible: root.restoringConfirmation
          spacing: Style.space(6)
          Text {
            width: parent.width
            textFormat: Text.PlainText
            text: strings.t("confirmRestore")
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.body
            wrapMode: Text.WordWrap
          }
          Row {
            spacing: Style.space(6)
            QQC.Button { text: strings.t("confirmYes"); onClicked: root.confirmRestore() }
            QQC.Button { text: strings.t("confirmNo"); onClicked: root.cancelRestore() }
          }
        }

        Text {
          width: parent.width
          visible: root.statusMessage !== ""
          textFormat: Text.PlainText
          text: root.statusMessage
          color: Commons.Color.popups.text
          font.family: Style.font.family
          font.pixelSize: Style.font.bodySmall
          wrapMode: Text.WordWrap
        }
        }
      }
    }
  }
}
