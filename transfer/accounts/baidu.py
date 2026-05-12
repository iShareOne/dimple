"""
百度网盘 - 分享 & 转存模块
接口基于 pan.baidu.com Web 端，需要登录态 Cookie（BDUSS + STOKEN）
"""

import re
import time
import requests
from urllib.parse import urlparse, parse_qs


class BaiduPan:
    """百度网盘操作封装"""

    BASE = "https://pan.baidu.com"
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Referer": "https://pan.baidu.com/disk/home",
    }

    def __init__(self, cookie: str, name: str = "unnamed"):
        self.name = name
        self.session = requests.Session()
        self.session.headers.update(self.HEADERS)
        self.session.cookies.update(self._parse_cookie(cookie))
        self._bdstoken = None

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

    @property
    def bdstoken(self) -> str:
        """懒加载 bdstoken（防 CSRF 令牌）"""
        if self._bdstoken is None:
            self._bdstoken = self._get_bdstoken()
        return self._bdstoken

    def _get_bdstoken(self) -> str:
        url = f"{self.BASE}/api/gettemplatevariable?clienttype=0&app_id=250528&fields=[%22bdstoken%22]"
        resp = self.session.get(url, timeout=15)
        data = resp.json()
        if data.get("errno") == 0:
            return data["result"]["bdstoken"]
        raise RuntimeError(f"[{self.name}] 获取 bdstoken 失败: {data}")

    # ------------------------------------------------------------------
    # 分享功能（源账号调用）
    # ------------------------------------------------------------------

    def share(self, fid_list: list, pwd: str = "kiro", period: int = 7) -> dict:
        """
        创建私密分享链接

        Args:
            fid_list: 文件/目录的 fs_id 列表
            pwd: 4 位提取码
            period: 有效期天数 (1/7/0=永久)

        Returns:
            {"link": "https://pan.baidu.com/s/xxxx", "pwd": "kiro"}
        """
        url = f"{self.BASE}/share/set?channel=chunlei&bdstoken={self.bdstoken}"
        payload = {
            "fid_list": str(fid_list),
            "schannel": 4,  # 私密分享
            "channel_list": "[]",
            "period": period,
            "pwd": pwd,
        }
        resp = self.session.post(url, data=payload, timeout=15)
        data = resp.json()
        if data.get("errno") == 0:
            return {"link": data["link"], "pwd": pwd}
        raise RuntimeError(f"[{self.name}] 分享失败: {data}")

    # ------------------------------------------------------------------
    # 转存功能（目标账号调用）
    # ------------------------------------------------------------------

    def get_share_info(self, surl: str, pwd: str) -> dict:
        """
        验证分享链接并获取文件列表

        Args:
            surl: 分享短链标识（从链接中提取 /s/ 后的部分）
            pwd: 4 位提取码

        Returns:
            {"shareid": ..., "uk": ..., "file_list": [...]}
        """
        # 1. 验证提取码
        verify_url = f"{self.BASE}/share/verify?surl={surl}&bdstoken={self.bdstoken}"
        payload = {"pwd": pwd, "vcode": "", "vcode_str": ""}
        resp = self.session.post(verify_url, data=payload, timeout=15)
        data = resp.json()
        if data.get("errno") != 0:
            raise RuntimeError(f"[{self.name}] 验证提取码失败: {data}")

        randsk = data.get("randsk", "")

        # 2. 获取分享页文件列表
        list_url = (
            f"{self.BASE}/share/list?"
            f"shareid=&uk=&surl={surl}&dir=%2F&page=1&num=100"
            f"&bdstoken={self.bdstoken}"
        )
        # 需要先访问分享页拿 shareid 和 uk
        page_url = f"{self.BASE}/s/1{surl}"
        page_resp = self.session.get(page_url, timeout=15)
        # 从页面中提取 shareid 和 uk
        shareid = self._extract_field(page_resp.text, "shareid")
        uk = self._extract_field(page_resp.text, "share_uk") or self._extract_field(page_resp.text, "uk")

        list_url = (
            f"{self.BASE}/share/list?"
            f"shareid={shareid}&uk={uk}&surl={surl}"
            f"&dir=%2F&page=1&num=100"
            f"&bdstoken={self.bdstoken}"
        )
        resp = self.session.get(list_url, timeout=15)
        list_data = resp.json()
        if list_data.get("errno") != 0:
            raise RuntimeError(f"[{self.name}] 获取文件列表失败: {list_data}")

        return {
            "shareid": shareid,
            "uk": uk,
            "randsk": randsk,
            "file_list": list_data.get("list", []),
        }

    def save_shared(
        self, shareid: str, uk: str, fs_ids: list, dest_dir: str = "/转存文件"
    ) -> dict:
        """
        转存分享文件到自己的网盘

        Args:
            shareid: 分享 ID
            uk: 分享者 uk
            fs_ids: 要转存的 fs_id 列表
            dest_dir: 保存目标路径

        Returns:
            接口返回的 JSON
        """
        url = (
            f"{self.BASE}/share/transfer?"
            f"shareid={shareid}&from={uk}"
            f"&bdstoken={self.bdstoken}&channel=chunlei&clienttype=0"
        )
        payload = {
            "fsidlist": str(fs_ids),
            "path": dest_dir,
        }
        resp = self.session.post(url, data=payload, timeout=30)
        data = resp.json()
        if data.get("errno") == 0:
            return data
        elif data.get("errno") == 12:
            raise RuntimeError(f"[{self.name}] 转存失败: 目录已存在同名文件")
        else:
            raise RuntimeError(f"[{self.name}] 转存失败: {data}")

    # ------------------------------------------------------------------
    # 文件列表（用于选择要分享的子目录）
    # ------------------------------------------------------------------

    def list_files(self, dir_path: str = "/", page: int = 1, num: int = 100) -> list:
        """
        列出指定目录下的文件/文件夹

        Returns:
            [{"fs_id": ..., "path": ..., "isdir": ..., "server_filename": ...}, ...]
        """
        url = (
            f"{self.BASE}/api/list?"
            f"dir={dir_path}&page={page}&num={num}&order=name"
            f"&bdstoken={self.bdstoken}"
        )
        resp = self.session.get(url, timeout=15)
        data = resp.json()
        if data.get("errno") == 0:
            return data.get("list", [])
        raise RuntimeError(f"[{self.name}] 列目录失败: {data}")

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_field(html: str, field: str) -> str:
        """从分享页 HTML 中提取字段值"""
        # 尝试 JSON 格式: "field":value 或 "field":"value"
        patterns = [
            rf'"{field}"\s*:\s*(\d+)',
            rf'"{field}"\s*:\s*"([^"]+)"',
            rf"'{field}'\s*:\s*'([^']+)'",
            rf"{field}\s*=\s*(\d+)",
        ]
        for pat in patterns:
            m = re.search(pat, html)
            if m:
                return m.group(1)
        return ""

    @staticmethod
    def parse_share_url(url: str) -> str:
        """
        从分享链接中提取 surl

        支持格式:
          https://pan.baidu.com/s/1xxxxxx
          https://pan.baidu.com/share/init?surl=xxxxxx
        """
        if "/s/1" in url:
            # /s/1xxxxxx → surl = xxxxxx
            m = re.search(r"/s/1([A-Za-z0-9_-]+)", url)
            if m:
                return m.group(1)
        if "surl=" in url:
            parsed = urlparse(url)
            qs = parse_qs(parsed.query)
            return qs.get("surl", [""])[0]
        raise ValueError(f"无法解析百度分享链接: {url}")
