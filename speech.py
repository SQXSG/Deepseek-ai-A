"""語音轉文字：用 SenseVoice 模型把影片的聲音變成文字。只用 CPU，不會和 DeepSeek 搶顯示卡。

模型另外下載，沒有使用影片學習的人不需要。特徵計算依照 kaldi fbank 的公開做法。"""
import hashlib
import os
import shutil
import tarfile
import urllib.request
from pathlib import Path

RATE = 16000
URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
       "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2")
SHA256 = "7d1efa2138a65b0b488df37f8b89e3d91a60676e416f515b952358d83dfd347e"
FILES = ("model.int8.onnx", "tokens.txt")


def ready(folder):
    return all((Path(folder) / name).exists() for name in FILES)


def download(folder, tell=lambda text: None, stopped=lambda: False):
    """下載並核對模型。中途停止或內容不對時不會留下半個檔案。"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    package, digest, done = folder / "model.part", hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(URL, timeout=30) as web, package.open("wb") as out:
            total = int(web.headers.get("Content-Length") or 0)
            while block := web.read(1 << 20):
                if stopped():
                    return False
                out.write(block)
                digest.update(block)
                done += len(block)
                tell(f"下載語音模型 {done / 1e6:.0f} / {total / 1e6:.0f} MB")
        if digest.hexdigest() != SHA256:
            raise ValueError("下載的語音模型不完整或被更動，已刪除，請再試一次")
        tell("解開語音模型")
        with tarfile.open(package, "r:bz2") as tar:
            for member in tar:
                name = member.name.rsplit("/", 1)[-1]
                if name in FILES and member.isfile():
                    with tar.extractfile(member) as src, (folder / (name + ".part")).open("wb") as out:
                        shutil.copyfileobj(src, out)
        for name in FILES:
            os.replace(folder / (name + ".part"), folder / name)
        return True
    finally:
        package.unlink(missing_ok=True)
        for name in FILES:
            (folder / (name + ".part")).unlink(missing_ok=True)


def mel_bank():
    import numpy as np

    def mel(f):
        return 1127.0 * np.log(1.0 + np.asarray(f, "float64") / 700.0)
    edges = np.linspace(mel(20.0), mel(RATE / 2), 82)
    bins = mel(np.arange(256) * RATE / 512)
    left, mid, right = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    return np.maximum(0, np.minimum((bins - left) / (mid - left), (right - bins) / (right - mid)))


def fbank(samples):
    """kaldi 的 80 維對數梅爾頻譜：25 毫秒一格、每 10 毫秒一格、hamming 窗。"""
    import numpy as np
    x = np.asarray(samples, "float64")
    if len(x) < 400:
        return np.zeros((0, 80), "float32")
    frames = np.lib.stride_tricks.sliding_window_view(x, 400)[::160].copy()
    frames -= frames.mean(axis=1, keepdims=True)
    frames = np.concatenate([frames[:, :1] * 0.03, frames[:, 1:] - 0.97 * frames[:, :-1]], axis=1)
    frames *= 0.54 - 0.46 * np.cos(2 * np.pi * np.arange(400) / 399)
    power = np.abs(np.fft.rfft(frames, 512)[:, :256]) ** 2
    return np.log(np.maximum(power @ mel_bank().T, 1.1920929e-07)).astype("float32")


def pieces(samples, longest=18, shortest=6):
    """在安靜的地方切開，每段最多 18 秒，避免把一個字切成兩半。回傳 [(開始位置, 片段)]。"""
    import numpy as np
    x, step, out, at = np.asarray(samples, "float32"), RATE // 10, [], 0
    loud = np.sqrt(np.add.reduceat(x ** 2, np.arange(0, len(x), step)) / step) if len(x) else np.zeros(0)
    while at < len(x):
        end = at + longest * RATE
        if end < len(x):
            a, b = (at + shortest * RATE) // step, end // step
            smooth = np.convolve(loud[a:b], np.ones(3) / 3, "same")
            end = (a + int(smooth.argmin())) * step
        part = x[at:end]
        if len(part) > RATE // 3 and np.sqrt((part ** 2).mean()) > 40:  # 幾乎沒有聲音的不必辨識
            out.append((at, part))
        at = end
    return out


class Ears:
    def __init__(self, folder):
        import numpy as np
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = max(2, (os.cpu_count() or 4) // 3)  # 留一些給其他程式
        options.log_severity_level = 3
        self.net = ort.InferenceSession(str(Path(folder) / FILES[0]), options, providers=["CPUExecutionProvider"])
        info = self.net.get_modelmeta().custom_metadata_map
        self.mean, self.scale = (np.array([float(v) for v in info[k].split(",")], "float32") for k in ("neg_mean", "inv_stddev"))
        self.size, self.shift = int(info.get("lfr_window_size", 7)), int(info.get("lfr_window_shift", 6))
        self.language, self.style = int(info.get("lang_auto", 0)), int(info.get("with_itn", 14))
        self.words = {}
        for line in (Path(folder) / FILES[1]).read_text(encoding="utf-8").splitlines():
            word, _, number = line.rpartition(" ")
            self.words[int(number)] = word

    def hear(self, samples):
        """samples 是 16 kHz、-32768 到 32767 的聲音，最長約 20 秒。"""
        import numpy as np
        x = fbank(samples)
        count = (len(x) - self.size) // self.shift + 1
        if count < 1:
            return ""
        x = np.stack([x[i * self.shift:i * self.shift + self.size].reshape(-1) for i in range(count)])
        x = ((x + self.mean) * self.scale)[None].astype("float32")
        logits = self.net.run(None, {"x": x, "x_length": np.array([count], "int32"),
                                     "language": np.array([self.language], "int32"),
                                     "text_norm": np.array([self.style], "int32")})[0][0]
        best = logits.argmax(axis=-1)
        keep = best[np.insert(best[1:] != best[:-1], 0, True)]
        words = [self.words.get(int(i), "") for i in keep if i]
        return "".join(w for w in words if not w.startswith("<|")).replace("▁", " ").strip()
