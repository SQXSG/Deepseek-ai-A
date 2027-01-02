"""下載真正的語音模型，確認核對碼正確，而且聽得懂中文。"""
import hashlib
import io
import sys
import tarfile
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import speech  # noqa: E402

raw = urllib.request.urlopen(speech.URL, timeout=60).read()
digest = hashlib.sha256(raw).hexdigest()
print("SPEECH SIZE", len(raw), "SHA256", digest)
folder, sounds = Path(tempfile.mkdtemp()), {}
with tarfile.open(fileobj=io.BytesIO(raw), mode="r:bz2") as tar:
    for m in tar:
        name = m.name.rsplit("/", 1)[-1]
        if name in speech.FILES and m.isfile():
            (folder / name).write_bytes(tar.extractfile(m).read())
        elif name.endswith(".wav"):
            with wave.open(tar.extractfile(m)) as w:
                sounds[name] = np.frombuffer(w.readframes(w.getnframes()), "<i2")
ears = speech.Ears(folder)
for name, x in sounds.items():
    began = time.time()
    print("SPEECH", name, round(len(x) / 16000, 1), "s ->", ears.hear(x).encode("unicode_escape").decode(), round(time.time() - began, 2), "s")
heard = ears.hear(sounds["zh.wav"])
assert "开放时间" in heard and "5点" in heard.replace("五", "5"), heard.encode("unicode_escape")
slow = np.interp(np.arange(0, len(sounds["zh.wav"]), 1), np.arange(len(sounds["zh.wav"])), sounds["zh.wav"])
assert speech.pieces(slow)
assert digest == speech.SHA256, "update speech.SHA256"
assert speech.download(folder / "again") and speech.ready(folder / "again")
print("SPEECH OK")
