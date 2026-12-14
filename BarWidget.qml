import QtQuick
import QtQuick.Controls as Controls
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
    id: root
    moduleName: "sid.obsidian-tasks"
    implicitWidth: button.implicitWidth
    implicitHeight: button.implicitHeight

    property bool popupOpen: false
    readonly property bool opened: popupOpen
    property bool latestNote: false
    property var note: ({tasks: [], exists: false})
    property string errorMessage: ""
    property bool editingAvailable: true
    property bool loaded: false
    property bool demo: false
    property string configPath: setting("configPath", "")
    readonly property int completed: note.tasks.filter(t => t.checked).length
    readonly property string helper: decodeURIComponent(Qt.resolvedUrl("tasks.py").toString().replace(/^file:\/\//, ""))

    function close() { popupOpen = false }
    function open() { editingAvailable = true; errorMessage = ""; popupOpen = true; refresh() }
    function run(action, task) {
        if (worker.running || demo) return
        var args = ["python3", helper, action]
        if (configPath) args.push("--config", configPath)
        if (latestNote) args.push("--latest")
        if (task) args.push("--path", note.path, "--revision", note.revision,
                            "--offset", String(task.offset), "--checked", String(!task.checked))
        worker.command = args
        worker.running = true
    }
    function refresh() { run("list", null) }
    function toggleTask(task) { if (!editingAvailable) return; errorMessage = ""; run("set", task) }
    onConfigPathChanged: { loaded = false; if (popupOpen) refresh() }

    Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
    Process {
        id: worker
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var result = JSON.parse(text)
                    if (result.ok) {
                        if (JSON.stringify(root.note) !== JSON.stringify(result)) root.note = result
                        root.loaded = true
                    } else {
                        root.errorMessage = result.error || strings.t("failed")
                        if (result.editingUnavailable) root.editingAvailable = false
                    }
                } catch (e) { root.errorMessage = strings.t("failed") }
            }
        }
        onExited: function(code, status) {
            if (code !== 0) root.errorMessage = strings.t("failed")
        }
    }
    // No background polling when closed. Reopening always resolves today's date.
    Timer {
        interval: 2000
        repeat: true
        running: root.popupOpen && !root.demo
        onTriggered: root.refresh()
    }
    WidgetButton {
        id: button
        anchors.fill: parent
        bar: root.bar
        text: " "
        fixedWidth: root.vertical ? root.barSize : Style.space(30)
        fixedHeight: root.vertical ? Style.space(30) : -1
        tooltipText: strings.t("tooltip")
        onPressed: function(mouseButton) {
            if (root.popupOpen) root.close()
            else root.open()
        }
        Image {
            anchors.centerIn: parent
            width: Style.space(19)
            height: width
            source: Quickshell.iconPath("obsidian", true)
            sourceSize.width: width * 2
            sourceSize.height: height * 2
        }
    }
    PopupCard {
        id: popup
        anchorItem: root
        bar: root.bar
        owner: root
        open: root.popupOpen
        contentWidth: popup.fittedContentWidth(Style.space(440))
        // Cap the entire popup, including headings, footer, and padding.
        readonly property real maximumHeight: Math.min(
            screenH > 0 ? Math.floor(screenH / 2) : Style.space(540),
            availableCardHeight > 0 ? availableCardHeight : Style.space(540))
        readonly property real controlsHeight: {
            var total = 0
            var count = 0
            for (var i = 0; i < column.children.length; i++) {
                var child = column.children[i]
                if (!child.visible) continue
                count++
                if (child !== taskList) total += child.height
            }
            return total + Math.max(0, count - 1) * column.spacing
        }
        contentHeight: popup.fittedContentHeight(column.implicitHeight, maximumHeight)

        Column {
            id: column
            width: parent.width
            spacing: Style.space(8)
            Text {
                textFormat: Text.PlainText
                text: strings.t("title")
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.subtitle
                font.bold: true
            }
            Text {
                textFormat: Text.PlainText
                width: parent.width
                wrapMode: Text.Wrap
                text: root.loaded ? ((root.note.historical || root.note.upcoming) ? strings.t("datedNote").arg(root.note.date) : root.note.date) : strings.t("loading")
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.body
                opacity: 0.7
            }
            Text {
                visible: root.errorMessage !== ""
                width: parent.width
                textFormat: Text.PlainText
                text: root.errorMessage + (!root.loaded ? "\n" + strings.t("setup") : "")
                wrapMode: Text.WrapAnywhere
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.body
            }
            Text {
                visible: root.loaded && root.note.tasks.length === 0
                width: parent.width
                textFormat: Text.PlainText
                text: root.note.exists ? strings.t("empty") : strings.t("missing")
                wrapMode: Text.Wrap
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.body
            }
            ListView {
                id: taskList
                objectName: "taskList"
                width: parent.width
                // Seed a viewport when switching from an empty model, so ListView
                // can instantiate delegates and measure their content height.
                height: visible ? Math.min(Math.max(Style.space(80), contentHeight), Math.max(0, popup.maximumHeight - popup.verticalContentInset - popup.controlsHeight)) : 0
                visible: root.note.tasks.length > 0
                clip: true
                model: root.note.tasks
                spacing: Style.space(3)
                boundsBehavior: Flickable.StopAtBounds
                Controls.ScrollBar.vertical: Controls.ScrollBar {}
                delegate: Column {
                    id: taskRow
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    property bool firstInSection: index === 0 || root.note.tasks[index - 1].section !== modelData.section
                    Text {
                        visible: taskRow.firstInSection
                        height: visible ? implicitHeight + Style.space(10) : 0
                        textFormat: Text.PlainText
                        text: taskRow.modelData.section
                        color: Commons.Color.popups.text
                        font.family: Style.font.family
                        font.pixelSize: Style.font.body
                        font.bold: true
                    }
                    Rectangle {
                        width: parent.width
                        height: Math.max(Style.space(34), taskLabel.implicitHeight + Style.space(12))
                        radius: Style.space(4)
                        color: taskMouse.containsMouse ? Qt.alpha(Commons.Color.popups.text, 0.08) : "transparent"
                        opacity: taskRow.modelData.checked ? 0.5 : 1
                        Row {
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.leftMargin: Style.space(4 + Math.min(taskRow.modelData.depth, 6) * 14)
                            anchors.rightMargin: Style.space(10)
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: Style.space(8)
                            Text {
                                textFormat: Text.PlainText
                                width: Style.space(20)
                                text: taskRow.modelData.checked ? "☑" : "☐"
                                color: Commons.Color.popups.text
                                font.family: Style.font.family
                                font.pixelSize: Style.font.subtitle
                            }
                            Text {
                                id: taskLabel
                                textFormat: Text.PlainText
                                width: parent.width - Style.space(28)
                                text: taskRow.modelData.text
                                wrapMode: Text.Wrap
                                color: Commons.Color.popups.text
                                font.family: Style.font.family
                                font.pixelSize: Style.font.body
                                font.strikeout: taskRow.modelData.checked
                            }
                        }
                        MouseArea {
                            id: taskMouse
                            objectName: "taskToggle-" + taskRow.index
                            anchors.fill: parent
                            hoverEnabled: true
                            enabled: root.editingAvailable && !worker.running
                            cursorShape: root.editingAvailable ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: root.toggleTask(taskRow.modelData)
                        }
                        Accessible.role: Accessible.CheckBox
                        Accessible.name: taskRow.modelData.text
                        Accessible.checkable: root.editingAvailable
                        Accessible.checked: taskRow.modelData.checked
                        Accessible.onPressAction: root.toggleTask(taskRow.modelData)
                    }
                }
            }
            Text {
                visible: root.note.tasks.length > 0
                textFormat: Text.PlainText
                text: strings.t("progress").arg(Commons.I18n.formatNumber(root.completed)).arg(Commons.I18n.formatNumber(root.note.tasks.length))
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.body
                opacity: 0.7
            }
            Row {
                spacing: Style.space(6)
                Button {
                    text: strings.t("open")
                    visible: root.note.exists
                    onClicked: { Quickshell.execDetached(["xdg-open", root.note.uri]); root.close() }
                }
                Button {
                    id: latestButton
                    text: root.latestNote ? strings.t("today") : strings.t("latest")
                    visible: root.latestNote || (root.loaded && !root.note.exists)
                    enabled: !worker.running
                    onClicked: { root.latestNote = !root.latestNote; root.errorMessage = ""; root.refresh() }
                }
                Button {
                    text: strings.t("refresh")
                    enabled: !worker.running
                    onClicked: { root.errorMessage = ""; root.refresh() }
                }
            }
        }
    }
}
