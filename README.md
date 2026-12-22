# 信雅达行情（PWA Demo）

一个纯前端股票行情页：信雅达(600571) 实时现价（每 1 秒刷新）+ MA5/10/15/20/30 日均线，数据来自腾讯行情接口，浏览器直接跨域拉取，无后端。

> 本项目由"待办清单 PWA"演示改造而来，部署流程见下文，仍然适用。

## 本地预览

直接双击 `index.html` 用浏览器打开即可。

## 部署上线（3 步）

### 第 1 步：推到 GitHub

1. 在 <https://github.com/new> 新建一个**公开**仓库，比如叫 `my-todo-pwa`（不要勾选 README）
2. 在本目录（demo-pwa 文件夹）依次执行：

```bash
git init
git add .
git commit -m "init: todo pwa demo"
git branch -M main
git remote add origin https://github.com/<你的用户名>/my-todo-pwa.git
git push -u origin main
```

### 第 2 步：Vercel 一键部署

1. 打开 <https://vercel.com>，用 GitHub 登录
2. 点 **Add New... → Project** → 导入 `my-todo-pwa`
3. 什么都不用改（静态站点无构建步骤），点 **Deploy**
4. 等 10 秒，得到 `https://my-todo-pwa-xxx.vercel.app` 网址 ✅

> 国内访问 Vercel 不稳的话，改用 <https://dash.cloudflare.com> → Pages → "Connect to Git"，步骤几乎一样。

### 第 3 步：装到 iPhone 主屏幕

1. iPhone 用 **Safari** 打开部署后的网址
2. 点底部分享按钮 <img width="18" src="https://upload.wikimedia.org/wikipedia/commons/6/63/IOS_Share_icon.png"> → 下滑找到 **"添加到主屏幕"**
3. 点"添加"，桌面就出现「待办」图标，点开是**全屏、无地址栏**的独立 App 体验

## 以后再更新代码

```bash
git add . && git commit -m "update" && git push
```

Vercel/Cloudflare 检测到 push 会**自动重新部署**，手机端刷新即生效。

## 文件说明

| 文件 | 作用 |
|---|---|
| `index.html` | 页面 + 样式 + 逻辑（localStorage 存数据） |
| `manifest.json` | PWA 配置：名称、图标、全屏模式 |
| `icon.png` | 主屏幕图标（由 `make_icon.py` 生成） |
| `make_icon.py` | 图标生成脚本，不需要部署 |

## 已知限制（纯前端的边界）

- 数据只存在本机浏览器里，换手机/清缓存会丢 → 需要同步就得加后端（Supabase / LeanCloud 有免费额度）
- Safari 对 PWA 支持有限：iOS 上"添加到主屏幕"不读 manifest 图标，用的是 `<link rel="apple-touch-icon">`，本 demo 已处理
