"""End-to-end: exercise only the app's hidden QA WebView and files in a disposable profile."""

import io
import json
import shutil
import threading
import zipfile
from pathlib import Path

from PIL import Image

from app import catalog, similar
from scripts.check_collections import helpers, snapshot


def drop_fixture(win, ev, until, path):
    """Use an actual WebView2 FileList, including native AdditionalObjects, without a real library."""
    from System import Action

    def command(method, **kw):
        tasks = []

        def send():
            tasks.append(
                win.native.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(kw))
            )

        win.native.Invoke(Action(send))
        assert tasks[0].Wait(5000)
        return json.loads(tasks[0].Result)

    if path.is_dir():
        # FileList-based <input> fields expand directories. Exercise the
        # Chromium desktop drag path instead, so the host gets the directory.
        for phase in ("dragEnter", "dragOver", "drop"):
            command(
                "Input.dispatchDragEvent",
                type=phase,
                x=340,
                y=230,
                data={"items": [], "files": [str(path)], "dragOperationsMask": 1},
            )
        return
    # The hidden test file chooser only exists in this instance.
    ev("""(()=>{const el=document.createElement('input');el.type='file';el.id='qa-file';
    el.hidden=true;document.body.append(el)})()""")
    doc = command("DOM.getDocument", depth=0)
    node = command("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector="#qa-file")
    command("DOM.setFileInputFiles", nodeId=node["nodeId"], files=[str(path)])
    until("document.querySelector('#qa-file')?.files?.length===1")
    ev("""(()=>{const f=document.querySelector('#qa-file'),transfer=new DataTransfer();
    transfer.items.add(f.files[0]);window.dispatchEvent(new DragEvent('dragenter',{dataTransfer:transfer,cancelable:true}));
    window.dispatchEvent(new DragEvent('drop',{dataTransfer:transfer,cancelable:true}));f.remove()})()""")


def exercise(win, desktop, ev, click, shot, key, until, state):
    lib = desktop.catalog
    assert lib.home.parent == Path("work").resolve() and lib.home.name.startswith("qa-ui-")
    text, count, expect, _, home, enter, *_ = helpers(ev, click, until)
    root = lib.home / "周末的照片"
    root.mkdir()
    for ext in (".HEIC", ".MOV"):
        shutil.copy2(Path("demo") / ("花开" + ext), root / ("实况样张" + ext))
    for i in range(6):
        shutil.copy2("demo/切尔西.JPG", root / f"同层图片{i}.jpg")
    nested = root / "下一层"
    nested.mkdir()
    shutil.copy2("demo/午后的咖啡.JPG", nested / "咖啡.jpg")
    before = snapshot(root)
    permit = threading.Event()
    original = catalog.extract

    def slow(p, st, **kwargs):
        if p.suffix.lower() == ".jpg":
            permit.wait(20)
        return original(p, st, **kwargs)

    catalog.extract = slow
    desktop.pick = lambda *, single: str(root / "实况样张.MOV") if single else None
    try:
        click(".open-single")
        until(
            "document.querySelector('.quick-progress')&&document.querySelector('.viewer video')?.readyState>=2"
        )
        assert lib.state["phase"] == "reading"
        assert lib.state["launch"]["name"] == "实况样张.HEIC"
        assert not count(".viewer-add") and not count(".index-readonly")
        assert ev("document.querySelector('.viewer video').muted")
        shot("54-quick")
        click(".edit-btn")
        until("!!document.querySelector('.rail')")
        key("ArrowRight")
        key("k")
        assert count(".set-key.set") == 1
        permit.set()
        until("!!document.querySelector('.gallery[data-phase=ready]')")
        assert lib.state["length"] == 7
        assert count(".viewer.editing") == 1 and count(".set-key.set") == 1
        click(".done")
        until("!!document.querySelector('.viewer-add')")
        assert lib.items[lib.state["focusId"]]["edit"]["key"] == 57
        key("Escape")
        expect(".tile", 7)
        assert not lib.recent()
        click(".source")
        click(".source-options [data-action=home]")
        until("!!document.querySelector('.welcome')")
    finally:
        permit.set()
        catalog.extract = original
    drop_fixture(win, ev, until, root / "同层图片1.jpg")
    until("document.querySelector('.viewer')?.getAttribute('aria-label')==='同层图片1.jpg'")
    key("Escape")
    expect(".tile", 7)
    click(".source")
    click("[data-action=expand]")
    expect(".tile", 8)
    assert lib.state["total"] == 9 and len(lib.recent()) == 1
    home()
    assert "1" in text(".pin-deck [data-collection=live]")
    assert ev("""(()=>{let r=document.querySelector('.pin-deck [data-collection=live]').getBoundingClientRect();
    return r.top>=0&&r.bottom<=document.querySelector('.collections').getBoundingClientRect().bottom})()""")
    shot("54-live-pinned")
    orig = similar.describe_item

    def broken(a):
        if a["name"] == "同层图片2.jpg":
            raise ValueError("test decoding failure")
        return orig(a)

    similar.describe_item = broken
    try:
        enter("near")
        until("!!document.querySelector('.match-estimate')")
        click(".match-run")
        until("!!document.querySelector('.unread-note')")
        click(".unread-note .mini")
        assert "同层图片2.jpg" in text(".unread-files")
        shot("54-unread")
        click(".unread-files .modal-title button")
        until("!document.querySelector('.scrim')")
    finally:
        similar.describe_item = orig
    click(".retry-read")
    until("!document.querySelector('.unread-note,.progress-card')")
    assert lib.counter >= 3 and snapshot(root) == before
    drop_fixture(win, ev, until, nested)
    until("document.querySelector('.title-box .summary span')?.innerText==='1 个项目'")
    assert Path(lib.state["path"]) == nested and not lib.state["shallow"]
    assert snapshot(root) == before
    package = lib.home / "封装实况"
    package.mkdir()
    packed = package / "周末 01.LiVp"
    jpeg = io.BytesIO()
    with Image.open("demo/花开.HEIC") as original_photo:
        original_photo.convert("RGB").save(jpeg, "JPEG")
    with zipfile.ZipFile(packed, "x", zipfile.ZIP_DEFLATED) as z:
        z.writestr("image/photo.JPG", jpeg.getvalue())
        z.write("demo/花开.MOV", "video/motion.mov")
    missing = package / "缺少短片.livp"
    with zipfile.ZipFile(missing, "x") as z:
        z.write("demo/花开.HEIC", "a.heic")
    baseline = snapshot(package)
    drop_fixture(win, ev, until, packed)
    until("document.querySelector('.viewer')?.getAttribute('aria-label')==='周末 01.LiVp'")
    until("document.querySelector('.viewer video')?.readyState>=2")
    until("!!document.querySelector('.gallery[data-phase=ready]')")
    assert not count(".pair-warning")
    assert lib.fetch(lib.state["focusId"])["status"] == "package"
    click(".info-action")
    until("document.querySelector('.scrim')?.innerText.includes('同一个 LIVP 文件')")
    assert ".luma-livp-" not in text(".scrim")
    shot("57-livp-info")
    click(".scrim .modal-title button")
    key("Escape")
    expect(".tile", 2)
    expect(".tile .badge.tl", 1)
    click('.tile[aria-label="缺少短片.livp"]')
    until("document.querySelector('.pair-warning')?.innerText.includes('LIVP 内缺少短片')")
    until("document.querySelector('.mat img:not(.soft)')?.naturalWidth>0")
    assert not count(".viewer video")
    shot("57-livp-incomplete")
    assert snapshot(package) == baseline
    print(
        "PASS single MOV, quick editing, WebView file and directory drops, shallow view, expand, pinned live, "
        "retry, LIVP drag, information and missing video fallback; untouched fixtures",
        flush=True,
    )
