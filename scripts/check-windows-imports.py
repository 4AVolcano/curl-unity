"""Check the linked DLL against the Windows 7 loader and system exports."""

import argparse
import hashlib
import subprocess
from pathlib import Path

import pefile


# YY-Thunks records exports as ordinal=name for each system DLL, by OS and CPU.
REFERENCE = (
    "https://raw.githubusercontent.com/Chuyu-Team/YY-Thunks/"
    "34cef89dbe0609cc9e15f61c22f3e1981a6db279/src/YY.Depends.Analyzer/Config"
)
SHA256 = {
    "x86": "0054716b398abeeeaf3a438a96c452d5a345f2f0fb96cac2af495cf753788c9a",
    "x64": "f0d766c8451e1199328f902bf96bc94250bc6b042ae5556b5ddbce6685cc1fd5",
}


def win7_exports(arch):
    url = f"{REFERENCE}/{arch}/6.1.7600.txt"
    data = subprocess.check_output(["curl", "-fsSL", "--retry", "3", "--max-time", "60", url])
    if hashlib.sha256(data).hexdigest() != SHA256[arch]:
        raise SystemExit("Windows 7 export list checksum mismatch")
    exports = set()
    for line in data.splitlines():
        if line.startswith(b"["):
            dll = line[1:-1].lower()
        elif b"=" in line:
            exports.add((dll, line.split(b"=", 1)[1]))
    return exports


def check(pe, arch):
    machine = {"x86": "IMAGE_FILE_MACHINE_I386", "x64": "IMAGE_FILE_MACHINE_AMD64"}
    if pe.FILE_HEADER.Machine != pefile.MACHINE_TYPE[machine[arch]]:
        raise SystemExit(f"Expected {arch} DLL")
    header = pe.OPTIONAL_HEADER
    linker = (header.MajorLinkerVersion, header.MinorLinkerVersion)
    os_version = (header.MajorOperatingSystemVersion, header.MinorOperatingSystemVersion)
    subsystem = (header.MajorSubsystemVersion, header.MinorSubsystemVersion)
    print(f"Linker {linker}, OS {os_version}, subsystem {subsystem}")
    if linker != (14, 44) or max(os_version, subsystem) > (6, 1):
        raise SystemExit("Unexpected linker or minimum Windows version")

    exports = win7_exports(arch)
    imports = list(pe.DIRECTORY_ENTRY_IMPORT)
    imports.extend(getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", []))
    missing = []
    for module in imports:
        for symbol in module.imports:
            # Ordinal-only imports need separate review across Windows versions.
            if (module.dll.lower(), symbol.name) not in exports:
                name = symbol.name.decode() if symbol.name else f"#{symbol.ordinal}"
                missing.append(f"{module.dll.decode()}!{name}")
    if missing:
        raise SystemExit("Unverified Windows 7 imports: " + ", ".join(missing))
    print(f"Verified {sum(len(m.imports) for m in imports)} Windows 7 imports ({arch})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arch", choices=SHA256)
    parser.add_argument("dll", type=Path)
    args = parser.parse_args()
    with pefile.PE(str(args.dll)) as image:
        check(image, args.arch)
