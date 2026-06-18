#!/usr/bin/env python3
# video_cut.py — CLI нарезки: ссылка → N вертикальных клипов с субтитрами.
#   python video_cut.py "<ссылка>" [N=8]
# На Windows работает как локальный движок (NVENC, faster-whisper),
# на сервере — libx264 + Groq (см. pipeline.py). Клипы складываются, НЕ публикуются.
import sys, os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pipeline

DEFAULT_N = 8   # решение спека: 8 клипов


def main():
    if len(sys.argv) < 2:
        print('Usage: python video_cut.py "<ссылка>" [N=8]'); sys.exit(2)
    url = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else DEFAULT_N
    try:
        out = pipeline.run(url, n=n, progress=lambda m, f=None: print(m, flush=True))
        print(f"\nГотово → {out}")
    except Exception as e:
        print(f"ОШИБКА: {e}", file=sys.stderr); sys.exit(1)


if __name__ == "__main__":
    main()
