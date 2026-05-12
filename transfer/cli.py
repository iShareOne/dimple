#!/usr/bin/env python3
"""
多账号网盘分享转存 CLI 工具

用法:
    # 列出某账号的文件
    python cli.py ls baidu account_a /我的资源

    # 百度网盘: 从 account_a 分享，转存到 account_b 和 account_c
    python cli.py share baidu account_a /电影/2024 --to account_b,account_c --dest /来自A

    # 百度网盘: 直接用分享链接转存到多个账号
    python cli.py save baidu "https://pan.baidu.com/s/1xxxx" --pwd kiro --to account_b,account_c --dest /来自A

    # 夸克网盘: 从 account_a 分享，转存到 account_b 和 account_c
    python cli.py share quark account_a /电影/2024 --to account_b,account_c

    # 夸克网盘: 直接用分享链接转存到多个账号
    python cli.py save quark "https://pan.quark.cn/s/xxxx" --pwd kiro --to account_b,account_c
"""

import sys
import os
import argparse
import yaml

# 添加模块路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from accounts.baidu import BaiduPan
from accounts.quark import QuarkPan


# ------------------------------------------------------------------
# 配置加载
# ------------------------------------------------------------------

def load_config(config_path: str = None) -> dict:
    """加载配置文件"""
    if config_path is None:
        config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.yaml")

    if not os.path.exists(config_path):
        print(f"❌ 配置文件不存在: {config_path}")
        print(f"   请复制 config.yaml.example 为 config.yaml 并填入 Cookie")
        sys.exit(1)

    with open(config_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_client(platform: str, account_name: str, config: dict):
    """根据平台和账号名创建客户端实例"""
    platform = platform.lower()
    if platform not in config:
        print(f"❌ 配置中没有找到平台: {platform}")
        print(f"   可用平台: {list(config.keys())}")
        sys.exit(1)

    accounts = config[platform]
    if account_name not in accounts:
        print(f"❌ 配置中没有找到账号: {platform}/{account_name}")
        print(f"   可用账号: {list(accounts.keys())}")
        sys.exit(1)

    cookie = accounts[account_name]["cookie"]
    if platform == "baidu":
        return BaiduPan(cookie=cookie, name=f"baidu/{account_name}")
    elif platform == "quark":
        return QuarkPan(cookie=cookie, name=f"quark/{account_name}")
    else:
        print(f"❌ 不支持的平台: {platform}")
        sys.exit(1)


# ------------------------------------------------------------------
# 命令: ls - 列出文件
# ------------------------------------------------------------------

def cmd_ls(args, config):
    """列出指定账号下的文件"""
    client = get_client(args.platform, args.account, config)
    dir_path = args.path or "/"

    print(f"\n📂 [{args.platform}/{args.account}] {dir_path}\n")
    print(f"{'类型':<6} {'大小':<12} {'名称':<40} {'ID'}")
    print("-" * 90)

    if args.platform == "baidu":
        files = client.list_files(dir_path=dir_path)
        for f in files:
            ftype = "📁" if f.get("isdir") == 1 else "📄"
            size = _human_size(f.get("size", 0))
            name = f.get("server_filename", "")
            fid = f.get("fs_id", "")
            print(f"{ftype:<6} {size:<12} {name:<40} {fid}")

    elif args.platform == "quark":
        # 夸克需要 fid，如果给了路径需要逐级查找
        pdir_fid = "0"
        if dir_path != "/":
            pdir_fid = _resolve_quark_path(client, dir_path)
        files = client.list_files(pdir_fid=pdir_fid)
        for f in files:
            ftype = "📁" if f.get("dir") else "📄"
            size = _human_size(f.get("size", 0))
            name = f.get("file_name", "")
            fid = f.get("fid", "")
            print(f"{ftype:<6} {size:<12} {name:<40} {fid}")

    print()


# ------------------------------------------------------------------
# 命令: share - 分享并转存
# ------------------------------------------------------------------

def cmd_share(args, config):
    """从源账号分享指定目录，然后转存到目标账号"""
    platform = args.platform
    source = get_client(platform, args.account, config)
    targets = [name.strip() for name in args.to.split(",")]
    dest_dir = args.dest or "/转存文件"

    print(f"\n🚀 [{platform}] 从 {args.account} 分享 → 转存到 {targets}")
    print(f"   源路径: {args.path}")
    print(f"   目标路径: {dest_dir}\n")

    # 1. 获取要分享的文件 ID
    if platform == "baidu":
        _share_baidu(source, args.path, targets, dest_dir, config, platform)
    elif platform == "quark":
        _share_quark(source, args.path, targets, dest_dir, config, platform)


def _share_baidu(source: BaiduPan, path: str, targets: list, dest_dir: str, config: dict, platform: str):
    """百度网盘分享转存流程"""
    # 列出源路径获取 fs_id
    parent = "/".join(path.rstrip("/").split("/")[:-1]) or "/"
    dir_name = path.rstrip("/").split("/")[-1]

    files = source.list_files(dir_path=parent)
    target_file = None
    for f in files:
        if f.get("server_filename") == dir_name:
            target_file = f
            break

    if target_file is None:
        # 可能 path 本身就是完整路径，尝试直接列它
        files = source.list_files(dir_path=path)
        if files:
            fid_list = [f["fs_id"] for f in files]
        else:
            print(f"❌ 未找到路径: {path}")
            return
    else:
        fid_list = [target_file["fs_id"]]

    # 2. 创建分享
    print(f"   📤 正在创建分享...")
    share_result = source.share(fid_list=fid_list, pwd="kiro", period=7)
    link = share_result["link"]
    pwd = share_result["pwd"]
    print(f"   ✅ 分享链接: {link}")
    print(f"   🔑 提取码: {pwd}\n")

    # 3. 逐个转存到目标账号
    surl = BaiduPan.parse_share_url(link)
    for target_name in targets:
        target = get_client(platform, target_name, config)
        print(f"   📥 转存到 {target_name} → {dest_dir} ...", end=" ")
        try:
            info = target.get_share_info(surl=surl, pwd=pwd)
            fs_ids = [f["fs_id"] for f in info["file_list"]]
            target.save_shared(
                shareid=info["shareid"],
                uk=info["uk"],
                fs_ids=fs_ids,
                dest_dir=dest_dir,
            )
            print("✅ 成功")
        except Exception as e:
            print(f"❌ 失败: {e}")


def _share_quark(source: QuarkPan, path: str, targets: list, dest_dir: str, config: dict, platform: str):
    """夸克网盘分享转存流程"""
    # 解析路径获取 fid
    fid = _resolve_quark_path(source, path)

    # 2. 创建分享
    print(f"   📤 正在创建分享...")
    share_result = source.share(fid_list=[fid], pwd="kiro")
    share_url = share_result["share_url"]
    pwd = share_result["pwd"]
    print(f"   ✅ 分享链接: {share_url}")
    print(f"   🔑 提取码: {pwd}\n")

    # 3. 逐个转存到目标账号
    for target_name in targets:
        target = get_client(platform, target_name, config)
        print(f"   📥 转存到 {target_name} → {dest_dir} ...", end=" ")
        try:
            # 如果 dest_dir 不是根目录，先创建目录
            dest_fid = "0"
            if dest_dir and dest_dir != "/":
                dest_fid = target.create_folder(dir_name=dest_dir.strip("/"))

            target.save_shared_simple(
                share_url=share_url,
                pwd=pwd,
                dest_fid=dest_fid,
            )
            print("✅ 成功")
        except Exception as e:
            print(f"❌ 失败: {e}")


# ------------------------------------------------------------------
# 命令: save - 直接用链接转存
# ------------------------------------------------------------------

def cmd_save(args, config):
    """直接用分享链接转存到多个目标账号"""
    platform = args.platform
    targets = [name.strip() for name in args.to.split(",")]
    dest_dir = args.dest or "/转存文件"
    link = args.link
    pwd = args.pwd

    print(f"\n📥 [{platform}] 转存分享链接到 {targets}")
    print(f"   链接: {link}")
    print(f"   提取码: {pwd}")
    print(f"   目标路径: {dest_dir}\n")

    if platform == "baidu":
        surl = BaiduPan.parse_share_url(link)
        for target_name in targets:
            target = get_client(platform, target_name, config)
            print(f"   📥 转存到 {target_name} → {dest_dir} ...", end=" ")
            try:
                info = target.get_share_info(surl=surl, pwd=pwd)
                fs_ids = [f["fs_id"] for f in info["file_list"]]
                target.save_shared(
                    shareid=info["shareid"],
                    uk=info["uk"],
                    fs_ids=fs_ids,
                    dest_dir=dest_dir,
                )
                print("✅ 成功")
            except Exception as e:
                print(f"❌ 失败: {e}")

    elif platform == "quark":
        for target_name in targets:
            target = get_client(platform, target_name, config)
            print(f"   📥 转存到 {target_name} → {dest_dir} ...", end=" ")
            try:
                dest_fid = "0"
                if dest_dir and dest_dir != "/":
                    dest_fid = target.create_folder(dir_name=dest_dir.strip("/"))

                target.save_shared_simple(
                    share_url=link,
                    pwd=pwd,
                    dest_fid=dest_fid,
                )
                print("✅ 成功")
            except Exception as e:
                print(f"❌ 失败: {e}")

    print("\n🎉 全部完成！\n")


# ------------------------------------------------------------------
# 辅助函数
# ------------------------------------------------------------------

def _resolve_quark_path(client: QuarkPan, path: str) -> str:
    """
    根据路径字符串逐级解析夸克网盘的 fid
    例如 /电影/2024 → 根目录找"电影" → 在"电影"下找"2024"
    """
    parts = [p for p in path.strip("/").split("/") if p]
    current_fid = "0"

    for part in parts:
        files = client.list_files(pdir_fid=current_fid)
        found = False
        for f in files:
            if f.get("file_name") == part:
                current_fid = f["fid"]
                found = True
                break
        if not found:
            raise FileNotFoundError(f"夸克网盘中未找到: /{'/'.join(parts[:parts.index(part)+1])}")

    return current_fid


def _human_size(size_bytes: int) -> str:
    """将字节转换为人类可读的大小"""
    if size_bytes == 0:
        return "-"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    size = float(size_bytes)
    while size >= 1024 and i < len(units) - 1:
        size /= 1024
        i += 1
    return f"{size:.1f} {units[i]}"


# ------------------------------------------------------------------
# 主入口
# ------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="多账号网盘分享转存工具（百度网盘 / 夸克网盘）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python cli.py ls baidu account_a /我的资源
  python cli.py share baidu account_a /电影/2024 --to account_b,account_c --dest /来自A
  python cli.py save baidu "https://pan.baidu.com/s/1xxxx" --pwd kiro --to account_b,account_c
  python cli.py save quark "https://pan.quark.cn/s/xxxx" --pwd kiro --to account_b,account_c
        """,
    )
    parser.add_argument("--config", "-c", help="配置文件路径（默认: transfer/config.yaml）")
    subparsers = parser.add_subparsers(dest="command", help="子命令")

    # ls 命令
    ls_parser = subparsers.add_parser("ls", help="列出文件")
    ls_parser.add_argument("platform", choices=["baidu", "quark"], help="平台")
    ls_parser.add_argument("account", help="账号别名")
    ls_parser.add_argument("path", nargs="?", default="/", help="目录路径（默认 /）")

    # share 命令
    share_parser = subparsers.add_parser("share", help="分享并转存到其他账号")
    share_parser.add_argument("platform", choices=["baidu", "quark"], help="平台")
    share_parser.add_argument("account", help="源账号别名")
    share_parser.add_argument("path", help="要分享的文件/目录路径")
    share_parser.add_argument("--to", required=True, help="目标账号列表（逗号分隔）")
    share_parser.add_argument("--dest", default="/转存文件", help="转存目标路径（默认: /转存文件）")
    share_parser.add_argument("--pwd", default="kiro", help="分享提取码（默认: kiro）")

    # save 命令
    save_parser = subparsers.add_parser("save", help="用分享链接直接转存")
    save_parser.add_argument("platform", choices=["baidu", "quark"], help="平台")
    save_parser.add_argument("link", help="分享链接")
    save_parser.add_argument("--pwd", required=True, help="提取码")
    save_parser.add_argument("--to", required=True, help="目标账号列表（逗号分隔）")
    save_parser.add_argument("--dest", default="/转存文件", help="转存目标路径（默认: /转存文件）")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(0)

    config = load_config(args.config)

    if args.command == "ls":
        cmd_ls(args, config)
    elif args.command == "share":
        cmd_share(args, config)
    elif args.command == "save":
        cmd_save(args, config)


if __name__ == "__main__":
    main()
