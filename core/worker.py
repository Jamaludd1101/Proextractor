import os
import shutil
import zipfile

import rarfile
from PyQt6.QtCore import QThread, pyqtSignal
from send2trash import send2trash

from .extractor import ArchiveExtractor


class TestWorker(QThread):
    log = pyqtSignal(str)
    done = pyqtSignal()

    def __init__(self, files, password=""):
        super().__init__()
        self.files = list(files)
        self.password = password

    def run(self):
        for f in self.files:
            self.log.emit(f"Menguji: {os.path.basename(f)}...")
            handler = ArchiveExtractor.get_extractor(f)
            if handler:
                handler.set_password(self.password)
                try:
                    handler.test_archive()
                except Exception as e:
                    self.log.emit(f"Gagal/Rusak ({os.path.basename(f)}): {e}")
                    return
        self.log.emit("Uji selesai. Arsip valid.")
        self.done.emit()


class WorkerThread(QThread):
    progress = pyqtSignal(int)
    log = pyqtSignal(str)
    done = pyqtSignal(bool, str)  # Menggunakan nama 'done' (bukan finished)
    ask_conflict = pyqtSignal(str, list)

    def __init__(self, files, dest, options):
        super().__init__()
        self.files = list(files)  # Proteksi mutasi list UI
        self.dest = dest
        self.options = options
        self.is_cancelled = False

    def cancel(self):
        self.is_cancelled = True

    def resolve_conflict(self, path):
        policy = self.options.get("conflict_policy", "Timpa")
        if policy == "Tanya":
            response = []
            self.ask_conflict.emit(path, response)
            return response[0] if response else "Timpa"
        return policy

    def run(self):
        total_files = len(self.files)
        success_count = 0
        error_msg = ""

        for i, file_path in enumerate(self.files):
            if self.is_cancelled:
                break

            self.log.emit(f"Mengekstrak: {os.path.basename(file_path)}...")
            handler = ArchiveExtractor.get_extractor(file_path)

            if not handler:
                self.log.emit(f"Format tidak didukung: {file_path}")
                continue

            handler.set_password(self.options.get("password", ""))

            target_dir = self.dest
            created_dir = None

            # PERBAIKAN: Hanya buat folder jika secara eksplisit disuruh (create_folder = True).
            # Hapus override paksa (len(self.files) > 1).
            if self.options.get("create_folder"):
                folder_name = os.path.splitext(os.path.basename(file_path))[0]
                target_dir = os.path.join(self.dest, folder_name)
                if not os.path.exists(target_dir):
                    os.makedirs(target_dir)
                    created_dir = target_dir

            def update_progress(pct):
                base_pct = int((i / total_files) * 100)
                file_pct = int((pct / 100) * (100 / total_files))
                self.progress.emit(base_pct + file_pct)

            try:
                handler.extract_all(
                    target_dir,
                    progress_cb=update_progress,
                    is_cancelled=lambda: self.is_cancelled,
                    conflict_cb=self.resolve_conflict,
                )
                success_count += 1
            except InterruptedError:
                # Rollback spesifik: HANYA subfolder dari file yang dibatalkan
                if created_dir and os.path.exists(created_dir):
                    shutil.rmtree(created_dir, ignore_errors=True)
                break
            except Exception as e:
                # Rollback amankan root target
                if created_dir and os.path.exists(created_dir):
                    shutil.rmtree(created_dir, ignore_errors=True)

                err_str = str(e).lower()
                if (
                    isinstance(e, rarfile.PasswordRequired)
                    or "password" in err_str
                    or "bad password" in err_str
                ):
                    error_msg = (
                        f"Gagal: Arsip dikunci sandi ({os.path.basename(file_path)})"
                    )
                elif isinstance(e, zipfile.BadZipFile):
                    error_msg = f"Gagal: File ZIP rusak ({os.path.basename(file_path)})"
                elif isinstance(e, rarfile.RarCannotExec):
                    error_msg = "Gagal: UnRAR.exe tidak ditemukan!"
                elif isinstance(e, OSError) and getattr(e, "errno", 0) == 28:
                    error_msg = "Gagal: Penyimpanan penuh!"
                else:
                    error_msg = f"Gagal/Rusak: {e!s}"

                self.log.emit(error_msg)
                self.is_cancelled = True
                break

            self.progress.emit(int(((i + 1) / total_files) * 100))

        if self.is_cancelled:
            self.done.emit(
                False, error_msg if error_msg else "Dibatalkan oleh pengguna."
            )
        else:
            if success_count == total_files and self.options.get("delete_original"):
                del_method = self.options.get("delete_method", "Ke Recycle Bin")
                self.log.emit("Menghapus arsip asli...")
                for f in self.files:
                    try:
                        if del_method == "Permanen":
                            os.remove(f)
                        else:
                            # Pencegahan penghapusan permanen tidak sengaja
                            send2trash(f)
                    except Exception:
                        self.log.emit(f"Gagal menghapus {os.path.basename(f)}")

            self.progress.emit(100)
            if success_count > 0:
                self.done.emit(True, f"{success_count} berkas berhasil diekstrak!")
            else:
                self.done.emit(False, "Tidak ada file valid yang diekstrak.")
