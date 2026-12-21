# YAML format

qcom-ptool builds flashable configurations from three kinds of YAML file
under `platforms/`:

| Kind     | Location                    | Describes                            |
|----------|-----------------------------|--------------------------------------|
| board    | `platforms/boards/`         | hardware: storage devices, SoC       |
| flavor   | `platforms/flavors/`        | a partition layout, per storage type |
| platform | `platforms/<platform>.yaml` | which flavors go on which board      |

A flavor knows nothing about a board, and a board knows nothing about
partitions. A platform pairs them: each flavor it lists becomes one
**configuration**, the set of storages flashed together, built into
`<outdir>/<name>/<storage-id>/`.

```text
platforms/qcs6490-rb3gen2.yaml         platform
  board:   boards/qcs6490-rb3gen2.yaml   one UFS storage, 128 GiB
  flavors: flavors/kodiak-ufs.yaml       UFS layout, six LUNs
             firmware/kodiak-*.yaml        shared boot firmware sets
             hlos/kodiak-*.yaml            shared HLOS sets
```

Every file is validated against a JSON schema in `qcom_ptool/schema/`;
unknown keys are rejected. `qcom-ptool show <platform.yaml>` prints the
fully resolved configurations, which is the quickest way to see what a
set of files adds up to.

## Boards

A board lists its storage devices and the SoC part of the `contents.xml`
metadata:

```yaml
storage:
  - id: ufs
    type: ufs
    size: 137438953472           # 128 GiB
    sector-size: 4096
    write-protect-boundary: 0

contents:
  chip: QCM6490
  additional-chipids: [SM7325, QCS6490]
  common:
    - device-programmer: {file: prog_firehose_ddr.elf}
```

Storage keys:

| Key                      | Required | Default | Meaning                                         |
|--------------------------|----------|---------|-------------------------------------------------|
| `id`                     | yes      | -       | Unique on the board; names the output directory |
| `type`                   | yes      | -       | `emmc`, `nand`, `nvme`, `spinor` or `ufs`       |
| `size`                   | yes      | -       | Device size in bytes                            |
| `sector-size`            | no       | 512     | Sector size in bytes                            |
| `write-protect-boundary` | no       | 65536   | Write-protect boundary in KB; 0 disables it     |
| `align-partitions`       | no       | 4096    | Partition alignment in bytes                    |

A board may have several storages, but at most one of each type that a
flavor targets: a flavor finds its storage by type.

A board's `contents:` may only carry `chip`, `chipset`,
`additional-chipids` and `common`; everything else belongs to the
platform. See [Contents metadata](#contents-metadata).

## Flavors

A flavor is a partition layout for one or more storage types. Each of
its storages lands on the board storage of the same type, which
contributes the geometry and the `id`:

```yaml
storage:
  - type: nvme
    grow-last-partition: true
    partitions:
      - include: hlos/glymur-hlos.yaml

  - type: spinor
    partitions:
      - include: firmware/glymur-spinor.yaml
```

A flavor with several storages describes devices that are flashed
together. Board storages the flavor does not mention are not flashed.

Flavor storage keys:

| Key                   | Meaning                                                                    |
|-----------------------|----------------------------------------------------------------------------|
| `type`                | Required. The storage type this layout targets                             |
| `grow-last-partition` | Grow the last partition of each LUN to the end of the device at flash time |
| `partitions`          | The partition list                                                         |
| `luns`                | Partition lists grouped by LUN (UFS)                                       |
| `phys-parts`          | Partition lists grouped by physical partition (eMMC)                       |
| `includes`            | Fragments placed ahead of `partitions`                                     |

`partitions`, `luns` and `phys-parts` are mutually exclusive within a
storage.

### Partition lists

The order of the list is the order on the device: partitions are placed
back to back after the primary GPT, each moved forward to the alignment
boundary. An item is either a partition or an `include:` directive,
which is replaced by the partitions of a
[shared fragment](#shared-fragments):

```yaml
partitions:
  - include: firmware/kodiak-xbl.yaml
  - {name: efi, size: "524288KB", type-guid: "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", filename: efi.bin}
```

### LUNs and physical partitions

UFS devices have several LUNs and eMMC devices several physical
partitions (the user area and the boot areas), each with its own GPT.
`luns:` and `phys-parts:` group the partitions accordingly; they are the
same mechanism under the name that matches the storage:

```yaml
storage:
  - type: ufs
    grow-last-partition: true
    luns:
      - lun: 0              # last partition (rootfs) grows
        partitions:
          - include: hlos/kodiak-hlos.yaml
      - lun: 1
        grow: false
        partitions:
          - include: firmware/kodiak-xbl.yaml
```

`grow-last-partition` applies to every LUN of the storage. `grow: false`
on a group keeps its partitions at their declared sizes: it appends a
zero-size `last_parti` placeholder that absorbs the growth instead.
Nothing can be added after it, so a flavor that extends this one cannot
append partitions to such a group.

Each LUN with partitions gets its own numbered set of output files
(`rawprogram0.xml`, `rawprogram1.xml`, ...), numbered by position among
the LUNs in use.

### Partitions

```yaml
- {name: rootfs, size: "23099392KB", type-guid: "B921B045-1DF0-41C3-AF44-4C6F280D3FAE", filename: rootfs.img}
```

| Key           | Required | Default | Meaning                                                                                                     |
|---------------|----------|---------|-------------------------------------------------------------------------------------------------------------|
| `name`        | yes      | -       | GPT partition name, unique within its LUN                                                                   |
| `size`        | yes      | -       | Quoted string: bytes (`"1024"`) or with a `K`, `M` or `G` suffix, optionally followed by `B` (`"524288KB"`) |
| `type-guid`   | yes      | -       | Partition type GUID, quoted                                                                                 |
| `filename`    | no       | none    | Image flashed to the partition                                                                              |
| `unique-guid` | no       | random  | Partition unique GUID, quoted                                                                               |
| `readonly`    | no       | `true`  | GPT attribute bit 60                                                                                        |
| `bootable`    | no       | `false` | GPT attribute bit 2                                                                                         |
| `sparse`      | no       | `false` | Flash the image as a sparse image                                                                           |
| `capsule`     | no       | none    | `{backup: <name>}`: a firmware update capsule can update the partition, `<name>` is its backup              |
| `attributes`  | no       | none    | Raw GPT attribute bits, a hexadecimal string                                                                |
| `lun`         | no       | 0       | LUN the partition is on; set by a `luns:` group                                                             |
| `phys-part`   | no       | 0       | Physical partition; set by a `phys-parts:` group                                                            |

Notes:

- Sizes are binary: `KB` is 1024 bytes. A size is rounded up to whole
  sectors.
- `"0KB"` is only allowed for the last partition of a LUN.
- `size` and `type-guid` may be omitted where an entry overrides a
  partition defined elsewhere (see
  [How layouts are composed](#how-layouts-are-composed)); the resolved
  partition must have both.
- Partitions named `<x>_a` and `<x>_b` must come in pairs across the
  storage.
- Unique GUIDs and the disk GUID are random. Set the `PTOOL_SEED`
  environment variable to make a build reproducible.

#### A/B attributes

GPT attribute bits 48-56 hold the A/B slot state, in one of two layouts.
A partition may use only one of them, and no raw `attributes` bits in
that range alongside either.

| Key                  | Range | Bits  | Scheme                         |
|----------------------|-------|-------|--------------------------------|
| `priority`           | 0-3   | 48-49 | qbootctl                       |
| `active`             | bool  | 50    | qbootctl                       |
| `tries-remaining`    | 0-7   | 51-53 | qbootctl                       |
| `successful`         | bool  | 54    | qbootctl                       |
| `unbootable`         | bool  | 55    | qbootctl                       |
| `gptprio-priority`   | 0-15  | 48-51 | GRUB gptprio (ChromeOS layout) |
| `gptprio-tries-left` | 0-15  | 52-55 | GRUB gptprio (ChromeOS layout) |
| `gptprio-successful` | bool  | 56    | GRUB gptprio (ChromeOS layout) |

### Shared fragments

A fragment is a file with only a partition list, kept under
`flavors/firmware/` (boot firmware sets) or `flavors/hlos/` (partitions
the OS owns: efi and rootfs, persist), so that a set of partitions is
defined once and reused:

```yaml
# flavors/hlos/kodiak-hlos.yaml
partitions:
  - {name: efi, size: "524288KB", type-guid: "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", filename: efi.bin}
  - {name: rootfs, size: "23099392KB", type-guid: "B921B045-1DF0-41C3-AF44-4C6F280D3FAE", filename: rootfs.img}
```

A fragment does not say which LUN it belongs to: the group that
includes it decides, so the same fragment can serve several LUNs or
storages. A fragment may include other fragments with a top-level
`includes:` list. The storage-level `includes:` key of a flavor is
shorthand for `include:` directives ahead of its `partitions`.

### Extending a flavor

`extends:` names a single base flavor. The extending flavor adds
storages, LUN groups and partitions to it, or overrides fields of the
partitions it inherits:

```yaml
extends: kodiak-ufs.yaml
storage:
  - type: ufs
    luns:
      - lun: 6
        grow: false
        partitions:
          - {name: rubikpi_con, size: "8192KB", type-guid: "BC5955E1-B79F-426A-B20F-6F735CF43411", filename: rubikpi_config.img}
```

### How layouts are composed

All three mechanisms (inline partitions, includes, `extends`) reduce to
one rule. Partitions are identified by their LUN (or physical partition)
and name:

- An entry that matches a partition already in the layout overrides the
  fields it sets and keeps the rest, in place. This is how a flavor
  changes one size of an included set:

  ```yaml
  partitions:
    - include: hlos/kodiak-hlos.yaml
    - {name: rootfs, size: "10485760KB"}
  ```

- An entry that matches nothing is appended, in file order.
- Nothing is ever moved or removed. A layout that needs fewer partitions
  than a fragment has cannot use that fragment.
- The same `include:` in the same place is expanded once, even when it
  is repeated through `extends`.

Storages of an extending flavor merge with the base's by `type`; other
storage keys, such as `grow-last-partition`, replace the base's value.

## Platforms

A platform lists the flashable configurations of one board:

```yaml
board: boards/qrb2210-unoq.yaml
contents:
  product-name: QRB2210.LE.0.0
  location: emmc
flavors:
  - flavors/qrb2210-emmc.yaml
  - flavor: flavors/qrb2210-abl-emmc.yaml
    name: qrb2210-unoq-abl
```

| Key        | Required | Meaning                                        |
|------------|----------|------------------------------------------------|
| `board`    | yes      | The board file                                 |
| `flavors`  | yes      | One entry per configuration                    |
| `contents` | no       | Contents metadata shared by the configurations |

A `flavors` entry is a flavor path, or a mapping:

| Key        | Required | Meaning                                                           |
|------------|----------|-------------------------------------------------------------------|
| `flavor`   | yes      | The flavor file                                                   |
| `name`     | no       | Output name; defaults to the platform file's name                 |
| `contents` | no       | Contents metadata of this configuration, replacing the platform's |

Each configuration is built into `<outdir>/<name>/<storage-id>/`. Two
configurations may share a name only if their storage ids differ.

A platform file is a shortcut. `qcom-ptool build -b <board.yaml> -f
<flavor.yaml>` builds any combination without one, into
`<outdir>/<storage-id>/` and without `contents.xml`.

## Contents metadata

`contents:` describes the `contents.xml` of a configuration: the product
identity and the files of its `common` build. The entries for the
generated artifacts (partition images, `rawprogramN.xml`, `patchN.xml`,
GPT images) are derived from the layout and are not listed.

The metadata is split between two files. The board carries the SoC
part; the platform (or one of its flavor entries) carries the rest and
is laid over the board's: its keys override, and its `common` entries
are appended after the board's. A configuration with no platform or
entry `contents:` gets no `contents.xml`.

| Key                  | Where    | Meaning                                                                                                                                      |
|----------------------|----------|----------------------------------------------------------------------------------------------------------------------------------------------|
| `chip`               | board    | Required. The chip id; also the chipset of the builds unless `chipset` is set                                                                |
| `chipset`            | board    | Chipset of the builds, when it differs from `chip`                                                                                           |
| `additional-chipids` | board    | Further chip ids the image supports                                                                                                          |
| `common`             | both     | Ordered file entries of the `common` build                                                                                                   |
| `product-name`       | platform | Required. The product name                                                                                                                   |
| `hlos-type`          | platform | The HLOS type, e.g. `LE`                                                                                                                     |
| `location`           | platform | Where `contents.xml` is written: a storage id (that storage's directory) or `/` (the configuration directory). Defaults to the first storage |
| `meta-type`          | platform | Defaults to `FULL_STACK`                                                                                                                     |
| `build-type`         | platform | Defaults to `K2L`                                                                                                                            |
| `apps-image-dir`     | platform | Image directory of the `apps` build; defaults to `apps_proc`                                                                                 |
| `default-components` | platform | Components of the default product flavor; defaults to `[common, apps]`                                                                       |
| `product-flavors`    | platform | Further product flavors: `{name, components}`                                                                                                |
| `chipids`            | platform | Further chip id entries: `{flavor, storage, flash-phase, chip}`                                                                              |

The storage named by `location` (or the first one) is the one
`contents.xml` describes: its type is the storage type of the default
chip id, and its layout provides the generated entries.

A `common` entry has exactly one key, the kind of file, one of
`device-programmer`, `download`, `partition` or `patch`:

```yaml
common:
  - device-programmer: {file: prog_firehose_ddr.elf}
  - device-programmer: {file: prog_firehose_lite.elf, attributes: {firehose_type: "lite"}}
  - download: {file: sailhyp.elf, path: './sail_nor', path-flavor: sail_nor, attributes: {storage_type: "spinor"}}
```

| Key           | Required | Meaning                                 |
|---------------|----------|-----------------------------------------|
| `file`        | yes      | The file name                           |
| `path`        | no       | Its directory; defaults to `.`          |
| `path-flavor` | no       | The product flavor the path applies to  |
| `attributes`  | no       | XML attributes of the entry, as strings |

`product-flavors` and `chipids` describe images flashed in more than
one phase, for example firmware for a second storage that is not built
from a layout here. `platforms/iq-8275-evk.yaml` and
`platforms/glymur-crd.yaml` are examples.

## Self-contained boards

A board may describe a whole configuration in one file, for example a
board kept out of tree. Its storages then carry their partitions, with
the keys of a flavor storage, and its `contents:` is complete:

```yaml
storage:
  - id: emmc
    type: emmc
    size: 76841669632
    sector-size: 512
    grow-last-partition: true
    partitions:
      - {name: efi, size: "524288KB", type-guid: "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", filename: efi.bin}
      - {name: rootfs, size: "4194304KB", type-guid: "B921B045-1DF0-41C3-AF44-4C6F280D3FAE", filename: rootfs.img}
contents:
  product-name: QRB2210.LE.0.0
  chip: QRB2210
```

It builds without a flavor, into `<outdir>/<storage-id>/`:

```sh
qcom-ptool build -o out/ -b my-board.yaml
```

Storages without partitions are not flashed. A self-contained board
takes no flavor. The output of `qcom-ptool show` for a configuration,
without its `name`, is such a board.

## References between files

`board`, `flavor`, `extends` and `include` paths are relative to the
file that contains them. A path that does not exist there is looked up
in the directories given with `-I`, in order. This lets files kept out
of tree reuse the in-tree boards, flavors and fragments:

```sh
qcom-ptool build -I <qcom-ptool>/platforms/flavors -o out/ -b my-board.yaml
```

## Output files

For each storage, in `<outdir>/<name>/<storage-id>/` (N is the number
of a LUN among those with partitions):

| File                               | Content                                                                  |
|------------------------------------|--------------------------------------------------------------------------|
| `rawprogramN.xml`                  | Firehose instructions that flash the GPT and the partition images        |
| `patchN.xml`                       | Firehose patches that fit the GPT to the real device size                |
| `gpt_mainN.bin`, `gpt_backupN.bin` | Primary and backup GPT                                                   |
| `gpt_bothN.bin`                    | Primary and backup GPT in one file                                       |
| `gpt_emptyN.bin`                   | A valid GPT with no partitions                                           |
| `rawprogramN_BLANK_GPT.xml`        | Writes the empty GPT                                                     |
| `rawprogramN_WIPE_PARTITIONS.xml`  | Zeroes the GPT and the start of every partition                          |
| `wipe_rawprogram_PHYN.xml`         | Zeroes the MBR and both GPTs of the LUN                                  |
| `zeros_*.bin`                      | Zero-filled images the wipe files write                                  |
| `contents.xml`                     | Written where `location` says, for configurations with contents metadata |
| `FvUpdate.xml`                     | Partitions a firmware update capsule can update, if any are marked       |

### Firmware update capsules

`FvUpdate.xml` is the input
[qcom-capsule-tool](https://github.com/qualcomm/cbsp-boot-utilities)
takes to build the payload of a UEFI firmware update capsule. `build`
writes it into the directory of every storage with partitions marked by
`capsule:`, which names the backup partition:

```yaml
- {name: tz_a, size: "4096KB", type-guid: "A053AA7F-40B8-4B1C-BA08-2F68AC71A4F4", filename: tz.mbn, capsule: {backup: tz_b}}
- {name: tz_b, size: "4096KB", type-guid: "C832EA16-8B0D-4398-A67B-EBB30EF98E7E", filename: tz.mbn}
```

The file has one `FwEntry` per marked partition: its image, the
partition and its backup, each by disk, name and type GUID. A marked
partition needs an image, and its backup must be another partition of
the same storage. On UFS the disk is the LUN the partition is flashed
to, numbered like the output files. On eMMC both partitions must be in
the user area, the first physical partition. When a marked partition is
on several LUNs, the one on the lowest LUN is listed.

Every entry has its `Operation` set to `IGNORE`: set it to `UPDATE` on
the partitions a capsule is to update. The `FlashType` follows the
storage type, eMMC or UFS; a SPI NOR is `NORUFS` when the configuration
also has a UFS storage, otherwise `NORNVME` with an NVMe storage. Other
storages cannot have marked partitions.
