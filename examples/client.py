"""仅用 Python 标准库搜索本机大蓝猫知识库。密钥从 BLUEKATT_API_KEY 读取。"""

import argparse
import json
import os
import sys
from http.client import HTTPConnection, HTTPException


def search(question, library_id=None, port=8000):
    # An explicitly set key takes precedence, even when empty or invalid.
    names = ("BLUEKATT_API_KEY", "BLUKATT_API_KEY", "DAMIAO_API_KEY", "DAWANG_API_KEY")
    key = next((os.environ[name] for name in names if name in os.environ), "").strip()
    if not key.startswith("dw_") or not all("!" <= char <= "~" for char in key):
        raise ValueError("请将「开发接口」创建的 dw_ 密钥设为 BLUEKATT_API_KEY。")
    if not question.strip() or len(question) > 4000:
        raise ValueError("请输入 1 至 4000 字的检索问题。")
    if not 1 <= port <= 65535:
        raise ValueError("无效的本机端口。")

    body = json.dumps({"question": question, **({"library_id": library_id} if library_id else {})},
                      ensure_ascii=False).encode("utf-8")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    connection = HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        connection.request("POST", "/api/v1/search", body=body, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            messages = {401: "请检查接口密钥是否有效。", 403: "权限不足。",
                        404: "请检查知识库 ID 和接口版本。", 503: "请检查 Qdrant。"}
            raise RuntimeError(f"HTTP {response.status} " + messages.get(response.status, "检索失败。"))
        results = json.load(response)
        if not isinstance(results, list):
            raise RuntimeError("接口响应格式异常，请核对服务版本。")
        return results
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description="只读搜索本机大蓝猫知识库，不调用聊天模型。")
    parser.add_argument("question", nargs="?", default="每位读者能借几本书，借期多久？")
    parser.add_argument("--library", help="知识库 ID，个人密钥默认使用当前库")
    parser.add_argument("--port", type=int, default=8000, help="本机服务端口，默认 8000")
    args = parser.parse_args()
    try:
        results = search(args.question, args.library, args.port)
    except (OSError, HTTPException):
        sys.exit("无法连接大蓝猫知识库，请检查 Docker 服务和端口。")
    except (RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
    if not results:
        print("没有检索结果，请确认所选知识库中已有可用文档。")
    for number, hit in enumerate(results, 1):
        print(f"[{number}] {hit['filename']} · 片段 {hit['chunk_index']}")
        print(hit["text"], end="\n\n")


if __name__ == "__main__":
    main()
