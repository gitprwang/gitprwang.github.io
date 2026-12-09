# 个人主页维护约定

- 此仓库同时发布 GitHub Pages 和中国科大主页，具体步骤见 `docs/deployment.md`。
- 共用内容，分别使用 `_config.yml` 和 `_config.yml,_config.ustc.yml` 构建；不得把单位站点的 `/~wx309` 路径写死到共享模板中。
- `server.md` 和 `terminal_proxy.txt` 是本地配置，不打印凭据，不提交，不打包发布。备份放 `.deploy-backups/`。
- 修改前检查工作区，保留用户的既有内容。发布前检查实际 diff，并验证两个构建产物。
- 首页论文列表以 `_data/publications.json` 中用户确认的清单为准，保留条目顺序、作者加粗和通讯作者标记；不要用 Google Scholar 全量列表覆盖。`记录.md` 是本地原始笔记，不进入网页产物。
- GitHub Pages 发布 `main`；单位 FTP 仅发布经过检查的 `_site/ustc/`，先备份再覆盖，保留服务器中的其他目录和文件。
- 有 Ruby 时运行 `python scripts/build_sites.py`；否则通过 GitHub Actions 取得同一提交的双站产物，不使用陈旧的 `_site` 目录冒充新构建。
- 发布操作不能仅凭上传成功判定完成，必须检查两个公开地址及关键资源。论文快照日期以 `assets/data/gs_data.json` 的 `updated` 为准，不声称它是实时数据。
