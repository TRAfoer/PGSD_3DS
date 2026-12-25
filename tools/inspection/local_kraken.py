"""Local inspection only. Build the third-party decoder separately from supplied source."""
import ctypes as ct
from pathlib import Path
import subprocess

LOCAL = Path(__file__).resolve().parents[2] / '.local'
LIBRARY = LOCAL / 'kraken_local.dll'
DECODER = None


def build():
    source = LOCAL / 'thirdparty/kraken_decompressor-0.2.1'
    if not (source/'kraken.cpp').is_file():
        raise FileNotFoundError('Unpack the kraken-decompressor 0.2.1 source distribution under .local/thirdparty')
    shim = b'''#include "kraken.h"
extern "C" __declspec(dllexport) int decode_block(const byte* src, size_t n, byte* dest, size_t m) {
    return Kraken_Decompress(src, n, dest, m);
}
'''
    subprocess.run(['g++', '-O2', '-DNDEBUG', '-std=c++17', '-shared', '-static-libgcc',
                    '-static-libstdc++', 'kraken.cpp', '-x', 'c++', '-', '-I.', '-o', str(LIBRARY)],
                   cwd=source, input=shim, check=True)


def decompress(piece, size):
    global DECODER
    if DECODER is None:
        DECODER = ct.CDLL(str(LIBRARY)).decode_block
        DECODER.argtypes = [ct.c_void_p, ct.c_size_t, ct.c_void_p, ct.c_size_t]
        DECODER.restype = ct.c_int
    if not 0 < size <= 4*1024*1024 or not 0 < len(piece) <= 4*1024*1024:
        raise ValueError('Unsupported block size')
    # kraken.cpp specifies SAFE_SPACE beyond the nominal output length.
    src = ct.create_string_buffer(piece, len(piece)+64)
    dst = ct.create_string_buffer(size+64)
    if DECODER(src, len(piece), dst, size) != size:
        raise ValueError('Cannot decode this block')
    return dst.raw[:size]


if __name__ == '__main__':
    build()
