# qcom-ptool

qcom-ptool generates the GPT partition tables and flashing artifacts
(rawprogram/patch XML, GPT images, contents.xml, FvUpdate.xml) for Qualcomm
SoCs from the YAML board, flavor and platform descriptions under
`platforms/`. It is used by
[meta-qcom](https://github.com/qualcomm-linux/meta-qcom) (Yocto) and
[qcom-deb-images](https://github.com/qualcomm-linux/qcom-deb-images)
(Debian). The partition GUIDs, names and size budgets support these boot
flows:

- (preferred) "edk2/UEFI": PBL => XBL => edk2/UEFI => high-level OS (Linux)
- (legacy) "U-Boot/UEFI": PBL => XBL => ABL => U-Boot/UEFI => high-level OS (Linux)

# Installation

```sh
pip install .
```

This installs the `qcom-ptool` command:

```sh
qcom-ptool build          [-I dir]... [-o out/] platforms/<platform>.yaml
qcom-ptool build          [-I dir]... [-o out/] -b <board.yaml> [-f <flavor.yaml>]
qcom-ptool show           [-I dir]... [-o out/] platforms/<platform>.yaml
qcom-ptool gen_udev_rules platforms/ [-o 55-qcom-raw-partitions-noblkid.rules]
```

`build` writes the GPT and flashing artifacts of every storage a
configuration flashes, plus its `contents.xml`, and an `FvUpdate.xml`
for partitions marked as updatable by a capsule, see
[Firmware update capsules](docs/format.md#firmware-update-capsules).
`-m name=file,...` overrides the image file of the named partitions,
`--build-id` records a build id in `contents.xml`, and `-v` prints the
partition table of every storage. `show` takes the same arguments and
prints the resolved configurations as YAML, or with `-o` the
directories and files `build -o` would write. `qcom-ptool <subcommand> -h`
lists the options of a subcommand.

## Boards, flavors and platforms

Partition layouts are described by three kinds of YAML file under
`platforms/`:

- **boards** (`platforms/boards/`) describe hardware: the storage devices
  of a board, with their type and geometry.
- **flavors** (`platforms/flavors/`) are board-agnostic partition layouts,
  keyed by storage type and composed from shared partition sets.
- **platforms** (`platforms/<platform>.yaml`) list the flashable
  configurations of a board, one flavor each:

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

`make all` builds every configuration into
`platforms/out/<name>/<storage-id>/`, where the name defaults to the
platform file's. `qcom-ptool show` prints the fully resolved
configurations.

[docs/format.md](docs/format.md) describes the format in full: every
key, how layouts are composed, the `contents.xml` metadata, boards kept
out of tree, and the generated files.

## udev rules

The generator scans the given layouts: platform files, self-contained
boards, or a directory such as `platforms/`, whose `*.yaml` files are all
scanned. It skips known filesystem
partition names and emits exact `PARTNAME` rules for the others. Unknown names
retain normal blkid probing. Matched partitions are marked with
`QCOM_RAW_PARTITION=1` so later udev rules can reuse the generated
classification. The rules use
`UDEV_DISABLE_PERSISTENT_STORAGE_BLKID_FLAG` on systemd v252 and newer.

# Development

## Dependencies

The tool needs Python 3.10+ with `PyYAML` and `jsonschema`, which
`pip install .` pulls in.

Development needs only [uv](https://docs.astral.sh/uv/): the development
tools (`ruff`, `mypy`, `pymarkdown`, `pytest`) are pinned in `uv.lock` and
fetched on first use. Without uv on `PATH`, `make` installs it with pip
into `.uv/` in the checkout.

## Makefile targets

| Target             | Description                                                |
|--------------------|------------------------------------------------------------|
| `all`              | Generate partition XML, GPT binaries and contents.xml      |
| `lint`             | Run ruff and mypy on the package, pymarkdown on the docs   |
| `unit-test`        | Run the pytest suite under `tests/unit/`                   |
| `integration`      | Build all platforms and verify generated files are present |
| `check-dev`        | qcom-ptool development checks: `lint` and `unit-test`      |
| `check-partitions` | Partition table checks: `integration`                      |
| `check`            | Run `check-dev` and `check-partitions`                     |
| `clean`            | Remove the generated files under platforms/out/            |

The Makefile runs everything through `uv run` from this checkout, so no
installation step is needed. Pass `RUN=` to use the development tools from
`PATH` instead, and `OUT=<dir>` to write the generated files elsewhere.

The Makefile needs GNU make and a POSIX shell with GNU `sha256sum`.
Linux distributions provide them; on macOS install them with
`brew install make coreutils` and put their `gnubin` directories on
`PATH`; on Windows run `make` from an [MSYS2](https://www.msys2.org/)
shell. CI builds and checks every platform on all three.

Without make, call the tools through uv directly:

```sh
uv run pytest
uv run --no-dev qcom-ptool build platforms/<platform>.yaml
```

## Code contributions

See [CONTRIBUTING.md file](CONTRIBUTING.md) for instructions on how to send
code contributions to this project. You can also [report an issue on
GitHub](../../issues).

# Maintainer(s)

See [CODEOWNERS](.github/CODEOWNERS).

# License

This project is licensed under the [BSD-3-clause
License](https://spdx.org/licenses/BSD-3-Clause.html). See
[LICENSE](LICENSE) for the full license text.
