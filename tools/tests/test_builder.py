import hashlib
import importlib.util
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("merden", ROOT / "merden.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def fake_platform(root):
    root.mkdir(parents=True, exist_ok=True)
    content = {
        "version": "2.0.17",
        "compiler.cpreprocessor.flags.esp32": ' '.join(
            ['"-I{compiler.sdk.path}/include/x'+str(i)+'"' for i in range(35)] +
            ['"-I{compiler.sdk.path}/{build.memory_type}/include"',
             '-DIDF_VER="v4.4.7"', '-DMBEDTLS_CONFIG_FILE="mbedtls/esp_config.h"']),
        "compiler.c.flags.esp32": "-mlongcalls -std=gnu99 -c",
        "compiler.cpp.flags.esp32": "-mlongcalls -std=gnu++11 -c",
        "compiler.S.flags.esp32": "-mlongcalls -x assembler-with-cpp -c",
        "compiler.c.elf.flags.esp32": "-T sections.ld -u _Z5setupv -u _Z4loopv -u app_main -Wl,--gc-sections",
        "compiler.c.elf.libs.esp32": "-lbt -lfreertos -lc",
    }
    (root / "platform.txt").write_text("".join(f"{k}={v}\n" for k, v in content.items()))
    for name in [m.BOOT, "lib/libbt.a", "lib/libfreertos.a", "lib/libdriver.a",
                 "lib/libnvs_flash.a", "ld/sections.ld", "ld/memory.ld"]:
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"fixture")
    config = root / m.CONFIG
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("".join("#define "+macro+" 1\n" for macro in (
        "CONFIG_BT_ENABLED", "CONFIG_BT_CLASSIC_ENABLED", "CONFIG_BT_BLUEDROID_ENABLED", "CONFIG_BT_SPP_ENABLED")))


class BuilderTest(unittest.TestCase):
    def test_properties_and_flags(self):
        with tempfile.TemporaryDirectory(prefix="Merden test ") as d:
            sdk = Path(d)
            fake_platform(sdk)
            m.validate_sdk(sdk)
            pre, c, cpp, asm, link, libs = m.get_flags(sdk)
            self.assertEqual(sum(v.startswith("-I") for v in pre), 37)
            self.assertIn("-I"+sdk.as_posix()+"/include/x34", pre)
            self.assertIn('-DIDF_VER="v4.4.7"', pre)
            self.assertNotIn("_Z5setupv", link)
            self.assertNotIn("_Z4loopv", link)
            self.assertIn("app_main", link)
            self.assertIn("-lbt", libs)
            self.assertIn("-std=gnu++11", cpp)
            self.assertIn("-std=gnu99", c)

    def test_zip_extracts_only_classic_esp32(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archive = d / "p.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("esp32-2.0.17/platform.txt", "version=2.0.17")
                z.writestr("esp32-2.0.17/tools/sdk/esp32/lib/libbt.a", "yes")
                z.writestr("esp32-2.0.17/tools/sdk/esp32/dio_qspi/include/sdkconfig.h", "yes")
                z.writestr("esp32-2.0.17/tools/sdk/esp32/bin/bootloader_dio_40m.bin", "yes")
                z.writestr("esp32-2.0.17/tools/sdk/esp32s3/lib/libbt.a", "no")
                z.writestr("esp32-2.0.17/tools/sdk/esp32/qio_qspi/include/sdkconfig.h", "no")
                z.writestr("esp32-2.0.17/cores/esp32/main.cpp", "no")
            out = d / "sdk"
            m.extract_sdk(archive, out)
            self.assertEqual(sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()),
                             ["bin/bootloader_dio_40m.bin", "dio_qspi/include/sdkconfig.h", "lib/libbt.a", "platform.txt"])

    def test_unsafe_path(self):
        for name in ("../../platform.txt", "C:/platform.txt", "/platform.txt", "x\\platform.txt"):
            with self.assertRaises(m.MerdenError):
                m.sdk_subpath(name)

    def test_partitions(self):
        data = m.partitions()
        self.assertEqual(len(data), 0xC00)
        rows = [struct.unpack("<HBBII16sI", data[i:i+32]) for i in range(0, 96, 32)]
        self.assertEqual(rows[0][3:5], (0x9000, 0x6000))
        self.assertEqual(rows[2][3:5], (0x10000, 0x3F0000))
        self.assertEqual(data[96:112], b"\xeb\xeb"+b"\xff"*14)
        self.assertEqual(data[112:128], hashlib.md5(data[:96]).digest())
        self.assertEqual(data[128:], b"\xff"*(0xC00-128))

    def test_sources(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "main/kernel").mkdir(parents=True)
            for filename in ("main.cxx", "kernel/shell.cpp", "kernel/shell.h", "hello.ino"):
                (root / "main" / filename).write_text("")
            self.assertEqual([p.name for p in m.project_sources(root)], ["shell.cpp", "main.cxx"])

    def test_version_cli(self):
        out = subprocess.check_output(["python", str(ROOT/"merden.py"), "--version"], text=True)
        self.assertIn(f"MerdenSDK Lite {m.VERSION}", out)


if __name__ == "__main__":
    unittest.main()
