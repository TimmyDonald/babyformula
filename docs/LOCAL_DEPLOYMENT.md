# 本地部署

## 演示模式

在仓库根目录运行 `.\run_local.ps1 -Rebuild`（Windows）或依次运行：

```sh
python3 server/build_db.py
python3 server/gen_standalone.py
python3 server/server.py
```

没有 `data/raw/list_all.json` 时，构建器使用 `tests/fixtures` 下的虚构演示数据。浏览器访问 [本地网页](http://127.0.0.1:8899)，或打开本地生成的 `web/standalone.html`。服务仅绑定回环地址；按 Ctrl+C 停止。

## 本地更新

确认数据来源允许你的预定用途后，从 [监管查询入口](https://ypzsx.gsxt.gov.cn/specialfood/#/food) 核对来源。脚本依赖上游沿用的接口，服务状态、格式及可用性可能变化。仅在需要时运行，保留备份：

```sh
python3 scripts/fetch_list_all.py
python3 scripts/fetch_details_all.py --refresh-days 30 --max-items 50
python3 server/build_db.py
python3 server/gen_standalone.py
python3 scripts/verify.py --skip-rebuild
```

详情失败会保留失败记录并返回非零退出码，下次会重试。分批抓取可用 `--max-items`，全量重抓可加 `--force`。本地原始资料及生成产物均已排除出 Git。示例数据只用于演示，不和真实资料混用。
