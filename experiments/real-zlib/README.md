# zlib 实际压缩与解压校验任务

本目录补充原有微基准。实现来自官方 zlib 1.3.1，库源码不作修改；`driver.c` 在每次任务中压缩输入、实际解压、逐字节验证，并累加压缩内容的 FNV-1a 校验值。因此计时覆盖整个任务，吞吐量表示完成这些工作的输入字节量，不是单独的压缩阶段吞吐量。

实验定义在事先固定的 [PLAN.md](PLAN.md)。两组训练输入分别保留；测试采用独立于训练的四种任务输入，任务集包含生成输入与真实源码文本，不代表生产数据集，也不是四个独立应用。源码压缩输入由官方源码文件拼接而成；混合备份按 8 KiB 分块复用同一字节串的部分内容，并将部分块替换为生成的高熵数据。因此，两项任务存在内容相关性，不能把四种任务当作四个彼此无关的统计样本。原始源码包及其许可证包含于 `vendor/zlib-1.3.1.tar.gz`，脚本固定校验包的 SHA-256。

计划、执行脚本和原始数据按实际执行时的版本保留。本次只重组报告、复核现有记录，不重新运行性能实验；这些历史文件中的方法说明应结合本页和[当前报告](../../docs/report.md)所明确的证据边界阅读。

## 复现

需要 Linux ARM64、Python 3.10+、clang、make、binutils，以及本项目固定 LLVM 版本的原版和修改版 `llvm-bolt`、同版本 `merge-fdata`。修改版 BOLT 相邻的 `lib/` 目录需包含 `libbolt_rt_instr.a`。不要用系统自带 BOLT 替代。

```sh
python3 experiments/real-zlib/run.py prepare \
  --out /var/tmp/real-zlib \
  --upstream /opt/bolt/upstream/bin/llvm-bolt \
  --bolt /opt/bolt/modified/bin/llvm-bolt \
  --merge /opt/bolt/upstream/bin/merge-fdata
python3 experiments/real-zlib/extract_evidence.py /var/tmp/real-zlib --resolve-functions
python3 experiments/real-zlib/run.py measure --out /var/tmp/real-zlib --batch 1
sleep 60
python3 experiments/real-zlib/run.py measure --out /var/tmp/real-zlib --batch 2
```

准备阶段输出训练 profile、九个产物、54 条功能核验、逐函数日志、反汇编和独立 `-pg` 诊断构建的 gprof 结果。额外的证据提取步骤使用 profile 中的实际符号名（例如静态函数 `longest_match/1`）补采隔离诊断，保留最初仅用源函数名而未命中的日志。隔离统计只显示每个函数第一个拒绝原因，不表示函数内所有候选分支的性质。诊断构建只用于识别时间热点，不参与性能比较。正式计时包含六个变体：修改版关闭选项的 `single-a/b`、开启选项的 `guard-a/b`，以及原版合并 profile 的 `merged` 和保留块顺序的 `none`。关闭选项的 `.text` 必须等于独立生成的原版 `upstream-a/b`；两个主 profile 对应的 `none` 也必须具有相同的 `.text`，否则脚本停止。

准备阶段只使用未改写的原始程序校准重复数，并对所有变体冻结。每批预热两轮，正式计时 12 轮，两批间隔至少 60 秒；每个输入、每个变体共 24 次正式记录。这些批次在同一台虚拟机上分时测量，不是跨机器或跨环境的独立复现。计时进程和子进程绑定同一 vCPU，顺序轮转且反向，以均衡变体执行位置；vCPU 绑定不保证宿主物理核不变。每条记录保存验证过的输出。应避免同时运行其他性能实验或编译任务。

`summary.json` 同时保留各批次统计、全部配对对照和相对每输入最佳传统对照的损失。负百分比表示 guard 耗时较少。置信区间没有作多重比较校正，八组主要比较是探索性证据，不能仅选出一个有利区间宣称整体性能假设成立。

## 证据文件

- `inputs/`、`inputs.json`：实际输入及大小、压缩大小、内容哈希与输出参考。
- `train-a.fdata`、`train-b.fdata`、`merged.fdata`：分别采集和真正合并的训练数据。
- `variants/`、`hashes.json`：执行文件和完整输入、profile、产物 SHA-256 清单。
- `*.log`、`*.dis`：BOLT 决策、构建日志、反汇编；`focus-*.log` 隔离指定函数以核查约束是否作用于热点。
- `mechanism-evidence.json`、`hotspots.csv`、`hotspot-disassembly.json`：采样热点、完整程序布局和隔离决策对照。反汇编规范化去掉编码字节及符号目标前的绝对地址，保留操作码、寄存器和符号相对偏移；相等能帮助验证布局保留，但不相等本身不能证明必然改变了块顺序。
- `gprof-*.txt`：独立诊断构建的统计时间采样。采样次数或边计数不等同实际测量程序的耗时占比。
- `checks.csv`、`timings.csv`：准备检查及包含预热的逐次运行记录。
- `rounds.json`、`measurement-state.json`、`environment.json`：冻结工作量、批次间隔、CPU 绑定和工具版本。
- `summary.json`：由原始 CSV 计算的中位数、四分位数、吞吐量、分批配对 bootstrap 区间及最差损失。

`prepare` 要求新建的空输出目录，避免覆盖旧实验。测量只允许在完整准备后执行，前后会检查哈希。第二批必须接在第一批之后。保留旧结果后可以在新目录完整重跑。

## 一次统一延长运行的确认

首轮结果表见 [RESULTS.md](RESULTS.md)。首轮局部收益与疑似回退未在两批各自的区间中得到一致确认，因此另写了 [CONFIRMATION_PLAN.md](CONFIRMATION_PLAN.md)：使用同一批输入、执行文件和 profile，把全部输入的任务重复数统一乘以五，仅补做这一轮确认，不只追测有利输入。

```sh
python3 experiments/real-zlib/confirm.py prepare \
  --base /var/tmp/real-zlib --out /var/tmp/real-zlib-confirmation
python3 experiments/real-zlib/confirm.py measure \
  --out /var/tmp/real-zlib-confirmation --batch 1
sleep 60
python3 experiments/real-zlib/confirm.py measure \
  --out /var/tmp/real-zlib-confirmation --batch 2
```

确认目录单独保存原始依据及新计时；不覆盖首轮记录，也不把两轮合并统计。每四轮后另跑同一 `single-a` 程序的 A/A 相邻对照，结果写入 `noise.csv`，不混入主比较。每对虽然运行相同程序与输入，但第一个成员处于输入切换后的状态，第二个成员处于同输入连续运行的状态；保存的六组访问日志 A/A 中，首次运行也从另一产物切换过来。这是包含切换与连续状态的执行顺序诊断，不是统一的随机噪声测量，不能把其总体范围直接用于所有比较的效果判定。按实际执行顺序重建的前序输入、前序产物和完整分组表见 [顺序分析](order-analysis/README.md)。

实际确认结果及 A/A 原始汇总见 [CONFIRMATION_RESULTS.md](CONFIRMATION_RESULTS.md)，完整原始数据在 `confirmation/`。当前解释以[报告](../../docs/report.md)中的假设检验和顺序分析为准；如镜像内保留了早期文档，应阅读镜像外的最新报告。
