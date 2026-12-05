# 本地修订版的阅读与复现

实验补充完成于 12 月 4 日，摘要、第一章与参考资料于 12 月 5 日更新。本次完整交付发布于 [bolt-course-project](https://github.com/KennKeyboarding/bolt-course-project)，镜像与 ZIP 见[本次 Release](https://github.com/KennKeyboarding/bolt-course-project/releases/tag/submission-2026)；原仓库的 11 月 19 日版本保留为历史记录。先阅读四章结构的 [中文报告](report.md)：第 3.4 节讨论实际性能与顺序诊断，第 3.5 节讨论整函数否决的边界，第 3.6 节汇总正确性检查；完整历史数据及构建记录见 [证据附录](appendix-evidence.md)。[提交说明](submission-note.md) 单独列出已完成的交付验证、已观察到的局部收益和待验证的适用边界。本次报告重组只分析已保存材料，不重跑性能，也不更改作者规则、实现、镜像或冻结的实验文件。

## 新增证据

| 内容 | 位置 |
| --- | --- |
| 真实压缩任务：预定输入、完整对照和首轮结果 | [zlib 实验](../experiments/real-zlib/README.md) |
| 真实热点中的跨训练方向反转 | [决策、原始偏移、边计数与源代码对应](../experiments/real-zlib/DECISIONS.md) |
| 全部输入统一延长五倍的确认批次 | [计划](../experiments/real-zlib/CONFIRMATION_PLAN.md) · [逐次耗时](../experiments/real-zlib/confirmation/timings.csv) · [A/A 状态诊断](../experiments/real-zlib/confirmation/noise.csv) |
| 同函数两处分支及整函数否决取舍 | [布局](../experiments/mixed-control/LAYOUT.md) · [完整结果](../experiments/mixed-control/RESULTS.md) |
| 保存数据的先后顺序、运行位置及 A/A 状态分析 | [分析说明与完整分组表](../experiments/real-zlib/order-analysis/README.md) |
| 新增缺边、零计数、循环、多分支回归 | [完整 patch](../patches/fallthrough-profile-agreement.patch) · [实际构建与 5 项 lit 日志](../results/revision/clean-build.log) |
| 报告图表与生成程序 | [PNG / SVG](figures/) · [绘图脚本](../scripts/plot_revision.py) |

源代码基线仍为 `9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58`。本轮在干净归档中重新构建了原版、修改版及 `merge-fdata`，更新后的完整补丁成功应用；两份一致性测试与三份相关测试全部通过。45 条测试命令重放、15 次原生执行的辅助证据也保留。与历史实现相比，本轮 patch 仅增加测试，核心代码未改变。

## 离线检查材料

在本项目根目录执行。以下命令核验保存的材料、输出和统计，不会重新执行 ARM 程序，也不能代替新的性能测量。

```bash
python3 scripts/check_results.py
python3 scripts/check_revision_results.py
python3 scripts/check_zlib_confirmation.py
python3 experiments/mixed-control/verify.py \
  --prepared experiments/mixed-control/results/prepared \
  --summary experiments/mixed-control/results/summary.csv \
  --batches experiments/mixed-control/results/timings-batch-1.csv \
            experiments/mixed-control/results/timings-batch-2.csv
```

新目录保留实际 ELF、输入数据、两份分组采集的 profile、合并 profile、完整反汇编、工具日志和每次输出。zlib 的四种任务输入独立于训练；其中源码压缩使用真实源码文本，混合备份复用该源码集合的部分内容，另掺入生成的高熵块。因此，这是包含生成输入与真实源码的受控任务集，不能视为四个互不相关的应用或统计样本。重复运行记录数与任务输入种类分开解释；置信区间跨零表示尚不能确定差异，不表示性能等价。

确认轮 A/A 每对使用同一产物和同一输入，但首次运行前刚切换过输入，第二次是同输入连续运行；保存的六组访问日志 A/A 中，首次运行也伴随产物切换。它混合了不同的先前执行状态，用于提示输入切换、顺序或其他状态影响，不能直接充当所有主比较通用的随机噪声分布或最小可检测收益阈值。冻结计划和既有数据按原样保留，当前解释以报告中的顺序分析为准。

## 导入本轮镜像并运行检查

镜像为 **Linux ARM64 / AArch64**，标签 `bolt-layout-course-project:local-20261204`。完整 ZIP 的归档位于 `delivery/`；通过 Git 获取项目时，请从[本次 Release](https://github.com/KennKeyboarding/bolt-course-project/releases/tag/submission-2026) 下载镜像及同名 `.sha256` 文件到该目录。镜像校验与容器验证信息见 [image.json](../results/revision/image.json)。该镜像加入本轮从固定源码构建的 BOLT、`merge-fdata`、新增负载、冻结输入和 profile、全部正式比较产物及离线运行入口。

该镜像沿用已完成构建、导入和新容器验证的归档，没有随此次报告重组重新构建。镜像内如包含先前文档，属于构建时快照；当前报告请阅读镜像外本包的 [docs/report.md](report.md)。

```bash
cd delivery
# macOS：
shasum -a 256 -c bolt-layout-course-project-local-arm64.tar.gz.sha256
# Linux 可将上行替换为 sha256sum -c 同一文件。
docker load -i bolt-layout-course-project-local-arm64.tar.gz
cd ..
docker run --rm --network=none --platform linux/arm64 \
  bolt-layout-course-project:local-20261204
```

默认检查会运行原有微基准、新增 zlib 与混合分支的输出校验；在新容器中分别重新采集两份 zlib 训练 profile，并用归档的同一 profile 重建四个开关产物、核对 `.text`；还会在只有一份 profile 时开启选项，检查复杂程序的 inactive 回退、两种主 profile 下的代码一致性及全部输入输出。重新采集的 profile 另存，原始 profile 保持固定。检查结果写入容器的临时目录并输出检查总数；需要保留文件时，用空的宿主目录挂载后传入 `verify --out /results`。

## 重新计时

每次使用新的空目录，避免覆盖历史结果。下面示例运行 zlib 的五倍确认工作量，通常需要约二十分钟，具体时间取决于机器。运行期间让其他计算任务空闲。

```bash
results="$(mktemp -d "$PWD/bolt-revision-results.XXXXXX")"
docker run --rm --network=none --platform linux/arm64 \
  --mount "type=bind,src=$results,dst=/results" \
  bolt-layout-course-project:local-20261204 \
  bench-zlib-confirm --out /results
```

将 `bench-zlib-confirm` 替换为 `bench-zlib` 可按首轮工作量测量；替换为 `bench-mixed` 可运行混合分支实验。入口自动执行两批并保留至少 65 秒间隔，保存预热、正式运行、输出校验、哈希和汇总。首轮 zlib 输出在 `real-zlib/`，确认输出在 `confirmation/`，混合分支输出在 `mixed-control/`。计时产物、输入和 profile 都与归档相同；原始源代码构建和重新生成输入的完整流程见各实验 README。

本轮正式性能数据来自 Apple M5 上同一台 Ubuntu 24.04 ARM64 虚拟机内的原生进程，各批在不同时段运行，固定到 vCPU 0。分批测量没有更换宿主机、虚拟机或硬件，不能称为跨环境的独立复现；固定 vCPU 也不等于固定宿主物理核。镜像用于重新运行相同任务，不能保证在另一台机器上复现相同时间或比例。

## 从源码重建工具与本地镜像

通用的工具重建入口为 `scripts/build_local_tools.sh`，要求 Linux AArch64，已安装 Clang、LLD、CMake、Ninja、Git、zlib/zstd 开发包及基本构建依赖。参数为已核验 LLVM 归档、空构建目录和并行任务数；完整 LLVM 源码及临时构建目录不放入作业包。

```bash
bash scripts/build_local_tools.sh /path/to/llvm-9f73ca30.tar.gz /tmp/bolt-build 6
```

本轮实际执行脚本及路径保留在 [build-executed.sh](../results/revision/build-executed.sh)，通用脚本仅将其路径参数化。根目录 Dockerfile 也保留从同一固定源码构建工具的方式。两个实验的 `prepare` 命令可在完整 Linux 构建环境中重新编译负载、生成输入和采集 profile。

本轮运行镜像由 `Dockerfile.revision` 打包。它以历史校验通过的 ARM64 运行镜像（或从根 Dockerfile 新构建的同标签镜像）为运行依赖，覆盖为本轮新构建的工具，并加入准备好的完整实验产物。下面的结果路径可以指向本包保存的数据，或重新准备的结果；本轮使用了实际重新准备的文件。

```bash
python3 scripts/stage_revision_image.py \
  --context /tmp/bolt-revision-image-context \
  --build /tmp/bolt-build \
  --zlib experiments/real-zlib/results \
  --mixed experiments/mixed-control/results/prepared
docker build -t bolt-layout-course-project:local-20261204 \
  /tmp/bolt-revision-image-context
```

图已随包提供，无须安装绘图依赖即可阅读。需要重画时，安装 `scripts/requirements-figures.txt` 中的可选依赖，再运行 `python3 scripts/plot_revision.py`；默认读取五倍确认数据、热点决策证据和混合分支数据，生成五张主图及一张附图的 PNG / SVG。所有图从保存的数据计算，不手工填入性能数值。
