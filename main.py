import getpass
import json
import os
import sys
import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication

from gui.main_window import MainWindow
from gui.mini_window import MiniWindow


class SingleApplication(QApplication):
    request_received = pyqtSignal(str, list)

    def __init__(self, argv, key):
        super().__init__(argv)
        # Unique IPC per Windows user
        self._key = f"{key}_{getpass.getuser()}"
        self.server = QLocalServer(self)
        self.is_primary = self.server.listen(self._key)

        if self.is_primary:
            self.server.newConnection.connect(self._on_connection)

    def send_to_primary(self, command, files):
        sock = QLocalSocket()
        sock.connectToServer(self._key)
        if not sock.waitForConnected(1000):
            return False

        payload = json.dumps({"cmd": command, "files": files}).encode("utf-8") + b"\n"
        sock.write(payload)
        sock.flush()
        sock.waitForBytesWritten(1000)
        sock.disconnectFromServer()
        if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
            sock.waitForDisconnected(1000)
        return True

    def _on_connection(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(sock.deleteLater)

    def _read(self, sock):
        while sock.canReadLine():
            try:
                line = sock.readLine().data().decode("utf-8").strip()
                if line:
                    msg = json.loads(line)
                    self.request_received.emit(msg["cmd"], msg["files"])
            except (ValueError, KeyError, json.JSONDecodeError):
                pass


class Dispatcher(QObject):
    def __init__(self):
        super().__init__()
        self.pending = {}
        self.windows = []
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(
            600
        )  # Kumpulkan argumen dari multi-select sebelum render UI
        self.timer.timeout.connect(self.flush)

    def add(self, command, files):
        bucket = self.pending.setdefault(command, {})
        for f in files:
            p = os.path.normpath(f)
            bucket.setdefault(os.path.normcase(p), p)
        self.timer.start()

    def flush(self):
        for command, files in self.pending.items():
            paths = list(files.values())
            dest_folder = os.path.dirname(paths[0]) if paths else ""
            win = self._make_window(command, paths, dest_folder)
            if win:
                win.show()
                self.windows.append(win)
        self.pending.clear()

    def _make_window(self, cmd, paths, target_dir):
        if cmd == "--extract-to-folder":
            return MiniWindow(paths, target_dir, mode="dialog")
        elif cmd == "--extract-here":
            return MiniWindow(paths, target_dir, mode="instant")
        elif cmd == "--extract-here-trash":
            return MiniWindow(
                paths,
                target_dir,
                mode="instant",
                delete_original=True,
                delete_method="Ke Recycle Bin",
            )
        elif cmd == "--extract-here-del":
            return MiniWindow(
                paths,
                target_dir,
                mode="instant",
                delete_original=True,
                delete_method="Permanen",
            )
        else:
            w = MainWindow()
            if paths:
                w.add_files(paths)
            return w


if __name__ == "__main__":
    # --- TAMBAHKAN KODE INI DI BAGIAN ATAS BLOK MAIN ---
    if "--install-context" in sys.argv:
        from setup_registry import install_registry

        install_registry(sys.executable)
        sys.exit(0)

    if "--uninstall-context" in sys.argv:
        from setup_registry import uninstall_registry

        uninstall_registry()
        sys.exit(0)
    # ----------------------------------------------------

    args = sys.argv[1:]
    command = "--open"
    file_paths = []

    if args:
        if args[0].startswith("--"):
            command = args[0]
            file_paths = args[1:]
        else:
            file_paths = args

    app = SingleApplication(sys.argv, "ProExtractor_App_Key_V4")
    app.setStyle("Fusion")

    if not app.is_primary:
        # Kirim data ke instansiasi pertama, lalu matikan duplikat agar tidak ada menu ganda/freeze
        for _ in range(20):
            if app.send_to_primary(command, file_paths):
                sys.exit(0)
            time.sleep(0.1)
        sys.exit(0)

    dispatcher = Dispatcher()
    app.request_received.connect(dispatcher.add)
    if file_paths or command == "--open":
        dispatcher.add(command, file_paths)

    sys.exit(app.exec())
