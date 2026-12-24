"""Build a Windows ICO from the app's existing PNG icon without dependencies."""
from pathlib import Path
import struct
import sys

source, target = map(Path, sys.argv[1:])
image = source.read_bytes()
assert image.startswith(b"\x89PNG\r\n\x1a\n")
width, height = struct.unpack(">II", image[16:24])
assert 1 <= width <= 256 and 1 <= height <= 256
header = struct.pack("<HHH", 0, 1, 1)
entry = struct.pack("<BBBBHHII", width % 256, height % 256, 0, 0, 1, 32, len(image), 22)
target.write_bytes(header + entry + image)
