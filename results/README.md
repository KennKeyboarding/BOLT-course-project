# 实验证据

`timings.csv` 是第一轮正式测量。每行包含运行阶段、批次、配对号、负载、独立测试输入、执行次序、选项状态、遍历次数、纳秒耗时和实际通过的校验和。`warmup` 与 `same-binary` 不进入开关两组的正式统计。每个测试输入共有 32 对 `alternating` 记录，分两批交替测量。

`checks.csv` 保存计时之前的训练和独立输入输出检查。`layouts.json` 保存原始二进制、各组输入和 fdata 的 SHA-256、输入种子、实际边计数、各产物的顺序执行后继及统计日志。`zero` 表示 class 0，`one` 表示 class 1。在三块探针中分别对应“返回 11”和“返回 3”。

`probe/`、`disagreement/`、`agreement/`、`tie/`、`no-swap/` 保存独立训练 profile、BOLT 日志和 GNU objdump 反汇编。`a` 或 `b` 表示采用哪份主 profile，另一个文件作为附加证据。`upstream` 使用未修改工具，`off` 和 `on` 使用同一个修改版工具。每一组都在运行中检查 `upstream` 与 `off` 的 `.text` 一致。

`long-run/` 是看到第一轮目标输入的疑似回退后进行的核查。它使用第一轮完全相同的二进制和输入文件，将单次遍历次数从 1,000 增加到 5,000，重新完成两批共 32 对测量、预热及 A/A 参照。两轮结果分开报告，第一轮不被替换，也不从中挑选最好的一次。核查继续逐次检查输出，在测量完成后验证二进制和输入哈希未变。

`merged-reference/` 来自同一负载先前进行的主线查重核验。使用原版 `merge-fdata` 合并 52:48 与 49:51 后，再用原版 `llvm-bolt` 生成布局。它用于展示合并与逐组一致性的区别，不进入正式计时。

`clean-build.log` 记录完整最终 patch 在固定版本源码上的检查、应用、构建和相关 lit 测试。该次构建复用了已经成功构建的未修改上游层，其首次完整编译日志是 `upstream-build.log`。`bolt-tests.log` 是镜像中的原始 lit 日志，选择的 4 项全部通过。未运行完整 LLVM/BOLT 测试集。

`reproduction.log` 保存镜像保存、删除标签、重新导入、新容器默认验证和正式计时完成的输出。`environment.txt` 与 `image.json` 记录平台、编译器、镜像和发布归档信息。详细方法及判断见 [设计报告](../docs/report.md)。
