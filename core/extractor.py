import os
import shutil
import sys
import tarfile
import zipfile

import py7zr
import rarfile

if getattr(sys, "frozen", False):
    base_dir = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Aman dari spoofing exe di Current Working Directory
rarfile.UNRAR_TOOL = os.path.join(base_dir, "UnRAR.exe")

SUPPORTED_EXTS = (".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz", ".tgz")


class ArchiveExtractor:
    @staticmethod
    def is_supported(file_path):
        ext_valid = file_path.lower().endswith(SUPPORTED_EXTS)
        if not ext_valid:
            return False
        # Validasi real signature (Magic Bytes)
        if zipfile.is_zipfile(file_path) or tarfile.is_tarfile(file_path):
            return True
        try:
            if rarfile.is_rarfile(file_path):
                return True
        except Exception:
            pass
        return file_path.lower().endswith(".7z")

    @staticmethod
    def get_extractor(file_path):
        ext = file_path.lower()
        if zipfile.is_zipfile(file_path) or ext.endswith(".zip"):
            return ZipHandler(file_path)
        elif ext.endswith(".7z"):
            return SevenZipHandler(file_path)
        elif ext.endswith(".rar") or (
            os.path.exists(file_path) and rarfile.is_rarfile(file_path)
        ):
            return RarHandler(file_path)
        elif tarfile.is_tarfile(file_path) or ext.endswith(
            (".tar", ".gz", ".bz2", ".xz", ".tgz")
        ):
            return TarHandler(file_path)
        return None


def handle_conflict(target_path, conflict_cb):
    """Sistem Resolusi Konflik: Timpa, Lewati, atau Rename"""
    if not os.path.exists(target_path):
        return "Timpa", target_path
    if not conflict_cb:
        return "Timpa", target_path

    action = conflict_cb(target_path)
    if action == "Ubah Nama":
        base, ext = os.path.splitext(target_path)
        c = 1
        new_path = f"{base}_{c}{ext}"
        while os.path.exists(new_path):
            c += 1
            new_path = f"{base}_{c}{ext}"
        return "Ubah Nama", new_path
    return action, target_path


class BaseHandler:
    def __init__(self, file_path):
        self.file_path = file_path
        self.password = None

    def set_password(self, pwd):
        self.password = pwd


class ZipHandler(BaseHandler):
    def test_archive(self):
        with zipfile.ZipFile(self.file_path, "r") as z:
            if self.password:
                z.setpassword(self.password.encode("utf-8"))
            if z.testzip() is not None:
                raise Exception("File ZIP Rusak")

    def extract_all(self, dest, progress_cb=None, is_cancelled=None, conflict_cb=None):
        with zipfile.ZipFile(self.file_path, "r") as z:
            if self.password:
                z.setpassword(self.password.encode("utf-8"))
            members = z.infolist()
            total = sum(m.file_size for m in members) or 1
            done = 0
            for m in members:
                if is_cancelled and is_cancelled():
                    raise InterruptedError("Dibatalkan pengguna")

                if m.is_dir():
                    z.extract(m, dest)
                else:
                    target_path = os.path.join(dest, m.filename)
                    action, final_path = handle_conflict(target_path, conflict_cb)

                    if action == "Lewati":
                        done += m.file_size
                        continue

                    # Manual read/write untuk mendukung Rename
                    os.makedirs(os.path.dirname(final_path), exist_ok=True)
                    with z.open(m) as source, open(final_path, "wb") as target:
                        shutil.copyfileobj(source, target)

                done += m.file_size
                if progress_cb:
                    progress_cb(int((done / total) * 100))


class SevenZipHandler(BaseHandler):
    def test_archive(self):
        with py7zr.SevenZipFile(self.file_path, "r", password=self.password) as z:
            if z.test() is False:
                raise Exception("File 7Z Rusak")

    def extract_all(self, dest, progress_cb=None, is_cancelled=None, conflict_cb=None):
        # py7zr tidak stabil jika iteratif per member. Fallback ke batch extract.
        with py7zr.SevenZipFile(self.file_path, "r", password=self.password) as z:
            if is_cancelled and is_cancelled():
                raise InterruptedError("Dibatalkan pengguna")
            z.extractall(dest)
            if progress_cb:
                progress_cb(100)


class RarHandler(BaseHandler):
    def test_archive(self):
        with rarfile.RarFile(self.file_path, "r") as r:
            if self.password:
                r.setpassword(self.password)
            r.testrar()

    def extract_all(self, dest, progress_cb=None, is_cancelled=None, conflict_cb=None):
        with rarfile.RarFile(self.file_path, "r") as r:
            if self.password:
                r.setpassword(self.password)
            members = r.infolist()
            total = sum(m.file_size for m in members) or 1
            done = 0
            for m in members:
                if is_cancelled and is_cancelled():
                    raise InterruptedError("Dibatalkan pengguna")

                if m.isdir():
                    r.extract(m, dest)
                else:
                    target_path = os.path.join(dest, m.filename)
                    action, final_path = handle_conflict(target_path, conflict_cb)
                    if action == "Lewati":
                        done += m.file_size
                        continue

                    os.makedirs(os.path.dirname(final_path), exist_ok=True)
                    with r.open(m) as source, open(final_path, "wb") as target:
                        shutil.copyfileobj(source, target)

                done += m.file_size
                if progress_cb:
                    progress_cb(int((done / total) * 100))


class TarHandler(BaseHandler):
    def test_archive(self):
        with tarfile.open(self.file_path, "r") as t:
            pass

    def extract_all(self, dest, progress_cb=None, is_cancelled=None, conflict_cb=None):
        with tarfile.open(self.file_path, "r") as t:
            members = t.getmembers()
            total = sum(m.size for m in members) or 1
            done = 0
            # Amankan dari Path Traversal (Zip Slip)
            extract_kws = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}

            for m in members:
                if is_cancelled and is_cancelled():
                    raise InterruptedError("Dibatalkan pengguna")

                target_path = os.path.join(dest, m.name)
                action, final_path = handle_conflict(target_path, conflict_cb)
                if action == "Lewati":
                    done += m.size
                    continue

                # Standar tarfile.extract tidak mendukung rename on the fly dgn mudah
                # Tapi karena kita murni mengekstrak, kita panggil extract dengan filter
                t.extract(m, dest, **extract_kws)

                if (
                    action == "Ubah Nama"
                    and os.path.exists(target_path)
                    and final_path != target_path
                ):
                    os.rename(target_path, final_path)

                done += m.size
                if progress_cb:
                    progress_cb(int((done / total) * 100))
