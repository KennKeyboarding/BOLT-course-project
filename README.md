# LLVM BOLT 课程项目一

当前交付版本发布于本仓库；[完整 ZIP](https://github.com/KennKeyboarding/bolt-course-project/releases/download/submission-2026/bolt-course-project.zip)、[Linux ARM64 镜像](https://github.com/KennKeyboarding/bolt-course-project/releases/download/submission-2026/bolt-layout-course-project-local-arm64.tar.gz)及校验文件见 [Release](https://github.com/KennKeyboarding/bolt-course-project/releases/tag/submission-2026)。设计报告与补丁入口如下。

本项目为 BOLT 增加默认关闭的多训练 profile 一致性选项。只有各组训练数据都更常走候选后继时，才接受改变原顺序执行后继。方向相反、相等或缺少可对应的边计数时保留原布局，只有一份 profile 时沿用主线。规则由项目作者确定，实现与证据见下列交付物。

| 提交内容 | 入口 |
| --- | --- |
| 完整代码与回归测试 patch | [fallthrough-profile-agreement.patch](patches/fallthrough-profile-agreement.patch) |
| **中文设计报告** | [docs/report.md](docs/report.md) |
| 本次 Linux ARM64 镜像 | [镜像下载](https://github.com/KennKeyboarding/bolt-course-project/releases/download/submission-2026/bolt-layout-course-project-local-arm64.tar.gz) · [SHA-256](https://github.com/KennKeyboarding/bolt-course-project/releases/download/submission-2026/bolt-layout-course-project-local-arm64.tar.gz.sha256) · [使用说明](docs/local-revision.md) |
| 初步实验发布镜像 | [Release 下载页](https://github.com/KennKeyboarding/bolt-layout-course-project/releases/tag/course-project-2026) · [压缩镜像](https://github.com/KennKeyboarding/bolt-layout-course-project/releases/download/course-project-2026/bolt-layout-course-project-linux-arm64.tar.gz) · [SHA-256 文件](https://github.com/KennKeyboarding/bolt-layout-course-project/releases/download/course-project-2026/bolt-layout-course-project-linux-arm64.tar.gz.sha256) |
| 原有微基准原始数据 | [逐次耗时与校验和](results/timings.csv) · [准备阶段输出检查](results/checks.csv) · [汇总](results/summary.json) · [布局和输入清单](results/layouts.json) |
| 第一次近均衡探针实验 | [实验记录](experiments/near-tie/README.md) |
| 本轮真实程序实验 | [zlib 计划与复现](experiments/real-zlib/README.md) · [具体热点决策](experiments/real-zlib/DECISIONS.md) · [完整结果](experiments/real-zlib/RESULTS.md) |
| 本轮整函数否决实验 | [混合分支计划](experiments/mixed-control/PLAN.md) · [实际布局](experiments/mixed-control/LAYOUT.md) |
| 本轮构建与回归 | [构建日志](results/revision/clean-build.log) · [5 项 lit 结果](results/revision/bolt-tests.log) |

本次完整实验使用标签 `bolt-layout-course-project:local-20261204`。从 [Release](https://github.com/KennKeyboarding/bolt-course-project/releases/tag/submission-2026) 下载镜像及其 SHA-256 文件到 `delivery/` 后，按[本地复现说明](docs/local-revision.md)运行 zlib 与多分支测试。完整 ZIP 已包含镜像；Git 仓库中的 `PACKAGE_SHA256.json` 覆盖下载镜像后的完整交付目录。表中“初步实验发布镜像”和下方“历史镜像”命令用于 11 月 19 日的微基准初版。

**证据结论**：预定的实验与一致性核验已完成。真实 zlib 热点上的策略被实际触发；同一虚拟机内分时进行的首轮与五倍确认，尚未建立相对单 profile、合并 profile 的可重复净收益。混合分支在部分输入上测到约 10% 的局部加速，也在另一些输入上测到 14%–17% 的退化，且有利产物与直接不重排相同。局部加速是有效的正面结果；当前缺口在于适用条件和同一启用规则下的退化边界尚未充分验证，详见报告与提交说明。

zlib 使用的是独立于训练的四种任务输入，任务集包含生成输入和真实源码文本；混合备份复用了源码压缩输入中的部分内容，不能把它们当作四个互不相关的应用或统计样本。确认轮 A/A 对照包含输入切换后的首次运行与同输入连续运行，其作用是诊断执行状态，不代表统一的随机噪声分布。本次报告重组不重新计时，也不改变实现、镜像或冻结的实验文件；报告以镜像外的 [docs/report.md](docs/report.md) 为准。

**原有微基准结论**：相反训练组的顺序执行后继由随主 profile 翻转变为保留原顺序；实际计算负载未测到可重复加速。第一轮一组输入约 2% 的疑似变慢，在将单次运行延长五倍后没有重复出现。明显偏热和跳过对照的代码不变，未测到稳定回退。两轮共 920 次计时运行和 52 次准备检查均通过输出校验，原始数据全部保留，详见报告。

## 当前交付的下载与运行

仓库保持 private。使用有权访问本仓库的 GitHub 账号，从上方本次 Release 下载镜像和 `.sha256` 文件到 `delivery/`，在仓库根目录执行：

```bash
cd delivery
# macOS：
shasum -a 256 -c bolt-layout-course-project-local-arm64.tar.gz.sha256
# Linux 可使用 sha256sum -c 同一文件。
docker load -i bolt-layout-course-project-local-arm64.tar.gz
cd ..
docker run --rm --network=none --platform linux/arm64 \
  bolt-layout-course-project:local-20261204
```

默认命令执行输出、profile、布局及单 profile 回退检查；完整计时命令见[本地复现说明](docs/local-revision.md#重新计时)。镜像的构建与容器验证记录随包保留，本次发布沿用该已验证镜像。

## 历史镜像的下载与复现

镜像架构为 **Linux ARM64 / AArch64**，标签为 `bolt-layout-course-project:2026`。内含从指定版本源码构建的修改版与原版 `llvm-bolt`、插桩运行时、编译好的测试负载、源代码、补丁、测试脚本和运行依赖。运行不需要联网。性能数据来自 Apple M5 上的原生 ARM64 Linux 虚拟机。其他架构上的模拟执行仅适合检查功能。

仓库保持 private。先在具有仓库权限的 GitHub 登录会话中，从上方 Release 下载镜像和 SHA-256 文件到同一目录，再执行以下命令。Linux 使用 `sha256sum`，macOS 可把校验命令换为 `shasum -a 256 -c`。

```bash
sha256sum -c bolt-layout-course-project-linux-arm64.tar.gz.sha256
docker load -i bolt-layout-course-project-linux-arm64.tar.gz
docker run --rm --network=none --platform linux/arm64 \
  bolt-layout-course-project:2026
```

默认命令会分别生成训练及验证输入，采集各组 profile，检查开关和原版产物的布局及输出，最后输出 `Verified outputs`。复现完整计时并保留结果时，使用一个新的空目录。每个测试输入默认测 32 对，每次处理 8,000 万条记录。

```bash
results="$(mktemp -d "$PWD/bolt-results.XXXXXX")"
docker run --rm --network=none --platform linux/arm64 \
  --mount "type=bind,src=$results,dst=/results" \
  bolt-layout-course-project:2026 bench --out /results
```

结果目录包含 `timings.csv`、`checks.csv`、`summary.json`、`layouts.json`，以及各负载的训练输入、测试输入、分组 fdata、改写二进制、反汇编和日志。仓库保存轻量证据，完整中间产物由上述命令生成。正式计时使用同一个修改版工具，只改变 `--reorder-blocks-profile-agreement=0/1`。三块探针只检查机制，不在本轮重复计时。运行期间应让其他计算任务空闲，波动区间以自己机器的实际结果为准。

## 固定上游并重建

固定上游版本为 `9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58`（北京时间 2026 年 11 月 19 日核验的官方 main 快照）。

在已安装 Docker Buildx 的 Linux ARM64 或支持 ARM64 虚拟机的 Docker 环境中，从本仓库根目录构建。实际构建环境为 6 vCPU、12 GiB 内存，`JOBS` 可按机器资源调整。

```bash
docker buildx build --load --platform=linux/arm64 --build-arg JOBS=6 \
  -t bolt-layout-course-project:2026 .
```

构建先编译未修改的指定版本，再在干净的同版本源码中执行 `git apply --check`、应用完整 patch、编译并运行相关 lit 测试。网络较慢时可以先缓存同一份官方归档，再把 `llvm-source` 设为命名构建上下文。实际项目构建采用了这个方式，归档在构建内部再次校验。

```bash
mkdir -p llvm-source-cache
curl -fL https://codeload.github.com/llvm/llvm-project/tar.gz/9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58 \
  -o llvm-source-cache/llvm-project.tar.gz
printf '%s\n' '75a802fed93977538cc7634ae1a050ef190ef9ea821a7c1d98f54e334f8548b7  llvm-source-cache/llvm-project.tar.gz' | sha256sum -c -
docker buildx build --load --platform=linux/arm64 \
  --build-context llvm-source=./llvm-source-cache \
  -t bolt-layout-course-project:2026 .
```

补丁单独应用说明见 [patches/README.md](patches/README.md)。完整 LLVM 源码与构建目录不提交到作业仓库。发布镜像固定了本次测试环境，源码重建时 apt 软件仓库的后续更新可能改变依赖版本。镜像在实际发布前已执行 `docker save`、压缩校验、删除镜像标签、`docker load` 和新容器复现。构建日志及测试结果见 [干净构建记录](results/clean-build.log)、[lit 日志](results/bolt-tests.log)、[容器运行记录](results/reproduction.log) 和 [镜像校验信息](results/image.json)。

已保存数据还可在仓库根目录离线核验，命令为 `python3 scripts/check_results.py`。它重新计算逐次校验和、profile 哈希、配对统计和汇总，并检查延长运行核查的数据。

## 单独使用新增选项

对来自同一原始二进制、按训练输入分别保存的分支 fdata，可按下面的形式运行。镜像中的可执行文件位于 `/opt/bolt/modified/bin/llvm-bolt`，原版位于 `/opt/bolt/upstream/bin/llvm-bolt`。

```bash
llvm-bolt input.elf -o output.elf --data=train-a.fdata \
  --reorder-blocks=ext-tsp --tsp-threshold=0 \
  --reorder-blocks-profile-agreement \
  --reorder-blocks-agreement-profile=train-b.fdata
```

多组 profile 可重复指定附加文件。主 profile 决定候选顺序，其余文件用于逐组核验。缺少第二份不同的 profile 时退回主线。日志按函数报告 `accepted`、`preserved-disagreement`、`preserved-missing-counts` 和 `skipped-no-swap`。当前检查范围为具有可追溯输入边计数的普通双后继条件分支，详细限制与整函数保留策略见报告。
