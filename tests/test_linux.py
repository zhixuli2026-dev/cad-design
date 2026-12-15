"""Docker Desktop on Windows. Real production image, isolated PostgreSQL and S3."""

from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from dev import docker, find_cli, isolated, loopback_port
from scripts import local_shaft_cases as local_files
from scripts.verify_support import verify


@contextmanager
def service(settings, image, version="0.59.0"):
    env = {
        "CAD_PG_DSN": settings.dsn.replace("127.0.0.1", "host.docker.internal"),
        "CAD_S3_URL": settings.url.replace("127.0.0.1", "host.docker.internal"),
        "CAD_S3_BUCKET": settings.bucket,
        "CAD_S3_KEY": settings.key,
        "CAD_S3_SECRET": settings.secret,
    }
    cid = docker(
        "run",
        "-d",
        "--pull",
        "never",
        "--rm",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs",
        "/tmp:rw,exec,nosuid,nodev,size=1g",
        "-p",
        "127.0.0.1::7310",
        *[arg for key in env for arg in ("-e", key)],
        image,
        extra=env,
    )
    try:
        port = loopback_port(cid, 7310)
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            timeout=90,
            headers={"X-Cad-Intent": "local-workbench"},
        ) as api:
            for _ in range(125):
                try:
                    if api.get("/").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.4)
            else:
                pytest.fail("Linux app failed to become ready")
            assert api.get("/api/health").raise_for_status().json()["version"] == version
            yield api
    finally:
        if (
            cid
            in docker(
                "ps", "--no-trunc", "--filter", "id=" + cid, "--format", "{{.ID}}"
            ).splitlines()
        ):
            docker("stop", "-t", "5", cid)


def try_placement(api, revision, x=25, meta=None, outer=False):
    file = "v013/outer.step" if outer else "v011/bridge.step"
    raw = (Path(__file__).resolve().parents[1] / "docs/evidence/data" / file).read_bytes()
    placement = {
        "base": revision,
        "sha256": sha256(raw).hexdigest(),
        "x": x,
        "y": 0,
        "z": 60,
        "rx": 0,
        "ry": 0,
        "rz": 90,
    }
    return api.post(
        "/api/projects/support/incoming" + ("/reviews" if meta else ""),
        content=raw,
        headers={
            "Content-Type": "application/octet-stream",
            "X-Cad-Placement": json.dumps(placement),
            **({"X-Cad-Review": json.dumps(meta)} if meta else {}),
        },
    )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Set CAD_LINUX_TEST=1 after building the Linux amd64 image on Docker Desktop",
)
def test_linux_cold_reopen(tmp_path):
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    path = "/api/projects/bracket"
    editor = str(uuid4())

    def check(data, n):
        report = data["instances"]["single"]["report"]
        assert report["engine"] == "0.62.0" and report["ok"] and all(report["checks"].values())
        assert report["samples"] == [n] * 3 and report["mountZ"] == [0] * 3
        assert [h["center"] for h in report["holes"]] == [[25, -15], [25, -45]]
        assert all(h["through"] and h["depth"] == n for h in report["holes"])

    def propose(api, base, epoch, n):
        payload = {
            "client": editor,
            "epoch": epoch,
            "base": base["revision"],
            "instance": "single",
            "face": "mount",
            "definition": base["instances"]["single"]["id"],
            "instruction": f"改到 {n} mm，安装面和两通孔不动",
        }
        response = api.post(path + "/preview", json=payload)
        response.raise_for_status()
        data = response.json()
        check(data, n)
        return {
            "candidate": data["candidate"],
            "operation": str(uuid4()),
            "client": editor,
            "epoch": epoch,
            "base": base["revision"],
        }

    with isolated(tmp_path / "storage", temporary=True) as settings:
        with service(settings, image) as api:
            base = api.get(path).raise_for_status().json()
            check(base, 6)
            original = api.get(path + "/files/1/single/design.sc").raise_for_status().content
            seat_path = "/api/projects/support"
            initial = api.get(seat_path).raise_for_status().json()
            assert initial["revision"] == 1 and initial["rows"]["20"]["ok"]
            archive = seat_path + "/incoming/reviews"
            quick = try_placement(api, 1).raise_for_status()
            placed = quick.json()
            assert not api.get(archive).raise_for_status().json()["items"]
            meta_first = {
                "operation": str(uuid4()),
                "title": "初始位姿",
                "source": "量测组",
                "issue": "H01-A",
                "proof": quick.headers["X-Cad-Report"],
            }
            old_trial = try_placement(api, 1, meta=meta_first).raise_for_status().json()["item"]
            assert old_trial["verdict"] == "取轴干涉"
            assert len(placed["samples"]) == 6 and all(
                row["status"] == "separate" for row in placed["samples"]
            )
            assert placed["segments"][0]["volume"] == 8
            assert placed["segments"][0]["witness"]["status"] == "interference"
            assert api.get(seat_path).raise_for_status().json() == initial
            req = {"client": editor, "base": 1, "epoch": 1, "dev": 0.032, "locked": True}
            check_only = (
                api.post(seat_path + "/study", json={**req, "instruction": "先查影响"})
                .raise_for_status()
                .json()
            )
            assert check_only["analysis"]["proposal"] is None and check_only["analysis"][
                "affected"
            ] == ["32"]
            proposal = (
                api.post(
                    seat_path + "/study",
                    json={**req, "action": "preview", "locked": False, "epoch": 2},
                )
                .raise_for_status()
                .json()
            )
            assert proposal["changed"] == ["32"]
            change = {
                "client": editor,
                "base": 1,
                "epoch": 2,
                "candidate": proposal["candidate"],
                "operation": str(uuid4()),
            }
            assert (
                api.post(seat_path + "/commit", json=change).raise_for_status().json()["revision"]
                == 2
            )
            b = next(pin for pin in initial["catalog"] if pin["revision"] == "B")
            boundary = {
                "base": 2,
                "revision": "B",
                "sha256": b["sha256"],
                "client": editor,
                "epoch": 3,
            }
            result = (
                api.post(seat_path + "/boundary", json={**boundary, "action": "check"})
                .raise_for_status()
                .json()
            )
            assert result["delta"]["added"]["volume"] == 384
            approved = (
                api.post(
                    seat_path + "/boundary",
                    json={
                        **boundary,
                        "action": "prepare",
                        "proof": result["proof"],
                        "accept_blocked": True,
                    },
                )
                .raise_for_status()
                .json()
            )
            op = {
                "client": editor,
                "base": 2,
                "epoch": 3,
                "candidate": approved["candidate"],
                "operation": str(uuid4()),
            }
            assert (
                api.post(seat_path + "/commit", json=op).raise_for_status().json()["revision"] == 3
            )
            route_args = {"client": editor, "epoch": 4, "base": 3, "clearance": 1}
            trial = (
                api.post(seat_path + "/route", json={**route_args, "action": "check"})
                .raise_for_status()
                .json()
            )
            assert trial["result"]["detour"]["ok"] and not trial["result"]["straight"]["ok"]
            assert trial["result"]["detour"]["points"] == [
                [0, 0],
                [0, 2],
                [-10, 2],
                [-10, 64],
                [0, 64],
            ]
            route_choice = (
                api.post(
                    seat_path + "/route",
                    json={
                        **route_args,
                        "action": "prepare",
                        "proof": trial["proof"],
                        "lift": 2,
                        "offset": 10,
                    },
                )
                .raise_for_status()
                .json()
            )
            route_op = {
                "client": editor,
                "epoch": 4,
                "base": 3,
                "operation": str(uuid4()),
                "candidate": route_choice["candidate"],
            }
            assert (
                api.post(seat_path + "/commit", json=route_op).raise_for_status().json()["revision"]
                == 4
            )
            axial_args = {"client": editor, "epoch": 5, "base": 4}
            chain_path = seat_path + "/axial"
            cases = initial["axialExamples"]
            failed = (
                api.post(
                    chain_path, json={**axial_args, "action": "check", "inputs": cases["center"]}
                )
                .raise_for_status()
                .json()
            )
            assert failed["result"]["minimum"] == 0.85 and not failed["result"]["ok"]
            axial_args["inputs"] = cases["end"]
            checked = (
                api.post(chain_path, json={**axial_args, "action": "check"})
                .raise_for_status()
                .json()
            )
            assert checked["result"]["minimum"] == 1.25
            choice = (
                api.post(
                    chain_path, json={**axial_args, "action": "prepare", "proof": checked["proof"]}
                )
                .raise_for_status()
                .json()
            )
            chain_op = {
                "client": editor,
                "epoch": 5,
                "base": 4,
                "operation": str(uuid4()),
                "candidate": choice["candidate"],
            }
            assert (
                api.post(seat_path + "/commit", json=chain_op).raise_for_status().json()["revision"]
                == 5
            )
            stop_args = {
                "client": editor,
                "epoch": 6,
                "base": 5,
                "inputs": {"diameter": 10, "foot": 15, "stroke": 2},
            }
            stop_url = seat_path + "/stop"
            study = (
                api.post(stop_url, json={**stop_args, "action": "check"}).raise_for_status().json()
            )
            assert (
                study["result"]["ok"] and study["result"]["fixed"][0]["pin"]["status"] == "contact"
            )
            proposed = (
                api.post(
                    stop_url,
                    json={
                        **stop_args,
                        "action": "prepare",
                        "proof": study["proof"],
                        "concept_only": True,
                    },
                )
                .raise_for_status()
                .json()
            )
            stop_op = {
                "client": editor,
                "epoch": 6,
                "base": 5,
                "operation": str(uuid4()),
                "candidate": proposed["candidate"],
            }
            assert (
                api.post(seat_path + "/commit", json=stop_op).raise_for_status().json()["revision"]
                == 6
            )
            brief_url = seat_path + "/brief"
            meta = {"client": editor, "epoch": 7, "base": 6}
            comparison = (
                api.post(
                    brief_url,
                    json={
                        **meta,
                        "action": "check",
                        "instruction": "Ø32 端面定位，目标净空1 mm，余量优先，先比较",
                    },
                )
                .raise_for_status()
                .json()
            )
            report = comparison["result"]
            assert report["best"] == "margin" and report["context"]["source"] == "adopted"
            selected = next(r for r in report["rows"] if r["id"] == "margin")
            choice = (
                api.post(
                    brief_url,
                    json={
                        **meta,
                        "action": "prepare",
                        "proof": comparison["proof"],
                        "conditions": report["context"]["requirements"],
                        "choice": "margin",
                        "concept_only": True,
                    },
                )
                .raise_for_status()
                .json()
            )
            brief_op = {**meta, "operation": str(uuid4()), "candidate": choice["candidate"]}
            assert (
                api.post(seat_path + "/commit", json=brief_op).raise_for_status().json()["revision"]
                == 7
            )
            meta = {"client": editor, "epoch": 8, "base": 7}
            patch = {
                "datum": "end",
                "direction": "+Y",
                "links": [
                    {
                        "key": "travel",
                        "low": -0.95,
                        "high": 0.15,
                        "gain": 1,
                        "owner": "控制组",
                        "reference": "CTRL-B",
                    }
                ],
            }
            data = {
                **meta,
                "changes": patch,
                "conditions": {"clearance": 1, "maximum": 85, "preference": "short"},
            }
            test = api.post(brief_url, json={**data, "action": "check"}).raise_for_status().json()
            impact = test["result"]["impact"]["original"]
            assert impact["before"]["gap"] == 1.55 and impact["after"]["gap"] == 0.95
            assert test["result"]["best"] == "short"
            repair = next(r for r in test["result"]["rows"] if r["id"] == "repair")
            assert repair["stop"]["spec"] == selected["stop"]["spec"]
            save = {
                **data,
                "action": "prepare",
                "proof": test["proof"],
                "choice": "repair",
                "concept_only": True,
            }
            wrong = {**patch, "links": [{**patch["links"][0], "reference": "CTRL-Z"}]}
            assert api.post(brief_url, json={**save, "changes": wrong}).status_code == 409
            assert api.get(seat_path).raise_for_status().json()["revision"] == 7
            preview = api.post(brief_url, json=save).raise_for_status().json()
            revision_op = {**meta, "operation": str(uuid4()), "candidate": preview["candidate"]}
            assert (
                api.post(seat_path + "/commit", json=revision_op)
                .raise_for_status()
                .json()["revision"]
                == 8
            )
            assert api.post(brief_url, json=save).status_code == 409
            accept = propose(api, base, 1, 8)
            assert (
                api.post(path + "/commit", json=accept).raise_for_status().json()["revision"] == 2
            )
        # A new container has neither process memory nor local files from the prior app.
        with service(settings, image) as api:
            assert api.post(path + "/commit", json=accept).raise_for_status().json()["replayed"]
            accepted = api.get(seat_path).raise_for_status().json()
            assert (
                accepted["revision"] == 8
                and accepted["brief"]["choice"] == "repair"
                and accepted["brief"]["impact"]["original"] == impact
                and accepted["stop"] == repair["stop"]
                and accepted["axial"] == repair["chain"]
                and accepted["route"] == repair["route"]
                and accepted["boundary"] == result["boundary"]
                and accepted["boundary"]["blocked"]
                and accepted["instances"]["20"]["id"] == initial["instances"]["20"]["id"]
            )
            r = accepted["instances"]["32"]["report"]
            assert (
                r["angle"] == 120
                and r["height"] == 41.52
                and r["study"]["samples"][3]["obstacle"]["volume"] == 576
            )
            assert (
                api.post(seat_path + "/commit", json=change).raise_for_status().json()["replayed"]
            )
            assert api.post(seat_path + "/commit", json=op).raise_for_status().json()["replayed"]
            assert (
                api.post(seat_path + "/commit", json=route_op).raise_for_status().json()["replayed"]
            )
            assert (
                api.post(seat_path + "/commit", json=chain_op).raise_for_status().json()["replayed"]
            )
            assert (
                api.post(seat_path + "/commit", json=stop_op).raise_for_status().json()["replayed"]
            )
            bundle = api.get(seat_path + "/handoff/6").raise_for_status().content
            assert verify(BytesIO(bundle))[-1][3] == 41.52
            assert (
                api.post(seat_path + "/commit", json=brief_op).raise_for_status().json()["replayed"]
            )
            assert (
                verify(BytesIO(api.get(seat_path + "/handoff/7").raise_for_status().content))[-1][3]
                == 41.52
            )
            assert (
                api.post(seat_path + "/commit", json=revision_op)
                .raise_for_status()
                .json()["replayed"]
            )
            assert (
                verify(BytesIO(api.get(seat_path + "/handoff/8").raise_for_status().content))[-1][3]
                == 41.52
            )
            previous_route = {
                "client": editor,
                "epoch": 9,
                "base": 8,
                "operation": str(uuid4()),
                "restore": 3,
            }
            assert (
                api.post(seat_path + "/commit", json=previous_route)
                .raise_for_status()
                .json()["revision"]
                == 9
            )
            restored_seat = api.get(seat_path).raise_for_status().json()
            assert restored_seat["brief"] is None
            assert restored_seat["route"] is None and restored_seat["boundary"]["blocked"]
            assert restored_seat["axial"] is None and restored_seat["stop"] is None
            current = api.get(path).raise_for_status().json()
            assert current["revision"] == 2
            check(current, 8)
            propose(api, current, 2, 7)
            propose(api, current, 3, 9)
            reset = {
                "base": 2,
                "epoch": 4,
                "client": editor,
                "operation": str(uuid4()),
                "restore": 1,
            }
            assert api.post(path + "/commit", json=reset).raise_for_status().json()["revision"] == 3
            check(api.get(path).raise_for_status().json(), 6)
            restored = api.get(path + "/files/3/single/design.sc").raise_for_status().content
            assert original == restored
            tasks_url = seat_path + "/tasks"
            initial = {
                "base": 9,
                "client": editor,
                "epoch": 10,
                "conditions": {"clearance": 1, "maximum": 85, "stroke": 2, "preference": "short"},
                "changes": patch,
            }
            pending = (
                api.post(brief_url, json={**initial, "action": "check"}).raise_for_status().json()
            )
            to_keep = {
                **initial,
                "title": "主线取轴",
                "operation": str(uuid4()),
                "proof": pending["proof"],
            }
            first = api.post(tasks_url, json=to_keep).raise_for_status().json()
            assert len(first["missing"]) == 2
            assert api.get(seat_path).raise_for_status().json() == restored_seat

        # Another session opens an incomplete task and supplies the remaining terms.
        with service(settings, image) as api:
            assert api.post(tasks_url, json=to_keep).raise_for_status().json()["replayed"]
            data = api.get(tasks_url).raise_for_status().json()
            assert data["revision"] == 9 and len(data["tasks"]) == 1
            task = data["tasks"][0]
            assert task["ref"] == first["ref"] and task["changes"] == patch
            fresh = {
                "base": 9,
                "client": str(uuid4()),
                "epoch": 1,
                "conditions": task["conditions"],
                "changes": task["changes"],
                "task": task["ref"],
            }
            reread = (
                api.post(brief_url, json={**fresh, "action": "check"}).raise_for_status().json()
            )
            assert reread["synced"] and reread["result"]["best"] is None
            turn_url = seat_path + "/dialogue"
            turn = {**fresh, "proof": reread["proof"], "choice": "nominal"}

            def ask(text):
                return api.post(turn_url, json={**turn, "text": text}).raise_for_status().json()

            assert "量测组" in ask("还差谁的条件")["message"]
            pending_source = ask("折边 -0.2 至 +0.1 mm")
            turn["pending"] = pending_source["pending"]
            for text in (
                "量测组 H01-B",
                "机械组 MT-02 端面定位 -0.1 至 +0.2 mm",
                "退销别动，上限收紧到 84.7 呢",
                "更正，上限改回 85 mm",
            ):
                response = ask(text)
                assert response["kind"] == "trial"
                trial = response["trial"]
                ctx = trial["result"]["context"]
                assert ctx["requirements"]["stroke"] == 2
                fresh.update(conditions=ctx["requirements"], changes=ctx["amendment"]["changes"])
                turn = {**fresh, "proof": trial["proof"], "choice": response["focus"]}
                if ctx["requirements"]["maximum"] == 84.7:
                    assert trial["result"]["best"] is None
                    why = ask("为什么不能用")
                    assert "超出 0.1 mm" in why["message"]
                    assert why["probe"]["pose"]["gap"] == 0.95
            assert not trial["synced"] and trial["result"]["best"] == "short"
            assert api.get(tasks_url).raise_for_status().json() == data
            assert api.get(seat_path).raise_for_status().json() == restored_seat
            assert (
                api.post(turn_url, json={**turn, "text": "保存", "action": "keep"}).status_code
                == 422
            )
            keep = {
                **fresh,
                "operation": str(uuid4()),
                "title": "主线取轴",
                "proof": trial["proof"],
            }
            saved = api.post(tasks_url, json=keep).raise_for_status().json()
            assert not saved["missing"] and saved["ref"]["version"] == 2
            assert api.post(turn_url, json={**turn, "text": "依据是什么"}).status_code == 409
            assert api.post(brief_url, json={**fresh, "action": "check"}).status_code == 409
            prepare = {
                **fresh,
                "task": saved["ref"],
                "proof": saved["proof"],
                "action": "prepare",
                "concept_only": True,
                "choice": "short",
            }
            candidate = api.post(brief_url, json=prepare).raise_for_status().json()
            adopted = {
                "base": 9,
                "client": fresh["client"],
                "epoch": 1,
                "operation": str(uuid4()),
                "candidate": candidate["candidate"],
            }
            assert (
                api.post(seat_path + "/commit", json=adopted).raise_for_status().json()["revision"]
                == 10
            )
        with service(settings, image) as api:
            assert (
                api.post(seat_path + "/commit", json=adopted).raise_for_status().json()["replayed"]
            )
            current = api.get(seat_path).raise_for_status().json()
            assert try_placement(api, 1).status_code == 409
            assert api.get(archive).raise_for_status().json()["items"] == [old_trial]
            archived = api.get(archive + "/" + old_trial["ref"]["id"]).raise_for_status().json()
            assert archived["head"] == 10 and archived["state"]["revision"] == 1
            assert archived["state"]["stop"] is None and archived["report"] == placed
            assert try_placement(api, 1, meta=meta_first).raise_for_status().json()["replayed"]
            checked_ext = try_placement(api, 10, x=27).raise_for_status()
            ext = checked_ext.json()
            meta_retry = {
                **meta_first,
                "operation": str(uuid4()),
                "title": "新路线",
                "parent": old_trial["ref"],
                "proof": checked_ext.headers["X-Cad-Report"],
            }
            updated = (
                try_placement(api, 10, x=27, meta=meta_retry).raise_for_status().json()["item"]
            )
            assert updated["parent"] == old_trial["ref"]
            assert ext["axisChain"] == "unverified"
            assert ext["station"]["adopted"] and ext["station"]["target"] == 1
            assert ext["station"]["points"] == current["route"]["detour"]["points"]
            assert len(ext["segments"]) == 4 and len(ext["samples"]) == 5
            assert all(seg["meets"] for seg in ext["segments"])
            assert {"guide", "pin", "retracted"} <= ext["installed"].keys()
            assert api.get(seat_path).raise_for_status().json() == current
            exterior = try_placement(api, 10, x=27, outer=True).raise_for_status()
            outer_meta = {
                **meta_first,
                "operation": str(uuid4()),
                "title": "外侧薄耳",
                "issue": "H01-OUT",
                "proof": exterior.headers["X-Cad-Report"],
            }
            outer = (
                try_placement(api, 10, x=27, outer=True, meta=outer_meta)
                .raise_for_status()
                .json()["item"]
            )
            compare_url = seat_path + "/incoming/compare"
            compare_args = {
                "base": 10,
                "sameDatum": True,
                "before": outer["ref"],
                "after": old_trial["ref"],
                "reference": "after",
            }
            compared = api.post(compare_url, json=compare_args).raise_for_status().json()
            diff = compared["result"]
            assert compared["state"]["revision"] == 10
            assert diff["added"] == diff["removed"] == 56
            assert diff["plus"][0]["overlap"] == {"leg-2": 8}
            assert (
                len(diff["positions"]) == 4
                and diff["positions"][2]["after"]["status"] == "interference"
            )
            assert diff["before"]["station"]["target"] == 1 and diff["after"]["station"]["stop"]
            solve_url = seat_path + "/incoming/adjust"
            request = {
                "comparison": compare_args,
                "basis": diff["basis"],
                "instruction": "取轴净空至少 1 mm",
                "source": "工位目标",
                "permission": "布置 M02",
                "authorized": True,
                "direction": "+X",
                "limit": "2",
                "step": "1",
            }
            assert api.post(solve_url, json={**request, "instruction": "0.9 mm"}).status_code == 422
            solution = api.post(solve_url, json=request).raise_for_status().json()
            assert solution["recommended"] == 2
            assert solution["refinement"] == {"from": 1, "deficit": 0.5, "offset": 1.5}
            zero, short, right = solution["options"]
            assert "leg-2" in zero["issues"] and "leg-2" in short["issues"]
            assert right["eligible"] and len(right["report"]["segments"]) == 4
            assert len(right["report"]["installed"]) == 6 and right["minimum"] == 1.5
            fixed = try_placement(api, 10, x=43.5).raise_for_status()
            neighbor = (
                try_placement(
                    api,
                    10,
                    x=43.5,
                    meta={
                        **meta_first,
                        "operation": str(uuid4()),
                        "title": "固定邻件",
                        "issue": "H01-D",
                        "proof": fixed.headers["X-Cad-Report"],
                    },
                )
                .raise_for_status()
                .json()["item"]
            )
            guard = {
                "ref": neighbor["ref"],
                "clearance": "1",
                "source": "安装边界 K03",
                "confirmed": True,
            }
            # Same bytes on an earlier station are insufficient for a fixed reference.
            old_guard = {**guard, "ref": old_trial["ref"]}
            args = {**compare_args, "after": updated["ref"]}
            comparison = api.post(compare_url, json=args).raise_for_status().json()
            outdated = {
                **request,
                "comparison": args,
                "basis": comparison["result"]["basis"],
                "neighbors": [old_guard],
            }
            stale = api.post(solve_url, json=outdated)
            assert stale.status_code == 409 and "固定邻件" in stale.json()["detail"]
            request = {**request, "neighbors": [guard]}
            solution = api.post(solve_url, json=request).raise_for_status().json()
            assert solution["recommended"] == solution["withoutNeighbors"] == 2
            assert solution["options"][2]["neighbors"][0]["gap"] == 1
            assert solution["neighbors"][0]["item"]["ref"] == neighbor["ref"]
            assert solution["neighbors"][0]["report"]["sha256"] == old_trial["placement"]["sha256"]
            assert solution["neighborMeshes"][0]["faces"]
            # Move the nominal point within the original license, without
            # relaxing the clearance at the immutable right-hand instance.
            baseline = solution
            dev = {
                "datum": "安装面 A",
                "axis": "+X",
                "low": "-0.1",
                "high": "+0.1",
                "scope": "actual",
                "source": "装配 P04",
                "confirmed": True,
            }
            request = {**request, "deviation": dev, "manual": "1.75"}
            solution = api.post(solve_url, json=request).raise_for_status().json()
            assert solution["recommended"] == 2 and solution["options"][2]["offset"] == 1.75
            check_interval = solution["options"][2]["deviation"]
            assert check_interval["status"] == "pass" and len(check_interval["checks"]) == 16
            assert solution["options"][3]["deviation"]["status"] == "outside"
            assert baseline["receipt"] != solution["receipt"]
            travel = {
                "stage": "seated",
                "source": "调节工序 S06",
                "clearance": "1",
                "confirmed": True,
            }
            request = {**request, "travel": travel}
            solution = api.post(solve_url, json=request).raise_for_status().json()
            assert solution["terminalRecommended"] == solution["recommended"] == 2
            move = solution["options"][2]["travel"]
            assert move["status"] == "pass" and move["distance"] == 1.75
            assert move["id"] == "neighbor-0" and move["lower"] == pytest.approx(1.249999)
            assert {c["id"] for c in move["checks"]} == {
                "site-seat",
                "site-base",
                "site-shaft",
                "site-guide",
                "site-pin",
                "neighbor-0",
            }
            assert solution["options"][2]["deviation"] == check_interval
            sight = {
                "target": "seated-od",
                "x": "0",
                "y": "6",
                "z": "3",
                "axis": "+Y",
                "yLow": "-2",
                "yHigh": "2",
                "near": "3",
                "far": "7",
                "source": "检测方案 Q08",
                "confirmed": True,
            }
            request = {**request, "sight": sight}
            solution = api.post(solve_url, json=request).raise_for_status().json()
            assert solution["mechanicalRecommended"] == solution["recommended"] == 2
            ray = solution["options"][2]["sight"]
            assert ray["status"] == "pass" and ray["proof"] == "nested" and len(ray["samples"]) == 3
            assert ray["direction"] == [-1, 0, 0]
            assert all(
                {b["id"] for b in p["channels"]}
                == {"head", "neighbor-0", "site-seat", "site-base", "site-guide", "site-pin"}
                for p in ray["samples"]
            )
            assert ray["samples"][0]["origin"] == pytest.approx([20.75, 0, 63])
            assert ray["samples"][2]["distance"] - ray["samples"][1]["distance"] == pytest.approx(
                0.2
            )
            keep = {
                "request": request,
                "receipt": solution["receipt"],
                "selected": 2,
                "operation": str(uuid4()),
                "title": "B 试移",
                "confirmed": True,
            }
            adjusted = api.post(solve_url + "/save", json=keep).raise_for_status().json()["item"]
            assert adjusted["parent"] == old_trial["ref"] and adjusted["placement"]["x"] == 26.75
            combined = {k: v for k, v in request.items() if k != "sight"}
            combined["inspection"] = {
                "mode": "same",
                "source": "分工纪要 M12",
                "confirmed": True,
                "tasks": [
                    {"code": "P01", "revision": "R1", "owner": "A", "sight": sight},
                    {
                        "code": "P02",
                        "revision": "R2",
                        "owner": "either",
                        "sight": {
                            **sight,
                            "x": "2",
                            "yLow": "1",
                            "yHigh": "3",
                            "source": "检测方案 Q09",
                        },
                    },
                ],
            }
            batch = api.post(solve_url, json=combined).raise_for_status().json()
            assert batch["recommended"] == 2
            assert batch["coverage"]["layouts"] == [
                {"station": "A", "index": 2, "codes": ["P01", "P02"]}
            ]
            rays = batch["options"][2]["readings"]
            assert rays[0] == {"code": "P01", **ray}
            assert rays[1]["samples"][0]["origin"] == pytest.approx([20.75, 2, 63])
            assert rays[1]["proof"] == "nested" and all(
                len(s["channels"]) == 6 for s in rays[1]["samples"]
            )
            group_op = {
                **keep,
                "operation": str(uuid4()),
                "title": "两点共用",
                "request": combined,
                "receipt": batch["receipt"],
            }
            grouped = api.post(solve_url + "/save", json=group_op).raise_for_status().json()["item"]
            mount_url = seat_path + "/incoming/carrier"
            req = {
                "review": grouped["ref"],
                "station": "A",
                "headSource": "检测头接口 H12",
                "baseSource": "支架布置 F03",
                "interface": "rear-x-5",
                "pad": "base-top-30",
                "joint": "face-pad",
                "outside": "40",
                "bearing": "5",
                "wall": "6",
                "toe": "1.75",
                "confirmed": True,
            }
            blocked = api.post(mount_url, json=req).raise_for_status().json()
            assert not blocked["nominal"] and blocked["geometry"]["issues"] == ["neighbor"]
            assert blocked["geometry"]["contacts"]["neighbor"]["volume"] == 215.456307
            narrow = api.post(mount_url, json={**req, "wall": "4"}).raise_for_status().json()
            assert narrow["geometry"]["contacts"]["neighbor"]["gap"] == 0.75
            assert not narrow["nominal"] and narrow["suggestion"] is None
            # A distinct layout E with a different immutable reference. Layout D stays blocked.
            alt = try_placement(api, 10, x=46).raise_for_status()
            e = (
                try_placement(
                    api,
                    10,
                    x=46,
                    meta={
                        **meta_first,
                        "operation": str(uuid4()),
                        "title": "布置 E 固定邻件",
                        "issue": "H01-E",
                        "proof": alt.headers["X-Cad-Report"],
                    },
                )
                .raise_for_status()
                .json()["item"]
            )
            alt_request = {
                **combined,
                "neighbors": [{**guard, "ref": e["ref"], "source": "布置 E 边界 K04"}],
            }
            other = api.post(solve_url, json=alt_request).raise_for_status().json()
            keep_e = {
                **group_op,
                "operation": str(uuid4()),
                "title": "布置 E 双测点",
                "request": alt_request,
                "receipt": other["receipt"],
            }
            layout_e = api.post(solve_url + "/save", json=keep_e).raise_for_status().json()["item"]
            spec = {**req, "review": layout_e["ref"], "baseSource": "布置 E 基座 F04"}
            candidate = api.post(mount_url, json=spec).raise_for_status().json()
            geom = candidate["geometry"]
            assert candidate["nominal"] and candidate["pose"]["base"] == 10 and not geom["issues"]
            assert geom["contacts"]["neighbor"]["gap"] == 1.25
            assert len(geom["segments"]) == 4 and all(leg["meets"] for leg in geom["segments"])
            assert [r["code"] for r in geom["rays"]] == ["P01", "P02"]
            handoff = {"request": spec, "receipt": candidate["receipt"]}
            packed = api.post(mount_url + "/export", json=handoff).raise_for_status().content
            # V10 +X with an upstream assembly tolerance, two duties and a fixed neighbor.
            from test_chain import terms

            chain = seat_path + "/incoming/chain"
            basis = terms(handoff)

            def chain_request(inputs):
                preview = (
                    api.post(chain + "/preview", json={"basis": inputs, "x": 26.75})
                    .raise_for_status()
                    .json()
                )
                return {
                    "basis": inputs,
                    "choice": "proposal",
                    "preview": preview["digest"],
                    "confirmed": True,
                }

            assert (
                api.post(chain, json=chain_request({**basis, "mount": "0.05"})).status_code == 422
            )
            design = chain_request(basis)
            check_chain = api.post(chain, json=design).raise_for_status().json()
            assert check_chain["state"] == "pass", (check_chain["failed"], check_chain["unproven"])
            proposal = check_chain["plan"]["proposal"]
            assert (proposal["wall"], proposal["toe"], proposal["extra"]) == (6, 1.45, 0.65)
            proof = check_chain["proof"]
            assert proof["cases"][1]["seat"]["gap"] == 1.1 and proof["cases"][2]["width"] == 5.1
            assert all(proof["certificates"][f"carrier-leg-{i}"]["safe"] for i in range(4))
            assert proof["certificates"]["carrier-neighbor"]["lower"] == 1.1
            delivery = {"request": design, "receipt": check_chain["receipt"]}
            chain_zip = api.post(chain + "/export", json=delivery).raise_for_status().content
            from test_joint import basis as joint_basis

            joint = seat_path + "/incoming/joint"
            definition = joint_basis(delivery)
            outline = (
                api.post(joint + "/preview", json={"basis": definition, "x": 26.75})
                .raise_for_status()
                .json()
            )
            assert outline["top"]["deficit"] == 3.45 and not outline["blocked"]
            drill = {"basis": definition, "preview": outline["digest"], "confirmed": True}
            joined = api.post(joint, json=drill).raise_for_status().json()
            assert joined["state"] == "pass", (joined["failed"], joined["unproven"])
            assert joined["layout"]["axis"] == 34 and joined["proof"]["protected"] == 85.6
            checks = joined["proof"]["certificates"]
            for feature in ("carrier", "driver0", "driver1"):
                assert all(checks[f"{feature}-leg-{n}"]["safe"] for n in range(4))
            assert [r["code"] for r in joined["proof"]["rays"]] == ["P01", "P02"]
            joint_export = {"request": drill, "receipt": joined["receipt"]}
            bundle = api.post(joint + "/export", json=joint_export).raise_for_status().content
            from test_attitude import CONTROL

            study = {
                "parent": joint_export,
                "control": dict(CONTROL, yaw="0.05", travel="0.01", reserve="0"),
            }
            project_held = api.post(joint + "/attitude", json=study).raise_for_status().json()
            assert project_held["state"] == "pass", project_held["reasons"]
            assert project_held["proof"]["clearances"]["carrier-leg-3"]["safe"]
            from test_performance import BRIEF, vote

            review_url = joint + "/performance"
            review = {
                "parent": joint_export,
                "brief": dict(
                    BRIEF,
                    instruction="量程0mm，保持原工艺",
                    guard="0",
                    travel="0.01",
                    yaw="0.05",
                    bestX="",
                    bestYaw="",
                ),
            }
            evaluated = api.post(review_url, json=review).raise_for_status().json()
            assert evaluated["suggested"] == "keep"
            review["run"] = vote(evaluated, "keep")
            solid = api.post(review_url, json=review).raise_for_status().json()
            assert solid["study"]["state"] == "pass"
            assert solid["study"]["parent"] == project_held["parent"]
            from test_locator import SETUP, approve, members

            live_url = joint + "/locator"
            live_case = {
                "source": solid["sha256"],
                "setup": dict(SETUP, transfer="0.001", grind="0.001", seat="0.001", shift="0.001"),
            }
            live_plan = api.post(live_url, json=live_case).raise_for_status().json()
            assert live_plan["basis"]["revision"] == project_held["revision"]
            assert live_plan["advice"] == "keep"
            live_case["run"] = approve(live_plan)
            live_tool = api.post(live_url, json=live_case).raise_for_status().json()
            assert "block.sc" in members(live_tool)
            assert "leg-3" in live_tool["proof"]["placements"][0]["checks"]
            from test_changes import notice
            from test_changes import verify as verify_change

            project_change = joint + "/changes"
            project_input = {
                "parent": joint_export,
                "confirmed": True,
                "record": {
                    "source": solid["sha256"],
                    "setup": live_case["setup"],
                    "receipt": live_tool["receipt"],
                },
            }
            project_prior = (
                api.post(project_change + "/open", json=project_input).raise_for_status().json()
            )
            project_action = {
                "source": project_prior["source"],
                "action": notice("临时 X 上限 54.05 mm"),
            }
            retain = api.post(project_change, json=project_action).raise_for_status().json()
            assert retain["outcome"] == "keep"
            project_action["run"] = approve(retain)
            retained = api.post(project_change, json=project_action).raise_for_status().json()
            assert "change.json" in verify_change(retained)
            from test_saddle import DESIGN, readback
            from test_saddle import run as accept_saddle

            def carry(url, current, depth="4.5"):
                req = {"source": current["source"], "design": {**DESIGN, "depth": depth}}
                preview = api.post(url, json=req).raise_for_status().json()
                assert not preview["issues"]
                req["run"] = accept_saddle(preview)
                report = api.post(url, json=req).raise_for_status().json()
                files = readback(report)
                assert report["plan"]["parent"] == current["report"]["receipt"]
                assert files["change.json"] == current["record"].encode()
                assert report["proof"]["stop"]["area"] == 10
                return req, report, files

            from test_datum import LEDGE, discover, solve
            from test_datum import accept as bind_position
            from test_passage import A, arguments, survey

            def passage_check(path, base_session, rig):
                import base64
                from zipfile import ZipFile

                a = rig["plan"]
                b = base_session["report"]["plan"]["basis"]
                req = arguments(base_session, a)
                req["pose"].update(base=b["revision"], x=b["skin"] + 7.25, y=a["width"] / 2 - 0.15)
                rough = {**req, "pose": {**req["pose"], "x": 70, "y": 24, "z": 31, "rz": 12}}
                planes = discover(api, rough, A, path=path).raise_for_status().json()
                pairs = [
                    dict(LEDGE[0], rule=f"反向偏置 {req['pose']['x'] - b['base']:.4f} mm"),
                    dict(LEDGE[1], rule=f"反向偏置 {req['pose']['y'] - 24:.4f} mm"),
                    LEDGE[2],
                ]
                located = solve(api, rough, planes, pairs, path).raise_for_status().json()
                assert located["state"] == "located" and all(
                    abs(located["pose"][k] - req["pose"][k]) < 1e-7 for k in located["pose"]
                )
                req = bind_position(rough, located)
                item = survey(api, req, A, path).raise_for_status().json()
                assert item["registration"]["result"] == located
                assert item["advice"] == "resize" and item["after"]["width"] == round(
                    a["width"] - 0.7, 1
                )
                req["run"] = accept_saddle(item)
                report = survey(api, req, A, path).raise_for_status().json()
                assert report["passage"]["review"]["after"]["minimum"] == 0.1
                with ZipFile(BytesIO(base64.b64decode(report["archive"]))) as z:
                    assert len(z.namelist()) == 17
                    assert z.read("reopen.json") == report["ticket"].encode()
                    assert json.loads(z.read("passage.json")) == report["passage"]
                return req, report["ticket"]

            project_tool = joint + "/saddle"
            project_grip, supported, _ = carry(project_tool, retained)
            # This project's carrier lies 1 mm further inboard than the practice example.
            assert retained["report"]["plan"]["space"] == 53.05
            assert supported["plan"]["limit"] == 54.05
            assert supported["plan"]["withdrawn"] == 53.05 and supported["plan"]["reserve"] == 1
            assert "leg-3" in supported["proof"]["checks"]
            project_boundary = joint + "/passage"
            project_trial, _ = passage_check(project_boundary, retained, supported)
            from test_guide import PIN, SHIFTED
            from test_guide import approve as allow_guide
            from test_guide import args as make_guide
            from test_guide import read as read_guide
            from test_guide import solve as locate_guide

            def guide_check(url, session):
                task = make_guide(session["source"])
                native = read_guide(api, task, PIN, path=url).raise_for_status().json()
                assert native["fixed"]["bores"][0]["diameter"] == 2.8
                pose = locate_guide(api, task, task["links"], url).raise_for_status().json()
                assert pose["free"] == 0
                preview = survey(api, task, PIN, url).raise_for_status().json()
                assert (
                    preview["review"]["state"] == "trim"
                    and preview["review"]["after"]["reach"] == 4.8
                )
                full = {**task, "run": allow_guide(preview)}
                confirmed = survey(api, full, PIN, url).raise_for_status().json()
                assert confirmed["report"]["proof"]["omittedDuringSetup"] == ["shank0", "driver0"]
                assert len(confirmed["report"]["proof"]["channels"]) == 2
                return full, confirmed["ticket"]

            from test_guide_choices import accept as select_direction
            from test_guide_choices import job as direction_task

            def compare_directions(url, session):
                params = direction_task(session["source"])
                study = survey(api, params, PIN, url).raise_for_status().json()["comparison"]
                assert study["recommended"] == "-X" and study["order"][0] == "-X"
                variants = {row["axis"]: row for row in study["rows"]}
                assert variants["+X"]["review"]["after"]["reach"] == 4.4
                if url.startswith("/api/practice/"):
                    # Pitch 21 puts this socket at Y=-10.5. The fixed window is asymmetric here.
                    assert variants["-Y"]["review"]["plan"]["placement"]["center"][1] == -10.5
                    assert variants["-Y"]["review"]["after"]["reach"] == 4.9
                    assert "window" in variants["+Y"]["issues"]
                    assert study["order"] == ["-X", "-Y", "+X"]
                else:
                    assert study["order"][1] == "+X"
                full = {**params, "run": select_direction(study, "-X")}
                delivered = survey(api, full, PIN, url).raise_for_status().json()
                proof = delivered["report"]["proof"]
                assert proof["choice"] == full["run"]["witness"]
                assert set(proof["channels"]["P01"]) == {"sweep", "beam", "grip"}
                # The project includes additional protected hardware absent from the exercise.
                fixed = set(session["report"]["proof"]["placements"][0]["checks"]) | {
                    "carrier",
                    "setting0",
                    "setting1",
                }
                assert set(proof["checks"]["beam"]) == fixed
                assert proof["omittedDuringSetup"] == ["shank0", "driver0"]
                expected = fixed - {"shank0", "driver0"}
                assert set(proof["checks"]["grip"]) == set(proof["checks"]["sweep"]) == expected
                assert len(expected) == (10 if url.startswith("/api/practice/") else 16)
                return full, delivered["ticket"]

            project_fit, _ = guide_check(joint + "/guide", retained)
            project_options = joint + "/guide/compare"
            project_selected, _ = compare_directions(project_options, retained)
            for depth, slack in (("5.5", 0), ("5.6", -0.1)):
                probe = (
                    api.post(
                        project_tool,
                        json={"source": retained["source"], "design": {**DESIGN, "depth": depth}},
                    )
                    .raise_for_status()
                    .json()
                )
                assert probe["reserve"] == slack and probe["issues"] == (
                    [] if slack == 0 else ["travel"]
                )
            # Practice has its own immutable inputs, unrelated to this V10 project.
            lesson = api.get("/api/practice").raise_for_status().json()
            ask = {"source": lesson["source"], "instruction": lesson["intents"]["light"]}
            plan = api.post("/api/practice/plan", json=ask).raise_for_status().json()
            assert plan["suggested"]["pitch"] == 21
            trial = {
                **ask,
                "preview": plan["preview"],
                "confirmed": True,
                "pitch": 21,
                "driver": 13,
            }
            assert api.post("/api/practice/check", json={**trial, "depth": 36}).status_code == 422
            exercise = api.post("/api/practice/check", json=trial).raise_for_status().json()
            assert exercise["state"] == "pass" and exercise["archive"]
            summary_url = "/api/practice/assessment"
            brief = {"source": lesson["source"]}
            board = api.post(summary_url, json=brief).raise_for_status().json()
            assert board["initial"] is None
            assert board["variants"]["21"]["history"]["receipt"] == exercise["receipt"]
            assert board["sections"]["32"]["affected"] == ["32"]
            study_ticket = board["tickets"]["21-32"]
            switch_url = "/api/practice/changeover"
            mini = {
                **brief,
                "pitch": 21,
                "diameter": 20,
                "microns": 32,
                "axial": "proxy72",
                "screen": False,
                "mode": "extend",
                "delta": 0,
            }
            original_mini = api.post(switch_url, json=mini).raise_for_status().json()
            shaft_url = "/api/practice/shaft"
            shaft_bytes = api.get(shaft_url + "/sample/32/groove").raise_for_status().content
            shaft_hash = sha256(shaft_bytes).hexdigest()
            shaft_meta = {**brief, "diameter": 32, "sha256": shaft_hash}
            shaft_headers = {
                "X-Cad-Placement": json.dumps(shaft_meta),
                "Content-Type": "application/octet-stream",
            }
            turned = (
                api.post(shaft_url + "/read", headers=shaft_headers, content=shaft_bytes)
                .raise_for_status()
                .json()
            )
            land_query = {
                **shaft_meta,
                "basis": turned["basis"],
                "pitch": 21,
                "microns": 30,
                "screen": False,
                "mode": "extend",
                "delta": 0,
                "target": turned["part"]["lands"][0]["key"],
                "datumKey": turned["part"]["planes"][0]["key"],
                "offset": 0,
            }
            first_land = api.post(shaft_url + "/solve", json=land_query).raise_for_status().json()
            assert first_land["study"]["rays"][1]["hit"] == "other"
            assert first_land["study"]["rays"][1]["range"]["state"] == "inside"
            assert first_land["study"]["window"]["interval"] == [1.5, 8]
            fence_url = "/api/practice/fence"
            fence_req = {
                "trial": land_query,
                "checksum": first_land["checksum"],
                "end": None,
                "access": "both",
                "reach": None,
                "budget": {
                    "mount": 100,
                    "cut": 100,
                    "repeat": 100,
                    "beam": 50,
                    "part": 400,
                    "common": 200,
                },
            }
            fence_case = api.post(fence_url + "/plan", json=fence_req).raise_for_status().json()
            assert fence_case["report"]["reach"] == 7.425
            output_req = {"request": fence_req, "expected": fence_case["fingerprint"]}
            assert (
                api.post(
                    fence_url + "/generate", json={**output_req, "expected": "0" * 64}
                ).status_code
                == 409
            )
            clip = api.post(fence_url + "/generate", json=output_req).raise_for_status().json()
            assert clip["checks"]["topArea"] == 216 and clip["manifest"]["provisional"]
            assert clip["checks"]["placement"]["rotateZ"] == 180
            hold_url = "/api/practice/retainer"
            setup = {
                "length": 11,
                "diameter": 13,
                "setback": 12,
                "drop": 33,
                "drive": "separate",
                "advance": 3,
                "spread": 200,
                "relief": 0.6,
                "thread": True,
            }
            holding = {"parent": output_req, "setup": setup}
            clear = api.post(hold_url + "/plan", json=holding).raise_for_status().json()
            assert clear["report"]["limits"]["length"] == [9.9, 12.7]
            fastener = {"request": holding, "expected": clear["fingerprint"]}
            package = api.post(hold_url + "/generate", json=fastener).raise_for_status().json()
            assert package["manifest"]["screwCount"] == 2 and package["manifest"]["provisional"]
            assert package["checks"]["screws"][0]["toolToFloor"] == 2.5
            records_url = "/api/practice/records"
            recipe = {
                "operation": str(uuid4()),
                "title": "下方工具通道",
                "reason": "原工位保持不动",
                "todo": "复核接杆长度",
                "mode": "new",
                "base": None,
                "job": fastener,
                "view": {"mode": 1, "reverse": True, "index": 6, "picked": "toolA"},
            }
            old_source = (
                api.post(records_url, json={**recipe, "operation": str(uuid4())})
                .raise_for_status()
                .json()["record"]
            )
            workpiece_url = records_url + "/compare"
            adopt_url = records_url + "/adopt"
            examine = {"base": old_source["ref"], "sample": "revision", "selection": None}
            view = api.post(workpiece_url, json=examine).raise_for_status().json()["report"]
            assert view["outcome"] == "choose" and view["proposal"] is None
            assert [c["land"]["name"] for c in view["choices"]] == ["L2", "L4"]
            examine["selection"] = {
                "basis": view["new"]["basis"],
                "target": view["choices"][1]["land"]["key"],
                "end": view["current"]["end"]["key"],
            }
            check = api.post(workpiece_url, json=examine).raise_for_status().json()
            assert check["report"]["proposal"]["reach"] == 16.925
            adopt_command = {
                "operation": str(uuid4()),
                "query": examine,
                "decision": "adopt",
                "title": "换版复核",
                "reason": "测量任务已指定右段 L4",
                "todo": "核实接触面积",
                "expected": check["fingerprint"],
            }
            replacement = (
                api.post(adopt_url, json=adopt_command).raise_for_status().json()["record"]
            )
            assert replacement["revision"] == 2 and replacement["location"]["midY"] == -4.925
            assert replacement["change"]["report"] == check["report"]
            # None of the incoming files are distributed in the runtime image.
            file_root = (
                api.post(records_url, json={**recipe, "operation": str(uuid4())})
                .raise_for_status()
                .json()["record"]
            )
            file_a = local_files.make_inputs()["A"]
            file_view = local_files.check(api, file_root, file_a)
            file_choice = local_files.check(
                api, file_root, file_a, local_files.select(file_view, "L4")
            )
            file_cmd = local_files.adoption(file_choice)
            file_saved = (
                local_files.send(api, file_a, file_cmd, "adopt").raise_for_status().json()["record"]
            )
            assert (
                file_saved["location"]["midY"] == -5.925 and file_saved["report"]["reach"] == 17.925
            )
            assert (
                file_saved["dependencies"]["files"]["workpiece.step"] == sha256(file_a).hexdigest()
            )
            del file_a
            rec = api.post(records_url, json=recipe).raise_for_status().json()["record"]
            assert rec["revision"] == 1 and rec["report"] == clear["report"]
            assert not original_mini["trial"]["inWindow"]
            assert original_mini["trial"]["rays"][0]["hit"] == "shaft"
            assert original_mini["trial"]["other"]["cut"]["margin"] < 0
            assert "shaft" in original_mini["meshes"]
            bypass = api.post(switch_url, json={**mini, "ticket": study_ticket})
            assert bypass.status_code == 422
            comparison22 = (
                api.post("/api/practice/check", json={**trial, "pitch": 22})
                .raise_for_status()
                .json()
            )
            assert comparison22["receipt"] == board["variants"]["22"]["history"]["receipt"]
            assert comparison22["proof"]["contact"] > exercise["proof"]["contact"]
            assert exercise["saved"] == 560.05 and exercise["layout"]["room"] == 1
            held = {"parent": dict(trial, expected=exercise["receipt"]), "control": CONTROL}
            attitude_url = "/api/practice/attitude"
            first = api.post(attitude_url, json=held).raise_for_status().json()
            assert first["state"] == "fail" and first["reasons"] == ["reserve"]
            from server.engine import encoded

            assert first["record"].encode() == encoded(
                {k: v for k, v in first.items() if k not in {"meshes", "record"}}
            )
            assert first["proof"]["critical"] == 1 and first["options"][1]["cap"] == 0.095
            decision_url = "/api/practice/performance"
            decision = {"parent": held["parent"], "brief": BRIEF}
            proposal = api.post(decision_url, json=decision).raise_for_status().json()
            assert proposal["suggested"] == "x" and proposal["limits"]["x"]["guarded"] == 340
            decision["run"] = vote(proposal, "pair")
            chosen = api.post(decision_url, json=decision).raise_for_status().json()
            assert (
                chosen["study"]["state"] == "pass" and chosen["study"]["control"]["yaw"] == "0.1716"
            )
            decision["run"]["expected"] = chosen["sha256"]
            tool_url = "/api/practice/locator"
            tool_case = {"source": chosen["sha256"], "setup": SETUP}
            tool_plan = api.post(tool_url, json=tool_case).raise_for_status().json()
            assert tool_plan["basis"]["pitch"] == 21 and tool_plan["advice"] == "pair"
            tool_case["run"] = approve(tool_plan)
            tool = api.post(tool_url, json=tool_case).raise_for_status().json()
            assert "block.step" in members(tool)
            change_url = "/api/practice/changes"
            initial = {
                "parent": decision["parent"],
                "record": {"source": chosen["sha256"], "setup": SETUP, "receipt": tool["receipt"]},
                "confirmed": True,
            }
            baseline = api.post(change_url + "/open", json=initial).raise_for_status().json()
            change = {"source": baseline["source"], "action": notice()}
            proposal = api.post(change_url, json=change).raise_for_status().json()
            assert proposal["outcome"] == "reshape"
            change["run"] = approve(proposal)
            revision = api.post(change_url, json=change).raise_for_status().json()
            assert "change.json" in verify_change(revision)
            assert revision["report"]["revision"]["room"] == 2.5
            saddle_url = "/api/practice/saddle"
            grip, placed, saddle_files = carry(saddle_url, revision, "4")
            assert placed["proof"]["joints"]["setting0"]["area"] == 16
            boundary = "/api/practice/passage"
            boundary_trial, passage_ticket = passage_check(boundary, revision, placed)
            pin_url = "/api/practice/guide"
            temp_pin, pin_ticket = guide_check(pin_url, revision)
            options = pin_url + "/compare"
            selected, direction_ticket = compare_directions(options, revision)
            assert api.get(seat_path).raise_for_status().json() == current
            assert current["brief"]["task"] == saved["ref"] and current["axial"]["minimum"] == 1.05
            assert api.get(tasks_url).raise_for_status().json()["tasks"][0]["active"]
            assert (
                verify(BytesIO(api.get(seat_path + "/handoff/10").raise_for_status().content))[-1][
                    3
                ]
                == 41.52
            )
            undo = {
                "client": fresh["client"],
                "epoch": 2,
                "operation": str(uuid4()),
                "base": 10,
                "restore": 9,
            }
            assert (
                api.post(seat_path + "/commit", json=undo).raise_for_status().json()["revision"]
                == 11
            )
            card = api.get(tasks_url).raise_for_status().json()["tasks"][0]
            assert not card["active"] and card["lastUsed"] == 10 and not card["delta"]
        with service(settings, image) as api:
            reopened_assessment = (
                api.post(summary_url, json={**brief, "ticket": study_ticket})
                .raise_for_status()
                .json()
            )
            assert reopened_assessment == {**board, "initial": {"pitch": 21, "microns": 32}}
            assert api.post(shaft_url + "/solve", json=land_query).status_code == 409
            assert api.post(fence_url + "/generate", json=output_req).status_code == 409
            assert api.post(hold_url + "/generate", json=fastener).status_code == 409
            history_item = api.get(records_url + "/" + rec["ref"]["id"]).raise_for_status().json()
            assert (
                history_item == rec and api.get(records_url).json()["items"][0]["ref"] == rec["ref"]
            )
            # The history view must not warm up the session or silently accept the old job.
            assert api.post(hold_url + "/generate", json=fastener).status_code == 409
            # The client gives only an immutable reference. No upload before cold re-open or export.
            local_state = (
                api.post(records_url + "/reopen", json=file_saved["ref"]).raise_for_status().json()
            )
            assert (
                local_state["record"] == file_saved
                and local_state["design"]["report"] == file_saved["report"]
            )
            assert local_state["parent"]["report"]["target"]["name"] == "L4"
            local_job = {
                "request": file_saved["report"]["request"],
                "expected": file_saved["fingerprint"],
            }
            local_delivery = (
                api.post(
                    records_url + "/generate",
                    json={"base": file_saved["ref"], "job": local_job},
                    timeout=210,
                )
                .raise_for_status()
                .json()
            )
            assert (
                local_delivery["manifest"]["sha256"]["jaw.step"]
                != package["manifest"]["sha256"]["jaw.step"]
            )
            assert (
                local_delivery["manifest"]["sha256"]["screw.step"]
                == package["manifest"]["sha256"]["screw.step"]
            )
            assert [s["xyz"] for s in local_delivery["checks"]["screws"]] == [
                [-6, -19.5, 9],
                [6, -19.5, 9],
            ]
            file_b = local_files.make_inputs()["B"]
            file_view = local_files.check(api, file_saved, file_b)
            assert file_view["report"]["original"]["center"][1] == -5.925
            file_choice = local_files.check(
                api, file_saved, file_b, local_files.select(file_view, "L2")
            )
            file_next = local_files.accept(api, file_b, file_choice)
            assert file_next["base"] == file_saved["ref"] and file_next["revision"] == 3
            assert file_next["report"]["reach"] == 6.55 and file_next["location"]["midY"] == 5.45
            assert (
                api.post(records_url + "/reopen", json=file_next["ref"])
                .raise_for_status()
                .json()["record"]
                == file_next
            )
            assert api.get(records_url + "/" + file_root["ref"]["id"]).json() == file_root
            assert api.get(records_url + "/" + replacement["ref"]["id"]).json() == replacement
            changed_job = {
                "request": replacement["report"]["request"],
                "expected": replacement["fingerprint"],
            }
            assert api.post(hold_url + "/generate", json=changed_job).status_code == 409
            changed = (
                api.post(records_url + "/reopen", json=replacement["ref"]).raise_for_status().json()
            )
            assert (
                changed["design"]["report"] == replacement["report"]
                and changed["record"] == replacement
            )
            assert changed["parent"]["report"]["target"]["name"] == "L4"
            assert api.post(adopt_url, json=adopt_command).raise_for_status().json()["replayed"]
            assert (
                api.post(adopt_url, json={**adopt_command, "operation": str(uuid4())}).status_code
                == 409
            )
            delivered = (
                api.post(
                    records_url + "/generate", json={"base": replacement["ref"], "job": changed_job}
                )
                .raise_for_status()
                .json()
            )
            assert (
                delivered["manifest"]["sha256"]["screw.step"]
                == package["manifest"]["sha256"]["screw.step"]
            )
            assert (
                delivered["manifest"]["sha256"]["jaw.step"]
                != package["manifest"]["sha256"]["jaw.step"]
            )
            assert [s["xyz"] for s in delivered["checks"]["screws"]] == [
                [-6, -19.5, 9],
                [6, -19.5, 9],
            ]
            assert api.get(records_url + "/" + old_source["ref"]["id"]).json() == old_source
            resumed = api.post(records_url + "/reopen", json=rec["ref"]).raise_for_status().json()
            assert resumed["record"] == rec and resumed["design"]["report"] == clear["report"]
            assert resumed["parent"]["report"] == fence_case["report"]
            assert api.post(records_url, json=recipe).raise_for_status().json()["replayed"]
            next_setup = {**setup, "drive": "together", "diameter": 11.5}
            adjustment = {"base": rec["ref"], "setup": next_setup}
            revised = api.post(records_url + "/revise", json=adjustment).raise_for_status().json()
            assert revised["delta"]["affected"] == ["tool"]
            cont = {
                **recipe,
                "mode": "append",
                "operation": str(uuid4()),
                "base": rec["ref"],
                "job": {
                    "request": revised["report"]["request"],
                    "expected": revised["fingerprint"],
                },
            }
            saved = api.post(records_url, json=cont).raise_for_status().json()["record"]
            assert saved["revision"] == 2 and saved["delta"] == revised["delta"]
            assert (
                api.post(records_url, json={**cont, "operation": str(uuid4())}).status_code == 409
            )
            after = (
                api.post(records_url + "/generate", json={"base": saved["ref"], "job": cont["job"]})
                .raise_for_status()
                .json()
            )
            assert after["checks"]["screws"][0]["toolToNeighbor"] == 0.5
            for name in ("jaw.step", "screw.step"):
                assert after["manifest"]["sha256"][name] == package["manifest"]["sha256"][name]
            assert api.get(records_url + "/" + rec["ref"]["id"]).json() == rec
            restored_land = (
                api.post(shaft_url + "/read", headers=shaft_headers, content=shaft_bytes)
                .raise_for_status()
                .json()
            )
            assert restored_land["basis"] == turned["basis"]
            same = api.post(fence_url + "/plan", json=fence_req).raise_for_status().json()
            assert (
                same["fingerprint"] == fence_case["fingerprint"]
                and same["report"] == fence_case["report"]
            )
            rebuilt = api.post(fence_url + "/generate", json=output_req).raise_for_status().json()
            assert rebuilt["checks"] == clip["checks"]
            restored = api.post(hold_url + "/plan", json=holding).raise_for_status().json()
            assert (
                restored["report"] == clear["report"]
                and restored["fingerprint"] == clear["fingerprint"]
            )
            replay = api.post(hold_url + "/generate", json=fastener).raise_for_status().json()
            assert replay["checks"] == package["checks"]
            for item in ("jaw.step", "screw.step"):
                assert replay["manifest"]["sha256"][item] == package["manifest"]["sha256"][item]
            thin = {**holding, "setup": {**setup, "relief": 1}}
            too_thin = api.post(hold_url + "/plan", json=thin).raise_for_status().json()["report"]
            assert too_thin["issues"] == ["engagement"]
            assert too_thin["limits"]["length"] is too_thin["limits"]["suggested"] is None
            narrow_band = {**holding, "setup": {**setup, "drop": 30.201}}
            limited = api.post(hold_url + "/plan", json=narrow_band).raise_for_status().json()
            limits = limited["report"]["limits"]
            assert limits["length"] == [9.9, 9.901] and limits["suggested"] == 9.9
            narrow_band["setup"]["length"] = limits["suggested"]
            fixed = api.post(hold_url + "/plan", json=narrow_band).raise_for_status().json()
            assert not fixed["report"]["issues"]
            dual = {**holding, "setup": {**setup, "drive": "together"}}
            both = api.post(hold_url + "/plan", json=dual).raise_for_status().json()
            assert both["report"]["issues"] == ["adjacent"]
            assert (
                api.post(
                    hold_url + "/generate", json={"request": dual, "expected": both["fingerprint"]}
                ).status_code
                == 422
            )
            assert (
                rebuilt["manifest"]["sha256"]["fence.step"]
                == clip["manifest"]["sha256"]["fence.step"]
            )
            refused = (
                api.post(fence_url + "/plan", json={**fence_req, "reach": 10.5})
                .raise_for_status()
                .json()
            )
            assert refused["report"]["issues"] == ["outside"]
            assert refused["report"]["poses"][1]["rays"][1]["hit"] == "other"
            assert (
                api.post(shaft_url + "/solve", json=land_query).raise_for_status().json()
                == first_land
            )
            shifted_land = (
                api.post(shaft_url + "/solve", json={**land_query, "offset": 4.75})
                .raise_for_status()
                .json()
            )
            assert all(ray["hit"] == "target" for ray in shifted_land["study"]["rays"])
            assert api.post(switch_url, json=mini).raise_for_status().json() == original_mini
            revise = {**mini, "delta": 5.645, "screen": True}
            mimic = api.post(switch_url, json=revise).raise_for_status().json()
            assert mimic["trial"]["inWindow"] and mimic["trial"]["other"]["inWindow"]
            assert mimic["trial"]["rays"][1]["hit"] == "screen"
            assert api.post(switch_url, json={**mini, "moveHead": 6}).status_code == 422
            assert (
                api.post(summary_url, json={**brief, "ticket": study_ticket + "!"}).status_code
                == 409
            )
            reopened = api.get(archive + "/" + updated["ref"]["id"]).raise_for_status().json()
            assert reopened["head"] == 11 and reopened["state"]["revision"] == 10
            assert reopened["report"] == ext and reopened["state"]["stop"] == current["stop"]
            assert reopened["comparison"]["item"] == old_trial
            assert len(reopened["comparison"]["report"]["segments"]) == 1
            assert len(reopened["report"]["segments"]) == 4
            assert api.get(seat_path).json()["revision"] == 11
            assert api.post(compare_url, json=compare_args).status_code == 409
            assert api.post(solve_url, json=request).status_code == 409
            assert (
                api.post(solve_url + "/save", json={**keep, "operation": str(uuid4())}).status_code
                == 409
            )
            assert api.post(solve_url + "/save", json=keep).raise_for_status().json()["replayed"]
            prior = api.get(archive + "/" + adjusted["ref"]["id"]).raise_for_status().json()
            assert prior["head"] == 11 and prior["item"] == adjusted
            assert prior["neighborMeshes"][0]["edges"]
            assert prior["item"]["adjustment"]["neighbors"][0]["item"]["ref"] == neighbor["ref"]
            assert prior["item"]["adjustment"]["receipt"] == solution["receipt"]
            assert prior["item"]["adjustment"]["deviation"] == check_interval
            assert prior["item"]["adjustment"]["travel"] == move
            assert prior["item"]["adjustment"]["request"]["travel"] == travel
            assert prior["item"]["adjustment"]["request"]["sight"] == sight
            assert prior["item"]["adjustment"]["sight"] == ray
            assert api.post(mount_url, json=spec).status_code == 409
            assert api.post(mount_url + "/export", json=handoff).status_code == 409
            again = api.post(mount_url + "/reopen", content=packed).raise_for_status().json()
            assert again == {**candidate, "head": 11}
            assert api.post(chain, json=design).status_code == 409
            assert api.post(chain + "/export", json=delivery).status_code == 409
            reread = api.post(chain + "/reopen", content=chain_zip).raise_for_status().json()
            assert reread == {**check_chain, "head": 11}
            assert api.post(joint, json=drill).status_code == 409
            assert api.post(joint + "/export", json=joint_export).status_code == 409
            assert api.post(joint + "/attitude", json=study).status_code == 409
            assert api.post(review_url, json=review).status_code == 409
            assert api.post(live_url, json=live_case).status_code == 409
            assert api.post(tool_url, json=tool_case).status_code == 409
            assert api.post(project_tool, json=project_grip).status_code == 409
            assert api.post(saddle_url, json=grip).status_code == 409
            assert survey(api, project_fit, PIN, joint + "/guide").status_code == 409
            assert survey(api, temp_pin, PIN, pin_url).status_code == 409
            assert survey(api, project_selected, PIN, project_options).status_code == 409
            assert survey(api, selected, PIN, options).status_code == 409
            assert survey(api, project_trial, A, project_boundary).status_code == 409
            assert survey(api, boundary_trial, A, boundary).status_code == 409
            assert api.post(project_change, json=project_action).status_code == 409
            assert api.post(change_url, json=change).status_code == 409
            assert api.post(project_change + "/open", json=project_input).status_code == 409
            resume = {**initial, "record": json.loads(revision["record"])}
            revisited = api.post(change_url + "/open", json=resume).raise_for_status().json()
            assert revisited["source"] == revision["source"]
            assert revisited["report"]["receipt"] == revision["report"]["receipt"]
            assert "archive" not in revisited["report"]
            _, restored_grip, new_files = carry(saddle_url, revisited, "4")
            assert restored_grip["receipt"] == placed["receipt"]
            for name in ("setting.json", "saddle.step", "saddle.json"):
                assert saddle_files[name] == new_files[name]
            resumed = (
                api.post(
                    pin_url + "/open",
                    json={"parent": initial["parent"], "confirmed": True, "ticket": pin_ticket},
                )
                .raise_for_status()
                .json()
            )
            assert "report" not in resumed
            moved_pin = make_guide(resumed["session"]["source"], SHIFTED, "T02")
            found = (
                read_guide(api, moved_pin, SHIFTED, resumed["reference"], pin_url)
                .raise_for_status()
                .json()
            )
            assert found["history"]["state"] == "matched"
            moved_pin["links"] = found["history"]["links"]
            candidate = survey(api, moved_pin, SHIFTED, pin_url).raise_for_status().json()
            assert candidate["review"]["after"]["rail"]["path"]["lower"] == 0.2
            restored = (
                api.post(
                    pin_url + "/open",
                    json={
                        "parent": initial["parent"],
                        "ticket": direction_ticket,
                        "confirmed": True,
                    },
                )
                .raise_for_status()
                .json()
            )
            assert "report" not in restored and restored["last"] == "-X"
            next_params = direction_task(restored["session"]["source"], SHIFTED)
            refs = (
                read_guide(api, next_params, SHIFTED, restored["reference"], pin_url)
                .raise_for_status()
                .json()
            )
            assert refs["history"]["state"] == "matched"
            next_params["links"] = refs["history"]["links"]
            next_params["edition"] = "T02"
            follow = (
                survey(api, next_params, SHIFTED, options).raise_for_status().json()["comparison"]
            )
            assert follow["recommended"] == "-X"
            assert follow["preview"] != selected["run"]["preview"]
            reopened_passage = (
                api.post(
                    boundary + "/open",
                    json={"parent": initial["parent"], "ticket": passage_ticket, "confirmed": True},
                )
                .raise_for_status()
                .json()
            )
            assert (
                reopened_passage["reference"] == json.loads(passage_ticket)["previous"]
                and "passage" not in reopened_passage
            )
            old = reopened_passage["datum"]
            restored_input = reopened_passage["request"]
            current = (
                discover(api, restored_input, A, old["reference"], boundary)
                .raise_for_status()
                .json()
            )
            assert current["history"]["state"] == "same"
            aligned = (
                solve(
                    api,
                    restored_input,
                    current,
                    current["history"]["options"][0]["pairs"],
                    boundary,
                )
                .raise_for_status()
                .json()
            )
            assert aligned["state"] == "located"
            updated = bind_position(restored_input, aligned, old["reference"])
            rechecked = survey(api, updated, A, boundary).raise_for_status().json()
            assert rechecked["registration"]["history"] == current["history"]
            assert rechecked["advice"] == "keep" and rechecked["before"]["minimum"] == 0.1
            again = api.post(attitude_url, json=held).raise_for_status().json()
            assert again["proof"] == first["proof"] and again["receipt"] == first["receipt"]
            restored = api.post(decision_url, json=decision).raise_for_status().json()
            assert restored["record"] == chosen["record"] and restored["sha256"] == chosen["sha256"]
            setting = api.post(tool_url, json=tool_case).raise_for_status().json()
            assert setting["receipt"] == tool["receipt"]
            assert setting["proof"] == tool["proof"] and "block.sc" in members(setting)
            controlled = (
                api.post(attitude_url, json=dict(held, control=dict(CONTROL, yaw="0.095")))
                .raise_for_status()
                .json()
            )
            assert controlled["state"] == "pass" and controlled["receipt"] != again["receipt"]
            assert api.post(joint + "/reopen", content=chain_zip).status_code == 409
            assert api.post(chain + "/reopen", content=bundle).status_code == 409
            history = api.post(joint + "/reopen", content=bundle).raise_for_status().json()
            assert history == {**joined, "head": 11}
            replay = (
                api.post("/api/practice/check", json={**trial, "expected": exercise["receipt"]})
                .raise_for_status()
                .json()
            )
            assert replay["state"] == "pass" and replay["proof"] == exercise["proof"]
            assert replay["chain"] == exercise["chain"] and replay["receipt"] == exercise["receipt"]
            assert api.post(chain + "/reopen", content=packed).status_code == 409
            assert api.get(seat_path).json()["revision"] == 11
            assert api.post(solve_url, json=combined).status_code == 409
            assert (
                api.post(
                    solve_url + "/save", json={**group_op, "operation": str(uuid4())}
                ).status_code
                == 409
            )
            assert (
                api.post(solve_url + "/save", json=group_op).raise_for_status().json()["replayed"]
            )
            past = api.get(archive + "/" + grouped["ref"]["id"]).raise_for_status().json()
            assert (
                past["head"] == 11 and past["state"]["revision"] == 10 and past["item"] == grouped
            )
            record = past["item"]["adjustment"]["inspection"]
            assert (
                record["coverage"] == batch["coverage"]
                and record["positions"][0]["readings"] == rays
            )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires the same isolated storage to be reachable by both the host and Linux image",
)
def test_local_step_platform_round_trip(web, isolated_settings, tmp_path):
    """Share only the project's immutable versions across the host and Linux."""
    from scripts.check_retainer import check_archive
    from server import shaft

    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    target = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "transfer"
    target.mkdir(parents=True, exist_ok=True)
    url = local_files.URL
    a = local_files.make_inputs()["A"]
    v2 = local_files.baseline(web)
    first = local_files.check(web, v2, a)
    confirmed = local_files.check(web, v2, a, local_files.select(first, "L4"))
    v3 = local_files.accept(web, a, confirmed)
    assert v3["revision"] == 3 and v3["report"]["reach"] == 17.925
    del a
    shaft.CATALOG.clear()
    with service(isolated_settings, image) as linux:
        restored = linux.post(url + "/reopen", json=v3["ref"]).raise_for_status().json()
        assert restored["record"] == v3 and restored["design"]["report"] == v3["report"]
        (target / "A.zip").write_bytes(local_files.package(linux, v3))
        b = local_files.make_inputs()["B"]
        incoming = local_files.check(linux, v3, b)
        assert incoming["report"]["original"]["center"][1] == -5.925
        selected = local_files.check(linux, v3, b, local_files.select(incoming, "L2"))
        v4 = local_files.accept(linux, b, selected)
        assert v4["base"] == v3["ref"] and v4["revision"] == 4 and v4["report"]["reach"] == 6.55
        del b
    # No further file request before reopening and generating from the other host.
    shaft.CATALOG.clear()
    for item in (v4, v3, v2):
        reopened = web.post(url + "/reopen", json=item["ref"]).raise_for_status().json()
        assert reopened["record"] == item and reopened["design"]["report"] == item["report"]
    (target / "B.zip").write_bytes(local_files.package(web, v4))
    artifacts = {}
    for name, land, reach in [("A", "L4", 17.925), ("B", "L2", 6.55)]:
        data = local_files.make_inputs()[name]
        artifacts[name] = check_archive(target / (name + ".zip"), local=(data, land, reach))
    assert artifacts["A"]["jaw"] != artifacts["B"]["jaw"]
    assert artifacts["A"]["screw"] == artifacts["B"]["screw"]
    local_files.emit(
        target,
        "round-trip.json",
        {
            "host": os.name,
            "image": image,
            "versions": [v2, v3, v4],
            "createdOn": ["host", "host", "linux"],
            "exportedOn": {"A": "linux", "B": "host"},
            "artifacts": artifacts,
        },
    )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires the local Linux image and Docker Desktop",
)
def test_first_station_transferred_twice(tmp_path):
    """Commit the Windows proposal on Linux. Reopen by reference in another container."""
    from fastapi.testclient import TestClient

    from scripts import station_cases as cases
    from scripts.check_retainer import check_archive
    from server.api import create_app

    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    target = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "from-file"
    target.mkdir(parents=True, exist_ok=True)
    url = cases.URL
    find_cli()
    with isolated(tmp_path / "first-database", temporary=True) as settings:

        def local():
            return TestClient(create_app(settings), headers={"X-Cad-Intent": "local-workbench"})

        with local() as web:
            assert web.get(url).json()["items"] == []
            part = cases.samples()["C"]
            initial = cases.design(web, part)["report"]
            task = cases.edit(initial, "L4", reach=17.2)
            plan = cases.design(web, part, cases.BRIEF, task)
            assert plan["report"]["outcome"] == "ready"
            cmd = cases.approval(plan)
            assert web.get(url).json()["items"] == []
        with service(settings, image) as linux:
            result = cases.send(linux, part, cmd, "create").raise_for_status().json()
            v1 = result["record"]
            assert not result["replayed"] and v1["start"] == plan
            assert v1["revision"] == 1 and v1["base"] is None
            assert v1["location"]["midY"] == -5.2 and v1["report"]["reach"] == 17.2
            assert cases.send(linux, part, cmd, "create").json() == {"record": v1, "replayed": True}
            assert len(linux.get(url).json()["items"]) == 1
        del part
        with service(settings, image) as next_app:
            restored = next_app.post(url + "/reopen", json=v1["ref"]).raise_for_status().json()
            assert restored["record"] == v1 and restored["design"]["report"] == v1["report"]
            setup = v1["report"]["request"]["setup"] | {"length": 10.5}
            edited = (
                next_app.post(url + "/revise", json={"base": v1["ref"], "setup": setup})
                .raise_for_status()
                .json()
            )
            assert edited["delta"]["edits"] == {"length": [11, 10.5]}
            (target / "C.zip").write_bytes(cases.package(next_app, v1))
            fresh = cases.samples()["D"]
            draft = cases.check(next_app, v1, fresh)
            changed = cases.check(next_app, v1, fresh, cases.select(draft, "L2"))
            v2 = cases.accept(next_app, fresh, changed)
            assert v2["base"] == v1["ref"] and v2["revision"] == 2
            assert v2["location"]["midY"] == 5.7 and v2["report"]["reach"] == 6.3
        del fresh
        with local() as web:
            for v in (v2, v1):
                proof = web.post(url + "/reopen", json=v["ref"]).raise_for_status().json()
                assert proof["record"] == v and proof["design"]["report"] == v["report"]
            assert len(web.get(url).json()["items"]) == 2
            (target / "D.zip").write_bytes(cases.package(web, v2))
    results = {}
    data = cases.samples()
    for key, land, reach in (("C", "L4", 17.2), ("D", "L2", 6.3)):
        results[key] = check_archive(target / (key + ".zip"), local=(data[key], land, reach))
    cases.emit(
        target,
        "handover.json",
        {
            "image": image,
            "planned": os.name,
            "created": "linux",
            "versions": [v1, v2],
            "revise": edited["delta"],
            "exported": {"C": "linux", "D": os.name},
            "artifacts": results,
        },
    )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires the local workbench image and Docker Desktop",
)
def test_reach_cross_platform(tmp_path):
    """Use the V0.41 first edition when the previous QA image is available."""
    from fastapi.testclient import TestClient

    from scripts import reach_cases as cases
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "reach"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    legacy = os.environ.get("CAD_PREVIOUS_IMAGE")
    files = cases.samples()
    c, m, d = (files[n] for n in ("C", "shifted", "D"))
    with isolated(tmp_path / "reach-db", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers={"X-Cad-Intent": "local-workbench"})

        with service(settings, legacy, version="0.41.0") if legacy else host() as first:
            old = cases.first(first, c)
            assert "control" not in old
        with host() as web:
            cases.reopen(web, old)
            cmd = cases.declare(old)
            locked = cases.post(web, cmd, "/reach")
            branch = cases.post(web, cases.copy_command(locked))
            assert branch["control"] == locked["control"] and branch["series"] != locked["series"]
        with service(settings, image) as api:
            assert cases.post(api, cmd, "/reach") == locked
            cases.reopen(api, branch)
            edited = cases.revise(api, locked)
            assert edited["control"] == locked["control"]
            comp = cases.compare(api, edited, m, "L4")
            kept = (
                cases.send(api, m, cases.adoption(comp), "adopt")
                .raise_for_status()
                .json()["record"]
            )
            assert kept["control"] == locked["control"]
            (out / "shifted.zip").write_bytes(cases.package(api, kept))
        with host() as web:
            cases.reopen(web, kept)
            assessment = cases.compare(web, kept, d, "L2")
            close = cases.compare(web, kept, d, "L2", near=True)
            assert close["report"]["proposal"]["reach"] == 7.6
            assert cases.send(web, d, cases.adoption(assessment), "adopt").status_code == 409
            change = cases.amend(assessment)
        with service(settings, image) as api:
            changed = cases.send(api, d, change, "amend").raise_for_status().json()["record"]
            assert changed["revision"] == 5 and changed["control"]["source"] == cases.SOURCE
            assert changed["control"]["event"] == "amend" and changed["control"]["reach"] == 6.3
            assert cases.send(api, d, cases.amend(close), "amend").status_code == 409
            assert cases.post(api, cmd, "/reach") == locked
            cases.reopen(api, old)
        with host() as web:
            assert cases.send(web, d, change, "amend").json() == {
                "record": changed,
                "replayed": True,
            }
            cases.reopen(web, changed)
            assert len(web.get(cases.URL).json()["items"]) == 6
            (out / "D.zip").write_bytes(cases.package(web, changed))
        cases.emit(
            out,
            "handover.json",
            {
                "oldVersion": "0.41.0" if legacy else "0.59.0",
                "oldPlatform": "linux" if legacy else os.name,
                "client": os.name,
                "amendedOn": "linux",
                "exported": {"shifted": "linux", "D": os.name},
                "versions": [old, locked, edited, kept, changed],
                "fork": branch,
                "nearest": close,
                "deniedOrdinary": 409,
                "deniedStale": 409,
                "recordCountAfterRetry": 6,
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires the local workbench image and Docker Desktop",
)
def test_background_export_resume(tmp_path):
    """Resume the identical operation in a fresh Linux container, then cross-download."""
    from fastapi.testclient import TestClient

    from scripts import export_cases as cases
    from server.api import create_app
    from server.projects import Projects

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "exports"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    legacy = os.environ.get("CAD_EXPORT_PREVIOUS_IMAGE")
    url = cases.URL
    with isolated(tmp_path / "exports-db", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=cases.HEADERS)

        with service(settings, legacy, version="0.42.0") if legacy else host() as prior:
            old, amendment = cases.prepare(prior)
        if legacy:
            with Projects(settings).connect() as db:
                assert (
                    db.execute("SELECT to_regclass('cad_retainer_exports') AS jobs").fetchone()[
                        "jobs"
                    ]
                    is None
                )

        request = cases.start(old)
        with host() as app:
            assert cases.check(app, old)["job"] is None
            app.post(url, json=request).raise_for_status()
            started = cases.wait(app, old, ("original", "fence"))
            assert started["job"]["runs"] == 1
        # Lifespan exit while the worker owns the queue, before a usable artifact exists.
        with service(settings, image) as remote:
            resumed = cases.wait(remote, old, ("fence", "parts", "checking", "ready"))
            assert resumed["job"]["id"] == request["operation"] and resumed["job"]["runs"] == 2
            assert remote.post(url, json=request).json()["job"]["id"] == request["operation"]
            new = cases.change(remote, amendment)
            finished = cases.wait(remote, old)
            assert finished["latest"]["id"] == new["ref"]["id"]
            assert cases.check(remote, new)["job"] is None
        with host() as app:
            assert cases.check(app, old) == finished
            (out / "shifted.zip").write_bytes(cases.download(app, finished))
            next_request = cases.start(new)
            app.post(url, json=next_request).raise_for_status()
            changed = cases.wait(app, new)
            assert changed["job"]["runs"] == 1 and changed["job"]["attempt"] == 1
        with service(settings, image) as remote:
            assert cases.check(remote, new) == changed
            assert remote.post(url, json=next_request).json() == changed
            (out / "D.zip").write_bytes(cases.download(remote, changed))
            assert cases.download(remote, finished) == (out / "shifted.zip").read_bytes()
            assert (
                remote.post(
                    url + "/download", json=cases.ticket(finished) | {"base": new["ref"]}
                ).status_code
                == 409
            )
            history = remote.get(url).json()
            assert [x["ref"] for x in history["items"]] == [new["ref"], old["ref"]]
        results = {
            name: cases.verify(out, name, item) for name, item in (("shifted", old), ("D", new))
        }
        cases.emit(
            out,
            "journal.json",
            {
                "oldVersion": "0.42.0" if legacy else "0.59.0",
                "upgraded": bool(legacy),
                "started": started,
                "resumed": resumed,
                "versions": [old, new],
                "produced": {"shifted": "linux", "D": os.name},
                "downloaded": {"shifted": os.name, "D": "linux"},
                "status": [finished, changed],
                "history": history,
                "archives": results,
                "mixed": 409,
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires the local workbench image and Docker Desktop",
)
def test_duty_handover(tmp_path):
    """Adopt an existing V0.43 hard point, complete on Linux, cross-check both packages."""
    from fastapi.testclient import TestClient

    from scripts import duty_cases as duties
    from scripts import export_cases as jobs
    from scripts import reach_cases as reach
    from scripts import station_cases as single
    from server.api import create_app
    from server.projects import Projects

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "duties"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    legacy = os.environ.get("CAD_DUTY_PREVIOUS_IMAGE")
    c = duties.samples()["C"]
    with isolated(tmp_path / "duties-db", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=jobs.HEADERS)

        with service(settings, legacy, version="0.43.0") if legacy else host() as previous:
            initial = single.design(previous, c, "测 L2，左端定位")
            create = single.approval(initial) | {"title": "左端 L2 样件", "reason": "Q17 先确认 L2"}
            first = single.send(previous, c, create, "create").raise_for_status().json()["record"]
            old = reach.post(
                previous, reach.declare(first, why="Q17 已确定 F1 外伸 7.3 mm"), "/reach"
            )
            assert old["control"]["scope"] == "hard" and old["control"]["reach"] == 7.3
        if legacy:
            with Projects(settings).connect() as db:
                assert (
                    db.execute("SELECT to_regclass('cad_duty_plans') AS plans").fetchone()["plans"]
                    is None
                )
        with host() as w:
            proof = duties.plan(w, c)
            request = duties.confirm(proof, ("A", None), links=(old["ref"], None))
            partial = duties.save(w, c, request)
            assert partial["stations"][0]["item"] == old and partial["stations"][1] is None
            assert len(w.get(duties.RECORDS).json()["items"]) == 2
        with service(settings, image) as remote:
            assert duties.read(remote, partial["ref"]) == partial
            assert remote.post(duties.URL + "/source", json=partial["ref"]).content == c
            cmd = duties.confirm(
                proof,
                base=partial["ref"],
                links=partial["links"],
                reason="补充工位 B，原工位硬点保留",
            )
            complete = duties.save(remote, c, cmd)
            assert complete["stations"][0]["item"] == old
            new = complete["stations"][1]["item"]
            assert new["land"] == "L4" and new["report"]["reach"] == 17.425
            remote.post(jobs.URL, json=jobs.start(new)).raise_for_status()
            right = jobs.wait(remote, new)
        with host() as w:
            assert duties.read(w, complete["ref"]) == complete
            assert duties.send(w, c, cmd, "save").json()["replayed"]
            assert len(w.get(duties.RECORDS).json()["items"]) == 3
            (out / "L4.zip").write_bytes(jobs.download(w, right))
            w.post(jobs.URL, json=jobs.start(old)).raise_for_status()
            left = jobs.wait(w, old)
            assert (
                w.post(
                    jobs.URL + "/download", json=jobs.ticket(right) | {"base": old["ref"]}
                ).status_code
                == 409
            )
        with service(settings, image) as remote:
            assert duties.read(remote, complete["ref"]) == complete
            assert jobs.download(remote, right) == (out / "L4.zip").read_bytes()
            (out / "L2.zip").write_bytes(jobs.download(remote, left))
            history = remote.get(duties.URL).json()
            assert len(history["items"]) == 2
        duties.emit(
            out,
            "journal.json",
            {
                "prior": "0.43.0" if legacy else "0.59.0",
                "upgraded": bool(legacy),
                "boards": [partial, complete],
                "history": history,
                "status": [left, right],
                "produced": {"L2": os.name, "L4": "linux"},
                "mixed": 409,
                "archives": duties.outputs(out, complete, c),
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires the local workbench image and Docker Desktop",
)
def test_two_stop_change(tmp_path):
    """Reuse both V0.44 records and approve a single changed hard point across platforms."""
    from fastapi.testclient import TestClient

    from scripts import duty_cases as duties
    from scripts import duty_change_cases as cases
    from scripts import export_cases as jobs
    from scripts import reach_cases as reach
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "change"
    out.mkdir(parents=True, exist_ok=False)
    legacy = os.environ.get("CAD_CHANGE_PREVIOUS_IMAGE")
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    raw = cases.parts()["E"]
    with isolated(tmp_path / "change-db", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=jobs.HEADERS)

        with service(settings, legacy, version="0.44.0") if legacy else host() as previous:
            origin = cases.installed(previous)
        with host() as w:
            assert duties.read(w, origin["ref"]) == origin
            proof = cases.study(w, origin, raw)
            cmd = cases.adopt(proof, ("nearest", "keep"))
        with service(settings, image) as remote:
            board = cases.save(remote, raw, cmd)
            assert board["revision"] == 3
            left, right = (s["item"] for s in board["stations"])
            assert left["report"]["reach"] == 7.1 and right["report"]["reach"] == 17.425
            for item in (left, right):
                assert item["revision"] == 3 and item["control"]["scope"] == "hard"
                reach.reopen(remote, item)
            remote.post(jobs.URL, json=jobs.start(right)).raise_for_status()
            st4 = jobs.wait(remote, right)
        with host() as w:
            assert cases.send(w, raw, cmd).json()["replayed"]
            assert duties.read(w, board["ref"]) == board
            history = duties.read(w, origin["ref"])
            assert (
                history["links"] == origin["links"]
                and history["latest"]["id"] == board["ref"]["id"]
            )
            assert len(w.get(duties.RECORDS).json()["items"]) == 6
            (out / "L4.zip").write_bytes(jobs.download(w, st4))
            w.post(jobs.URL, json=jobs.start(left)).raise_for_status()
            st2 = jobs.wait(w, left)
            assert (
                w.post(
                    jobs.URL + "/download", json=jobs.ticket(st4) | {"base": left["ref"]}
                ).status_code
                == 409
            )
        with service(settings, image) as remote:
            assert duties.read(remote, board["ref"]) == board
            assert jobs.download(remote, st4) == (out / "L4.zip").read_bytes()
            (out / "L2.zip").write_bytes(jobs.download(remote, st2))
        duties.emit(
            out,
            "journal.json",
            {
                "before": origin,
                "board": board,
                "history": history,
                "status": [st2, st4],
                "archives": duties.outputs(out, board, raw),
                "prior": "0.44.0" if legacy else "0.59.0",
                "produced": {"L2": os.name, "L4": "linux"},
                "mixed": 409,
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires the local workbench image and Docker Desktop",
)
def test_parts_handover(tmp_path):
    """Read two existing V0.45 exports, complete on both hosts and compare the actual lists."""
    from zipfile import ZipFile

    from fastapi.testclient import TestClient

    from scripts import export_cases as jobs
    from scripts import parts_cases as c
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "parts"
    out.mkdir(parents=True, exist_ok=False)
    legacy = os.environ.get("CAD_PARTS_PREVIOUS_IMAGE")
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    with isolated(tmp_path / "parts-db", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=jobs.HEADERS)

        with service(settings, legacy, version="0.45.0") if legacy else host() as prior:
            old, board = c.install(prior, modes=("nearest", "keep"))
            pairs = c.tasks(old, board)
            c.submit(prior, [item for _, item in pairs[:2]])
            for _, item in pairs[:2]:
                jobs.wait(prior, item, deadline=360)
        with host() as w:
            c.pickup(w, out, pairs[:2])
            missing = c.study(w, board, True)
            assert all(
                s["before"]["state"] == "verified" and s["after"]["state"] == "missing"
                for s in missing["report"]["stations"]
            )
            (out / "missing.zip").write_bytes(c.handover(w, missing))
            c.submit(w, [pairs[3][1]])
            jobs.wait(w, pairs[3][1], deadline=300)
        with service(settings, image) as remote:
            assert remote.post(c.URL + "/download", json=c.request(missing)).status_code == 409
            c.submit(remote, [pairs[2][1]])
            jobs.wait(remote, pairs[2][1], deadline=300)
            c.pickup(remote, out, [pairs[3]])
            proof = c.study(remote, board, True)
            c.check_lines(proof, [["changed", "same", "changed"], ["same"] * 3])
            (out / "handover.zip").write_bytes(c.handover(remote, proof))
        with host() as w:
            c.pickup(w, out, [pairs[2]])
            assert c.study(w, board, True) == proof
            (out / "windows.zip").write_bytes(c.handover(w, proof))
            with ZipFile(out / "windows.zip") as a, ZipFile(out / "handover.zip") as b:
                assert a.namelist() == b.namelist() and all(
                    a.read(k) == b.read(k) for k in a.namelist()
                )
            assert len(w.get(jobs.URL).json()["items"]) == 4
        c.emit(
            out,
            "journal.json",
            {
                "prior": "0.45.0" if legacy else "0.59.0",
                "produced": ["linux" if legacy else os.name] * 2 + ["linux", os.name],
                "missing": missing,
                "checked": proof,
                "stale": 409,
                "identicalMembers": True,
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires Windows and the isolated workbench images",
)
def test_progress_handover(tmp_path):
    """Re-prove a V0.46 handover on both platforms, and after a cold Linux start."""
    from copy import deepcopy
    from zipfile import ZipFile

    from fastapi.testclient import TestClient

    from scripts import parts_cases as c
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "progress"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    legacy = os.environ.get("CAD_PROGRESS_PREVIOUS_IMAGE")
    with isolated(tmp_path / "progress-db", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=c.jobs.HEADERS)

        with service(settings, legacy, version="0.46.0") if legacy else host() as api:
            old, board = c.install(api, modes=("nearest", "keep"))
            pairs = c.tasks(old, board)
            c.submit(api, [item for _, item in pairs])
            c.pickup(api, out, pairs)
            original = c.study(api, board, True)
            (out / "legacy.zip").write_bytes(c.handover(api, original))

        def capture(client, mode, fresh=False):
            r = client.post(
                c.URL + "/progress", json=c.query(board) | {"fresh": fresh}
            ).raise_for_status()
            rows = [json.loads(line) for line in r.iter_lines()]
            assert [x["type"] for x in rows] == ["start"] + 4 * ["side"] + ["done"]
            assert [x["mode"] for x in rows[1:-1]] == [mode] * 4
            return rows

        with host() as w:
            windows = capture(w, "computed")
            proof = windows[-1]["proof"]
            c.check_lines(proof, [["changed", "same", "changed"], ["same"] * 3])
            adjusted = deepcopy(proof["report"])
            if legacy:
                for station in adjusted["stations"]:
                    for k in ("before", "after"):
                        assert len(station[k].pop("packageSeal")) == 64
                assert w.post(c.URL + "/download", json=c.request(original)).status_code == 409
            assert adjusted == original["report"]
            (out / "windows.zip").write_bytes(c.handover(w, proof))
            warm = capture(w, "retained")
            assert warm[-1] == windows[-1]
        with service(settings, image) as linux:
            cold = capture(linux, "computed")
            assert cold == windows
            assert capture(linux, "retained") == warm
            force = capture(linux, "computed", fresh=True)
            assert force[-1] == windows[-1]
            (out / "handover.zip").write_bytes(c.handover(linux, proof))
        with service(settings, image) as restarted:
            assert capture(restarted, "computed") == cold
            assert len(restarted.get(c.jobs.URL).json()["items"]) == 4
            (out / "restart.zip").write_bytes(c.handover(restarted, proof))
        with ZipFile(out / "windows.zip") as archive:
            for name in ("handover", "restart"):
                with ZipFile(out / (name + ".zip")) as other:
                    assert archive.namelist() == other.namelist()
                    assert all(archive.read(n) == other.read(n) for n in archive.namelist())
        for key, frames in (("cold", cold), ("warm", warm), ("force", force)):
            c.emit(out, key + ".json", frames)
        c.emit(
            out,
            "journal.json",
            {
                "prior": "0.46.0" if legacy else "0.59.0",
                "checked": proof,
                "legacy": original,
                "restarted": True,
                "membersEqual": True,
                "stale": 409 if legacy else None,
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires Windows and the isolated workbench images",
)
def test_position_handover(tmp_path):
    """Carry a saved hard point through Windows planning and Linux adoption."""
    from uuid import uuid4
    from zipfile import ZipFile

    from fastapi.testclient import TestClient

    from scripts import goal_cases as g
    from server.api import create_app

    find_cli()
    c, p = g.c, g.p
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "objective"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    legacy = os.environ.get("CAD_GOAL_PREVIOUS_IMAGE")
    raw = c.parts()["E"]
    with isolated(tmp_path / "goal-db", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=p.jobs.HEADERS)

        with service(settings, legacy, version="0.47.0") if legacy else host() as api:
            old = c.installed(api)
            original = c.study(api, old, raw)
        with host() as w:
            assert c.study(w, old, raw) == original
            ready = g.evaluate(w, old)
            cmd = c.adopt(ready, g.MODES)
        with service(settings, image) as linux:
            assert g.evaluate(linux, old) == ready
            board = c.save(linux, raw, cmd)
            pairs = p.tasks(old, board)
            p.submit(linux, [item for _, item in pairs])
            p.pickup(linux, out, pairs)
            proof = p.study(linux, board, True)
            p.check_lines(proof, [["changed", "same", "changed"], ["same"] * 3])
            (out / "handover.zip").write_bytes(p.handover(linux, proof))
        entry = c.boards.URL + "/" + board["ref"]["id"]
        with host() as w:
            assert w.get(entry).raise_for_status().json() == board
            history = w.get(c.boards.URL + "/" + old["ref"]["id"]).raise_for_status().json()
            assert c.send(w, raw, cmd).raise_for_status().json()["replayed"]
            assert c.send(w, raw, cmd | {"operation": str(uuid4())}).status_code == 409
            assert p.study(w, board, True) == proof
            (out / "windows.zip").write_bytes(p.handover(w, proof))
        with service(settings, image) as restarted:
            assert restarted.get(entry).raise_for_status().json() == board
            assert p.study(restarted, board, True) == proof
        with ZipFile(out / "windows.zip") as z, ZipFile(out / "handover.zip") as other:
            assert z.namelist() == other.namelist()
            assert all(z.read(n) == other.read(n) for n in z.namelist())
        c.emit(
            out,
            "journal.json",
            {
                "prior": "0.47.0" if legacy else "0.59.0",
                "before": old,
                "board": board,
                "history": history,
                "checked": proof,
                "study": ready,
                "command": cmd,
                "replayed": True,
                "stale": 409,
                "manual": original,
                "restarted": True,
                "membersEqual": True,
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires Windows and the isolated workbench images",
)
def test_precedent_handover(tmp_path):
    """Adopt a new workpiece on a different system without applying the last amendment twice."""
    from uuid import uuid4
    from zipfile import ZipFile

    from fastapi.testclient import TestClient

    from scripts import precedent_cases as h
    from server.api import create_app

    find_cli()
    c, p = h.c, h.p
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "precedent"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    legacy = os.environ.get("CAD_PRECEDENT_PREVIOUS_IMAGE")
    raw = c.parts()["D"]
    with isolated(tmp_path / "precedent-db", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=p.jobs.HEADERS)

        with service(settings, legacy, version="0.48.0") if legacy else host() as api:
            old, prior = h.seed(api, "E")
            manual = c.study(api, prior, raw)
        with host() as w:
            assert c.study(w, prior, raw) == manual
            notice, study = h.follow(w, prior, "D")
            assert study["report"]["comparison"]["result"] == "keep"
            cmd = c.adopt(study, h.g.MODES)
            assert all(not a["amendment"] for a in cmd["actions"])
        with service(settings, image) as linux:
            assert h.follow(linux, prior, "D") == (notice, study)
            board = c.save(linux, raw, cmd)
            proof = h.deliver(linux, out, prior, board, keep=True)
        with host() as w:
            assert c.boards.read(w, board["ref"]) == board
            history = c.boards.read(w, prior["ref"])
            assert c.send(w, raw, cmd).raise_for_status().json()["replayed"]
            assert c.send(w, raw, cmd | {"operation": str(uuid4())}).status_code == 409
            assert p.study(w, board, True) == proof
            (out / "windows.zip").write_bytes(p.handover(w, proof))
        with service(settings, image) as restarted:
            assert c.boards.read(restarted, board["ref"]) == board
            assert p.study(restarted, board, True) == proof
            # After a third workpiece the latest accepted comparison is the one to cite.
            current = h.open_file(restarted, board, c.parts()["E"])["precedent"]
            assert current["basis"]["source"] == board["ref"] and current["status"] == "available"
        with ZipFile(out / "windows.zip") as z, ZipFile(out / "handover.zip") as other:
            assert z.namelist() == other.namelist()
            assert all(z.read(n) == other.read(n) for n in z.namelist())
        c.emit(
            out,
            "journal.json",
            {
                "version": "0.48.0" if legacy else "0.59.0",
                "old": old,
                "prior": prior,
                "board": board,
                "history": history,
                "checked": proof,
                "notice": notice,
                "manual": manual,
                "latest": current,
                "replayed": True,
                "stale": 409,
                "restarted": True,
                "membersEqual": True,
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires Windows and isolated workbench images",
)
def test_batch_handover(tmp_path):
    """Add a pair without converting a previously saved single-station design."""
    from fastapi.testclient import TestClient

    from scripts import batch_cases as c
    from scripts import station_cases as single
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "batches"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    prior = os.environ.get("CAD_BATCH_PREVIOUS_IMAGE")
    pair = c.files()[::-1]
    query = c.query(pair, c.TEXT[::-1])
    with isolated(tmp_path / "two-batches", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=c.HEADERS)

        with service(settings, prior, version="0.49.0") if prior else host() as old:
            cmd = single.approval(single.design(old, pair[0], c.TEXT[1]))
            station = single.send(old, pair[0], cmd, "create").raise_for_status().json()["record"]
            baseline = (
                old.post(single.URL + "/reopen", json=station["ref"], timeout=180)
                .raise_for_status()
                .json()["record"]
            )
            assert baseline["ref"] == station["ref"]
        with host() as win:
            assert win.get(c.URL).json()["items"] == []
            first = c.plan(win, pair, query)
            before = c.save(win, pair, c.command(first))
            assert first["report"]["decision"]["outcome"] == "range"
        with service(settings, image) as linux:
            assert c.read(linux, before["ref"]) == before
            assert c.original(linux, before["ref"]) == b"".join(pair)
            assert c.plan(linux, pair, query) == first
            trial = c.plan(
                linux,
                pair,
                query | {"extension": first["report"]["decision"]["range"]["suggestion"]},
            )
            command = c.command(trial, before["ref"])
            after = c.save(linux, pair, command)
            assert trial["report"]["decision"]["outcome"] == "conditional"
            original = c.handover(linux, before["ref"])
            revised = c.handover(linux, after["ref"])
            (out / "first.zip").write_bytes(original)
            (out / "second.zip").write_bytes(revised)
        with host() as win:
            assert c.read(win, after["ref"]) == after
            assert c.plan(win, pair, command["query"]) == trial
            assert c.send(win, pair, command).json()["replayed"]
            assert c.send(win, pair, command | {"operation": str(uuid4())}).status_code == 409
            assert c.handover(win, before["ref"]) == original
            windows = c.handover(win, after["ref"])
            assert windows == revised
            (out / "windows.zip").write_bytes(windows)
        with service(settings, image) as new:
            assert c.read(new, after["ref"]) == after
            assert c.original(new, after["ref"]) == b"".join(pair)
            reopened = (
                new.post(single.URL + "/reopen", json=station["ref"], timeout=180)
                .raise_for_status()
                .json()["record"]
            )
            assert reopened == baseline and len(new.get(single.URL).json()["items"]) == 1
            assert new.get("/api/practice/duties").json()["items"] == []
        c.emit(
            out,
            "journal.json",
            {
                "legacy": "0.49.0" if prior else "0.59.0",
                "station": station["ref"],
                "first": before,
                "second": after,
                "identical": True,
                "replayed": True,
                "stale": 409,
                "restarted": True,
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires Windows and isolated workbench images",
)
def test_mechanism_handover(tmp_path):
    """Retain a 0.50 decision and exchange two mechanical editions with no file re-entry."""
    from fastapi.testclient import TestClient

    from scripts import mechanism_cases as c
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "mechanisms"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    prior = os.environ.get("CAD_MECHANISM_PREVIOUS_IMAGE")
    with isolated(tmp_path / "detail", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=c.pair.HEADERS)

        with service(settings, prior, version="0.50.0") if prior else host() as old:
            record = c.parent(old, reverse=True)
            original = c.pair.handover(old, record["ref"])
        with host() as win:
            first = c.compact(c.opening(win, record)["preview"])
            assert first["report"]["head"]["outcome"] == "range"
            a = c.save(win, c.command(first))
            archive = c.get(win, a)
            (out / "first.zip").write_bytes(archive)
        with service(settings, image) as linux:
            current = c.opening(linux, record)
            assert current["record"] == a
            assert c.compact(current["preview"]) == first
            assert c.get(linux, a) == archive
            preview = c.preview(linux, c.spec(record, {"common": 7}))
            cmd = c.command(preview, a)
            b = c.save(linux, cmd)
            pack = c.get(linux, b)
            (out / "second.zip").write_bytes(pack)
        with host() as win:
            assert c.compact(c.opening(win, record)["preview"]) == preview
            assert c.send(win, "save", cmd).json()["replayed"]
            assert c.send(win, "save", cmd | {"operation": str(uuid4())}).status_code == 409
            windows = c.get(win, b)
            assert windows == pack
            (out / "windows.zip").write_bytes(windows)
        with service(settings, image) as again:
            prior_version = c.opening(again, record, a)
            assert c.compact(prior_version["preview"]) == first
            assert prior_version["record"]["latest"]["id"] == b["ref"]["id"]
            assert c.pair.read(again, record["ref"]) == record
            assert c.pair.handover(again, record["ref"]) == original
        c.emit(
            out,
            "journal.json",
            {
                "first": a,
                "second": b,
                "original": record,
                "previous": prior_version["record"],
                "legacy": "0.50.0" if prior else "0.59.0",
                "restarted": True,
                "identical": True,
                "replayed": True,
                "stale": 409,
                "reviewSha256": sha256(original).hexdigest(),
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires Windows and isolated workbench images",
)
def test_continuous_handover(tmp_path):
    """Take over an existing mechanical edition, then check reuse across independent runtimes."""
    from fastapi.testclient import TestClient

    from scripts import mechanism_cases as c
    from scripts.continuous_cases import follow
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "continuous"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    prior = os.environ.get("CAD_CONTINUOUS_PREVIOUS_IMAGE")
    with isolated(tmp_path / "continuous", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=c.pair.HEADERS)

        with service(settings, prior, version="0.51.0") if prior else host() as old:
            origin = c.parent(old, split=True, reverse=True, extension=5.645)
            before = c.compact(c.opening(old, origin)["preview"])
            a = c.save(old, c.command(before))
            raw = c.get(old, a)
            (out / "first.zip").write_bytes(raw)
        initial = {"review": origin["ref"], "identity": None}
        spec = c.spec(origin, {"20": 16.75, "32": 6.675})
        edit = {"spec": spec, "base": a["ref"]}
        cold = {"20": False, "32": False}
        hot = {"20": True, "32": True}
        with host() as win:
            x = follow(win, initial)
            assert x["reused"] == cold and x["record"] == a and x["proof"] == before
            step = follow(win, edit)
            assert step["plan"] and step["reused"] == {"20": False, "32": True}
            changed = step["proof"]
            assert before["report"]["states"][0] == changed["report"]["states"][0]
            assert follow(win, edit)["reused"] == hot
            assert follow(win, initial)["reused"] == hot
            cmd = c.command(changed, a)
            with service(settings, image) as linux:
                y = follow(linux, edit)
                assert not y["plan"] and y["reused"] == cold and y["proof"] == changed
                b = c.save(linux, cmd)
                z = follow(linux, initial)
                assert z["record"] == b and z["proof"] == changed and z["reused"] == hot
                (out / "second.zip").write_bytes(c.get(linux, b))
            follow(win, edit, fail="changed")
            assert c.send(win, "save", cmd | {"operation": str(uuid4())}).status_code == 409
            forced = follow(win, initial, fresh=True)
            assert not forced["plan"] and forced["reused"] == cold and forced["proof"] == changed
            copy = c.get(win, b)
            assert copy == (out / "second.zip").read_bytes()
            (out / "windows.zip").write_bytes(copy)
        with service(settings, image) as again:
            earlier = follow(again, initial | {"identity": a["ref"]["id"]})
            assert earlier["reused"] == cold and earlier["proof"] == before
            assert earlier["record"]["latest"]["id"] == b["ref"]["id"]
            assert c.get(again, a) == raw
        c.emit(
            out,
            "journal.json",
            {
                "legacy": "0.51.0" if prior else "0.59.0",
                "first": a,
                "second": b,
                "original": origin,
                "partial": step["reused"],
                "stale": 409,
                "identical": True,
                "restart": earlier["reused"],
                "forced": forced["reused"],
                "independent": y["reused"],
            },
        )


def test_mounting_handover(tmp_path):
    """An untouched previous Linux assembly gets a mount, a revision and an independent readback."""
    from fastapi.testclient import TestClient

    from scripts import mounting_cases as m
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "mounts"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    prior = os.environ.get("CAD_MOUNT_PREVIOUS_IMAGE")
    with isolated(tmp_path / "mounting", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=m.c.pair.HEADERS)

        with service(settings, prior, version="0.52.0") if prior else host() as old:
            parent, original = m.upstream(old, "split")
            before = m.c.get(old, parent)
        with host() as win:
            first, empty = m.open_at(win, parent)
            assert empty is None and not first["report"]["issues"]
            a = m.save(win, m.command(first))
            (out / "first.zip").write_bytes(m.download(win, a))
            changed = m.trial(win, first, a, drive="paired", handle=44, thickness=6)
            cmd = m.command(changed, a)
            with service(settings, image) as linux:
                assert m.open_at(linux, parent) == (first, a)
                assert m.trial(linux, first, a, lift=12)["report"]["issues"] == ["seat"]
                assert m.trial(linux, first, a, drive="paired", handle=44, thickness=6) == changed
                b = m.save(linux, cmd)
                copy = m.download(linux, b)
                (out / "second.zip").write_bytes(copy)
            assert m.open_at(win, parent) == (changed, b)
            assert m.post(win, "save", m.command(first, a)).status_code == 409
            assert m.post(win, "save", cmd).json()["replayed"]
            result = m.download(win, b)
            assert result == copy
            (out / "windows.zip").write_bytes(result)
        with service(settings, image) as again:
            x, previous = m.open_at(again, parent, a)
            assert x == first and previous["latest"]["id"] == b["ref"]["id"]
            assert m.download(again, a) == (out / "first.zip").read_bytes()
            assert m.c.get(again, parent) == before
        m.c.emit(
            out,
            "journal.json",
            {
                "review": original,
                "parent": parent,
                "first": a,
                "second": b,
                "legacy": "0.52.0" if prior else "0.59.0",
                "stale": 409,
                "replayed": True,
                "previous": previous,
                "restarted": True,
                "unchanged": m.digest(before),
            },
        )


def test_holding_handover(tmp_path):
    """Create the parent in 0.53 and alternate Windows/Linux access without importing it again."""
    from fastapi.testclient import TestClient

    from scripts import holding_cases as h
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "holds"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    prior = os.environ.get("CAD_HOLD_PREVIOUS_IMAGE")
    with isolated(tmp_path / "holding", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=h.HEADERS)

        with service(settings, prior, version="0.53.0") if prior else host() as old:
            source, mech, review = h.upstream(old, "split")
            original = h.m.download(old, source)
        with host() as win:
            p, empty = h.opening(win, source)
            assert not empty and not p["report"]["issues"]
            a = h.save(win, h.command(p))
            (out / "first.zip").write_bytes(h.download(win, a))
            changed, _ = h.trial(win, p, a, draw=7, release20=9, size=6)
            cmd = h.command(changed, a)
            with service(settings, image) as linux:
                assert h.opening(linux, source) == (p, a)
                low, _ = h.trial(linux, p, a, release20=3)
                assert low["report"]["issues"] == ["end"]
                trial, _ = h.trial(linux, p, a, draw=7, release20=9, size=6)
                assert trial == changed
                b = h.save(linux, cmd)
                copy = h.download(linux, b)
                (out / "second.zip").write_bytes(copy)
            assert h.opening(win, source) == (changed, b)
            assert h.post(win, "save", h.command(p, a)).status_code == 409
            assert h.post(win, "save", cmd).json()["replayed"]
            same = h.download(win, b)
            assert same == copy
            (out / "windows.zip").write_bytes(same)
        with service(settings, image) as after:
            first, previous = h.opening(after, source, a)
            assert first == p and previous["latest"]["id"] == b["ref"]["id"]
            assert h.download(after, a) == (out / "first.zip").read_bytes()
            assert h.m.download(after, source) == original
        h.m.c.emit(
            out,
            "journal.json",
            {
                "parent": source,
                "mechanical": mech,
                "review": review,
                "first": a,
                "second": b,
                "legacy": "0.53.0" if prior else "0.59.0",
                "stale": 409,
                "replayed": True,
                "restarted": True,
                "previous": previous,
                "unchanged": h.digest(original),
            },
        )


def test_pressure_land_handover(tmp_path):
    """A saved right-hand parent cannot press the small diameter without a decision."""
    from fastapi.testclient import TestClient

    from scripts import holding_cases as h
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "pressure"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    prior = os.environ.get("CAD_HOLD_PREVIOUS_IMAGE")
    with isolated(tmp_path / "step", temporary=True) as cfg:

        def host():
            return TestClient(create_app(cfg), headers=h.HEADERS)

        with service(cfg, prior, version="0.53.0") if prior else host() as old:
            parent, mech, review = h.upstream(old, "right")
        with host() as win:
            missing, empty = h.opening(win, parent)
            assert not empty and missing["report"]["issues"] == ["land", "fit"]
            selected, keep = h.trial(win, missing, step32=True)
            assert keep == [20] and not selected["report"]["issues"]
            with service(cfg, image) as linux:
                assert h.opening(linux, parent) == (missing, None)
                assert h.post(linux, "save", h.command(missing)).status_code == 409
                candidate, _ = h.trial(linux, missing, step32=True)
                assert candidate == selected
                first = h.save(linux, h.command(candidate))
                raw = h.download(linux, first)
                (out / "linux.zip").write_bytes(raw)
            assert h.opening(win, parent) == (selected, first)
            copy = h.download(win, first)
            assert raw == copy
            (out / "first.zip").write_bytes(copy)
        h.m.c.emit(
            out,
            "journal.json",
            {
                "parent": parent,
                "mechanical": mech,
                "review": review,
                "blocked": missing,
                "first": first,
                "legacy": "0.53.0" if prior else "0.59.0",
                "rejected": 409,
            },
        )


def test_metrology_handover(tmp_path):
    """Create the parent in 0.54 and alternate Windows/Linux access without importing it again."""
    from fastapi.testclient import TestClient

    from scripts import metrology_cases as h
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "metrology"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    prior = os.environ.get("CAD_METER_PREVIOUS_IMAGE")
    with isolated(tmp_path / "metrology", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=h.HEADERS)

        with service(settings, prior, version="0.54.0") if prior else host() as old:
            source, mount, mech, review = h.upstream(old, "split")
            original = h.h.download(old, source)
        with host() as win:
            p, empty = h.opening(win, source)
            assert not empty and p["report"]["axisOk"] and not p["report"]["qualified"]
            a = h.save(win, h.command(p))
            (out / "first.zip").write_bytes(h.download(win, a))
            changed, _ = h.trial(win, p, a, "两批各留 0.2 mm")
            cmd = h.command(changed, a)
            with service(settings, image) as linux:
                assert h.opening(linux, source) == (p, a)
                low, _ = h.trial(linux, p, a, "试名义量程")
                assert low["report"]["coverage"] == "outside"
                assert all(
                    l["candidate"]["nominal"]["state"] == "inside"
                    for s in low["report"]["states"]
                    for l in s["lines"]
                )
                assert not low["report"]["production"]
                trial, _ = h.trial(linux, p, a, "两批各留 0.2 mm")
                assert trial == changed and trial["report"]["distanceOnly"]
                b = h.save(linux, cmd)
                copy = h.download(linux, b)
                (out / "second.zip").write_bytes(copy)
            assert h.opening(win, source) == (changed, b)
            assert h.post(win, "save", h.command(p, a)).status_code == 409
            assert h.post(win, "save", cmd).json()["replayed"]
            same = h.download(win, b)
            assert same == copy
            (out / "windows.zip").write_bytes(same)
        with service(settings, image) as after:
            first, previous = h.opening(after, source, a)
            assert first == p and previous["latest"]["id"] == b["ref"]["id"]
            assert h.download(after, a) == (out / "first.zip").read_bytes()
            assert h.h.download(after, source) == original
        h.h.m.c.emit(
            out,
            "journal.json",
            {
                "parent": source,
                "mount": mount,
                "mechanical": mech,
                "review": review,
                "first": a,
                "second": b,
                "legacy": "0.54.0" if prior else "0.59.0",
                "stale": 409,
                "replayed": True,
                "restarted": True,
                "previous": previous,
                "unchanged": h.digest(original),
            },
        )


def test_takeover_handover(tmp_path):
    """Read a legacy station in place, verify cross-platform notices and immutable downloads."""
    from fastapi.testclient import TestClient

    from scripts import takeover_cases as c
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "takeover"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    prior = os.environ.get("CAD_TAKE_PREVIOUS_IMAGE")
    with isolated(tmp_path / "takeover-state", temporary=True) as settings:

        def host():
            return TestClient(create_app(settings), headers=c.HEADERS)

        with service(settings, prior, version="0.55.0") if prior else host() as old:
            context = c.upstream(old, "split")
            first = context["first"]
            original = c.m.download(old, first)
        with host() as win:
            opened = c.opening(win, first)
            a = c.ask(win, c.query(first, c.ROOT))
            b = c.ask(win, c.query(first, c.LINE))
            root = c.save(win, c.command(a))
            cmd = c.command(b)
            (out / "root.zip").write_bytes(c.download(win, root))
            with service(settings, image) as linux:
                w = c.opening(linux, first, root)
                assert w["selected"] == a
                assert w["project"] == opened["project"]
                assert w["assembly"]["fingerprint"] == opened["assembly"]["fingerprint"]
                for d in ("20", "32"):
                    assert len(w["assembly"]["views"][d]) == 24
                    for key, box in w["boxes"][d].items():
                        assert box == pytest.approx(opened["boxes"][d][key], abs=0.0001)
                assert c.ask(linux, c.query(first, c.LINE)) == b
                line = c.save(linux, cmd)
                copy = c.download(linux, line)
                (out / "line.zip").write_bytes(copy)
                after = b["analysis"]["report"]["after"]
                second = c.m.save(
                    linux, c.m.command(after, first, note="仅调整距离假设，保留不足。")
                )
                (out / "second.zip").write_bytes(c.m.download(linux, second))
            assert c.opening(win, first, line)["selected"] == b
            assert c.opening(win, second)["data"]["preview"] == after
            assert c.post(win, "analyze", c.query(first, c.ROOT)).status_code == 409
            assert c.post(win, "save", cmd).json()["replayed"]
            same = c.download(win, line)
            assert same == copy
            (out / "windows.zip").write_bytes(same)
        with service(settings, image) as restart:
            old = c.opening(restart, first, root)
            assert old["selected"] == a and old["project"]["locked"]
            assert c.download(restart, root) == (out / "root.zip").read_bytes()
            assert c.m.download(restart, first) == original
            assert c.m.download(restart, second) == (out / "second.zip").read_bytes()
        c.m.h.m.c.emit(
            out,
            "journal.json",
            context
            | {
                "root": root,
                "line": line,
                "second": second,
                "legacy": "0.55.0" if prior else "0.59.0",
                "stale": 409,
                "replayed": True,
                "restarted": True,
                "unchanged": c.digest(original),
                "windows": c.digest(same),
                "linux": c.digest(copy),
                "counts": {k: len(v) for k, v in opened["assembly"]["views"].items()},
            },
        )


def test_concept_handover(tmp_path):
    """Same isolated database and object versions. No clean-room import implied."""
    from fastapi.testclient import TestClient

    from scripts import concept_cases as c
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "concept"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    with isolated(tmp_path / "concept-state", temporary=True) as settings:
        with TestClient(create_app(settings), headers=c.b.HEADERS) as win:
            files = c.b.files()
            proposal = c.post(win, files, c.request(files))
            cmd = c.command(proposal)
            first = c.post(win, files, cmd)["edition"]
            original = c.archive(win, first["ref"])
            (out / "concept.zip").write_bytes(original)
            with service(settings, image) as linux:
                opened = c.open_project(linux, cmd["operation"])
                assert opened["record"] == proposal["record"] and opened["edition"] == first
                assert c.archive(linux, first["ref"]) == original
                assert c.post(linux, files, cmd)["replayed"]
                second = c.revise(linux, first, files)
                trial = c.b.handover(linux, second["ref"])
                (out / "second.zip").write_bytes(trial)
            prior = c.open_project(win, cmd["operation"])
            assert prior["edition"]["latest"]["id"] == second["ref"]["id"]
            assert prior["record"] == proposal["record"]
            assert c.b.handover(win, second["ref"]) == trial
            assert c.archive(win, first["ref"]) == original
        with service(settings, image) as restart:
            after = c.open_project(restart, cmd["operation"])
            assert after["edition"] == prior["edition"]
            assert c.archive(restart, first["ref"]) == original
            assert c.b.handover(restart, second["ref"]) == trial
        c.b.emit(
            out,
            "journal.json",
            {
                "first": first,
                "second": second,
                "replayed": True,
                "sharedStorage": True,
                "restarted": True,
                "sameArchive": True,
                "sameSecond": True,
            },
        )


def test_insert_handover(tmp_path):
    """Use a first-edition Windows project; Linux creates the manual change, Windows restores."""
    from fastapi.testclient import TestClient

    from scripts import insert_cases as c
    from server.api import create_app

    find_cli()
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "insert"
    out.mkdir(parents=True, exist_ok=False)
    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    with isolated(tmp_path / "insert-state", temporary=True) as settings:
        with TestClient(create_app(settings), headers=c.HEADERS) as win:
            ctx = c.new_station(win)
            notice = ctx["notice"]
            first = c.preview(win, c.trial(notice))
            one = c.save(win, c.command(first))
            packet = c.download(win, one)
            (out / "first.zip").write_bytes(packet)
            with service(settings, image) as linux:
                original = c.opening(linux, notice)
                assert original["record"] == one and c.download(linux, one) == packet
                assert c.post(linux, "preview", c.trial(ctx["locked"])).status_code == 409
                trial = c.preview(linux, c.trial(notice, one, 41.53))
                cmd = c.command(trial, "人工复核大轴 41.53 mm，保留小轴与共用接口。")
                two = c.save(linux, cmd)
                manual = c.download(linux, two)
                (out / "manual.zip").write_bytes(manual)
            assert c.opening(win, notice)["record"] == two
            assert c.download(win, two) == manual
            assert c.send(win, "save", cmd)["replayed"]
            assert c.post(win, "save", c.command(trial)).status_code == 409
            restored = c.preview(win, c.trial(notice, two))
            assert restored["report"]["geometry"] == first["report"]["geometry"]
            three = c.save(win, c.command(restored))
            last = c.download(win, three)
            (out / "return.zip").write_bytes(last)
        with service(settings, image) as restart:
            assert c.opening(restart, notice)["record"] == three
            for record, expected in [(one, packet), (two, manual), (three, last)]:
                assert c.download(restart, record) == expected
            assert c.opening(restart, notice, two)["record"] == two
        c.emit(
            out,
            "journal.json",
            {
                "ids": [r["ref"]["id"] for r in (one, two, three)],
                "sharedStorage": True,
                "restarted": True,
                "sameBytes": True,
                "replay": True,
                "stale": 409,
                "series": ctx["series"],
                "priorUnchanged": True,
            },
        )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires a local Linux image and temporary storage",
)
def test_receive_cold(tmp_path):
    """Ship only one file. Stop the first receiver before starting an unrelated second one."""
    from time import perf_counter

    from scripts import receive_cases as c

    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "receive"
    out.mkdir(parents=True, exist_ok=False)
    start = perf_counter()
    timings = {}

    def mark(key):
        timings[key] = round(perf_counter() - start, 3)

    raw = c.INPUT.read_bytes()
    assert c.digest(raw) == c.PIN
    with isolated(tmp_path / "first", temporary=True) as settings:
        with service(settings, image) as web:
            ctx, data = c.adopt(web, raw, c.PIN)
            first = ctx["source"]
            mark("received")
            assert first["form"]["trial"]["height"] == 41.53
            draft = c.preview(web, ctx, c.trial(ctx, first, 41.52))
            assert draft["report"]["geometry"]["chain"]["axisMargin"] > ctx["summary"]["axisMargin"]
            manual = c.change(draft, "接收后提高轴高极限余量，保留原孔和小轴。")
            second = c.checked(c.post(web, ctx, "save", manual))["record"]
            changed = c.download(web, ctx, second)
            (out / "changed.zip").write_bytes(changed)
            mark("changed")

        with service(settings, image) as restart:
            assert c.opening(restart, ctx)["record"] == second
            assert c.download(restart, ctx, second) == changed
            assert c.post(restart, ctx, "save", c.change(draft, "迟到的候选")).status_code == 409
            mark("reopened")
            back = c.preview(restart, ctx, c.trial(ctx, second, 41.53))
            assert back["report"]["geometry"] == data["preview"]["report"]["geometry"]
            third = c.checked(
                c.post(restart, ctx, "save", c.change(back, "改回交接时的人工决定。"))
            )["record"]
            (out / "restored.zip").write_bytes(c.download(restart, ctx, third))
            assert c.download(restart, ctx, first) == raw
            assert c.opening(restart, ctx, second)["record"] == second
            assert c.opening(restart, ctx)["history"] == [third, second, first]
            mark("restored")
    mark("offline")
    with isolated(tmp_path / "second", temporary=True) as another:
        assert settings.bucket != another.bucket and settings.dsn != another.dsn
        with service(another, image) as receiver:
            arrived, local = c.adopt(receiver, changed, second["sha256"])
            assert arrived["workspace"] != ctx["workspace"] and arrived["source"]["form"] == manual
            assert c.post(receiver, ctx, "handover", first["ref"]).status_code == 409
            assert local["preview"]["report"] == draft["report"]
            mark("secondReceiver")
            again = c.preview(receiver, arrived, c.trial(arrived, arrived["source"], 41.53))
            assert again["report"]["geometry"] == data["preview"]["report"]["geometry"]
            final = c.checked(
                c.post(receiver, arrived, "save", c.change(again, "仅凭转交包再次修改。"))
            )["record"]
            (out / "second-site.zip").write_bytes(c.download(receiver, arrived, final))
            assert c.opening(receiver, arrived)["record"] == final
            mark("secondEdit")
    c.emit(
        out,
        "journal.json",
        {
            "seconds": timings,
            "intake": ctx,
            "records": [first, second, third],
            "restarted": True,
            "stale": 409,
            "empty": True,
            "sourceUnchanged": True,
            "separateStores": True,
            "previousSiteOffline": True,
            "next": arrived,
            "final": final,
        },
    )


@pytest.mark.skipif(
    os.environ.get("CAD_LINUX_TEST") != "1",
    reason="Requires temporary stores and the local Linux app",
)
def test_receive_elapsed(tmp_path):
    """Additional timed replay. The fixed handover test above never sees this new project."""
    from time import perf_counter

    from scripts import insert_cases as sender
    from scripts import receive_cases as receiver

    image = os.environ.get("CAD_LINUX_IMAGE", "cad-design-workbench:v059")
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path)) / "clock"
    out.mkdir(parents=True, exist_ok=False)
    elapsed = {}

    def mark(key):
        elapsed[key] = round(perf_counter() - start, 3)

    with (
        isolated(tmp_path / "producer", temporary=True) as producer,
        service(producer, image) as web,
    ):
        receiver.fresh(web)
        start = perf_counter()
        project = sender.new_station(web)
        notice = project["notice"]
        mark("commissionToNotice")
        first = sender.preview(web, sender.trial(notice))
        issued = sender.save(web, sender.command(first))
        mark("firstEdit")
        manual = sender.preview(web, sender.trial(notice, issued, 41.53))
        latest = sender.save(web, sender.command(manual, "人工选择 41.53 mm，保护小轴和安装面。"))
        handover = sender.download(web, latest)
        mark("handover")
    mark("producerOffline")
    with isolated(tmp_path / "receiver", temporary=True) as target, service(target, image) as other:
        assert producer.bucket != target.bucket and producer.dsn != target.dsn
        ctx, _ = receiver.adopt(other, handover, latest["sha256"])
        mark("accepted")
        draft = receiver.preview(other, ctx, receiver.trial(ctx, ctx["source"], 41.52))
        mark("proposal")
        result = receiver.checked(
            receiver.post(
                other, ctx, "save", receiver.change(draft, "复核轴高极限余量后选用 41.52 mm。")
            )
        )["record"]
        assert receiver.opening(other, ctx)["record"] == result
        payload = receiver.download(other, ctx, result)
        mark("delivered")
    assert draft["report"]["geometry"] == first["report"]["geometry"]
    assert ctx["summary"]["height"] == 41.53 and result["form"]["trial"]["height"] == 41.52
    assert result["sha256"] == receiver.digest(payload)
    receiver.emit(
        out,
        "journal.json",
        {
            "seconds": elapsed,
            "freshReplay": True,
            "input": latest["sha256"],
            "output": result["sha256"],
            "humanMinutes": None,
            "humanJudgments": None,
            "externalCadCalls": 0,
            "isolatedReceiver": True,
            "senderSeries": project["series"],
            "recipient": ctx["workspace"],
            "changedAndReopened": True,
        },
    )
