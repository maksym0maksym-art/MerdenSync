#!/usr/bin/env python3
"""MerdenSDK Lite: portable build front-end for ESP32, not Espressif idf.py."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT / "sdk"
PROJECT = ROOT
VERSION = "0.1.1"
UPSTREAM = "2.0.17"
IDF = "4.4.7"
TOOLCHAIN = "esp-2021r2-patch5"
URL = "https://github.com/espressif/arduino-esp32/releases/download/2.0.17/esp32-2.0.17.zip"
SHA256 = "1f8658d4b18a8001ce782142ad08164af2991d70b83a147c3437a6ee30a9b225"
ARCHIVE_BYTES = 254658377
APP_SIZE = 0x3F0000
FLASH_SIZE = 0x400000
CONFIG = Path("dio_qspi/include/sdkconfig.h")
BOOT_ELF = Path("bin/bootloader_dio_40m.elf")
BOOT_BIN = Path("bin/bootloader_dio_40m.bin")
BOOT = BOOT_ELF
BOOT_CANDIDATES = (BOOT_ELF, BOOT_BIN)
CACHE = ROOT / f"esp32-{UPSTREAM}.zip"


class MerdenError(Exception):
    pass


def run(*args, capture=False):
    args = [str(a) for a in args]
    if not capture:
        print("+", subprocess.list2cmdline(args), flush=True)
    p = subprocess.run(args, check=False, text=True, capture_output=capture)
    if p.returncode:
        raise MerdenError(f"Command returned {p.returncode}: {args[0]}\n{(p.stderr or '').strip()}")
    return p.stdout if capture else ""


def compiler_bin(name):
    exe = "xtensa-esp32-elf-" + name
    if os.name == "nt":
        exe += ".exe"
    paths = []
    if os.environ.get("MERDEN_TOOLCHAIN"):
        p = Path(os.environ["MERDEN_TOOLCHAIN"])
        paths += [p / exe, p / "bin" / exe]
    if os.name == "nt":
        paths.append(Path("C:/ESP32/xtensa-esp32-elf/bin") / exe)
    paths += [ROOT.parent / "xtensa-esp32-elf" / "bin" / exe,
              Path("F:/ESP32/xtensa-esp32-elf/bin") / exe]
    found = next((p for p in paths if p.is_file()), None)
    if found:
        return found.resolve()
    p = shutil.which(exe)
    if p:
        return Path(p).resolve()
    raise MerdenError(f"Missing {exe}. Set MERDEN_TOOLCHAIN to the existing GCC bin folder.")


def check_compiler():
    version = run(compiler_bin("gcc"), "--version", capture=True)
    if "8.4.0" not in version:
        raise MerdenError("This SDK expects Xtensa GCC 8.4.0 (esp-2021r2-patch5).")
    if TOOLCHAIN not in version:
        print("WARNING: compiler patch version could not be confirmed.")
    compiler_bin("g++")
    return version.splitlines()[0]


def properties(path):
    out = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, val = line.split("=", 1)
            out[key.strip()] = val.strip()
    return out


def check_platform(props):
    if props.get("version") != UPSTREAM:
        raise MerdenError(f"Expected Arduino-ESP32 package version {UPSTREAM}; got {props.get('version')!r}.")


def config_enabled(path, name):
    return re.search(r"^\s*#define\s+" + re.escape(name) + r"\s+1\b",
                     path.read_text(encoding="utf-8", errors="replace"), re.M) is not None


def bootloader_path(sdk=SDK):
    for candidate in BOOT_CANDIDATES:
        path = sdk / candidate
        if path.is_file():
            return path
    raise MerdenError("Missing bootloader: " + " or ".join(str(x) for x in BOOT_CANDIDATES))


def validate_sdk(sdk=SDK):
    needed = ["platform.txt", CONFIG, "lib/libbt.a",
              "lib/libfreertos.a", "lib/libdriver.a", "lib/libnvs_flash.a",
              "ld/sections.ld", "ld/memory.ld"]
    missing = [str(p) for p in needed if not (sdk / p).is_file()]
    if missing:
        raise MerdenError("SDK not ready; missing: " + ", ".join(missing))
    bootloader_path(sdk)
    check_platform(properties(sdk / "platform.txt"))
    for macro in ("CONFIG_BT_ENABLED", "CONFIG_BT_CLASSIC_ENABLED",
                  "CONFIG_BT_BLUEDROID_ENABLED", "CONFIG_BT_SPP_ENABLED"):
        if not config_enabled(sdk / CONFIG, macro):
            raise MerdenError(f"SDK configuration missing {macro}; Bluetooth Classic SPP is required.")


def get_flags(sdk=SDK):
    props = properties(sdk / "platform.txt")
    check_platform(props)
    props.update({
        "compiler.sdk.path": sdk.as_posix(),
        "runtime.platform.path": sdk.as_posix(),
        "build.mcu": "esp32", "build.memory_type": "dio_qspi",
        "build.boot": "dio", "build.flash_mode": "dio",
        "build.psram_type": "qspi", "build.flash_freq": "40m",
        "build.optimization_flags": "-Os", "compiler.warning_flags": "",
    })

    def expand(value):
        def replace(found):
            key = found.group(1)
            if key not in props:
                raise MerdenError(f"Unknown upstream flag variable: {key}")
            return props[key]
        for _ in range(12):
            expanded = re.sub(r"\{([^{}]+)\}", replace, value)
            if expanded == value:
                return expanded
            value = expanded
        raise MerdenError("Recursive upstream flags.")

    def tokens(key):
        if key not in props:
            raise MerdenError(f"Missing upstream build property: {key}")
        return shlex.split(expand(props[key]), posix=True)

    pre = tokens("compiler.cpreprocessor.flags.esp32")
    # shlex removes literal quote delimiters, so restore these string macros.
    pre = [x for x in pre if not x.startswith(("-DIDF_VER=", "-DMBEDTLS_CONFIG_FILE="))]
    pre += ['-DIDF_VER="v4.4.7"', '-DMBEDTLS_CONFIG_FILE="mbedtls/esp_config.h"',
            "-I" + (sdk / CONFIG.parent).as_posix(), "-DESP_PLATFORM"]
    c = tokens("compiler.c.flags.esp32")
    cpp = tokens("compiler.cpp.flags.esp32")
    asm = tokens("compiler.S.flags.esp32")
    raw_link = tokens("compiler.c.elf.flags.esp32")
    # Only Arduino's forced setup()/loop() references are removed. The IDF
    # startup calls our extern "C" app_main() directly.
    link = []
    i = 0
    while i < len(raw_link):
        if raw_link[i] == "-u" and i + 1 < len(raw_link) and raw_link[i+1] in ("_Z5setupv", "_Z4loopv"):
            i += 2
            continue
        if raw_link[i] not in ("-u_Z5setupv", "-u_Z4loopv"):
            link.append(raw_link[i])
        i += 1
    libs = tokens("compiler.c.elf.libs.esp32")
    return pre, c, cpp, asm, link, libs


def sdk_subpath(name):
    parts = PurePosixPath(name).parts
    if ".." in parts or name.startswith("/") or "\\" in name or any(":" in p for p in parts):
        raise MerdenError("Unsafe ZIP path.")
    for i in range(len(parts)-2):
        if parts[i:i+3] == ("tools", "sdk", "esp32") and len(parts) > i+3:
            sub = parts[i+3:]
            # Retain only the classic ESP32 SDK and one no-PSRAM DIO build.
            if sub[0] in ("include", "lib", "ld", "dio_qspi", "flags"):
                return Path(*sub)
            if len(sub) == 2 and sub[0] == "bin" and sub[1] in {p.name for p in BOOT_CANDIDATES}:
                return Path(*sub)
            if sub[0].lower().startswith(("license", "notice")):
                return Path(*sub)
    if len(parts) <= 2 and parts[-1:] == ("platform.txt",):
        return Path("platform.txt")
    if len(parts) <= 2 and parts[-1].lower() in ("license", "license.txt", "copying", "notice"):
        return Path("upstream-" + parts[-1])
    return None


def extract_sdk(archive, dest):
    seen = set()
    with zipfile.ZipFile(archive) as z:
        selected = []
        for item in z.infolist():
            if item.is_dir():
                continue
            target = sdk_subpath(item.filename)
            if target is not None:
                selected.append((item, target))
        total = sum(i.file_size for i, _ in selected)
        print(f"Selected ESP32 SDK files: {total / 1048576:.1f} MiB before stripping")
        if shutil.disk_usage(dest.parent).free < total:
            raise MerdenError("Not enough disk space to extract the selected SDK files.")
        for item, target in selected:
            if target in seen:
                raise MerdenError(f"Duplicate SDK file in archive: {target}")
            seen.add(target)
            p = dest / target
            p.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, p.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def copy_sdk(source, dest):
    check_platform(properties(source / "platform.txt"))
    base = source / "tools" / "sdk" / "esp32"
    for name in ("include", "lib", "ld", "dio_qspi", "flags"):
        if (base / name).is_dir():
            shutil.copytree(base / name, dest / name)
    (dest / "bin").mkdir(parents=True)
    bootloader_path(base)
    for candidate in BOOT_CANDIDATES:
        if (base / candidate).is_file():
            shutil.copy2(base / candidate, dest / candidate)
    shutil.copy2(source / "platform.txt", dest / "platform.txt")
    for origin, prefix in ((source, "upstream-"), (base, "")):
        for p in list(origin.glob("LICENSE*")) + list(origin.glob("COPYING*")) + list(origin.glob("NOTICE*")):
            if p.is_file():
                shutil.copy2(p, dest / (prefix + p.name))


def local_sources():
    # Prefer a local cached archive from a previous installation.
    yield CACHE
    yield ROOT / ".merden-download.zip"
    appdata = os.environ.get("LOCALAPPDATA")
    if appdata:
        base = Path(appdata) / "Arduino15"
        yield base / "packages" / "esp32" / "hardware" / "esp32" / UPSTREAM
        yield base / "staging" / "packages" / f"esp32-{UPSTREAM}.zip"
    yield ROOT.parent / f"esp32-{UPSTREAM}.zip"


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            sha.update(block)
    return sha.hexdigest()


def download(path):
    print(f"Downloading official package: {ARCHIVE_BYTES / 1e6:.1f} MB to {path.parent}")
    if shutil.disk_usage(path.parent).free < ARCHIVE_BYTES:
        raise MerdenError("Not enough disk space for SDK archive.")
    req = urllib.request.Request(URL, headers={"User-Agent": f"MerdenSDK-Lite/{VERSION}"})
    received = 0
    with urllib.request.urlopen(req, timeout=90) as response, path.open("wb") as out:
        while True:
            chunk = response.read(1024*1024)
            if not chunk:
                break
            received += len(chunk)
            if received > ARCHIVE_BYTES:
                raise MerdenError("Download larger than the pinned release.")
            out.write(chunk)
            if received // (20*1024*1024) != (received-len(chunk)) // (20*1024*1024):
                print(f"  {received / 1e6:.1f} MB", flush=True)
    if received != ARCHIVE_BYTES:
        raise MerdenError("Incomplete SDK download.")


def size_of(path):
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def strip_debug(sdk):
    strip = compiler_bin("strip")
    ranlib = compiler_bin("ranlib")
    archives = sorted(sdk.rglob("*.a"))
    for index, archive in enumerate(archives, 1):
        temp = archive.with_suffix(".a.strip-tmp")
        try:
            shutil.copy2(archive, temp)
            run(strip, "--strip-debug", temp, capture=True)
            run(ranlib, temp, capture=True)
            temp.replace(archive)
        except (MerdenError, OSError):
            print(f"WARNING: keeping original archive {archive.name}; debug stripping failed.")
        finally:
            if temp.exists():
                temp.unlink()
        if index % 25 == 0:
            print(f"Stripped {index}/{len(archives)} archives.", flush=True)


def install(args):
    print("Compiler:", check_compiler())
    if SDK.exists():
        validate_sdk()
        print("SDK already installed. No files changed.")
        configure(PROJECT)
        return
    if args.source:
        source = Path(args.source).expanduser().resolve()
        if not source.exists():
            raise MerdenError(f"Source not found: {source}")
    else:
        source = next((p for p in local_sources() if p.exists()), None)
    temporary = ROOT / ".merden-sdk.tmp"
    partial = ROOT / ".merden-download.part"
    if temporary.exists() or partial.exists():
        raise MerdenError("Temporary files from a previous install exist; remove .merden-sdk.tmp / .merden-download.part manually if no install is running. Keep the verified ZIP archive.")
    if not source and not args.download:
        raise MerdenError("No local official package found. Use install --download (255 MB) or install --source PATH.")
    try:
        if not source:
            # A valid download is never deleted on SDK extraction/build errors.
            try:
                download(partial)
                if digest(partial) != SHA256:
                    raise MerdenError("SHA-256 mismatch: downloaded SDK archive is not the pinned release.")
                if CACHE.exists():
                    raise MerdenError(f"Cache appeared during download: {CACHE}. No file was overwritten.")
                partial.rename(CACHE)
                source = CACHE
                print(f"Verified archive retained for future retries: {CACHE}")
            finally:
                if partial.exists():
                    partial.unlink()
        temporary.mkdir()
        if source.is_dir():
            print(f"Importing installed ESP32 package: {source}")
            copy_sdk(source, temporary)
        else:
            print(f"Checking official archive: {source}")
            if digest(source) != SHA256:
                raise MerdenError("SHA-256 mismatch: not the pinned official esp32-2.0.17.zip.")
            extract_sdk(source, temporary)
        validate_sdk(temporary)
        get_flags(temporary)
        before = size_of(temporary)
        if not args.keep_debug:
            print("Removing debug sections from SDK archives (keeps executable code and symbols).")
            strip_debug(temporary)
        validate_sdk(temporary)
        after = size_of(temporary)
        temporary.rename(SDK)
        print(f"Installed SDK: {after / 1048576:.1f} MiB (before stripping {before / 1048576:.1f} MiB)")
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    configure(PROJECT)
    if CACHE.is_file():
        print(f"Cache retained: {CACHE}")
        print("After build and build --probe succeed, you can delete the ZIP to reclaim about 255 MB.")

def esptool_major():
    from importlib.metadata import version

    try:
        raw = version("esptool")
        major = int(raw.split(".")[0])
    except Exception as exc:
        raise MerdenError(
            f"Cannot determine esptool version: {exc}"
        )

    if major not in (4, 5):
        raise MerdenError(
            f"Unsupported esptool version: {raw}"
        )

    return major

def esptool_args(command, *args, port=None):
    major = esptool_major()
    if major == 4:
        command = command.replace("-", "_")
        args = tuple(a.replace("-", "_") if isinstance(a, str) and a.startswith("--") else a for a in args)
    cmd = [sys.executable, "-m", "esptool", "--chip", "esp32"]
    if port:
        cmd += ["--port", port, "--baud", "115200"]
    return [*cmd, command, *args]


def make_bootloader(sdk, output):
    source = bootloader_path(sdk)
    if source.suffix.lower() == ".elf":
        print(f"Converting bootloader ELF: {source.name}")
        run(*esptool_args("elf2image", "--flash-mode", "dio", "--flash-freq", "40m",
                         "--flash-size", "4MB", "--output", str(output), str(source)))
    else:
        shutil.copy2(source, output)
    if not output.is_file() or not 0 < output.stat().st_size <= 0x7000:
        raise MerdenError("Bootloader binary is missing or too large for the flash layout.")
    with output.open("rb") as f:
        if f.read(1) != b"\xe9":
            raise MerdenError("Invalid ESP32 bootloader image (incorrect magic byte).")


def rsp_arg(arg):
    return '"' + str(arg).replace("\\", "\\\\").replace('"', '\\"') + '"'


def execute_rsp(exe, args, response_file):
    response_file.write_text("\n".join(rsp_arg(x) for x in args) + "\n", encoding="utf-8")
    run(exe, "@" + str(response_file))


def project_sources(project):
    main = project / "main"
    if not main.is_dir():
        raise MerdenError(f"Missing main/ source folder: {project}")
    return sorted(p for p in main.rglob("*") if p.is_file() and p.suffix in (".c", ".cpp", ".cxx", ".cc", ".S"))


def project_inc(project):
    paths = [project / "main", project / "include"]
    return ["-I" + p.as_posix() for p in paths if p.is_dir()]


def configure(project):
    validate_sdk()
    pre, c, cpp, asm, _, _ = get_flags()
    inc = [x[2:] for x in pre + project_inc(project) if x.startswith("-I")]
    defines = [x[2:] for x in pre if x.startswith("-D")]
    conf = {
        "configurations": [{
            "name": "MerdenSDK Lite ESP32",
            "compilerPath": compiler_bin("g++").as_posix(),
            "includePath": list(dict.fromkeys(inc + [(project / "main").as_posix()+"/**"])),
            "defines": list(dict.fromkeys(defines)),
            "cStandard": "gnu99", "cppStandard": "gnu++11",
            "intelliSenseMode": "windows-gcc-x86" if os.name == "nt" else "linux-gcc-x86"
        }], "version": 4
    }
    folder = project / ".vscode"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "c_cpp_properties.json"
    if target.exists():
        original = json.loads(target.read_text(encoding="utf-8"))
        old = [x for x in original.get("configurations", []) if x.get("name") != "MerdenSDK Lite ESP32"]
        conf["configurations"] = old + conf["configurations"]
    target.write_text(json.dumps(conf, indent=2)+"\n", encoding="utf-8")
    print(f"VS Code: {target}")


def partitions():
    entries = [
        ("nvs", 1, 2, 0x9000, 0x6000),
        ("phy_init", 1, 1, 0xF000, 0x1000),
        ("factory", 0, 0, 0x10000, APP_SIZE),
    ]
    body = b""
    last = 0x9000
    for name, typ, subtype, address, size in entries:
        if address < last or address+size > FLASH_SIZE or address % 0x1000 or (typ == 0 and address % 0x10000):
            raise MerdenError("Invalid flash partition layout.")
        body += struct.pack("<HBBII16sI", 0x50AA, typ, subtype, address, size, name.encode(), 0)
        last = address + size
    md5 = b"\xeb\xeb" + b"\xff"*14 + hashlib.md5(body).digest()
    return (body + md5).ljust(0xC00, b"\xff")


def build(project, probe=False):
    check_compiler()
    validate_sdk()
    pre, c, cpp, asm, link, libs = get_flags()
    sources = [ROOT / "tools" / "examples" / "bt_probe.c"] if probe else project_sources(project)
    if not sources:
        raise MerdenError("No .c/.cpp/.cxx/.S source files in main/.")
    out = project / ("build-probe" if probe else "build")
    out.mkdir(parents=True, exist_ok=True)
    for name in ("firmware.bin", "firmware.elf", "partitions.bin", "bootloader.bin"):
        p = out / name
        if p.exists():
            p.unlink()  # No stale flashable artifact after a failed build.
    objects = []
    commands = []
    for index, source in enumerate(sources):
        obj = out / f"{index:04d}-{source.stem}.o"
        response = out / f"{index:04d}.rsp"
        is_cpp = source.suffix in (".cpp", ".cxx", ".cc")
        compiler = compiler_bin("g++" if is_cpp else "gcc")
        flags = asm if source.suffix == ".S" else cpp if is_cpp else c
        args = [*pre, *flags, *project_inc(project), "-Os", "-g0",
                "-c", source.as_posix(), "-o", obj.as_posix()]
        execute_rsp(compiler, args, response)
        objects.append(obj.as_posix())
        commands.append({"directory": str(project), "file": str(source),
                         "arguments": [str(compiler), *args]})
    elf = out / "firmware.elf"
    ldpaths = [
        "-L" + p.as_posix()
        for p in (
            SDK / "dio_qspi",
            SDK / "dio_qspi/lib",
            SDK / "dio_qspi/ld",
            SDK / "lib",
            SDK / "ld"
        )
        if p.is_dir()
    ]
    args = [*ldpaths, "-Wl,-Map=" + (out / "firmware.map").as_posix(),
            *link, "-Wl,--start-group", *objects, *libs, "-Wl,--end-group",
            "-Wl,-EL", "-o", elf.as_posix()]
    execute_rsp(compiler_bin("g++"), args, out / "link.rsp")
    run(compiler_bin("size"), elf)
    binfile = out / "firmware.bin"
    run(*esptool_args("elf2image", "--flash-mode", "dio", "--flash-freq", "40m",
                     "--flash-size", "4MB", "--output", str(binfile), str(elf)))
    if not binfile.is_file() or binfile.stat().st_size > APP_SIZE:
        raise MerdenError("Firmware is missing or too large for factory partition.")
    (out / "partitions.bin").write_bytes(partitions())
    make_bootloader(SDK, out / "bootloader.bin")
    if not probe:
        (out / "compile_commands.json").write_text(json.dumps(commands, indent=2), encoding="utf-8")
    print(f"Build complete: {binfile} ({binfile.stat().st_size} bytes). No flash was written.")


def flash(project, port, probe, yes):
    out = project / ("build-probe" if probe else "build")
    boot, table, firmware = [out / name for name in ("bootloader.bin", "partitions.bin", "firmware.bin")]
    if not all(p.is_file() for p in (boot, table, firmware)):
        raise MerdenError("No complete build. Build first.")
    def image_valid(path, max_size):
        if not 0 < path.stat().st_size <= max_size:
            return False
        with path.open("rb") as image:
            return image.read(1) == b"\xe9"
    if not image_valid(boot, 0x7000) or table.read_bytes() != partitions() or not image_valid(firmware, APP_SIZE):
        raise MerdenError("Invalid flash image or partition table.")
    print(f"WARNING: flashing {port} will overwrite bootloader, partition table and application. Existing firmware/data may be lost. Close the serial monitor first.")
    if not yes and input("Type FLASH to continue: ") != "FLASH":
        print("Cancelled.")
        return
    run(*esptool_args("write-flash", "--flash-mode", "dio", "--flash-freq", "40m",
                      "--flash-size", "4MB", "0x1000", str(boot), "0x8000", str(table),
                      "0x10000", str(firmware), port=port))


def doctor():
    print(f"MerdenSDK Lite {VERSION}, target ESP32, prebuilt ESP-IDF {IDF}")
    print("Python:", sys.version.split()[0])
    failures = []
    for label, action in (
        ("GCC", check_compiler),
        ("G++", lambda: str(compiler_bin("g++"))),
        ("esptool", lambda: f"{esptool_major()}.x"),
        ("pyserial", lambda: "present" if importlib.util.find_spec("serial") else (_ for _ in ()).throw(MerdenError("Not installed"))),
        ("SDK", lambda: (validate_sdk(), get_flags(), f"{size_of(SDK)/1048576:.1f} MiB; BT Classic / SPP configured")[-1]),
    ):
        try:
            print(f"[OK] {label}: {action()}")
        except (MerdenError, OSError) as exc:
            print(f"[FAIL] {label}: {exc}")
            failures.append(label)
    if failures:
        raise MerdenError("Resolve failed checks before compiling.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=f"MerdenSDK Lite {VERSION} (prebuilt ESP-IDF {IDF}; not official idf.py)")
    sub = p.add_subparsers(dest="cmd", required=True)
    ins = sub.add_parser("install", help="Import a local official SDK package")
    ins.add_argument("--source", help="Path to official 2.0.17 board package ZIP or extracted directory")
    ins.add_argument("--download", action="store_true", help="Allow 255 MB official download if no local copy is found")
    ins.add_argument("--keep-debug", action="store_true", help="Keep debug sections in SDK archives")
    sub.add_parser("doctor", help="Check existing tools and SDK")
    for name in ("configure", "build", "flash", "clean"):
        q = sub.add_parser(name)
        q.add_argument("--project", type=Path, default=PROJECT)
        if name in ("build", "flash"):
            q.add_argument("--probe", action="store_true", help="Use Bluetooth API smoke test instead of your application")
        if name == "flash":
            q.add_argument("--port", default="COM6")
            q.add_argument("--yes", action="store_true", help="Skip the explicit confirmation prompt")
    q = sub.add_parser("monitor")
    q.add_argument("--port", default="COM6")
    args = p.parse_args()
    if args.cmd == "install":
        install(args)
    elif args.cmd == "doctor":
        doctor()
    elif args.cmd == "monitor":
        run(sys.executable, "-m", "serial.tools.miniterm", args.port, "115200", "--dtr", "0", "--rts", "0")
    else:
        project = args.project.expanduser().resolve()
        if args.cmd == "configure":
            configure(project)
        elif args.cmd == "build":
            build(project, args.probe)
        elif args.cmd == "flash":
            flash(project, args.port, args.probe, args.yes)
        elif args.cmd == "clean":
            if not (project / "main").is_dir():
                raise MerdenError("Not a Merden project (main/ missing).")
            # Delete only known generated files; preserve unrelated files.
            for folder in ("build", "build-probe"):
                d = project / folder
                if d.is_dir():
                    for file in d.iterdir():
                        if file.is_file() and (re.fullmatch(r"\d{4}(?:-.+\.(?:o|d)|\.rsp)", file.name)
                                                or file.name in ("firmware.elf", "firmware.bin", "firmware.map", "bootloader.bin", "partitions.bin", "link.rsp", "compile_commands.json")):
                            file.unlink()
            print("Generated files removed.")


if __name__ == "__main__":
    try:
        main()
    except (MerdenError, OSError, ValueError, zipfile.BadZipFile) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        sys.exit(130)
