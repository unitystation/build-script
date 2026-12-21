import struct

from logging import getLogger
from pathlib import Path

import dnfile

from dnfile.mdtable import MethodDefRow
from dnfile.stream import MetaDataTables

from usautobuild.exceptions import GoodFilesError

log = getLogger("usautobuild")

STOCK_BINDING_FLAGS = 60
PATCHED_BINDING_FLAGS = 52
MEMBER_REF_TABLE = 0x0A
GET_METHOD_CALL_PREFIX = bytes([0x02, 0x03, 0x1F, STOCK_BINDING_FLAGS, 0x14, 0x04, 0x14, 0x6F])
BINDING_FLAGS_POSITION = 3


def patch_unity_event_static_binding(core_module: Path) -> None:
    data = bytearray(core_module.read_bytes())
    pe = dnfile.dnPE(data=bytes(data))
    tables = get_metadata_tables(pe, core_module)
    offsets = find_binding_flags_offsets(pe, tables, data)
    pe.close()

    if len(offsets) != 1:
        raise GoodFilesError(
            f"Expected one GetMethod call with BindingFlags {STOCK_BINDING_FLAGS} in "
            f"UnityEventBase.GetValidMethodInfo of {core_module}, found {len(offsets)}"
        )

    data[offsets[0]] = PATCHED_BINDING_FLAGS
    core_module.write_bytes(data)
    log.info("Removed BindingFlags.Static from UnityEvent method lookup in %s", core_module)


def get_metadata_tables(pe: dnfile.dnPE, core_module: Path) -> MetaDataTables:
    if pe.net is None or pe.net.mdtables is None:
        raise GoodFilesError(f"{core_module} is not a .NET assembly")
    return pe.net.mdtables


def find_binding_flags_offsets(pe: dnfile.dnPE, tables: MetaDataTables, data: bytearray) -> list[int]:
    offsets = []
    for method in get_valid_method_info_overloads(tables):
        body_start, body_end = get_method_body_range(pe, data, method.Rva)
        position = data.find(GET_METHOD_CALL_PREFIX, body_start, body_end)
        while position != -1:
            token_start = position + len(GET_METHOD_CALL_PREFIX)
            if is_type_get_method(tables, data[token_start : token_start + 4]):
                offsets.append(position + BINDING_FLAGS_POSITION)
            position = data.find(GET_METHOD_CALL_PREFIX, position + 1, body_end)
    return offsets


def get_valid_method_info_overloads(tables: MetaDataTables) -> list[MethodDefRow]:
    overloads: list[MethodDefRow] = []
    if tables.TypeDef is None:
        return overloads

    for type_row in tables.TypeDef.rows:
        if str(type_row.TypeNamespace) != "UnityEngine.Events" or str(type_row.TypeName) != "UnityEventBase":
            continue
        for method in type_row.MethodList:
            method_row = method.row
            if method_row is None:
                continue
            if str(method_row.Name) == "GetValidMethodInfo" and method_row.Rva:
                overloads.append(method_row)
    return overloads


def get_method_body_range(pe: dnfile.dnPE, data: bytearray, rva: int) -> tuple[int, int]:
    header_start = pe.get_offset_from_rva(rva)
    first_byte = data[header_start]
    is_tiny_header = first_byte & 0x3 == 0x2
    if is_tiny_header:
        code_size = first_byte >> 2
        return header_start + 1, header_start + 1 + code_size

    flags_and_size = struct.unpack_from("<H", data, header_start)[0]
    header_size = (flags_and_size >> 12) * 4
    code_size = struct.unpack_from("<I", data, header_start + 4)[0]
    return header_start + header_size, header_start + header_size + code_size


def is_type_get_method(tables: MetaDataTables, token_bytes: bytearray) -> bool:
    token = struct.unpack("<I", bytes(token_bytes))[0]
    if token >> 24 != MEMBER_REF_TABLE or tables.MemberRef is None:
        return False

    member_refs = tables.MemberRef.rows
    row_index = token & 0xFFFFFF
    if row_index == 0 or row_index > len(member_refs):
        return False

    member_ref = member_refs[row_index - 1]
    parent = member_ref.Class.row
    if str(member_ref.Name) != "GetMethod" or parent is None:
        return False
    return str(getattr(parent, "TypeNamespace", "")) == "System" and str(getattr(parent, "TypeName", "")) == "Type"
