"""Generate and read back Finder's icon positions on our private disk image."""
import hashlib
import sys
from pathlib import Path

mount = Path(sys.argv[1]).resolve(strict=True)
cache = Path(sys.argv[2])
for row in Path(__file__).with_name('packaging.lock').read_text().splitlines():
    checksum, url = row.split()
    wheel = cache/Path(url).name
    if wheel.is_symlink() or hashlib.sha256(wheel.read_bytes()).hexdigest() != checksum:
        raise SystemExit('Invalid Finder layout module')
    sys.path.insert(0,str(wheel))
from ds_store import DSStore
from mac_alias import Alias

title = '微信聊天导出'
bundle = title + '.app'
if not mount.is_mount() or not (mount/bundle/'Contents/MacOS/WeChatEngine').is_file():
    raise SystemExit("Expected the standalone installer volume.")
icon_locations = {bundle: (169,190), '应用程序': (471,190)}
store=mount/'.DS_Store'
if len(sys.argv)==3:
    image = mount/'.background/install.tiff'
    alias = Alias.for_file(str(image))
    alias.volume.posix_path = ('/Volumes/' + title).encode()
    with DSStore.open(str(store),'w+') as items:
        items['.']['vSrn'] = ('long',1)
        items['.']['bwsp'] = {
            'WindowBounds': '{{220, 160}, {640, 376}}',
            'ShowStatusBar': False, 'ContainerShowSidebar': False, 'PreviewPaneVisibility': False,
            'SidebarWidth': 0, 'ShowToolbar': False, 'ShowTabView': False, 'ShowPathbar': False,
            'ShowSidebar': False,
        }
        items['.']['icvp'] = {
            'viewOptionsVersion': 1, 'backgroundType': 2, 'backgroundImageAlias': alias.to_bytes(),
            'arrangeBy': 'none', 'gridSpacing': 100.0, 'gridOffsetX': 0.0, 'gridOffsetY': 0.0,
            'showIconPreview': True, 'showItemInfo': False, 'labelOnBottom': True, 'textSize': 13.0,
            'iconSize': 108.0, 'scrollPositionX': 0.0, 'scrollPositionY': 0.0,
        }
        items['.']['icvl'] = ('type', b'icnv')
        for item, position in icon_locations.items():
            items[item]['Iloc'] = position
with DSStore.open(str(store),'r') as items:
    for item, position in icon_locations.items():
        if tuple(items[item]['Iloc'])!=position:
            raise SystemExit("Finder icon verification failed")
    alias=Alias.from_bytes(items['.']['icvp']['backgroundImageAlias'])
    if alias.target.posix_path not in ('/.background/install.tiff',b'/.background/install.tiff'):
        raise SystemExit("Unexpected background location")
if any(value in store.read_bytes() for value in (b'/Users/',b'/var/folders/')):
    raise SystemExit("Unexpected absolute path in image layout")
