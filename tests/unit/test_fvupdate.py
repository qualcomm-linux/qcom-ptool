# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause
"""
Tests for the FvUpdate.xml generator.
"""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from qcom_ptool import cli, fvupdate
from qcom_ptool.spec import LoadedSpec

REPO_ROOT = Path(__file__).resolve().parents[2]
PLATFORMS = REPO_ROOT / "platforms"

# (name, type GUID, filename, backup): a backup marks the partition.
Partition = tuple[str, str, str, str]


TZ_A: Partition = ("tz_a", "G1", "tz.mbn", "tz_b")
TZ_B: Partition = ("tz_b", "G2", "tz.mbn", "")


def _spec(storage_type: str, luns: dict[str, list[Partition]]) -> LoadedSpec:
    partitions = {}
    for lun, entries in luns.items():
        partitions[lun] = []
        for name, guid, filename, backup in entries:
            entry = {"label": name, "type": guid, "filename": filename}
            if backup:
                entry["capsule_backup"] = backup
            partitions[lun].append(entry)
    return {"disk": {"type": storage_type}, "partitions": partitions}


def _entries(root: ET.Element) -> list[tuple[str, ...]]:
    """(image, disk, partition, GUID, backup disk, backup, backup GUID)."""
    return [
        (
            e.findtext("InputBinary", ""),
            e.findtext("Dest/DiskType", ""),
            e.findtext("Dest/PartitionName", ""),
            e.findtext("Dest/PartitionTypeGUID", ""),
            e.findtext("Backup/DiskType", ""),
            e.findtext("Backup/PartitionName", ""),
            e.findtext("Backup/PartitionTypeGUID", ""),
        )
        for e in root.findall("FwEntry")
    ]


@pytest.mark.parametrize(
    "storage_type, others, expected",
    [
        ("ufs", [], "UFS"),
        ("emmc", [], "EMMC"),
        ("spinor", ["ufs"], "NORUFS"),
        ("spinor", ["nvme"], "NORNVME"),
        ("spinor", ["nvme", "ufs"], "NORUFS"),
        ("spinor", [], None),
        ("nvme", ["spinor"], None),
    ],
)
def test_flash_type(storage_type, others, expected):
    assert fvupdate.flash_type(storage_type, others) == expected


def test_entry_per_marked_partition():
    spec = _spec("emmc", {"0": [
        ("xbl_b", "G-XBL-B", "xbl.elf", ""),
        ("xbl_a", "G-XBL-A", "xbl.elf", "xbl_b"),
        ("aop_a", "G-AOP-A", "aop.mbn", "aop_b"),
        ("aop_b", "G-AOP-B", "aop.mbn", ""),
        ("tz_a", "G-TZ-A", "tz.mbn", ""),
        ("tz_b", "G-TZ-B", "tz.mbn", ""),
    ]})
    root = fvupdate.document(spec)
    assert root is not None
    assert [(c.tag, c.text) for c in root.find("Metadata")] == [
        ("BreakingChangeNumber", "0"),
        ("FlashType", "EMMC"),
    ]
    disk = "EMMC_PARTITION_USER_DATA"
    assert _entries(root) == [
        ("aop.mbn", disk, "aop_a", "G-AOP-A", disk, "aop_b", "G-AOP-B"),
        ("xbl.elf", disk, "xbl_a", "G-XBL-A", disk, "xbl_b", "G-XBL-B"),
    ]
    entry = root.find("FwEntry")
    assert [(c.tag, c.text) for c in entry][:5] == [
        ("InputBinary", "aop.mbn"),
        ("InputPath", "Images"),
        ("Operation", "IGNORE"),
        ("UpdateType", "UPDATE_PARTITION"),
        ("BackupType", "BACKUP_PARTITION"),
    ]


def test_spinor_takes_the_flash_type_of_the_other_storage():
    spec = _spec("spinor", {"0": [
        ("XBL_SC", "G1", "xbl_sc.elf", "XBL_SC_BACKUP"),
        ("XBL_SC_BACKUP", "G2", "xbl_sc.elf", ""),
    ]})
    root = fvupdate.document(spec, ["nvme"])
    assert root is not None
    assert root.findtext("Metadata/FlashType") == "NORNVME"
    assert _entries(root) == [
        ("xbl_sc.elf", "SPINOR", "XBL_SC", "G1", "SPINOR", "XBL_SC_BACKUP", "G2"),
    ]


def test_name_on_several_luns_takes_the_lowest():
    # One fragment included on two LUNs marks the partition on both.
    fragment: list[Partition] = [
        ("xbl_a", "G1", "xbl.elf", "xbl_b"),
        ("xbl_b", "G2", "xbl.elf", ""),
    ]
    rootfs: list[Partition] = [("rootfs", "G0", "rootfs.img", "")]
    root = fvupdate.document(_spec("ufs", {"2": fragment, "1": fragment, "0": rootfs}))
    assert root is not None
    assert _entries(root) == [
        ("xbl.elf", "UFS_LUN1", "xbl_a", "G1", "UFS_LUN1", "xbl_b", "G2"),
    ]


def test_backup_is_the_named_partition():
    spec = _spec("emmc", {"0": [
        ("uefi", "G1", "uefi.elf", "uefi_recovery"),
        ("uefi_recovery", "G2", "", ""),
    ]})
    root = fvupdate.document(spec)
    assert root is not None
    disk = "EMMC_PARTITION_USER_DATA"
    assert _entries(root) == [("uefi.elf", disk, "uefi", "G1", disk, "uefi_recovery", "G2")]


def test_ufs_names_the_lun_a_partition_is_flashed_to():
    # LUNs are numbered by position among those with partitions, like
    # rawprogramN.xml: LUNs 1 and 4 alone are flashed as 0 and 1.
    spec = _spec("ufs", {
        "1": [("xbl_a", "G1", "xbl.elf", "xbl_b")],
        "4": [("xbl_b", "G2", "xbl.elf", "")],
    })
    root = fvupdate.document(spec)
    assert root is not None
    assert _entries(root) == [
        ("xbl.elf", "UFS_LUN0", "xbl_a", "G1", "UFS_LUN1", "xbl_b", "G2"),
    ]


def test_unmarked_copy_on_a_lower_lun_does_not_hide_the_mark():
    spec = _spec("ufs", {
        "0": [("tz_a", "G0", "old.mbn", "")],
        "1": [("tz_a", "G1", "tz.mbn", "tz_b"), ("tz_b", "G2", "tz.mbn", "")],
    })
    root = fvupdate.document(spec)
    assert root is not None
    assert _entries(root) == [
        ("tz.mbn", "UFS_LUN1", "tz_a", "G1", "UFS_LUN1", "tz_b", "G2"),
    ]


def test_no_marked_partition_gets_no_document():
    spec = _spec("nvme", {"0": [("a_a", "G1", "a.bin", ""), ("a_b", "G2", "a.bin", "")]})
    assert fvupdate.document(spec) is None


@pytest.mark.parametrize(
    "storage_type, partitions, message",
    [
        ("emmc", [("tz_a", "G1", "", "tz_b"), ("tz_b", "G2", "", "")], "has no image"),
        ("emmc", [("tz_a", "G1", "tz.mbn", "tz_b")], "no backup partition 'tz_b'"),
        ("nvme", [("tz_a", "G1", "tz.mbn", "tz_b")], "nvme storage does not support"),
        ("spinor", [("TZ", "G1", "tz.mbn", "TZ_BACKUP")], "spinor storage does not support"),
        ("emmc", [("tz", "G1", "tz.mbn", "tz")], "cannot be its own backup"),
    ],
)
def test_marks_that_cannot_be_written_are_rejected(storage_type, partitions, message):
    with pytest.raises(ValueError, match=message):
        fvupdate.document(_spec(storage_type, {"0": partitions}))


@pytest.mark.parametrize(
    "storage_type, luns, message",
    [
        # Only the eMMC user area, the first physical partition.
        ("emmc", {"0": [TZ_A], "1": [TZ_B]}, "'tz_b' is not in the eMMC user area"),
        ("emmc", {"0": [TZ_B], "1": [TZ_A]}, "'tz_a' is not in the eMMC user area"),
        # The capsule format names UFS LUNs 0 to 7.
        (
            "ufs",
            {**{str(n): [("p%d" % n, "G", "", "")] for n in range(8)}, "8": [TZ_A, TZ_B]},
            "UFS LUN a capsule cannot update",
        ),
    ],
)
def test_disks_a_capsule_cannot_name_are_rejected(storage_type, luns, message):
    with pytest.raises(ValueError, match=message):
        fvupdate.document(_spec(storage_type, luns))


BOARD = """\
storage:
  - id: emmc
    type: emmc
    size: 68719476736
    sector-size: 512
    partitions:
      - {name: tz_a, size: "4096KB", type-guid: "A053AA7F-40B8-4B1C-BA08-2F68AC71A4F4", filename: tz.mbn, capsule: {backup: tz_b}}
      - {name: tz_b, size: "4096KB", type-guid: "C832EA16-8B0D-4398-A67B-EBB30EF98E7E", filename: tz.mbn}
      - {name: rootfs, size: "4194304KB", type-guid: "B921B045-1DF0-41C3-AF44-4C6F280D3FAE", filename: rootfs.img}
"""


def test_build_writes_fvupdate_xml_of_a_board(tmp_path, monkeypatch):
    monkeypatch.setenv("PTOOL_SEED", "qcom-ptool-test")
    board = tmp_path / "board.yaml"
    board.write_text(BOARD)
    assert cli.main(["build", "-o", str(tmp_path / "out"), "-b", str(board)]) == 0
    root = ET.parse(tmp_path / "out" / "emmc" / "FvUpdate.xml").getroot()
    disk = "EMMC_PARTITION_USER_DATA"
    assert _entries(root) == [
        (
            "tz.mbn",
            disk, "tz_a", "A053AA7F-40B8-4B1C-BA08-2F68AC71A4F4",
            disk, "tz_b", "C832EA16-8B0D-4398-A67B-EBB30EF98E7E",
        ),
    ]


def test_build_removes_a_stale_fvupdate_xml(tmp_path, monkeypatch):
    monkeypatch.setenv("PTOOL_SEED", "qcom-ptool-test")
    board = tmp_path / "board.yaml"
    out = tmp_path / "out"
    board.write_text(BOARD)
    assert cli.main(["build", "-o", str(out), "-b", str(board)]) == 0
    assert (out / "emmc" / "FvUpdate.xml").is_file()
    board.write_text(BOARD.replace(", capsule: {backup: tz_b}", ""))
    assert cli.main(["build", "-o", str(out), "-b", str(board)]) == 0
    assert not (out / "emmc" / "FvUpdate.xml").exists()


def test_build_writes_no_fvupdate_xml_without_marked_partitions(tmp_path, monkeypatch):
    monkeypatch.setenv("PTOOL_SEED", "qcom-ptool-test")
    board = tmp_path / "board.yaml"
    board.write_text(BOARD.replace(", capsule: {backup: tz_b}", ""))
    assert cli.main(["build", "-o", str(tmp_path / "out"), "-b", str(board)]) == 0
    assert (tmp_path / "out" / "emmc" / "rawprogram0.xml").is_file()
    assert not list(tmp_path.rglob("FvUpdate.xml"))


def test_build_writes_fvupdate_xml_of_a_platform(tmp_path, monkeypatch):
    monkeypatch.setenv("PTOOL_SEED", "qcom-ptool-test")
    assert cli.main(["build", "-o", str(tmp_path), str(PLATFORMS / "iq-615-evk.yaml")]) == 0
    for out, flash in (("iq-615-evk/ufs", "UFS"), ("iq-615-evk-emmc/emmc", "EMMC")):
        root = ET.parse(tmp_path / out / "FvUpdate.xml").getroot()
        assert root.findtext("Metadata/FlashType") == flash
        assert root.findall("FwEntry")


def test_build_writes_fvupdate_xml_for_spinor(tmp_path, monkeypatch):
    monkeypatch.setenv("PTOOL_SEED", "qcom-ptool-test")
    assert cli.main(["build", "-o", str(tmp_path), str(PLATFORMS / "iq-x7181-evk.yaml")]) == 0
    out = tmp_path / "iq-x7181-evk"
    root = ET.parse(out / "spinor" / "FvUpdate.xml").getroot()
    assert root.findtext("Metadata/FlashType") == "NORUFS"
    assert {e.findtext("Dest/DiskType") for e in root.findall("FwEntry")} == {"SPINOR"}
    # Nothing is marked on the storages holding the OS.
    assert not (out / "ufs" / "FvUpdate.xml").exists()
    assert not (out / "nvme" / "FvUpdate.xml").exists()
