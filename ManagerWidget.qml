import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import Quickshell.Io as Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import qs.Ui as Ui
import "HelpNavigation.js" as HelpNavigation
import "IssueLinks.js" as IssueLinks

BarWidget {
  id: root
  moduleName: "kel.plugin-compatibility"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  property bool panelOpen: false
  property bool restoringConfirmation: false
  property bool deletingConfirmation: false
  property bool helpOpen: false
  property bool settingsOpen: false
  property int selectedIndex: 0
  property int selectedSnapshotIndex: 0
  property var plugins: []
  property string statusMessage: ""
  property string errorCode: ""
  property string lastAction: ""
  property string omarchyVersion: "unknown"
  readonly property string ownVersion: IssueLinks.manifestVersion(manifestFile.text())
  readonly property string pluginIcon: "󰐱"
  readonly property bool opened: panelOpen
  readonly property bool popoutSwitchClosing: panel.popoutSwitchClosing
  readonly property bool busy: listProcess.running || actionProcess.running || copyProcess.running
  readonly property bool confirming: restoringConfirmation || deletingConfirmation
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
    deletingConfirmation = false
    helpOpen = false
    settingsOpen = false
    panelOpen = true
    refresh()
  }
  function showHelp() {
    if (confirming) return
    helpOpen = true
    helpScroll.contentY = 0
    keyCatcher.forceActiveFocus()
  }
  function closeHelp() {
    helpOpen = false
    keyCatcher.forceActiveFocus()
  }
  function showSettings() {
    if (confirming) return
    statusMessage = ""
    settingsOpen = true
    keyCatcher.forceActiveFocus()
  }
  function closeSettings() {
    settingsOpen = false
    keyCatcher.forceActiveFocus()
  }
  function submitIssue(kind) {
    var template = kind === "bug" ? bugTemplate.text() : featureTemplate.text()
    var url = IssueLinks.issueUrl(kind, ownVersion, template)
    if (!url || !Qt.openUrlExternally(url)) {
      statusMessage = strings.t("issueOpenFailed")
      return
    }
    statusMessage = ""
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
      snapshot_cleanup_failed: "errorSnapshotCleanup",
      restore_stage_cleanup_failed: "errorRestoreStageCleanup",
      restore_failed: "errorRestore",
      snapshot_manifest_invalid: "errorSnapshotManifest",
      snapshot_invalid_git: "errorSnapshotGit",
      atomic_restore_unsupported: "errorAtomicRestore",
      operation_in_progress: "errorOperationInProgress",
      restore_in_progress: "errorRestorePending",
      plugin_changed_during_snapshot: "errorChangedDuringOperation",
      plugin_changed_during_restore: "errorChangedDuringOperation",
      filesystem_error: "errorFilesystem",
      snapshot_delete_failed: "errorSnapshotDelete",
      snapshot_delete_incomplete: "errorSnapshotDeleteIncomplete",
      delete_in_progress: "errorDeletePending"
    }
    return labels[code] ? strings.t(labels[code]) : strings.t("error").arg(code)
  }
  function close() {
    restoringConfirmation = false
    deletingConfirmation = false
    helpOpen = false
    settingsOpen = false
    panelOpen = false
  }
  function toggle() {
    if (panelOpen) close()
    else open()
  }
  function closeForPopoutSwitch() {
    restoringConfirmation = false
    deletingConfirmation = false
    helpOpen = false
    settingsOpen = false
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
    if (!busy && !confirming && selectedPlugin && selectedSnapshot) restoringConfirmation = true
  }
  function cancelRestore() {
    restoringConfirmation = false
    deletingConfirmation = false
  }
  function confirmRestore() {
    if (!selectedPlugin || !selectedSnapshot || !validPluginId(selectedPlugin.id)
        || !/^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}(?:-[0-9]{1,4})?$/.test(selectedSnapshot.id)) return
    restoringConfirmation = false
    invoke(["restore", selectedPlugin.id, selectedSnapshot.id], "restore")
  }
  function askDelete() {
    if (!busy && !confirming && selectedPlugin && selectedSnapshot) deletingConfirmation = true
  }
  function confirmDelete() {
    if (!selectedPlugin || !selectedSnapshot || !validPluginId(selectedPlugin.id)
        || !/^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}(?:-[0-9]{1,4})?$/.test(selectedSnapshot.id)) return
    deletingConfirmation = false
    invoke(["delete", selectedPlugin.id, selectedSnapshot.id], "delete")
  }
  function snapshotStorage() {
    if (!selectedPlugin || !Array.isArray(selectedPlugin.snapshots)) return strings.t("unknown")
    var total = 0
    for (var i = 0; i < selectedPlugin.snapshots.length; i++) {
      var size = selectedPlugin.snapshots[i].size_bytes
      if (typeof size !== "number" || size < 0) return strings.t("unknown")
      total += size
    }
    return Commons.I18n.formatNumber(total / (1024 * 1024), 1)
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
        if (value.cleanup_pending) statusMessage += "\n" + strings.t("restoreCleanupPending")
      } else if (lastAction === "delete") {
        statusMessage = strings.t("deleteComplete").arg(String(value.id || "unknown"))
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

  Io.FileView {
    id: manifestFile
    path: decodeURIComponent(Qt.resolvedUrl("manifest.json").toString().replace(/^file:\/\//, ""))
    blockLoading: true
    watchChanges: true
    printErrors: false
  }
  Io.FileView {
    id: bugTemplate
    path: decodeURIComponent(Qt.resolvedUrl(".github/ISSUE_TEMPLATE/bug_report.md").toString().replace(/^file:\/\//, ""))
    blockLoading: true
    printErrors: false
  }
  Io.FileView {
    id: featureTemplate
    path: decodeURIComponent(Qt.resolvedUrl(".github/ISSUE_TEMPLATE/feature_request.md").toString().replace(/^file:\/\//, ""))
    blockLoading: true
    printErrors: false
  }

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
    text: root.pluginIcon
    tooltipText: strings.t("open")
    active: root.errorCode !== ""
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.LeftButton) root.toggle()
    }
  }

  KeyboardPanel {
    id: panel
    objectName: "managerPanel"
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.panelOpen
    focusTarget: keyCatcher
    contentWidth: panel.fittedContentWidth(Style.space(540))
    contentHeight: panel.fittedContentHeight(root.helpOpen ? helpContent.implicitHeight
      : root.settingsOpen ? settingsContent.implicitHeight : content.implicitHeight,
      Style.space(860))

    PanelKeyCatcher {
      id: keyCatcher
      objectName: "panelKeys"
      anchors.fill: parent
      onMoveRequested: function(dx, dy) {
        if (root.settingsOpen) return
        if (root.helpOpen) {
          if (dy) helpScroll.contentY = Math.max(0, Math.min(
            helpScroll.contentHeight - helpScroll.height, helpScroll.contentY + dy * Style.space(64)))
        }
        else if (root.confirming) return
        else if (dy) root.moveSelection(dy)
        else root.moveSnapshot(dx)
      }
      onActivateRequested: {
        if (!root.helpOpen && !root.settingsOpen && !root.confirming) root.checkSelected()
      }
      onTextKey: function(value) {
        if (root.settingsOpen) {
          if (value.toLowerCase() === "b") root.submitIssue("bug")
          else if (value.toLowerCase() === "f") root.submitIssue("feature")
          return
        }
        var action = HelpNavigation.textAction(root.helpOpen, root.confirming, value)
        if (action === "showHelp") root.showHelp()
        else if (action === "closeHelp") root.closeHelp()
        else if (action === "check") root.checkSelected()
        else if (action === "snapshot") root.snapshotSelected()
        else if (action === "restore") root.askRestore()
        else if (action === "delete") root.askDelete()
        else if (action === "showSettings") root.showSettings()
        else if (action === "confirmRestore") {
          if (root.deletingConfirmation) root.confirmDelete()
          else root.confirmRestore()
        }
        else if (action === "cancelRestore") root.cancelRestore()
      }
      onCloseRequested: {
        if (root.settingsOpen) {
          root.closeSettings()
          return
        }
        var action = HelpNavigation.escapeAction(root.helpOpen, root.confirming)
        if (action === "closeHelp") root.closeHelp()
        else if (action === "cancelRestore") root.cancelRestore()
        else root.close()
      }

      Flickable {
        anchors.fill: parent
        visible: !root.helpOpen && !root.settingsOpen
        enabled: visible
        contentWidth: width
        contentHeight: content.implicitHeight
        clip: true

        Column {
        id: content
        width: parent.width
        spacing: Style.space(10)
        LayoutMirroring.enabled: Commons.I18n.rightToLeft
        LayoutMirroring.childrenInherit: true

        RowLayout {
          width: parent.width
          spacing: Style.space(8)

          Text {
            textFormat: Text.PlainText
            text: root.pluginIcon
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.icon
            Layout.alignment: Qt.AlignVCenter
          }

          Text {
            Layout.fillWidth: true
            textFormat: Text.PlainText
            text: strings.t("title")
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.subtitle
            font.bold: true
            wrapMode: Text.WordWrap
            Layout.alignment: Qt.AlignVCenter
          }

          Ui.Button {
            objectName: "settingsButton"
            iconText: "󰒓"
            tooltipText: strings.t("settingsButton")
            foreground: Commons.Color.popups.text
            enabled: !root.confirming
            Accessible.role: Accessible.Button
            Accessible.name: strings.t("settingsButton")
            Layout.alignment: Qt.AlignVCenter
            onClicked: root.showSettings()
          }

          Ui.Button {
            objectName: "helpButton"
            iconText: "󰘥"
            tooltipText: strings.t("helpButton")
            foreground: Commons.Color.popups.text
            enabled: !root.confirming
            Accessible.role: Accessible.Button
            Accessible.name: strings.t("helpButton")
            Layout.alignment: Qt.AlignVCenter
            onClicked: root.showHelp()
          }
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
              enabled: !root.confirming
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
              text: !root.selectedPlugin ? "" : root.selectedPlugin.checkout_status === "clean"
                ? strings.t("checkoutClean") : root.selectedPlugin.checkout_status === "modified"
                ? strings.t("checkoutModified") : strings.t("checkoutUnknown")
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

        Flow {
          width: parent.width
          spacing: Style.space(6)
          QQC.Button {
            text: strings.t("check")
            enabled: !root.busy && !root.confirming && !!root.selectedPlugin
            onClicked: root.checkSelected()
          }
          QQC.Button {
            text: strings.t("snapshot")
            enabled: !root.busy && !root.confirming && !!root.selectedPlugin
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
            visible: !!root.selectedPlugin
            textFormat: Text.PlainText
            text: strings.t("snapshotStorage").arg(root.snapshotStorage())
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
            wrapMode: Text.WordWrap
          }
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
                  .arg(String(modelData.commit)) + (modelData.kind === "safety" ? strings.t("safetyTag") : "")
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
                elide: Text.ElideRight
              }
              MouseArea {
                anchors.fill: parent
                enabled: !root.confirming
                onClicked: root.selectedSnapshotIndex = index
              }
            }
          }
        }

        Flow {
          width: parent.width
          spacing: Style.space(6)
          QQC.Button {
            text: strings.t("restore")
            enabled: !root.busy && !!root.selectedSnapshot && !root.confirming
            onClicked: root.askRestore()
          }
          QQC.Button {
            text: strings.t("deleteSnapshot")
            enabled: !root.busy && !!root.selectedSnapshot && !root.confirming
            onClicked: root.askDelete()
          }
          QQC.Button {
            text: strings.t("copyDiagnostics")
            enabled: !root.busy && root.errorCode !== ""
            onClicked: root.copyDiagnostics()
          }
        }

        Column {
          width: parent.width
          visible: root.confirming
          spacing: Style.space(6)
          Text {
            width: parent.width
            textFormat: Text.PlainText
            text: root.deletingConfirmation
              ? strings.t("confirmDelete").arg(root.selectedSnapshot ? root.selectedSnapshot.id : "")
              : strings.t("confirmRestore")
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.body
            wrapMode: Text.WordWrap
          }
          Flow {
            width: parent.width
            spacing: Style.space(6)
            QQC.Button {
              text: root.deletingConfirmation ? strings.t("confirmDeleteYes") : strings.t("confirmYes")
              onClicked: {
                if (root.deletingConfirmation) root.confirmDelete()
                else root.confirmRestore()
              }
            }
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

      Flickable {
        id: helpScroll
        anchors.fill: parent
        visible: root.helpOpen
        enabled: visible
        contentWidth: width
        contentHeight: helpContent.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        QQC.ScrollBar.vertical: QQC.ScrollBar {}

        HelpContent {
          id: helpContent
          width: parent.width
          onCloseRequested: root.closeHelp()
        }
      }

      Flickable {
        anchors.fill: parent
        visible: root.settingsOpen
        enabled: visible
        contentWidth: width
        contentHeight: settingsContent.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        QQC.ScrollBar.vertical: QQC.ScrollBar {}

        Column {
          id: settingsContent
          width: parent.width
          spacing: Style.space(10)
          LayoutMirroring.enabled: Commons.I18n.rightToLeft
          LayoutMirroring.childrenInherit: true

          Text {
            width: parent.width
            textFormat: Text.PlainText
            text: strings.t("settingsTitle")
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.subtitle
            font.bold: true
          }
          Text {
            width: parent.width
            textFormat: Text.PlainText
            text: strings.t("issueInstructions").arg(root.ownVersion || strings.t("unknown"))
            color: Commons.Color.popups.text
            font.family: Style.font.family
            font.pixelSize: Style.font.body
            wrapMode: Text.WordWrap
          }
          QQC.Button {
            objectName: "bugReportButton"
            text: strings.t("reportBug")
            onClicked: root.submitIssue("bug")
          }
          QQC.Button {
            objectName: "featureRequestButton"
            text: strings.t("requestFeature")
            onClicked: root.submitIssue("feature")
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
          QQC.Button {
            text: strings.t("settingsBack")
            onClicked: root.closeSettings()
          }
        }
      }
    }
  }
}
