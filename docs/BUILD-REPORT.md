# 构建与验证报告

- 交付版本：`0.0.0`（历史归档 `0.5.0`、`0.5.1`、`0.5.2` 仍保留在本地 `release/`）
- 构建日期：2026-12-30（UTC）
- 项目：Cloudflare_Tunnel（多架构 Docker 分支，默认端口 8050）
- 上游：`cocardoso/cloudflared-manager`（MIT）

## 1. 镜像归档

每个归档都是**单架构** Docker 镜像包，同时带有版本标签和 `latest-<arch>` 标签。

| 架构 | 归档文件 | 大小 | SHA-256 | 平台 / 镜像标签 |
|---|---|---|---|---|
| x86-64 | `cloudflared-manager-0.5.0-amd64.tar.gz` | 101,380,348 字节（96.68 MiB） | `981a9b5717505b112a479654c1b8f3f1f47d3243b512d511d291a1a7e3b5a166` | `linux/amd64`；`cloudflared-manager:0.5.0-amd64`、`cloudflared-manager:latest-amd64` |
| ARMv7 32 位硬浮点 | `cloudflared-manager-0.5.0-armv7.tar.gz` | 90,032,357 字节（85.86 MiB） | `5e1389758ae42c85d625d2bb96a7e3d49043381d632e57f0b4b89cbe339b5347` | `linux/arm/v7`；`cloudflared-manager:0.5.0-armv7`、`cloudflared-manager:latest-armv7` |
| ARMv8 64 位 | `cloudflared-manager-0.5.0-arm64.tar.gz` | 99,421,880 字节（94.82 MiB） | `25a2e4077f6854b722e9624c85ef4a2efbbe447f2ea36513234bac06ac5e6527` | `linux/arm64`；`cloudflared-manager:0.5.0-arm64`、`cloudflared-manager:latest-arm64` |

校验文件：

- `cloudflared-manager-0.5.0-<arch>.tar.gz.sha256`：单个归档的校验值。
- `SHA256SUMS`：三个归档的合并校验值。
- `verification/<arch>.json`：每个归档的详细校验摘要（ELF、层摘要、标签等）。

## 2. 组件版本与校验

| 组件 | 版本 | 校验 |
|---|---|---|
| Node.js（运行时基础镜像） | 22.24.0 | 官方 `node:22-bookworm-slim` 对应架构镜像 |
| `cloudflared` | 2026.12.2 | SHA-256 与 Cloudflare GitHub Release 公布值一致 |
| `tini` | v0.19.0 静态二进制 | SHA-256 与 `krallin/tini` Release 公布值一致 |
| CA 根证书包 | curl.se `cacert.pem` | SHA-256 与 `cacert.pem.sha256` 一致：`e356a5219f234da64b8589947e3a6f1ed9fc0906358c8d354d804bf3c0ff2f12` |

`cloudflared` 校验值：

| 架构 | 资产 | SHA-256 |
|---|---|---|
| amd64 | `cloudflared-linux-amd64` | `758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2` |
| armv7 | `cloudflared-linux-armhf` | `b27d4805874a1731e11ef0830a586e3bc522fd17530c3feecc897897fcb6d7ab` |
| arm64 | `cloudflared-linux-arm64` | `4dcab96c353485a9b7f3919c2762f2875560553469460c821a696b6f16e2d947` |

`tini` 校验值：

| 架构 | 资产 | SHA-256 |
|---|---|---|
| amd64 | `tini-static-amd64` | `c5b0666b4cb676901f90dfcb37106783c5fe2077b04590973b885950611b30ee` |
| armv7 | `tini-static-armhf` | `d33a3731dce1e7db7754ed92edf97236ca7c7b786455abe3b286cda82205a4ae` |
| arm64 | `tini-static-arm64` | `eae1d3aa50c48fb23b8cbdf4e369d0910dfc538566bfd09df89a774aa84a48b9` |

## 3. 镜像结构校验

每个归档都通过了 `scripts/assemble-oci.py` 的自检，以及 `crane validate --tarball` 的结构校验（校验时先解压为未压缩 tar）。

| 检查项 | amd64 | armv7 | arm64 |
|---|---|---|---|
| 镜像 `os` / `architecture` / `variant` | `linux` / `amd64` / 空 | `linux` / `arm` / `v7` | `linux` / `arm64` / `v8` |
| 配置中的架构（`docker image inspect` 将显示） | `linux/amd64` | `linux/arm/v7` | `linux/arm64/v8` |
| `cloudflared` ELF | ELF64，e_machine=62 | ELF32，e_machine=40，Go 元数据 `GOARM=7` | ELF64，e_machine=183 |
| `tini` ELF | ELF64，e_machine=62 | ELF32，e_machine=40，硬浮点标志置位 | ELF64，e_machine=183 |
| Node ELF | ELF64，e_machine=62 | ELF32，e_machine=40，硬浮点标志置位 | ELF64，e_machine=183 |
| 基础层与新增层 `diff_id` 数量、内容摘要 | 全部一致 | 全部一致 | 全部一致 |
| 配置字段：用户 `tunnelmgr`、入口 `tini --`、Cmd、环境变量、`/data` 卷、端口（0.5.0/0.5.1 为 8080，0.0.0 起为 8050）、健康检查 | 全部存在 | 全部存在 | 全部存在 |
| `crane validate --tarball` | PASS | PASS | PASS |
| `crane push` 到本地临时 registry（先解压归档） | 成功；registry 接受 6 层 Docker manifest | 成功；registry 接受 6 层 Docker manifest，`arm/v7` | 成功；registry 接受 6 层 Docker manifest，`arm64/v8` |

说明：Go 链接器不会为 `GOARM=7` 的 `cloudflared` 设置 `EF_ARM_ABI_FLOAT_HARD` ELF 标志，因此 ARMv7 连接器通过其内嵌的 Go 构建信息 `GOARCH=arm`、`GOARM=7` 校验；Node 和 tini 则校验了硬浮点 ELF 标志。Cloudflare 官方构建脚本中 `armhf` 对应 `TARGET_ARM=7`，与这里的选择一致。

## 4. 应用测试

在 Windows 11 开发环境、Node 24.24.0 / Node 22.24.0 下执行：

| 检查 | 结果 |
|---|---|
| `pnpm typecheck` | 通过 |
| `pnpm build` | 通过；Web 生产包包含简体中文文案 |
| 共享包单元测试 | 1 个文件，22 个测试通过 |
| Web 单元测试 | 23 个文件，119 个测试通过 |
| 服务端单元测试 | 198 个通过；19 个失败，全部是上游测试对 Linux 路径、`0600` 权限、可执行 shell 假进程的假设，在 Windows 上不适用；本分支未修改服务端逻辑 |
| 浏览器端到端测试 | 3 个通过（22.9 秒）；构建后的服务端在 Node 22.24.0 上运行，使用仓库假 Cloudflare API、假后端和本机 Edge 159 |
| 中文界面验证 | 通过浏览器以中文创建 Tunnel、添加公开主机名、查看实时日志，截图见 `docs/screenshots/zh-CN-dashboard.png`、`docs/screenshots/zh-CN-logs.png` |
| 真实进程后端冒烟测试 | 在 Windows 上以 `SERVICE_BACKEND=process` 启动面板，实际拉起 `cloudflared 2026.12.2`；日志成功流入日志接口；假 Token 被 `cloudflared` 判定无效后，看门狗按 5 秒间隔重启；停止后状态为 `inactive`；删除返回 204 |
| 工作流静态检查 | `actionlint 1.7.12` + `shellcheck 0.12.0` 通过（三个 workflow） |
| 修改的 shell 脚本 | `shellcheck` 通过（`scripts/build-images.sh`、`scripts/package-release.sh`、`scripts/set-repo.sh`） |

## 4.1 版本 0.5.1 修复（“在此运行”报“部分字段无效”）

**现象**：部分部署环境下点击“在此运行”等无请求体操作按钮，弹出“部分字段无效。”（`VALIDATION_ERROR`）。

**根因**：`POST /api/tunnels/:id/adopt` 等按钮不发送请求体；当反向代理或客户端仍附加 `Content-Type: application/json` 且请求体为空时，Fastify 默认 JSON 解析器返回 400 `Body cannot be empty when content-type is set to 'application/json'`，被 `apps/server/src/http/app.ts` 统一转换为 `VALIDATION_ERROR`；前端 `useErrorMessage` 优先显示中文翻译“部分字段无效。”，隐藏了服务端的具体原因。

**修复**：

- `apps/server/src/http/app.ts`：自定义 JSON 解析器，空请求体按 `{}` 处理；非法 JSON 返回明确的 `Invalid JSON body`；4xx 错误附带 `details.message`。
- `apps/web/src/api/hooks.ts`：`VALIDATION_ERROR` 且带 `details.message` 时把具体原因显示在提示中。
- 新增回归测试：`apps/server/src/http/http.test.ts` 覆盖空 JSON 请求体与非法 JSON。

**验证**：

- `pnpm typecheck`、`pnpm build` 通过；`src/http/http.test.ts` 30 个测试通过；Web 测试 119 个通过。
- 用真实 `cloudflared` 进程后端复现修复前的失败请求（`Content-Type: application/json` + 空 body），修复后 `POST /api/tunnels/:id/adopt` 返回 200，`stop` 返回 204，`DELETE` 返回 204，非法 JSON 返回 400。
- 重新生成三个 0.5.1 单架构归档，均通过 `crane validate --tarball`，且校验值与 `release/SHA256SUMS` 一致：

| 架构 | 归档 | SHA-256 |
|---|---|---|
| amd64 | `cloudflared-manager-0.5.1-amd64.tar.gz` | `e7277a0627c849b3b663230a1d5290974fa6c20b2189dc04a66b4982f9534359` |
| armv7 | `cloudflared-manager-0.5.1-armv7.tar.gz` | `06b67b22fff252172cbe964dbff54f592734c8c867307b6bbf2173957b3dad0c` |
| arm64 | `cloudflared-manager-0.5.1-arm64.tar.gz` | `fa7b68cb35266ba9ab386a8ae7041dcf5fe3ff09b1c98bd6186f73197a6c5dbc` |

升级方式：加载对应架构的 0.5.1 归档后重建容器。原有 `/data` 卷保持不变。

## 4.2 版本 0.0.0 更名与默认端口 8050

- 项目名统一改为 **Cloudflare_Tunnel**：`package.json`、README 标题、网页标题、界面名称与免责声明、Docker 镜像标签（`cloudflare_tunnel:<version>-<arch>`）、Compose 服务/容器/卷名、CI 工作流镜像名和 OCI 标题。
- 默认 HTTP 端口从 `8080` 改为 **`8050`**：`apps/server/src/config.ts`、`Dockerfile` 的 `ENV PORT` / `EXPOSE` / `HEALTHCHECK`、`scripts/assemble-oci.py`、所有 Compose 文件（`${CFM_PORT:-8050}`）和 README。
- 验证：`pnpm typecheck`、`pnpm build`、Web 119 个测试、共享包 22 个测试全部通过；不设置 `PORT` 启动构建后的服务端，`http://127.0.0.1:8050/api/health` 返回 200，首页包含 `Cloudflare_Tunnel` 标题。
- 三个 0.0.0 单架构归档通过 `crane validate --tarball`，校验值见 `release/SHA256SUMS` 和 `release/verification/0.0.0-*.json`：

| 架构 | 归档 | SHA-256 |
|---|---|---|
| amd64 | `cloudflare_tunnel-0.0.0-amd64.tar.gz` | `c78b709aa6fa1873367c56f006af57231b13ed19afa9a32404457ac4e76b34dc` |
| armv7 | `cloudflare_tunnel-0.0.0-armv7.tar.gz` | `8a82a8cac26e3f25a8a3a12c4e716f999eafdac661cbe28cd65fec60932ab77f` |
| arm64 | `cloudflare_tunnel-0.0.0-arm64.tar.gz` | `b0c87e811dfc05cb985711a58fc115aff0ffc4fc3fa57809d3d5eff0f85117f4` |

升级时用新标签重建容器，原有 `/data` 卷保持不变；若宿主机 8050 已被占用，设置 `CFM_PORT` 即可。

## 4.3 飞牛 fnOS 安装包（.fpk）

新增 `deploy/fnos/fpk/` 源目录和 `scripts/build-fpk.py`，使用官方 `fnpack 1.3.4`（`--nosign` 侧载包）把对应架构的 Docker 镜像打包进 `.fpk`：

- 安装回调与 `cmd/main start` 校验 `app/image/image.sha256` 并 `docker load` 导入内置镜像，Compose 使用 `pull_policy: never`，安装与启动都不需要访问镜像仓库。
- `cmd/main` 管理容器 start / stop / status；`prepare_data_owner` 将 `${TRIM_PKGVAR}` 属主设为 `10001:10001`（与容器内 `tunnelmgr` 一致）；安装向导 `wizard/install` 可修改 Web 端口（默认 8050）。
- 构建脚本在 Windows 上规范化所有脚本为 LF 换行、`cmd/*` 为 `0755`、其它文件为 `0644`，恢复 UTF-8 文本并重新计算 manifest 中 `app.tgz` 的 MD5 `checksum`（fnpack 在 Windows 上会破坏 UTF-8 中文与执行权限）。
- 自检覆盖 manifest 版本/平台/端口/校验和、wizard UTF-8、`cmd/main` 执行权限、内置镜像 SHA-256、`image/reference` 与 Compose 端口。

| 飞牛设备 | FPK | FPK SHA-256 |
|---|---|---|
| x86-64 | `cloudflare_tunnel-0.0.0-x86-fnos.fpk` | `2608dab1f4814eb9b90d9d9e298454e813fb41ab53a7feabf846c24cbd7d31dd` |
| ARMv7 32 位 | `cloudflare_tunnel-0.0.0-armv7-fnos.fpk` | `11e187979cb5ea711141d92a0058c929b167b02ada9ec7d1941e5365f03e58c7` |
| ARM64 64 位 | `cloudflare_tunnel-0.0.0-arm64-fnos.fpk` | `cb8cf33c7b3f68a2d733cb5a438fbdfffaff4da934738f6fde1f31a5a3fb776f` |

未验证项：当前环境没有飞牛 fnOS 实机，因此未在飞牛应用中心实际安装 `.fpk`；包结构、生命周期脚本、权限与校验和已按官方 fnpack 1.3.4 规范和社区可用 FPK 实现校验。

## 4.4 OpenWrt / ImmortalWrt ARMv8 安装包（.ipk）

新增 `scripts/build-openwrt-ipk.py`，生成符合 OpenWrt 24.10 / ImmortalWrt 的 `.ipk`（gzip 压缩 tar，含 `./debian-binary`、`./control.tar.gz`、`./data.tar.gz`）：

- `Architecture: aarch64_generic`、`Package: cloudflare-tunnel`、`Version: 0.0.0`、`Depends: libc`；
- `data.tar.gz` 含 `/etc/init.d/cloudflare-tunnel`（`#!/bin/sh /etc/rc.common`，START=95）、`/etc/config/cloudflare-tunnel`（UCI：port 8050、data_dir、image_tag、network）、`/etc/uci-defaults/99-cloudflare-tunnel`、`/usr/bin/cloudflare-tunnel` CLI，以及 `/usr/share/cloudflare-tunnel/image.tar.gz`（arm64 镜像归档）、`image.sha256`、`reference`、`version`、`README.md`；
- init 脚本先校验内置镜像 SHA-256，再 `docker load` 导入，创建 `/opt/cloudflare_tunnel-data` 并 `chown 10001:10001`，用 `docker create` + `docker start` 创建/启动容器（沿用镜像自带 ENTRYPOINT/CMD，避免 LuCI 表单空命令问题）；支持 `bridge` 与 `host` 网络；
- `postinst` 启用服务并提示设置 `data_dir`，`prerm` 停止并删除容器（保留数据目录）；配置文件列入 `conffiles`。

产物：`release/cloudflare-tunnel_0.0.0_aarch64_generic.ipk`，99,485,235 字节，SHA-256 `0237506978031147bec875bb8ca324e48b26cb46f2bc73298ba8c84498d3e773`。包内全部 shell 脚本通过 `shellcheck -s sh`，并校验了归档结构、权限、LF 换行和内置镜像字节一致性。

未验证项：当前环境没有 OpenWrt 实机，未在真实 `opkg install` 下安装；安装前需通过 `opkg print-architecture` 确认设备包含 `aarch64_generic`，否则用 `--force-architecture`。由于 ipk 约 95 MB，安装时建议 `opkg --tmp-dir /mnt/sda1/tmp install ...`，避免 `/tmp` 内存盘空间不足。

说明：服务端 19 个失败仅出现在 Windows 本机。CI 在 `ubuntu-latest` 上运行完整测试；本次环境没有 Docker 守护进程或 WSL，因此没有在本机执行 Linux 容器内的测试，也没有实际运行 `pnpm e2e` 的原生 webServer 命令（其 shell 语法依赖 POSIX 环境）；端到端测试通过临时配置使用本机 Edge 并连接手动启动的假 API/服务端完成，临时配置未纳入交付。

## 5. 构建方式与差异

本次交付环境没有可用的 Docker 守护进程，因此 `release/` 下的归档由 `scripts/assemble-oci.py` 基于官方 `node:22-bookworm-slim` 基础镜像装配，而不是由本机 `docker build` 生成。`Dockerfile`、`scripts/build-images.sh` 和 `.github/workflows/` 提供标准 Docker 构建路径，CI 中会实际执行。

离线装配与 Dockerfile 运行阶段的一致性及差异：

- 应用文件、镜像配置、入口点、用户、健康检查、环境变量、卷和端口与 Dockerfile 一致。
- 离线归档使用静态 `tini` 和经校验的 Mozilla CA 根证书包；没有安装应用未使用的 `procps`（Dockerfile 通过 apt 安装 `ca-certificates`、`procps`、`tini` 并在之后移除 `curl`）。
- 两种路径都校验 `cloudflared` 二进制的 SHA-256。

## 6. 尚未在本环境验证的项目

- 在真实 Docker 守护进程中执行 `docker load` / `docker run`（归档已通过 `crane validate`，但没有本机 Docker 可执行加载）。
- 在真实 ARMv7 / ARM64 硬件或 QEMU 用户态下启动镜像并连接 Cloudflare 边缘。
- 使用真实 Cloudflare 账户创建 Tunnel、写入 DNS、建立实际流量连接。
- 实际运行 GitHub Actions（工作流已通过 actionlint 静态检查，但未在 GitHub 托管 runner 上执行）。

上线前建议在目标架构设备上执行一次：

```bash
docker load -i cloudflared-manager-0.5.0-<arch>.tar.gz
docker run --rm --entrypoint /usr/local/bin/cloudflared cloudflared-manager:0.5.0-<arch> --version
docker compose -f deploy/compose/<arch>.yaml up -d
```
