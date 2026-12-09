# 个人主页维护与双站发布

两站共用 `_pages/about.md`、`_data/navigation.yml`、`images/` 和 `_includes/`。

| 站点 | 构建配置 | 产物 | 发布方式 |
| --- | --- | --- | --- |
| https://gitprwang.github.io/ | `_config.yml` | `_site/github/` | 推送 `main` 后由现有 GitHub Pages 自动发布 |
| http://home.ustc.edu.cn/~wx309/ | `_config.yml,_config.ustc.yml` | `_site/ustc/` | 本机 Python FTP 脚本上传 `/public_html` |

## 修改内容

- 简介、招生信息：`_pages/about.md`
- 姓名、单位、邮箱、头像位置：`_config.yml`
- 导航：`_data/navigation.yml`
- 图片：`images/`
- 论文清单：`_data/publications.json`，按数组顺序显示，`citation` 支持 Markdown 加粗
- 页面结构和论文显示：`_includes/`

站内地址使用 Liquid 的 `relative_url`，例如 `{{ '/images/wx.jpg' | relative_url }}`。完整元数据地址使用 `absolute_url`。这样单位站点的 `/~wx309` 前缀会保留。

当前首页按用户提供的 `记录.md` 清单维护，15 条原始引文保存在 `_data/publications.json`，保留原顺序、作者加粗、通讯作者标记及书目信息。Jekyll 在构建时生成完整列表，无需等待 JavaScript 或网络请求。首页设置 `publications_source: curated`，不会加载 Scholar 列表脚本，也不会被 Scholar 自动覆盖。原始 `记录.md` 保留在本机，并排除出网页产物。

旧的 Scholar 抓取与快照工具仍保留，但不驱动当前首页的论文列表；更新论文应修改 `_data/publications.json` 并重新发布两站。

## 构建与检查

有 Ruby/Bundler 的电脑：

```powershell
bundle install
python scripts/build_sites.py
```

没有 Ruby 的电脑可使用 [Build both sites](https://github.com/gitprwang/gitprwang.github.io/actions/workflows/build-sites.yml)：

1. 推送修改到 `codex/` 开头的分支，或提交到 `main`。
2. 等待该提交的工作流成功，下载同一提交的 `homepage-<完整提交 SHA>` artifact。
3. 解压到 `_site/`，应得到 `_site/github/index.html` 和 `_site/ustc/index.html`。不要把 ZIP 上传到 FTP。
4. 发布前再次校验：

```powershell
python scripts/validate_site.py --site _site/github --target github
python scripts/validate_site.py --site _site/ustc --target ustc
python scripts/deploy_ftp.py --site _site/ustc --dry-run
```

工作流会检查两站的导航、资源、canonical、sitemap、图标、论文清单内容与顺序，以及私密文件排除。FTP 单元测试使用内存模拟，不接触服务器。

## 发布到两个地址

先确认 Git diff 仅包含计划公开的内容。`main` 更新即触发 GitHub Pages；将经过验证的分支快进合并并推送后，检查 Pages 部署成功。单位服务器使用同一个提交对应的 `ustc` 产物：

```powershell
python scripts/deploy_ftp.py --check
python scripts/deploy_ftp.py --site _site/ustc
```

`server.md` 从 `server.example.md` 复制后在本机填写。也可用 `FTP_HOST`、`FTP_PORT`、`FTP_USERNAME`、`FTP_PASSWORD`、`FTP_DIRECTORY`、`FTP_PROTOCOL` 环境变量覆盖。脚本不会把密码写入日志；当前服务器配置为 FTP，中文欢迎信息使用 `gb18030` 解码。若服务器以后支持 FTPS，可显式设置 `protocol: ftps`，脚本不会自动降级。

每次覆盖前，脚本把所有将被覆盖的远端文件备份到 `.deploy-backups/<时间与编号>/`。任何备份失败都会停止上传。上传采用临时文件、读回 SHA-256 校验、重命名；`index.html` 最后替换。FTP 不支持整个网站的事务切换，上传中途失败时可能已有部分资源更新，应使用本次备份恢复。

脚本不会删除服务器其他文件，包括 `lecture/`、`guoneng/`。删除过期页面或资源需单独核对。不要把仓库根目录、`server.md`、`terminal_proxy.txt` 或备份目录上传。

发布后打开两个站点，检查导航、头像、论文列表和手机布局。单位 HTTP 地址若被本机代理阻断，应直连该域名；不要把 HTTPS 超时误判为 HTTP 站点失效。

## 恢复单位站点

```powershell
python scripts/deploy_ftp.py --restore .deploy-backups/<对应备份目录名>
```

恢复会验证备份的目标服务器与 SHA-256，并先备份当前远端文件；本次新增文件会保留，不做自动删除。备份包含公开网页旧版本，只保存在本机。GitHub Pages 可通过 `git revert <提交>` 后重新推送恢复，不要强推重写历史。
