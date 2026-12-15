"""Run with python smoke.py after installing Playwright and Chromium."""

import os
from tempfile import TemporaryDirectory

temp = TemporaryDirectory()
os.environ["FOLIO_DB"] = temp.name + "/test.sqlite3"
os.environ.pop("FOLIO_STORAGE", None)
os.environ.pop("FOLIO_TRANSFER_URL", None)
from serve import app, make_server
from threading import Thread
from shutil import which
from playwright.sync_api import sync_playwright

server = make_server("127.0.0.1", 0, app)
Thread(target=server.serve_forever, daemon=True).start()
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=which("chromium"))
    page = browser.new_page()
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    assert (
        page.request.get(f"http://127.0.0.1:{server.server_port}/README.md").status
        == 404
    )
    page.goto(f"http://127.0.0.1:{server.server_port}")
    page.click("#toggle")
    page.fill("#login", "Student")
    page.fill("#password", "testpassword")
    page.click("#auth .primary")
    page.wait_for_selector("#hint.empty")
    page.click("#theme")
    assert page.locator("body").evaluate("e=>e.classList.contains('dark')")
    page.click("#theme")
    page.click("#create")
    page.fill("#modal input", "Coursework")
    page.click("#modal .primary")
    page.click(".name")
    page.set_input_files(
        "#picker", dict(name="test.txt", mimeType="text/plain", buffer=b"hello")
    )
    page.get_by_text("test.txt").wait_for()
    page.reload()
    page.fill("#search", "test")
    page.click(".name")
    assert page.input_value("textarea") == "hello"
    page.click("[title=Close]")
    page.click(".star")
    page.click("[data-tab=Starred]")
    with page.expect_download() as event:
        page.click("[title=Download]")
    assert event.value.path().read_bytes() == b"hello"
    page.click("[title=Rename]")
    page.fill("#modal input", "notes.txt")
    page.click("#modal .primary")
    page.get_by_text("notes.txt").wait_for()
    page.click("[title=Trash]")
    page.click("[data-tab=Trash]")
    page.click("[title=Restore]")
    page.click("[data-tab=Starred]")
    page.get_by_text("notes.txt").wait_for()
    page.set_viewport_size(dict(width=375, height=720))
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.click("[data-tab=Documents]")
    page.click('[title="Grid view"]')
    page.wait_for_selector(".grid .name")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.click("[data-tab=Images]")
    page.wait_for_selector(".notice")
    page.click('[title="List view"]')
    page.keyboard.press("/")
    assert page.evaluate("document.activeElement.id === 'search'")
    page.set_viewport_size(dict(width=1320, height=820))
    page.click('[data-tab="My files"]')
    page.click(".name")
    page.click(".name")
    page.fill("textarea", "updated notes")
    page.click('[title="Save changes"]')
    page.locator("article").get_by_text("13 B", exact=False).wait_for()
    page.click('[title="More actions"]')
    page.click('[title="Share link"]')
    page.click("#modal .primary")
    link = page.input_value("#modal input[readonly]")
    guest = browser.new_context()
    assert guest.request.get(link).body() == b"updated notes"
    page.click("[title=Close]")
    page.click('[title="More actions"]')
    page.click('[title="Revoke link"]')
    page.get_by_text("Shared ·", exact=False).wait_for(state="hidden")
    assert guest.request.get(link).status == 404
    page.check("article input")
    page.click("#batch [title=Compress]")
    page.get_by_text("Archive.zip").wait_for()
    page.locator("article input").first.check()
    page.click("#batch [title=Extract]")
    page.wait_for_selector("article .folder")
    page.click('[title="Grid view"]')
    if os.environ.get("FOLIO_SCREENSHOT"):
        page.wait_for_selector("#toast", state="hidden")
        page.screenshot(path="preview.png", animations="disabled")
    page.locator("article input").last.check()
    page.keyboard.press("Control+c")
    page.locator(".name").first.click()
    page.keyboard.press("Control+v")
    page.locator("article").nth(1).wait_for()
    page.locator("article input").first.check()
    page.keyboard.press("Control+x")
    page.click('#crumbs [title="My files"]')
    page.keyboard.press("Control+v")
    page.locator("article").nth(1).wait_for()
    page.locator('[title="More actions"]').first.click()
    page.click('[title="Set password"]')
    page.fill("#modal input", "folder-password")
    page.click("#modal .primary")
    page.get_by_text("Locked", exact=False).wait_for()
    origin = page.url.rstrip("/")
    state = page.request.get(origin + "/state").json()
    assert len(state["items"]) == 2 and "hash" not in str(state)
    assert guest.request.get(origin + "/state").status == 401
    guest.request.post(
        origin + "/auth/register",
        headers={"X-Folio": "1"},
        data={"login": "other", "password": "other-pass"},
    )
    assert guest.request.get(origin + "/state").json()["items"] == []
    page.locator(".name").first.click()
    page.fill("#modal input", "folder-password")
    page.click("#modal .primary")
    page.get_by_text("Archive.zip").wait_for()
    page.click("#history")
    page.get_by_text("Unlocked folder").wait_for()
    page.click("[title=Close]")
    page.click("#profile")
    page.click('[title="Sign out"]')
    page.wait_for_selector("#login")
    page.fill("#login", "Student")
    page.fill("#password", "testpassword")
    page.click("#auth .primary")
    page.get_by_text("Locked", exact=False).wait_for()
    folder = next(x for x in state["items"] if x["locked"])

    def post(path, **kwargs):
        return page.request.post(origin + path, headers={"X-Folio": "1"}, data=kwargs)

    current = page.request.get(origin + "/state").json()
    auth = {"login": current["login"], "revision": current["revision"]}
    assert (
        post(
            "/change", **auth, action="unlock", id=folder["id"], password="wrong"
        ).status
        == 403
    )
    assert (
        post("/change", **auth, action="remove", records=[{"id": folder["id"]}]).status
        == 403
    )
    assert post(
        "/change",
        **auth,
        action="save",
        records=[],
    ).ok
    assert post("/change", **auth, action="save", records=[]).status == 409
    page.reload()
    page.click("#profile")
    page.click('[title="Edit display name"]')
    page.fill("#modal input", "Student One")
    page.click("#modal .primary")
    page.get_by_text("Student One").wait_for()
    page.evaluate("""() => new Promise((resolve,reject)=>{
      const open=indexedDB.open('folio',1);
      open.onupgradeneeded=()=>open.result.createObjectStore('items',{keyPath:'id'});
      open.onsuccess=()=>{
        const tx=open.result.transaction('items','readwrite');
        tx.objectStore('items').put({id:'legacy',parentId:null,name:'Old.txt',time:Date.now(),file:new File(['old'],'Old.txt',{type:'text/plain'})});
        tx.oncomplete=()=>{open.result.close();resolve()};
        tx.onerror=reject;
      };
    })""")
    page.click("#profile")
    page.click('[title="Import browser files"]')
    page.click("#modal .primary")
    page.get_by_text("Old.txt").wait_for()
    page.set_input_files("#picker", "preview.png")
    page.get_by_text("preview.png").click()
    page.wait_for_selector("dialog img")
    assert page.locator("dialog img").evaluate("img=>img.naturalWidth") > 0
    page.click("[title=Close]")
    pdf = page.pdf()
    page.set_input_files(
        "#picker", dict(name="Sample.pdf", mimeType="application/pdf", buffer=pdf)
    )
    page.get_by_text("Sample.pdf").click()
    page.wait_for_selector("dialog iframe")
    page.click("[title=Close]")
    page.click("#note")
    page.fill("#modal input", "Journal.txt")
    page.click("#modal .primary")
    page.get_by_text("Journal.txt").click()
    page.fill("textarea", "new text")
    page.click('[title="Save changes"]')
    page.locator("article").get_by_text("8 B", exact=False).first.wait_for()
    page.click("#location")
    assert "Account-" in page.input_value("#modal input")
    page.click("[title=Close]")
    page.click("#receive")
    invitation = page.input_value("#modal input[readonly]")
    phone = guest.new_page()
    phone.set_viewport_size(dict(width=390, height=844))
    phone.goto(invitation)
    phone.set_input_files(
        "input[type=file]",
        dict(name="camera.txt", mimeType="text/plain", buffer=b"from phone"),
    )
    phone.click("button")
    phone.get_by_text("File sent").wait_for()
    page.get_by_text("camera.txt").wait_for()
    page.locator("article").filter(has_text="camera.txt").locator(
        '[title="More actions"]'
    ).click()
    page.click('[title="File location"]')
    assert "Incoming" in page.input_value("#modal input")
    page.click("[title=Close]")
    assert guest.request.get(invitation).status == 404
    page.click("[data-tab=Recent]")
    page.get_by_text("camera.txt").wait_for()
    page.locator("article").filter(has_text="camera.txt").locator(
        '[title="More actions"]'
    ).click()
    page.click('[title="Share link"]')
    page.fill(".sharing input", "passing-test")
    page.locator(".sharing select").last.select_option("1")
    page.click("#modal .primary")
    limited = page.input_value("#modal input[readonly]")
    assert guest.request.post(limited, form={"password": "incorrect"}).status == 403
    assert (
        guest.request.post(limited, form={"password": "passing-test"}).body()
        == b"from phone"
    )
    assert guest.request.get(limited).status == 404
    assert not errors, errors
    browser.close()
server.shutdown()
server.server_close()
print("Passed")
