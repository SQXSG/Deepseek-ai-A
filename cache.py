"""清除暫存：只刪截圖、操作紀錄和舊安裝檔，不碰設定、學習內容與備份。"""
import time

KEEP_SHOTS, KEEP_DAYS, LOG_LIMIT = 40, 3, 3_000_000


def clean(data, everything=False):
    """回傳 (刪除的檔案數, 釋放的位元組)。everything 為 True 時清掉全部暫存。"""
    count = freed = 0

    def drop(path):
        nonlocal count, freed
        try:
            size = path.stat().st_size
            path.unlink()
        except OSError:  # 使用中或已刪除，下次再清
            return
        count, freed = count + 1, freed + size
    for path in (data / "update").glob("*.exe"):  # 更新完成後就用不到的安裝檔
        drop(path)
    shots = sorted((data / "battle").glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
    old = time.time() - KEEP_DAYS * 86400
    for i, path in enumerate(shots):
        if everything or i >= KEEP_SHOTS or path.stat().st_mtime < old:
            drop(path)
    log = data / "runs.jsonl"
    try:
        size = log.stat().st_size
        if everything:
            drop(log)
        elif size > LOG_LIMIT:  # 只留最近的紀錄
            lines = log.read_text(encoding="utf-8").splitlines()
            keep, total = [], 0
            for line in reversed(lines):
                total += len(line.encode("utf-8")) + 1
                if total > LOG_LIMIT // 3:
                    break
                keep.append(line)
            log.write_text("".join(x + "\n" for x in reversed(keep)), encoding="utf-8", newline="\n")
            count, freed = count + 1, freed + size - log.stat().st_size
    except OSError:
        pass
    return count, freed
