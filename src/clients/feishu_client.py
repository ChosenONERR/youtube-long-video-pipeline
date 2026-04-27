import os
from pathlib import Path

import requests


class FeishuClient:
    def __init__(self, app_id: str = None, app_secret: str = None):
        self.app_id = app_id or os.getenv("FEISHU_APP_ID")
        self.app_secret = app_secret or os.getenv("FEISHU_APP_SECRET")
        self.app_token = os.getenv("FEISHU_APP_TOKEN")
        self.queue_table = os.getenv("FEISHU_QUEUE_TABLE")
        self.config_table = os.getenv("FEISHU_CONFIG_TABLE")
        self._token = None

    def _get_token(self) -> str:
        if self._token:
            return self._token
        resp = requests.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": self.app_id, "app_secret": self.app_secret},
            timeout=10,
        )
        resp.raise_for_status()
        self._token = resp.json()["tenant_access_token"]
        return self._token

    def _headers(self):
        return {"Authorization": f"Bearer {self._get_token()}", "Content-Type": "application/json"}

    def get_config(self, key: str) -> str:
        """从 config 表读取指定配置项的值。"""
        if not self.app_token or not self.config_table:
            raise ValueError("Feishu bitable not configured")

        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{self.app_token}/tables/{self.config_table}/records"
        resp = requests.get(url, headers=self._headers(), params={"filter": f'CurrentValue.["配置项"] = "{key}"'}, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        items = data.get("data", {}).get("items", [])
        if not items:
            return None
        return items[0]["fields"].get("值")

    def set_config(self, key: str, value: str, desc: str = ""):
        """写入或更新 config 表。"""
        if not self.app_token or not self.config_table:
            raise ValueError("Feishu bitable not configured")

        # 先查找是否存在
        existing = self.get_config(key)
        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{self.app_token}/tables/{self.config_table}/records"

        fields = {"配置项": key, "值": value}
        if desc:
            fields["配置说明"] = desc

        if existing is not None:
            # 更新（需要 record_id，这里简化：先查再改）
            resp = requests.get(url, headers=self._headers(), params={"filter": f'CurrentValue.["配置项"] = "{key}"'}, timeout=10)
            record_id = resp.json()["data"]["items"][0]["record_id"]
            requests.put(f"{url}/{record_id}", headers=self._headers(), json={"fields": fields}, timeout=10)
        else:
            requests.post(url, headers=self._headers(), json={"fields": fields}, timeout=10)

    def create_queue_record(self, fields: dict) -> str:
        """在 queue 表创建新记录，返回 record_id。"""
        if not self.app_token or not self.queue_table:
            raise ValueError("Feishu bitable not configured")

        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{self.app_token}/tables/{self.queue_table}/records"
        resp = requests.post(url, headers=self._headers(), json={"fields": fields}, timeout=10)
        resp.raise_for_status()
        return resp.json()["data"]["record"]["record_id"]

    def update_queue_record(self, record_id: str, fields: dict):
        """更新 queue 表记录。"""
        url = f"https://open.feishu.cn/open-apis/bitable/v1/apps/{self.app_token}/tables/{self.queue_table}/records/{record_id}"
        resp = requests.put(url, headers=self._headers(), json={"fields": fields}, timeout=10)
        resp.raise_for_status()
