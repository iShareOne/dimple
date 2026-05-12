"""
夸克网盘 - 分享 & 转存模块
接口基于 drive-pc.quark.cn Web 端，需要登录态 Cookie
"""

import re
import json
import time
import requests
from urllib.parse import urlparse, parse_qs


class QuarkPan:
    """夸克网盘操作封装"""

    API_BASE = "https://drive-pc.quark.cn/1/clouddrive"
    SHARE_BASE = "https://drive-pc.quark.cn/1/clouddrive/share"
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Referer": "https://pan.quark.cn/",
        "Origin": "https://pan.quark.cn",
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
    }

    def __init__(self, cookie: str, name: str = "unnamed"):
        self.name = name
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)
        self.session.cookies.update(self._parse_cookie(cookie))

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_cookie(raw: str) -> dict:
        """把 'K1=V1; K2=V2' 格式的字符串转成 dict"""
        pairs = {}
        for item in raw.split(";"):
            item = item.strip()
            if "=" in item:
                k, v = item.split("=", 1)
                pairs[k.strip()] = v.strip()
        return pairs

    def _common_params(self) -> dict:
        """通用查询参数"""
        return {
            "pr": "ucpro",
            "fr": "pc",
            "uc_param_str": "",
        }

    # ------------------------------------------------------------------
    # 文件列表（用于选择要分享的子目录）
    # ------------------------------------------------------------------

    def list_files(self, pdir_fid: str = "0", page: int = 1, size: int = 100) -> list:
        """
        列出指定目录下的文件/文件夹

        Args:
            pdir_fid: 父目录 fid，根目录为 "0"
            page: 页码
            size: 每页数量

        Returns:
            [{"fid": ..., "file_name": ..., "dir": True/False, "size": ...}, ...]
        """
        url = f"{self.API_BASE}/file/sort"
        params = {
            **self._common_params(),
            "_page": page,
            "_size": size,
            "_fetch_total": 1,
            "_fetch_sub_dirs": 0,
            "_sort": "file_type:asc,updated_at:desc",
            "pdir_fid": pdir_fid,
        }
        resp = self.session.get(url, params=params, timeout=15)
        data = resp.json()
        if data.get("code") == 0:
            return data.get("data", {}).get("list", [])
        raise RuntimeError(f"[{self.name}] 列目录失败: {data}")

    # ------------------------------------------------------------------
    # 分享功能（源账号调用）
    # ------------------------------------------------------------------

    def share(self, fid_list: list, pwd: str = "kiro", expired_type: int = 2) -> dict:
        """
        创建私密分享链接

        Args:
            fid_list: 文件/目录的 fid 列表
            pwd: 提取码（4位）
            expired_type: 过期类型 1=1天 2=7天 3=30天 4=永久

        Returns:
            {"share_id": ..., "share_url": "https://pan.quark.cn/s/xxxx", "pwd": "kiro"}
        """
        url = f"{self.SHARE_BASE}/create"
        params = self._common_params()
        payload = {
            "fid_list": fid_list,
            "title": "分享文件",
            "url_type": 2,  # 私密分享
            "expired_type": expired_type,
            "passcode": pwd,
        }
        resp = self.session.post(url, params=params, json=payload, timeout=15)
        data = resp.json()
        if data.get("code") == 0:
            share_data = data.get("data", {})
            return {
                "share_id": share_data.get("share_id"),
                "share_url": share_data.get("share_url", ""),
                "pwd": pwd,
            }
        raise RuntimeError(f"[{self.name}] 分享失败: {data}")

    # ------------------------------------------------------------------
    # 转存功能（目标账号调用）
    # ------------------------------------------------------------------

    def get_share_info(self, share_url: str, pwd: str) -> dict:
        """
        获取分享文件信息

        Args:
            share_url: 分享链接（如 https://pan.quark.cn/s/xxxxxx）
            pwd: 提取码

        Returns:
            {"share_id": ..., "stoken": ..., "file_list": [...]}
        """
        pwd_id = self._parse_share_url(share_url)

        # 1. 获取 stoken（验证提取码）
        token_url = f"{self.SHARE_BASE}/sharepage/token"
        params = self._common_params()
        payload = {"pwd_id": pwd_id, "passcode": pwd}
        resp = self.session.post(token_url, params=params, json=payload, timeout=15)
        data = resp.json()
        if data.get("code") != 0:
            raise RuntimeError(f"[{self.name}] 验证提取码失败: {data}")

        stoken = data.get("data", {}).get("stoken", "")

        # 2. 获取分享文件列表
        detail_url = f"{self.SHARE_BASE}/sharepage/detail"
        params = {
            **self._common_params(),
            "pwd_id": pwd_id,
            "stoken": stoken,
            "pdir_fid": "0",
            "_page": 1,
            "_size": 100,
            "_fetch_banner": 0,
            "_fetch_share": 1,
            "_fetch_total": 1,
            "_sort": "file_type:asc,updated_at:desc",
        }
        resp = self.session.get(detail_url, params=params, timeout=15)
        detail_data = resp.json()
        if detail_data.get("code") != 0:
            raise RuntimeError(f"[{self.name}] 获取分享详情失败: {detail_data}")

        file_list = detail_data.get("data", {}).get("list", [])
        share_info = detail_data.get("data", {}).get("share", {})

        return {
            "share_id": share_info.get("share_id", ""),
            "stoken": stoken,
            "pwd_id": pwd_id,
            "file_list": file_list,
        }

    def save_shared(
        self,
        pwd_id: str,
        stoken: str,
        fid_list: list,
        fid_token_list: list,
        dest_fid: str = "0",
    ) -> dict:
        """
        转存分享文件到自己的网盘

        Args:
            pwd_id: 分享链接标识
            stoken: 验证后获得的 stoken
            fid_list: 要转存的 fid 列表
            fid_token_list: 对应的 share_fid_token 列表
            dest_fid: 保存目标目录的 fid（"0" 为根目录）

        Returns:
            接口返回的 JSON
        """
        url = f"{self.SHARE_BASE}/sharepage/save"
        params = {
            **self._common_params(),
            "__dt": int(random_dt()),
            "__t": int(time.time() * 1000),
        }
        payload = {
            "fid_list": fid_list,
            "fid_token_list": fid_token_list,
            "to_pdir_fid": dest_fid,
            "pwd_id": pwd_id,
            "stoken": stoken,
            "pdir_fid": "0",
            "scene": "link",
        }
        resp = self.session.post(url, params=params, json=payload, timeout=30)
        data = resp.json()
        if data.get("code") == 0:
            task_id = data.get("data", {}).get("task_id", "")
            if task_id:
                # 异步任务，需要轮询
                return self._wait_task(task_id)
            return data
        raise RuntimeError(f"[{self.name}] 转存失败: {data}")

    def save_shared_simple(self, share_url: str, pwd: str, dest_fid: str = "0") -> dict:
        """
        一步到位：输入分享链接+提取码，转存全部文件

        Args:
            share_url: 分享链接
            pwd: 提取码
            dest_fid: 保存目标目录 fid（"0" 为根目录）

        Returns:
            转存结果
        """
        info = self.get_share_info(share_url, pwd)
        fid_list = [f["fid"] for f in info["file_list"]]
        fid_token_list = [f.get("share_fid_token", "") for f in info["file_list"]]
        return self.save_shared(
            pwd_id=info["pwd_id"],
            stoken=info["stoken"],
            fid_list=fid_list,
            fid_token_list=fid_token_list,
            dest_fid=dest_fid,
        )

    # ------------------------------------------------------------------
    # 创建目录（用于指定转存目标路径）
    # ------------------------------------------------------------------

    def create_folder(self, dir_name: str, pdir_fid: str = "0") -> str:
        """
        在指定目录下创建文件夹

        Args:
            dir_name: 文件夹名称
            pdir_fid: 父目录 fid

        Returns:
            新建目录的 fid
        """
        url = f"{self.API_BASE}/file"
        params = self._common_params()
        payload = {
            "pdir_fid": pdir_fid,
            "file_name": dir_name,
            "dir_path": "",
            "dir_init_lock": False,
        }
        resp = self.session.post(url, params=params, json=payload, timeout=15)
        data = resp.json()
        if data.get("code") == 0:
            return data.get("data", {}).get("fid", "")
        # 如果目录已存在，尝试从列表中找
        if data.get("code") == 23008:
            files = self.list_files(pdir_fid)
            for f in files:
                if f.get("file_name") == dir_name and f.get("dir"):
                    return f["fid"]
        raise RuntimeError(f"[{self.name}] 创建目录失败: {data}")

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    def _wait_task(self, task_id: str, max_retry: int = 10) -> dict:
        """轮询异步任务状态"""
        url = f"{self.API_BASE}/task"
        params = {
            **self._common_params(),
            "task_id": task_id,
            "retry_index": 0,
        }
        for i in range(max_retry):
            time.sleep(1)
            params["retry_index"] = i
            resp = self.session.get(url, params=params, timeout=15)
            data = resp.json()
            if data.get("code") == 0:
                status = data.get("data", {}).get("status", 0)
                if status == 2:  # 完成
                    return data
                elif status == 4:  # 失败
                    raise RuntimeError(f"[{self.name}] 转存任务失败: {data}")
            time.sleep(1)
        raise RuntimeError(f"[{self.name}] 转存任务超时")

    @staticmethod
    def _parse_share_url(url: str) -> str:
        """
        从分享链接中提取 pwd_id

        支持格式:
          https://pan.quark.cn/s/xxxxxx
        """
        m = re.search(r"/s/([A-Za-z0-9]+)", url)
        if m:
            return m.group(1)
        raise ValueError(f"无法解析夸克分享链接: {url}")


def random_dt() -> int:
    """生成随机 __dt 参数"""
    import random
    return random.randint(100, 9999)
