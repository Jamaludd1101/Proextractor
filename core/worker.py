import os
from collections import deque

from PyQt6.QtCore import QMutex, QMutexLocker, QThread, pyqtSignal
from send2trash import send2trash

from core.extractor import ArchiveExtractor


class WorkerThread(QThread):
    """Worker latar belakang dengan antrean dinamis thread-safe untuk ekstraksi batch & file besar."""

    progress = pyqtSignal(int)
    log = pyqtSignal(str)
    done = pyqtSignal(bool, str)
    ask_conflict = pyqtSignal(str, list)

    def __init__(self, files, dest_folder, options, parent=None):
        super().__init__(parent)
        self.dest_folder = dest_folder
        self.options = options or {}

        self._queue = deque(files)
        self._queue_mutex = QMutex()
        self._total_items = len(files)
        self._processed_items = 0

        self._is_cancelled = False
        self._remembered_conflict_policy = None

    def enqueue_files(self, new_files):
        """Menambahkan arsip baru secara thread-safe dari IPC saat ekstraksi sedang berjalan."""
        if not new_files:
            return
        with QMutexLocker(self._queue_mutex):
            self._queue.extend(new_files)
            self._total_items += len(new_files)

    def _pop_next_file(self):
        with QMutexLocker(self._queue_mutex):
            if not self._queue:
                return None, self._processed_items, self._total_items
            item = self._queue.popleft()
            return item, self._processed_items, self._total_items

    def cancel(self):
        self._is_cancelled = True
        with QMutexLocker(self._queue_mutex):
            self._queue.clear()

    def _resolve_target_dir(self, file_path):
        """Menentukan folder tujuan per arsip (memperhatikan opsi subfolder & tabrakan nama)."""
        base_dest = self.dest_folder or os.path.dirname(os.path.abspath(file_path))
        if not self.options.get("create_folder", False):
            return base_dest

        stem = os.path.splitext(os.path.basename(file_path))[0]
        if stem.lower().endswith(".tar"):
            stem = os.path.splitext(stem)[0]
        return os.path.join(base_dest, stem)

    def _prompt_conflict_from_gui(self, target_path):
        if self._remembered_conflict_policy:
            return self._remembered_conflict_policy

        response_box = []
        self.ask_conflict.emit(target_path, response_box)
        if not response_box:
            return "Lewati"
        return response_box[0]

    def _cleanup_archive(self, file_path):
        if not self.options.get("delete_original", False):
            return
        method = self.options.get("delete_method", "Ke Recycle Bin")
        try:
            norm_path = os.path.normpath(file_path)
            if method == "Permanen":
                os.remove(norm_path)
            else:
                send2trash(norm_path)
        except OSError as exc:
            self.log.emit(
                f"Peringatan: gagal menghapus {os.path.basename(file_path)} ({exc})"
            )

    def run(self):
        self._is_cancelled = False
        success_count = 0
        failed_errors = []

        password = self.options.get("password", "")
        conflict_policy = self.options.get("conflict_policy", "Timpa")

        while not self._is_cancelled:
            file_path, index, total = self._pop_next_file()
            if file_path is None:
                break

            file_name = os.path.basename(file_path)
            total = max(total, 1)
            self.log.emit(f"[{index + 1}/{total}] Mengekstrak {file_name}...")

            handler = ArchiveExtractor.get_extractor(file_path)
            if handler is None:
                failed_errors.append(f"{file_name}: format tidak didukung")
                with QMutexLocker(self._queue_mutex):
                    self._processed_items += 1
                continue

            handler.set_password(password)
            handler.set_conflict_policy(conflict_policy)
            target_dir = self._resolve_target_dir(file_path)

            def on_file_progress(pct, idx=index):
                with QMutexLocker(self._queue_mutex):
                    cur_total = max(self._total_items, 1)
                overall = int(((idx * 100) + pct) / cur_total)
                self.progress.emit(min(overall, 99))

            conflict_cb = (
                self._prompt_conflict_from_gui if conflict_policy == "Tanya" else None
            )

            try:
                handler.extract_all(
                    target_dir,
                    progress_cb=on_file_progress,
                    is_cancelled=lambda: self._is_cancelled,
                    conflict_cb=conflict_cb,
                )
                if self._is_cancelled:
                    break

                self._cleanup_archive(file_path)
                success_count += 1
            except InterruptedError:
                break
            except Exception as exc:
                failed_errors.append(f"{file_name}: {exc}")

            with QMutexLocker(self._queue_mutex):
                self._processed_items += 1

        if self._is_cancelled:
            self.done.emit(False, "Ekstraksi dibatalkan oleh pengguna.")
            return

        self.progress.emit(100)
        if not failed_errors:
            self.done.emit(True, f"Berhasil mengekstrak {success_count} arsip.")
        else:
            detail = "\n".join(failed_errors[:5])
            self.done.emit(
                False,
                f"Selesai ({success_count} berhasil, {len(failed_errors)} gagal):\n{detail}",
            )


class TestWorker(QThread):
    """Worker latar belakang untuk menguji integritas arsip tanpa membekukan UI."""

    log = pyqtSignal(str)
    done = pyqtSignal()

    def __init__(self, files, password="", parent=None):
        super().__init__(parent)
        self.files = list(files)
        self.password = password

    def run(self):
        ok_count = 0
        err_count = 0

        for idx, file_path in enumerate(self.files, start=1):
            name = os.path.basename(file_path)
            self.log.emit(f"Menguji [{idx}/{len(self.files)}]: {name}...")
            handler = ArchiveExtractor.get_extractor(file_path)
            if handler is None:
                err_count += 1
                continue
            handler.set_password(self.password)
            try:
                handler.test_archive()
                ok_count += 1
            except Exception as exc:
                err_count += 1
                self.log.emit(f"Rusak/Sandi Salah ({name}): {exc}")

        self.log.emit(f"Uji selesai: {ok_count} valid, {err_count} bermasalah.")
        self.done.emit()
