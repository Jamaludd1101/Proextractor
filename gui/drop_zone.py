import os

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget


class DropZone(QWidget):
    files_dropped = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        # Aktifkan mode styling agar class selector QWidget jalan sempurna
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        layout = QVBoxLayout()
        self.label = QLabel("SERET & LEPAS ARSIP DI SINI")
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Pisahkan styling label untuk mencegah font tereset
        self.label.setStyleSheet("font-size: 14px; font-weight: bold; color: #555;")

        self.base_style = "DropZone { border: 2px dashed #aaa; border-radius: 8px; background-color: #f0f0f0; }"
        self.hover_style = "DropZone { border: 2px dashed #2196F3; background-color: #e3f2fd; border-radius: 8px; }"

        self.setStyleSheet(self.base_style)
        self.setMinimumHeight(100)
        layout.addWidget(self.label)
        self.setLayout(layout)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.accept()
            self.setStyleSheet(self.hover_style)
            self.label.setStyleSheet(
                "font-size: 14px; font-weight: bold; color: #2196F3;"
            )
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.setStyleSheet(self.base_style)
        self.label.setStyleSheet("font-size: 14px; font-weight: bold; color: #555;")

    def dropEvent(self, event):
        self.setStyleSheet(self.base_style)
        self.label.setStyleSheet("font-size: 14px; font-weight: bold; color: #555;")

        files = [
            u.toLocalFile()
            for u in event.mimeData().urls()
            if os.path.isfile(u.toLocalFile())
        ]
        if files:
            self.files_dropped.emit(files)
