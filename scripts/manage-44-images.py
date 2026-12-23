#!/usr/bin/env python3
"""Build, inspect and snapshot Hi3798MV200 Linux 4.4 system images."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


SDK = Path(__file__).resolve().parents[1]
DEBIAN_FILES = (
    "fastboot.bin", "bootargs.bin", "baseparam.img", "pq_param.bin",
    "logo.img", "hi_kernel.bin", "deviceinfo.img", "rootfs_debian_512M.ext4",
    "emmc_partitions.xml", "emmc_bootargs.txt", "adaptation.json",
    "verification.txt", "README.md",
)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_list(directory, manifest):
    if not manifest.is_file():
        raise RuntimeError(f"missing checksum list: {manifest}")
    subprocess.run(["sha256sum", "-c", str(manifest)], cwd=directory, check=True)


def release_files(target, work_root):
    if target == "debian":
        return [(work_root / "artifacts/debian" / name, name) for name in DEBIAN_FILES]
    artifacts = work_root / "artifacts"
    flash = sorted((artifacts / "flash").glob("*-p8-rootfs.img"))
    usb = sorted((artifacts / "usb-boot").glob("*-p8-usb-usb.img"))
    if len(flash) != 1 or len(usb) != 1:
        raise RuntimeError("expected exactly one MV200 p8 flash image and USB image")
    paths = [(flash[0], f"flash/{flash[0].name}"),
             (flash[0].with_name(flash[0].name + ".sha256"), f"flash/{flash[0].name}.sha256"),
             (artifacts / "flash/FLASH-INSTRUCTIONS.txt", "flash/FLASH-INSTRUCTIONS.txt"),
             (usb[0], f"usb-boot/{usb[0].name}"),
             (artifacts / "usb-boot/README.txt", "usb-boot/README.txt"),
             (artifacts / "usb-boot/fastboot.bin", "usb-boot/fastboot.bin"),
             (artifacts / "usb-boot/bootargs.bin", "usb-boot/bootargs.bin")]
    release_archives = sorted((artifacts / "releases").glob("histb-emuelec-*.tar.gz"))
    if len(release_archives) != 1:
        raise RuntimeError("expected exactly one EmuELEC release archive")
    archive = release_archives[0]
    paths.extend(((archive, f"release/{archive.name}"),
                  (archive.with_name(archive.name + ".sha256"), f"release/{archive.name}.sha256")))
    return paths


def verify(target, work_root, debian_repo):
    files = release_files(target, work_root)
    for source, _ in files:
        if not source.is_file():
            raise RuntimeError(f"missing file: {source}")
    if target == "debian":
        debian = work_root / "artifacts/debian"
        manifest = json.loads((debian / "adaptation.json").read_text())
        expected = manifest["source_image_sha256"]
        source_image = Path(manifest["source_image"]) if "source_image" in manifest else None
        if source_image and source_image.is_file() and sha256(source_image) != expected:
            raise RuntimeError("Debian source image SHA256 mismatch: " + str(source_image))
        if source_image is None or not source_image.is_file():
            print("Source image unavailable; verifying the packaged artifacts and recorded source hash")
        if expected not in (debian / "verification.txt").read_text():
            raise RuntimeError("Debian build does not identify its source image")
        for name, expected_digest in manifest["artifacts"].items():
            if Path(name).name != name or sha256(debian / name) != expected_digest:
                raise RuntimeError(f"Debian artifact SHA256 mismatch: {name}")
        if (debian / "SHA256SUMS").is_file():
            check_list(debian, debian / "SHA256SUMS")
    else:
        artifacts = work_root / "artifacts"
        flash = next(path for path, name in files if name.startswith("flash/") and name.endswith(".img"))
        check_list(flash.parent, flash.with_name(flash.name + ".sha256"))
        check_list(artifacts / "tf-card", artifacts / "tf-card/MANIFEST.sha256")
        archive = next(path for path, name in files if name.startswith("release/") and name.endswith(".tar.gz"))
        check_list(archive.parent, archive.with_name(archive.name + ".sha256"))
        usb = next(path for path, name in files if name.startswith("usb-boot/") and name.endswith(".img"))
        usb_expected = (artifacts / "usb-boot" / (usb.name.removesuffix(".img") + ".sha256")).read_text().split()[0]
        if sha256(usb) != usb_expected:
            raise RuntimeError("USB image SHA256 mismatch")
    print(f"{target} 4.4: verified {len(files)} release files")
    return files


def build(target, work_root, repo, debian_repo, from_base=False):
    env = os.environ.copy()
    env.update(HISTB_TARGET="mv200", HISTB_WORK_ROOT=str(work_root), HISTB_SDK_ROOT=str(SDK))
    if target == "debian":
        command = ["bash", str(debian_repo / "build.sh")]
        if from_base:
            command.append("--from-base")
        subprocess.run(command, cwd=debian_repo, env=env, check=True)
    else:
        if not (repo / "build-flash-image.sh").is_file():
            raise RuntimeError(f"missing EmuELEC project: {repo}")
        subprocess.run([str(repo / "build-flash-image.sh")], cwd=repo, env=env, check=True)
    verify(target, work_root, debian_repo)


def snapshot(target, work_root, name, debian_repo):
    if not name or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for char in name):
        raise RuntimeError("snapshot name may contain only letters, numbers, dot, underscore and hyphen")
    files = verify(target, work_root, debian_repo)
    release_root = work_root / "releases/hi3798mv200" / f"{target}-4.4"
    release_root.mkdir(parents=True, exist_ok=True)
    destination = release_root / name
    if destination.exists():
        raise RuntimeError(f"snapshot already exists: {destination}")
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=release_root) as temporary:
        staging = Path(temporary)
        for source, relative in files:
            copy = staging / relative
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, copy)
        if target == "emuelec":
            shutil.copytree(work_root / "artifacts/tf-card", staging / "tf-card")
        (staging / "SOURCE.txt").write_text(
            f"target={target}-4.4\nboard=Hi3798MV200\n"
            f"source_sdk={SDK}\nsource_work_root={work_root}\n"
            + (f"source_debian_project={debian_repo}\n" if target == "debian" else "")
            +
            f"scope={'complete Debian HiTool set' if target == 'debian' else 'EmuELEC p8 only plus USB and application bundle'}\n"
        )
        lines = []
        for path in sorted(staging.rglob("*")):
            if path.is_file():
                lines.append(f"{sha256(path)}  {path.relative_to(staging)}\n")
        (staging / "SHA256SUMS").write_text("".join(lines))
        staging.rename(destination)
    print(f"snapshot: {destination}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "verify", "build", "snapshot"))
    parser.add_argument("target", choices=("debian", "emuelec"))
    parser.add_argument("--work-root", type=Path, default=Path(os.environ.get("HISTB_WORK_ROOT", SDK.parent)))
    parser.add_argument("--emuelec-repo", type=Path, default=SDK.parent / "emuelec-for-hi3798")
    parser.add_argument("--debian-repo", type=Path,
                        default=Path(os.environ.get("HISTB_DEBIAN_ROOT", SDK.parent / "debian-for-hi3798")))
    parser.add_argument("--name", help="immutable snapshot version name")
    parser.add_argument("--from-base", action="store_true", help="build Debian from the generated debootstrap image")
    args = parser.parse_args()
    if args.from_base and (args.command != "build" or args.target != "debian"):
        parser.error("--from-base requires build debian")
    work_root = args.work_root.resolve()
    try:
        if args.command == "status":
            for source, _ in release_files(args.target, work_root):
                print(f"{'OK' if source.is_file() else 'MISSING'} {source}")
        elif args.command == "verify":
            verify(args.target, work_root, args.debian_repo.resolve())
        elif args.command == "build":
            build(args.target, work_root, args.emuelec_repo.resolve(), args.debian_repo.resolve(), args.from_base)
        else:
            if not args.name:
                parser.error("snapshot requires --name")
            snapshot(args.target, work_root, args.name, args.debian_repo.resolve())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"error: {error}\n")


if __name__ == "__main__":
    main()
