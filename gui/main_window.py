import os

from PyQt6.QtCore import QStandardPaths, Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config.manager import ConfigManager
from core.extractor import ArchiveExtractor
from core.worker import TestWorker, WorkerThread
from gui.drop_zone import DropZone


def format_size(size_bytes):
    if size_bytes == 0:
        return "0 B"
    size_name = ("B", "KB", "MB", "GB", "TB")
    i = 0
    while size_bytes >= 1024 and i < len(size_name) - 1:
        size_bytes /= 1024.0
        i += 1
    return f"{size_bytes:.2f} {size_name[i]}"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Pro Extractor")
        self.resize(650, 750)
        self.config_manager = ConfigManager()
        self.files_to_extract = []
        self.worker = None
        self.test_worker = None
        self.init_ui()

    def init_ui(self):
        main_widget = QWidget()
        self.main_layout = QVBoxLayout(main_widget)

        self.drop_zone = DropZone()
        self.drop_zone.files_dropped.connect(self.add_files)
        self.main_layout.addWidget(self.drop_zone)

        file_btn_layout = QHBoxLayout()
        self.btn_add_files = QPushButton("➕ Tambah Arsip")
        self.btn_add_files.clicked.connect(self.browse_files_manual)

        self.btn_remove_file = QPushButton("❌ Hapus Pilihan")
        self.btn_remove_file.clicked.connect(self.remove_selected_files)

        file_btn_layout.addWidget(self.btn_add_files)
        file_btn_layout.addWidget(self.btn_remove_file)
        file_btn_layout.addStretch()
        self.main_layout.addLayout(file_btn_layout)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Nama File", "Ukuran"])
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.main_layout.addWidget(self.table)

        self.main_layout.addWidget(QLabel("Lokasi Tujuan:"))
        dest_layout = QHBoxLayout()
        self.dest_combo = QComboBox()
        self.dest_combo.setEditable(True)
        self.sync_favorites_list()
        self.dest_combo.currentTextChanged.connect(self.check_favorite_status)
        dest_layout.addWidget(self.dest_combo, stretch=1)

        self.btn_browse = QPushButton("Telusuri...")
        self.btn_browse.clicked.connect(self.browse_dest)
        dest_layout.addWidget(self.btn_browse)

        self.btn_fav = QPushButton("☆")
        self.btn_fav.setToolTip("Tambah ke Favorit")
        self.btn_fav.clicked.connect(self.toggle_favorite)
        dest_layout.addWidget(self.btn_fav)
        self.main_layout.addLayout(dest_layout)

        # Seksi Ekstra Form
        form_layout = QHBoxLayout()
        self.txt_password = QLineEdit()
        self.txt_password.setPlaceholderText("Kata sandi (kosongkan bila tidak ada)")
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
        form_layout.addWidget(QLabel("🔑 Sandi:"))
        form_layout.addWidget(self.txt_password, stretch=1)

        self.combo_conflict = QComboBox()
        self.combo_conflict.addItems(["Timpa", "Tanya", "Lewati", "Ubah Nama"])
        form_layout.addWidget(QLabel("Konflik File:"))
        form_layout.addWidget(self.combo_conflict)
        self.main_layout.addLayout(form_layout)

        opt_layout = QVBoxLayout()
        self.cb_folder = QCheckBox("Buat folder baru (Subfolder) untuk setiap arsip")
        self.cb_folder.setChecked(self.config_manager.get("create_folder", True))
        self.cb_folder.toggled.connect(
            lambda v: self.config_manager.set("create_folder", v)
        )
        opt_layout.addWidget(self.cb_folder)

        del_layout = QHBoxLayout()
        self.cb_delete = QCheckBox("Hapus arsip asli setelah selesai")
        self.cb_delete.setChecked(False)
        self.cb_delete.toggled.connect(self.toggle_delete_method)

        self.delete_method_combo = QComboBox()
        self.delete_method_combo.addItems(["Ke Recycle Bin", "Permanen"])
        self.delete_method_combo.setEnabled(False)

        del_layout.addWidget(self.cb_delete)
        del_layout.addWidget(self.delete_method_combo)
        del_layout.addStretch()
        opt_layout.addLayout(del_layout)
        self.main_layout.addLayout(opt_layout)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.main_layout.addWidget(self.progress_bar)

        self.lbl_status = QLabel("Siap digunakan")
        self.main_layout.addWidget(self.lbl_status)

        btn_layout = QHBoxLayout()
        self.btn_test = QPushButton("UJI ARSIP")
        self.btn_test.clicked.connect(self.test_archives)
        btn_layout.addWidget(self.btn_test)

        self.btn_extract = QPushButton("EKSTRAK")
        self.btn_extract.clicked.connect(self.start_extraction)
        btn_layout.addWidget(self.btn_extract)

        self.btn_cancel = QPushButton("BATAL")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel_extraction)
        btn_layout.addWidget(self.btn_cancel)
        self.main_layout.addLayout(btn_layout)

        self.setCentralWidget(main_widget)
        if self.config_manager.data["history"]:
            self.dest_combo.setCurrentText(self.config_manager.data["history"][0])

    def sync_favorites_list(self):
        self.dest_combo.clear()
        std_paths = [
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
        all_favs = sorted(set(std_paths + self.config_manager.data["favorites"]))
        self.dest_combo.addItems([p for p in all_favs if p])

    def add_files(self, files):
        for f in files:
            f_norm = os.path.normpath(f)
            if f_norm not in self.files_to_extract and ArchiveExtractor.is_supported(
                f_norm
            ):
                try:
                    size_bytes = os.path.getsize(f_norm)
                    self.files_to_extract.append(f_norm)
                    row = self.table.rowCount()
                    self.table.insertRow(row)
                    item_name = QTableWidgetItem(os.path.basename(f_norm))
                    item_name.setData(Qt.ItemDataRole.UserRole, f_norm)
                    self.table.setItem(row, 0, item_name)
                    self.table.setItem(
                        row, 1, QTableWidgetItem(format_size(size_bytes))
                    )
                except Exception:
                    pass

    def browse_files_manual(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Pilih Arsip",
            "",
            "Arsip (*.zip *.7z *.rar *.tar *.gz *.bz2 *.xz *.tgz);;Semua File (*)",
        )
        if files:
            self.add_files(files)

    def remove_selected_files(self):
        for item in self.table.selectedItems():
            if item.column() == 0:
                fp = item.data(Qt.ItemDataRole.UserRole)
                if fp in self.files_to_extract:
                    self.files_to_extract.remove(fp)
                self.table.removeRow(item.row())

    def toggle_delete_method(self):
        self.delete_method_combo.setEnabled(self.cb_delete.isChecked())

    def browse_dest(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Pilih Lokasi", self.dest_combo.currentText()
        )
        if folder:
            folder = os.path.normpath(folder)
            self.dest_combo.setCurrentText(folder)

    def check_favorite_status(self, text):
        self.btn_fav.setText("⭐" if self.config_manager.is_favorite(text) else "☆")

    def toggle_favorite(self):
        curr = self.dest_combo.currentText()
        if curr:
            self.config_manager.toggle_favorite(curr)
            self.check_favorite_status(curr)
            self.sync_favorites_list()
            self.dest_combo.setCurrentText(curr)

    def test_archives(self):
        if not self.files_to_extract:
            return
        self.test_worker = TestWorker(self.files_to_extract, self.txt_password.text())
        self.test_worker.log.connect(self.lbl_status.setText)
        self.btn_test.setEnabled(False)
        self.test_worker.done.connect(lambda: self.btn_test.setEnabled(True))
        self.test_worker.start()

    def start_extraction(self):
        if not self.files_to_extract:
            QMessageBox.warning(self, "Kosong", "Tidak ada file!")
            return

        dest = self.dest_combo.currentText()
        if not dest or not os.path.exists(dest):
            QMessageBox.warning(self, "Error", "Folder tujuan tidak ditemukan!")
            return
        self.config_manager.add_history(dest)

        options = {
            "create_folder": self.cb_folder.isChecked(),
            "delete_original": self.cb_delete.isChecked(),
            "delete_method": self.delete_method_combo.currentText(),
            "password": self.txt_password.text(),
            "conflict_policy": self.combo_conflict.currentText(),
            "mode": "main",
        }

        self.worker = WorkerThread(self.files_to_extract, dest, options)
        self.worker.progress.connect(self.progress_bar.setValue)
        self.worker.log.connect(self.lbl_status.setText)
        self.worker.done.connect(self.on_extraction_finished)

        # BlockingQueuedConnection agar thread Worker ter-pause saat GUI QMessageBox terbuka
        self.worker.ask_conflict.connect(
            self.handle_gui_conflict, Qt.ConnectionType.BlockingQueuedConnection
        )

        self.set_ui_state(False)
        self.progress_bar.setValue(0)
        self.worker.start()

    def handle_gui_conflict(self, path, response_box):
        ans = QMessageBox.question(
            self,
            "Konflik Berkas",
            f"File sudah ada:\n{path}\n\nApakah Anda ingin menimpanya?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
            | QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Yes:
            response_box.append("Timpa")
        elif ans == QMessageBox.StandardButton.No:
            response_box.append("Lewati")
        else:
            response_box.append("Lewati")

    def cancel_extraction(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.lbl_status.setText("Membatalkan...")

    def on_extraction_finished(self, success, msg):
        self.set_ui_state(True)
        if success:
            QMessageBox.information(self, "Selesai", msg)
            self.table.setRowCount(0)
            self.files_to_extract.clear()
        else:
            QMessageBox.warning(self, "Informasi", msg)

    def set_ui_state(self, enabled):
        self.btn_extract.setEnabled(enabled)
        self.btn_test.setEnabled(enabled)
        self.btn_add_files.setEnabled(enabled)
        self.btn_remove_file.setEnabled(enabled)
        self.btn_cancel.setEnabled(not enabled)
        self.drop_zone.setAcceptDrops(enabled)
