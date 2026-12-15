"""Vietējais valodas modelis (llama.cpp + Gemma 4 E4B). Darbojas tikai šajā datorā; serveris klausās tikai 127.0.0.1."""
import ctypes, json, os, secrets, socket, subprocess, time, urllib.request
import resursi
import iestatijumi as I
from bible import ROOT

M = ROOT / "models" / "llm"
EXE, GGUF = M / "llama" / "llama-server.exe", M / "gemma.gguf"


def available():
    return EXE.exists() and GGUF.exists()


def ram_gb():
    class S(ctypes.Structure):
        _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(x, ctypes.c_ulonglong) for x in "abcdefg"]
    s = S(n=ctypes.sizeof(S))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.b / 2 ** 30                                    # brīvā atmiņa


def _tie(p):
    """Ja aplikācija pēkšņi aizveras, Windows aizver arī modeļa procesu."""
    k = ctypes.windll.kernel32
    k.CreateJobObjectW.restype = ctypes.c_void_p
    job = k.CreateJobObjectW(None, None)
    info = (ctypes.c_byte * 144)()                          # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    ctypes.c_uint32.from_buffer(info, 16).value = 0x2000    # KILL_ON_JOB_CLOSE
    k.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(info), 144)
    k.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(int(p._handle)))
    p._job = job


class LLM:
    def __init__(self, check=lambda: None):
        self.p = None
        for gpu in resursi.use_gpu("valodas_ierice"):
            try:
                return self._start(gpu, check)
            except RuntimeError as e:
                print("valodas modelis:", "GPU" if gpu else "procesors", e)
                self.close()
        raise RuntimeError("valodas modeli neizdevās palaist")

    def _start(self, gpu, check):
        need = GGUF.stat().st_size / 2 ** 30 + 1.0 + resursi.reserve()      # modelis + darba atmiņa + 10 % rezerve citām programmām
        if not gpu and ram_gb() < need:
            raise RuntimeError(f"par maz brīvas atmiņas ({ram_gb():.1f} GB, vajag {need:.1f} GB, lai datoram paliktu rezerve)")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.key, self.url = secrets.token_hex(16), f"http://127.0.0.1:{port}"
        cmd = [str(EXE), "-m", str(GGUF), "--host", "127.0.0.1", "--port", str(port), "-c", "8192", "-np", "1", "--jinja",
               "--reasoning-budget", "0", "--no-webui", "--threads", str(max(2, resursi.threads() // 2))]
        cmd += [] if gpu else ["--device", "none"]
        log = open(ROOT / "cache" / "valoda.log", "w", encoding="utf-8")
        self.p = subprocess.Popen(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                  creationflags=subprocess.CREATE_NO_WINDOW | (resursi.BELOW_NORMAL if I.get("prioritate") == "zema" else 0),
                                  env={**os.environ, "LLAMA_API_KEY": self.key}, cwd=str(EXE.parent))
        _tie(self.p)
        self.gpu, t = gpu, time.time()
        while True:
            check()
            if self.p.poll() is not None:
                raise RuntimeError(f"apstājās (kods {self.p.returncode})")
            try:
                with urllib.request.urlopen(self.url + "/health", timeout=2) as r:
                    if r.status == 200:
                        break
            except OSError:
                pass
            if time.time() - t > 240:
                raise RuntimeError("neuzsākās 4 minūtēs")
            time.sleep(.3)
        a = self.ask("Atbildi ar vienu vārdu.", "Kāda ir Latvijas galvaspilsēta?", 12)      # pirmais jautājums: vai GPU tiešām strādā
        if "r" not in a.lower():
            raise RuntimeError("nepareiza testa atbilde: " + repr(a))

    def ask(self, system, user, n=1500, schema=None):
        body = dict(messages=[dict(role="system", content=system), dict(role="user", content=user)], temperature=0, max_tokens=n, seed=1,
                    chat_template_kwargs=dict(enable_thinking=False))
        if schema:
            body["response_format"] = dict(type="json_schema", json_schema=dict(name="a", strict=True, schema=schema))
        rq = urllib.request.Request(self.url + "/v1/chat/completions", json.dumps(body).encode(),
                                    {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=600) as r:
                return json.load(r)["choices"][0]["message"]["content"] or ""
        except (OSError, ValueError, KeyError) as e:
            raise RuntimeError(f"valodas modelis neatbild: {e}")

    def close(self):
        if self.p and self.p.poll() is None:
            self.p.kill()
            self.p.wait(10)
        self.p = None
