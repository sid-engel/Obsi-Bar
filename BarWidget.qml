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
    property bool personalTab: false
    property real workScrollOffset: 0
    property real personalScrollOffset: 0
    property var note: ({tasks: [], exists: false})
    property string errorMessage: ""
    property bool editingAvailable: true
    property bool loaded: false
    property bool demo: false
    property bool setupMode: false
    property string workerAction: ""
    property var readAfterSet: null
    property var staleDiskSnapshot: null
    property var setupValues: ({vault: "", dailyFolder: "Notes/Daily Notes", filename: "{month}.{day}.{year} - Daily Notes.md", sections: ["Work", "Carried Over"], personalSections: ["Personal"]})
    onSetupValuesChanged: {
        vaultField.text = setupValues.vault || ""
        folderField.text = setupValues.dailyFolder || ""
        filenameField.text = setupValues.filename || ""
        sectionsField.text = (setupValues.sections || []).join(", ")
        personalSectionsField.text = (setupValues.personalSections || []).join(", ")
        hideCompletedToggle.checked = setupValues.hideCompleted === true
    }
    property string configPath: setting("configPath", "")
    readonly property var personalSections: note.personalSections || ["Personal"]
    readonly property var tabTasks: note.tasks.filter(task => personalSections.includes(task.section) === personalTab)
    readonly property var visibleTasks: note.hideCompleted ? tabTasks.filter(task => !task.checked) : tabTasks
    readonly property int completed: tabTasks.filter(task => task.checked).length
    readonly property string helper: decodeURIComponent(Qt.resolvedUrl("tasks.py").toString().replace(/^file:\/\//, ""))

    function close() {
        if (popupOpen && !setupMode) rememberScroll()
        popupOpen = false
        setupMode = false
    }
    function open() {
        editingAvailable = true
        errorMessage = ""
        taskList.restoreOffset = personalTab ? personalScrollOffset : workScrollOffset
        popupOpen = true
        Qt.callLater(restoreScroll)
        refresh()
    }
    function selectTab(personal) {
        if (personalTab === personal) return
        rememberScroll()
        taskList.restoreOffset = personal ? personalScrollOffset : workScrollOffset
        personalTab = personal
        Qt.callLater(restoreScroll)
    }
    function rememberScroll() {
        taskList.cancelFlick()
        var offset = taskList.restoreOffset >= 0 ? taskList.restoreOffset : scrollOffset()
        if (personalTab) personalScrollOffset = offset
        else workScrollOffset = offset
    }
    function execute(action, args) {
        if (worker.running || demo) return
        workerAction = action
        if (action === "set") readAfterSet = null
        worker.command = ["python3", helper, action].concat(args)
        worker.running = true
    }
    function run(action, task, previousSnapshot) {
        if (worker.running || demo) return
        if (action === "list") staleDiskSnapshot = previousSnapshot || null
        var args = []
        if (configPath) args.push("--config", configPath)
        if (latestNote) args.push("--latest")
        if (task) args.push("--path", note.path, "--revision", note.revision,
                            "--offset", String(task.offset), "--checked", String(!task.checked))
        execute(action, args)
    }
    function refresh(previousSnapshot) { run("list", null, previousSnapshot) }
    function toggleTask(task) { if (!editingAvailable) return; errorMessage = ""; run("set", task) }
    function openSettings() {
        rememberScroll()
        setupMode = true
        errorMessage = ""
        execute("settings", configPath ? ["--config", configPath] : [])
    }
    function saveSettings() {
        errorMessage = ""
        var args = configPath ? ["--config", configPath] : []
        args.push("--vault", vaultField.text, "--daily-folder", folderField.text,
                  "--filename", filenameField.text, "--sections", sectionsField.text,
                  "--personal-sections", personalSectionsField.text,
                  "--hide-completed", String(hideCompletedToggle.checked))
        execute("configure", args)
    }
    function scrollOffset() {
        return Math.max(0, taskList.contentY - taskList.originY)
    }
    function restoreScroll() {
        if (!popupOpen || setupMode || taskList.restoreOffset < 0) return
        var maxOffset = Math.max(0, taskList.contentHeight - taskList.height)
        taskList.contentY = taskList.originY + Math.min(taskList.restoreOffset, maxOffset)
        taskList.restoreOffset = -1
    }
    onConfigPathChanged: { loaded = false; if (popupOpen) close() }

    Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
    Process {
        id: worker
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    var result = JSON.parse(text)
                    if (result.ok) {
                        if (root.workerAction === "settings") {
                            root.setupValues = result
                        } else if (root.workerAction === "configure") {
                            root.loaded = false
                            root.close()
                        } else {
                            if (root.workerAction === "set") {
                                root.readAfterSet = {path: root.note.path, revision: root.note.revision}
                            } else if (root.staleDiskSnapshot &&
                                       root.staleDiskSnapshot.path === result.path &&
                                       root.staleDiskSnapshot.revision === result.revision) {
                                // The editor confirmed the edit, but autosave has not reached disk.
                                return
                            }
                            if (root.workerAction === "list") root.staleDiskSnapshot = null
                            if (JSON.stringify(root.note) !== JSON.stringify(result)) {
                                if (taskList.restoreOffset < 0) taskList.restoreOffset = root.scrollOffset()
                                root.note = result
                                Qt.callLater(root.restoreScroll)
                            }
                            root.loaded = true
                        }
                    } else {
                        root.errorMessage = result.error || strings.t("failed")
                        if (result.editingUnavailable) root.editingAvailable = false
                    }
                } catch (e) { root.errorMessage = strings.t("failed") }
            }
        }
        onExited: function(code, status) {
            if (code !== 0) root.errorMessage = strings.t("failed")
            if (root.workerAction === "set" && root.readAfterSet) {
                const previousSnapshot = root.readAfterSet
                root.readAfterSet = null
                Qt.callLater(() => root.refresh(previousSnapshot))
            }
        }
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
                if (child !== taskList && child !== setupScroll) total += child.height
            }
            return total + Math.max(0, count - 1) * column.spacing
        }
        contentHeight: popup.fittedContentHeight(column.implicitHeight, maximumHeight)

        Column {
            id: column
            width: parent.width
            spacing: Style.space(8)
            Item {
                width: parent.width
                height: Math.max(titleText.implicitHeight, setupButton.height)
                Text {
                    id: titleText
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    textFormat: Text.PlainText
                    text: strings.t("title")
                    color: Commons.Color.popups.text
                    font.family: Style.font.family
                    font.pixelSize: Style.font.subtitle
                    font.bold: true
                }
                PanelActionButton {
                    id: refreshButton
                    anchors.right: setupButton.left
                    anchors.rightMargin: Style.space(4)
                    anchors.verticalCenter: parent.verticalCenter
                    iconText: "󰑐"
                    tooltipText: strings.t("refresh")
                    foreground: Commons.Color.popups.text
                    fontFamily: Style.font.family
                    fontSize: Style.font.subtitle
                    size: Style.space(26)
                    focusable: true
                    visible: !root.setupMode
                    enabled: !worker.running
                    onClicked: {
                        root.errorMessage = ""
                        root.refresh(root.staleDiskSnapshot)
                    }
                }
                PanelActionButton {
                    id: setupButton
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    iconText: "󰒓"
                    tooltipText: strings.t("settings")
                    foreground: Commons.Color.popups.text
                    fontFamily: Style.font.family
                    fontSize: Style.font.subtitle
                    size: Style.space(26)
                    focusable: true
                    enabled: !worker.running
                    onClicked: root.openSettings()
                }
            }
            Text {
                textFormat: Text.PlainText
                width: parent.width
                wrapMode: Text.Wrap
                visible: !root.setupMode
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
                text: root.errorMessage
                wrapMode: Text.WrapAnywhere
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.body
            }
            Row {
                visible: !root.setupMode && root.loaded && root.note.exists
                spacing: Style.space(6)
                Button {
                    id: workTabButton
                    text: strings.t("workTab")
                    selected: !root.personalTab
                    focusable: true
                    Accessible.role: Accessible.PageTab
                    Accessible.selected: selected
                    onClicked: root.selectTab(false)
                }
                Button {
                    id: personalTabButton
                    text: strings.t("personalTab")
                    selected: root.personalTab
                    focusable: true
                    Accessible.role: Accessible.PageTab
                    Accessible.selected: selected
                    onClicked: root.selectTab(true)
                }
            }
            Text {
                visible: !root.setupMode && root.loaded && root.visibleTasks.length === 0
                width: parent.width
                textFormat: Text.PlainText
                text: {
                    if (!root.note.exists) return strings.t("missing")
                    if (root.tabTasks.length > 0) return strings.t("allDone")
                    return root.personalTab ? strings.t("emptyPersonal") : strings.t("empty")
                }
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
                visible: !root.setupMode && root.visibleTasks.length > 0
                property real restoreOffset: -1
                clip: true
                model: root.visibleTasks
                spacing: Style.space(3)
                boundsBehavior: Flickable.StopAtBounds
                Controls.ScrollBar.vertical: Controls.ScrollBar {}
                delegate: Column {
                    id: taskRow
                    required property var modelData
                    required property int index
                    width: ListView.view.width
                    property bool firstInSection: (!root.personalTab || root.personalSections.length > 1) &&
                        (index === 0 || root.visibleTasks[index - 1]?.section !== modelData.section)
                    Text {
                        visible: taskRow.firstInSection
                        topPadding: Style.space(10)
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
                visible: !root.setupMode && root.tabTasks.length > 0
                textFormat: Text.PlainText
                text: strings.t("progress").arg(Commons.I18n.formatNumber(root.completed)).arg(Commons.I18n.formatNumber(root.tabTasks.length))
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.body
                opacity: 0.7
            }
            Row {
                visible: !root.setupMode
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
            }
            Flickable {
                id: setupScroll
                visible: root.setupMode
                width: parent.width
                height: visible ? Math.min(contentHeight, Math.max(0, popup.maximumHeight - popup.verticalContentInset - popup.controlsHeight)) : 0
                contentWidth: width
                contentHeight: setupForm.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                Controls.ScrollBar.vertical: Controls.ScrollBar {}
                Column {
                    id: setupForm
                    width: setupScroll.width
                    spacing: Style.space(6)
                    Text { textFormat: Text.PlainText; text: strings.t("vault"); color: Commons.Color.popups.text }
                    Controls.TextField { id: vaultField; width: parent.width; placeholderText: strings.t("vaultHint") }
                    Text { textFormat: Text.PlainText; text: strings.t("dailyFolder"); color: Commons.Color.popups.text }
                    Controls.TextField { id: folderField; width: parent.width }
                    Text { textFormat: Text.PlainText; text: strings.t("filename"); color: Commons.Color.popups.text }
                    Controls.TextField { id: filenameField; width: parent.width }
                    Text { textFormat: Text.PlainText; text: strings.t("sections"); color: Commons.Color.popups.text }
                    Controls.TextField { id: sectionsField; width: parent.width; placeholderText: strings.t("sectionsHint") }
                    Text { textFormat: Text.PlainText; text: strings.t("personalSections"); color: Commons.Color.popups.text }
                    Controls.TextField { id: personalSectionsField; width: parent.width; placeholderText: strings.t("personalSectionsHint") }
                    Toggle {
                        id: hideCompletedToggle
                        width: parent.width
                        label: strings.t("hideCompleted")
                        foreground: Commons.Color.popups.text
                        enabled: !worker.running
                        Accessible.role: Accessible.CheckBox
                        Accessible.name: label
                        Accessible.checkable: true
                        Accessible.checked: checked
                        Accessible.onPressAction: checked = !checked
                        onClicked: checked = !checked
                    }
                    Row {
                        spacing: Style.space(6)
                        Button { id: saveButton; text: strings.t("save"); enabled: !worker.running; onClicked: root.saveSettings() }
                        Button { text: strings.t("cancel"); enabled: !worker.running; onClicked: root.setupMode = false }
                    }
                }
            }
        }
    }
}
