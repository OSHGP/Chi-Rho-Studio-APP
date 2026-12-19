"""Local Presentation device controls, independent of service/media settings."""
from PySide6.QtCore import Qt
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import QComboBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


def device_key(device):
    return bytes(device.id()).hex()


class PresentationAudioWarning(QLabel):
    def __init__(self, output, translator, parent=None, *, preview=False):
        super().__init__(parent)
        self.output = output
        self.translator = translator
        self.preview = preview
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setStyleSheet(
            "border: 1px solid #c88400; border-radius: 4px; "
            "background: transparent; font-weight: 700; padding: 7px 10px;"
        )
        output.outputDeviceChanged.connect(self.refresh)
        output.deviceStatusChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        tr = self.translator.tr
        if getattr(self.output, "capture_failed", False):
            self.setText(tr(
                "settings.audio.capture_unavailable",
                "Some browser audio is unavailable because its listener could not start. "
                "Restart Chi Rho Studio to retry.",
            ))
            self.show()
            return
        reason = self.output.device_status
        if reason == "pending":
            self.setText(tr(
                "settings.audio.preview_device_checking" if self.preview else "settings.audio.device_checking",
                "Checking enlarged Media Preview audio output..." if self.preview else "Checking Presentation audio output...",
            ))
            self.show()
            return
        if not reason:
            self.hide()
            return
        name = self.output.output_device_name or tr("settings.audio.system_default", "System default")
        self.setText(tr(
            "settings.audio.preview_device_unavailable" if self.preview else "settings.audio.device_unavailable",
            ("Enlarged Media Preview audio output is unavailable: {device}. The preview is silent. "
             "Choose an available output in Settings > Audio.") if self.preview else
            ("Presentation audio output is unavailable: {device}. Presentation is silent. "
             "Choose an available output in Settings > Audio."), device=name,
        ))
        self.show()


class PresentationAudioDeviceControls(QWidget):
    def __init__(self, output, translator, parent=None, *, preview=False):
        super().__init__(parent)
        self.output = output
        self.translator = translator
        self.preview = preview
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        self.combo = QComboBox(self)
        self.combo.setMinimumContentsLength(20)
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.apply = QPushButton(translator.tr("settings.audio.apply_device", "Apply audio output"), self)
        row = QHBoxLayout()
        row.addWidget(self.combo, 1)
        row.addWidget(self.apply)
        form.addRow(translator.tr(
            "settings.audio.preview_device" if preview else "settings.audio.presentation_device",
            "Enlarged Media Preview audio output" if preview else "Presentation audio output",
        ), row)
        layout.addLayout(form)
        note = QLabel(translator.tr(
            "settings.audio.preview_device_note" if preview else "settings.audio.presentation_device_note",
            ("Apply changes enlarged Media Preview sound immediately and remembers this device on this computer. "
             "Choose headphones to listen independently of Presentation and OBS. "
             "Preview volume is remembered; sound starts off each time the preview opens. "
             "These controls do not change a baked scene's output volume. "
             "If the selected device disappears, the preview stays silent until it returns "
             "or you choose another output.") if preview else
            ("Apply changes Presentation sound immediately and remembers this device on this computer. "
             "OBS and Media Details preview use their own audio routing. "
             "If the selected device disappears, Presentation stays silent until it returns "
             "or you choose another output."),
        ), self)
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(PresentationAudioWarning(output, translator, self, preview=preview))
        self.devices = QMediaDevices(self)
        self.devices.audioOutputsChanged.connect(self.populate)
        self.combo.currentIndexChanged.connect(self.refresh_apply)
        output.outputDeviceChanged.connect(self.populate)
        output.deviceStatusChanged.connect(self.refresh_apply)
        self.apply.clicked.connect(self.apply_device)
        self.populate()

    def populate(self):
        tr = self.translator.tr
        selected = self.combo.currentData() if self.combo.count() else self.output.output_device_id
        name = self.combo.currentText() if self.combo.count() else self.output.output_device_name
        if selected == self.output.output_device_id:
            name = self.output.output_device_name
        blocked = self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItem(tr("settings.audio.system_default", "System default"), "")
        for device in QMediaDevices.audioOutputs():
            self.combo.addItem(device.description(), device_key(device))
        index = self.combo.findData(selected)
        if index < 0:
            self.combo.addItem(tr("settings.audio.missing_device", "Unavailable: {device}", device=name), selected)
            index = self.combo.count() - 1
        self.combo.setCurrentIndex(index)
        self.combo.setToolTip(self.combo.currentText())
        self.combo.blockSignals(blocked)
        self.refresh_apply()

    def refresh_apply(self, *_args):
        key = self.combo.currentData() or ""
        available = not key or any(device_key(device) == key for device in QMediaDevices.audioOutputs())
        self.apply.setEnabled(available and self.output.device_status != "pending")
        self.combo.setToolTip(self.combo.currentText())

    def apply_device(self):
        self.output.set_output_device(self.combo.currentData() or "", self.combo.currentText())
