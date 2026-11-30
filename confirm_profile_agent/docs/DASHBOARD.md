# Dashboard 与本地报告服务

## 1. 建索引

```bash
python3 -m confirm_profile_agent.cli index \
  --runs out/runs/lab-offline-full-v2 out/runs/stdio-full-v1 \
  --out out/index/demo
```

## 2. 生成静态 dashboard

```bash
python3 -m confirm_profile_agent.cli dashboard \
  --index out/index/demo/runs.sqlite \
  --out out/dashboard
```

打开：

```bash
open out/dashboard/index.html
```

Dashboard 会显示：

- run id、target、model、evidence mode；
- sessions / turns / with truth；
- confirmed violations；
- T0 candidates；
- baseline failures；
- 画像报告 / 聚合报告 / profile.json 链接。

## 3. 本地只读 HTTP 服务

```bash
python3 -m confirm_profile_agent.cli serve \
  --root out \
  --index out/index/demo/runs.sqlite \
  --host 127.0.0.1 \
  --port 8765
```

访问：

```text
http://127.0.0.1:8765/
```

`/` 会重定向到 `/dashboard/index.html`。服务只读，不提供任何写接口。

## 安全边界

- 默认只绑定 `127.0.0.1`。
- 非 loopback 地址必须显式传 `--allow-remote`。
- 无认证、无 TLS；不要直接暴露到公网。
- `SimpleHTTPRequestHandler` 限制在 `--root` 目录内；路径穿越请求返回 404。
- 不应把 API key、`.env` 或 lab 私有凭证放在 `--root` 下。
