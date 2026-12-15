"""Runas atpazīšana caur internetu ar ElevenLabs Scribe - TIKAI ar bezmaksas kontu.
Ja konts nav bezmaksas, nav atslēgas, nav interneta vai bezmaksas stundas beigušās -> None (programma lieto vietējo modeli).
Atslēga glabājas šajā datorā: %LOCALAPPDATA%\\RakstuVietuMeistars\\elevenlabs_atslega.txt"""
import io, json, math, os, uuid, wave, urllib.error, urllib.request
from pathlib import Path
import numpy as np

API = "https://api.elevenlabs.io/v1"
KEYFILE = Path(os.environ.get("LOCALAPPDATA", ".")) / "RakstuVietuMeistars" / "elevenlabs_atslega.txt"
MODELS = ("scribe_v3", "scribe_v2")
AUDIO_EXT = {".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wav", ".wma"}


def get_key():
    try:
        return KEYFILE.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def set_key(k):
    KEYFILE.parent.mkdir(parents=True, exist_ok=True)
    if k:
        KEYFILE.write_text(k.strip(), encoding="utf-8")
    elif KEYFILE.exists():
        KEYFILE.unlink()


def _req(url, key, data=None, ctype=None, timeout=20):
    h = {"xi-api-key": key, "User-Agent": "RakstuVietuMeistars"}
    if ctype:
        h["Content-Type"] = ctype
    rq = urllib.request.Request(url, data, h)
    with urllib.request.build_opener(urllib.request.ProxyHandler()).open(rq, timeout=timeout) as r:
        return json.load(r)


def plan(key):
    """(bezmaksas?, apraksts). Bezmaksas = tier vai status 'free'. Jebkura kļūda -> (False, iemesls)."""
    try:
        s = _req(API + "/user/subscription", key)
    except urllib.error.HTTPError as e:
        try:
            d = json.load(e).get("detail") or {}
        except Exception:
            d = {}
        if isinstance(d, dict) and d.get("status") == "missing_permissions":
            return False, ("atslēgai nav atļaujas \"User: Read\" (vajag, lai pārbaudītu, vai konts ir bezmaksas). "
                           "ElevenLabs lapā API Keys atslēgai ieslēdz User - Read un Speech to Text")
        return False, "atslēga nav derīga" if e.code in (401, 403) else f"ElevenLabs kļūda {e.code}"
    except Exception as e:
        return False, f"nav savienojuma ({e.__class__.__name__})"
    tier, status = str(s.get("tier", "")), str(s.get("status", ""))
    free = tier == "free" or status in ("free", "free_disabled")
    return free and status != "free_disabled", f"plāns: {tier or '?'} ({status or '?'})"


def _wav(audio, sr):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return b.getvalue(), "audio.wav"


def _multipart(fields, fname, blob):
    bd = uuid.uuid4().hex
    out = io.BytesIO()
    for k, v in fields.items():
        out.write(f"--{bd}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    out.write(f"--{bd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{fname}\"\r\n"
              "Content-Type: application/octet-stream\r\n\r\n".encode())
    out.write(blob)
    out.write(f"\r\n--{bd}--\r\n".encode())
    return out.getvalue(), f"multipart/form-data; boundary={bd}"


def segments(words):
    """ElevenLabs vārdi -> programmas segmenti [{start, end, text, words:[(vārds, sākums, beigas, ticamība)]}]."""
    ws = [(w["text"].strip(), float(w["start"]), float(w["end"]), math.exp(min(0.0, float(w.get("logprob") or 0))))
          for w in words if w.get("type") == "word" and w.get("text", "").strip() and w.get("start") is not None]
    out, cur = [], []
    for i, w in enumerate(ws):
        if cur and (w[1] - cur[-1][2] > 1.0 or len(cur) >= 35 or (cur[-1][0][-1:] in ".?!" and len(cur) >= 6)):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    return [dict(start=s[0][1], end=s[-1][2], text=" ".join(x[0] for x in s), words=s) for s in out]


def transcribe(path, audio, sr, progress=lambda *a: None):
    """-> (segmenti, piezīme) vai (None, iemesls, kāpēc netika lietots)."""
    import iestatijumi
    if not iestatijumi.get("elevenlabs"):
        return None, "ElevenLabs izslēgts iestatījumos (Resursi)"
    key = get_key()
    if not key:
        return None, "nav ElevenLabs atslēgas"
    free, why = plan(key)
    if not free:
        return None, f"ElevenLabs netiek lietots: {why}" + ("" if "plāns" not in why else " - nav bezmaksas")
    p = Path(path)
    if p.suffix.lower() in AUDIO_EXT and p.is_file() and p.stat().st_size < 150e6:
        blob, fname = p.read_bytes(), p.name.encode("ascii", "replace").decode()
    else:
        blob, fname = _wav(audio, sr)
    progress("Sūtu ierakstu uz ElevenLabs (internets)", 0, None)
    last = ""
    for m in MODELS:
        data, ct = _multipart(dict(model_id=m, language_code="lv", timestamps_granularity="word",
                                   tag_audio_events="false", diarize="false"), fname, blob)
        try:
            r = _req(API + "/speech-to-text", key, data, ct, timeout=1800)
        except urllib.error.HTTPError as e:
            try:
                last = json.load(e).get("detail")
            except Exception:
                last = e.code
            if e.code in (400, 422) and "model" in str(last).lower():
                continue                                    # cits modeļa nosaukums
            return None, f"ElevenLabs atteica ({e.code}: {str(last)[:120]})"
        except Exception as e:
            return None, f"ElevenLabs nesanāca ({e.__class__.__name__})"
        segs = segments(r.get("words") or [])
        if not segs:
            return None, "ElevenLabs atdeva tukšu tekstu"
        return segs, f"ElevenLabs {m} ({why})"
    return None, f"ElevenLabs modelis nav pieejams ({str(last)[:120]})"
