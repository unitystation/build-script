import hashlib
import struct

from pathlib import Path

IGNORED_DIRECTORIES = {"_CodeSignature"}
FAT_MACH_O_MAGIC = b"\xca\xfe\xba\xbe"
MACH_O_HEADER_SIZES = {b"\xcf\xfa\xed\xfe": 32, b"\xce\xfa\xed\xfe": 28}
FAT_ARCH_SIZE = 20
MAX_FAT_ARCHITECTURES = 32
LC_CODE_SIGNATURE = 0x1D


def build_manifest(root: Path) -> dict[str, str]:
    manifest = {}
    for file in sorted(root.rglob("*")):
        if not file.is_file():
            continue
        relative = file.relative_to(root)
        if IGNORED_DIRECTORIES.intersection(relative.parts):
            continue
        manifest[relative.as_posix()] = hash_without_code_signature(file.read_bytes())
    return manifest


def hash_without_code_signature(data: bytes) -> str:
    digest = hashlib.sha256()
    position = 0
    for start, end in find_code_signature_ranges(data):
        digest.update(data[position:start])
        position = end
    digest.update(data[position:])
    return digest.hexdigest()


def find_code_signature_ranges(data: bytes) -> list[tuple[int, int]]:
    if data[:4] != FAT_MACH_O_MAGIC:
        return find_slice_code_signature_range(data, 0)

    architecture_count = struct.unpack_from(">I", data, 4)[0]
    if architecture_count > MAX_FAT_ARCHITECTURES:
        return []

    ranges = []
    for index in range(architecture_count):
        slice_start = struct.unpack_from(">I", data, 8 + index * FAT_ARCH_SIZE + 8)[0]
        ranges.extend(find_slice_code_signature_range(data, slice_start))
    return sorted(ranges)


def find_slice_code_signature_range(data: bytes, slice_start: int) -> list[tuple[int, int]]:
    header_size = MACH_O_HEADER_SIZES.get(data[slice_start : slice_start + 4])
    if header_size is None:
        return []

    command_count = struct.unpack_from("<I", data, slice_start + 16)[0]
    position = slice_start + header_size
    for _ in range(command_count):
        command, command_size = struct.unpack_from("<II", data, position)
        if command == LC_CODE_SIGNATURE:
            data_offset, data_size = struct.unpack_from("<II", data, position + 8)
            start = slice_start + data_offset
            return [(start, start + data_size)]
        position += command_size
    return []
