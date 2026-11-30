# 安装与打包

## 本地安装

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/confirm-profile --help
```

## Entrypoint

```text
confirm-profile = confirm_profile.cli:main
```

安装后可直接：

```bash
confirm-profile run --target mock --max-sessions 3 --report html --out out/runs/smoke
```

## 兼容性

- 运行依赖：无，纯标准库。
- Python：>= 3.9。
- `pyproject.toml` 提供现代 build-system。
- `setup.cfg` / `setup.py` 兼容旧 pip/setuptools 的 editable install。
- 已验证 Python 3.9 隔离 venv 安装与 mock run。
