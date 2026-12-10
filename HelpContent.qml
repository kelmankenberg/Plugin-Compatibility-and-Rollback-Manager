import QtQuick
import QtQuick.Controls as QQC
import qs.Commons
import qs.Commons as Commons

Column {
  id: root
  signal closeRequested()
  spacing: Style.space(10)
  LayoutMirroring.enabled: Commons.I18n.rightToLeft
  LayoutMirroring.childrenInherit: true

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  Text {
    width: parent.width
    textFormat: Text.PlainText
    text: strings.t("helpTitle")
    color: Commons.Color.popups.text
    font.family: Style.font.family
    font.pixelSize: Style.font.subtitle
    font.bold: true
    wrapMode: Text.WordWrap
  }

  QQC.Button {
    objectName: "helpBackButton"
    text: strings.t("helpBack")
    onClicked: root.closeRequested()
  }

  Repeater {
    model: [
      { heading: "helpOverviewTitle", body: "helpOverviewBody" },
      { heading: "helpNavigationTitle", body: "helpNavigationBody" },
      { heading: "helpMetadataTitle", body: "helpMetadataBody" },
      { heading: "helpCheckTitle", body: "helpCheckBody" },
      { heading: "helpUpdateTitle", body: "helpUpdateBody" },
      { heading: "helpSnapshotTitle", body: "helpSnapshotBody" },
      { heading: "helpRestoreTitle", body: "helpRestoreBody" },
      { heading: "helpStorageTitle", body: "helpStorageBody" },
      { heading: "helpErrorsTitle", body: "helpErrorsBody" }
    ]

    delegate: Column {
      required property var modelData
      width: root.width
      spacing: Style.space(3)

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: strings.t(modelData.heading)
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        font.bold: true
        wrapMode: Text.WordWrap
      }

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: strings.t(modelData.body)
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.bodySmall
        wrapMode: Text.WordWrap
      }
    }
  }
}
