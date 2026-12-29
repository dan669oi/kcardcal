import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Rectangle {
    id: root
    color: Kirigami.Theme.backgroundColor
    property bool busy: false
    property string errorMsg: ""

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 24
        spacing: 14

        Kirigami.Heading { text: backend.tr.setup_heading; level: 2 }
        Controls.Label {
            text: backend.tr.setup_desc
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
            opacity: 0.8
        }

        Controls.ComboBox {
            id: provBox
            Layout.fillWidth: true
            enabled: !root.busy
            model: [backend.tr.setup_prov_icloud, backend.tr.setup_prov_google, backend.tr.setup_prov_custom]
        }

        Controls.Label {
            visible: provBox.currentIndex === 1
            text: backend.tr.setup_google_hint
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
            font.pointSize: 9
            opacity: 0.85
        }

        Controls.TextField {
            id: urlField
            Layout.fillWidth: true
            enabled: !root.busy
            visible: provBox.currentIndex === 2
            placeholderText: backend.tr.setup_ph_url
        }

        Controls.TextField {
            id: emailField
            Layout.fillWidth: true
            enabled: !root.busy
            placeholderText: provBox.currentIndex === 1 ? backend.tr.setup_ph_google_id : backend.tr.setup_ph_email
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Controls.TextField {
                id: passField
                Layout.fillWidth: true
                enabled: !root.busy
                echoMode: showPassBtn.checked ? TextInput.Normal : TextInput.Password
                placeholderText: provBox.currentIndex === 1 ? backend.tr.setup_ph_google_secret : backend.tr.setup_ph_pass
            }
            Controls.ToolButton {
                id: showPassBtn
                enabled: !root.busy
                checkable: true
                checked: true
                icon.name: checked ? "view-visible" : "view-hidden"
            }
        }

        RowLayout {
            Layout.fillWidth: true
            visible: root.busy
            spacing: 10
            Controls.BusyIndicator { running: root.busy; Layout.preferredWidth: 28; Layout.preferredHeight: 28 }
            Controls.Label {
                text: backend.tr.setup_busy
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
                font.bold: true
            }
        }

        Controls.Label {
            visible: root.errorMsg !== ""
            text: backend.tr.setup_err_prefix + root.errorMsg
            color: "#e74c3c"
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            Controls.Button {
                icon.name: "dialog-ok-apply"
                text: root.busy ? backend.tr.setup_btn_busy : backend.tr.setup_btn_save
                highlighted: true
                enabled: !root.busy
                onClicked: {
                    if (emailField.text.trim() !== "" && passField.text.trim() !== "") {
                        root.busy = true;
                        root.errorMsg = "";
                        var prov = provBox.currentIndex === 0 ? "icloud" : (provBox.currentIndex === 1 ? "google" : "custom");
                        backend.setupAccount(prov, emailField.text, passField.text, urlField.text);
                    }
                }
            }
        }
    }

    Connections {
        target: backend
        function onSetupFinished(ok, msg) {
            root.busy = false;
            if (!ok) root.errorMsg = msg;
        }
    }
}
