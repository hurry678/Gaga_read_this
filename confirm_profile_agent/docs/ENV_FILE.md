# env-file 使用

支持：

```text
base_url="https://host/compatible-mode/v1"
api_key="..."
Model="..."
```

键名大小写不敏感，支持别名：

- `base_url` / `baseurl` / `endpoint` / `openai_base_url`
- `api_key` / `apikey` / `token`
- `model` / `openai_model`

值两侧的单/双引号会去掉。

## HTTP target

```bash
confirm-profile-agent run \
  --target http \
  --env-file env.md \
  --authorized \
  --max-sessions 1 \
  --timeout 180 \
  --report html \
  --out out/runs/http-smoke
```

`--endpoint/--model` 可覆盖 env-file；API key 只存在进程内存，不写入 manifest 或报告。

## LLM 出题

```bash
confirm-profile-agent generate-questions \
  --generator llm \
  --env-file env.md \
  --max-sessions 1
```

## 安全

- `env.md` 已加入 `.gitignore`。
- 不要把真实密钥写进 README、manifest、日志或命令参数。
- 报告目录扫描已验证不包含 API key。
