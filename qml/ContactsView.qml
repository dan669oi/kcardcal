import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Rectangle {
    id: root
    color: Kirigami.Theme.backgroundColor
    property string searchQuery: ""
    property string selectedCategory: "__all__"
    property var selectedContact: backend.contacts.length > 0 ? backend.contacts[0] : null
    property bool editMode: false
    property string editFile: ""
    property string editUid: ""
    property string editFileHash: ""
    property int editAdrIndex: -1

    function startEdit(c) {
        editFile = c ? c.file : "";
        editUid = c ? (c.uid || "") : "";
        editFileHash = c ? (c.fileHash || "") : "";
        editAdrIndex = (c && c.adrIndex !== undefined) ? c.adrIndex : -1;
        fLast.text = c ? c.lastName : "";
        fFirst.text = c ? c.firstName : "";
        fOrg.text = c ? c.org : "";
        fTitle.text = c ? c.title : "";
        fPhone1.text = (c && c.phones.length > 0) ? c.phones[0].number : "";
        fPhone2.text = (c && c.phones.length > 1) ? c.phones[1].number : "";
        fEmail.text = (c && c.emails.length > 0) ? c.emails[0].address : "";
        fStreet.text = c ? c.street : "";
        fCity.text = c ? c.city : "";
        fNote.text = c ? c.note : "";
        editMode = true;
    }

    Connections {
        target: backend
        function onContactsChanged() {
            var list = backend.contacts;
            if (!root.selectedContact) {
                root.selectedContact = list.length > 0 ? list[0] : null;
                return;
            }
            var curFile = root.selectedContact.file;
            var curUid = root.selectedContact.uid || "";
            for (var i = 0; i < list.length; i++) {
                if (list[i].file === curFile && (!curUid || (list[i].uid || "") === curUid)) {
                    root.selectedContact = list[i];
                    return;
                }
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: 220
            Layout.minimumWidth: 220
            Layout.maximumWidth: 220
            color: Qt.rgba(0, 0, 0, 0.16)
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: 6
                Controls.Label { text: backend.tr.lists; font.bold: true; font.pointSize: 12; Layout.leftMargin: 6; Layout.topMargin: 4 }
                ListView {
                    id: catList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: backend.categories
                    Controls.ScrollBar.vertical: Controls.ScrollBar {}
                    delegate: Controls.ItemDelegate {
                        width: catList.width
                        height: 29
                        background: Rectangle { radius: 4; color: root.selectedCategory === modelData.id ? Qt.darker(Kirigami.Theme.highlightColor, 1.55) : (parent.hovered ? Qt.rgba(1,1,1,0.06) : "transparent"); border.color: root.selectedCategory === modelData.id ? Kirigami.Theme.highlightColor : "transparent"; border.width: 1 }
                        onClicked: {
                            root.selectedCategory = modelData.id;
                            backend.filterContacts(root.selectedCategory, root.searchQuery);
                        }
                        contentItem: RowLayout {
                            spacing: 6
                            Controls.Label { text: modelData.name; elide: Text.ElideRight; Layout.fillWidth: true; font.pointSize: 10; font.bold: root.selectedCategory === modelData.id }
                            Controls.Label { text: modelData.count; opacity: 0.78; font.pointSize: 9.5; Layout.rightMargin: 4 }
                        }
                    }
                }
            }
        }

        Kirigami.Separator { Layout.fillHeight: true }
        ColumnLayout {
            Layout.fillHeight: true
            Layout.preferredWidth: 245
            Layout.minimumWidth: 245
            Layout.maximumWidth: 245
            spacing: 0
            Controls.ToolBar {
                Layout.fillWidth: true
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 4
                    spacing: 4
                    Kirigami.SearchField {
                        Layout.fillWidth: true
                        placeholderText: backend.tr.search_placeholder.replace("{count}", listView.count)
                        onTextChanged: {
                            root.searchQuery = text;
                            backend.filterContacts(root.selectedCategory, root.searchQuery);
                        }
                    }
                    Controls.ToolButton {
                        icon.name: "list-add"
                        onClicked: root.startEdit(null)
                    }
                }
            }
            ListView {
                id: listView
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: backend.contacts
                Controls.ScrollBar.vertical: Controls.ScrollBar {}
                section.property: "section"
                section.criteria: ViewSection.FullString
                section.delegate: Rectangle {
                    width: listView.width - 10
                    height: 22
                    color: Qt.rgba(0.5, 0.5, 0.5, 0.12)
                    Controls.Label {
                        anchors.verticalCenter: parent.verticalCenter
                        anchors.left: parent.left
                        anchors.leftMargin: 10
                        text: section
                        font.bold: true
                        font.pointSize: 9
                        opacity: 0.8
                    }
                }
                delegate: Controls.ItemDelegate {
                    width: listView.width - 10
                    height: 50
                    background: Rectangle { radius: 4; color: (!root.editMode && root.selectedContact && root.selectedContact.file === modelData.file) ? Qt.darker(Kirigami.Theme.highlightColor, 1.55) : (parent.hovered ? Qt.rgba(1,1,1,0.06) : "transparent"); border.color: (!root.editMode && root.selectedContact && root.selectedContact.file === modelData.file) ? Kirigami.Theme.highlightColor : "transparent"; border.width: 1 }
                    onClicked: { root.editMode = false; root.selectedContact = modelData; }
                    contentItem: RowLayout {
                        spacing: 10
                        Rectangle {
                            width: 34; height: 34; radius: 17
                            color: modelData.avatarColor
                            Controls.Label { anchors.centerIn: parent; text: modelData.initials; color: "white"; font.bold: true; font.pointSize: 9 }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 1
                            Controls.Label { text: modelData.fn; font.bold: true; elide: Text.ElideRight; Layout.fillWidth: true }
                            Controls.Label { text: modelData.subtitle; font.pointSize: 8; opacity: 0.65; elide: Text.ElideRight; Layout.fillWidth: true; visible: text !== "" }
                        }
                    }
                }
            }
        }

        Kirigami.Separator { Layout.fillHeight: true }
        Flickable {
            Layout.fillHeight: true
            Layout.fillWidth: true
            contentHeight: (root.editMode ? editCol.implicitHeight : detailCol.implicitHeight) + 40
            clip: true

            ColumnLayout {
                id: editCol
                width: parent.width - 40
                x: 20; y: 20
                spacing: 10
                visible: root.editMode

                Kirigami.Heading { text: root.editFile === "" ? backend.tr.new_contact : backend.tr.edit_contact; level: 2 }
                Controls.TextField { id: fLast; Layout.fillWidth: true; placeholderText: backend.tr.ph_last_name }
                Controls.TextField { id: fFirst; Layout.fillWidth: true; placeholderText: backend.tr.ph_first_name }
                Controls.TextField { id: fOrg; Layout.fillWidth: true; placeholderText: backend.tr.ph_org }
                Controls.TextField { id: fTitle; Layout.fillWidth: true; placeholderText: backend.tr.ph_title }
                Controls.TextField { id: fPhone1; Layout.fillWidth: true; placeholderText: backend.tr.ph_phone1 }
                Controls.TextField { id: fPhone2; Layout.fillWidth: true; placeholderText: backend.tr.ph_phone2 }
                Controls.TextField { id: fEmail; Layout.fillWidth: true; placeholderText: backend.tr.ph_email }
                Controls.TextField { id: fStreet; Layout.fillWidth: true; placeholderText: backend.tr.ph_street }
                Controls.TextField { id: fCity; Layout.fillWidth: true; placeholderText: backend.tr.ph_city }
                Controls.TextArea { id: fNote; Layout.fillWidth: true; Layout.preferredHeight: 80; placeholderText: backend.tr.ph_note }

                RowLayout {
                    Layout.fillWidth: true
                    Controls.Button {
                        visible: root.editFile !== ""
                        icon.name: "edit-delete"
                        text: backend.tr.btn_delete
                        onClicked: { backend.deleteContact(root.editFile); root.editMode = false; root.selectedContact = null; }
                    }
                    Item { Layout.fillWidth: true }
                    Controls.Button { text: backend.tr.btn_cancel; onClicked: root.editMode = false }
                    Controls.Button {
                        icon.name: "document-save"
                        text: backend.tr.btn_save
                        highlighted: true
                        onClicked: {
                            var ok = backend.saveContact(
                                root.editFile, fFirst.text, fLast.text, fOrg.text, fTitle.text,
                                fPhone1.text, fPhone2.text, fEmail.text, fStreet.text, fCity.text, fNote.text,
                                root.editUid, root.editFileHash, root.editAdrIndex
                            );
                            if (ok) root.editMode = false;
                        }
                    }
                }
            }
            ColumnLayout {
                id: detailCol
                width: parent.width - 40
                x: 20; y: 24
                spacing: 12
                visible: !root.editMode && root.selectedContact !== null

                Rectangle {
                    Layout.alignment: Qt.AlignHCenter
                    width: 80; height: 80; radius: 40
                    color: root.selectedContact ? root.selectedContact.avatarColor : "#3daee9"
                    Controls.Label { anchors.centerIn: parent; text: root.selectedContact ? root.selectedContact.initials : ""; color: "white"; font.bold: true; font.pointSize: 22 }
                }
                Kirigami.Heading {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: root.selectedContact ? root.selectedContact.fn : ""
                    level: 2
                    wrapMode: Text.WordWrap
                }
                Controls.Label {
                    Layout.alignment: Qt.AlignHCenter
                    visible: text !== ""
                    text: root.selectedContact ? root.selectedContact.subtitle : ""
                    opacity: 0.7
                }
                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: 10
                    Controls.Button {
                        visible: root.selectedContact && root.selectedContact.phones.length > 0
                        icon.name: "call-start"
                        text: backend.tr.btn_call
                        highlighted: true
                        onClicked: backend.dialNumber(root.selectedContact.phones[0].number)
                    }
                    Controls.Button {
                        icon.name: "document-edit"
                        text: backend.tr.btn_edit
                        onClicked: root.startEdit(root.selectedContact)
                    }
                }
                Kirigami.AbstractCard {
                    Layout.fillWidth: true
                    visible: root.selectedContact && root.selectedContact.phones.length > 0
                    contentItem: ColumnLayout {
                        spacing: 8
                        Repeater {
                            model: root.selectedContact ? root.selectedContact.phones : new Array()
                            delegate: RowLayout {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Controls.Label { text: modelData.type; opacity: 0.6; font.pointSize: 8 }
                                    Controls.Label { text: modelData.number; font.bold: true; font.pointSize: 11 }
                                }
                                Controls.ToolButton { icon.name: "edit-copy"; onClicked: backend.copyText(modelData.number) }
                                Controls.ToolButton { icon.name: "call-start"; onClicked: backend.dialNumber(modelData.number) }
                            }
                        }
                    }
                }
                Kirigami.AbstractCard {
                    Layout.fillWidth: true
                    visible: root.selectedContact && root.selectedContact.emails.length > 0
                    contentItem: ColumnLayout {
                        spacing: 8
                        Repeater {
                            model: root.selectedContact ? root.selectedContact.emails : new Array()
                            delegate: RowLayout {
                                Layout.fillWidth: true
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Controls.Label { text: modelData.type; opacity: 0.6; font.pointSize: 8 }
                                    Controls.Label { text: modelData.address; font.pointSize: 10 }
                                }
                                Controls.ToolButton { icon.name: "edit-copy"; onClicked: backend.copyText(modelData.address) }
                            }
                        }
                    }
                }
                Kirigami.AbstractCard {
                    Layout.fillWidth: true
                    visible: root.selectedContact && root.selectedContact.addresses.length > 0
                    contentItem: ColumnLayout {
                        spacing: 6
                        Controls.Label { text: backend.tr.lbl_address; opacity: 0.6; font.pointSize: 8 }
                        Repeater {
                            model: root.selectedContact ? root.selectedContact.addresses : new Array()
                            delegate: Controls.Label { text: modelData; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                        }
                    }
                }
                Kirigami.AbstractCard {
                    Layout.fillWidth: true
                    visible: root.selectedContact && root.selectedContact.note !== ""
                    contentItem: ColumnLayout {
                        spacing: 6
                        Controls.Label { text: backend.tr.lbl_notes; opacity: 0.6; font.pointSize: 8 }
                        Controls.Label { text: root.selectedContact ? root.selectedContact.note : ""; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    }
                }
                Controls.Label {
                    visible: root.selectedContact && root.selectedContact.categories.length > 0
                    text: root.selectedContact ? backend.tr.lbl_lists + root.selectedContact.categories.join(", ") : ""
                    opacity: 0.65
                    font.pointSize: 9
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }
            }
        }
    }
}
