"""Datora resursi: programma atstāj rezervi (ap 10 %), lai dators paliek lietojams."""
import ctypes, os, subprocess
import iestatijumi as I

CORES = os.cpu_count() or 4


def threads():
    """Procesora pavedieni smagajiem darbiem: iestatījums vai automātiski ne visi kodoli (8 -> 7, 4 -> 3, 16 -> 14)."""
    n = int(I.get("pavedieni") or 0)
    return max(1, min(CORES, n)) if n > 0 else max(1, CORES - max(1, CORES // 8))


def memory():
    """(visa atmiņa, brīvā atmiņa) GB."""
    class S(ctypes.Structure):
        _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(x, ctypes.c_ulonglong) for x in "abcdefg"]
    s = S(n=ctypes.sizeof(S))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.a / 2 ** 30, s.b / 2 ** 30


def reserve():
    """Cik GB atmiņas vienmēr atstāt brīvu citām programmām (iestatījums, parasti 10 % no visas, vismaz 1 GB)."""
    return max(1.0, float(I.get("rezerve")) / 100 * memory()[0])


_gpu = None


def gpus():
    """NVIDIA kartes: [(nosaukums, atmiņa GB, aizņemts GB)] (tukšs, ja nav vai nav draivera)."""
    global _gpu
    if _gpu is None:
        _gpu = []
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
            for L in r.stdout.strip().splitlines():
                n, t, u = [x.strip() for x in L.split(",")]
                _gpu.append((n, float(t) / 1024, float(u) / 1024))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return _gpu


def cpu_name():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    except OSError:
        return "procesors"


def use_gpu(which):
    """which: "runas_ierice" vai "valodas_ierice" -> kārtība, kādā mēģināt: [True (GPU), False (procesors)]."""
    v = I.get(which)
    return [False] if v == "cpu" else [True] if v == "gpu" else [True, False]


BELOW_NORMAL = 0x4000


def lower_priority():
    """Programma strādā ar pazeminātu prioritāti (ja tā iestatīts): citas programmas un pele paliek atsaucīgas."""
    try:
        k = ctypes.windll.kernel32
        k.SetPriorityClass(k.GetCurrentProcess(), BELOW_NORMAL if I.get("prioritate") == "zema" else 0x20)
    except (AttributeError, OSError):
        pass
