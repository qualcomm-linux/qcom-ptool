# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause

"""End-to-end checks of the GPT attribute bits qcom-ptool build writes."""

import struct
import subprocess
import sys

import pytest

SECTOR = 512
GUID = "97D7B011-54DA-4835-B3C4-917AD6E73D74"


def _gpt_attributes(tmp_path, partition_fields):
    """Run qcom-ptool build; return {label: attributes} from gpt_main0.bin."""
    board = tmp_path / "board.yaml"
    out = tmp_path / "out"
    lines = [
        "storage:",
        "  - id: emmc",
        "    type: emmc",
        "    size: 16777216",
        "    sector-size: %d" % SECTOR,
        "    partitions:",
    ]
    for label, fields in partition_fields.items():
        lines += [
            "      - name: %s" % label,
            "        size: 64KB",
            '        type-guid: "%s"' % GUID,
            "        readonly: false",
        ]
        lines += ["        %s" % field for field in fields]
    board.write_text("\n".join(lines) + "\n")
    result = subprocess.run(
        [sys.executable, "-m", "qcom_ptool.cli", "build", "-o", str(out), "-b", str(board)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr

    (gpt_path,) = out.rglob("gpt_main0.bin")
    gpt = gpt_path.read_bytes()
    header = gpt[SECTOR : 2 * SECTOR]
    entries_lba, count, size = struct.unpack_from("<QII", header, 72)
    found = {}
    for i in range(count):
        entry = gpt[entries_lba * SECTOR + i * size :][:size]
        if entry[:16] == bytes(16):
            continue
        (attributes,) = struct.unpack_from("<Q", entry, 48)
        label = entry[56:128].decode("utf-16-le").rstrip("\0")
        found[label] = attributes
    return found


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        # EVE's layout: gptprio priority=2 + successful (bits 49 and 56)
        (["gptprio-priority: 2", "gptprio-successful: true"], 0x0102000000000000),
        (["gptprio-tries-left: 15"], 0x00F0000000000000),
        (
            ["gptprio-priority: 15", "gptprio-tries-left: 15", "gptprio-successful: true"],
            0x01FF000000000000,
        ),
        # raw bits pass through unchanged
        (['attributes: "0102000000000000"'], 0x0102000000000000),
        # raw bits outside 48-56 combine with the named A/B fields
        (['attributes: "4000000000000001"', "gptprio-tries-left: 3"], 0x4030000000000001),
        (['attributes: "8000000000000000"', "active: true"], 0x8004000000000000),
        # existing qbootctl fields are unchanged
        (["priority: 3", "active: true", "successful: true"], 0x0047000000000000),
    ],
)
def test_gpt_attribute_bits(tmp_path, fields, expected):
    assert _gpt_attributes(tmp_path, {"rootfs": fields})["rootfs"] == expected
