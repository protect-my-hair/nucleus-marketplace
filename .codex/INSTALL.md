# Installing Nucleus for Codex

Enable Nucleus V2 skills in Codex via plugin / Skill discovery. Initial distribution does not depend on unverified `/ac:*` command discovery; use the `using-nucleus` Skill as the fallback entry.

Codex 首批分发不依赖未验证的 `/ac:*` command；若 command discovery 未验证，必须使用 `using-nucleus` / Skill fallback。

## Prerequisites

- Git
- SSH access to GitHub (`github.com`)

## Installation

### Git marketplace path

Add the GitHub marketplace URL and install Nucleus:

```bash
codex plugin marketplace add git@github.com:protect-my-hair/nucleus-marketplace.git
codex plugin add Nucleus@nucleus-marketplace
```

For local release debugging, `codex plugin marketplace add dist/nucleus-marketplace` is also supported after `build-marketplace.sh` creates the local marketplace.

Start a Codex session and ask it to use the `using-nucleus` Skill. This path verifies Skill discovery without relying on `/ac:*` commands.

`target-repo-setup` 写入运行结果后，人工先读 `.nucleus/runs/<workflowRunId>/summary.md`。它会说明做了什么、是否等待 `subagentPreReview` 预审和后续人工确认、下一步动作；只有预审结论为“材料可提交人工审查”后，才进入人工确认。自动化系统和 PMS 集成仍读取 `.nucleus/runs/<workflowRunId>/result.json`；`summary.md` 不能替代检查项（`qualityGates`）、阻塞项（`blockers`）、变更文件（`changedFiles`）等机器字段。

### Symlink fallback path

1. **Clone the Nucleus repository:**
   ```bash
   git clone git@github.com:protect-my-hair/nucleus-marketplace.git ~/.codex/nucleus
   ```

2. **Create the skills symlink:**
   ```bash
   mkdir -p ~/.agents/skills
   ln -s ~/.codex/nucleus/skills ~/.agents/skills/Nucleus
   ```

3. **Do not link V1 agents or commands into the project.**

   Initial distribution uses `using-nucleus` / Skill fallback. V2 commands can be linked only after they are newly created in this repository and Codex `/ac:*` discovery is verified.

4. **Restart Codex** (quit and relaunch the CLI) to discover the skills.

## Verify

```bash
codex plugin marketplace list
codex plugin list
```

You should see `Nucleus@nucleus-marketplace` installed and enabled. The installed plugin cache should contain `skills/using-nucleus/SKILL.md` and `skills/target-repo-setup/SKILL.md`.

## 入口纪律前置（Codex）

Codex plugin manifest 不支持 hooks 字段，插件无法像 Claude Code 那样自动注入入口纪律。Codex 默认走**软触发**：目标仓库 `AGENTS.md` 的 Nucleus 管理规则块（由 `target-repo-setup` 写入）+ `using-nucleus` Skill 的 description 与正文语气，零配置即生效。

如需 Codex 也实现与 Claude Code 同等的**硬前置**（SessionStart 自动注入），可使用 `host-tool-setup` 的可选引导在目标仓库 `.codex/` 落地项目级 hook，详见插件内 `skills/host-tool-setup/references/codex-entry-hook.md`。该路径需用户在 `~/.codex/config.toml` 开启 `[features] hooks = true` 并通过 `/hooks` 审批，属审批式可选增强，非默认动作。

Run read-only checks from the Nucleus repository:

```bash
python3 scripts/doctor.py --host codex
./build-marketplace.sh
```

## Updating

```bash
codex plugin marketplace upgrade nucleus-marketplace
codex plugin add Nucleus@nucleus-marketplace
```

Repeat install is idempotent for the same plugin version.

## Uninstalling

```bash
rm ~/.agents/skills/Nucleus
```

Optionally delete the clone: `rm -rf ~/.codex/nucleus`.
