"""Browser-only receipt, handover review and a real change on a blank station."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect

from . import receive_cases as c
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    start = perf_counter()
    times = {}
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.set_default_timeout(62000)
    expect.set_options(timeout=61000)
    errors = []
    clicks = {}
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script("""window.addEventListener('click',e=>{
      if(e.isTrusted) sessionStorage.steps=String(Number(sessionStorage.steps||0)+1)
    },true)""")

    def b(name):
        return page.get_by_role("button", name=name, exact=True)

    def mark(name):
        times[name] = round(perf_counter() - start, 3)
        clicks[name] = page.evaluate("Number(sessionStorage.steps||0)")
        print(name, times[name], clicks[name], flush=True)

    def shot(name):
        page.wait_for_timeout(300)
        assert page.evaluate("""()=>document.documentElement.scrollWidth<=innerWidth+1 &&
        [...document.querySelectorAll('.rc-shell header,.rc-form,.rc-review,.ri-shell header,.ri-caption,.ri-steps,.wc-scroll,.wc-panel,.wc-switch')].every(n=>n.scrollWidth<=n.clientWidth+1)"""), (
            name
        )
        page.screenshot(path=out / (name + ".png"))

    def field(name):
        return page.get_by_label(name, exact=True)

    def resize(width, name):
        page.set_viewport_size({"width": width, "height": 844})
        shot(name)

    def follow(name):
        page.get_by_role("link", name=name, exact=True).click()

    page.goto(base + "/?practice=1&records=" + ("&cpu" if cpu else ""))
    follow("接收工程包")
    expect(page.get_by_text("暂无接收记录。")).to_be_visible()
    shot("empty")
    field("选择工程包").set_input_files(c.INPUT)
    field("交接单上的 SHA-256").fill("0" * 64)
    b("核对工程包").click()
    expect(page.get_by_role("alert")).to_contain_text("可能拿错版本")
    shot("wrong")
    field("交接单上的 SHA-256").fill(c.PIN)
    b("核对工程包").click()
    accept = b("接收并打开三维")
    expect(accept).to_be_disabled()
    expect(field("接收核对")).to_contain_text("人工复核大轴 41.53")
    shot("inspect")
    mark("checked")
    page.get_by_text("工艺变化与旧经验", exact=True).click()
    expect(page.get_by_text("旧共角结论已失效", exact=False)).to_be_visible()
    shot("exception")
    for w in [320, 390, 820]:
        page.set_viewport_size({"width": w, "height": 844})
        field("接收核对").evaluate("(n)=>n.scrollIntoView()")
        shot("receipt-" + str(w))
    page.set_viewport_size({"width": 1440, "height": 900})
    field("已核对版本、人工决定和未决项").check()
    accept.click()
    expect(b("下载工程包")).to_be_enabled()
    expect(page.locator(".ri-shell .pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    expect(field("支承变更")).to_contain_text("已采用 41.53")
    original = page.url
    params = parse_qs(urlparse(original).query)
    shot("received")
    mark("received")
    page.get_by_text("接收依据 · 来件第 2 版", exact=True).click()
    expect(field("支承变更")).to_contain_text(c.PIN)
    shot("basis")
    page.get_by_text("接收依据 · 来件第 2 版", exact=True).click()
    b("Ø20 保留").click()
    shot("small")
    b("Ø32 第 2 版").click()

    def preview(height, obstacle=False):
        field("允许大轴单独使用 120°，不改小轴及公共接口").check()
        b(str(height)).click()
        if obstacle:
            field("试放一件只影响退出中途的邻件").check()
        b("重建大轴支承").click()
        expect(b("撤回试改")).to_be_enabled()
        expect(field("实体复核")).to_contain_text(str(height))

    def issue(name, no):
        accept = b("保存支承版本")
        expect(accept).to_be_disabled()
        if no == 3:
            field("改型依据").fill("复核 41.52 mm 提高轴高余量，不动小轴和原测头。")
        field("已核对分角、安装接口、退出路径与测头限制").check()
        accept.click()
        expect(b("下载工程包")).to_be_enabled()
        expect(page.locator(".ri-message")).to_contain_text(f"已保存支承第 {no} 版")
        key = parse_qs(urlparse(page.url).query)["edition"][0]
        with page.expect_download(timeout=90000) as dl:
            b("下载工程包").click()
        dl.value.save_as(out / (name + ".zip"))
        mark(name)
        return key, page.url

    preview(41.52, True)
    b("中途").click()
    expect(b("保存支承版本")).to_have_count(0)
    shot("obstacle")
    b("撤回试改").click()
    preview(41.52)
    expect(field("支承变更")).to_contain_text("本次从 41.53 调到 41.52")
    shot("candidate")
    changed, _ = issue("changed", 3)
    page.reload()
    expect(b("下载工程包")).to_be_enabled()
    expect(field("支承变更")).to_contain_text("提高轴高余量")
    page.get_by_text("交接校验码 · SHA-256", exact=True).click()
    assert field("本版校验码").input_value() == c.digest((out / "changed.zip").read_bytes())
    shot("reopen")
    mark("reopened")
    preview(41.53)
    restored, _ = issue("restored", 4)
    page.goto(original)
    expect(b("打开最新改型")).to_be_enabled()
    expect(b("重建大轴支承")).to_have_count(0)
    with page.expect_download(timeout=90000) as dl:
        b("下载工程包").click()
    assert dl.value.path().read_bytes() == c.INPUT.read_bytes()
    resize(390, "history-390")
    page.set_viewport_size({"width": 1440, "height": 900})
    follow("接收目录")
    item = page.locator(".rc-recent")
    expect(item).to_contain_text("当前第 4 版")
    shot("list")
    item.click()
    expect(b("Ø32 第 4 版")).to_be_visible()
    shot("latest")
    mark("latest")
    assert not errors, errors
    page.close()
    return {
        "browser": browser.version,
        "cpu": cpu,
        "seconds": times,
        "clicks": clicks,
        "workspace": params["received"][0],
        "ids": [params["edition"][0], changed, restored],
        "sourceUnchanged": True,
        "input": c.PIN,
        "empty": True,
    }


if __name__ == "__main__":
    main(run)
