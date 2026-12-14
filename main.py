from __future__ import annotations

import ctypes
import json
import os
import sys

from gui.main_window import MainWindow
from gui.mini_window import MiniWindow
from PyQt6.QtCore import QByteArray, QObject, QTimer, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication
from setup_registry import sync_favorites_registry

MUTEX_NAME = "ProExtractorSingleInstanceMutex"
IPC_SERVER_NAME = "ProExtractorIPCServer"

SIMPLE_FLAGS = {
    "--open",
    "--extract-here",
    "--extract-to-folder",
    "--extract-here-trash",
    "--extract-here-del",
    "--sync-favorites",
}

FAV_FLAGS = {
    "--extract-to-fav",
    "--extract-to-fav-trash",
    "--extract-to-fav-del",
}


class SingleInstanceIPC(QObject):
    """Mengelola Single-Instance Windows Mutex dan komunikasi QLocalServer/QLocalSocket."""

    request_received = pyqtSignal(
        str, str, list
    )  # (action_flag, target_dir, file_paths)

    def __init__(self, parent=None):
        super().__init__(parent)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._mutex_handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        # ERROR_ALREADY_EXISTS = 183
        self.is_primary = ctypes.get_last_error() != 183
        self.server = None

        if self.is_primary:
            QLocalServer.removeServer(IPC_SERVER_NAME)
            self.server = QLocalServer(self)
            self.server.newConnection.connect(self._on_new_connection)
            self.server.listen(IPC_SERVER_NAME)

    def send_to_primary(
        self, action_flag: str, target_dir: str, file_paths: list[str]
    ) -> bool:
        """Mengirim argumen CLI dari instance sekunder ke instance utama lalu segera keluar."""
        socket = QLocalSocket(self)
        socket.connectToServer(IPC_SERVER_NAME)
        if not socket.waitForConnected(1500):
            return False

        payload = json.dumps(
            {"action": action_flag, "target_dir": target_dir, "paths": file_paths}
        ).encode("utf-8")
        socket.write(QByteArray(payload))
        socket.flush()
        socket.waitForBytesWritten(1500)
        socket.disconnectFromServer()
        return True

    def _on_new_connection(self) -> None:
        if not self.server:
            return
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            if not client:
                continue
            client.readyRead.connect(lambda c=client: self._read_client_payload(c))
            client.disconnected.connect(client.deleteLater)

    def _read_client_payload(self, client: QLocalSocket) -> None:
        raw = bytes(client.readAll()).decode("utf-8", errors="ignore")
        if not raw:
            return
        try:
            data = json.loads(raw)
            action_flag = data.get("action", "--open")
            target_dir = data.get("target_dir", "")
            paths = data.get("paths", [])
            if paths:
                self.request_received.emit(action_flag, target_dir, paths)
        except json.JSONDecodeError:
            pass


class Dispatcher(QObject):
    """Menggabungkan multi-seleksi file dari Windows Explorer ke satu batch jendela/antrean."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_window: MainWindow | None = None
        self.active_mini_windows: dict[tuple[str, str], MiniWindow] = {}
        self._pending_batches: dict[tuple[str, str], list[str]] = {}

        # Debounce 150 ms untuk menyatukan pemanggilan paralel Explorer saat menyeleksi banyak file
        self._batch_timer = QTimer(self)
        self._batch_timer.setSingleShot(True)
        self._batch_timer.setInterval(150)
        self._batch_timer.timeout.connect(self._flush_batches)

    def open_main_window(self, files: list[str] | None = None) -> None:
        if self.main_window is None:
            self.main_window = MainWindow()
        if files:
            self.main_window.add_files(files)
        self.main_window.show()
        self.main_window.raise_()
        self.main_window.activateWindow()

    def on_request_received(
        self, action_flag: str, target_dir: str, file_paths: list[str]
    ) -> None:
        if not file_paths:
            self.open_main_window()
            return

        key = (action_flag, target_dir)
        self._pending_batches.setdefault(key, []).extend(file_paths)
        self._batch_timer.start()

    def _flush_batches(self) -> None:
        if not self._pending_batches:
            return

        batches = self._pending_batches.copy()
        self._pending_batches.clear()

        for (action_flag, custom_dir), paths in batches.items():
            # Hilangkan duplikat dengan mempertahankan urutan
            unique_paths = list(dict.fromkeys(os.path.normpath(p) for p in paths))

            if action_flag == "--open":
                self.open_main_window(unique_paths)
                continue

            dest_folder = custom_dir or os.path.dirname(unique_paths[0])
            mode = "dialog" if action_flag == "--extract-to-folder" else "instant"
            delete_original = action_flag in (
                "--extract-here-trash",
                "--extract-here-del",
                "--extract-to-fav-trash",
                "--extract-to-fav-del",
            )
            delete_method = (
                "Permanen"
                if action_flag in ("--extract-here-del", "--extract-to-fav-del")
                else "Ke Recycle Bin"
            )

            win_key = (action_flag, dest_folder)
            existing_win = self.active_mini_windows.get(win_key)
            if existing_win is not None and existing_win.isVisible():
                existing_win.add_files(unique_paths)
                existing_win.raise_()
                continue

            mini = MiniWindow(
                file_paths=unique_paths,
                dest_folder=dest_folder,
                mode=mode,
                delete_original=delete_original,
                delete_method=delete_method,
            )
            mini.destroyed.connect(
                lambda _=None, k=win_key: self.active_mini_windows.pop(k, None)
            )
            self.active_mini_windows[win_key] = mini
            mini.show()


def parse_cli_args(argv: list[str]) -> tuple[str, str, list[str]]:
    """Mem-parsing flag aksi, folder favorit (jika ada), dan daftar path arsip."""
    args = argv[1:]
    if not args:
        return "--open", "", []

    action_flag = "--open"
    target_dir = ""
    paths: list[str] = []

    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg in SIMPLE_FLAGS:
            action_flag = arg
        elif arg in FAV_FLAGS:
            action_flag = arg
            if idx + 1 < len(args):
                target_dir = os.path.normpath(args[idx + 1])
                idx += 1
        elif not arg.startswith("--"):
            paths.append(os.path.abspath(arg))
        idx += 1

    return action_flag, target_dir, paths


def main() -> int:
    action_flag, target_dir, file_paths = parse_cli_args(sys.argv)

    # Dipanggil saat instalasi Inno Setup (--sync-favorites) tanpa membuka jendela GUI
    if action_flag == "--sync-favorites":
        sync_favorites_registry()
        return 0

    app = QApplication(sys.argv)
    ipc = SingleInstanceIPC()

    # Instance sekunder langsung menyerahkan batch file ke instance utama lalu berhenti
    if not ipc.is_primary:
        ipc.send_to_primary(action_flag, target_dir, file_paths)
        return 0

    dispatcher = Dispatcher()
    ipc.request_received.connect(dispatcher.on_request_received)

    if file_paths:
        dispatcher.on_request_received(action_flag, target_dir, file_paths)
    else:
        dispatcher.open_main_window()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
