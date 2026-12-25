# Babyformula · 婴幼儿配方注册资料查询

基于 [watepq/babyformula](https://github.com/watepq/babyformula) 改进。保留原作者署名和原始 [MIT 许可证](LICENSE)，详见 [NOTICE](NOTICE.md)。

**公开版只包含代码和虚构演示数据。** 不包含监管原始响应、真实产品数据库、Excel、标准原件、配料表或罐身图片。演示记录不对应真实产品或注册号。

## 本地运行

需要 Python 3.9 或更新版本，无需安装第三方 Python 包。

Windows PowerShell：

```powershell
.\run_local.ps1 -Rebuild
```

其他环境：

```sh
python3 server/build_db.py
python3 server/gen_standalone.py
python3 server/server.py
```

打开 [本地网页](http://127.0.0.1:8899)。离线使用可直接打开本地生成的 `web/standalone.html`。

## 可选的本地乳源证据库

导入注册资料并重建后，运行 `python scripts/update_evidence.py --refresh` 可从纽奶乐公开索引和标签转录页获取资料。此操作会批量联网，使用前请确认来源方允许访问和保存。已有本地快照时，省略 `--refresh` 即可离线复核。演示模式会拒绝此更新。

详情页展示判断依据与版本匹配状态。完整索引位于 `data/private/milk/乳源证据库.html`。生成的离线网页可能包含配料转录，请仅在本机使用。来源转录可能与手中包装有差异。

## 数据与验证

- 按运行日期构建有效期状态；来源时间、观察时间和构建日期分别记录。
- 失败和列表关键字段变化会触发详情重抓；旧详情不覆盖更新状态。
- 按注册号关联数据版本，支持牛乳、羊乳、混合乳源、乳源未判定四类筛选与依据查看；营养项只表示来源表列示，不表示疗效、优劣或合规结论。
- 查询、对比、版本来源和离线版均可用虚构样本测试。

运行 `python scripts/verify.py` 完成本地验证。实际资料导入和更新见 [部署说明](docs/LOCAL_DEPLOYMENT.md)，再发布约束见 [数据政策](docs/DATA_POLICY.md)。本项目不提供喂养建议。
