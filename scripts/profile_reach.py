"""Check the hardpoint handover on a real service, using a separate profile for each renderer."""

import json
from time import perf_counter
from zipfile import ZipFile

import httpx
from playwright.sync_api import expect

from .profile_workpiece import main
from .reach_cases import SOURCE, URL, WHY, first, samples


def run(browser, base, out, cpu, *, full=True):
    data = samples()
    log = {}
    errors = []
    with httpx.Client(
        base_url=base, headers={"X-Cad-Intent": "local-workbench"}, trust_env=False, timeout=120
    ) as web:
        item = first(web, data["C"])

    def new(ref):
        p = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.set_default_timeout(90000)
        p.goto(base + "/?practice=1&records=" + ref["id"] + ("&cpu" if cpu else ""))
        return p

    page = new(item["ref"])

    def b(label):
        return page.get_by_role("button", name=label, exact=True)

    def field(label):
        return page.get_by_label(label, exact=True)

    def snap(name):
        page.wait_for_timeout(300)
        page.screenshot(path=out / (name + ".png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), name

    def elapsed(name, t):
        page.evaluate(
            "()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(0))))"
        )
        log[name] = round(perf_counter() - t, 4)
        print(name, log[name], flush=True)

    def current():
        records = page.request.get(base + URL).json()["items"]
        return page.request.get(base + URL + "/" + records[0]["ref"]["id"]).json()

    def drop(name, label):
        b("评估工件换版").click()
        with page.expect_file_chooser() as inp:
            b("选择本机 STEP").click()
        inp.value.set_files(
            {"name": "工件.step", "mimeType": "application/octet-stream", "buffer": data[name]}
        )
        expect(b("选择新版 " + label)).to_be_enabled(timeout=90000)
        expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL", timeout=90000)
        page.get_by_role("checkbox", name="确认此安装方向与图样相符").check()
        b("选择新版 " + label).click()
        t = perf_counter()
        b("确认 " + label + " 与 F1，复算").click()
        expect(b("撤销试改")).to_be_enabled(timeout=90000)
        elapsed("review-" + name, t)

    def lose(route):
        result = route.fetch(timeout=180000)
        assert result.ok and not result.json()["replayed"]
        route.fulfill(status=503, json={"detail": "回执丢失，请按原内容重试。"})

    b("设定外伸约束").click()
    b("项目硬点").click()
    expect(b("保存外伸约束")).to_be_disabled()
    field("约束依据").fill(SOURCE)
    snap("declare")
    if full:
        page.route("**/records/reach", lose)
        b("保存外伸约束").click()
        expect(page.get_by_role("alert")).to_contain_text("回执丢失", timeout=90000)
        page.unroute("**/records/reach")
        snap("retry")
    t = perf_counter()
    b("保存外伸约束").click()
    expect(b("变更约束")).to_be_enabled(timeout=90000)
    elapsed("declare-retry" if full else "declare", t)
    panel = page.locator(".reach-line")
    expect(panel).to_contain_text("项目硬点")
    locked = current()
    assert locked["base"] == item["ref"] and locked["revision"] == 2
    snap("locked")
    b("变更约束").click()
    b("优先保留").click()
    field("解除依据").fill("未确认外部接口")
    expect(b("解除硬点并保存")).to_be_disabled()
    b("取消").click()
    expect(b("复核并继续设计")).to_be_enabled()
    b("复核并继续设计").click()
    expect(page.locator(".rs-baseline")).to_contain_text(SOURCE, timeout=90000)
    field("杆长").fill("10.5")
    b("复算").click()
    expect(b("保存新版本")).to_be_enabled(timeout=90000)
    b("保存新版本").click()
    field("选择理由").fill("缩短杆长，复核装卸空间")
    b("确认保存").click()
    expect(page.locator(".rs-baseline")).to_contain_text("第 3 版", timeout=90000)
    edit = current()
    assert edit["control"] == locked["control"] and edit["delta"]["edits"] == {"length": [11, 10.5]}
    snap("edit")
    b("返回列表").click()
    expect(b("评估工件换版")).to_be_enabled(timeout=90000)
    drop("shifted", "L4")
    expect(page.locator(".reach-diff")).to_contain_text("沿用原外伸")
    snap("keep")
    b("采纳换件…").click()
    field("测量段依据").fill("局部原点变化，保留 L4")
    b("确认采纳并保存").click()
    expect(b("评估工件换版")).to_be_enabled(timeout=90000)
    kept = current()
    assert kept["control"] == locked["control"] and kept["revision"] == 4
    drop("D", "L2")
    region = page.locator(".reach-diff")
    expect(region).to_contain_text("6.3 mm")
    assert not b("采纳换件…").count()
    snap("conflict")
    b("新件原位").click()
    snap("at-original")
    b("调整后").click()
    t = perf_counter()
    b("最小改动 · 7.6 mm").click()
    expect(region).to_contain_text("已到窗口边界", timeout=90000)
    elapsed("nearest", t)
    snap("nearest")
    if full:
        b("不采纳").click()
        expect(b("评估工件换版")).to_be_enabled(timeout=90000)
        assert current() == kept
        drop("D", "L2")
    else:
        b("优先余量").click()
        expect(region).to_contain_text("6.3 mm", timeout=90000)
    for width in (320, 390, 820):
        page.set_viewport_size({"width": width, "height": 844})
        page.wait_for_timeout(350)
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), width
        assert b("变更硬点并换件…").evaluate("e=>e.getBoundingClientRect().right<=innerWidth")
        if width == 390:
            snap("narrow")
    page.set_viewport_size({"width": 1440, "height": 900})
    b("变更硬点并换件…").click()
    field("测量段依据").fill("D 图样测 L2")
    expect(b("确认变更并保存")).to_be_disabled()
    field("硬点变更依据").fill(WHY)
    choice = page.get_by_role("checkbox", name="确认将外伸硬点")
    assert choice.evaluate("e=>e.required && !e.checkValidity()")
    choice.check()
    snap("confirm")
    if full:
        page.route("**/records/files/amend", lose)
        b("确认变更并保存").click()
        expect(page.get_by_role("alert")).to_contain_text("回执丢失", timeout=120000)
        page.unroute("**/records/files/amend")
        snap("lost")
    t = perf_counter()
    b("确认变更并保存").click()
    expect(page.locator(".reach-line")).to_contain_text(WHY, timeout=120000)
    elapsed("amend-retry" if full else "amend", t)
    snap("saved")
    changed = current()
    assert changed["revision"] == 5 and changed["control"]["reach"] == 6.3
    assert len(page.request.get(base + URL).json()["items"]) == 5
    page.close()
    page = new(changed["ref"])
    b("复核并继续设计").click()
    expect(b("导出固定件")).to_be_enabled(timeout=90000)
    expect(page.locator(".rs-baseline")).to_contain_text("6.3 mm")
    snap("reopened")
    t = perf_counter()
    with page.expect_download(timeout=210000) as download:
        b("导出固定件").click()
    download.value.save_as(out / "D.zip")
    elapsed("export", t)
    with ZipFile(out / "D.zip") as z:
        assert json.loads(z.read("study.json")) == changed["report"]
    page.close()
    assert not errors
    return {
        "version": browser.version,
        "cpu": cpu,
        "seconds": log,
        "versions": [item, locked, edit, kept, changed],
    }


if __name__ == "__main__":
    main(run)
