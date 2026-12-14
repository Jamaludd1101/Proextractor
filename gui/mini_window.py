import os

from PyQt6.QtCore import QStandardPaths, Qt, QTimer
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config.manager import ConfigManager
from core.extractor import ArchiveExtractor
from core.worker import WorkerThread


class MiniWindow(QWidget):
    def __init__(
        self,
        file_paths,
        dest_folder,
        mode="dialog",
        delete_original=False,
        delete_method="",
    ):
        super().__init__()
        self.config = ConfigManager()
        raw_paths = file_paths if isinstance(file_paths, list) else [file_paths]
        self.file_paths = [os.path.normpath(p) for p in raw_paths if p]
        self.dest_folder = dest_folder
        self.mode = mode
        self.worker = None

        self.setWindowTitle("Pro Extractor - Ekstraksi Cepat")
        self.setFixedSize(560, 520 if self.mode == "dialog" else 220)
        self.setWindowFlags(Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.main_layout = QVBoxLayout(self)

        self.delete_original = delete_original
        self.delete_method = delete_method or "Ke Recycle Bin"

        if self.mode == "dialog":
            self.init_dialog_ui(self.delete_original, self.delete_method)
        else:
            self.init_instant_ui(self.delete_original, self.delete_method)

    def init_dialog_ui(self, delete_original, delete_method):
        group_files = QGroupBox("Daftar Berkas Terpilih")
        layout_files = QVBoxLayout(group_files)
        self.file_list = QListWidget()
        for f in self.file_paths:
            self.file_list.addItem(f)
        layout_files.addWidget(self.file_list)

        btn_files_layout = QHBoxLayout()
        self.btn_add_file = QPushButton("+ Tambah File")
        self.btn_add_file.clicked.connect(self.add_file)
        self.btn_remove_file = QPushButton("- Hapus File")
        self.btn_remove_file.clicked.connect(self.remove_file)
        btn_files_layout.addWidget(self.btn_add_file)
        btn_files_layout.addWidget(self.btn_remove_file)
        layout_files.addLayout(btn_files_layout)
        self.main_layout.addWidget(group_files)

        group_dest = QGroupBox("Lokasi Tujuan")
        layout_dest = QHBoxLayout(group_dest)
        self.combo_dest = QComboBox()
        self.combo_dest.setEditable(True)
        self.combo_dest.addItem(self.dest_folder)

        favorites = [
            QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.DownloadLocation
            ),
            QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.DesktopLocation
            ),
            QStandardPaths.writableLocation(
                QStandardPaths.StandardLocation.DocumentsLocation
            ),
        ]
        for fav in sorted(set(favorites + self.config.data["favorites"])):
            if fav != self.dest_folder and fav:
                self.combo_dest.addItem(fav)

        self.btn_browse = QPushButton("Browse...")
        self.btn_browse.clicked.connect(self.browse_folder)
        layout_dest.addWidget(self.combo_dest, 1)
        layout_dest.addWidget(self.btn_browse)
        self.main_layout.addWidget(group_dest)

        group_settings = QGroupBox("Pengaturan")
        grid = QGridLayout(group_settings)

        self.chk_subfolder = QCheckBox("Buka folder baru (Subfolder)")
        self.chk_subfolder.setChecked(self.config.get("create_folder", True))
        self.chk_subfolder.toggled.connect(
            lambda v: self.config.set("create_folder", v)
        )
        grid.addWidget(self.chk_subfolder, 0, 0)

        self.chk_delete = QCheckBox("Hapus arsip setelah selesai")
        self.chk_delete.setChecked(self.delete_original)
        self.combo_del_method = QComboBox()
        self.combo_del_method.addItems(["Ke Recycle Bin", "Permanen"])
        if delete_method in ["Ke Recycle Bin", "Permanen"]:
            self.combo_del_method.setCurrentText(delete_method)
        self.combo_del_method.setEnabled(self.chk_delete.isChecked())
        self.chk_delete.toggled.connect(self.combo_del_method.setEnabled)
        grid.addWidget(self.chk_delete, 1, 0)
        grid.addWidget(self.combo_del_method, 1, 1)

        self.txt_password = QLineEdit()
        self.txt_password.setPlaceholderText("Sandi Arsip")
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
        grid.addWidget(self.txt_password, 2, 0, 1, 2)

        self.main_layout.addWidget(group_settings)

        self.lbl_status = QLabel("Siap mengekstrak...")
        self.main_layout.addWidget(self.lbl_status)
        self.progress_bar = QProgressBar()
        self.main_layout.addWidget(self.progress_bar)

        btn_action_layout = QHBoxLayout()
        btn_action_layout.addStretch()
        self.btn_extract = QPushButton("Ekstrak")
        self.btn_extract.clicked.connect(self.start_dialog_extraction)
        self.btn_close = QPushButton("Batal")
        self.btn_close.clicked.connect(self.close_or_cancel)
        btn_action_layout.addWidget(self.btn_extract)
        btn_action_layout.addWidget(self.btn_close)
        self.main_layout.addLayout(btn_action_layout)

    def init_instant_ui(self, delete_original, delete_method):
        self.lbl_status = QLabel("Memulai ekstraksi otomatis...")
        self.main_layout.addWidget(self.lbl_status)
        self.progress_bar = QProgressBar()
        self.main_layout.addWidget(self.progress_bar)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.btn_close = QPushButton("Batal")
        self.btn_close.clicked.connect(self.close_or_cancel)
        btn_layout.addWidget(self.btn_close)
        self.main_layout.addLayout(btn_layout)

        options = {
            "create_folder": False,
            "delete_original": delete_original,
            "delete_method": delete_method,
            "password": "",
            "conflict_policy": "Ubah Nama",
            "mode": "instant",
        }
        self.run_worker(self.file_paths, self.dest_folder, options)

    def add_files(self, files):
        """
        Dipanggil secara real-time oleh Dispatcher (IPC) saat pengguna menyeleksi
        file tambahan dari Windows Explorer ketika jendela sudah terbuka.
        """
        if self.mode == "dialog" and hasattr(self, "file_list"):
            existing = {
                os.path.normcase(self.file_list.item(i).text())
                for i in range(self.file_list.count())
            }
            self.file_list.setUpdatesEnabled(False)
            try:
                for f in files:
                    f_norm = os.path.normpath(f)
                    f_key = os.path.normcase(f_norm)
                    if (
                        f_key not in existing
                        and os.path.isfile(f_norm)
                        and ArchiveExtractor.is_supported(f_norm)
                    ):
                        self.file_list.addItem(f_norm)
                        self.file_paths.append(f_norm)
                        existing.add(f_key)
            finally:
                self.file_list.setUpdatesEnabled(True)
        elif self.mode == "instant":
            existing = {os.path.normcase(p) for p in self.file_paths}
            new_valid = []
            for f in files:
                f_norm = os.path.normpath(f)
                f_key = os.path.normcase(f_norm)
                if (
                    f_key not in existing
                    and os.path.isfile(f_norm)
                    and ArchiveExtractor.is_supported(f_norm)
                ):
                    self.file_paths.append(f_norm)
                    existing.add(f_key)
                    new_valid.append(f_norm)
            if new_valid:
                if self.worker and self.worker.isRunning():
                    self.worker.enqueue_files(new_valid)
                else:
                    options = {
                        "create_folder": False,
                        "delete_original": self.delete_original,
                        "delete_method": self.delete_method,
                        "password": "",
                        "conflict_policy": "Ubah Nama",
                        "mode": "instant",
                    }
                    self.run_worker(new_valid, self.dest_folder, options)

    def add_file(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Tambah File Arsip",
            "",
            "Archive Files (*.zip *.rar *.7z *.tar *.gz *.bz2 *.xz *.tgz)",
        )
        self.add_files(files)

    def remove_file(self):
        current_item = self.file_list.currentItem()
        if current_item:
            removed_text = current_item.text()
            self.file_list.takeItem(self.file_list.row(current_item))
            self.file_paths = [
                p
                for p in self.file_paths
                if os.path.normcase(p) != os.path.normcase(removed_text)
            ]

    def browse_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Pilih Folder", self.combo_dest.currentText()
        )
        if folder:
            self.combo_dest.setCurrentText(os.path.normpath(folder))

    def start_dialog_extraction(self):
        current_files = [
            self.file_list.item(i).text() for i in range(self.file_list.count())
        ]
        if not current_files:
            return

        dest = self.combo_dest.currentText()
        self.config.add_history(dest)

        options = {
            "create_folder": self.chk_subfolder.isChecked(),
            "delete_original": self.chk_delete.isChecked(),
            "delete_method": self.combo_del_method.currentText(),
            "password": self.txt_password.text(),
            "conflict_policy": "Ubah Nama",
            "mode": "dialog",
        }
        self.btn_extract.setEnabled(False)
        self.btn_add_file.setEnabled(False)
        self.btn_remove_file.setEnabled(False)
        self.run_worker(current_files, dest, options)

    def run_worker(self, files, dest, options):
        self.lbl_status.setText("Sedang mengekstrak...")
        self.worker = WorkerThread(files, dest, options)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.log.connect(self.lbl_status.setText)
        self.worker.done.connect(self.on_finished)
        self.worker.start()

    def close_or_cancel(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.btn_close.setEnabled(False)
        else:
            self.close()

    def on_finished(self, success, msg):
        self.btn_close.setText("Keluar")
        self.btn_close.setEnabled(True)

        if success:
            self.lbl_status.setText("Selesai!")
            self.progress_bar.setValue(100)

            if self.mode == "instant":
                QTimer.singleShot(500, self.close)
        else:
            self.lbl_status.setText(f"Gagal: {msg}")
            if self.mode == "dialog":
                self.btn_extract.setEnabled(True)
                self.btn_add_file.setEnabled(True)
                self.btn_remove_file.setEnabled(True)

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(3000)
        event.accept()
