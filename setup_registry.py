import ctypes
import ntpath
import os
import sys
import winreg

from config.manager import ConfigManager

SUPPORTED_EXTENSIONS = (".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz")
COMMAND_STORE_BASE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\CommandStore\shell"
FAV_VERB_PREFIX = "ProExtractor.Fav."


def _get_launch_prefix(exe_path=None):
    """Menghasilkan prefix perintah eksekusi yang valid (baik mode .exe maupun .py)."""
    if exe_path:
        clean = exe_path.replace('"', "")
        return f'"{clean}"'
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    main_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")
    return f'"{sys.executable}" "{main_py}"'


def _get_icon_path(exe_path=None):
    """Mengambil path ikon aplikasi untuk menu konteks."""
    if exe_path:
        clean = exe_path.replace('"', "")
        return f'"{clean}"'
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return "imageres.dll,-174"


def _escape_cli_dir(folder_path: str) -> str:
    """
    Mencegah bug escaping Windows CommandLineToArgvW jika path diakhiri backslash
    (misal root drive 'D:\' menjadi 'D:\\' agar tidak memakan tanda kutip penutup).
    """
    norm = ntpath.normpath(folder_path)
    if norm.endswith("\\"):
        return norm + "\\"
    return norm


def hapus_pohon_registri(root, sub_key):
    try:
        advapi32 = ctypes.windll.advapi32
        res = advapi32.RegDeleteTreeW(root.handle, sub_key)
        return res == 0
    except Exception:
        return False


def _notify_shell():
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass


def _clean_command_store_favorites(root_key):
    """Menghapus semua verb favorit lama (Level 3 & Level 4) di Explorer CommandStore."""
    try:
        with winreg.OpenKey(
            root_key, COMMAND_STORE_BASE, 0, winreg.KEY_ALL_ACCESS
        ) as cs_handle:
            subkeys = []
            idx = 0
            while True:
                try:
                    name = winreg.EnumKey(cs_handle, idx)
                    if name.startswith(FAV_VERB_PREFIX):
                        subkeys.append(name)
                    idx += 1
                except OSError:
                    break
            for name in subkeys:
                hapus_pohon_registri(cs_handle, name)
    except Exception:
        pass


def uninstall_registry():
    roots = [winreg.HKEY_CURRENT_USER]
    if ctypes.windll.shell32.IsUserAnAdmin():
        roots.append(winreg.HKEY_LOCAL_MACHINE)

    for root_key in roots:
        _clean_command_store_favorites(root_key)
        for ext in SUPPORTED_EXTENSIONS:
            paths_to_clean = [
                f"Software\\Classes\\SystemFileAssociations\\{ext}\\shell\\ProExtractor",
                f"Software\\Classes\\{ext}\\shell\\ProExtractor",
            ]
            try:
                with winreg.OpenKey(
                    root_key, "", 0, winreg.KEY_ALL_ACCESS
                ) as root_handle:
                    for base in paths_to_clean:
                        hapus_pohon_registri(root_handle, base)
            except Exception:
                pass
    _notify_shell()


def _populate_command_store_favorites(root_key, favorites, launch_prefix):
    """
    Opsi 2 — Menu 4 Lapis dengan 3 Sub-Aksi per Folder Favorit:
      Lapis 1: Pro Extractor
      Lapis 2: Ekstrak ke Favorit ▶
      Lapis 3: <Nama Folder Favorit> ▶  (ProExtractor.Fav.00)
      Lapis 4:
        - Ekstrak ke sini                (--extract-to-fav)
        - Ekstrak & Hapus ke Recycle Bin (--extract-to-fav-trash)
        - Ekstrak & Hapus Permanen       (--extract-to-fav-del)
    """
    _clean_command_store_favorites(root_key)
    valid_favs = [os.path.normpath(p) for p in favorites if p and p.strip()]

    if not valid_favs:
        verb_id = f"{FAV_VERB_PREFIX}Empty"
        verb_key = f"{COMMAND_STORE_BASE}\\{verb_id}"
        with winreg.CreateKey(root_key, verb_key) as k_empty:
            winreg.SetValueEx(
                k_empty,
                "MUIVerb",
                0,
                winreg.REG_SZ,
                "(Belum ada folder favorit - klik untuk atur)",
            )
            winreg.SetValueEx(k_empty, "Icon", 0, winreg.REG_SZ, "imageres.dll,-102")
            winreg.SetValueEx(k_empty, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
            with winreg.CreateKey(k_empty, "command") as k_cmd:
                winreg.SetValue(
                    k_cmd, "", winreg.REG_SZ, f'{launch_prefix} --open "%1"'
                )
        return verb_id

    folder_verb_ids = []
    # Batasi maksimal 15 folder favorit agar menu konteks tetap responsif
    for idx, fav_path in enumerate(valid_favs[:15]):
        base_verb = f"{FAV_VERB_PREFIX}{idx:02d}"
        escaped_fav = _escape_cli_dir(fav_path)

        sub_actions = [
            (
                f"{base_verb}.Extract",
                "Ekstrak ke sini",
                "imageres.dll,-112",
                f'{launch_prefix} --extract-to-fav "{escaped_fav}" "%1"',
            ),
            (
                f"{base_verb}.Trash",
                "Ekstrak & Hapus ke Recycle Bin",
                "imageres.dll,-54",
                f'{launch_prefix} --extract-to-fav-trash "{escaped_fav}" "%1"',
            ),
            (
                f"{base_verb}.Delete",
                "Ekstrak & Hapus Permanen",
                "imageres.dll,-98",
                f'{launch_prefix} --extract-to-fav-del "{escaped_fav}" "%1"',
            ),
        ]

        action_ids = []
        for act_id, act_label, act_icon, act_cmd in sub_actions:
            act_key = f"{COMMAND_STORE_BASE}\\{act_id}"
            with winreg.CreateKey(root_key, act_key) as k_act:
                winreg.SetValueEx(k_act, "MUIVerb", 0, winreg.REG_SZ, act_label)
                winreg.SetValueEx(k_act, "Icon", 0, winreg.REG_SZ, act_icon)
                winreg.SetValueEx(k_act, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
                with winreg.CreateKey(k_act, "command") as k_cmd:
                    winreg.SetValue(k_cmd, "", winreg.REG_SZ, act_cmd)
            action_ids.append(act_id)

        # Item Lapis 3: Nama Folder Favorit yang memicu submenu Lapis 4
        folder_key = f"{COMMAND_STORE_BASE}\\{base_verb}"
        folder_name = os.path.basename(fav_path) or fav_path
        label = f"{folder_name}  ({fav_path})"

        with winreg.CreateKey(root_key, folder_key) as k_folder:
            winreg.SetValueEx(k_folder, "MUIVerb", 0, winreg.REG_SZ, label)
            winreg.SetValueEx(k_folder, "Icon", 0, winreg.REG_SZ, "imageres.dll,-112")
            winreg.SetValueEx(
                k_folder, "SubCommands", 0, winreg.REG_SZ, ";".join(action_ids)
            )
            winreg.SetValueEx(k_folder, "MultiSelectModel", 0, winreg.REG_SZ, "Player")

        folder_verb_ids.append(base_verb)

    return ";".join(folder_verb_ids)


def _write_favorites_parent_item(root_key, fav_base_path, subcommands_str):
    """Menulis item Lapis 2: 'Ekstrak ke Favorit ▶'."""
    try:
        with winreg.OpenKey(root_key, "", 0, winreg.KEY_ALL_ACCESS) as root_handle:
            hapus_pohon_registri(root_handle, fav_base_path)
    except Exception:
        pass

    with winreg.CreateKey(root_key, fav_base_path) as k_fav_main:
        winreg.SetValueEx(k_fav_main, "MUIVerb", 0, winreg.REG_SZ, "Ekstrak ke Favorit")
        winreg.SetValueEx(k_fav_main, "Icon", 0, winreg.REG_SZ, "imageres.dll,-1024")
        winreg.SetValueEx(k_fav_main, "SubCommands", 0, winreg.REG_SZ, subcommands_str)
        winreg.SetValueEx(k_fav_main, "MultiSelectModel", 0, winreg.REG_SZ, "Player")


def sync_favorites_registry(favorites=None, exe_path=None):
    """
    Menyinkronkan daftar folder favorit (4 lapis) ke menu klik kanan Windows Explorer
    secara instan tanpa memerlukan hak akses Administrator (via HKCU).
    """
    if favorites is None:
        favorites = ConfigManager().data.get("favorites", [])

    launch_prefix = _get_launch_prefix(exe_path)

    target_roots = [winreg.HKEY_CURRENT_USER]
    if ctypes.windll.shell32.IsUserAnAdmin():
        target_roots.append(winreg.HKEY_LOCAL_MACHINE)

    for root_key in target_roots:
        try:
            subcommands_str = _populate_command_store_favorites(
                root_key, favorites, launch_prefix
            )
        except Exception:
            continue

        for ext in SUPPORTED_EXTENSIONS:
            base_path = (
                f"Software\\Classes\\SystemFileAssociations\\{ext}\\shell\\ProExtractor"
            )
            if root_key == winreg.HKEY_LOCAL_MACHINE:
                try:
                    with winreg.OpenKey(root_key, base_path):
                        pass
                except OSError:
                    continue

            fav_base_path = f"{base_path}\\shell\\cmd4_favorites"
            try:
                _write_favorites_parent_item(root_key, fav_base_path, subcommands_str)
            except Exception:
                pass

    _notify_shell()


def install_registry(exe_path):
    uninstall_registry()
    root_key = (
        winreg.HKEY_LOCAL_MACHINE
        if ctypes.windll.shell32.IsUserAnAdmin()
        else winreg.HKEY_CURRENT_USER
    )
    launch_prefix = _get_launch_prefix(exe_path)
    icon_value = _get_icon_path(exe_path)
    favorites = ConfigManager().data.get("favorites", [])

    subcommands_str = _populate_command_store_favorites(
        root_key, favorites, launch_prefix
    )

    for ext in SUPPORTED_EXTENSIONS:
        base_path = (
            f"Software\\Classes\\SystemFileAssociations\\{ext}\\shell\\ProExtractor"
        )
        try:
            with winreg.CreateKey(root_key, base_path) as k_main:
                winreg.SetValueEx(k_main, "MUIVerb", 0, winreg.REG_SZ, "Pro Extractor")
                winreg.SetValueEx(k_main, "Icon", 0, winreg.REG_SZ, icon_value)
                winreg.SetValueEx(k_main, "SubCommands", 0, winreg.REG_SZ, "")
                winreg.SetValueEx(
                    k_main, "MultiSelectModel", 0, winreg.REG_SZ, "Player"
                )

            menus = [
                ("cmd1", "Buka Arsip", f'{launch_prefix} --open "%1"', None),
                ("cmd2", "Ekstrak di sini", f'{launch_prefix} --extract-here "%1"', None),
                (
                    "cmd3",
                    "Ekstrak ke folder...",
                    f'{launch_prefix} --extract-to-folder "%1"',
                    "imageres.dll,-112",
                ),
                (
                    "cmd5",
                    "Ekstrak di sini (Hapus ke Recycle Bin)",
                    f'{launch_prefix} --extract-here-trash "%1"',
                    "imageres.dll,-54",
                ),
                (
                    "cmd6",
                    "Ekstrak di sini (Hapus Permanen)",
                    f'{launch_prefix} --extract-here-del "%1"',
                    "imageres.dll,-98",
                ),
            ]

            for cmd, name, command, icon in menus:
                cmd_path = f"{base_path}\\shell\\{cmd}"
                with winreg.CreateKey(root_key, cmd_path) as k:
                    winreg.SetValueEx(k, "MUIVerb", 0, winreg.REG_SZ, name)
                    if icon:
                        winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, icon)
                    winreg.SetValueEx(k, "MultiSelectModel", 0, winreg.REG_SZ, "Player")

                    with winreg.CreateKey(k, "command") as k_cmd:
                        winreg.SetValue(k_cmd, "", winreg.REG_SZ, command)

            fav_base_path = f"{base_path}\\shell\\cmd4_favorites"
            _write_favorites_parent_item(root_key, fav_base_path, subcommands_str)
        except Exception:
            pass

    _notify_shell()
