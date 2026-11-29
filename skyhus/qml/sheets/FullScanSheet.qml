import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import Skyhus
import "../components" as UI

// The sheet "Full check" (feature 0022): how often the client checks all items on OneDrive.
// The choice goes to monitor_fullscan_frequency in the config of the account.
UI.Sheet {
    id: sheet
    objectName: "fullScanSheet"

    required property var controller
    readonly property var sheetData: controller.fullScanSheet

    closePolicy: T.Popup.NoAutoClose
    visible: sheetData.open === true
    title: "Full check"

    Text {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: "In a full check, the client gets the list of all items on OneDrive for \"" + (sheet.sheetData.name || "")
              + "\" and compares it with this computer. On a large drive this takes many minutes and uses much power."
        font: Theme.body
        color: Theme.textPrimary
    }
    Text {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: "The normal syncs continue in all cases: they get the changes on OneDrive and send the changes on this "
              + "computer. The full check is a safety net for rare changes that a normal sync does not see. "
              + "It does not delete files."
        font: Theme.caption
        color: Theme.textSecondary
    }

    Repeater {
        model: sheet.sheetData.choices || []

        RowLayout {
            objectName: "fullScanChoice"
            required property var modelData
            Layout.fillWidth: true
            spacing: Theme.spacingS

            UI.CheckBox {
                objectName: "fullScanChoiceBox"
                Layout.alignment: Qt.AlignTop
                checked: sheet.sheetData.choice === modelData.key
                onClicked: {
                    sheet.controller.chooseFullScan(modelData.key)
                    checked = Qt.binding(function() { return sheet.sheetData.choice === modelData.key })
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                Text {
                    Layout.fillWidth: true
                    text: modelData.label
                    font: Theme.body
                    color: Theme.textPrimary
                }
                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: modelData.detail
                    font: Theme.caption
                    color: Theme.textSecondary
                }
            }
        }
    }

    Text {
        objectName: "fullScanCurrent"
        Layout.fillWidth: true
        visible: (sheet.sheetData.current || "") !== ""
        wrapMode: Text.Wrap
        text: sheet.sheetData.current || ""
        font: Theme.caption
        color: Theme.textSecondary
    }
    Text {
        Layout.fillWidth: true
        visible: sheet.sheetData.restarts === true
        wrapMode: Text.Wrap
        text: "Skyhus restarts the service to use the new setting."
        font: Theme.caption
        color: Theme.textSecondary
    }

    buttons: [
        UI.SecondaryButton {
            text: "Cancel"
            onClicked: sheet.controller.closeFullScan()
        },
        UI.PrimaryButton {
            objectName: "saveFullScanButton"
            text: "Save"
            enabled: sheet.sheetData.canSave === true
            onClicked: sheet.controller.saveFullScan()
        }
    ]
}
