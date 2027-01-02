"""The generator must be deterministic and every flag must be solvable."""
import json
import os
import struct
import subprocess
import zlib

import pytest

from conftest import TEST_ENV, generate, needs_solver, solve
from generator import GLYPHS, text_pixels, text_width

FILES = ["ghost_telemetry.csv", "vector_telemetry.csv", "starmap.png"]


def test_all_files_created(data_dir):
    for f in FILES + [".hashes.json"]:
        assert (data_dir / f).exists(), f


def test_same_seed_same_files(tmp_path):
    a, b = generate(tmp_path / "a"), generate(tmp_path / "b")
    for f in FILES:
        assert (a / f).read_bytes() == (b / f).read_bytes(), f


def test_new_seed_changes_files(tmp_path):
    a, b = generate(tmp_path / "a"), generate(tmp_path / "b", SEED="778")
    for f in FILES:
        assert (a / f).read_bytes() != (b / f).read_bytes(), f


@needs_solver
def test_solver_recovers_every_flag(data_dir):
    got = solve(data_dir)
    assert got["G1"] == TEST_ENV["FLAG_G1"]
    assert got["G2"] == TEST_ENV["FLAG_G2"]
    assert got["G3"] == TEST_ENV["FLAG_G3"]
    assert got["V1"] == TEST_ENV["CODE_V1"]
    assert got["V2"] == TEST_ENV["CODE_V2"]
    assert got["V4"] == TEST_ENV["CODE_V4"]


@needs_solver
@pytest.mark.parametrize("seed", ["1", "42", "1420", "9999", "31337"])
def test_solvable_for_many_seeds(tmp_path, seed):
    d = generate(tmp_path, SEED=seed, FLAG_G1="AstroSec{s33d_" + seed + "}",
                 CODE_V2="NAV_SEED_" + seed)
    got = solve(d)
    assert got["G1"] == "AstroSec{s33d_" + seed + "}"
    assert got["V2"] == "NAV_SEED_" + seed
    assert got["V4"] == TEST_ENV["CODE_V4"]


def read_png(path):
    """Read an 8-bit RGB PNG without row filters. Every chunk checksum is checked."""
    data, pos, chunks = path.read_bytes(), 8, []
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    while pos < len(data):
        size, = struct.unpack(">I", data[pos:pos + 4])
        kind, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + size]
        assert struct.unpack(">I", data[pos + 8 + size:pos + 12 + size])[0] == zlib.crc32(kind + body)
        chunks.append((kind, body))
        pos += 12 + size
    assert [kind for kind, _ in chunks] == [b"IHDR", b"IDAT", b"IEND"]
    width, height, *kind = struct.unpack(">IIBBBBB", chunks[0][1])
    assert kind == [8, 2, 0, 0, 0]
    raw, row = zlib.decompress(chunks[1][1]), width * 3 + 1
    assert len(raw) == row * height and not any(raw[::row])
    return width, height, [raw[y * row + 1:(y + 1) * row] for y in range(height)]


def assert_whole_code_is_on_the_map(data_dir, code):
    width, height, rows = read_png(data_dir / "starmap.png")
    assert (width, height) == (1600, 900)
    near_black = {(x, y) for y, row in enumerate(rows) for x in range(width) if row[x * 3:x * 3 + 3] == b"\1\1\1"}
    left, top = min(x for x, _ in near_black), min(y for _, y in near_black)
    text = set(text_pixels(code))
    text_left, text_top = min(x for x, _ in text), min(y for _, y in text)
    assert {(x - left, y - top) for x, y in near_black} == {(x - text_left, y - text_top) for x, y in text}
    assert not any(1 < value < 90 for row in rows for value in row), "a mid-grey pixel would give the text away"


def test_starmap_hides_text_in_near_black(data_dir):
    assert_whole_code_is_on_the_map(data_dir, TEST_ENV["CODE_V3"])


def longest_code():
    # "|" has ink near its right side, so a cut at the edge cannot go unnoticed.
    code = "NAV_" + "W" * 20
    while sum(GLYPHS[char][0] * 2 for char in code + "|") <= 1440:
        code += "|"
    return code


@pytest.mark.parametrize("seed", ["1", "42", "777", "1420"])
def test_long_marker_code_is_shown_whole(tmp_path, seed):
    assert_whole_code_is_on_the_map(generate(tmp_path, SEED=seed, CODE_V3=longest_code()), longest_code())


def test_too_long_marker_code_stops_before_any_file_is_written(tmp_path):
    code = longest_code() + "|"
    with pytest.raises(subprocess.CalledProcessError) as failed:
        generate(tmp_path, CODE_V3=code)
    assert b"too long for the star map" in failed.value.stderr and code.encode() not in failed.value.stderr
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("code", ["", " ", " " * 20])
def test_invisible_marker_code_stops_before_any_file_is_written(tmp_path, code):
    assert not list(text_pixels(code))
    with pytest.raises(subprocess.CalledProcessError) as failed:
        generate(tmp_path, CODE_V3=code)
    assert b"nothing would show" in failed.value.stderr and not list(tmp_path.iterdir())


@pytest.mark.parametrize("code", ["\t", "\n", "\r\n", "\N{NO-BREAK SPACE}"])
def test_other_blank_marker_codes_stop_the_generator(tmp_path, code):
    with pytest.raises(subprocess.CalledProcessError) as failed:
        generate(tmp_path, CODE_V3=code)
    assert b"printable ASCII" in failed.value.stderr and not list(tmp_path.iterdir())


def test_every_visible_character_can_be_a_marker_code():
    for code in range(33, 127):
        assert text_width(chr(code)) > 0 and list(text_pixels(chr(code)))


def test_every_letter_has_its_own_shape():
    shapes = [frozenset(text_pixels(chr(code), scale=1)) for code in range(32, 127)]
    assert len(set(shapes)) == 95


def test_unreadable_marker_code_stops_the_generator(tmp_path):
    with pytest.raises(subprocess.CalledProcessError) as failed:
        generate(tmp_path, CODE_V3="NAV_\N{SNOWMAN}")
    assert b"printable ASCII" in failed.value.stderr and not list(tmp_path.iterdir())


def test_no_plaintext_flags_in_player_files(data_dir):
    blob = b"".join((data_dir / f).read_bytes() for f in FILES).decode("latin-1")
    for k, v in TEST_ENV.items():
        if k.startswith(("FLAG_", "CODE_")):
            assert v not in blob, f"{k} leaked in plain text"


def test_hash_store_has_no_plaintext(data_dir):
    raw = (data_dir / ".hashes.json").read_text()
    for k, v in TEST_ENV.items():
        if k.startswith(("FLAG_", "CODE_")):
            assert v not in raw
    h = json.loads(raw)
    assert len(h["phase1"]) == 3 and len(h["markers"]) == 4


def test_marker_frequency_is_unique(data_dir):
    import csv
    rows = list(csv.DictReader(open(data_dir / "vector_telemetry.csv")))
    markers = [r for r in rows if r["Frequency_MHz"] == "1420.400"]
    from collections import Counter
    others = Counter(r["Frequency_MHz"] for r in rows if r["Frequency_MHz"] != "1420.400")
    assert len(markers) > 16
    assert max(others.values()) <= 5, "another frequency repeats like a marker"
