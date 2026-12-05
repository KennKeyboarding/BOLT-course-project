# 同函数冲突分支与一致分支

本目录专门检查整函数否决的代价，是受控机制实验，不替代实际应用实验。固定输入与评价方式见 [PLAN.md](PLAN.md)，真实布局见 [LAYOUT.md](LAYOUT.md)，完整结果表和判断见 [RESULTS.md](RESULTS.md)。`results/regression/` 保存两份新增或扩充测试的命令、源文件快照与原生执行结果；`results/prepared/`、`results/timings-batch-*.csv` 和 `results/summary.csv` 保存完整机制和两批正式计时证据。

`kernel.S` 的 `mixed_record` 对每条记录执行两个独立条件。第一处训练偏好反转，第二处两份训练均偏向原 taken 后继。`prepare.py` 实际插桩采集两份 profile，生成两种主 profile 的原版、开关产物及合并、不重排对照；它逐条核对关键边计数，保存完整反汇编与语义块顺序，并用 Python 参考结果检查所有独立测试输入。原版与关闭选项的 `.text`、两份 profile 下不重排的 `.text` 均直接比较。

命令中的路径应指向同一固定 SHA 的原版、修改版 BOLT 及 `merge-fdata`，并在 Linux ARM64 上执行。运行目录必须为空，以保留此前结果。

```bash
python3 prepare.py \
  --bolt /opt/bolt/modified/bin/llvm-bolt \
  --upstream /opt/bolt/upstream/bin/llvm-bolt \
  --merge-fdata /opt/bolt/upstream/bin/merge-fdata \
  --out /tmp/mixed-control-run
python3 measure.py --run-dir /tmp/mixed-control-run \
  --out /tmp/mixed-batch-1.csv --batch 1
# 与第一批相隔独立时段，且停止其他构建或测量后，再执行第二批。
python3 measure.py --run-dir /tmp/mixed-control-run \
  --out /tmp/mixed-batch-2.csv --batch 2
python3 summarize.py --run-dir /tmp/mixed-control-run \
  --out /tmp/mixed-summary.csv /tmp/mixed-batch-1.csv /tmp/mixed-batch-2.csv
python3 verify.py --prepared /tmp/mixed-control-run \
  --summary /tmp/mixed-summary.csv --batches /tmp/mixed-batch-1.csv /tmp/mixed-batch-2.csv
```

计时脚本强制五组比较全部存在。每批默认有 54 条预热、480 条正式配对和 60 条 A/A 记录，全部核验输出；这些是重复运行次数，并不是独立输入种类。两对 A/A 每组只用于异常波动诊断，不视作环境噪声的充分估计。`summary.csv` 中正的 `paired_change_pct` 表示后者变慢，负数表示变快；同时列出两侧中位数、P25、P75、配对自助法 95% 区间。`verify.py` 可在不支持 ARM64 的主机上重建输入和核验结果材料的一致性，不会重新运行 ARM 程序，也不证明性能结论。

边界回归另使用 `replay_regression.py` 重放 LLVM 测试中的 RUN 指令，并原生执行生成 ELF。辅助工具可使用系统 LLVM 18 的汇编器、反汇编器和 FileCheck，但 `--bolt` 必须是固定项目 SHA 的修改版；它不能用系统 BOLT 替代。

本轮 `results/prepared/` 保留了完整 ELF、生成的输入 `.bin`、真实 profile、反汇编及 `SHA256SUMS` 清单，可检查真实运行文件的哈希。核验脚本也兼容另行制作的轻量证据集：若省略 ELF 或 `.bin`，它会明确报告省略文件，只校验重建输入与保存布局文本。两种核验范围不能混称为重新执行实验。
