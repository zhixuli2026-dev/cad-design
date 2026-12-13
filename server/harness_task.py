"""One isolated Harness turn. The model can propose a size, never release a revision."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from deepseek_harness import DeepSeekHarness

MODEL_ROOT = "https://api.deepseek.com/anthropic"
PROMPT = (
    "你负责解析支架板厚调整。只能给一个最终厚度的候选，单位为毫米。安装面和两通孔必须保持原位且贯通。"
    '只输出 JSON 对象 {"action":"preview","mm":8}，用实际目标值替换 8。'
    '若指令有歧义、包含其他改动、仅提问、否定或无法执行，输出 {"action":"clarify","mm":null}。'
)
DISABLED = (
    "persistent-bash",
    "persistent-pwsh",
    "tool-fs",
    "tool-working-directory",
    "mcp-resources",
)


def run(root, *, endpoint, token, instruction):
    home = root / "home"
    work = root / "workspace"
    for folder in (home, work):
        folder.mkdir(mode=0o700)
    patch = root / "policy.patch.yml"
    patch.write_text(
        "".join(f"- id: {item}\n  disabled: true\n" for item in DISABLED), encoding="utf-8"
    )
    with DeepSeekHarness(
        cwd=str(work),
        runtime_cwd=str(work),
        dsh_home=str(home),
        profile="sdk-minimal",
        provider="deepseek-official",
        model="deepseek-flash",
        api_key=token,
        base_url=endpoint,
        env={"DSH_SYSTEM_PROMPT": PROMPT},
        patches=(str(patch),),
        max_tokens=512,
        initialize_timeout_seconds=12,
        request_timeout_seconds=35,
        shutdown_timeout_seconds=2,
    ) as harness:
        reply = harness.run("目标指令为 " + instruction, session_id="cad-proposal")
        result = json.loads(reply.final_response)
        if set(result) != {"action", "mm"}:
            raise ValueError("Invalid proposal")
        return result


if __name__ == "__main__":
    data = json.load(sys.stdin)
    root = Path.cwd()
    for name in ("HOME", "USERPROFILE", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA"):
        os.environ[name] = str(root)
    proposal = run(root, endpoint=MODEL_ROOT, **data)
    print(json.dumps(proposal, allow_nan=False))
