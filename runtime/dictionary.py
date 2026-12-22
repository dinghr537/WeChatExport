"""Pin and verify a public, plain compression dictionary. No access to app user data."""
import argparse
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
ASSETS = HERE / 'dictionary.lock'
FILES = {'5.zdict', 'LICENSE-Wepo', 'LICENSE-OhMyWeChat'}


def outside(directory):
    path = Path(directory).expanduser()
    if not path.is_absolute() or path.is_symlink():
        raise SystemExit('Choose a real absolute directory outside the repository.')
    path = path.resolve()
    if path == PROJECT or PROJECT in path.parents:
        raise SystemExit('Keep dictionary resources and distribution builds outside the repository.')
    return path


def checked_file(path, expected):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 102400:
            raise SystemExit('Invalid release resource.')
        data = stream.read(102401)
    if len(data)!=info.st_size or hashlib.sha256(data).hexdigest()!=expected:
        raise SystemExit('Public dictionary resource did not match the pinned SHA-256.')
    return data


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('directory', type=outside)
    mode=cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--fetch', action='store_true')
    mode.add_argument('--install', type=outside, metavar='APP_RESOURCES')
    args=cli.parse_args()
    if args.fetch:
        args.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    files={}
    for line in ASSETS.read_text().splitlines():
        expected, name, url = line.split()
        if name not in FILES or name in files or not url.startswith('https://raw.githubusercontent.com/'):
            raise SystemExit('Invalid public resource list.')
        path=args.directory/name
        if args.fetch and not os.path.lexists(path):
            with tempfile.TemporaryDirectory(dir=args.directory) as folder:
                temp=Path(folder)/name
                subprocess.run(['/usr/bin/curl','-q','--proto','=https','--proto-redir','=https',
                    '-fsSL','--retry','2','--connect-timeout','15','--max-time','90',
                    '--max-filesize','102400','-o',str(temp),url],check=True)
                checked_file(temp,expected)
                os.link(temp,path)
        if not path.is_file():
            raise SystemExit('Missing public release resources. Run bash runtime/release.sh --fetch first.')
        files[name]=checked_file(path,expected)
    if files.keys()!=FILES or len(files['5.zdict'])!=102400 or files['5.zdict'][:8]!=bytes.fromhex('37a430ec05000000'):
        raise SystemExit('Expected the pinned public dictionary with ID 5.')
    if args.install:
        if args.install.name!='Resources' or args.install.parent.name!='Contents':
            raise SystemExit('Expected staging application resources.')
        target=args.install/'ThirdParty'/'WeChatDictionary'
        target.mkdir(mode=0o755)
        files['NOTICE.md']=(HERE/'DictionaryNotice.md').read_bytes()
        files[ASSETS.name]=ASSETS.read_bytes()
        for name,data in files.items():
            with (target/name).open('xb') as f:
                f.write(data)
            (target/name).chmod(0o644)
    print('PASS public dictionary and notices verified')


if __name__=='__main__':
    main()
