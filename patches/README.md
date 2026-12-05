# 补丁基线

`fallthrough-profile-agreement.patch` 的唯一上游基线为官方 `llvm/llvm-project` 的 `9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58`。补丁包含实现、接口调用调整和 AArch64 回归测试，默认关闭。

在该版本的干净源码中运行以下命令，`patch_file` 使用本作业仓库中补丁的实际路径。

```bash
git checkout --detach 9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58
test -z "$(git status --porcelain)"
patch_file=/absolute/path/to/bolt-layout-course-project/patches/fallthrough-profile-agreement.patch
git apply --check "$patch_file"
git apply "$patch_file"
```

仓库根目录的 Dockerfile 实际执行同版本源码的原版构建，然后在该干净源码上执行补丁检查、应用、构建及相关 lit 测试。完整重建方法见根目录 README。
