"""Build the isolated backend's standard library with the pinned interpreter."""
import importlib.util
import marshal
from pathlib import Path
import sys
import zipfile

# No site-packages, pip, tests, third-party wheels or host sysconfig. Exclude
# network services and optional tools; the interpreter has no _socket module.
packages = set("""
    collections compression concurrent ctypes email encodings html importlib
    json logging pathlib re sqlite3 string sysconfig urllib xml zipfile zoneinfo
""".split())
exclude = set("""
    antigravity browser cProfile code compileall doctest ftplib getpass
    idle imaplib mailcap netrc nntplib pdb pydoc poplib smtplib socket
    socketserver ssl subprocess_test telnetlib webbrowser
""".split())

def build(lib, output):
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(lib.rglob("*.py")):
            parts = file.relative_to(lib).parts
            if len(parts) > 1 and parts[0] not in packages:
                continue
            if file.stem in exclude or any(x in ("test", "tests", "__pycache__") for x in parts):
                continue
            if parts[0] == "urllib" and file.stem not in ("__init__", "parse"):
                continue
            name = "/".join(parts)
            code = compile(file.read_bytes(), name, "exec", dont_inherit=True)
            # A sourceless pyc in the format read by the very same CPython.
            info = zipfile.ZipInfo(name + "c")
            info.compress_type = zipfile.ZIP_DEFLATED
            data = importlib.util.MAGIC_NUMBER + bytes(12) + marshal.dumps(code)
            archive.writestr(info, data)

if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
