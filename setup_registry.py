import ctypes
import winreg


def hapus_pohon_registri(root, sub_key):
    try:
        advapi32 = ctypes.windll.advapi32
        res = advapi32.RegDeleteTreeW(root.handle, sub_key)
        return res == 0
    except Exception:
        return False


def uninstall_registry():
    extensions = [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz"]
    roots = [winreg.HKEY_CURRENT_USER]
    if ctypes.windll.shell32.IsUserAnAdmin():
        roots.append(winreg.HKEY_LOCAL_MACHINE)

    for ext in extensions:
        paths_to_clean = [
            f"Software\\Classes\\SystemFileAssociations\\{ext}\\shell\\ProExtractor",
            f"Software\\Classes\\{ext}\\shell\\ProExtractor",
        ]
        for root_key in roots:
            try:
                with winreg.OpenKey(
                    root_key, "", 0, winreg.KEY_ALL_ACCESS
                ) as root_handle:
                    for base in paths_to_clean:
                        hapus_pohon_registri(root_handle, base)
            except Exception:
                pass


def install_registry(exe_path):
    uninstall_registry()
    extensions = [".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz"]
    root_key = (
        winreg.HKEY_LOCAL_MACHINE
        if ctypes.windll.shell32.IsUserAnAdmin()
        else winreg.HKEY_CURRENT_USER
    )

    for ext in extensions:
        base_path = (
            f"Software\\Classes\\SystemFileAssociations\\{ext}\\shell\\ProExtractor"
        )
        try:
            with winreg.CreateKey(root_key, base_path) as k_main:
                winreg.SetValueEx(k_main, "MUIVerb", 0, winreg.REG_SZ, "Pro Extractor")
                exe_clean = exe_path.replace('"', "")
                winreg.SetValueEx(k_main, "Icon", 0, winreg.REG_SZ, f'"{exe_clean}"')
                winreg.SetValueEx(k_main, "SubCommands", 0, winreg.REG_SZ, "")
                winreg.SetValueEx(
                    k_main, "MultiSelectModel", 0, winreg.REG_SZ, "Player"
                )

            menus = [
                ("cmd1", "Buka Arsip", f'"{exe_clean}" --open "%1"', None),
                ("cmd2", "Ekstrak di sini", f'"{exe_clean}" --extract-here "%1"', None),
                (
                    "cmd3",
                    "Ekstrak ke folder...",
                    f'"{exe_clean}" --extract-to-folder "%1"',
                    "imageres.dll,-112",
                ),
                (
                    "cmd4",
                    "Ekstrak di sini (Hapus ke Recycle Bin)",
                    f'"{exe_clean}" --extract-here-trash "%1"',
                    "imageres.dll,-54",
                ),
                (
                    "cmd5",
                    "Ekstrak di sini (Hapus Permanen)",
                    f'"{exe_clean}" --extract-here-del "%1"',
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
                        # BUG FIX: Tetap gunakan "%1" agar file dengan spasi tidak pecah
                        winreg.SetValue(k_cmd, "", winreg.REG_SZ, command)
        except Exception:
            pass

    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:
        pass
