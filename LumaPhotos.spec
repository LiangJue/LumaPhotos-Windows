# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import json
import re
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs
from imageio_ffmpeg import get_ffmpeg_exe

here=Path(SPECPATH)
portable = '--portable' in sys.argv[1:]
resources=[('web','web'),('guide','guide'),('demo','demo'),('practice','practice'),('app.ico','.'),
           ('ui/pictures/mark.png','ui/pictures'),
           ('app/atlas/earth.luma','app/atlas'),('app/atlas/localities.gz','app/atlas'),
           ('app/atlas/route-names.luma','app/atlas')]
manual = (here / "guide" / "使用说明.html").read_text("utf-8")
pictures = sorted(set(re.findall(r'src="\.\./docs/screens/([a-z0-9-]+\.webp)"', manual)))
if len(pictures) != 22:
    raise ValueError("Rebuild and check the offline manual before packaging.")
resources.extend(("docs/screens/" + image, "docs/screens") for image in pictures)
resources.extend(collect_data_files("pythonnet",includes=['runtime/*']))
resources.append((get_ffmpeg_exe(),'imageio_ffmpeg/binaries'))
if portable:
    resources.extend((name, '.') for name in ('LICENSE','PRIVACY.md','THIRD_PARTY.md','SECURITY.md'))
binaries=collect_dynamic_libs('clr_loader')+collect_dynamic_libs('pythonnet')
a=Analysis(['main.py'],pathex=[str(here)],binaries=binaries,datas=resources,
           hiddenimports=['webview.platforms.winforms','webview.platforms.edgechromium',
                          'PIL._imagingcms','PIL.AvifImagePlugin','pillow_heif','_pillow_heif','clr','clr_loader',
                          'clr_loader.netfx','pythonnet','bottle','proxy_tools','_cffi_backend'],
           excludes=['tkinter','tkinter.filedialog','numpy','pytest','scipy','webview.platforms.qt',
                     'webview.platforms.gtk','webview.platforms.cef','wx','matplotlib','setuptools','pip','mutagen','IPython','bs4','requests'],
           noarchive=False,optimize=1)
pyz=PYZ(a.pure)
version=json.loads((here/'package.json').read_text('utf-8'))['version']
name=f'LumaPhotos-{version}-Portable-x64' if portable else '流光相册'
contents=[a.binaries, a.datas] if portable else []
exe=EXE(pyz,a.scripts,*contents,exclude_binaries=not portable,name=name,debug=False,bootloader_ignore_signals=False,
    strip=False,upx=False,console=False,disable_windowed_traceback=False,icon='app.ico',version='scripts/version.rc')
if not portable:
    coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='LumaPhotos')

