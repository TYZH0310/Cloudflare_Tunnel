# Cloudflare_Tunnel

> 本项目基于 MIT 许可的开源项目 [cocardoso/cloudflared-manager](https://github.com/cocardoso/cloudflared-manager) 扩展，**不是 Cloudflare 官方产品**，与 Cloudflare, Inc. 没有关联，也未获得其认可或支持。上游版权与修改说明见 [NOTICE.md](NOTICE.md) 和 [LICENSE](LICENSE)。

一个可以在浏览器中创建、运行和管理 **Cloudflare Tunnel** 的自托管面板。容器内已经包含面板、Web 界面和 `cloudflared` 连接器，不需要在宿主机另装 `cloudflared`，也不需要公网 IP。

**默认 Web 端口：`8050`**（可通过 `CFM_PORT` 或 `PORT` 修改）。

## Docker Compose 部署（推荐）

仓库根目录已提供 `docker-compose.yml`（x86-64），以及 `deploy/compose/` 下三个架构各自独立的 Compose 文件。默认映射到宿主机 **8050** 端口，打开 `http://<宿主机 IP>:8050` 即可访问。

### 1. 选择你的设备架构

| 设备 / 系统 | 架构 | Compose 文件 | 镜像标签 |
|---|---|---|---|
| 普通 PC、服务器、x86 NAS、Windows WSL2 | `linux/amd64` | `docker-compose.yml` 或 `deploy/compose/amd64.yaml` | `cloudflare_tunnel:latest-amd64` |
| 32 位 ARM 设备（ARMv7 硬浮点，如部分旧款 NAS / 路由器） | `linux/arm/v7` | `deploy/compose/armv7.yaml` | `cloudflare_tunnel:latest-armv7` |
| 64 位 ARM 设备（树莓派 4/5、ARM 云主机、Apple Silicon） | `linux/arm64` | `deploy/compose/arm64.yaml` | `cloudflare_tunnel:latest-arm64` |

**飞牛 fnOS 用户**可以直接安装 [`.fpk` 应用包](#飞牛-fnos-安装包fpk)，无需手动执行 Compose。

**OpenWrt / ImmortalWrt ARMv8 用户**可以安装 [`.ipk` 软件包](#openwrt--immortalwrt-安装包ipk)，一条命令自动导入内置镜像并创建容器。

### 2. 启动容器

仓库提供两种获取镜像的方式，任选其一：

**方式 A：从 GitHub Release 下载单架构镜像归档并导入（推荐，免构建）**

```bash
# 把 amd64 换成 armv7 或 arm64
docker load -i cloudflare_tunnel-0.0.0-amd64.tar.gz
docker compose -f deploy/compose/amd64.yaml up -d
```

x86-64 也可以直接用根目录的 `docker-compose.yml`：

```bash
docker load -i cloudflare_tunnel-0.0.0-amd64.tar.gz
docker compose up -d
```

**方式 B：从 GHCR 拉取（发布工作流推送后可用）**

```bash
CFM_IMAGE=ghcr.io/tyzh0310/cloudflare_tunnel:latest-amd64 \
  docker compose -f deploy/compose/amd64.yaml up -d
# ARMv7 / ARM64 把标签换成 latest-armv7 / latest-arm64
```

**方式 C：在本机直接从源码构建**

```bash
docker build -t cloudflare_tunnel:latest-amd64 .
docker compose -f deploy/compose/amd64.yaml up -d
```

启动后访问：`http://<宿主机 IP>:8050`

根目录 `docker-compose.yml` 的内容如下，也可以直接复制到自己的目录使用：

```yaml
services:
  cloudflare_tunnel:
    image: ${CFM_IMAGE:-cloudflare_tunnel:latest-amd64}
    container_name: cloudflare_tunnel
    restart: unless-stopped
    ports:
      - "${CFM_PORT:-8050}:${CFM_PORT:-8050}"
    environment:
      PORT: ${CFM_PORT:-8050}
    volumes:
      - cloudflare_tunnel-data:/data

volumes:
  cloudflare_tunnel-data:
```

### 3. 端口被占用时

默认使用 `8050`，通过 `CFM_PORT` 同时修改宿主机端口与容器内监听端口，无需重建镜像：

```bash
CFM_PORT=18080 docker compose up -d
# 访问 http://<宿主机 IP>:18080
```

也可以只改宿主机端口、容器内仍是 8050，把 `ports` 改成 `"18080:8050"` 即可（此时不用设置 `PORT`）。

Linux 上若取消注释 `network_mode: host`，`ports` 映射不再生效，此时**必须**用 `CFM_PORT=18080`（即 `PORT=18080`）避开宿主机端口冲突。修改面板端口不会影响 `cloudflared` 的出站连接。

### 4. 首次使用

1. 打开 `http://<宿主机 IP>:8050`，**创建管理员**。建议使用 12 位以上、包含字母、数字和符号的密码。
2. 点击 **在 Cloudflare 创建令牌**，登录 Cloudflare 后确认权限并复制令牌，然后粘贴回面板。面板需要的权限：
   - 账户 → Cloudflare Tunnel → 编辑
   - 区域 → DNS → 编辑
   - 区域 → 区域 → 读取
   - 账户 → 账户设置 → 读取
   - 账户资源：目标账户；区域资源：所有区域（或至少包含要发布的域名）
3. 回到 **隧道** 页面，点击 **创建隧道**，选择账户并填写名称。
4. 进入隧道的 **公开主机名**，添加 `子域名 + 域名 → 源站服务`。保存时可自动创建指向 `<tunnel-id>.cfargotunnel.com` 的代理 CNAME。
5. 在隧道列表点击 **在此运行**。**状态** 页显示本机进程、副本、Cloudflare 边缘连接与数据中心；**日志** 页实时显示 `cloudflared` 输出。

> API Token 会加密保存在 `/data` 中，不会返回给浏览器。每个 Tunnel 自己的 Token 保存在 `0600` 权限的本地文件中，通过环境变量传给 `cloudflared`，不会出现在命令行参数里。

## 这个版本增加了什么

- **三种架构分别构建、分别打标签、分别归档**：`linux/amd64`、`linux/arm/v7`、`linux/arm64`，每个镜像只包含对应架构的 `cloudflared`。
- **ARMv7 32 位支持**：运行镜像使用 `node:22-bookworm-slim`（目前仍有官方 Debian Bookworm `arm/v7` 镜像的 Node 主线），连接器使用 Cloudflare 官方 `cloudflared-linux-armhf`（ARMv7 硬浮点）。
- **简体中文界面**：浏览器语言为中文时自动使用中文，也可以在侧边栏手动切换。
- **默认端口 8050**：避免与常见的 8080 服务冲突，可用 `CFM_PORT` 覆盖。
- **三架构独立发布流程**：GitHub Actions 每次只构建一个架构，验证连接器可执行后推送 `-amd64` / `-armv7` / `-arm64` 标签，并导出独立镜像归档。
- **0.5.1 修复**：部分反向代理或客户端会在无请求体的 POST 上仍带上 `Content-Type: application/json`，导致“在此运行”等按钮报 `VALIDATION_ERROR`（中文界面显示“部分字段无效”）。现在服务端接受空 JSON 请求体，并在错误提示中显示具体原因。

上游已有的核心能力全部保留：

- 使用 Cloudflare API Token 连接账户，可管理多个账户、多个 Tunnel。
- 查看 Tunnel 列表、本机进程状态、Cloudflare 边缘连接、副本和流量。
- 创建、重命名、启动、停止、重启、删除 Tunnel；支持在面板中选择将已有 Tunnel 接到本机运行。
- 管理公开主机名（Ingress），自动创建/删除代理的 DNS CNAME，并检测 DNS 冲突。
- 实时日志、日志级别过滤、事件历史、请求/错误指标和流量图。
- 每个 Tunnel 的保活与看门狗：进程异常退出后自动拉起；持续不健康时按退避策略重启；断网时不盲目重启。
- 多出口 IP（每条线路运行一个副本）、备份导入导出、浅色/深色主题。

## 界面预览

以下截图使用仓库自带的假 Cloudflare API、假后端和简体中文界面生成，数据均为演示数据。

![简体中文隧道列表与连接概览](docs/screenshots/zh-CN-dashboard.png)

![简体中文实时日志](docs/screenshots/zh-CN-logs.png)

## 支持的镜像

| 架构 | Docker 平台 | 镜像内 `cloudflared` | 独立标签（发布时） | 本地归档 |
|---|---|---|---|---|
| x86-64 | `linux/amd64` | `cloudflared-linux-amd64` | `0.0.0-amd64`、`latest-amd64` | `cloudflare_tunnel-0.0.0-amd64.tar.gz` |
| ARMv7 32 位硬浮点 | `linux/arm/v7` | `cloudflared-linux-armhf` | `0.0.0-armv7`、`latest-armv7` | `cloudflare_tunnel-0.0.0-armv7.tar.gz` |
| ARMv8 64 位 | `linux/arm64` | `cloudflared-linux-arm64` | `0.0.0-arm64`、`latest-arm64` | `cloudflare_tunnel-0.0.0-arm64.tar.gz` |

每个架构还额外生成一个自带对应镜像的飞牛 fnOS 安装包：`cloudflare_tunnel-0.0.0-<arch>-fnos.fpk`。

说明：

- 当前打包的 `cloudflared` 版本为 **2026.12.2**，三个二进制的 SHA-256 都在 [Dockerfile](Dockerfile) 中校验。
- 运行时 Node.js 为 **22.24.0**，满足项目 `>= 22.13` 的要求，并使用内置 `node:sqlite`。
- 只提供按架构分开的标签，**没有**不区分架构的 `latest` 或合并 manifest。这样可以避免在 ARMv7 设备上误拉 x86 镜像，也符合“分开打包”的要求。
- `armv7` 指 ARMv7-A、硬浮点（`armhf`）。ARMv6、Raspberry Pi 1/Zero 第一代等软浮点设备不在支持范围内。
- GHCR 包第一次推送后默认可能是私有的，需要在 GitHub 包设置中改为公开，匿名 `docker pull` 才能使用。

## 飞牛 fnOS 安装包（.fpk）

Release 中同时提供三个自带离线镜像的 `.fpk` 包，安装时**无需访问镜像仓库**，只需要飞牛已安装并启动 Docker 应用：

| 飞牛设备 | 安装包 | FPK 内 `platform` |
|---|---|---|
| x86-64 飞牛 | `cloudflare_tunnel-0.0.0-x86-fnos.fpk` | `x86` |
| 32 位 ARMv7 飞牛 | `cloudflare_tunnel-0.0.0-armv7-fnos.fpk` | `arm` |
| 64 位 ARM64 飞牛 | `cloudflare_tunnel-0.0.0-arm64-fnos.fpk` | `arm` |

安装方法：

1. 在 GitHub Release 下载与设备架构对应的 `.fpk`。
2. 飞牛 **应用中心 → 手动安装**，选择该 `.fpk`；安装向导可修改 Web 端口（默认 `8050`）。
3. 安装回调会校验内置镜像的 SHA-256 并 `docker load` 导入；启动后打开桌面图标即可访问。

FPK 源文件在 [`deploy/fnos/fpk/`](deploy/fnos/fpk/)，用官方 `fnpack 1.3.4` 打包：

```bash
python scripts/build-fpk.py --arch x86 --image-archive release/cloudflare_tunnel-0.0.0-amd64.tar.gz
python scripts/build-fpk.py --arch armv7 --image-archive release/cloudflare_tunnel-0.0.0-armv7.tar.gz
python scripts/build-fpk.py --arch arm64 --image-archive release/cloudflare_tunnel-0.0.0-arm64.tar.gz
```

打包脚本会在 Windows 上规范化脚本为 LF 换行与 `0755` 执行权限，并校验包内镜像摘要、架构标识与端口配置。`.fpk` 为无签名侧载包，不能直接上架官方应用中心。

## OpenWrt / ImmortalWrt 安装包（.ipk）

Release 提供 ARMv8（aarch64）的 `cloudflare-tunnel_0.0.0_aarch64_generic.ipk`，内含 arm64 Docker 镜像归档、init 脚本和 UCI 配置。前置条件：已安装并启动飞牛/OpenWrt 的 Docker 服务（`dockerd` / `luci-app-dockerman`），并有至少 200 MB 可用存储（建议 U 盘/硬盘）。

先确认架构匹配：

```bash
opkg print-architecture | grep aarch64
```

上传 `.ipk` 到 U 盘挂载目录（如 `/mnt/sda1/`），然后安装并启动：

```bash
TMPDIR=/mnt/sda1/tmp mkdir -p /mnt/sda1/tmp
TMPDIR=/mnt/sda1/tmp opkg install /mnt/sda1/cloudflare-tunnel_0.0.0_aarch64_generic.ipk

# 修改数据目录到持久化存储（默认 /opt/cloudflare_tunnel-data）
uci set cloudflare-tunnel.main.data_dir='/mnt/sda1/cloudflare_tunnel-data'
uci commit cloudflare-tunnel

# 初始化脚本会校验内置镜像 SHA-256、docker load 导入并创建容器
/etc/init.d/cloudflare-tunnel start
```

访问 `http://<OpenWrt IP>:8050`。常用命令：`cloudflare-tunnel status`、`cloudflare-tunnel logs`、`cloudflare-tunnel url`。若想让隧道访问 OpenWrt 本机的 `127.0.0.1` 服务，执行 `uci set cloudflare-tunnel.main.network='host'` 并重启服务。若 opkg 报架构不匹配，加 `--force-architecture`（包内没有在宿主机直接运行的 ELF，只有 arm64 Docker 镜像）。

构建方式：

```bash
python scripts/build-openwrt-ipk.py --image-archive release/cloudflare_tunnel-0.0.0-arm64.tar.gz
```

## 网络与源站地址

容器里的 `127.0.0.1` 指的是**容器自己**，不是宿主机。公开主机名的源站可以写：

- 局域网地址：`http://192.168.1.10:8123`
- 同一个 Compose 网络里的服务名：`http://homeassistant:8123`
- Docker 宿主机：Docker Desktop 可用 `http://host.docker.internal:8080`；Linux 建议直接写宿主机局域网 IP

如果希望 `127.0.0.1` 就代表宿主机，在 Linux 上取消 Compose 文件里的 `network_mode: host` 注释（此时 `ports` 映射不再生效，面板直接监听宿主机的 `8050`）。

多出口 IP 需要宿主机先给网卡配置多个 IP，并让容器能看到这些 IP；在 Docker 中通常也需要 `network_mode: host`。详见下文“多出口 IP”。

## 数据、升级与备份

所有状态都在 `/data`：

- `tunnel-manager.db`：管理员、会话、Tunnel 设置、事件等 SQLite 数据。
- `etc/`：AES-256-GCM 密钥、每个 Tunnel 的环境文件和停止标记。
- `/data` 归属于容器内的 `tunnelmgr`（UID/GID `10001`）。使用绑定挂载时先执行：

  ```bash
  mkdir -p ./data && sudo chown 10001:10001 ./data
  ```

升级步骤：

```bash
docker load -i cloudflare_tunnel-0.0.0-amd64.tar.gz   # 或拉取新的 GHCR 标签
docker compose -f deploy/compose/amd64.yaml up -d
```

面板中“更新 cloudflared”按钮在 Docker 模式下会提示镜像更新说明；`cloudflared` 随镜像升级，不会在容器内自更新。你主动停止的 Tunnel 在重启后保持停止，其余已安装 Tunnel 会自动恢复。

设置页可以导出/导入备份。备份包含 Tunnel 设置和 DNS 归属信息，**不包含** Cloudflare API Token。

## 从源码构建

### 本地构建三个独立镜像

需要 Docker Engine 和 `docker buildx`。在仓库根目录：

```bash
bash scripts/build-images.sh
```

脚本会依次执行：

1. 只构建一个目标平台（`linux/amd64`、`linux/arm/v7`、`linux/arm64` 中当前选中的那个）。
2. 用 `--load` 载入本机，并实际运行镜像里的 `/usr/local/bin/cloudflared --version` 验证二进制能启动。
3. 用 `docker save | gzip` 导出 `release/cloudflare_tunnel-0.0.0-<arch>.tar.gz`，生成 SHA-256。
4. 给本地镜像打 `cloudflare_tunnel:0.0.0-<arch>` 和 `cloudflare_tunnel:latest-<arch>` 标签。

在 x86-64 Linux 上交叉构建 ARM 镜像，如果宿主机没有注册 binfmt，可以先运行：

```bash
SETUP_QEMU=1 bash scripts/build-images.sh
```

或只执行一次：

```bash
docker run --privileged --rm tonistiigi/binfmt --install arm64,arm
```

可选环境变量：`VERSION`、`IMAGE`、`ARCHES`（例如只构建 `ARCHES="armv7"`）、`OUT_DIR`、`PUSH=1`、`TAG_LATEST=0`。

### 无 Docker 守护进程时的离线装配（本次交付归档的生成方式）

本次交付环境没有可用的 Docker 守护进程，因此 `release/` 下的镜像归档由 [`scripts/assemble-oci.py`](scripts/assemble-oci.py) 生成，而不是由本机 `docker build` 生成：

- 基础镜像使用官方 `node:22-bookworm-slim` 的三个架构版本（通过镜像仓库拉取为 `docker save` 格式）；
- 应用、配置、入口点、用户、健康检查、环境变量、卷和端口与 [Dockerfile](Dockerfile) 运行阶段一致；
- 连接器使用 Cloudflare 官方 release 资产并校验 SHA-256；`tini` 使用上游发布的静态二进制并校验 SHA-256；CA 根证书使用 [curl.se 的 Mozilla 根证书包](https://curl.se/docs/caextract.html)并校验 SHA-256；
- 与 Dockerfile 的一个区别是：离线归档使用静态 `tini` 和上述 CA 包，没有安装应用未使用的 `procps`（Dockerfile 会通过 apt 安装 `tini`、`ca-certificates`、`procps`）。

归档生成后同时用两种方式校验：脚本自身检查 ELF 架构、ARMv7 的 `GOARM=7` 元数据、层摘要、配置字段和文件内容；再使用 `crane validate --tarball` 验证 Docker 归档结构。**生产构建仍以 `Dockerfile` + `scripts/build-images.sh` 为准。**

### 构建产物示例

```text
release/
  cloudflare_tunnel-0.0.0-amd64.tar.gz
  cloudflare_tunnel-0.0.0-armv7.tar.gz
  cloudflare_tunnel-0.0.0-arm64.tar.gz
  SHA256SUMS
```

每个 `.tar.gz` 都只包含一个架构，可分别 `docker load`。

### CI 与发布

- [`.github/workflows/ci.yml`](.github/workflows/ci.yml)：单元测试、类型检查、构建，以及三个架构各自的 Docker 构建和 `cloudflared --version` 校验。
- [`.github/workflows/release.yml`](.github/workflows/release.yml)：推送 `v*` 标签时，测试通过后分别构建并推送 `ghcr.io/tyzh0310/cloudflare_tunnel:<version>-<arch>` 与 `latest-<arch>`（预发布标签不带 `latest`），同时把三个镜像归档、校验文件和 Proxmox 发布包附到 GitHub Release。
- [`.github/workflows/cloudflared-bump.yml`](.github/workflows/cloudflared-bump.yml)：自动检查新的 `cloudflared` 版本，并同步更新 `amd64`、`armhf`、`arm64` 三个校验值。

发布时不会生成合并 manifest，因此 `docker pull ghcr.io/tyzh0310/cloudflare_tunnel:latest` 不适用；请明确选择 `:latest-<arch>`。

本次实际构建产物、测试结果、校验值以及尚未在目标环境验证的项目，见 [`docs/BUILD-REPORT.md`](docs/BUILD-REPORT.md)。

## 开发与测试

要求 Node `>= 22.13`（CI 使用 Node 24）和 pnpm 9。

```bash
pnpm install --frozen-lockfile
pnpm typecheck
pnpm test
pnpm build
```

浏览器端到端测试：

```bash
pnpm exec playwright install chromium
pnpm e2e
```

完整流程使用仓库内的假 Cloudflare API 和模拟后端，不需要真实 Cloudflare 账号：

```bash
pnpm dev:fake-cf
# 另开一个终端
CF_API_BASE=http://127.0.0.1:18787 pnpm dev
```

假 API 的测试令牌是 `fake-token-0123456789abcdefghij`。真实部署时不要设置 `CF_API_BASE`。

> 上游单元测试中有部分用例假设 Linux 路径、`0600` 权限和可执行的 shell 假 `cloudflared`；在 Windows 本机直接跑会失败，这是平台差异。请在 Linux、Docker 或 CI 中运行完整测试。Web 测试和 e2e 可以在 Windows 上运行。

## 安全建议

- 面板拥有创建 Tunnel、修改 DNS 的能力。**不要无保护地暴露到公网**；至少保留登录保护，推荐通过 Cloudflare Access、VPN 或仅内网访问。
- 在 HTTPS 反向代理后面运行时设置 `COOKIE_SECURE=true`。
- 只授予 API Token 所需的账户和区域权限，不要使用全局 API Key。
- 妥善保护 `/data` 卷：它包含加密密钥、管理员会话数据、Tunnel 凭据和本地环境文件。不要把 `/data` 提交到版本库或公开分享。
- 首次启动后尽快完成管理员初始化；如果面板会暴露在不可信网络，初始化前先用防火墙限制来源。

## 多出口 IP

一个 Tunnel 可以配置多个出口 IP，每个 IP 会启动一个绑定该 IP 的 `cloudflared` 副本，路由器按源 IP 将流量送到不同宽带线路。配置步骤（上游文档的中文摘要）：

1. 在宿主机网卡上增加每条线路对应的内网 IP（不要占用 DHCP 池）。
2. 在路由器上为每个源 IP 配置策略路由，分别走不同出口。
3. 用 `curl --interface <IP> https://ifconfig.me` 确认每个 IP 对应不同公网出口。
4. 在隧道 **设置 → 出口 IP** 中添加这些 IP 并保存；需要 `network_mode: host` 或容器能直接看到这些 IP。

状态页会按出口 IP 列出副本和边缘连接。如果某条线路不可用，看门狗不会无意义地重启它；其他可用线路继续服务。

## 已知限制

- 只有一个管理员账号。
- 使用本地 `config.yml` 的 Tunnel 在面板中只读；完整管理面向 Cloudflare 远程管理的 Tunnel。
- `cloudflared` 内置于镜像中，Docker 模式下不能从面板内升级。
- ARMv7 是 32 位进程，单个进程可用的虚拟地址空间有限；它适合小型 NAS、路由器和低内存设备，不适合作为高并发大流量网关。
- 当前交付环境没有 ARMv7/ARM64 硬件和 Docker 守护进程，ARM 镜像通过构建产物、ELF 架构/字节序、镜像配置与校验和验证；正式上线前仍建议在目标设备执行 `docker run ... cloudflared --version` 和一次真实 Tunnel 连接测试。
- 多出口 IP 属于宿主机/网络环境相关配置，不同 Docker 网络模式下可见性不同。

## 目录结构

```text
apps/server/              Fastify 服务端：Cloudflare API、Tunnel 服务、看门狗、SQLite、SSE 日志
apps/web/                 React + Vite + Kumo 前端，含 zh-CN 翻译
packages/shared/          Zod 校验与共享类型
Dockerfile                多架构镜像构建定义
docker-compose.yml        默认 x86-64 Docker Compose 部署文件（端口 8050）
deploy/compose/           amd64 / armv7 / arm64 三个独立 Compose 示例
scripts/build-images.sh   本地三架构独立构建与归档
scripts/assemble-oci.py   无 Docker 守护进程时的离线镜像归档装配与校验
scripts/package-release.sh Proxmox 发布包（上游保留）
.github/workflows/        CI、三架构独立发布、cloudflared 版本同步
release/                  本地构建的独立镜像归档（构建后生成）
README.en.md              上游英文 README 原文
NOTICE.md                 上游归属与本分支修改说明
```

## 参考与致谢

- [cloudflare/cloudflared](https://github.com/cloudflare/cloudflared)：官方连接器；ARM 构建目标说明见其 [构建脚本](https://github.com/cloudflare/cloudflared/blob/master/.ci/scripts/linux/build-packages.sh)（`armhf` 使用 `GOARM=7`）。
- [cocardoso/cloudflared-manager](https://github.com/cocardoso/cloudflared-manager)：本分支的上游，提供绝大部分应用功能、测试和界面。
- [WisdomSky/Cloudflared-web](https://github.com/WisdomSky/Cloudflared-web)：另一套 Cloudflared + Web UI 的 Docker 打包方案，其 Dockerfile 的 `TARGETVARIANT=v7 → armhf` 映射也验证了 ARMv7 连接器的选择。
- [Cloudflare API — Cloudflare Tunnels](https://developers.cloudflare.com/api/resources/zero_trust/subresources/tunnels/subresources/cloudflared/)：Tunnel、配置、连接和 Token 接口。
- [Cloudflare Tunnel 文档](https://developers.cloudflare.com/tunnel/)：远程管理 Tunnel、运行参数与网络要求。

## 许可证

[MIT](LICENSE)。上游版权归 Cesar Cardoso 所有；本分支的修改同样按 MIT 许可提供。`cloudflared`、Node.js、Debian 软件包等第三方组件遵循各自许可证，详见 [NOTICE.md](NOTICE.md)。
