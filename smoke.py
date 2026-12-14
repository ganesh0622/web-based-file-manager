"""Run with python smoke.py after installing Playwright and Chromium."""
import os
from tempfile import TemporaryDirectory
temp=TemporaryDirectory()
os.environ['FOLIO_DB']=temp.name+'/test.sqlite3'
from serve import app,make_server
from threading import Thread
from shutil import which
from playwright.sync_api import sync_playwright

server = make_server('127.0.0.1',0,app)
Thread(target=server.serve_forever, daemon=True).start()
with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=which('chromium'))
    page = browser.new_page()
    page.set_default_timeout(3500)
    page.on('pageerror', lambda error: print(error))
    assert page.request.get(f"http://127.0.0.1:{server.server_port}/README.md").status == 404
    page.goto(f'http://127.0.0.1:{server.server_port}')
    page.click('#toggle')
    page.fill('#login','Student')
    page.fill('#password','testpassword')
    page.click('#auth .primary')
    page.wait_for_selector('#hint.empty')
    page.click('#theme')
    page.screenshot(path='preview.png', animations='disabled')
    page.click('#theme')
    page.click('#create')
    page.fill('#modal input','Coursework')
    page.click('#modal .primary')
    page.click('.name')
    page.set_input_files('#picker', dict(name='test.txt', mimeType='text/plain', buffer=b'hello'))
    page.get_by_text('test.txt').wait_for()
    page.reload()
    page.fill('#search', 'test')
    page.click('.name')
    assert page.input_value('textarea')=='hello'
    page.click('[title=Close]')
    page.click('.star')
    page.click('[data-tab=Starred]')
    with page.expect_download() as event:
        page.click('[title=Download]')
    assert event.value.path().read_bytes() == b'hello'
    page.click('[title=Rename]')
    page.fill('#modal input','notes.txt')
    page.click('#modal .primary')
    page.get_by_text('notes.txt').wait_for()
    page.click('[title=Trash]')
    page.click('[data-tab=Trash]')
    page.click('[title=Restore]')
    page.click('[data-tab=Starred]')
    page.get_by_text('notes.txt').wait_for()
    page.set_viewport_size(dict(width=375,height=720))
    assert page.evaluate('document.body.scrollWidth <= innerWidth')
    page.click('[data-tab=Documents]')
    page.click('[title="Grid view"]')
    page.wait_for_selector('.grid .name')
    assert page.evaluate('document.body.scrollWidth <= innerWidth')
    page.click('[data-tab=Images]')
    page.wait_for_selector('.notice')
    page.click('[title="List view"]')
    page.keyboard.press('/')
    assert page.evaluate("document.activeElement.id === 'search'")
    browser.close()
print('Passed')
