import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Rectangle {
    id: root
    color: Kirigami.Theme.backgroundColor
    property int weekOffset: 0
    property int startHourGrid: 8
    property int endHourGrid: 20
    property real hourHeight: 68

    property string selFile: ""
    property string selCalId: ""
    property string selSummary: ""
    property string selDate: ""
    property string selTime: "10:00"
    property string selDuration: "60"
    property string selLocation: ""
    property string selDesc: ""
    property bool inspectorOpen: false

    function colWeight(idx) {
        return idx >= 5 ? 0.58 : 1.0;
    }

    function dayColWidth(idx, totalW) {
        var usable = totalW - 48;
        var unit = usable / 6.16;
        return unit * colWeight(idx);
    }

    function dayColX(idx, totalW) {
        var x = 48;
        for (var i = 0; i < idx; i++) x += dayColWidth(i, totalW);
        return x;
    }
    function getMonday(offset) {
        var d = new Date();
        var day = d.getDay();
        var diff = d.getDate() - day + (day === 0 ? -6 : 1) + (offset * 7);
        var mon = new Date(d.setDate(diff));
        mon.setHours(0, 0, 0, 0);
        return mon;
    }

    function dayDate(dayIdx) {
        var m = getMonday(weekOffset);
        m.setDate(m.getDate() + dayIdx);
        return m;
    }

    function isoDate(d) {
        return Qt.formatDate(d, "yyyy-MM-dd");
    }

    function displayDateFromIso(iso) {
        if (backend.lang !== "cs") return iso;
        var p = iso.split("-");
        return p.length === 3 ? (parseInt(p[2], 10) + ". " + parseInt(p[1], 10) + ". " + p[0]) : iso;
    }

    function eventsForDay(dayIdx, wantAllDay) {
        var target = isoDate(dayDate(dayIdx));
        var res = new Array();
        var all = backend.events;
        for (var i = 0; i < all.length; i++) {
            if (all[i].dateIso === target && Boolean(all[i].allDay) === wantAllDay) res.push(all[i]);
        }
        return res;
    }

    function maxAllDayInWeek() {
        var m = 0;
        for (var d = 0; d < 7; d++) {
            var c = eventsForDay(d, true).length;
            if (c > m) m = c;
        }
        return m;
    }

    function selectNew(dateStr, timeStr) {
        selFile = "";
        selCalId = backend.calendarsMeta.length > 0 ? backend.calendarsMeta[0].id : "home";
        selSummary = "";
        selDate = displayDateFromIso(dateStr);
        selTime = timeStr;
        selDuration = "60";
        selLocation = "";
        selDesc = "";
        inspectorOpen = true;
        calSelect.currentIndex = Math.max(0, calSelect.indexOfValue(selCalId));
    }

    function selectEvent(ev) {
        selFile = ev.file;
        selCalId = ev.calId;
        selSummary = ev.summary;
        selDate = displayDateFromIso(ev.dateIso);
        selTime = ev.startHm;
        selDuration = String(Math.round(ev.durationH * 60));
        selLocation = ev.location;
        selDesc = ev.description;
        inspectorOpen = true;
        calSelect.currentIndex = Math.max(0, calSelect.indexOfValue(selCalId));
    }
    Rectangle {
        id: inspectorPanel
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.right: parent.right
        width: root.inspectorOpen ? 290 : 0
        visible: root.inspectorOpen
        color: Qt.rgba(0, 0, 0, 0.18)

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 14
            spacing: 8

            RowLayout {
                Layout.fillWidth: true
                Kirigami.Heading { text: root.selFile === "" ? backend.tr.new_event : backend.tr.event_detail; level: 3; Layout.fillWidth: true }
                Controls.ToolButton { icon.name: "window-close"; onClicked: root.inspectorOpen = false }
            }

            Controls.Label { text: backend.tr.lbl_event; opacity: 0.65; font.pointSize: 8 }
            Controls.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 146
                Controls.TextArea {
                    id: sumField
                    placeholderText: backend.tr.ph_event_title
                    text: root.selSummary
                    font.bold: true
                    wrapMode: TextEdit.Wrap
                }
            }

            Controls.ComboBox { id: calSelect; Layout.fillWidth: true; model: backend.calendarsMeta; textRole: "name"; valueRole: "id" }

            Controls.Label { text: backend.tr.lbl_location; opacity: 0.65; font.pointSize: 8 }
            Controls.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 64
                Controls.TextArea {
                    id: locField
                    placeholderText: backend.tr.ph_location
                    text: root.selLocation
                    wrapMode: TextEdit.Wrap
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Controls.TextField { id: dateField; Layout.fillWidth: true; text: root.selDate }
                Controls.TextField { id: timeField; Layout.preferredWidth: 62; text: root.selTime }
                Controls.TextField { id: durField; Layout.preferredWidth: 50; text: root.selDuration }
            }

            Controls.Label { text: backend.tr.lbl_notes; opacity: 0.65; font.pointSize: 8 }
            Controls.ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: 152
                Controls.TextArea {
                    id: descField
                    placeholderText: backend.tr.lbl_notes
                    text: root.selDesc
                    wrapMode: TextEdit.Wrap
                }
            }

            Item { Layout.fillHeight: true }

            RowLayout {
                Layout.fillWidth: true
                Controls.Button { visible: root.selFile !== ""; icon.name: "edit-delete"; text: backend.tr.btn_delete; onClicked: { backend.deleteEvent(root.selFile); root.inspectorOpen = false; } }
                Item { Layout.fillWidth: true }
                Controls.Button {
                    icon.name: "document-save"; text: backend.tr.btn_save; highlighted: true
                    onClicked: {
                        if (sumField.text.trim() !== "") {
                            backend.saveEvent(root.selFile, calSelect.currentValue, sumField.text, dateField.text, timeField.text, durField.text, locField.text, descField.text);
                            root.inspectorOpen = false;
                        }
                    }
                }
            }
        }
    }
    Item {
        id: mainArea
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: inspectorPanel.left

        Controls.ToolBar {
            id: topBar
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 44
            RowLayout {
                anchors.fill: parent
                anchors.margins: 6
                Controls.Label {
                    text: backend.tr.months[root.dayDate(0).getMonth()] + " " + root.dayDate(0).getFullYear()
                    font.bold: true
                    font.pointSize: 13
                    Layout.leftMargin: 6
                }
                Item { Layout.fillWidth: true }
                Controls.Button { icon.name: "list-add"; text: backend.tr.new_event; onClicked: root.selectNew(root.isoDate(new Date()), "10:00") }
                Controls.Button { icon.name: "go-previous"; onClicked: root.weekOffset-- }
                Controls.Button { text: backend.tr.btn_today; onClicked: root.weekOffset = 0 }
                Controls.Button { icon.name: "go-next"; onClicked: root.weekOffset++ }
            }
        }

        Item {
            id: daysHeader
            anchors.top: topBar.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: 36
            Repeater {
                model: backend.tr.days_short
                delegate: Item {
                    x: root.dayColX(index, daysHeader.width)
                    width: root.dayColWidth(index, daysHeader.width)
                    height: 36
                    property bool isToday: root.isoDate(root.dayDate(index)) === root.isoDate(new Date())
                    Row {
                        anchors.centerIn: parent
                        spacing: 2
                        Rectangle {
                            width: 22; height: 22; radius: 12
                            color: isToday ? "#e74c3c" : "transparent"
                            Controls.Label { anchors.centerIn: parent; text: Qt.formatDate(root.dayDate(index), backend.lang === "cs" ? "d." : "d"); font.bold: isToday; color: isToday ? "white" : Kirigami.Theme.textColor }
                        }
                        Controls.Label { anchors.verticalCenter: parent.verticalCenter; text: modelData; opacity: isToday ? 1.0 : 0.7; font.bold: isToday }
                    }
                }
            }
        }

        Item {
            id: allDayBar
            property int trigger: root.weekOffset + backend.events.length
            property int maxRows: trigger >= 0 ? root.maxAllDayInWeek() : 0
            visible: maxRows > 0
            anchors.top: daysHeader.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: maxRows > 0 ? (maxRows * 22 + 6) : 0
            Repeater {
                model: 7
                delegate: Column {
                    property int dIdx: index
                    x: root.dayColX(dIdx, allDayBar.width) + 2
                    width: root.dayColWidth(dIdx, allDayBar.width) - 4
                    y: 3
                    spacing: 2
                    Repeater {
                        model: allDayBar.trigger >= 0 ? root.eventsForDay(dIdx, true) : new Array()
                        delegate: Rectangle {
                            width: parent.width; height: 20; radius: 4
                            color: Qt.rgba(Qt.color(modelData.color).r, Qt.color(modelData.color).g, Qt.color(modelData.color).b, 0.36)
                            border.color: modelData.color; border.width: 1
                            Rectangle { width: 4; height: parent.height; radius: 2; color: modelData.color }
                            Controls.Label { anchors.fill: parent; anchors.leftMargin: 7; anchors.rightMargin: 4; verticalAlignment: Text.AlignVCenter; text: modelData.summary; font.bold: true; font.pointSize: 8; elide: Text.ElideRight }
                            MouseArea { anchors.fill: parent; onClicked: root.selectEvent(modelData) }
                        }
                    }
                }
            }
        }

        Kirigami.Separator {
            id: headerSep
            anchors.top: allDayBar.bottom
            anchors.left: parent.left
            anchors.right: parent.right
        }

        Flickable {
            id: gridFlick
            anchors.top: headerSep.bottom
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            contentWidth: width
            contentHeight: (root.endHourGrid - root.startHourGrid) * root.hourHeight
            clip: true
            Controls.ScrollBar.vertical: Controls.ScrollBar {}

            Item {
                width: gridFlick.width
                height: gridFlick.contentHeight

                Column {
                    width: 48
                    height: parent.height
                    Repeater {
                        model: root.endHourGrid - root.startHourGrid
                        delegate: Item {
                            width: 48; height: root.hourHeight
                            Controls.Label { anchors.right: parent.right; anchors.rightMargin: 8; y: -7; text: (root.startHourGrid + index) + ":00"; font.pointSize: 8; opacity: 0.55 }
                        }
                    }
                }

                Repeater {
                    model: 7
                    delegate: Item {
                        id: dayCol
                        property int dayIndex: index
                        property int refreshTrigger: root.weekOffset + backend.events.length
                        x: root.dayColX(dayIndex, gridFlick.width)
                        width: root.dayColWidth(dayIndex, gridFlick.width)
                        height: gridFlick.contentHeight

                        Column {
                            anchors.fill: parent
                            Repeater {
                                model: root.endHourGrid - root.startHourGrid
                                delegate: Rectangle {
                                    width: dayCol.width
                                    height: root.hourHeight
                                    color: dayCol.dayIndex >= 5 ? Qt.rgba(0.5, 0.5, 0.5, 0.06) : "transparent"
                                    border.color: Qt.rgba(0.5, 0.5, 0.5, 0.16)
                                    border.width: 1
                                    MouseArea {
                                        anchors.fill: parent
                                        onClicked: {
                                            var h = root.startHourGrid + index;
                                            var hStr = (h < 10 ? "0" : "") + h + ":00";
                                            root.selectNew(root.isoDate(root.dayDate(dayCol.dayIndex)), hStr);
                                        }
                                    }
                                }
                            }
                        }

                        Repeater {
                            model: dayCol.refreshTrigger >= 0 ? root.eventsForDay(dayCol.dayIndex, false) : new Array()
                            delegate: Rectangle {
                                x: 2
                                width: dayCol.width - 4
                                y: modelData.allDay ? 2 : Math.max(0, (modelData.startHour - root.startHourGrid) * root.hourHeight)
                                height: modelData.allDay ? 24 : Math.max(28, modelData.durationH * root.hourHeight - 2)
                                radius: 4
                                color: Qt.rgba(Qt.color(modelData.color).r, Qt.color(modelData.color).g, Qt.color(modelData.color).b, 0.34)
                                border.color: modelData.color
                                border.width: 1
                                Rectangle { width: 4; height: parent.height; radius: 2; color: modelData.color }
                                Controls.Label {
                                    anchors.fill: parent
                                    anchors.leftMargin: 8; anchors.rightMargin: 4; anchors.topMargin: 3
                                    text: modelData.summary + (modelData.allDay ? "" : "\n" + modelData.startHm + "–" + modelData.endHm)
                                    font.bold: true; font.pointSize: 8; wrapMode: Text.WordWrap; elide: Text.ElideRight
                                }
                                MouseArea { anchors.fill: parent; onClicked: root.selectEvent(modelData) }
                            }
                        }
                    }
                }

                Rectangle {
                    property var now: new Date()
                    property real nowHour: now.getHours() + now.getMinutes() / 60.0
                    visible: root.weekOffset === 0 && nowHour >= root.startHourGrid && nowHour <= root.endHourGrid
                    x: 48
                    width: parent.width - 48
                    y: (nowHour - root.startHourGrid) * root.hourHeight
                    height: 2
                    color: "#e74c3c"
                    Rectangle { width: 8; height: 8; radius: 4; color: "#e74c3c"; x: -4; y: -3 }
                }
            }
        }
    }
}
