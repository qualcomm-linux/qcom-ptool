# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause
"""
``FvUpdate.xml`` of one storage: the partitions a UEFI capsule can update.

qcom-capsule-tool (https://github.com/qualcomm/cbsp-boot-utilities) builds
the payload of a firmware update capsule from this file. It holds one
``FwEntry`` per partition marked with ``capsule: {backup: <name>}``: the
image of the partition, the partition itself and its backup, each by
disk, name and type GUID.

Every entry is written with ``Operation`` set to ``IGNORE``: which
partitions a capsule updates is chosen when the capsule is made, by
setting the ``Operation`` of those entries to ``UPDATE``.

A storage without marked partitions gets no file.
"""

from __future__ import annotations

from collections.abc import Iterable
from xml.etree.ElementTree import Element, SubElement

from qcom_ptool.spec import LoadedSpec, PartitionEntry

FILENAME = "FvUpdate.xml"

# The last UFS LUN the capsule format can name.
UFS_LAST_LUN = 7


def flash_type(storage_type: str, other_types: Iterable[str] = ()) -> str | None:
    """The capsule ``FlashType`` of a storage, or None if it has none.

    A SPI NOR is named together with the storage the OS boots from, which
    is one of the other storages of the configuration: ``NORUFS`` with a
    UFS, else ``NORNVME`` with an NVMe.
    """
    storage_type = storage_type.lower()
    if storage_type == "ufs":
        return "UFS"
    if storage_type == "emmc":
        return "EMMC"
    if storage_type == "spinor":
        others = {t.lower() for t in other_types}
        if "ufs" in others:
            return "NORUFS"
        if "nvme" in others:
            return "NORNVME"
    return None


def _disk(flash: str, position: int, name: str) -> str:
    """The capsule ``DiskType`` of the LUN or physical partition at ``position``."""
    if flash == "UFS":
        if position > UFS_LAST_LUN:
            raise ValueError("partition '%s' is on a UFS LUN a capsule cannot update" % name)
        return "UFS_LUN%d" % position
    if flash == "EMMC":
        if position:
            raise ValueError("partition '%s' is not in the eMMC user area" % name)
        return "EMMC_PARTITION_USER_DATA"
    return "SPINOR"


def _copies(spec: LoadedSpec) -> list[tuple[int, PartitionEntry]]:
    """Every partition with the position of its LUN, lowest first.

    The position counts the LUNs that have partitions, as the flashing
    files do: it is where the partition is flashed.
    """
    luns = [e for _, e in sorted(spec["partitions"].items(), key=lambda i: int(i[0])) if e]
    return [(position, entry) for position, entries in enumerate(luns) for entry in entries]


def _text(parent: Element, tag: str, text: str) -> None:
    SubElement(parent, tag).text = text


def document(spec: LoadedSpec, other_types: Iterable[str] = ()) -> Element | None:
    """The ``FvUpdate.xml`` of ``spec``, or None without marked partitions.

    ``other_types`` are the types of the other storages of the
    configuration, see :func:`flash_type`.
    """
    # A name on several LUNs: the lowest LUN wins, among the marked copies
    # for the partition to update.
    found: dict[str, tuple[int, PartitionEntry]] = {}
    marked: dict[str, tuple[int, PartitionEntry]] = {}
    for position, entry in _copies(spec):
        found.setdefault(entry["label"], (position, entry))
        if entry.get("capsule_backup"):
            marked.setdefault(entry["label"], (position, entry))
    if not marked:
        return None
    storage_type = spec["disk"]["type"]
    flash = flash_type(storage_type, other_types)
    if flash is None:
        raise ValueError(
            "partition '%s' is marked for capsule update, which a %s storage does not support"
            % (min(marked), storage_type)
        )

    root = Element("FVItems")
    metadata = SubElement(root, "Metadata")
    _text(metadata, "BreakingChangeNumber", "0")
    _text(metadata, "FlashType", flash)
    for name in sorted(marked):
        image = marked[name][1].get("filename")
        backup = marked[name][1]["capsule_backup"]
        if not image:
            raise ValueError("partition '%s' is marked for capsule update but has no image" % name)
        if backup == name:
            raise ValueError("partition '%s' cannot be its own backup" % name)
        if backup not in found:
            raise ValueError("partition '%s' has no backup partition '%s'" % (name, backup))
        fw_entry = SubElement(root, "FwEntry")
        _text(fw_entry, "InputBinary", image)
        _text(fw_entry, "InputPath", "Images")
        _text(fw_entry, "Operation", "IGNORE")
        _text(fw_entry, "UpdateType", "UPDATE_PARTITION")
        _text(fw_entry, "BackupType", "BACKUP_PARTITION")
        for tag, partition, (position, entry) in (
            ("Dest", name, marked[name]),
            ("Backup", backup, found[backup]),
        ):
            where = SubElement(fw_entry, tag)
            _text(where, "DiskType", _disk(flash, position, partition))
            _text(where, "PartitionName", partition)
            _text(where, "PartitionTypeGUID", entry["type"])
    return root
