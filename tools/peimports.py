"""最小 PE 导入表解析：列出 DLL 依赖及其导入函数在本机哪个文件里能找到。"""
import ctypes
import os
import struct
import sys

try:
    ctypes.WinDLL("kernel32", use_last_error=True)
except OSError:
    pass
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.GetModuleFileNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint]
k32.GetProcAddress.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
k32.GetProcAddress.restype = ctypes.c_void_p
k32.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint]
k32.LoadLibraryExW.restype = ctypes.c_void_p


def module_path(h) -> str:
    buf = ctypes.create_unicode_buffer(1024)
    k32.GetModuleFileNameW(h, buf, 1024)
    return buf.value


def parse_imports(path: str):
    data = open(path, "rb").read()
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    assert data[e_lfanew:e_lfanew + 4] == b"PE\0\0"
    n_sections = struct.unpack_from("<H", data, e_lfanew + 6)[0]
    opt_off = e_lfanew + 24
    magic = struct.unpack_from("<H", data, opt_off)[0]
    pe32plus = magic == 0x20B
    dd_off = opt_off + (112 if pe32plus else 96)
    import_rva, import_size = struct.unpack_from("<II", data, dd_off + 8)  # index 1 = imports
    # section table
    sec_off = opt_off + struct.unpack_from("<H", data, e_lfanew + 20)[0]
    sections = []
    for i in range(n_sections):
        s = sec_off + i * 40
        vsize, vaddr, rsize, raddr = struct.unpack_from("<IIII", data, s + 8)
        sections.append((vaddr, max(vsize, rsize), raddr))
    def rva2off(rva):
        for vaddr, size, raddr in sections:
            if vaddr <= rva < vaddr + size:
                return raddr + (rva - vaddr)
        raise ValueError(hex(rva))
    imports = {}
    off = rva2off(import_rva)
    while True:
        ilt, ts, fwd, name_rva, iat = struct.unpack_from("<IIIII", data, off)
        if name_rva == 0:
            break
        name_off = rva2off(name_rva)
        dll = data[name_off:data.index(b"\0", name_off)].decode()
        thunk = rva2off(ilt or iat)
        funcs = []
        step, fmt = (8, "<Q") if pe32plus else (4, "<I")
        while True:
            v = struct.unpack_from(fmt, data, thunk)[0]
            if v == 0:
                break
            if v >> (63 if pe32plus else 31):
                funcs.append(f"#ord{v & 0xFFFF}")
            else:
                fo = rva2off(v & 0x7FFFFFFF)
                funcs.append(data[fo + 2:data.index(b"\0", fo + 2)].decode())
            thunk += step
        imports[dll] = funcs
        off += 20
    return imports


def main(path: str) -> None:
    imports = parse_imports(path)
    print(f"{os.path.basename(path)} imports {sum(len(v) for v in imports.values())} functions from {len(imports)} DLLs")
    bad = 0
    for dll, funcs in imports.items():
        try:
            h = k32.LoadLibraryExW(dll, None, 0x00000100 | 0x0000100) if False else ctypes.WinDLL(dll)
        except OSError as e:
            print(f"  [MISSING DLL] {dll}: {e}")
            bad += 1
            continue
        hdl = h._handle
        missing = [f for f in funcs if not k32.GetProcAddress(hdl, f.encode())]
        if missing:
            bad += 1
            print(f"  [MISSING FUNCS] {dll} -> {module_path(hdl)}")
            for f in missing[:12]:
                print(f"       {f}")
            if len(missing) > 12:
                print(f"       ... +{len(missing) - 12} more")
    print("OK" if not bad else f"{bad} problematic dependencies")


if __name__ == "__main__":
    for p in sys.argv[1:]:
        main(p)
        print()
