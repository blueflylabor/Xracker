"""Obtain a user OAuth refresh token via a local browser callback."""
import base64
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import secrets
import time
import urllib.parse
import urllib.request
import webbrowser
import tracker as t

REDIRECT = "http://localhost:8767/callback"

def main():
    t.init()
    cfg = t.settings()
    if not cfg["client_id"] or not cfg["client_secret"]:
        raise SystemExit("请先在 Redditracker 网页保存 Client ID 和 Client Secret。")
    state = secrets.token_urlsafe(32)
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(url.query)
            valid = url.path == "/callback" and hmac.compare_digest(q.get("state",[""])[0],state)
            if valid:
                if q.get("code"): result["code"] = q["code"][0]
                else: result["error"] = q.get("error",["Authorization denied"])[0]
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type","text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(("授权回调已收到，可以关闭此页面。" if valid else "无效的授权回调。").encode())

        def log_message(self, fmt, *args):
            pass

    params = urllib.parse.urlencode({"client_id":cfg["client_id"],"response_type":"code",
        "state":state,"redirect_uri":REDIRECT,"duration":"permanent",
        "scope":"read identity mysubreddits"})
    url = "https://www.reddit.com/api/v1/authorize?" + params
    with HTTPServer(("127.0.0.1",8767),Callback) as server:
        server.timeout = 1
        print("请在浏览器打开以下地址并登录授权：\n"+url,flush=True)
        webbrowser.open(url)
        deadline = time.monotonic()+300
        while not result and time.monotonic()<deadline:
            server.handle_request()
    if "code" not in result:
        raise SystemExit(result.get("error","授权超时，请重试。"))
    basic = base64.b64encode((cfg["client_id"]+":"+cfg["client_secret"]).encode()).decode()
    data = urllib.parse.urlencode({"grant_type":"authorization_code","code":result["code"],
                                   "redirect_uri":REDIRECT}).encode()
    raw,_ = t.request("https://www.reddit.com/api/v1/access_token",
                      {"Authorization":"Basic "+basic,
                       "User-Agent":"python:Redditracker:1.0 (local OAuth setup)",
                       "Content-Type":"application/x-www-form-urlencoded"},data)
    token = json.loads(raw)
    if not token.get("refresh_token"):
        raise SystemExit("Reddit 未返回 refresh token，请检查应用类型与授权。")
    t.save_settings({"refresh_token":token["refresh_token"]})
    print("用户授权已保存。现在可以在档案库导入订阅社区。")

if __name__ == "__main__":
    main()
