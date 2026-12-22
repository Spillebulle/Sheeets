"""The built-in sounds as files: lossless, 48 kHz, 24 bits, and the same bytes
for the same samples (`tools/make_sounds.written`).

The owner, 2026-12-22: "I prefer real recordings in full lossless quality".
0.8 sent each sound as Opus at 64-96 kbps and decoded some at 24 or 32 kHz.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_sounds as ms  # noqa: E402

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def _probe(path: Path) -> dict:
    got = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels,bits_per_raw_sample",
                          "-of", "json", str(path)], capture_output=True, check=True, text=True)
    return json.loads(got.stdout)["streams"][0]


def _decoded(path: Path, channels: int) -> np.ndarray:
    got = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "s32le", "-"], capture_output=True, check=True)
    return np.frombuffer(got.stdout, dtype="<i4").reshape(-1, channels)


@needs_ffmpeg
@pytest.mark.parametrize("channels", [1, 2])
def test_a_sound_is_written_as_flac_at_48_khz_and_24_bits_and_comes_back_sample_for_sample(tmp_path, monkeypatch, channels):
    monkeypatch.setattr(ms, "OUT", tmp_path)
    rng = np.random.default_rng(1)
    t = np.arange(48000) / 48000
    data = np.stack([0.5 * np.sin(2 * np.pi * 440 * t) * np.exp(-3 * t) + 1e-4 * rng.standard_normal(len(t))] * channels, axis=1)
    data[100, 0] = 0.999
    whole = ms.written("tone", data)
    assert whole == (tmp_path / "tone.flac").read_bytes()
    probe = _probe(tmp_path / "tone.flac")
    assert (probe["codec_name"], probe["sample_rate"], probe["channels"], probe["bits_per_raw_sample"]) == ("flac", "48000", channels, "24")
    back = _decoded(tmp_path / "tone.flac", channels)
    assert back.shape == data.shape
    # 24 bits held in the top of 32: every sample within one step of 2^-23 of what was made
    assert np.all(back % 256 == 0)
    assert np.max(np.abs(back / 2**31 - data)) <= 2.0 ** -23


@needs_ffmpeg
def test_the_same_samples_give_the_same_bytes_so_an_unchanged_sound_keeps_its_sum(tmp_path, monkeypatch):
    monkeypatch.setattr(ms, "OUT", tmp_path)
    data = np.linspace(-0.5, 0.5, 9600).reshape(-1, 1)
    first = ms.written("a", data)
    assert ms.written("a", data) == first
    assert ms.written("b", data) == first      # the name is not in the file


@needs_ffmpeg
def test_a_sample_past_full_scale_is_held_at_it_not_wrapped(tmp_path, monkeypatch):
    monkeypatch.setattr(ms, "OUT", tmp_path)
    data = np.array([[0.0], [1.5], [-1.5], [0.25]] * 1200)
    ms.written("over", data)
    back = _decoded(tmp_path / "over.flac", 1)[:4, 0] / 2**31
    assert back[1] > 0.99 and back[2] < -0.99 and abs(back[3] - 0.25) < 1e-6


def test_the_files_are_made_outside_the_repository():
    assert ROOT not in ms.OUT.resolve().parents
    assert ms.built("snare").name == "snare.flac"


def test_no_sound_file_is_in_the_repository_any_more():
    # the app ships small: each sound is fetched from the server the first time it is played and kept
    assert not list((ROOT / "app" / "public").glob("sounds/*.ogg"))
    assert not list((ROOT / "app" / "public").glob("sounds/*.flac"))


def test_every_sound_in_the_index_is_named_by_the_sha256_of_its_flac_file():
    # what the server serves it by and the device checks it against; `bytes` for the download's progress
    # and `channels` for the memory it takes decoded.  Fails until the set is made again as FLAC
    # (`tools/make_sounds.py <cache> --out <folder>`): an Opus file's ten-letter sum names nothing the
    # server has.
    made = json.loads((ROOT / "app" / "src" / "lib" / "sounds.json").read_text(encoding="utf8"))["sounds"]
    wrong = [name for name, one in made.items()
             if len(one["sum"]) != 64 or not isinstance(one.get("bytes"), int) or one.get("channels") not in (1, 2) or "thin" in one]
    assert not wrong, f"{len(wrong)} of {len(made)} not made as FLAC: {wrong[:8]}"
