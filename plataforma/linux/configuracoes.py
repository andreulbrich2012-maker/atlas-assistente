"""Linux: o gsettings do usuário (GNOME)."""
import subprocess


def gsettings(*args: str) -> tuple:
    try:
        r = subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5)
        return r.returncode == 0, r.stdout.strip()
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
