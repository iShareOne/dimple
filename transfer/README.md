# 多账号网盘分享转存工具

同品牌多账号之间快速分享转存，支持 **百度网盘** 和 **夸克网盘**。

## 功能

- `ls` — 列出指定账号的文件/目录
- `share` — 从源账号分享指定路径，自动转存到多个目标账号
- `save` — 直接用已有的分享链接 + 提取码，批量转存到多个账号

## 快速开始

### 1. 安装依赖

```bash
cd transfer
pip install -r requirements.txt
```

### 2. 配置账号 Cookie

```bash
cp config.yaml.example config.yaml
```

编辑 `config.yaml`，填入各账号的 Cookie。

#### 百度网盘 Cookie 获取

1. 浏览器登录 [pan.baidu.com](https://pan.baidu.com)
2. F12 打开开发者工具 → Application → Cookies
3. 复制 `BDUSS` 和 `STOKEN` 的值，格式为：`BDUSS=xxx; STOKEN=xxx`

#### 夸克网盘 Cookie 获取

1. 浏览器登录 [pan.quark.cn](https://pan.quark.cn)
2. F12 打开开发者工具 → Network → 任选一个请求 → Request Headers → Cookie
3. 复制完整 Cookie 字符串

### 3. 使用

#### 列出文件

```bash
# 百度网盘
python cli.py ls baidu account_a /我的资源

# 夸克网盘
python cli.py ls quark account_a /我的资源
```

#### 从源账号分享 → 自动转存到其他账号

```bash
# 百度: 把 account_a 的 /电影/2024 目录分享并转存到 account_b 和 account_c
python cli.py share baidu account_a /电影/2024 --to account_b,account_c --dest /来自A

# 夸克: 同上
python cli.py share quark account_a /电影/2024 --to account_b,account_c --dest /来自A
```

#### 直接用分享链接转存

```bash
# 百度
python cli.py save baidu "https://pan.baidu.com/s/1xxxxxx" --pwd kiro --to account_b,account_c --dest /来自A

# 夸克
python cli.py save quark "https://pan.quark.cn/s/xxxxxx" --pwd kiro --to account_b,account_c --dest /来自A
```

## 项目结构

```
transfer/
├── cli.py                  # CLI 入口
├── config.yaml.example     # 配置模板
├── config.yaml             # 实际配置（不入库）
├── requirements.txt        # Python 依赖
├── README.md               # 本文件
└── accounts/
    ├── __init__.py
    ├── baidu.py            # 百度网盘模块
    └── quark.py            # 夸克网盘模块
```

## 参数说明

| 参数 | 说明 |
|------|------|
| `platform` | 平台名：`baidu` 或 `quark` |
| `account` | 账号别名（对应 config.yaml 中的 key） |
| `path` | 网盘中的目录路径 |
| `--to` | 目标账号列表，逗号分隔 |
| `--dest` | 转存到目标账号的哪个目录（默认 `/转存文件`） |
| `--pwd` | 分享提取码（默认 `kiro`） |
| `--config` | 自定义配置文件路径 |

## 注意事项

1. **Cookie 有效期**：Cookie 会过期（通常几周到几个月），过期后需重新从浏览器获取
2. **频率限制**：不要频繁调用，建议每次操作间隔几秒，避免触发平台风控
3. **大文件/大量文件**：分享转存本身是平台服务端操作，不消耗本地带宽
4. **同名冲突**：如果目标目录已存在同名文件，百度会报错（errno=12），夸克会自动重命名
5. **此工具仅限个人多账号间使用**，请勿用于传播他人版权内容

## License

MIT
