import json
import os
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def deliver(channel: str, cfg: dict, body: str) -> None:
    """发送单个远程渠道，网络或服务端拒绝时抛出异常。"""
    if channel == "邮件":
        msg = EmailMessage()
        msg["Subject"] = "闲鱼监控助手"
        msg["From"] = cfg["发件邮箱"]
        msg["To"] = cfg["收件邮箱"]
        msg.set_content(body)
        with smtplib.SMTP_SSL(
            cfg["SMTP SSL 主机"],
            cfg["SMTP 端口"],
            timeout=8,
            context=ssl.create_default_context(),
        ) as client:
            client.login(cfg["发件邮箱"], os.environ["XIANYU_SMTP_PASSWORD"])
            client.send_message(msg)
        return
    url = cfg[channel + " HTTPS"]
    if urlsplit(url).scheme != "https":
        raise ValueError("仅允许 HTTPS")
    data = {
        "Bark": {"title": "闲鱼监控助手", "body": body},
        "企业微信": {"msgtype": "text", "text": {"content": body}},
        "Webhook": {"text": body},
    }[channel]
    req = Request(
        url,
        json.dumps(data, ensure_ascii=False).encode(),
        {"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=8) as res:
        if channel != "Webhook":
            result = json.load(res)
            if (
                result.get("code") != 200
                if channel == "Bark"
                else result.get("errcode") != 0
            ):
                raise RuntimeError("推送被拒绝")
