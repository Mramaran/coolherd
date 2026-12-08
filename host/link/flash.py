"""Data-flash model: 64 blocks of 16 words, with a blank map and a record of every rule violation.

Rules (spec 3.3): a word is programmed once and only after a blank check, a block is erased whole,
and a blank word is never read (it reads as garbage here, and is counted)."""
import os
from pathlib import Path

BLOCKS = 64
WORDS = 16
GARBAGE = 0x5A5A5A5A
ERASED = 0xFFFFFFFF


class Flash:
    def __init__(self, path: str | None = None):
        self.path = path
        self.words = [ERASED] * (BLOCKS * WORDS)
        self.blank = [True] * (BLOCKS * WORDS)
        self.errors: list[str] = []
        self.blank_reads = 0
        if path is not None and Path(path).exists():
            self._load()

    def _idx(self, block: int, word: int) -> int:
        if not (0 <= block < BLOCKS and 0 <= word < WORDS):
            raise IndexError(f"block {block} word {word} outside the flash")
        return block * WORDS + word

    def _load(self):
        data = Path(self.path).read_bytes()
        n = BLOCKS * WORDS
        if len(data) != 4 * n + n:
            raise ValueError(f"{self.path}: {len(data)} bytes, expected {5 * n}")
        self.words = [int.from_bytes(data[4 * i:4 * i + 4], "little") for i in range(n)]
        self.blank = [b == 1 for b in data[4 * n:]]

    def _save(self):
        if self.path is None:
            return
        data = b"".join(w.to_bytes(4, "little") for w in self.words) + bytes(1 if b else 0 for b in self.blank)
        tmp = self.path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, self.path)

    def is_blank(self, block: int, word: int) -> bool:
        return self.blank[self._idx(block, word)]

    def read(self, block: int, word: int) -> int:
        i = self._idx(block, word)
        if self.blank[i]:
            self.blank_reads += 1
            return GARBAGE
        return self.words[i]

    def prog(self, block: int, word: int, value: int) -> bool:
        i = self._idx(block, word)
        if not self.blank[i]:
            self.errors.append(f"programmed a non-blank word: block {block} word {word}")
            return False
        self.words[i] = value & 0xFFFFFFFF
        self.blank[i] = False
        self._save()
        return True

    def erase(self, block: int) -> None:
        start = self._idx(block, 0)
        for i in range(start, start + WORDS):
            self.words[i] = ERASED
            self.blank[i] = True
        self._save()
