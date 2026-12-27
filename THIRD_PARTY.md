# 第三方组件与模型 · Third-party components and models

BlueKatt-Rag v0.4.2 的项目代码采用 [Apache-2.0](LICENSE)，项目署名见 [NOTICE](NOTICE)。各依赖、模型、图形及在线服务各自适用其上游条款。下表按[直接依赖](requirements.txt)、[构建文件](Dockerfile)、[默认部署](compose.yaml)和[可选域名部署](compose.domain.yaml)整理。

The project uses [Apache-2.0](LICENSE). See [NOTICE](NOTICE) for project attribution. Dependencies, models, artwork and hosted services retain their own terms. This inventory covers direct dependencies, the default deployment and optional HTTPS services.

## 构建与运行 · Build and runtime

源码包未内置下表中的软件包或镜像。构建时安装 Python 包，Compose 另行拉取数据库镜像，按需拉取 Nginx 和 Certbot 镜像。镜像中的系统组件另有各自的许可。

The source release references these components. The build installs Python packages and Compose pulls the database image and optional Nginx and Certbot images separately. Operating system packages in those images have their own terms.

| 组件 · Component | 版本 · Version | 上游许可 · Upstream license |
| --- | --- | --- |
| [Python 官方镜像](https://hub.docker.com/_/python) | `3.12-slim-bookworm` | [PSF-2.0](https://docs.python.org/3.12/license.html) for Python. Underlying OS packages have separate terms. |
| [Qdrant](https://github.com/qdrant/qdrant/tree/v1.15.5) | 1.15.5 | [Apache-2.0](https://github.com/qdrant/qdrant/tree/v1.15.5#license) |
| [Nginx](https://hub.docker.com/_/nginx)（可选 / optional） | `1.30.9-alpine` | [BSD-2-Clause](https://nginx.org/LICENSE) |
| [Certbot](https://hub.docker.com/r/certbot/certbot)（自动签发 / automatic issuance） | `v5.12.1` | [Apache-2.0 and MIT for nginxparser](https://raw.githubusercontent.com/certbot/certbot/v5.12.1/LICENSE.txt) |
| cryptography | 51.0.1 | [Apache-2.0 OR BSD-3-Clause](https://pypi.org/project/cryptography/51.0.1/) |
| email-validator | 2.3.0 | [Unlicense](https://pypi.org/project/email-validator/2.3.0/) |
| Pillow | 12.2.0 | [MIT-CMU](https://pypi.org/project/pillow/12.2.0/) |
| FastAPI | 0.121.3 | [MIT](https://pypi.org/project/fastapi/0.121.3/) |
| MCP Python SDK | 2.4.1 | [MIT](https://pypi.org/project/mcp/2.4.1/) |
| Uvicorn | 0.38.0 | [BSD-3-Clause](https://raw.githubusercontent.com/Kludex/uvicorn/0.38.0/LICENSE.md) |
| python-multipart | 0.0.22 | [Apache-2.0](https://pypi.org/project/python-multipart/0.0.22/) |
| HTTPX | 0.28.1 | [BSD-3-Clause](https://raw.githubusercontent.com/encode/httpx/0.28.1/LICENSE.md) |
| socksio | 1.0.0 | [MIT](https://pypi.org/project/socksio/1.0.0/) |
| NumPy | 2.2.6 | [BSD-3-Clause](https://raw.githubusercontent.com/numpy/numpy/v2.2.6/LICENSE.txt) and [bundled licenses](https://raw.githubusercontent.com/numpy/numpy/v2.2.6/LICENSES_bundled.txt) |
| ONNX Runtime | 1.22.1 | [MIT](https://raw.githubusercontent.com/microsoft/onnxruntime/v1.22.1/LICENSE) |
| Hugging Face Tokenizers | 0.21.4 | [Apache-2.0](https://raw.githubusercontent.com/huggingface/tokenizers/v0.21.4/LICENSE) |

FastAPI 的[默认接口文档](https://fastapi.tiangolo.com/how-to/custom-docs-ui-assets/)从 CDN 加载 [Swagger UI](https://github.com/swagger-api/swagger-ui)（Apache-2.0）和 [ReDoc](https://github.com/Redocly/redoc)（MIT）。这些前端包没有打入源码包。

FastAPI's default API documentation loads Swagger UI and ReDoc from a CDN. These packages are fetched by the browser when their respective pages are opened.

## 向量模型 · Embedding model

[下载脚本](scripts/fetch_model.py)在运行时下载并校验 `tokenizer.json` 和 `onnx/model_quantized.onnx`，固定版本为 [Xenova/bge-small-zh-v1.5 的 75c43b0](https://huggingface.co/Xenova/bge-small-zh-v1.5/tree/75c43b069aac4d136ba6bc1122f995fedcfd2781)。[BAAI 原始模型卡](https://huggingface.co/BAAI/bge-small-zh-v1.5)标注 MIT。[Xenova 转换版模型卡](https://huggingface.co/Xenova/bge-small-zh-v1.5)列出了基础模型，未单独列明转换产物的许可。发布源码时请保持运行时下载。若计划分发模型缓存、预装权重的镜像或离线安装包，请先向上游核实转换文件的授权及声明要求。

The runtime downloader verifies the pinned tokenizer and quantized ONNX weights. BAAI identifies the original model as MIT. The Xenova model card identifies the base model without a separate license declaration for the converted files. Keep model files out of source archives. Check the terms for the converted artifacts before redistributing weights, caches or offline images.

## GitHub 图标 · GitHub icon

页脚的 [GitHub 图标](app/static/github.svg) 取自 [GitHub Brand Toolkit](https://brand.github.com/foundations/logo) 的 `GitHub_Invertocat_Black.svg`，用于链接项目仓库。

The footer uses the GitHub Invertocat from the [GitHub Brand Toolkit](https://brand.github.com/foundations/logo) to link to the project repository.

## 发布检查 · Release checks

- 若分发容器镜像，请按实际镜像和 CPU 架构核对系统包、间接依赖及二进制包内的第三方组件，并保留适用的许可、版权和通知文件。本文仅列直接依赖，完整清单需要从实际构建产物生成。
- 页面图形位于 [app/static](app/static)。发布品牌标志或引入第三方图标时，请核对其来源和授权。用户自己选择的聊天服务和模型受相应提供商的条款约束。
- For image releases, inventory the actual OS packages, transitive dependencies and bundled binaries for each target architecture. Include applicable license texts, copyright statements and notices.
- Verify the provenance and permissions of brand marks or external icons before distributing them. Chat providers and user-selected models have separate terms.
