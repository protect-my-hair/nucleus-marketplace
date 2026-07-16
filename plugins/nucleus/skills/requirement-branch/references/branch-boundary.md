# Requirement Branch Boundary

## 允许继续

- 当前分支明确匹配需求分支。
- planned writes 只覆盖当前需求允许范围。
- dirty 文件为空，或 dirty 文件与 planned writes 无交叉且已向用户说明。

## 必须停住

- 当前分支是 `main`、`master`、`develop`、`dev`、`release/*`、`version/*` 或目标版本分支。
- 当前处于 detached HEAD。
- 当前分支无法识别。
- 需要创建或切换分支，但用户没有明确回复。
- 用户只说“继续”但没有确认分支动作。

## 对话格式

先呈现事实，再只问一个问题：

```text
当前分支：<branch>
目标需求：<requirement>
计划写入：<paths summary>
风险：在该分支直接开发会混淆需求交付边界。

是否授权我创建或切换到需求分支 `<branch>`？
```

没有明确回复时，不得继续。
