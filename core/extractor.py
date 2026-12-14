import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile

import py7zr
import rarfile

if getattr(sys, "frozen", False):
    base_dir = getattr(
        sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable))
    )
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
else:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    exe_dir = base_dir

rarfile.UNRAR_TOOL = (
    os.path.join(exe_dir, "UnRAR.exe")
    if os.path.isfile(os.path.join(exe_dir, "UnRAR.exe"))
    else os.path.join(base_dir, "UnRAR.exe")
)

SUPPORTED_EXTS = (".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".tgz")
STREAM_BUFFER_SIZE = 4 * 1024 * 1024  # Buffer 4 MB per chunk
PROGRESS_THROTTLE_SEC = 0.08  # Maksimal ~12 update UI per detik
SEVENZIP_BATCH_MAX_FILES = 250
SEVENZIP_BATCH_MAX_BYTES = 128 * 1024 * 1024


def _find_7z_cli():
    """Mencari binary native 7z.exe / 7za.exe di folder aplikasi, _MEIPASS, atau PATH."""
    candidates = [
        os.path.join(exe_dir, "bin", "7z.exe"),
        os.path.join(exe_dir, "7z.exe"),
        os.path.join(base_dir, "bin", "7z.exe"),
        os.path.join(base_dir, "7z.exe"),
        os.path.join(base_dir, "7za.exe"),
        shutil.which("7z"),
        shutil.which("7za"),
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


SEVENZIP_TOOL = _find_7z_cli()


def to_win_long_path(path: str) -> str:
    """Menambahkan prefix \\\\?\\ jika path >= 240 karakter agar tidak crash pada folder dalam."""
    if sys.platform != "win32" or not path:
        return path
    abs_p = os.path.abspath(path)
    if abs_p.startswith("\\\\?\\"):
        return abs_p
    if len(abs_p) >= 240:
        if abs_p.startswith("\\\\"):
            return "\\\\?\\UNC\\" + abs_p.lstrip("\\")
        return "\\\\?\\" + abs_p
    return abs_p


def safe_join(dest: str, member_name: str) -> str:
    """Mencegah serangan Path Traversal (Zip Slip) saat mengekstrak arsip."""
    abs_dest = os.path.abspath(dest)
    target = os.path.abspath(os.path.join(abs_dest, member_name))
    if os.path.commonpath([abs_dest, target]) != abs_dest:
        raise ValueError(f"Path tidak aman di dalam arsip: {member_name}")
    return target


def check_disk_space(archive_path: str, dest_dir: str) -> None:
    """Memastikan ruang kosong drive tujuan mencukupi sebelum mengekstrak arsip besar."""
    try:
        archive_size = os.path.getsize(archive_path)
        os.makedirs(to_win_long_path(dest_dir), exist_ok=True)
        free_bytes = shutil.disk_usage(dest_dir).free
        # Minimal tersedia 1.15x ukuran file arsip terkompresi
        if free_bytes < int(archive_size * 1.15):
            raise OSError(
                f"Ruang disk di {os.path.splitdrive(dest_dir)[0] or dest_dir} tidak mencukupi."
            )
    except OSError as exc:
        if "tidak mencukupi" in str(exc):
            raise


class _ThrottledProgress:
    """Membatasi frekuensi pemanggilan progress_cb agar GUI PyQt6 tidak freeze."""

    def __init__(self, callback):
        self.callback = callback
        self.last_emit = 0.0
        self.last_val = -1

    def update(self, val: int, force: bool = False) -> None:
        if not self.callback:
            return
        now = time.monotonic()
        if force or (
            val != self.last_val and (now - self.last_emit) >= PROGRESS_THROTTLE_SEC
        ):
            self.last_val = val
            self.last_emit = now
            self.callback(val)


def _copy_stream_cancelable(
    source, target, is_cancelled=None, byte_cb=None, chunk_size=STREAM_BUFFER_SIZE
):
    """Menyalin stream file besar per 4 MB dengan dukungan pembatalan instan."""
    while True:
        if is_cancelled and is_cancelled():
            raise InterruptedError("Dibatalkan pengguna")
        chunk = source.read(chunk_size)
        if not chunk:
            break
        target.write(chunk)
        if byte_cb:
            byte_cb(len(chunk))


class ArchiveExtractor:
    @staticmethod
    def detect_format(file_path):
        if not os.path.isfile(file_path):
            return None
        ext = file_path.lower()
        if not ext.endswith(SUPPORTED_EXTS):
            return None
        if ext.endswith(".zip") or zipfile.is_zipfile(file_path):
            return "zip"
        if ext.endswith(".7z"):
            return "7z"
        if ext.endswith(".rar"):
            return "rar"
        if ext.endswith((".tar", ".gz", ".bz2", ".xz", ".tgz")) or tarfile.is_tarfile(
            file_path
        ):
            return "tar"
        try:
            if rarfile.is_rarfile(file_path):
                return "rar"
        except Exception:
            pass
        return None

    @staticmethod
    def is_supported(file_path):
        return ArchiveExtractor.detect_format(file_path) is not None

    @staticmethod
    def get_extractor(file_path):
        fmt = ArchiveExtractor.detect_format(file_path)
        if fmt == "zip":
            return ZipHandler(file_path)
        elif fmt == "7z":
            return SevenZipHandler(file_path)
        elif fmt == "rar":
            return RarHandler(file_path)
        elif fmt == "tar":
            return TarHandler(file_path)
        return None


def handle_conflict(target_path, conflict_cb):
    long_target = to_win_long_path(target_path)
    if not os.path.exists(long_target):
        return "Timpa", target_path
    if not conflict_cb:
        return "Timpa", target_path

    action = conflict_cb(target_path)
    if action == "Ubah Nama":
        base, ext = os.path.splitext(target_path)
        c = 1
        new_path = f"{base}_{c}{ext}"
        while os.path.exists(to_win_long_path(new_path)):
            c += 1
            new_path = f"{base}_{c}{ext}"
        return "Ubah Nama", new_path
    return action, target_path


class BaseHandler:
    def __init__(self, file_path):
        self.file_path = file_path
        self.password = None
        self.conflict_policy = "Timpa"

    def set_password(self, pwd):
        self.password = pwd

    def set_conflict_policy(self, policy):
        self.conflict_policy = policy or "Timpa"


class ZipHandler(BaseHandler):
    def test_archive(self):
        with zipfile.ZipFile(self.file_path, "r") as z:
            if self.password:
                z.setpassword(self.password.encode("utf-8"))
            if z.testzip() is not None:
                raise Exception("File ZIP Rusak")

    def extract_all(self, dest, progress_cb=None, is_cancelled=None, conflict_cb=None):
        check_disk_space(self.file_path, dest)
        throttler = _ThrottledProgress(progress_cb)

        with zipfile.ZipFile(self.file_path, "r") as z:
            if self.password:
                z.setpassword(self.password.encode("utf-8"))
            members = z.infolist()
            total = sum(m.file_size for m in members) or 1
            done = 0

            def on_bytes(n):
                nonlocal done
                done += n
                throttler.update(min(int((done / total) * 100), 99))

            for m in members:
                if is_cancelled and is_cancelled():
                    raise InterruptedError("Dibatalkan pengguna")

                target_path = safe_join(dest, m.filename)
                if m.is_dir():
                    os.makedirs(to_win_long_path(target_path), exist_ok=True)
                    done += m.file_size
                else:
                    action, final_path = handle_conflict(target_path, conflict_cb)
                    if action == "Lewati":
                        done += m.file_size
                        throttler.update(min(int((done / total) * 100), 99))
                        continue

                    long_final = to_win_long_path(final_path)
                    os.makedirs(os.path.dirname(long_final), exist_ok=True)
                    with z.open(m) as source, open(long_final, "wb") as target:
                        _copy_stream_cancelable(
                            source, target, is_cancelled=is_cancelled, byte_cb=on_bytes
                        )

            throttler.update(100, force=True)


class SevenZipHandler(BaseHandler):
    def test_archive(self):
        if SEVENZIP_TOOL:
            cmd = [SEVENZIP_TOOL, "t", "-y", self.file_path]
            cmd.append(f"-p{self.password}" if self.password else "-p-")
            creationflags = (
                subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            )
            res = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                creationflags=creationflags,
            )
            if res.returncode != 0:
                raise Exception(res.stdout.strip() or "File 7Z Rusak / Sandi Salah")
            return

        with py7zr.SevenZipFile(self.file_path, "r", password=self.password) as z:
            if z.test() is False:
                raise Exception("File 7Z Rusak")

    def _extract_with_native_cli(self, dest, progress_cb=None, is_cancelled=None):
        """Ekstraksi native multi-thread C++ via 7z.exe tanpa memuat header ke RAM Python."""
        os.makedirs(to_win_long_path(dest), exist_ok=True)
        throttler = _ThrottledProgress(progress_cb)
        overwrite_flag = {
            "Timpa": "-aoa",
            "Lewati": "-aos",
            "Ubah Nama": "-aou",
        }.get(self.conflict_policy, "-aoa")

        cmd = [
            SEVENZIP_TOOL,
            "x",
            "-y",
            "-bsp1",
            overwrite_flag,
            f"-o{dest}",
            self.file_path,
        ]
        cmd.append(f"-p{self.password}" if self.password else "-p-")
        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            creationflags=creationflags,
        )

        pct_re = re.compile(rb"(\d{1,3})%")
        tail_lines = []
        buf = bytearray()

        try:
            while True:
                if is_cancelled and is_cancelled():
                    proc.terminate()
                    proc.wait(timeout=3)
                    raise InterruptedError("Dibatalkan pengguna")

                chunk = proc.stdout.read(512)
                if not chunk:
                    break
                buf.extend(chunk)
                matches = pct_re.findall(buf)
                if matches:
                    throttler.update(min(int(matches[-1]), 99))
                if len(buf) > 4096:
                    text_part = buf[:-64].decode("utf-8", errors="replace")
                    for ln in text_part.splitlines():
                        if ln.strip():
                            tail_lines.append(ln.strip())
                    tail_lines = tail_lines[-10:]
                    del buf[:-64]

            rc = proc.wait()
            if buf:
                for ln in buf.decode("utf-8", errors="replace").splitlines():
                    if ln.strip():
                        tail_lines.append(ln.strip())
            if rc not in (0, 1):
                err_detail = " | ".join(tail_lines[-3:])
                if "Wrong password" in err_detail or "password" in err_detail.lower():
                    raise Exception("Wrong password")
                raise Exception(err_detail or f"7z exit code {rc}")
            throttler.update(100, force=True)
        finally:
            if proc.poll() is None:
                proc.kill()

    def extract_all(self, dest, progress_cb=None, is_cancelled=None, conflict_cb=None):
        check_disk_space(self.file_path, dest)

        # Langsung jalankan native 7z.exe tanpa mem-parsing header lewat py7zr terlebih dahulu
        if SEVENZIP_TOOL and self.conflict_policy != "Tanya":
            self._extract_with_native_cli(
                dest, progress_cb=progress_cb, is_cancelled=is_cancelled
            )
            return

        throttler = _ThrottledProgress(progress_cb)
        with py7zr.SevenZipFile(self.file_path, "r", password=self.password) as z:
            all_infos = z.list()
            for info in all_infos:
                safe_join(dest, info.filename)

        file_infos = [info for info in all_infos if not info.is_directory]
        dir_infos = [info for info in all_infos if info.is_directory]
        for d in dir_infos:
            os.makedirs(to_win_long_path(safe_join(dest, d.filename)), exist_ok=True)

        total_bytes = sum(getattr(info, "uncompressed", 0) for info in file_infos) or 1
        done_bytes = 0

        batches = []
        cur_batch = []
        cur_bytes = 0
        for info in file_infos:
            target_path = safe_join(dest, info.filename)
            action, final_path = handle_conflict(target_path, conflict_cb)
            if action == "Lewati":
                done_bytes += getattr(info, "uncompressed", 0)
                continue
            cur_batch.append((info, target_path, final_path))
            cur_bytes += getattr(info, "uncompressed", 0)
            if (
                len(cur_batch) >= SEVENZIP_BATCH_MAX_FILES
                or cur_bytes >= SEVENZIP_BATCH_MAX_BYTES
            ):
                batches.append(cur_batch)
                cur_batch = []
                cur_bytes = 0
        if cur_batch:
            batches.append(cur_batch)

        for batch in batches:
            if is_cancelled and is_cancelled():
                raise InterruptedError("Dibatalkan pengguna")

            targets = [item[0].filename for item in batch]
            with py7zr.SevenZipFile(self.file_path, "r", password=self.password) as z:
                z.extract(path=dest, targets=targets)

            for info, target_path, final_path in batch:
                if final_path != target_path and os.path.exists(
                    to_win_long_path(target_path)
                ):
                    os.makedirs(
                        os.path.dirname(to_win_long_path(final_path)), exist_ok=True
                    )
                    os.replace(
                        to_win_long_path(target_path), to_win_long_path(final_path)
                    )
                done_bytes += getattr(info, "uncompressed", 0)

            throttler.update(min(int((done_bytes / total_bytes) * 100), 99))

        throttler.update(100, force=True)


class RarHandler(BaseHandler):
    def test_archive(self):
        with rarfile.RarFile(self.file_path, "r") as r:
            if self.password:
                r.setpassword(self.password)
            r.testrar()

    def _extract_batch_cli(self, dest, progress_cb=None, is_cancelled=None):
        """Ekstraksi native 1x proses via UnRAR.exe untuk Timpa (-o+), Lewati (-o-), & Ubah Nama (-or)."""
        os.makedirs(to_win_long_path(dest), exist_ok=True)
        throttler = _ThrottledProgress(progress_cb)
        overwrite_flag = {
            "Timpa": "-o+",
            "Lewati": "-o-",
            "Ubah Nama": "-or",
        }.get(self.conflict_policy, "-o+")

        cmd = [rarfile.UNRAR_TOOL, "x", overwrite_flag, "-idq"]
        if self.password:
            cmd.append(f"-p{self.password}")
        else:
            cmd.append("-p-")
        cmd.extend([self.file_path, dest + os.sep])

        creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            creationflags=creationflags,
        )

        pct_re = re.compile(rb"(\d{1,3})%")
        buf = bytearray()
        err_buf = bytearray()

        try:
            while True:
                if is_cancelled and is_cancelled():
                    proc.terminate()
                    proc.wait(timeout=3)
                    raise InterruptedError("Dibatalkan pengguna")

                chunk = proc.stdout.read(512)
                if not chunk:
                    break
                buf.extend(chunk)
                err_buf.extend(chunk)
                if len(err_buf) > 4096:
                    del err_buf[:-2048]
                matches = pct_re.findall(buf)
                if matches:
                    throttler.update(min(int(matches[-1]), 99))
                if len(buf) > 1024:
                    del buf[:-64]

            rc = proc.wait()
            if rc != 0:
                err_txt = err_buf.decode("utf-8", errors="replace").strip()
                if "password" in err_txt.lower():
                    raise rarfile.PasswordRequired("Password required")
                raise Exception(err_txt or f"UnRAR exit code {rc}")
            throttler.update(100, force=True)
        finally:
            if proc.poll() is None:
                proc.kill()

    def extract_all(self, dest, progress_cb=None, is_cancelled=None, conflict_cb=None):
        check_disk_space(self.file_path, dest)

        if os.path.isfile(rarfile.UNRAR_TOOL) and self.conflict_policy != "Tanya":
            self._extract_batch_cli(
                dest, progress_cb=progress_cb, is_cancelled=is_cancelled
            )
            return

        throttler = _ThrottledProgress(progress_cb)
        with rarfile.RarFile(self.file_path, "r") as r:
            if self.password:
                r.setpassword(self.password)
            members = r.infolist()
            for m in members:
                safe_join(dest, m.filename)

            total = sum(m.file_size for m in members) or 1
            done = 0

            def on_bytes(n):
                nonlocal done
                done += n
                throttler.update(min(int((done / total) * 100), 99))

            for m in members:
                if is_cancelled and is_cancelled():
                    raise InterruptedError("Dibatalkan pengguna")

                target_path = safe_join(dest, m.filename)
                if m.isdir():
                    os.makedirs(to_win_long_path(target_path), exist_ok=True)
                    done += m.file_size
                else:
                    action, final_path = handle_conflict(target_path, conflict_cb)
                    if action == "Lewati":
                        done += m.file_size
                        throttler.update(min(int((done / total) * 100), 99))
                        continue

                    long_final = to_win_long_path(final_path)
                    os.makedirs(os.path.dirname(long_final), exist_ok=True)
                    with r.open(m) as source, open(long_final, "wb") as target:
                        _copy_stream_cancelable(
                            source, target, is_cancelled=is_cancelled, byte_cb=on_bytes
                        )

            throttler.update(100, force=True)


class TarHandler(BaseHandler):
    def test_archive(self):
        with tarfile.open(self.file_path, "r") as t:
            for _ in t:
                pass

    def extract_all(self, dest, progress_cb=None, is_cancelled=None, conflict_cb=None):
        check_disk_space(self.file_path, dest)
        throttler = _ThrottledProgress(progress_cb)

        with tarfile.open(self.file_path, "r") as t:
            members = t.getmembers()
            total = sum(m.size for m in members) or 1
            done = 0
            extract_kws = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}

            def on_bytes(n):
                nonlocal done
                done += n
                throttler.update(min(int((done / total) * 100), 99))

            for m in members:
                if is_cancelled and is_cancelled():
                    raise InterruptedError("Dibatalkan pengguna")

                target_path = safe_join(dest, m.name)
                if m.isdir():
                    os.makedirs(to_win_long_path(target_path), exist_ok=True)
                    done += m.size
                    continue

                action, final_path = handle_conflict(target_path, conflict_cb)
                if action == "Lewati":
                    done += m.size
                    throttler.update(min(int((done / total) * 100), 99))
                    continue

                if m.isfile():
                    long_final = to_win_long_path(final_path)
                    os.makedirs(os.path.dirname(long_final), exist_ok=True)
                    source = t.extractfile(m)
                    if source is not None:
                        with source, open(long_final, "wb") as target:
                            _copy_stream_cancelable(
                                source,
                                target,
                                is_cancelled=is_cancelled,
                                byte_cb=on_bytes,
                            )
                        continue

                t.extract(m, dest, **extract_kws)
                if (
                    action == "Ubah Nama"
                    and os.path.exists(to_win_long_path(target_path))
                    and final_path != target_path
                ):
                    os.replace(
                        to_win_long_path(target_path), to_win_long_path(final_path)
                    )

                done += m.size
                throttler.update(min(int((done / total) * 100), 99))

            throttler.update(100, force=True)
